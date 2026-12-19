"""Dashboard page — KPI cards, Plotly trends, net change chart, and recent activity."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

from src.config import SOURCE_BADGE_COLORS, SOURCE_LABELS
from src.db import repositories as repo
from src.services.ingestion import seed_demo_data
from src.services.live_monitor import latest_observation, observed_accounts
from src.ui.live_panel import live_panel
from src.utils.charts import (
    PLOTLY_AVAILABLE,
    build_net_change_figure,
    build_trend_figure,
)

CHANGE_DISPLAY: dict[str, str] = {
    "new_follower": "New follower",
    "lost_follower": "Lost follower",
    "new_following": "New following",
    "unfollowed": "Unfollowed",
}

live_panel("dashboard")
live_rows = []
for username in observed_accounts():
    observation = latest_observation(username)
    if observation:
        profile = observation["profile"]
        live_rows.append({"Username": f"@{username}", "Profile": f"https://www.instagram.com/{username}/",
                          "Followers": profile.get("followers"), "Following": profile.get("following"),
                          "Posts": profile.get("posts"), "Source": profile.get("provider") or observation["source_type"],
                          "Observed (UTC)": observation["observed_at"]})
if live_rows:
    st.subheader("Live profile observations")
    st.caption("Counts from the latest successful fetch. Relationship events require complete username lists.")
    st.dataframe(pd.DataFrame(live_rows), hide_index=True, width="stretch",
                 column_config={"Profile": st.column_config.LinkColumn(display_text="Open profile")},
                 alt="Latest fetched public profile counts and sources")
accounts = repo.list_accounts()

if not accounts:
    st.info(
        "No snapshots are stored yet. Add a public profile and import a CSV/JSON export on "
        "**Monitored accounts**, or generate clearly labeled illustrative demo data below.",
        title="Ready to monitor",
        icon=":material/info:",
    )
    col_a, col_b = st.columns([2, 3], vertical_alignment="center")
    with col_a:
        if st.button(
            "Load 12-day illustrative demo",
            icon=":material/science:",
            type="primary",
            width="stretch",
            key="dashboard_seed_demo_btn",
        ):
            seed_demo_data(account_input="@instatrack_demo", days=12)
            st.session_state.active_source_type = "demo_simulation"
            st.rerun()
    with col_b:
        st.caption(
            "Demo mode creates synthetic follower/following snapshots clearly tagged as "
            "**Demo / illustrative data** — nothing is fetched from Instagram."
        )
    st.stop()

# Account filter toolbar.
acct_options: dict[str, int | None] = {"All monitored accounts": None}
for acct in accounts:
    acct_options[f"@{acct['username']}"] = int(acct["id"])

toolbar_left, toolbar_right = st.columns([2, 3], vertical_alignment="bottom")
with toolbar_left:
    selected_label = st.selectbox(
        "Account scope",
        options=list(acct_options.keys()),
        key="dashboard_account_scope",
    )
selected_account_id = acct_options[selected_label]

# Determine honest data-source provenance and last successful check timestamp.
latest_source = repo.get_latest_source_type(account_id=selected_account_id)
if not latest_source:
    selected_username = selected_label[1:] if selected_label.startswith("@") else None
    observation = latest_observation(selected_username)
    latest_source = observation["source_type"] if observation else None
if selected_account_id is not None:
    acct_obj = repo.get_account_by_id(selected_account_id)
    last_checked = acct_obj["last_checked_at"] if acct_obj else None
else:
    checked_times = [str(a["last_checked_at"]) for a in accounts if a.get("last_checked_at")]
    last_checked = max(checked_times) if checked_times else None

with toolbar_right:
    with st.container(horizontal=True, vertical_alignment="center", horizontal_alignment="right"):
        if latest_source:
            st.badge(
                f"Latest source: {SOURCE_LABELS.get(latest_source, latest_source)}",
                color=SOURCE_BADGE_COLORS.get(latest_source, "gray"),
                icon=":material/science:" if latest_source == "demo_simulation" else ":material/verified_user:",
            )
        else:
            st.badge("No snapshots yet", color="gray", icon=":material/info:")
        st.caption(f"Last check (UTC): {last_checked or 'Never'}")

if latest_source == "demo_simulation":
    st.warning(
        "Displaying **demo / illustrative data** generated locally for exploration. "
        "These numbers are NOT retrieved from Instagram.",
        icon=":material/science:",
    )

# Load snapshot history & aggregate daily counts cleanly.
all_snapshots = repo.list_snapshots(account_id=selected_account_id, ascending=True)
available_sources = sorted({s["source_type"] for s in all_snapshots})
real_sources = [s for s in available_sources if s != "demo_simulation"]
with st.container(horizontal=True, vertical_alignment="bottom"):
    selected_sources = st.multiselect(
        "Snapshot sources", available_sources, default=real_sources or available_sources,
        format_func=lambda s: SOURCE_LABELS.get(s, s), key="dashboard_sources",
    )
    dates = st.date_input("Snapshot date range", value=(date.today() - timedelta(days=90), date.today()),
                          key="dashboard_dates")
start = dates[0].isoformat() if isinstance(dates, (tuple, list)) and dates else None
end = dates[1].isoformat() if isinstance(dates, (tuple, list)) and len(dates) > 1 else None
snapshots = [s for s in all_snapshots if s["source_type"] in selected_sources
             and (not start or s["snapshot_date"] >= start) and (not end or s["snapshot_date"] <= end)]
st.caption("Relationship charts use complete snapshots. Live profile observations are shown in the profile panel.")
if "demo_simulation" in selected_sources and len(selected_sources) > 1:
    st.warning("Illustrative and real sources are both selected. Totals include both.")
changes = [c for c in repo.list_changes(account_id=selected_account_id, start_date=start,
                                       end_date=end, limit=100000)
           if c["source_type"] in selected_sources]
change_counts = {kind: sum(c["change_type"] == kind for c in changes)
                 for kind in ("new_follower", "lost_follower", "new_following", "unfollowed")}
if len(changes) == 100000:
    st.warning("Activity is limited to 100,000 events. Narrow the date range.")

if snapshots:
    raw_snaps_df = pd.DataFrame(snapshots)
    daily_snaps = (
        raw_snaps_df.groupby("snapshot_date", as_index=False)[["followers_count", "following_count"]]
        .sum()
        .sort_values("snapshot_date")
    )
    latest_followers = int(daily_snaps["followers_count"].iloc[-1])
    latest_following = int(daily_snaps["following_count"].iloc[-1])
    followers_spark = daily_snaps["followers_count"].tolist()
    following_spark = daily_snaps["following_count"].tolist()
    if len(daily_snaps) >= 2:
        followers_delta = latest_followers - int(daily_snaps["followers_count"].iloc[-2])
        following_delta = latest_following - int(daily_snaps["following_count"].iloc[-2])
    else:
        followers_delta = 0
        following_delta = 0
else:
    daily_snaps = pd.DataFrame(columns=["snapshot_date", "followers_count", "following_count"])
    latest_followers = 0
    latest_following = 0
    followers_spark = None
    following_spark = None
    followers_delta = 0
    following_delta = 0

# Six requested KPI cards laid out in a uniform 3x2 grid.
with st.grid(3, gap="medium"):
    st.metric(
        "Followers",
        f"{latest_followers:,}" if snapshots else "Unavailable",
        followers_delta if snapshots else None,
        delta_description="vs. previous snapshot",
        border=True,
        chart_data=followers_spark,
        chart_type="area",
        height="stretch",
        help="Total follower usernames recorded in the latest snapshot for the selected scope.",
    )
    st.metric(
        "Following",
        f"{latest_following:,}" if snapshots else "Unavailable",
        following_delta if snapshots else None,
        delta_description="vs. previous snapshot",
        border=True,
        chart_data=following_spark,
        chart_type="area",
        height="stretch",
        help="Total following usernames recorded in the latest snapshot for the selected scope.",
    )
    st.metric(
        "New following",
        f"{change_counts['new_following']:,}",
        border=True,
        height="stretch",
        help="Accounts newly added to the following list across stored snapshot intervals.",
    )
    st.metric(
        "New followers",
        f"{change_counts['new_follower']:,}",
        border=True,
        height="stretch",
        help="Followers gained across stored snapshot intervals.",
    )
    st.metric(
        "Unfollowed",
        f"{change_counts['unfollowed']:,}",
        border=True,
        height="stretch",
        help="Accounts removed from the following list across stored snapshot intervals.",
    )
    st.metric(
        "Lost followers",
        f"{change_counts['lost_follower']:,}",
        border=True,
        height="stretch",
        help="Followers no longer present across stored snapshot intervals.",
    )

# Interactive Plotly charts row.
chart_left, chart_right = st.columns(2)

with chart_left:
    with st.container(border=True):
        st.subheader("Follower & following trends", icon=":material/monitoring:")
        if daily_snaps.empty:
            st.caption("Import at least one snapshot to plot historical trends.")
        elif not PLOTLY_AVAILABLE:
            st.warning(
                "Plotly is not installed locally. Run `pip install -r requirements.txt` to enable interactive Plotly charts."
            )
            st.line_chart(
                daily_snaps.set_index("snapshot_date")[["followers_count", "following_count"]],
                alt="Historical follower and following counts by snapshot date",
            )
        else:
            trend_fig = build_trend_figure(daily_snaps)
            st.plotly_chart(
                trend_fig,
                width="stretch",
                alt="Historical line chart of followers and following counts across snapshot dates",
            )

with chart_right:
    with st.container(border=True):
        st.subheader("Daily net change", icon=":material/table_view:")
        if not changes:
            st.caption("Import two or more snapshots on different dates to compute daily net changes.")
        elif not PLOTLY_AVAILABLE:
            st.warning(
                "Plotly is not installed locally. Run `pip install -r requirements.txt` to enable interactive Plotly charts."
            )
        else:
            changes_df = pd.DataFrame(changes)
            net_fig = build_net_change_figure(changes_df)
            st.plotly_chart(
                net_fig,
                width="stretch",
                alt="Grouped bar chart showing daily net follower and net following changes",
            )

if changes:
    st.subheader("Accounts by net follower change")
    ranks = pd.DataFrame(changes)
    ranks = ranks[ranks["change_type"].isin(["new_follower", "lost_follower"])].copy()
    if not ranks.empty:
        ranks["net"] = ranks["change_type"].map({"new_follower": 1, "lost_follower": -1})
        ranked = ranks.groupby("account_username")["net"].sum().sort_values(ascending=False)
        top, bottom = st.columns(2)
        top.caption("Highest net change")
        top.dataframe(ranked.head(5).rename("Net followers"), width="stretch",
                      alt="Accounts with the highest net follower change")
        bottom.caption("Lowest net change")
        bottom.dataframe(ranked.tail(5).sort_values().rename("Net followers"), width="stretch",
                         alt="Accounts with the lowest net follower change")

# Recent detected changes feed.
with st.container(border=True):
    st.subheader("Recent activity", icon=":material/history:")
    if not changes:
        st.caption(
            "No changes recorded yet. Comparing a second snapshot against an earlier baseline will populate this feed."
        )
    else:
        recent_rows = [
            {
                "Snapshot date": c["current_snapshot_date"],
                "Previous date": c["previous_snapshot_date"],
                "Account": f"@{c['account_username']}",
                "Event": CHANGE_DISPLAY.get(str(c["change_type"]), c["change_type"]),
                "Username": f"@{c['username']}",
                "Actual event time": c["actual_event_time"] or "Unknown (snapshot diff)",
                "Detected at (UTC)": c["detected_at"],
                "Source": SOURCE_LABELS.get(str(c["source_type"]), c["source_type"]),
            }
            for c in changes[:25]
        ]
        st.dataframe(
            pd.DataFrame(recent_rows),
            hide_index=True,
            width="stretch",
            alt="Most recent 25 follower and following change events with snapshot dates and provenance",
        )
