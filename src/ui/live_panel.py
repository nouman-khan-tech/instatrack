"""Shared live profile controls for dashboard and account pages."""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from src.collectors.csv_json import ManualFileCollector
from src.collectors.live_instagram import LiveUnavailable, Profile, configured_providers
from src.config import SOURCE_LABELS
from src.services.ingestion import ingest_snapshot
from src.services.live_monitor import (
    daily_monitors,
    disable_daily,
    latest_observation,
    observation_history,
    observe,
    observed_accounts,
)
from src.utils.validators import parse_instagram_input


def live_panel(key: str) -> None:
    with st.expander("Live public profile", expanded=True):
        raw = st.text_input("Instagram profile URL or username", key=f"{key}_live_user")
        configured = configured_providers()
        sources = [*configured, "public_page", *(p for p in ("meta", "apify", "rapidapi") if p not in configured)]
        provider = st.selectbox("Source", sources,
            format_func=lambda x: {"public_page": "Instagram public page", "meta": "Meta Business Discovery", "apify": "Apify API",
                                   "rapidapi": "RapidAPI · IG User API"}[x], key=f"{key}_provider")
        st.caption("Public profiles only. API requests may incur charges. Instagram may block public pages.")
        if provider != "public_page" and provider not in configured:
            st.warning("This API is not configured. Add its credentials in Streamlit app Settings → Secrets.")
        if not configured:
            st.info('For reliable API access, add `APIFY_TOKEN = "your_apify_token"` to app Secrets, '
                    'or configure Meta Business Discovery for Business/Creator profiles. See README for setup.')
        if provider == "meta":
            st.caption("Meta Business Discovery supports public Business/Creator profiles only and does not return follower usernames.")
        lists = st.checkbox("Request relationship lists from API", disabled=provider in ("public_page", "meta"),
                            key=f"{key}_lists")
        daily = st.checkbox("Enable daily checks for this account", key=f"{key}_daily")
        if daily:
            st.caption("Registers checks in this database. Cloud daily checks also require a scheduler using the same database; GitHub Actions has a separate database by default.")
        if st.button("Fetch Live Data & Snapshot", key=f"{key}_fetch"):
            try:
                username = parse_instagram_input(raw).username
                st.session_state[f"{key}_result"] = username
                st.session_state[f"{key}_saved"] = ""
                with st.spinner("Fetching public profile data…"):
                    _, saved, _ = observe(username, provider, lists=lists and provider not in ("public_page", "meta"), daily=daily)
                st.session_state[f"{key}_result"] = username
                st.session_state[f"{key}_saved"] = username
                if saved:
                    st.success("Complete relationship snapshot saved.")
                    st.toast("Snapshot saved.")
                else:
                    st.warning("Profile metrics saved. Complete username lists were unavailable or not requested.")
            except (ValueError, LiveUnavailable) as exc:
                st.error(str(exc))
            except Exception:
                st.error("Live fetch failed. Check source configuration and try again later.")

        saved = observed_accounts()
        if saved:
            selected = st.selectbox("View saved profile", ["", *saved], key=f"{key}_saved",
                                    format_func=lambda x: f"@{x}" if x else "Select a profile")
        else:
            selected = None
        username = selected or st.session_state.get(f"{key}_result")
        if username:
            observation = latest_observation(username)
            if observation:
                p = Profile(**observation["profile"])
                st.badge(SOURCE_LABELS[p.source_type], color="blue")
                st.caption(f"@{p.username} · {p.provider or 'previous source'} · Observed {observation['observed_at']}")
                st.subheader(p.full_name or p.username)
                cols = st.columns(3)
                for col, label, value in zip(cols, ["Followers", "Following", "Posts"],
                                             [p.followers, p.following, p.posts]):
                    col.metric(label, f"{value:,}" if value is not None else "Unavailable")
                st.write(p.bio or "No bio available.")
                st.caption(f"Verified: {p.is_verified if p.is_verified is not None else 'Unknown'} · "
                           f"Category: {p.category or 'Unknown'} · Website: {p.external_url or 'None'}")
                if p.profile_pic.startswith("https://"):
                    st.image(p.profile_pic, width=80, alt="Public profile picture")
                analytics = p.analytics()
                st.caption("Recent-post engagement and frequency are estimates from available posts.")
                for label, value, unit in (("Engagement", analytics["engagement_pct"], "%"),
                                            ("Posts/week", analytics["posts_per_week"], "")):
                    st.write(f"{label}: {value:.2f}{unit}" if value is not None else f"{label}: unavailable")
                if p.recent_posts:
                    st.dataframe(p.recent_posts, alt="Available recent post dates and interactions")
                history = observation_history(p.username)
                if len(history) > 1:
                    frame = pd.DataFrame(history).set_index("date")
                    st.line_chart(frame[["followers", "following", "posts"]],
                                  alt="Public profile counts by observation date")
        if username:
            with st.form(f"{key}_manual"):
                st.caption(f"Manual snapshot fallback for @{username}")
                day = st.date_input("Snapshot date", value=date.today(), key=f"{key}_date")
                upload = st.file_uploader("Complete CSV or JSON", type=["csv", "json"], key=f"{key}_file")
                submitted = st.form_submit_button("Import snapshot")
            if submitted and upload:
                try:
                    ext = upload.name.rsplit(".", 1)[-1].lower()
                    payload = ManualFileCollector().collect(username, day.isoformat(),
                        content=upload.getvalue(), file_format=ext)
                    ingest_snapshot(payload)
                    st.success("Manual snapshot imported.")
                except ValueError as exc:
                    st.error(str(exc))
            if any(m["username"] == username for m in daily_monitors()):
                if st.button("Disable daily checks", key=f"{key}_disable"):
                    disable_daily(username)
                    st.success("Daily checks disabled.")
