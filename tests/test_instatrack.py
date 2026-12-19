"""End-to-end unit & integration test suite for InstaTrack (Parts 1-10)."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from src.collectors import (
    AuthorizedApiCollector,
    DemoSimulationCollector,
    ManualFileCollector,
    SnapshotPayload,
)
from src.db import repositories as repo
from src.db.database import connect, get_health_summary, init_db
from src.services.diff_engine import compute_snapshot_diff
from src.services.ingestion import ingest_snapshot, seed_demo_data
from src.services.notifications import (
    NotificationConfig,
    build_summary_message,
    send_notification,
)
from src.utils.validators import (
    normalize_username_list,
    parse_instagram_input,
    validate_iso_date,
)


class InstaTrackTestSuite(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp_dir.name) / "test_instatrack.db"
        init_db(self.db_path)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_schema_health_and_constraints(self) -> None:
        health = get_health_summary(self.db_path)
        self.assertTrue(health["ok"])
        self.assertEqual(health["tables_present"], 7)

        conn = connect(self.db_path)
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    """
                    INSERT INTO snapshots (
                        account_id, snapshot_date, followers_count, following_count,
                        source_type, created_at
                    ) VALUES (999, '2026-12-19', 1, 1, 'manual_csv', '2026-12-19T00:00:00+00:00')
                    """
                )
        finally:
            conn.close()

    def test_validators(self) -> None:
        parsed = parse_instagram_input("https://www.instagram.com/Creator.One/?igsh=xyz")
        self.assertEqual(parsed.username, "creator.one")
        self.assertEqual(parsed.profile_url, "https://www.instagram.com/creator.one/")

        for bad in ("https://example.com/user", "https://instagram.com/reel/abc/", "bad..dot", "a" * 31):
            with self.assertRaises(ValueError):
                parse_instagram_input(bad)

        batch = normalize_username_list(["@Alice", "alice", "BOB", "bad..name"])
        self.assertEqual(batch.usernames, ["alice", "bob"])
        self.assertEqual(batch.duplicates_removed, 1)
        self.assertEqual(batch.rejected, ["bad..name"])
        self.assertEqual(validate_iso_date("2026-12-19"), "2026-12-19")

    def test_collectors_and_honest_api_boundary(self) -> None:
        manual = ManualFileCollector()
        csv_p = manual.collect(
            "demo_user",
            "2026-12-19",
            content="followers,following\n@One,Two\none,bad..x\n",
            file_format="csv",
        )
        self.assertEqual(csv_p.followers, ["one"])
        self.assertEqual(csv_p.following, ["two"])

        meta_json = json.dumps(
            {
                "relationships_followers": [
                    {"string_list_data": [{"value": "FanA", "timestamp": 1700000000}]}
                ],
                "relationships_following": [],
            }
        )
        meta_p = manual.collect("demo_user", "2026-12-19", content=meta_json, file_format="json")
        self.assertIn(("follower", "fana"), meta_p.actual_event_times)

        auth = AuthorizedApiCollector()
        with self.assertRaises(NotImplementedError):
            auth.collect("any_public_user", "2026-12-19")

        demo = DemoSimulationCollector().collect("demo_user", "2026-12-19")
        self.assertTrue(demo.is_illustrative)
        self.assertEqual(demo.source_type, "demo_simulation")

    def test_diff_and_idempotent_ingestion(self) -> None:
        diff = compute_snapshot_diff(
            account_id=1,
            previous_snapshot_date="2026-12-18",
            current_snapshot_date="2026-12-19",
            previous_followers=["a", "b"],
            current_followers=["b", "c"],
            previous_following=["x"],
            current_following=["y"],
            source_type="manual_csv",
        )
        self.assertEqual(diff.new_followers, ["c"])
        self.assertEqual(diff.lost_followers, ["a"])
        self.assertEqual(diff.new_following, ["y"])
        self.assertEqual(diff.unfollowed, ["x"])

        r1 = ingest_snapshot(
            SnapshotPayload("creator", "2026-12-18", "manual_csv", ["a", "b"], ["x"]),
            db_path=self.db_path,
        )
        self.assertTrue(r1.is_baseline)

        day2 = SnapshotPayload("creator", "2026-12-19", "manual_csv", ["b", "c"], ["y"])
        r2 = ingest_snapshot(day2, db_path=self.db_path)
        self.assertEqual(r2.new_changes_inserted, 4)

        r2_dup = ingest_snapshot(day2, db_path=self.db_path)
        self.assertEqual(r2_dup.new_changes_inserted, 0)
        self.assertEqual(r2_dup.duplicates_skipped, 4)

    def test_notifications_dry_run_fallback(self) -> None:
        seed_demo_data("@demo_alerts", days=5, end_date="2026-12-19", db_path=self.db_path)
        msg, count = build_summary_message("@demo_alerts", db_path=self.db_path)
        self.assertGreater(count, 0)
        self.assertIn("Demo / illustrative data", msg)

        empty_cfg = NotificationConfig()
        outcome = send_notification(
            msg,
            requested_channel="email",
            config=empty_cfg,
            db_path=self.db_path,
        )
        self.assertEqual(outcome["mode"], "dry_run")
        self.assertEqual(outcome["channel"], "dry_run")
        self.assertEqual(len(repo.list_notifications(db_path=self.db_path)), 1)

    def test_backdated_and_corrected_snapshots_reconcile_intervals(self) -> None:
        def save(day: str, followers: list[str]) -> None:
            ingest_snapshot(
                SnapshotPayload("creator", day, "manual_csv", followers, []),
                detected_at="2026-12-20T12:00:00+00:00",
                db_path=self.db_path,
            )

        save("2026-12-18", ["@Alice"])
        save("2026-12-20", ["Carol"])
        save("2026-12-19", [" Bob "])
        events = repo.list_changes(db_path=self.db_path)
        self.assertEqual(len(events), 4)
        self.assertTrue(all(
            (e["previous_snapshot_date"], e["current_snapshot_date"])
            != ("2026-12-18", "2026-12-20") for e in events
        ))
        self.assertTrue(all(e["detected_at"] == "2026-12-20T12:00:00+00:00" for e in events))

        save("2026-12-19", ["carol"])
        events = repo.list_changes(db_path=self.db_path)
        self.assertEqual(
            {(e["change_type"], e["username"], e["current_snapshot_date"]) for e in events},
            {("lost_follower", "alice", "2026-12-19"), ("new_follower", "carol", "2026-12-19")},
        )
        save("2026-12-19", ["carol"])
        self.assertEqual(len(repo.list_changes(db_path=self.db_path)), 2)


    def test_multiple_accounts_keep_separate_history(self) -> None:
        for account, follower in (("alpha", "alice"), ("beta", "bob")):
            ingest_snapshot(SnapshotPayload(account, "2026-01-01", "manual_csv", [], []),
                            db_path=self.db_path)
            ingest_snapshot(SnapshotPayload(account, "2026-01-02", "manual_csv", [follower], []),
                            db_path=self.db_path)
        for account, follower in (("alpha", "alice"), ("beta", "bob")):
            account_row = repo.get_account_by_username(account, db_path=self.db_path)
            assert account_row is not None
            account_id = account_row["id"]
            events = repo.list_changes(account_id=account_id, db_path=self.db_path)
            self.assertEqual([e["username"] for e in events], [follower])

    def test_invalid_csv_and_missing_account(self) -> None:
        for content in ("", "wrong,headers\na,b\n", "followers,following\n"):
            with self.assertRaises(ValueError):
                ManualFileCollector().collect("creator", "2026-01-01",
                                              content=content, file_format="csv")
        with self.assertRaises(ValueError):
            build_summary_message("missing_account", db_path=self.db_path)
        with self.assertRaises(ValueError):
            ingest_snapshot(SnapshotPayload("missing_account", "2026-01-01", "manual_csv", [], []),
                            auto_create_account=False, db_path=self.db_path)

    def test_notification_deduplication(self) -> None:
        cfg = NotificationConfig()
        first = send_notification("same alert", config=cfg, db_path=self.db_path)
        second = send_notification("same alert", config=cfg, db_path=self.db_path)
        self.assertEqual(first["mode"], "dry_run")
        self.assertEqual(second["mode"], "duplicate")
        self.assertEqual(first["record"]["id"], second["record"]["id"])
        self.assertEqual(len(repo.list_notifications(db_path=self.db_path)), 1)

    def test_backup_is_readable(self) -> None:
        from src.db.database import backup_bytes
        repo.add_account("backup_test", db_path=self.db_path)
        conn = sqlite3.connect(":memory:")
        try:
            conn.deserialize(backup_bytes(self.db_path))
            self.assertEqual(conn.execute("SELECT username FROM accounts").fetchone()[0], "backup_test")
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main()
