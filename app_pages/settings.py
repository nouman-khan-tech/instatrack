"""Settings page — collector selection, CSV/JSON import, backups, demo toggle, and reset."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import streamlit as st

from src.collectors import AuthorizedApiCollector, DemoSimulationCollector, ManualFileCollector
from src.config import SOURCE_LABELS
from src.db import repositories as repo
from src.db.database import backup_bytes, get_db_path, get_health_summary
from src.services.ingestion import ingest_snapshot, seed_demo_data
from src.services.notifications import load_notification_config

health = get_health_summary()
notif_status = load_notification_config().public_status()

col_src, col_notif = st.columns(2)

with col_src:
    with st.container(border=True):
        st.subheader("Collector source configuration", icon=":material/api:")
        source_options = ["manual_csv", "manual_json", "authorized_export", "demo_simulation"]
        current_default = st.session_state.get("active_source_type", "demo_simulation")
        idx = source_options.index(current_default) if current_default in source_options else 0
        chosen = st.selectbox(
            "Default collector mode",
            options=source_options,
            index=idx,
            format_func=lambda k: SOURCE_LABELS[k],
            key="settings_collector_select",
        )
        st.session_state.active_source_type = chosen

        auth_adapter = AuthorizedApiCollector()
        st.caption(
            f"Authorized Meta API adapter status: "
            f"{'Configured' if auth_adapter.is_configured else 'Unconfigured placeholder (cannot fetch arbitrary public lists)'}"
        )
        demo_enabled = st.toggle(
            "Show demo / illustrative seed controls",
            value=bool(st.session_state.get("demo_mode_enabled", True)),
            key="settings_demo_toggle",
        )
        st.session_state.demo_mode_enabled = demo_enabled

        if demo_enabled:
            if st.button(
                "Seed 12-day illustrative demo data",
                icon=":material/science:",
                key="settings_seed_demo_btn",
            ):
                results = seed_demo_data(account_input="@instatrack_demo", days=12)
                st.success(
                    f"Seeded {len(results)} illustrative snapshots "
                    f"({sum(r.new_changes_inserted for r in results)} new changes).",
                    icon=":material/check_circle:",
                )
                st.rerun()

with col_notif:
    with st.container(border=True):
        st.subheader("Notification readiness", icon=":material/notifications:")
        st.markdown(
            f"- **SMTP email:** {'Ready' if notif_status['email_configured'] else 'Dry-run (missing credentials)'}\n"
            f"- **Telegram bot:** {'Ready' if notif_status['telegram_configured'] else 'Dry-run (missing credentials)'}"
        )
        st.caption(
            "Add `INSTA_SMTP_*` or `INSTA_TELEGRAM_*` values to `.streamlit/secrets.toml` "
            "(template: `.streamlit/secrets.toml.example`) or environment variables. "
            "Never commit secret files to Git."
        )

# Direct CSV / JSON snapshot importer (can auto-create account).
with st.container(border=True):
    st.subheader("Import snapshot (CSV / JSON)", icon=":material/upload_file:")
    st.caption(
        "Upload user-provided follower/following lists. Automatically normalizes `@handles`, "
        "deduplicates entries, rejects invalid usernames, and skips duplicate change alerts."
    )
    with st.form("settings_import_form"):
        account_input = st.text_input(
            "Target Instagram account URL or username",
            placeholder="@username or https://www.instagram.com/username/",
        )
        up_file = st.file_uploader(
            "Snapshot file (.csv or .json)",
            type=["csv", "json"],
            key="settings_import_uploader",
        )
        c1, c2 = st.columns(2)
        with c1:
            snap_date = st.date_input("Snapshot date", value=date.today(), key="settings_snap_date")
        with c2:
            source_type = st.selectbox(
                "Source provenance",
                options=["manual_csv", "manual_json", "authorized_export"],
                format_func=lambda k: SOURCE_LABELS[k],
                key="settings_import_source",
            )
        notes = st.text_input("Optional notes", placeholder="e.g. Monthly manual export", key="settings_import_notes")
        submit_import = st.form_submit_button(
            "Import & detect changes",
            icon=":material/upload_file:",
            type="primary",
        )

    if submit_import:
        if up_file is None:
            st.warning("Upload a CSV or JSON file first.", icon=":material/warning:")
        else:
            try:
                ext = up_file.name.rsplit(".", 1)[-1].lower()
                payload = ManualFileCollector().collect(
                    account_username=account_input,
                    snapshot_date=snap_date.isoformat(),
                    content=up_file.getvalue(),
                    file_format=ext,
                    source_type=source_type,
                    notes=notes or None,
                )
                res = ingest_snapshot(payload, auto_create_account=True)
                st.session_state.active_source_type = res.source_type
                st.success(
                    f"Imported **{res.snapshot_date}** for **@{res.account_username}**: "
                    f"{res.followers_saved} followers, {res.following_saved} following · "
                    f"{res.new_changes_inserted} new changes ({res.duplicates_skipped} dupes skipped).",
                    icon=":material/check_circle:",
                )
                st.rerun()
            except Exception as exc:
                st.error(f"Import failed: {exc}", icon=":material/warning:")

# Database backup, JSON export, and safe deletion.
with st.container(border=True):
    st.subheader("Data backup & deletion", icon=":material/database:")
    db_file = get_db_path()
    st.caption(
        f"SQLite file: `{db_file}` · Size: {health['db_size_bytes']:,} bytes · "
        f"Accounts: {health['table_counts']['accounts']} · "
        f"Snapshots: {health['table_counts']['snapshots']} · "
        f"Changes: {health['table_counts']['changes']}"
    )

    b1, b2 = st.columns(2)
    with b1:
        db_bytes = backup_bytes() if Path(db_file).exists() else b""
        st.download_button(
            "Download SQLite backup (.db)",
            data=db_bytes,
            file_name=f"instatrack_backup_{date.today().isoformat()}.db",
            mime="application/octet-stream",
            icon=":material/database:",
            disabled=not db_bytes,
            width="stretch",
            key="settings_backup_db_btn",
        )
    with b2:
        export_bundle = {
            "exported_at": health["checked_at"],
            "accounts": repo.list_accounts(),
            "snapshots": repo.list_snapshots(ascending=True),
            "changes": repo.list_changes(limit=10000),
            "monitoring_logs": repo.list_monitoring_logs(limit=500),
        }
        st.download_button(
            "Export JSON snapshot bundle",
            data=json.dumps(export_bundle, indent=2).encode("utf-8"),
            file_name=f"instatrack_export_{date.today().isoformat()}.json",
            mime="application/json",
            icon=":material/upload_file:",
            width="stretch",
            key="settings_export_json_btn",
        )

    confirm_wipe = st.checkbox(
        "I understand this permanently deletes ALL accounts, snapshots, changes, logs, and notifications.",
        key="settings_confirm_wipe",
    )
    if st.button(
        "Delete all data",
        icon=":material/delete:",
        disabled=not confirm_wipe,
        key="settings_wipe_btn",
    ):
        repo.clear_all_data()
        st.success("All stored data deleted cleanly. Database schema remains intact.")
        st.rerun()

# Honest capability overview of all collector adapters.
with st.container(border=True):
    st.subheader("Collector adapter capabilities", icon=":material/info:")
    for collector in (ManualFileCollector(), AuthorizedApiCollector(), DemoSimulationCollector()):
        caps = collector.capabilities()
        st.markdown(
            f"- **{caps['display_name']}** (`{caps['source_type']}`) — {caps['description']} "
            f"*(Arbitrary public profiles: {'Yes' if caps['supports_arbitrary_public_profiles'] else 'No'}; "
            f"Illustrative: {'Yes' if caps['is_illustrative'] else 'No'})*"
        )
