"""Centralized configuration and compliance constants for InstaTrack."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "instatrack.db"
SCHEMA_PATH = Path(__file__).resolve().parent / "db" / "schema.sql"


# Canonical source types for strict data provenance tracking.
SOURCE_TYPES: tuple[str, ...] = (
    "manual_csv",
    "manual_json",
    "authorized_export",
    "demo_simulation",
    "live_public",
    "third_party_api",
)

SOURCE_LABELS: dict[str, str] = {
    "live_public": "Instagram public page",
    "third_party_api": "Third-party API",
    "manual_csv": "Manual CSV import",
    "manual_json": "Manual JSON import",
    "authorized_export": "Authorized API / Meta export",
    "demo_simulation": "Demo / illustrative data",
}

SOURCE_BADGE_COLORS: dict[str, str] = {
    "live_public": "blue",
    "third_party_api": "violet",
    "manual_csv": "blue",
    "manual_json": "blue",
    "authorized_export": "green",
    "demo_simulation": "orange",
}

# Canonical change types produced by the snapshot diff engine.
CHANGE_TYPES: tuple[str, ...] = (
    "new_follower",
    "lost_follower",
    "new_following",
    "unfollowed",
)

ACCOUNT_STATUSES: tuple[str, ...] = (
    "active",
    "paused",
    "archived",
)

EXPECTED_TABLES: tuple[str, ...] = (
    "accounts",
    "snapshots",
    "followers",
    "following",
    "changes",
    "monitoring_logs",
    "notifications",
)


@dataclass(frozen=True)
class AppSettings:
    """Immutable runtime settings loaded from environment variables."""

    app_name: str = "InstaTrack"
    app_tagline: str = "Instagram public account monitoring"
    database_url: str = os.getenv("INSTA_DATABASE_URL", "")
    db_path: Path = Path(os.getenv("INSTA_DB_PATH", str(DEFAULT_DB_PATH)))
    default_source_type: str = os.getenv("INSTA_DEFAULT_SOURCE", "demo_simulation")
    enable_demo_mode: bool = os.getenv("INSTA_DEMO_MODE", "true").lower() in {
        "1",
        "true",
        "yes",
    }

    @property
    def db_backend(self) -> str:
        """Report the active database engine for transparent diagnostics."""
        if self.database_url.startswith(("postgres://", "postgresql://")):
            return "postgresql"
        return "sqlite"


def get_settings() -> AppSettings:
    """Return runtime settings from the current environment."""
    return AppSettings()
