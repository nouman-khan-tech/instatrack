"""Configurable Email (SMTP) and Telegram alert service with automatic dry-run mode.

Never hard-codes credentials: reads from environment variables or optional
``st.secrets`` mappings when running inside Streamlit. Falls back cleanly to
dry-run logging whenever credentials are absent.
"""

from __future__ import annotations

import json
import os
import smtplib
import ssl
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from pathlib import Path
from typing import Any

from src.config import SOURCE_LABELS
from src.db import repositories as repo
from src.db.database import utc_now_iso


@dataclass(frozen=True)
class NotificationConfig:
    """Runtime notification configuration (secrets never exposed in UI)."""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    email_from: str = ""
    email_to: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""

    @property
    def email_configured(self) -> bool:
        return bool(
            self.smtp_host
            and self.smtp_user
            and self.smtp_password
            and self.email_to
        )

    @property
    def telegram_configured(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    def public_status(self) -> dict[str, Any]:
        """Return non-sensitive readiness flags for UI display."""
        return {
            "email_configured": self.email_configured,
            "telegram_configured": self.telegram_configured,
            "smtp_host_set": bool(self.smtp_host),
            "email_recipient_set": bool(self.email_to),
            "telegram_token_set": bool(self.telegram_bot_token),
            "telegram_chat_set": bool(self.telegram_chat_id),
        }


def _read_secret(key: str, default: str = "") -> str:
    env_val = os.getenv(key)
    if env_val:
        return env_val
    try:
        import streamlit as st

        if key in st.secrets:
            return str(st.secrets[key])
    except Exception:
        pass
    return default


def load_notification_config() -> NotificationConfig:
    """Load notification config from env vars or Streamlit secrets."""
    raw_port = _read_secret("INSTA_SMTP_PORT", "587")
    try:
        port = int(raw_port)
    except ValueError:
        port = 587

    return NotificationConfig(
        smtp_host=_read_secret("INSTA_SMTP_HOST"),
        smtp_port=port,
        smtp_user=_read_secret("INSTA_SMTP_USER"),
        smtp_password=_read_secret("INSTA_SMTP_PASSWORD"),
        email_from=_read_secret("INSTA_EMAIL_FROM") or _read_secret("INSTA_SMTP_USER"),
        email_to=_read_secret("INSTA_EMAIL_TO"),
        telegram_bot_token=_read_secret("INSTA_TELEGRAM_BOT_TOKEN"),
        telegram_chat_id=_read_secret("INSTA_TELEGRAM_CHAT_ID"),
    )


def build_summary_message(
    account_username: str | None = None,
    limit: int = 20,
    db_path: Path | None = None,
) -> tuple[str, int]:
    """Compose a human-readable alert summary from the most recent recorded changes."""
    account_id: int | None = None
    scope_label = "All monitored accounts"
    if account_username:
        acct = repo.get_account_by_username(account_username, db_path=db_path)
        if acct is None:
            raise ValueError("Monitored account not found.")
        account_id = int(acct["id"])
        scope_label = f"@{acct['username']}"

    changes = repo.list_changes(account_id=account_id, limit=limit, db_path=db_path)
    counts = repo.get_change_counts(account_id=account_id, db_path=db_path)
    latest_source = repo.get_latest_source_type(account_id=account_id, db_path=db_path)
    source_label = SOURCE_LABELS.get(latest_source, "No snapshots") if latest_source else "No snapshots"

    lines = [
        f"InstaTrack Summary — {scope_label}",
        f"Source: {source_label}",
        (
            f"Totals: +{counts['new_follower']} new followers | "
            f"-{counts['lost_follower']} lost followers | "
            f"+{counts['new_following']} new following | "
            f"-{counts['unfollowed']} unfollowed"
        ),
    ]

    if not changes:
        lines.append("No change events recorded yet.")
    else:
        lines.append("")
        lines.append(f"Recent events (showing up to {min(len(changes), limit)}):")
        for row in changes[:limit]:
            lines.append(
                f"- [{row['current_snapshot_date']}] @{row['account_username']} "
                f"{row['change_type']}: @{row['username']} ({row['source_type']})"
            )

    return "\n".join(lines), len(changes)


def send_notification(
    message: str,
    *,
    requested_channel: str = "dry_run",
    change_type: str = "summary",
    account_id: int | None = None,
    subject: str = "InstaTrack change alert",
    config: NotificationConfig | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Send an alert via email or Telegram, falling back to dry-run when unconfigured."""
    cfg = config if config is not None else load_notification_config()
    effective_channel = (
        requested_channel
        if (requested_channel == "email" and cfg.email_configured)
        or (requested_channel == "telegram" and cfg.telegram_configured)
        else "dry_run"
    )
    existing = repo.find_notification(message, effective_channel, account_id, db_path=db_path)
    if existing:
        return {"mode": "duplicate", "channel": effective_channel, "record": existing}
    now = utc_now_iso()

    if requested_channel == "email" and cfg.email_configured:
        email_msg = EmailMessage()
        email_msg["Subject"] = subject
        email_msg["From"] = cfg.email_from
        email_msg["To"] = cfg.email_to
        email_msg.set_content(message)

        context = ssl.create_default_context()
        with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=15) as server:
            server.starttls(context=context)
            server.login(cfg.smtp_user, cfg.smtp_password)
            server.send_message(email_msg)

        record = repo.create_notification(
            change_type=change_type,
            message=message,
            channel="email",
            account_id=account_id,
            is_sent=True,
            sent_at=now,
            db_path=db_path,
        )
        repo.log_event(
            status="success",
            message=f"Email notification sent (#{record['id']}).",
            rows_processed=1,
            account_id=account_id,
            run_time=now,
            db_path=db_path,
        )
        return {"mode": "sent", "channel": "email", "record": record}

    if requested_channel == "telegram" and cfg.telegram_configured:
        url = f"https://api.telegram.org/bot{cfg.telegram_bot_token}/sendMessage"
        payload = json.dumps(
            {
                "chat_id": cfg.telegram_chat_id,
                "text": message,
                "disable_web_page_preview": True,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            if resp.status >= 400:
                raise RuntimeError(f"Telegram API returned HTTP {resp.status}.")

        record = repo.create_notification(
            change_type=change_type,
            message=message,
            channel="telegram",
            account_id=account_id,
            is_sent=True,
            sent_at=now,
            db_path=db_path,
        )
        repo.log_event(
            status="success",
            message=f"Telegram notification sent (#{record['id']}).",
            rows_processed=1,
            account_id=account_id,
            run_time=now,
            db_path=db_path,
        )
        return {"mode": "sent", "channel": "telegram", "record": record}

    # Automatic dry-run fallback when requested_channel == 'dry_run' or creds missing.
    reason = (
        "Dry-run selected by user."
        if requested_channel == "dry_run"
        else f"Dry-run fallback: {requested_channel} credentials are not configured."
    )
    record = repo.create_notification(
        change_type=change_type,
        message=message,
        channel="dry_run",
        account_id=account_id,
        is_sent=False,
        sent_at=None,
        db_path=db_path,
    )
    repo.log_event(
        status="skipped",
        message=f"Notification queued in dry-run mode (#{record['id']}). {reason}",
        rows_processed=1,
        account_id=account_id,
        run_time=now,
        db_path=db_path,
    )
    return {"mode": "dry_run", "channel": "dry_run", "reason": reason, "record": record}
