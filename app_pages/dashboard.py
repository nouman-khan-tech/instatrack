"""Dashboard page — Part 2 foundation status and database diagnostics.

Full KPI cards, Plotly trend charts, and recent activity feed will be added in Part 6.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

from src.config import SOURCE_LABELS, get_settings
from src.db.database import get_health_summary

settings = get_settings()
health = get_health_summary()
active_source = st.session_state.get("active_source_type", settings.default_source_type)

st.info(
    "Part 2 is complete: Instagram URL/username validators, batch normalizers, and the full "
    "parameterized SQLite repository CRUD layer are ready and tested. No real account data has been collected.",
    title="Build status — Part 2 complete",
    icon=":material/check_circle:",
)

with st.container(horizontal=True):
    st.metric(
        "Database engine",
        health["backend"].upper(),
        border=True,
        help="Local SQLite database with PostgreSQL-compatible schema design.",
    )
    st.metric(
        "Schema tables",
        f"{health['tables_present']} / {health['tables_expected']}",
        border=True,
        help="All 7 core tables created idempotently with UNIQUE constraints and indexes.",
    )
    st.metric(
        "Tracked accounts",
        health["table_counts"]["accounts"],
        border=True,
        help="Public Instagram accounts currently registered in the accounts table.",
    )
    st.metric(
        "Stored snapshots",
        health["table_counts"]["snapshots"],
        border=True,
        help="Historical follower/following snapshot headers stored locally.",
    )
    st.metric(
        "Detected changes",
        health["table_counts"]["changes"],
        border=True,
        help="Idempotent diff events distinguishing snapshot date, detected_at, and actual_event_time.",
    )

col_left, col_right = st.columns([3, 2])

with col_left:
    with st.container(border=True):
        st.subheader("Database table diagnostics", icon=":material/database:")
        table_rows = [
            {"Table": name, "Rows": count}
            for name, count in health["table_counts"].items()
        ]
        st.dataframe(
            pd.DataFrame(table_rows),
            hide_index=True,
            width="stretch",
            alt="Row counts for the seven InstaTrack SQLite database tables",
        )
        st.caption(
            f"Database file: `{health['db_path']}` · "
            f"Size: {health['db_size_bytes']:,} bytes · "
            f"Last checked: {health['checked_at']}"
        )

with col_right:
    with st.container(border=True):
        st.subheader("Data source & compliance", icon=":material/verified_user:")
        st.markdown(f"**Active mode:** {SOURCE_LABELS.get(active_source, active_source)}")
        st.markdown(
            "- **No unauthorized scraping:** zero login-wall bypasses, private APIs, or proxy rotation.\n"
            "- **No credential storage:** never asks for or stores Instagram passwords or cookies.\n"
            "- **Honest timestamps:** separates `snapshot_date`, `detected_at`, and optional `actual_event_time`.\n"
            "- **Pluggable collectors:** CSV/JSON import, authorized export interface, and illustrative demo generator."
        )

with st.container(border=True):
    st.subheader("10-part implementation roadmap", icon=":material/table_view:")
    roadmap = pd.DataFrame(
        [
            {"Part": "Part 1", "Scope": "Folder structure, dark theme, SQLite schema, DB bootstrap, multipage shell", "Status": "Done"},
            {"Part": "Part 2", "Scope": "URL/username validation & normalization + full DB repository CRUD layer", "Status": "Done"},
            {"Part": "Part 3", "Scope": "Pluggable Collector Interface (CSV/JSON, authorized export adapter, demo generator)", "Status": "Planned"},
            {"Part": "Part 4", "Scope": "Idempotent change detection engine & snapshot ingestion service", "Status": "Planned"},
            {"Part": "Part 5", "Scope": "Monitored accounts page (add, validate, remove, per-account history)", "Status": "Planned"},
            {"Part": "Part 6", "Scope": "Full Dashboard KPIs, Plotly trend/net-change charts & recent activity", "Status": "Planned"},
            {"Part": "Part 7", "Scope": "New followers/following & lost followers/unfollowed tables + CSV export", "Status": "Planned"},
            {"Part": "Part 8", "Scope": "Activity history timeline, username search & date range filter", "Status": "Planned"},
            {"Part": "Part 9", "Scope": "Email & Telegram notifications with automatic dry-run mode", "Status": "Planned"},
            {"Part": "Part 10", "Scope": "Settings, backups, GitHub Actions scheduler, tests & cloud deployment polish", "Status": "Planned"},
        ]
    )
    st.dataframe(
        roadmap,
        hide_index=True,
        width="stretch",
        alt="Ten-part sequential build roadmap for InstaTrack showing Parts 1 and 2 complete",
    )
