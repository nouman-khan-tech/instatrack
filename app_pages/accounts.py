"""Monitored accounts page — add, validate, manage, import snapshots, and inspect history."""

from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from src.collectors.csv_json import ManualFileCollector
from src.config import ACCOUNT_STATUSES, SOURCE_BADGE_COLORS, SOURCE_LABELS
from src.db import repositories as repo
from src.services.ingestion import (
    ingest_snapshot,
    recompute_all_diffs_for_account,
    seed_demo_data,
)
from src.services.live_monitor import latest_observation
from src.ui.live_panel import live_panel

live_panel("accounts")
st.caption(
    "Register public Instagram profiles using a URL or username. InstaTrack never asks for "
    "passwords, cookies, or login access. Use a public page, a configured API, or a manual "
    "CSV/JSON import. Demo data is illustrative."
)

col_add, col_demo = st.columns([3, 2])

with col_add:
    with st.container(border=True):
        st.subheader("Add public account", icon=":material/person_add:")
        with st.form("add_account_form", clear_on_submit=True):
            profile_input = st.text_input(
                "Instagram profile URL or username",
                placeholder="https://www.instagram.com/username/ or @username",
                help="Accepts profile URLs on instagram.com or plain @usernames. Rejects post/reel URLs.",
            )
            display_name = st.text_input(
                "Display name (optional)",
                placeholder="e.g. Creator Studio",
            )
            submitted = st.form_submit_button(
                "Add account",
                icon=":material/add:",
                type="primary",
                width="content",
            )
        if submitted:
            try:
                created = repo.add_account(profile_input, display_name=display_name)
                repo.log_event(
                    status="success",
                    message=f"Added monitored account @{created['username']}.",
                    rows_processed=1,
                    account_id=int(created["id"]),
                )
                st.success(
                    f"Added **@{created['username']}** (`{created['profile_url']}`).",
                    icon=":material/check_circle:",
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc), icon=":material/warning:")

with col_demo:
    with st.container(border=True):
        st.subheader("Quick illustrative demo", icon=":material/science:")
        st.caption(
            "No export file handy? Generate 12 days of synthetic snapshots clearly tagged as "
            "**Demo / illustrative data** to explore diffs and history."
        )
        demo_handle = st.text_input(
            "Demo handle",
            value="@instatrack_demo",
            key="accounts_demo_handle",
        )
        if st.button(
            "Generate 12-day demo dataset",
            icon=":material/science:",
            width="stretch",
            key="accounts_seed_demo_btn",
        ):
            try:
                results = seed_demo_data(account_input=demo_handle, days=12)
                total_new = sum(r.new_changes_inserted for r in results)
                st.session_state.active_source_type = "demo_simulation"
                st.success(
                    f"Seeded {len(results)} illustrative snapshots for "
                    f"**@{results[0].account_username}** ({total_new} new demo changes recorded).",
                    icon=":material/check_circle:",
                )
                st.rerun()
            except ValueError as exc:
                st.error(str(exc), icon=":material/warning:")

accounts = repo.list_accounts()

with st.container(border=True):
    st.subheader(f"Monitored accounts ({len(accounts)})", icon=":material/group:")
    if not accounts:
        st.info(
            "No accounts are registered yet. Add a public profile above or generate "
            "an illustrative demo dataset to get started.",
            title="Empty watchlist",
            icon=":material/info:",
        )
    else:
        summary_rows: list[dict[str, object]] = []
        for acct in accounts:
            acct_id = int(acct["id"])
            latest = repo.get_latest_snapshot(acct_id)
            snap_count = len(repo.list_snapshots(account_id=acct_id))
            latest_source = str(latest["source_type"]) if latest else None
            observation = latest_observation(str(acct["username"]))
            live = observation["profile"] if observation else None
            use_live = bool(observation and (not latest or observation["observation_date"] >= latest["snapshot_date"]))
            display_source = (observation["source_type"] if use_live and observation else latest_source)
            summary_rows.append(
                {
                    "Username": f"@{acct['username']}",
                    "Profile": acct["profile_url"],
                    "Display name": acct["display_name"] or "—",
                    "Status": str(acct["status"]).capitalize(),
                    "Snapshots": snap_count,
                    "Followers": live.get("followers") if use_live and live else int(latest["followers_count"]) if latest else None,
                    "Following": live.get("following") if use_live and live else int(latest["following_count"]) if latest else None,
                    "Latest source": SOURCE_LABELS.get(display_source, "No snapshots yet") if display_source else "No snapshots yet",
                    "Last checked (UTC)": acct["last_checked_at"] or "Never",
                }
            )

        st.dataframe(
            pd.DataFrame(summary_rows),
            hide_index=True,
            width="stretch",
            column_config={
                "Profile": st.column_config.LinkColumn(
                    "Profile URL",
                    display_text="Open profile",
                ),
            },
            alt="Overview table of monitored public Instagram accounts with snapshot counts and provenance",
        )

if accounts:
    options = {f"@{a['username']}": a for a in accounts}
    selected_label = st.selectbox(
        "Inspect or manage account",
        options=list(options.keys()),
        key="accounts_selected_handle",
    )
    selected = options[selected_label]
    selected_id = int(selected["id"])
    latest_snap = repo.get_latest_snapshot(selected_id)
    latest_source = str(latest_snap["source_type"]) if latest_snap else None

    with st.container(border=True):
        with st.container(horizontal=True, vertical_alignment="center"):
            st.subheader(f"Account details — @{selected['username']}", icon=":material/history:")
            if latest_source:
                st.badge(
                    SOURCE_LABELS.get(latest_source, latest_source),
                    color=SOURCE_BADGE_COLORS.get(latest_source, "gray"),
                    icon=":material/science:" if latest_source == "demo_simulation" else ":material/verified_user:",
                )
            else:
                st.badge("No snapshots yet", color="gray", icon=":material/info:")

        ctrl_col1, ctrl_col2, ctrl_col3 = st.columns([2, 2, 3], vertical_alignment="bottom")

        with ctrl_col1:
            current_status = str(selected["status"])
            new_status = st.selectbox(
                "Account status",
                options=list(ACCOUNT_STATUSES),
                index=list(ACCOUNT_STATUSES).index(current_status),
                key=f"acct_status_{selected_id}",
            )
            if st.button(
                "Update status",
                icon=":material/play_circle:" if new_status == "active" else ":material/pause_circle:",
                key=f"acct_status_btn_{selected_id}",
                width="stretch",
            ):
                repo.update_account_status(selected_id, new_status)
                repo.log_event(
                    status="success",
                    message=f"Updated @{selected['username']} status to '{new_status}'.",
                    rows_processed=1,
                    account_id=selected_id,
                )
                st.success(f"Status updated to **{new_status}**.")
                st.rerun()

        with ctrl_col2:
            if st.button(
                "Recompute snapshot diffs",
                icon=":material/refresh:",
                key=f"acct_recompute_{selected_id}",
                width="stretch",
            ):
                inserted = recompute_all_diffs_for_account(selected_id)
                st.success(f"Diff check complete ({inserted} new changes inserted; duplicates skipped).")
                st.rerun()

        with ctrl_col3:
            confirm_delete = st.checkbox(
                f"Confirm permanent deletion of @{selected['username']} and all its history",
                key=f"acct_del_confirm_{selected_id}",
            )
            if st.button(
                "Remove account",
                icon=":material/delete:",
                disabled=not confirm_delete,
                key=f"acct_del_btn_{selected_id}",
                width="stretch",
            ):
                repo.delete_account(selected_id)
                repo.log_event(
                    status="warning",
                    message=f"Deleted monitored account @{selected['username']} and cascaded history.",
                    rows_processed=0,
                    account_id=None,
                )
                st.success(f"Removed **@{selected['username']}** and all associated snapshots/changes.")
                st.rerun()

    # Quick per-account manual snapshot importer.
    with st.container(border=True):
        st.subheader("Import manual snapshot (CSV / JSON)", icon=":material/upload_file:")
        st.caption(
            "Supports wide CSV (`followers,following`), long CSV (`list_type,username,actual_event_time`), "
            "InstaTrack JSON, and Meta 'Download Your Information' style JSON exports."
        )
        with st.form(f"import_snap_form_{selected_id}"):
            up_file = st.file_uploader(
                "Choose CSV or JSON file",
                type=["csv", "json"],
                key=f"snap_upload_{selected_id}",
            )
            f_col1, f_col2 = st.columns(2)
            with f_col1:
                snap_date = st.date_input(
                    "Snapshot date",
                    value=date.today(),
                    help="Date this snapshot represents. Re-importing the same date updates cleanly without duplicate alerts.",
                )
            with f_col2:
                import_source = st.selectbox(
                    "Source provenance label",
                    options=["manual_csv", "manual_json", "authorized_export"],
                    format_func=lambda k: SOURCE_LABELS[k],
                    help="Honest provenance tag displayed in badges and tables.",
                )
            snap_notes = st.text_input(
                "Notes (optional)",
                placeholder="e.g. Exported from Meta Accounts Center",
            )
            do_import = st.form_submit_button(
                "Import snapshot & detect changes",
                icon=":material/upload_file:",
                type="primary",
            )

        if do_import:
            if up_file is None:
                st.warning("Please upload a CSV or JSON file first.", icon=":material/warning:")
            else:
                try:
                    ext = up_file.name.rsplit(".", 1)[-1].lower()
                    collector = ManualFileCollector()
                    payload = collector.collect(
                        account_username=selected["username"],
                        snapshot_date=snap_date.isoformat(),
                        content=up_file.getvalue(),
                        file_format=ext,
                        source_type=import_source,
                        notes=snap_notes or None,
                    )
                    res = ingest_snapshot(
                        payload,
                        auto_create_account=False,
                    )
                    st.session_state.active_source_type = res.source_type
                    st.success(
                        f"Imported **{res.snapshot_date}** for **@{res.account_username}**: "
                        f"{res.followers_saved} followers, {res.following_saved} following · "
                        f"{res.new_changes_inserted} new changes "
                        f"({res.duplicates_skipped} duplicate alerts skipped).",
                        icon=":material/check_circle:",
                    )
                    if res.duplicates_removed or res.rejected_usernames:
                        st.caption(
                            f"Data hygiene: {res.duplicates_removed} duplicate username(s) removed · "
                            f"{len(res.rejected_usernames)} invalid username(s) rejected."
                        )
                    st.rerun()
                except Exception as exc:
                    st.error(f"Import failed: {exc}", icon=":material/warning:")

    # Snapshot history & monitoring audit log for the selected account.
    hist_col, log_col = st.columns([3, 2])
    with hist_col:
        with st.container(border=True):
            st.subheader("Snapshot history", icon=":material/history:")
            snaps = repo.list_snapshots(account_id=selected_id)
            if not snaps:
                st.caption("No snapshots stored for this account yet.")
            else:
                snap_df = pd.DataFrame(
                    [
                        {
                            "Snapshot date": s["snapshot_date"],
                            "Followers": s["followers_count"],
                            "Following": s["following_count"],
                            "Source": SOURCE_LABELS.get(str(s["source_type"]), s["source_type"]),
                            "Notes": s["notes"] or "—",
                            "Saved at (UTC)": s["created_at"],
                        }
                        for s in snaps
                    ]
                )
                st.dataframe(
                    snap_df,
                    hide_index=True,
                    width="stretch",
                    alt=f"Snapshot history for monitored account @{selected['username']}",
                )

    with log_col:
        with st.container(border=True):
            st.subheader("Recent monitoring logs", icon=":material/info:")
            logs = repo.list_monitoring_logs(account_id=selected_id, limit=25)
            if not logs:
                st.caption("No monitoring log entries yet.")
            else:
                log_df = pd.DataFrame(
                    [
                        {
                            "Run time (UTC)": row["run_time"],
                            "Status": str(row["status"]).upper(),
                            "Rows": row["rows_processed"],
                            "Message": row["message"],
                        }
                        for row in logs
                    ]
                )
                st.dataframe(
                    log_df,
                    hide_index=True,
                    width="stretch",
                    alt=f"Recent monitoring log entries for @{selected['username']}",
                )
