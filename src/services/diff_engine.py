"""Deterministic, idempotent snapshot change detection engine.

Set-difference rules:
    - new_followers  = current_followers  - previous_followers
    - lost_followers = previous_followers - current_followers
    - new_following  = current_following  - previous_following
    - unfollowed     = previous_following - current_following
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from src.config import SOURCE_TYPES
from src.db.database import utc_now_iso
from src.utils.validators import normalize_username_list, validate_iso_date


@dataclass(frozen=True)
class SnapshotDiffResult:
    """Computed username differences between two snapshots for one account."""

    account_id: int
    previous_snapshot_date: str
    current_snapshot_date: str
    detected_at: str
    source_type: str
    new_followers: list[str]
    lost_followers: list[str]
    new_following: list[str]
    unfollowed: list[str]
    actual_event_times: dict[tuple[str, str], str] = field(default_factory=dict)

    @property
    def total_changes(self) -> int:
        return (
            len(self.new_followers)
            + len(self.lost_followers)
            + len(self.new_following)
            + len(self.unfollowed)
        )

    def summary_counts(self) -> dict[str, int]:
        """Return compact counts keyed by canonical change_type."""
        return {
            "new_follower": len(self.new_followers),
            "lost_follower": len(self.lost_followers),
            "new_following": len(self.new_following),
            "unfollowed": len(self.unfollowed),
        }

    def to_change_records(self) -> list[dict[str, Any]]:
        """Serialize diff items into records matching the ``changes`` table schema."""
        groups: tuple[tuple[str, str, list[str]], ...] = (
            ("new_follower", "follower", self.new_followers),
            ("lost_follower", "follower", self.lost_followers),
            ("new_following", "following", self.new_following),
            ("unfollowed", "following", self.unfollowed),
        )
        records: list[dict[str, Any]] = []
        for change_type, relation, usernames in groups:
            for uname in usernames:
                # Only populate actual_event_time for gain events when the source
                # explicitly supplied a timestamp; never fabricate event timestamps.
                actual_time: str | None = None
                if change_type in {"new_follower", "new_following"}:
                    actual_time = self.actual_event_times.get((relation, uname))

                records.append(
                    {
                        "account_id": self.account_id,
                        "change_type": change_type,
                        "username": uname,
                        "previous_snapshot_date": self.previous_snapshot_date,
                        "current_snapshot_date": self.current_snapshot_date,
                        "detected_at": self.detected_at,
                        "actual_event_time": actual_time,
                        "source_type": self.source_type,
                    }
                )
        return records


def compute_snapshot_diff(
    *,
    account_id: int,
    previous_snapshot_date: str,
    current_snapshot_date: str,
    previous_followers: Iterable[str],
    current_followers: Iterable[str],
    previous_following: Iterable[str],
    current_following: Iterable[str],
    source_type: str,
    detected_at: str | None = None,
    actual_event_times: Mapping[tuple[str, str], str] | None = None,
) -> SnapshotDiffResult:
    """Compute normalized set differences between previous and current snapshots."""
    if source_type not in SOURCE_TYPES:
        raise ValueError(f"Unsupported source_type '{source_type}'.")

    prev_iso = validate_iso_date(previous_snapshot_date)
    curr_iso = validate_iso_date(current_snapshot_date)
    if curr_iso <= prev_iso:
        raise ValueError(
            f"current_snapshot_date ({curr_iso}) must be after "
            f"previous_snapshot_date ({prev_iso})."
        )

    prev_f = set(normalize_username_list(previous_followers).usernames)
    curr_f = set(normalize_username_list(current_followers).usernames)
    prev_g = set(normalize_username_list(previous_following).usernames)
    curr_g = set(normalize_username_list(current_following).usernames)

    return SnapshotDiffResult(
        account_id=account_id,
        previous_snapshot_date=prev_iso,
        current_snapshot_date=curr_iso,
        detected_at=detected_at or utc_now_iso(),
        source_type=source_type,
        new_followers=sorted(curr_f - prev_f),
        lost_followers=sorted(prev_f - curr_f),
        new_following=sorted(curr_g - prev_g),
        unfollowed=sorted(prev_g - curr_g),
        actual_event_times=dict(actual_event_times) if actual_event_times else {},
    )
