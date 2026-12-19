"""Repository / CRUD layer for all InstaTrack database tables.

All queries are strictly parameterized and keep SQLite-specific syntax minimal
(`INSERT OR IGNORE` / `ON CONFLICT`) so migrating to PostgreSQL remains clean.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

from src.config import ACCOUNT_STATUSES, CHANGE_TYPES, SOURCE_TYPES
from src.db.database import db_session, init_db, utc_now_iso
from src.utils.validators import (
    normalize_username_list,
    parse_instagram_input,
    validate_iso_date,
)

ALLOWED_MEMBER_TABLES: frozenset[str] = frozenset({"followers", "following"})
ALLOWED_LOG_STATUSES: frozenset[str] = frozenset({"success", "warning", "error", "skipped"})
ALLOWED_NOTIFICATION_CHANNELS: frozenset[str] = frozenset({"email", "telegram", "dry_run"})
ALLOWED_NOTIFICATION_TYPES: frozenset[str] = frozenset((*CHANGE_TYPES, "summary"))


def _row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


# ---------------------------------------------------------------------------
# Accounts CRUD
# ---------------------------------------------------------------------------


def add_account(
    profile_input: str,
    display_name: str | None = None,
    status: str = "active",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Validate and register a new monitored public Instagram account."""
    if status not in ACCOUNT_STATUSES:
        raise ValueError(f"Invalid account status '{status}'.")

    parsed = parse_instagram_input(profile_input)
    clean_display = (display_name or "").strip() or None
    now = utc_now_iso()

    init_db(db_path)
    with db_session(db_path) as conn:
        try:
            cursor = conn.execute(
                """
                INSERT INTO accounts (username, profile_url, display_name, status, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (parsed.username, parsed.profile_url, clean_display, status, now),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError(f"Account '@{parsed.username}' is already being monitored.") from exc

        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (cursor.lastrowid,)).fetchone()
        assert row is not None
        return dict(row)


def get_account_by_id(account_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Fetch a monitored account by numeric ID."""
    init_db(db_path)
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    return _row_to_dict(row)


def get_account_by_username(username: str, db_path: Path | None = None) -> dict[str, Any] | None:
    """Fetch a monitored account by username or profile URL."""
    parsed = parse_instagram_input(username)
    init_db(db_path)
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM accounts WHERE username = ?",
            (parsed.username,),
        ).fetchone()
    return _row_to_dict(row)


def list_accounts(
    status: str | None = None,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """List monitored accounts ordered alphabetically by username."""
    init_db(db_path)
    query = "SELECT * FROM accounts"
    params: list[Any] = []
    if status is not None:
        if status not in ACCOUNT_STATUSES:
            raise ValueError(f"Invalid status filter '{status}'.")
        query += " WHERE status = ?"
        params.append(status)
    query += " ORDER BY username ASC"

    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def update_account_status(
    account_id: int,
    status: str,
    db_path: Path | None = None,
) -> bool:
    """Update an account's monitoring status. Returns True if a row changed."""
    if status not in ACCOUNT_STATUSES:
        raise ValueError(f"Invalid account status '{status}'.")

    init_db(db_path)
    with db_session(db_path) as conn:
        cursor = conn.execute(
            "UPDATE accounts SET status = ? WHERE id = ?",
            (status, account_id),
        )
        return cursor.rowcount > 0


def touch_account_last_checked(
    account_id: int,
    checked_at: str | None = None,
    db_path: Path | None = None,
) -> None:
    """Update an account's last_checked_at timestamp."""
    ts = checked_at or utc_now_iso()
    init_db(db_path)
    with db_session(db_path) as conn:
        conn.execute(
            "UPDATE accounts SET last_checked_at = ? WHERE id = ?",
            (ts, account_id),
        )


def delete_account(account_id: int, db_path: Path | None = None) -> bool:
    """Delete an account and cascade-delete its snapshots, members, and changes."""
    init_db(db_path)
    with db_session(db_path) as conn:
        cursor = conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Snapshots CRUD
# ---------------------------------------------------------------------------


def upsert_snapshot(
    account_id: int,
    snapshot_date: str,
    followers_count: int,
    following_count: int,
    source_type: str,
    notes: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Insert or update the canonical snapshot header for (account_id, snapshot_date)."""
    iso_date = validate_iso_date(snapshot_date)
    if source_type not in SOURCE_TYPES:
        raise ValueError(f"Invalid source_type '{source_type}'.")
    if followers_count < 0 or following_count < 0:
        raise ValueError("Follower and following counts cannot be negative.")

    now = utc_now_iso()
    init_db(db_path)
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT INTO snapshots (
                account_id, snapshot_date, followers_count, following_count,
                source_type, notes, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (account_id, snapshot_date) DO UPDATE SET
                followers_count = excluded.followers_count,
                following_count = excluded.following_count,
                source_type     = excluded.source_type,
                notes           = excluded.notes,
                created_at      = excluded.created_at
            """,
            (account_id, iso_date, followers_count, following_count, source_type, notes, now),
        )
        row = conn.execute(
            "SELECT * FROM snapshots WHERE account_id = ? AND snapshot_date = ?",
            (account_id, iso_date),
        ).fetchone()
        assert row is not None
        return dict(row)


def get_snapshot(
    account_id: int,
    snapshot_date: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Fetch a single snapshot header by account and date."""
    iso_date = validate_iso_date(snapshot_date)
    init_db(db_path)
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM snapshots WHERE account_id = ? AND snapshot_date = ?",
            (account_id, iso_date),
        ).fetchone()
    return _row_to_dict(row)


def get_latest_snapshot(account_id: int, db_path: Path | None = None) -> dict[str, Any] | None:
    """Fetch the most recent snapshot for an account."""
    init_db(db_path)
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM snapshots
            WHERE account_id = ?
            ORDER BY snapshot_date DESC
            LIMIT 1
            """,
            (account_id,),
        ).fetchone()
    return _row_to_dict(row)


def get_previous_snapshot(
    account_id: int,
    before_date: str,
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    """Fetch the latest snapshot strictly before ``before_date``."""
    iso_date = validate_iso_date(before_date)
    init_db(db_path)
    with db_session(db_path) as conn:
        row = conn.execute(
            """
            SELECT * FROM snapshots
            WHERE account_id = ? AND snapshot_date < ?
            ORDER BY snapshot_date DESC
            LIMIT 1
            """,
            (account_id, iso_date),
        ).fetchone()
    return _row_to_dict(row)


def list_snapshots(
    account_id: int | None = None,
    ascending: bool = False,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """List snapshots, optionally filtered to a single account."""
    init_db(db_path)
    direction = "ASC" if ascending else "DESC"
    query = "SELECT * FROM snapshots"
    params: list[Any] = []
    if account_id is not None:
        query += " WHERE account_id = ?"
        params.append(account_id)
    query += f" ORDER BY snapshot_date {direction}, id {direction}"

    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Followers & Following Membership
# ---------------------------------------------------------------------------


def replace_snapshot_members(
    table_name: str,
    account_id: int,
    snapshot_date: str,
    raw_usernames: Iterable[str],
    detected_at: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Replace the follower or following username set for a specific snapshot date."""
    if table_name not in ALLOWED_MEMBER_TABLES:
        raise ValueError(f"Unsupported member table '{table_name}'.")

    iso_date = validate_iso_date(snapshot_date)
    ts = detected_at or utc_now_iso()
    cleaned = normalize_username_list(raw_usernames)

    init_db(db_path)
    with db_session(db_path) as conn:
        conn.execute(
            f"DELETE FROM {table_name} WHERE account_id = ? AND snapshot_date = ?",
            (account_id, iso_date),
        )
        if cleaned.usernames:
            conn.executemany(
                f"""
                INSERT INTO {table_name} (account_id, snapshot_date, username, detected_at)
                VALUES (?, ?, ?, ?)
                """,
                [(account_id, iso_date, u, ts) for u in cleaned.usernames],
            )

    return {
        "saved_count": len(cleaned.usernames),
        "duplicates_removed": cleaned.duplicates_removed,
        "rejected": cleaned.rejected,
    }


def get_snapshot_members(
    table_name: str,
    account_id: int,
    snapshot_date: str,
    db_path: Path | None = None,
) -> set[str]:
    """Return the normalized username set for a given account snapshot."""
    if table_name not in ALLOWED_MEMBER_TABLES:
        raise ValueError(f"Unsupported member table '{table_name}'.")

    iso_date = validate_iso_date(snapshot_date)
    init_db(db_path)
    with db_session(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT username FROM {table_name}
            WHERE account_id = ? AND snapshot_date = ?
            """,
            (account_id, iso_date),
        ).fetchall()
    return {str(r["username"]) for r in rows}


# ---------------------------------------------------------------------------
# Changes CRUD (Idempotent)
# ---------------------------------------------------------------------------


def insert_changes_idempotent(
    records: Sequence[dict[str, Any]],
    db_path: Path | None = None,
) -> int:
    """Insert change events idempotently, skipping duplicate detection intervals.

    Each record requires:
        account_id, change_type, username, previous_snapshot_date,
        current_snapshot_date, detected_at, source_type
    Optional:
        actual_event_time
    """
    if not records:
        return 0

    rows_to_insert: list[tuple[Any, ...]] = []
    for rec in records:
        change_type = rec["change_type"]
        source_type = rec["source_type"]
        if change_type not in CHANGE_TYPES:
            raise ValueError(f"Invalid change_type '{change_type}'.")
        if source_type not in SOURCE_TYPES:
            raise ValueError(f"Invalid source_type '{source_type}'.")

        rows_to_insert.append(
            (
                int(rec["account_id"]),
                change_type,
                str(rec["username"]).strip().lstrip("@").lower(),
                validate_iso_date(rec["previous_snapshot_date"]),
                validate_iso_date(rec["current_snapshot_date"]),
                str(rec["detected_at"]),
                rec.get("actual_event_time"),
                source_type,
            )
        )

    init_db(db_path)
    with db_session(db_path) as conn:
        before = conn.total_changes
        conn.executemany(
            """
            INSERT OR IGNORE INTO changes (
                account_id, change_type, username,
                previous_snapshot_date, current_snapshot_date,
                detected_at, actual_event_time, source_type
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            rows_to_insert,
        )
        return conn.total_changes - before


def remove_stale_changes(
    account_id: int,
    records: Sequence[dict[str, Any]],
    db_path: Path | None = None,
) -> int:
    """Remove events invalidated by a corrected or backdated snapshot."""
    keys = {
        (r["change_type"], r["username"], r["previous_snapshot_date"], r["current_snapshot_date"]): r
        for r in records
    }
    with db_session(db_path) as conn:
        rows = conn.execute(
            """SELECT id, change_type, username, previous_snapshot_date, current_snapshot_date, source_type
               FROM changes WHERE account_id = ?""",
            (account_id,),
        ).fetchall()
        stale = [
            (row["id"],) for row in rows
            if (row["change_type"], row["username"], row["previous_snapshot_date"],
                row["current_snapshot_date"]) not in keys
        ]
        conn.executemany("DELETE FROM changes WHERE id = ?", stale)
        for row in rows:
            key = (row["change_type"], row["username"], row["previous_snapshot_date"], row["current_snapshot_date"])
            record = keys.get(key)
            if record and record["source_type"] != row["source_type"]:
                conn.execute(
                    "UPDATE changes SET source_type=?, detected_at=?, actual_event_time=NULL WHERE id=?",
                    (record["source_type"], record["detected_at"], row["id"]),
                )
    return len(stale)


def list_changes(
    account_id: int | None = None,
    change_types: Sequence[str] | None = None,
    username_search: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 500,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Query recorded change events joined with the monitored account username."""
    init_db(db_path)
    conditions: list[str] = []
    params: list[Any] = []

    if account_id is not None:
        conditions.append("c.account_id = ?")
        params.append(account_id)

    if change_types:
        invalid = [ct for ct in change_types if ct not in CHANGE_TYPES]
        if invalid:
            raise ValueError(f"Invalid change types: {invalid}")
        placeholders = ", ".join("?" for _ in change_types)
        conditions.append(f"c.change_type IN ({placeholders})")
        params.extend(change_types)

    if username_search and username_search.strip():
        needle = f"%{username_search.strip().lstrip('@').lower()}%"
        conditions.append("c.username LIKE ?")
        params.append(needle)

    if start_date:
        conditions.append("c.current_snapshot_date >= ?")
        params.append(validate_iso_date(start_date))

    if end_date:
        conditions.append("c.current_snapshot_date <= ?")
        params.append(validate_iso_date(end_date))

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    params.append(max(1, int(limit)))

    query = f"""
        SELECT
            c.*,
            a.username AS account_username
        FROM changes c
        JOIN accounts a ON a.id = c.account_id
        {where_sql}
        ORDER BY c.current_snapshot_date DESC, c.detected_at DESC, c.id DESC
        LIMIT ?
    """
    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def get_change_counts(
    account_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    db_path: Path | None = None,
) -> dict[str, int]:
    """Return aggregate counts for each canonical change type."""
    counts = {ct: 0 for ct in CHANGE_TYPES}
    init_db(db_path)
    conditions: list[str] = []
    params: list[Any] = []

    if account_id is not None:
        conditions.append("account_id = ?")
        params.append(account_id)
    if start_date:
        conditions.append("current_snapshot_date >= ?")
        params.append(validate_iso_date(start_date))
    if end_date:
        conditions.append("current_snapshot_date <= ?")
        params.append(validate_iso_date(end_date))

    where_sql = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    with db_session(db_path) as conn:
        rows = conn.execute(
            f"""
            SELECT change_type, COUNT(*) AS cnt
            FROM changes
            {where_sql}
            GROUP BY change_type
            """,
            params,
        ).fetchall()
    for row in rows:
        counts[str(row["change_type"])] = int(row["cnt"])
    return counts


# ---------------------------------------------------------------------------
# Monitoring Logs CRUD
# ---------------------------------------------------------------------------


def log_event(
    status: str,
    message: str,
    rows_processed: int = 0,
    account_id: int | None = None,
    run_time: str | None = None,
    db_path: Path | None = None,
    source_type: str | None = None,
) -> dict[str, Any]:
    """Insert an operational monitoring log entry."""
    if status not in ALLOWED_LOG_STATUSES:
        raise ValueError(f"Invalid log status '{status}'.")
    if rows_processed < 0:
        raise ValueError("rows_processed cannot be negative.")

    ts = run_time or utc_now_iso()
    init_db(db_path)
    with db_session(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO monitoring_logs (account_id, run_time, status, message, rows_processed, source_type)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (account_id, ts, status, message, int(rows_processed), source_type),
        )
        row = conn.execute(
            "SELECT * FROM monitoring_logs WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        assert row is not None
        return dict(row)


def list_monitoring_logs(
    account_id: int | None = None,
    limit: int = 100,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """List recent monitoring logs, newest first."""
    init_db(db_path)
    query = """
        SELECT l.*, a.username AS account_username
        FROM monitoring_logs l
        LEFT JOIN accounts a ON a.id = l.account_id
    """
    params: list[Any] = []
    if account_id is not None:
        query += " WHERE l.account_id = ?"
        params.append(account_id)
    query += " ORDER BY l.run_time DESC, l.id DESC LIMIT ?"
    params.append(max(1, int(limit)))

    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------
# Notifications CRUD
# ---------------------------------------------------------------------------


def create_notification(
    change_type: str,
    message: str,
    channel: str,
    account_id: int | None = None,
    is_sent: bool = False,
    sent_at: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Queue or record a notification entry."""
    if change_type not in ALLOWED_NOTIFICATION_TYPES:
        raise ValueError(f"Invalid notification change_type '{change_type}'.")
    if channel not in ALLOWED_NOTIFICATION_CHANNELS:
        raise ValueError(f"Invalid notification channel '{channel}'.")

    init_db(db_path)
    with db_session(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO notifications (
                account_id, change_type, message, channel, sent_at, is_sent
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (account_id, change_type, message, channel, sent_at, 1 if is_sent else 0),
        )
        row = conn.execute(
            "SELECT * FROM notifications WHERE id = ?",
            (cursor.lastrowid,),
        ).fetchone()
        assert row is not None
        return dict(row)


def list_notifications(
    only_unsent: bool = False,
    limit: int = 100,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    """List queued and sent notifications."""
    init_db(db_path)
    query = """
        SELECT n.*, a.username AS account_username
        FROM notifications n
        LEFT JOIN accounts a ON a.id = n.account_id
    """
    params: list[Any] = []
    if only_unsent:
        query += " WHERE n.is_sent = 0"
    query += " ORDER BY n.id DESC LIMIT ?"
    params.append(max(1, int(limit)))

    with db_session(db_path) as conn:
        rows = conn.execute(query, params).fetchall()
    return [dict(r) for r in rows]


def find_notification(message: str, channel: str, account_id: int | None,
                      db_path: Path | None = None) -> dict[str, Any] | None:
    """Find a previously recorded alert for the same scope and delivery channel."""
    init_db(db_path)
    with db_session(db_path) as conn:
        row = conn.execute(
            """SELECT * FROM notifications WHERE message = ? AND channel = ?
               AND account_id IS ? ORDER BY id DESC LIMIT 1""",
            (message, channel, account_id),
        ).fetchone()
    return _row_to_dict(row)


def mark_notification_sent(
    notification_id: int,
    sent_at: str | None = None,
    db_path: Path | None = None,
) -> bool:
    """Mark a queued notification as sent."""
    ts = sent_at or utc_now_iso()
    init_db(db_path)
    with db_session(db_path) as conn:
        cursor = conn.execute(
            "UPDATE notifications SET is_sent = 1, sent_at = ? WHERE id = ?",
            (ts, notification_id),
        )
        return cursor.rowcount > 0


# ---------------------------------------------------------------------------
# Diagnostics & Maintenance
# ---------------------------------------------------------------------------


def get_latest_source_type(account_id: int | None = None, db_path: Path | None = None) -> str | None:
    """Return the source_type of the most recent stored snapshot, if any."""
    init_db(db_path)
    query = "SELECT source_type FROM snapshots"
    params: list[Any] = []
    if account_id is not None:
        query += " WHERE account_id = ?"
        params.append(account_id)
    query += " ORDER BY snapshot_date DESC, id DESC LIMIT 1"

    with db_session(db_path) as conn:
        row = conn.execute(query, params).fetchone()
    return str(row["source_type"]) if row is not None else None


def clear_all_data(db_path: Path | None = None) -> None:
    """Remove all rows from every InstaTrack table while keeping the schema intact."""
    init_db(db_path)
    with db_session(db_path) as conn:
        for table in (
            "notifications",
            "monitoring_logs",
            "changes",
            "followers",
            "following",
            "snapshots",
            "accounts",
        ):
            conn.execute(f"DELETE FROM {table}")
