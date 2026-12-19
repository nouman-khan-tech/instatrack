"""Scheduled compliance-safe monitoring check script (for GitHub Actions free tier).

Behavior:
    - Never scrapes Instagram or bypasses login walls.
    - Ensures SQLite schema exists.
    - Optionally ingests any drop-in CSV/JSON files placed in ``data/inbox/``
      matching ``<username>_<YYYY-MM-DD>.(csv|json)`` as ``authorized_export`` or
      ``manual_csv``/``manual_json``.
    - Recomputes diffs idempotently across all active accounts and emits a
      dry-run/configured notification summary when changes exist.
"""

from __future__ import annotations

import os
import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.collectors.csv_json import ManualFileCollector
from src.db import repositories as repo
from src.db.database import get_health_summary, init_db, utc_now_iso
from src.services.ingestion import ingest_snapshot, recompute_all_diffs_for_account
from src.services.live_monitor import daily_monitors, observe
from src.services.notifications import (
    build_summary_message,
    load_notification_config,
    send_notification,
)
from src.utils.validators import parse_instagram_input

INBOX_DIR = ROOT / "data" / "inbox"
FILENAME_RE = re.compile(r"^(?P<user>[a-zA-Z0-9._]{1,30})_(?P<date>\d{4}-\d{2}-\d{2})\.(?P<ext>csv|json)$")


def run_scheduled_check() -> int:
    init_db()
    collector = ManualFileCollector()
    ingested_count = 0
    new_changes = 0
    live_failures = 0
    failed_users: set[str] = set()

    monitors = {m["username"]: m for m in daily_monitors()}
    # Actions has its own database. Repository variables can bootstrap its monitors.
    for raw in filter(None, os.getenv("INSTA_LIVE_ACCOUNTS", "").split(",")):
        username = parse_instagram_input(raw).username
        monitors.setdefault(username, {"username": username,
            "provider": os.getenv("INSTA_LIVE_PROVIDER") or "public_page",
            "fetch_lists": os.getenv("INSTA_LIVE_LISTS", "").lower() == "true"})
    for monitor in monitors.values():
        try:
            _, _, changes = observe(monitor["username"], monitor["provider"], lists=bool(monitor["fetch_lists"]))
            new_changes += changes
        except Exception as exc:
            live_failures += 1
            failed_users.add(monitor["username"])
            repo.log_event(status="error", message=f"Live check failed ({type(exc).__name__}).")
            print(f"Live check failed for @{monitor['username']} ({type(exc).__name__}).")

    if INBOX_DIR.exists():
        for file_path in sorted(INBOX_DIR.iterdir()):
            if not file_path.is_file():
                continue
            match = FILENAME_RE.match(file_path.name)
            if not match:
                continue
            username = match.group("user")
            snap_date = match.group("date")
            ext = match.group("ext").lower()
            source_type = "manual_csv" if ext == "csv" else "manual_json"
            payload = collector.collect(
                account_username=username,
                snapshot_date=snap_date,
                file_path=file_path,
                source_type=source_type,
            )
            res = ingest_snapshot(payload, auto_create_account=True)
            ingested_count += 1
            new_changes += res.new_changes_inserted + res.reconciled_changes_inserted
            print(
                f"Ingested {file_path.name}: @{res.account_username} "
                f"({res.new_changes_inserted} new changes, {res.duplicates_skipped} dupes skipped)"
            )

    active_accounts = repo.list_accounts(status="active")
    replayed_new = 0
    for acct in active_accounts:
        replayed_new += recompute_all_diffs_for_account(int(acct["id"]))
        if acct["username"] not in failed_users:
            repo.touch_account_last_checked(int(acct["id"]))

    repo.log_event(
        status="warning" if live_failures else "success",
        message=(
            f"Scheduled check complete on {date.today().isoformat()}: "
            f"{ingested_count} inbox file(s) ingested, {len(active_accounts)} active account(s) checked, "
            f"{replayed_new + new_changes} new changes detected; {live_failures} live failures."
        ),
        rows_processed=ingested_count + len(active_accounts),
    )

    if replayed_new > 0 or new_changes > 0:
        msg, _ = build_summary_message(limit=15)
        config = load_notification_config()
        channel = "email" if config.email_configured or not config.telegram_configured else "telegram"
        outcome = send_notification(msg, requested_channel=channel, config=config)
        print(f"Notification outcome: {outcome['mode']} ({outcome['channel']})")

    health = get_health_summary()
    print(f"DB health ok={health['ok']} tables={health['tables_present']}/{health['tables_expected']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(run_scheduled_check())
    except Exception as exc:
        # Avoid recording exception URLs or credentials from delivery providers.
        repo.log_event(status="error", message=f"Scheduled check failed ({type(exc).__name__}).",
                       run_time=utc_now_iso())
        print(f"Scheduled check failed ({type(exc).__name__}).")
        raise SystemExit(1) from None
