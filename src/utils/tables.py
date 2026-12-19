"""Shared formatting helpers for change-event tables and CSV downloads."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pandas as pd

from src.config import SOURCE_LABELS

CHANGE_EVENT_LABELS: dict[str, str] = {
    "new_follower": "New follower",
    "lost_follower": "Lost follower",
    "new_following": "New following",
    "unfollowed": "Unfollowed",
}


def format_changes_dataframe(records: list[dict[str, Any]]) -> pd.DataFrame:
    """Transform raw ``changes`` repository rows into a clean display & export DataFrame."""
    if not records:
        return pd.DataFrame(
            columns=[
                "Event",
                "Monitored account",
                "Username",
                "Previous snapshot date",
                "Current snapshot date",
                "Actual event time",
                "Detected at (UTC)",
                "Source",
            ]
        )
    return pd.DataFrame(
        [
            {
                "Event": CHANGE_EVENT_LABELS.get(str(r["change_type"]), r["change_type"]),
                "Monitored account": f"@{r['account_username']}",
                "Username": f"@{r['username']}",
                "Previous snapshot date": r["previous_snapshot_date"],
                "Current snapshot date": r["current_snapshot_date"],
                "Actual event time": r["actual_event_time"] or "Unknown (snapshot diff)",
                "Detected at (UTC)": r["detected_at"],
                "Source": SOURCE_LABELS.get(str(r["source_type"]), r["source_type"]),
            }
            for r in records
        ]
    )


def default_date_bounds(days: int = 30) -> tuple[date, date]:
    """Return default ``(start_date, end_date)`` window."""
    today = date.today()
    return today - timedelta(days=days), today


def changes_csv(records: list[dict[str, Any]]) -> bytes:
    """Export canonical fields with spreadsheet formula protection."""
    columns = ("account_username", "change_type", "username", "previous_snapshot_date",
               "current_snapshot_date", "detected_at", "actual_event_time", "source_type")
    frame = pd.DataFrame(records, columns=columns).fillna("")
    for col in columns:
        frame[col] = frame[col].map(
            lambda value: "'" + value if isinstance(value, str) and
            value.lstrip().startswith(("=", "+", "-", "@", "\t", "\r")) else value
        )
    return frame.to_csv(index=False).encode("utf-8")
