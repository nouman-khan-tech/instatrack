import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch

from src.collectors.live_instagram import (
    LiveUnavailable,
    fetch_api,
    fetch_public_profile,
    parse_public_html,
)
from src.config import SCHEMA_PATH, SOURCE_LABELS
from src.db.database import init_db
from src.services.live_monitor import latest_observation, observe
from src.utils.validators import parse_instagram_input


class LiveTests(unittest.TestCase):
    def test_url_and_public_html(self):
        self.assertEqual(parse_instagram_input("https://www.instagram.com/NASA/").username, "nasa")
        user = {"username": "nasa", "is_private": False, "follower_count": 100,
                "following_count": 4, "media_count": 8, "biography": "Space"}
        html = '<script type="application/json">' + json.dumps({"user": user}) + "</script>"
        p = parse_public_html(html, "nasa")
        self.assertEqual((p.followers, p.following, p.bio, p.source_type), (100, 4, "Space", "live_public"))
        self.assertIn(p.source_type, SOURCE_LABELS)

    def test_private_blocked_and_rate_limited(self):
        with self.assertRaises(LiveUnavailable):
            parse_public_html('<script type="application/json">{"username":"nasa","is_private":true}</script>', "nasa")
        with self.assertRaises(LiveUnavailable):
            parse_public_html("<html>Login required</html>", "nasa")
        with patch("src.collectors.live_instagram.requests.request", return_value=Mock(status_code=429)):
            with self.assertRaisesRegex(LiveUnavailable, "Rate limited"):
                fetch_public_profile("@nasa")

    def test_partial_lists_never_create_snapshot(self):
        data = {"username": "nasa", "private": False, "followersCount": 10,
                "followsCount": 2, "followersList": ["alice"], "followingList": ["bob"],
                "followersHasMore": True, "followingHasMore": False}
        with patch("src.collectors.live_instagram._setting", return_value="test"), patch(
            "src.collectors.live_instagram._request", return_value=Mock(json=lambda: [data])
        ):
            profile, snapshot = fetch_api("nasa", "apify", lists=True)
        self.assertEqual(profile.source_type, "third_party_api")
        self.assertIsNone(snapshot)

    def test_observation_persists_without_fabricating_lists(self):
        html = '<script type="application/json">{"username":"nasa","is_private":false,"follower_count":42}</script>'
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "test.db"
            with patch("src.collectors.live_instagram.requests.request",
                       return_value=Mock(status_code=200, text=html)):
                _, saved, _ = observe("@nasa", "public_page", daily=True, db_path=db)
            self.assertFalse(saved)
            observation = latest_observation("nasa", db)
            assert observation is not None
            self.assertEqual(observation["profile"]["followers"], 42)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 0)

    def test_existing_database_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            db = Path(directory) / "old.db"
            old = SCHEMA_PATH.read_text(encoding="utf-8").replace(", 'live_public', 'third_party_api'", "")
            with closing(sqlite3.connect(db)) as conn:
                conn.executescript(old)
                conn.execute("INSERT INTO accounts VALUES (1,'nasa','https://www.instagram.com/nasa/',NULL,'active','2026-01-01',NULL)")
                conn.execute("INSERT INTO snapshots VALUES (1,1,'2026-01-01',0,0,'manual_csv',NULL,'2026-01-01')")
                conn.commit()
            init_db(db)
            with closing(sqlite3.connect(db)) as conn:
                self.assertEqual(conn.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0], 1)
                conn.execute("UPDATE snapshots SET source_type='third_party_api'")
