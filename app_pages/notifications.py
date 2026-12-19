"""Notifications page — preview and send email/Telegram alerts with dry-run mode."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.db import repositories as repo
from src.services.notifications import (
    build_summary_message,
    load_notification_config,
    send_notification,
)

cfg = load_notification_config()
status = cfg.public_status()

with st.container(horizontal=True):
    st.metric(
        "Email (SMTP)",
        "Configured" if status["email_configured"] else "Dry-run mode",
        border=True,
        help="Requires INSTA_SMTP_HOST, INSTA_SMTP_USER, INSTA_SMTP_PASSWORD, INSTA_EMAIL_TO.",
    )
    st.metric(
        "Telegram Bot",
        "Configured" if status["telegram_configured"] else "Dry-run mode",
        border=True,
        help="Requires INSTA_TELEGRAM_BOT_TOKEN and INSTA_TELEGRAM_CHAT_ID.",
    )

st.caption(
    "Credentials are read only from environment variables or `.streamlit/secrets.toml` "
    "(never stored in SQLite or Git). When credentials are absent, alerts run in safe **dry-run mode**."
)

accounts = repo.list_accounts()
acct_options: dict[str, tuple[str | None, int | None]] = {"All monitored accounts": (None, None)}
for acct in accounts:
    acct_options[f"@{acct['username']}"] = (str(acct["username"]), int(acct["id"]))

with st.container(border=True):
    st.subheader("Compose & preview alert", icon=":material/notifications:")
    c1, c2, c3 = st.columns([2, 2, 2], vertical_alignment="bottom")
    with c1:
        selected_label = st.selectbox(
            "Account scope",
            options=list(acct_options.keys()),
            key="notif_account_scope",
        )
    with c2:
        channel = st.segmented_control(
            "Delivery channel",
            options=["dry_run", "email", "telegram"],
            format_func=lambda k: {"dry_run": "Dry-run", "email": "Email", "telegram": "Telegram"}[k],
            default="dry_run",
            required=True,
            key="notif_channel",
        )
    with c3:
        max_events = st.number_input(
            "Recent events to include",
            min_value=1,
            max_value=50,
            value=10,
            key="notif_limit",
        )

    username_opt, account_id_opt = acct_options[selected_label]
    preview_text, event_count = build_summary_message(
        account_username=username_opt,
        limit=int(max_events),
    )
    message_body = st.text_area(
        "Alert message preview",
        value=preview_text,
        height=220,
        key="notif_message_body",
    )

    if st.button(
        "Preview / send notification",
        icon=":material/notifications:",
        type="primary",
        key="notif_send_btn",
    ):
        try:
            outcome = send_notification(
                message_body,
                requested_channel=str(channel),
                change_type="summary",
                account_id=account_id_opt,
                config=cfg,
            )
            if outcome["mode"] == "sent":
                st.success(
                    f"Notification delivered via **{outcome['channel']}** "
                    f"(record #{outcome['record']['id']}).",
                    icon=":material/check_circle:",
                )
            elif outcome["mode"] == "duplicate":
                st.info("This alert is already recorded. No duplicate was sent.")
            else:
                st.info(
                    f"{outcome['reason']} Saved preview as record #{outcome['record']['id']} "
                    "without sending an external message.",
                    title="Dry-run completed",
                    icon=":material/info:",
                )
            st.rerun()
        except Exception:
            st.error("Notification delivery failed. Check the channel configuration.", icon=":material/warning:")

with st.container(border=True):
    st.subheader("Notification history", icon=":material/history:")
    history = repo.list_notifications(limit=100)
    if not history:
        st.caption("No notifications previewed or sent yet.")
    else:
        hist_df = pd.DataFrame(
            [
                {
                    "ID": row["id"],
                    "Account": f"@{row['account_username']}" if row["account_username"] else "All",
                    "Type": row["change_type"],
                    "Channel": row["channel"],
                    "Sent?": "Yes" if row["is_sent"] else "No (dry-run)",
                    "Sent at (UTC)": row["sent_at"] or "—",
                    "Message": str(row["message"])[:180],
                }
                for row in history
            ]
        )
        st.dataframe(
            hist_df,
            hide_index=True,
            width="stretch",
            alt="History of queued, dry-run, and sent email or Telegram notifications",
        )
