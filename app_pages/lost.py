"""Lost followers & unfollowed page — filterable tables with CSV export."""

from __future__ import annotations

import streamlit as st

from src.db import repositories as repo
from src.utils.tables import default_date_bounds, format_changes_dataframe

accounts = repo.list_accounts()

if not accounts:
    st.info(
        "No monitored accounts yet. Add an account or load illustrative demo data from "
        "**Monitored accounts** or **Dashboard**.",
        title="No data yet",
        icon=":material/info:",
    )
    st.stop()

acct_options: dict[str, int | None] = {"All monitored accounts": None}
for acct in accounts:
    acct_options[f"@{acct['username']}"] = int(acct["id"])

default_start, default_end = default_date_bounds(days=60)

with st.container(border=True):
    f1, f2, f3, f4 = st.columns([2, 2, 2, 2], vertical_alignment="bottom")
    with f1:
        view_choice = st.segmented_control(
            "Event filter",
            options=["Both", "Lost followers", "Unfollowed"],
            default="Both",
            required=True,
            key="lost_event_filter",
        )
    with f2:
        acct_label = st.selectbox(
            "Account",
            options=list(acct_options.keys()),
            key="lost_account_filter",
        )
    with f3:
        date_range = st.date_input(
            "Snapshot date range",
            value=(default_start, default_end),
            key="lost_date_range",
        )
    with f4:
        username_query = st.text_input(
            "Search username",
            placeholder="e.g. minimal",
            key="lost_search_user",
        )

if view_choice == "Lost followers":
    change_types = ["lost_follower"]
elif view_choice == "Unfollowed":
    change_types = ["unfollowed"]
else:
    change_types = ["lost_follower", "unfollowed"]

if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
    start_iso = date_range[0].isoformat()
    end_iso = date_range[1].isoformat()
elif isinstance(date_range, (list, tuple)) and len(date_range) == 1:
    start_iso = date_range[0].isoformat()
    end_iso = None
else:
    start_iso = None
    end_iso = None

rows = repo.list_changes(
    account_id=acct_options[acct_label],
    change_types=change_types,
    username_search=username_query,
    start_date=start_iso,
    end_date=end_iso,
    limit=1000,
)
df = format_changes_dataframe(rows)

lost_f_count = sum(1 for r in rows if r["change_type"] == "lost_follower")
unfollowed_count = sum(1 for r in rows if r["change_type"] == "unfollowed")

with st.container(horizontal=True):
    st.metric("Lost followers shown", f"{lost_f_count:,}", border=True)
    st.metric("Unfollowed shown", f"{unfollowed_count:,}", border=True)
    st.metric("Total rows", f"{len(df):,}", border=True)

with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader("Lost & unfollowed relationships", icon=":material/person_remove:")
        st.download_button(
            "Export CSV",
            data=df.to_csv(index=False).encode("utf-8"),
            file_name="instatrack_lost_unfollowed.csv",
            mime="text/csv",
            icon=":material/upload_file:",
            disabled=df.empty,
            key="lost_export_csv",
        )
    if df.empty:
        st.caption("No matching lost follower or unfollowed events for the current filters.")
    else:
        st.dataframe(
            df,
            hide_index=True,
            width="stretch",
            alt="Filterable table of lost followers and unfollowed accounts with dates and source provenance",
        )
