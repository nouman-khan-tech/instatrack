"""Persist public observations and opt-in daily monitor settings."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from src.collectors.live_instagram import Profile, fetch_api, fetch_public_profile
from src.db import repositories as repo
from src.db.database import db_session, init_db, utc_now_iso
from src.services.ingestion import ingest_snapshot


def observe(raw: str, provider: str, lists: bool = False, daily: bool = False,
            db_path: Path | None = None) -> tuple[Profile, bool, int]:
    try:
        return _observe(raw, provider, lists, daily, db_path)
    except Exception as exc:
        init_db(db_path)
        source = "live_public" if provider == "public_page" else "third_party_api"
        repo.log_event(status="error", message=f"{source} observation failed ({type(exc).__name__}).",
                       db_path=db_path, source_type=source)
        raise


def _observe(raw: str, provider: str, lists: bool, daily: bool,
             db_path: Path | None) -> tuple[Profile, bool, int]:
    if provider == "public_page":
        profile, payload = fetch_public_profile(raw), None
    else:
        profile, payload = fetch_api(raw, provider, lists)
    profile.provider = provider
    init_db(db_path)
    account = repo.get_account_by_username(profile.username, db_path)
    if account is None:
        account = repo.add_account(profile.username, profile.full_name, db_path=db_path)
    account_id = int(account["id"])
    now = utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute(
            """INSERT INTO profile_observations VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(account_id, observation_date) DO UPDATE SET
               source_type=excluded.source_type, observed_at=excluded.observed_at,
               payload_json=excluded.payload_json""",
            (account_id, date.today().isoformat(), profile.source_type, now, json.dumps(profile.to_dict())),
        )
        if daily:
            conn.execute(
                """INSERT INTO live_monitors VALUES (?, ?, ?) ON CONFLICT(account_id)
                   DO UPDATE SET provider=excluded.provider, fetch_lists=excluded.fetch_lists""",
                (account_id, provider, int(lists and provider != "public_page")),
            )
    changes = 0
    if payload is not None:
        result = ingest_snapshot(payload, db_path=db_path)
        changes = result.new_changes_inserted + result.reconciled_changes_inserted
    repo.touch_account_last_checked(account_id, now, db_path)
    repo.log_event(status="success", message=f"Public observation saved ({profile.source_type}); "
                   f"relationship snapshot {'saved' if payload else 'unavailable or not requested'}.",
                   account_id=account_id, rows_processed=1, db_path=db_path, source_type=profile.source_type)
    return profile, payload is not None, changes


def latest_observation(username: str | None = None, db_path: Path | None = None) -> dict[str, Any] | None:
    init_db(db_path)
    with db_session(db_path) as conn:
        row = conn.execute(
            """SELECT p.* FROM profile_observations p JOIN accounts a ON a.id=p.account_id
               WHERE (? IS NULL OR a.username=?) ORDER BY p.observed_at DESC LIMIT 1""",
            (username, username),
        ).fetchone()
    if not row:
        return None
    return {**dict(row), "profile": json.loads(row["payload_json"])}


def daily_monitors(db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with db_session(db_path) as conn:
        rows = conn.execute(
            """SELECT a.username, m.provider, m.fetch_lists FROM live_monitors m
               JOIN accounts a ON a.id=m.account_id WHERE a.status='active'"""
        ).fetchall()
    return [dict(row) for row in rows]


def observation_history(username: str, db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with db_session(db_path) as conn:
        rows = conn.execute(
            """SELECT p.observation_date, p.payload_json FROM profile_observations p
               JOIN accounts a ON a.id=p.account_id WHERE a.username=?
               ORDER BY p.observation_date""", (username,)
        ).fetchall()
    return [{"date": row["observation_date"], **json.loads(row["payload_json"])} for row in rows]


def observed_accounts(db_path: Path | None = None) -> list[str]:
    init_db(db_path)
    with db_session(db_path) as conn:
        rows = conn.execute("""SELECT DISTINCT a.username FROM accounts a
            JOIN profile_observations p ON p.account_id=a.id ORDER BY a.username""").fetchall()
    return [row["username"] for row in rows]


def disable_daily(username: str, db_path: Path | None = None) -> None:
    account = repo.get_account_by_username(username, db_path)
    if account:
        with db_session(db_path) as conn:
            conn.execute("DELETE FROM live_monitors WHERE account_id=?", (account["id"],))
