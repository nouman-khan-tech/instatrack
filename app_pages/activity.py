"""Activity history page — interactive timeline, username search, and date range filter."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.db import repositories as repo
from src.utils.charts import PLOTLY_AVAILABLE, build_activity_timeline_figure
from src.utils.tables import (
    CHANGE_EVENT_LABELS,
    default_date_bounds,
    format_changes_dataframe,
)

accounts = repo.list_accounts()

if not accounts:
    st.info(
        "No activity recorded yet. Add an account or load illustrative demo data from "
        "**Monitored accounts** or **Dashboard**.",
        title="No history yet",
        icon=":material/info:",
    )
    st.stop()

acct_options: dict[str, int | None] = {"All monitored accounts": None}
for acct in accounts:
    acct_options[f"@{acct['username']}"] = int(acct["id"])

default_start, default_end = default_date_bounds(days=90)

with st.container(border=True):
    c1, c2, c3 = st.columns([2, 2, 2], vertical_alignment="bottom")
    with c1:
        acct_label = st.selectbox(
            "Account scope",
            options=list(acct_options.keys()),
            key="activity_account_filter",
        )
    with c2:
        date_range = st.date_input(
            "Date range",
            value=(default_start, default_end),
            key="activity_date_range",
        )
    with c3:
        username_query = st.text_input(
            "Search by username",
            placeholder="Type @handle or substring",
            key="activity_username_search",
        )

    selected_types = st.pills(
        "Change types",
        options=list(CHANGE_EVENT_LABELS.keys()),
        format_func=lambda k: CHANGE_EVENT_LABELS[k],
        default=list(CHANGE_EVENT_LABELS.keys()),
        selection_mode="multi",
        key="activity_type_pills",
    )

if isinstance(date_range, (list, tuple)) and len(date_range) == 2:
    start_iso = date_range[0].isoformat()
    end_iso = date_range[1].isoformat()
elif isinstance(date_range, (list, tuple)) and len(date_range) == 1:
    start_iso = date_range[0].isoformat()
    end_iso = None
else:
    start_iso = None
    end_iso = None

active_types = list(selected_types) if selected_types else list(CHANGE_EVENT_LABELS.keys())

rows = repo.list_changes(
    account_id=acct_options[acct_label],
    change_types=active_types,
    username_search=username_query,
    start_date=start_iso,
    end_date=end_iso,
    limit=1000,
)
df = format_changes_dataframe(rows)

with st.container(border=True):
    st.subheader("Change timeline", icon=":material/monitoring:")
    if not rows:
        st.caption("No change events match the active filters.")
    elif not PLOTLY_AVAILABLE:
        st.warning(
            "Plotly is not installed locally. Run `pip install -r requirements.txt` to enable the interactive timeline chart."
        )
    else:
        timeline_fig = build_activity_timeline_figure(pd.DataFrame(rows))
        st.plotly_chart(
            timeline_fig,
            width="stretch",
            alt="Stacked bar timeline showing daily counts of new followers, new following, lost followers, and unfollowed events",
        )

with st.container(border=True):
    with st.container(horizontal=True, vertical_alignment="center"):
        st.subheader(f"Event log ({len(df):,})", icon=":material/history:")
        st.download_button(
            "Export filtered CSV",
            data=df.to_csv(index=False).encode("utf-8"),
            file_name="instatrack_activity_history.csv",
            mime="text/csv",
            icon=":material/upload_file:",
            disabled=df.empty,
            key="activity_export_csv",
        )
    if df.empty:
        st.caption("Adjust filters above or import additional snapshots to inspect events.")
    else:
        st.dataframe(
            df,
            hide_index=True,
            width="stretch",
            alt="Searchable chronological activity history table distinguishing snapshot dates, detection times, and optional actual event times",
        )
