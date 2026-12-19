"""Optional shared-password gate for a single trusted deployment."""
from __future__ import annotations

import hashlib
import hmac
import os

import streamlit as st


def setting(name: str) -> str:
    if name in os.environ:
        return os.environ[name]
    try:
        return str(st.secrets.get(name, ""))
    except Exception:
        return ""


def require_access() -> None:
    password = setting("INSTA_APP_PASSWORD")
    required = setting("INSTA_REQUIRE_AUTH").lower() in {"1", "true", "yes"}
    if not password:
        if required:
            st.error("Access is disabled until the app password is configured.")
            st.stop()
        return
    fingerprint = hashlib.sha256(password.encode()).hexdigest()
    if st.session_state.get("access_fingerprint") == fingerprint:
        if st.sidebar.button("Sign out"):
            del st.session_state["access_fingerprint"]
            st.rerun()
        return
    with st.form("access_login"):
        entered = st.text_input("App password", type="password")
        submitted = st.form_submit_button("Sign in")
    if submitted:
        if hmac.compare_digest(entered.encode(), password.encode()):
            st.session_state["access_fingerprint"] = fingerprint
            st.rerun()
        st.error("Incorrect password.")
    st.stop()
