"""Interactive Plotly chart builders styled for InstaTrack's dark dashboard theme."""

from __future__ import annotations

from typing import Any

import pandas as pd

try:
    import plotly.graph_objects as go
    PLOTLY_AVAILABLE = True
except ImportError:  # pragma: no cover - graceful fallback when plotly isn't installed locally
    go = None  # type: ignore[assignment]
    PLOTLY_AVAILABLE = False

_CHANGE_COLORS: dict[str, str] = {
    "new_follower": "#10b981",
    "lost_follower": "#f43f5e",
    "new_following": "#38bdf8",
    "unfollowed": "#f59e0b",
}

_CHANGE_LABELS: dict[str, str] = {
    "new_follower": "New follower",
    "lost_follower": "Lost follower",
    "new_following": "New following",
    "unfollowed": "Unfollowed",
}


def _apply_dark_layout(fig: Any, *, title: str = "", height: int = 320, yaxis_title: str = "") -> Any:
    fig.update_layout(
        title=dict(text=title, font=dict(size=14, color="#e5e7eb")) if title else None,
        height=height,
        margin=dict(l=16, r=16, t=36 if title else 16, b=28),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(26,29,39,0.55)",
        font=dict(family="Inter, sans-serif", color="#e5e7eb", size=12),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="left", x=0),
        xaxis=dict(gridcolor="rgba(148,163,184,0.12)", showline=False),
        yaxis=dict(title=yaxis_title, gridcolor="rgba(148,163,184,0.12)", showline=False),
        hovermode="x unified",
    )
    return fig


def build_trend_figure(snapshots_df: pd.DataFrame) -> Any:
    """Build follower & following historical trend lines from snapshot rows."""
    if not PLOTLY_AVAILABLE:
        return None

    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=snapshots_df["snapshot_date"],
            y=snapshots_df["followers_count"],
            name="Followers",
            mode="lines+markers",
            line=dict(color="#10b981", width=2.5),
            marker=dict(size=6),
            hovertemplate="Followers: %{y:,}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=snapshots_df["snapshot_date"],
            y=snapshots_df["following_count"],
            name="Following",
            mode="lines+markers",
            line=dict(color="#6366f1", width=2.5),
            marker=dict(size=6),
            hovertemplate="Following: %{y:,}<extra></extra>",
        )
    )
    return _apply_dark_layout(fig, height=310, yaxis_title="Count")


def build_net_change_figure(changes_df: pd.DataFrame) -> Any:
    """Build daily net follower & net following bar chart from change events."""
    if not PLOTLY_AVAILABLE:
        return None

    grouped = (
        changes_df.groupby(["current_snapshot_date", "change_type"])
        .size()
        .unstack(fill_value=0)
        .sort_index()
    )
    for col in ("new_follower", "lost_follower", "new_following", "unfollowed"):
        if col not in grouped.columns:
            grouped[col] = 0

    net_followers = grouped["new_follower"] - grouped["lost_follower"]
    net_following = grouped["new_following"] - grouped["unfollowed"]

    fig = go.Figure()
    fig.add_trace(
        go.Bar(
            x=grouped.index,
            y=net_followers,
            name="Net followers",
            marker_color=["#10b981" if v >= 0 else "#f43f5e" for v in net_followers],
            hovertemplate="Net followers: %{y:+d}<extra></extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            x=grouped.index,
            y=net_following,
            name="Net following",
            marker_color=["#38bdf8" if v >= 0 else "#f59e0b" for v in net_following],
            hovertemplate="Net following: %{y:+d}<extra></extra>",
        )
    )
    fig.update_layout(barmode="group")
    fig.add_hline(y=0, line_color="rgba(148,163,184,0.4)", line_width=1)
    return _apply_dark_layout(fig, height=310, yaxis_title="Net change")


def build_activity_timeline_figure(changes_df: pd.DataFrame) -> Any:
    """Build stacked daily activity breakdown chart by change type."""
    if not PLOTLY_AVAILABLE:
        return None

    grouped = (
        changes_df.groupby(["current_snapshot_date", "change_type"])
        .size()
        .unstack(fill_value=0)
        .sort_index()
    )
    fig = go.Figure()
    for ct in ("new_follower", "new_following", "lost_follower", "unfollowed"):
        if ct not in grouped.columns:
            continue
        fig.add_trace(
            go.Bar(
                x=grouped.index,
                y=grouped[ct],
                name=_CHANGE_LABELS[ct],
                marker_color=_CHANGE_COLORS[ct],
                hovertemplate=f"{_CHANGE_LABELS[ct]}: %{{y}}<extra></extra>",
            )
        )
    fig.update_layout(barmode="stack")
    return _apply_dark_layout(fig, height=320, yaxis_title="Events")
