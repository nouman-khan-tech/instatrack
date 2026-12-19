"""Notifications page (placeholder — full implementation in Part 9)."""

from __future__ import annotations

import streamlit as st

st.info(
    "This page will preview and send email (SMTP) or Telegram change alerts, "
    "automatically falling back to dry-run mode when credentials are not configured.",
    title="Scheduled for Part 9",
    icon=":material/notifications:",
)
