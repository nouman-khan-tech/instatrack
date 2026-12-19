"""InstaTrack — Streamlit multipage entry point (Part 1 foundation)."""

from __future__ import annotations

import streamlit as st

from src.config import SOURCE_BADGE_COLORS, SOURCE_LABELS, get_settings
from src.db import repositories as repo
from src.db.database import get_health_summary, init_db
from src.services.live_monitor import latest_observation
from src.ui.access import require_access

st.set_page_config(
    page_icon=":material/monitoring:",
    layout="wide",
    initial_sidebar_state="auto",
)
require_access()


@st.cache_resource
def bootstrap_database() -> str:
    """Ensure SQLite schema exists once per server lifecycle."""
    return str(init_db())


settings = get_settings()
db_path_str = bootstrap_database()
health = get_health_summary()

# Shared session defaults initialized in one clear place.
if "active_source_type" not in st.session_state:
    st.session_state.active_source_type = settings.default_source_type
if "demo_mode_enabled" not in st.session_state:
    st.session_state.demo_mode_enabled = settings.enable_demo_mode

pages = [
    st.Page(
        "app_pages/dashboard.py",
        title="Dashboard",
        icon=":material/dashboard:",
        default=True,
        help="KPI overview, follower and following trends, recent activity, and data-source provenance.",
    ),
    st.Page(
        "app_pages/accounts.py",
        title="Monitored accounts",
        icon=":material/group:",
        help="Add, validate, inspect, and remove public Instagram accounts tracked by snapshots.",
    ),
    st.Page(
        "app_pages/gained.py",
        title="New followers & following",
        icon=":material/person_add:",
        help="Filterable tables of newly gained followers and newly followed accounts with CSV export.",
    ),
    st.Page(
        "app_pages/lost.py",
        title="Lost followers & unfollowed",
        icon=":material/person_remove:",
        help="Filterable tables of lost followers and unfollowed accounts with CSV export.",
    ),
    st.Page(
        "app_pages/activity.py",
        title="Activity history",
        icon=":material/history:",
        help="Chronological change timeline with username search, event filters, and date range controls.",
    ),
    st.Page(
        "app_pages/notifications.py",
        title="Notifications",
        icon=":material/notifications:",
        help="Preview and send email or Telegram change alerts with automatic dry-run mode.",
    ),
    st.Page(
        "app_pages/settings.py",
        title="Settings",
        icon=":material/settings:",
        help="Choose collector source, import CSV/JSON snapshots, configure alerts, and back up or reset data.",
    ),
]

selected_page = st.navigation(
    {
        "Monitoring": pages[:5],
        "Operations": pages[5:],
    },
    position="sidebar",
)

latest_db_source = repo.get_latest_source_type()
if not latest_db_source:
    observation = latest_observation()
    latest_db_source = observation["source_type"] if observation else None
active_source = latest_db_source or "No data yet"
source_label = SOURCE_LABELS.get(active_source, active_source)
source_color = SOURCE_BADGE_COLORS.get(active_source, "gray")

with st.sidebar:
    st.markdown(f"**{settings.app_name}**")
    st.caption(settings.app_tagline)
    st.badge(
        source_label,
        icon=":material/science:" if active_source == "demo_simulation" else ":material/verified_user:",
        color=source_color,
    )
    if health["ok"]:
        st.caption(
            f":material/database: SQLite ready · {health['tables_present']}/{health['tables_expected']} tables"
        )
    else:
        st.caption(
            f":material/warning: Missing tables: {', '.join(health['missing_tables'])}"
        )
    st.caption("No passwords, cookies, or login-wall scraping.")

# Shared header rendered once before the active page runs.
with st.container(horizontal=True, vertical_alignment="center"):
    st.title(selected_page.title, icon=selected_page.icon, anchor=False)
    st.badge(
        source_label,
        icon=":material/info:",
        color=source_color,
    )

# Persistent compliance & data-provenance notice.
st.caption(
    "Compliance notice: Instagram's official APIs do not expose complete follower/following username "
    "lists for arbitrary public accounts. Public-page and third-party observations are labeled. "
    "Relationship changes require complete lists from an API or manual import. Demo data is illustrative."
)

selected_page.run()
