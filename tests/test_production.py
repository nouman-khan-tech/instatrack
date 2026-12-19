import csv
import io
import sqlite3
from contextlib import closing
from unittest.mock import Mock, patch

import pytest
import requests

from src.collectors.base import SnapshotPayload
from src.collectors.csv_json import ManualFileCollector
from src.collectors.live_instagram import LiveUnavailable, fetch_public_profile
from src.db import repositories as repo
from src.db.database import backup_bytes, export_bundle
from src.services.ingestion import ingest_snapshot
from src.services.notifications import NotificationConfig, send_notification
from src.utils.tables import changes_csv
from src.utils.validators import parse_instagram_input


def test_public_failures():
    for raw in ("https://example.org/user", "https://instagram.com/p/abc/", "@bad..name"):
        with pytest.raises(ValueError):
            parse_instagram_input(raw)
    for status in (404, 429, 503):
        with patch("src.collectors.live_instagram.requests.request", return_value=Mock(status_code=status)):
            with pytest.raises(LiveUnavailable):
                fetch_public_profile("nasa")
    with patch("src.collectors.live_instagram.requests.request", side_effect=requests.Timeout()):
        with pytest.raises(LiveUnavailable, match="Network"):
            fetch_public_profile("nasa")


def test_invalid_import_cannot_erase_history(tmp_path):
    db = tmp_path / "test.db"
    ingest_snapshot(SnapshotPayload("creator", "2026-01-01", "manual_csv", ["alice"], ["bob"]), db_path=db)
    collector = ManualFileCollector()
    for content in ("followers,following\n", "followers\nalice\n", "followers,following\nbad..name,bob\n"):
        with pytest.raises(ValueError):
            payload = collector.collect("creator", "2026-01-01", content=content, file_format="csv")
            ingest_snapshot(payload, db_path=db)
    assert repo.get_snapshot_members("followers", 1, "2026-01-01", db) == {"alice"}
    with pytest.raises(ValueError, match="Demo"):
        ingest_snapshot(SnapshotPayload("creator", "2026-01-02", "demo_simulation", [], []), db_path=db)


def test_backup_export_and_delete(tmp_path):
    db = tmp_path / "test.db"
    for name in ("alpha", "beta"):
        ingest_snapshot(SnapshotPayload(name, "2026-01-01", "manual_csv", [name], []), db_path=db)
    assert len(export_bundle(db)["followers"]) == 2
    with closing(sqlite3.connect(":memory:")) as conn:
        conn.deserialize(backup_bytes(db))
        assert conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 2
    repo.clear_all_data(db)
    assert all(not rows for key, rows in export_bundle(db).items()
               if key not in ("exported_at", "schema_version"))


def test_export_and_notification_dedupe(tmp_path):
    db = tmp_path / "test.db"
    first = send_notification("alert", config=NotificationConfig(), db_path=db)
    second = send_notification("alert", config=NotificationConfig(), db_path=db)
    assert first["mode"] == "dry_run" and second["mode"] == "duplicate"
    data = changes_csv([{"account_username": "creator", "change_type": "new_follower",
                         "username": "=1+1", "source_type": "manual_csv"}])
    row = next(csv.DictReader(io.StringIO(data.decode())))
    assert row["username"] == "'=1+1"
    assert row["source_type"] == "manual_csv"
    assert "detected_at" in row


def test_failed_ingestion_rolls_back_members(tmp_path):
    db = tmp_path / "test.db"
    original = SnapshotPayload("creator", "2026-01-01", "manual_csv", ["alice"], ["bob"])
    ingest_snapshot(original, db_path=db)
    replace = repo.replace_snapshot_members

    def fail_following(table, *args, **kwargs):
        if table == "following":
            raise RuntimeError("simulated failure")
        return replace(table, *args, **kwargs)

    with patch.object(repo, "replace_snapshot_members", side_effect=fail_following):
        with pytest.raises(RuntimeError):
            ingest_snapshot(SnapshotPayload("creator", "2026-01-01", "manual_csv", ["carol"], []), db_path=db)
    assert repo.get_snapshot_members("followers", 1, "2026-01-01", db) == {"alice"}
    assert repo.get_snapshot_members("following", 1, "2026-01-01", db) == {"bob"}
