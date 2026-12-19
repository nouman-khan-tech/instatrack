"""New followers & new following page — filterable tables with CSV export."""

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
            options=["Both", "New followers", "New following"],
            default="Both",
            required=True,
            key="gained_event_filter",
        )
    with f2:
        acct_label = st.selectbox(
            "Account",
            options=list(acct_options.keys()),
            key="gained_account_filter",
        )
    with f3:
        date_range = st.date_input(
            "Snapshot date range",
            value=(default_start, default_end),
            key="gained_date_range",
        )
    with f4:
        username_query = st.text_input(
            "Search username",
            placeholder="e.g. studio",
            key="gained_search_user",
        )

if view_choice == "New followers":
    change_types = ["new_follower"]
elif view_choice == "New following":
    change_types = ["new_following"]
else:
    change_types = ["new_follower", "new_following"]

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

new_f_count = sum(1 for r in rows if r["change_type"] == "new_follower")
new_g_count = sum(1 for r in rows if r["change_type"] == "new_following")

with st.container(horizontal=True):
    st.metric("New followers shown", f"{new_f_count:,}", border=True)
    st.metric("New following shown", f"{new_g_count:,}", border=True)
    st.metric("Total rows", f"{len(df):,}", border=True)

with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader("Gained relationships", icon=":material/person_add:")
        st.download_button(
            "Export CSV",
            data=df.to_csv(index=False).encode("utf-8"),
            file_name="instatrack_new_followers_following.csv",
            mime="text/csv",
            icon=":material/upload_file:",
            disabled=df.empty,
            key="gained_export_csv",
        )
    if df.empty:
        st.caption("No matching new follower or new following events for the current filters.")
    else:
        st.dataframe(
            df,
            hide_index=True,
            width="stretch",
            alt="Filterable table of newly gained followers and newly followed accounts with dates and source provenance",
        )
