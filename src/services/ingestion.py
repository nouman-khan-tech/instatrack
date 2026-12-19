"""Snapshot ingestion pipeline: persist, diff idempotently, and audit-log."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from src.collectors.base import SnapshotPayload
from src.collectors.demo import DemoSimulationCollector
from src.db import repositories as repo
from src.db.database import atomic_write, init_db, utc_now_iso
from src.services.diff_engine import compute_snapshot_diff


@dataclass(frozen=True)
class IngestionResult:
    """Structured outcome returned after ingesting a single snapshot payload."""

    account_id: int
    account_username: str
    snapshot_date: str
    previous_snapshot_date: str | None
    source_type: str
    followers_saved: int
    following_saved: int
    duplicates_removed: int
    rejected_usernames: list[str]
    is_baseline: bool
    changes_computed: int
    new_changes_inserted: int
    duplicates_skipped: int
    summary_counts: dict[str, int]
    detected_at: str
    reconciled_changes_inserted: int = 0


def ingest_snapshot(
    payload: SnapshotPayload,
    *,
    auto_create_account: bool = True,
    display_name: str | None = None,
    detected_at: str | None = None,
    db_path: Path | None = None,
) -> IngestionResult:
    """Save a snapshot and its reconciled changes atomically."""
    init_db(db_path)
    try:
        with atomic_write(db_path):
            return _ingest_snapshot(payload, auto_create_account=auto_create_account,
                                    display_name=display_name, detected_at=detected_at, db_path=db_path)
    except Exception as exc:
        repo.log_event(status="error", message=f"Snapshot import failed ({type(exc).__name__}).",
                       source_type=payload.source_type, db_path=db_path)
        raise


def _ingest_snapshot(
    payload: SnapshotPayload,
    *,
    auto_create_account: bool = True,
    display_name: str | None = None,
    detected_at: str | None = None,
    db_path: Path | None = None,
) -> IngestionResult:
    """Persist a ``SnapshotPayload``, diff against the previous snapshot, and log the run.

    Re-ingesting the same ``(account, snapshot_date)`` updates the canonical snapshot
    header/members cleanly and inserts changes via ``INSERT OR IGNORE`` so duplicate
    change events and alerts are never created for the same detection interval.
    """
    init_db(db_path)
    run_ts = detected_at or utc_now_iso()
    if payload.metadata.get("followers_rejected") or payload.metadata.get("following_rejected"):
        raise ValueError("Snapshot contains invalid usernames. Correct the import before saving.")
    if payload.metadata.get("complete_relationships") is False:
        raise ValueError("Import must include both complete follower and following lists.")

    account = repo.get_account_by_username(payload.account_username, db_path=db_path)
    if account is None:
        if not auto_create_account:
            repo.log_event(
                status="error",
                message=f"Ingestion skipped: account '@{payload.account_username}' not found.",
                rows_processed=0,
                run_time=run_ts,
                db_path=db_path,
            )
            raise ValueError(f"Account '@{payload.account_username}' is not being monitored.")
        account = repo.add_account(
            payload.account_username,
            display_name=display_name,
            db_path=db_path,
        )

    account_id = int(account["id"])
    existing = repo.list_snapshots(account_id=account_id, db_path=db_path)
    if any((s["source_type"] == "demo_simulation") != (payload.source_type == "demo_simulation")
           for s in existing):
        raise ValueError("Demo and real snapshots must use separate accounts.")

    try:
        # Save normalized member sets and snapshot header.
        f_stats = repo.replace_snapshot_members(
            "followers",
            account_id,
            payload.snapshot_date,
            payload.followers,
            detected_at=run_ts,
            db_path=db_path,
        )
        g_stats = repo.replace_snapshot_members(
            "following",
            account_id,
            payload.snapshot_date,
            payload.following,
            detected_at=run_ts,
            db_path=db_path,
        )
        repo.upsert_snapshot(
            account_id=account_id,
            snapshot_date=payload.snapshot_date,
            followers_count=f_stats["saved_count"],
            following_count=g_stats["saved_count"],
            source_type=payload.source_type,
            notes=payload.notes,
            db_path=db_path,
        )

        # Compare against the most recent snapshot strictly before this date.
        prev_snap = repo.get_previous_snapshot(
            account_id,
            payload.snapshot_date,
            db_path=db_path,
        )

        if prev_snap is None:
            is_baseline = True
            prev_date: str | None = None
            changes_computed = 0
            new_inserted = 0
            summary_counts = {
                "new_follower": 0,
                "lost_follower": 0,
                "new_following": 0,
                "unfollowed": 0,
            }
            log_msg = (
                f"Baseline snapshot saved for @{payload.account_username} on "
                f"{payload.snapshot_date} ({payload.source_type}): "
                f"{f_stats['saved_count']} followers, {g_stats['saved_count']} following."
            )
        else:
            is_baseline = False
            prev_date = str(prev_snap["snapshot_date"])
            prev_followers = repo.get_snapshot_members(
                "followers", account_id, prev_date, db_path=db_path
            )
            prev_following = repo.get_snapshot_members(
                "following", account_id, prev_date, db_path=db_path
            )
            diff = compute_snapshot_diff(
                account_id=account_id,
                previous_snapshot_date=prev_date,
                current_snapshot_date=payload.snapshot_date,
                previous_followers=prev_followers,
                current_followers=payload.followers,
                previous_following=prev_following,
                current_following=payload.following,
                source_type=payload.source_type,
                detected_at=run_ts,
                actual_event_times=payload.actual_event_times,
            )
            records = diff.to_change_records()
            changes_computed = len(records)
            new_inserted = repo.insert_changes_idempotent(records, db_path=db_path)
            summary_counts = diff.summary_counts()
            log_msg = (
                f"Snapshot {payload.snapshot_date} vs {prev_date} for @{payload.account_username} "
                f"({payload.source_type}): {new_inserted} new changes recorded "
                f"({changes_computed - new_inserted} duplicates skipped)."
            )

        # A backdated or corrected snapshot can change both adjacent intervals.
        # Replay the account so obsolete events are removed and later diffs repaired.
        reconciled_inserted = recompute_all_diffs_for_account(
            account_id, db_path=db_path, detected_at=run_ts
        )

        rows_processed = f_stats["saved_count"] + g_stats["saved_count"]
        repo.touch_account_last_checked(account_id, checked_at=run_ts, db_path=db_path)
        repo.log_event(
            status="success",
            message=log_msg,
            rows_processed=rows_processed,
            account_id=account_id,
            run_time=run_ts,
            db_path=db_path,
            source_type=payload.source_type,
        )

        dupes_removed = (
            int(payload.metadata.get("followers_duplicates_removed", 0))
            + int(payload.metadata.get("following_duplicates_removed", 0))
            + f_stats["duplicates_removed"]
            + g_stats["duplicates_removed"]
        )
        rejected = list(
            dict.fromkeys(
                [
                    *payload.metadata.get("followers_rejected", []),
                    *payload.metadata.get("following_rejected", []),
                    *f_stats["rejected"],
                    *g_stats["rejected"],
                ]
            )
        )

        return IngestionResult(
            account_id=account_id,
            account_username=payload.account_username,
            snapshot_date=payload.snapshot_date,
            previous_snapshot_date=prev_date,
            source_type=payload.source_type,
            followers_saved=f_stats["saved_count"],
            following_saved=g_stats["saved_count"],
            duplicates_removed=dupes_removed,
            rejected_usernames=rejected,
            is_baseline=is_baseline,
            changes_computed=changes_computed,
            new_changes_inserted=new_inserted,
            duplicates_skipped=changes_computed - new_inserted,
            summary_counts=summary_counts,
            detected_at=run_ts,
            reconciled_changes_inserted=reconciled_inserted,
        )
    except Exception as exc:
        repo.log_event(
            status="error",
            message=f"Snapshot ingestion failed for @{payload.account_username} ({payload.snapshot_date}): {exc}",
            rows_processed=0,
            account_id=account_id,
            run_time=run_ts,
            db_path=db_path,
        )
        raise


def recompute_all_diffs_for_account(
    account_id: int,
    db_path: Path | None = None,
    detected_at: str | None = None,
) -> int:
    init_db(db_path)
    with atomic_write(db_path):
        return _recompute_all_diffs_for_account(account_id, db_path, detected_at)


def _recompute_all_diffs_for_account(
    account_id: int,
    db_path: Path | None,
    detected_at: str | None,
) -> int:
    """Reconcile events with consecutive snapshots, including backdated corrections."""
    snapshots = repo.list_snapshots(account_id=account_id, ascending=True, db_path=db_path)
    run_ts = detected_at or utc_now_iso()
    records = []
    for idx in range(1, len(snapshots)):
        prev_snap = snapshots[idx - 1]
        curr_snap = snapshots[idx]
        if (prev_snap["source_type"] == "demo_simulation") != (curr_snap["source_type"] == "demo_simulation"):
            continue
        prev_date = str(prev_snap["snapshot_date"])
        curr_date = str(curr_snap["snapshot_date"])

        diff = compute_snapshot_diff(
            account_id=account_id,
            previous_snapshot_date=prev_date,
            current_snapshot_date=curr_date,
            previous_followers=repo.get_snapshot_members("followers", account_id, prev_date, db_path=db_path),
            current_followers=repo.get_snapshot_members("followers", account_id, curr_date, db_path=db_path),
            previous_following=repo.get_snapshot_members("following", account_id, prev_date, db_path=db_path),
            current_following=repo.get_snapshot_members("following", account_id, curr_date, db_path=db_path),
            source_type=str(curr_snap["source_type"]),
            detected_at=run_ts,
        )
        records.extend(diff.to_change_records())

    repo.remove_stale_changes(account_id, records, db_path=db_path)
    total_inserted = repo.insert_changes_idempotent(records, db_path=db_path)

    repo.log_event(
        status="success",
        message=f"Recomputed diffs across {len(snapshots)} snapshots: {total_inserted} new changes inserted.",
        rows_processed=len(snapshots),
        account_id=account_id,
        run_time=run_ts,
        db_path=db_path,
    )
    return total_inserted


def seed_demo_data(
    account_input: str = "@instatrack_demo",
    display_name: str = "InstaTrack Demo Profile (Illustrative)",
    days: int = 12,
    end_date: str | date | None = None,
    db_path: Path | None = None,
) -> list[IngestionResult]:
    """Seed clearly labeled illustrative demo snapshots for testing the full dashboard."""
    demo_collector = DemoSimulationCollector()
    target_end = end_date or date.today()
    payloads = demo_collector.generate_series(
        account_username=account_input,
        end_date=target_end,
        days=days,
    )
    return [
        ingest_snapshot(
            payload,
            auto_create_account=True,
            display_name=display_name,
            db_path=db_path,
        )
        for payload in payloads
    ]
