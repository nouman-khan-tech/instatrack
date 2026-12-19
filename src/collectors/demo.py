"""Deterministic illustrative demo snapshot generator.

All generated snapshots are explicitly tagged with:
    - ``source_type = "demo_simulation"``
    - ``is_illustrative = True``
    - Clear disclaimer text in ``notes``
"""

from __future__ import annotations

import hashlib
import random
from datetime import date, timedelta
from typing import Any

from src.collectors.base import BaseCollector, SnapshotPayload
from src.utils.validators import parse_instagram_input, validate_iso_date

_SAMPLE_POOL: tuple[str, ...] = tuple(
    f"{prefix}_{suffix}"
    for prefix in (
        "pixel", "studio", "lens", "daily", "urban", "coffee",
        "design", "cloud", "minimal", "nordic", "maker", "creative",
    )
    for suffix in (
        "craft", "notes", "labs", "visuals", "journal", "works",
        "space", "flow", "media", "grid", "club", "hub",
    )
)


def _seeded_rng(account_username: str, seed_tag: str = "instatrack-demo") -> random.Random:
    digest = hashlib.sha256(f"{seed_tag}:{account_username}".encode("utf-8")).hexdigest()
    return random.Random(int(digest[:12], 16))


class DemoSimulationCollector(BaseCollector):
    """Generates clearly labeled synthetic snapshots for UI testing and demos."""

    source_type = "demo_simulation"
    display_name = "Demo / illustrative data"
    description = (
        "Generates synthetic follower/following snapshots locally so you can explore "
        "diffs, charts, and alerts without real account data. Clearly marked as illustrative."
    )
    is_illustrative = True
    supports_arbitrary_public_profiles = False

    def collect(
        self,
        account_username: str,
        snapshot_date: str,
        **kwargs: Any,
    ) -> SnapshotPayload:
        """Generate a single deterministic illustrative snapshot."""
        parsed = parse_instagram_input(account_username)
        iso_date = validate_iso_date(snapshot_date)
        rng = _seeded_rng(parsed.username, seed_tag=iso_date)

        follower_size = int(kwargs.get("follower_size", 42))
        following_size = int(kwargs.get("following_size", 28))

        followers = rng.sample(_SAMPLE_POOL, k=min(follower_size, len(_SAMPLE_POOL)))
        following = rng.sample(_SAMPLE_POOL, k=min(following_size, len(_SAMPLE_POOL)))

        return SnapshotPayload(
            account_username=parsed.username,
            snapshot_date=iso_date,
            source_type=self.source_type,
            followers=followers,
            following=following,
            notes="DEMO / ILLUSTRATIVE DATA — synthetically generated, not collected from Instagram.",
            is_illustrative=True,
            metadata={"generator": "DemoSimulationCollector", "illustrative_only": True},
        )

    def generate_series(
        self,
        account_username: str,
        end_date: str | date,
        days: int = 10,
        initial_followers: int = 40,
        initial_following: int = 25,
    ) -> list[SnapshotPayload]:
        """Generate a chronological series of snapshots with realistic churn."""
        if days < 1 or days > 90:
            raise ValueError("days must be between 1 and 90.")

        parsed = parse_instagram_input(account_username)
        end_iso = validate_iso_date(end_date)
        end_dt = date.fromisoformat(end_iso)
        start_dt = end_dt - timedelta(days=days - 1)

        rng = _seeded_rng(parsed.username, seed_tag=f"series:{days}:{end_iso}")
        pool = list(_SAMPLE_POOL)

        current_followers = set(rng.sample(pool, k=min(initial_followers, len(pool))))
        current_following = set(rng.sample(pool, k=min(initial_following, len(pool))))
        snapshots: list[SnapshotPayload] = []

        for offset in range(days):
            day_dt = start_dt + timedelta(days=offset)
            if offset > 0:
                # Apply modest illustrative gains and losses each day.
                available_f = [u for u in pool if u not in current_followers]
                for u in rng.sample(available_f, k=min(rng.randint(1, 3), len(available_f))):
                    current_followers.add(u)
                if len(current_followers) > 10:
                    for u in rng.sample(sorted(current_followers), k=rng.randint(0, 2)):
                        current_followers.discard(u)

                available_g = [u for u in pool if u not in current_following]
                for u in rng.sample(available_g, k=min(rng.randint(0, 2), len(available_g))):
                    current_following.add(u)
                if len(current_following) > 8:
                    for u in rng.sample(sorted(current_following), k=rng.randint(0, 1)):
                        current_following.discard(u)

            snapshots.append(
                SnapshotPayload(
                    account_username=parsed.username,
                    snapshot_date=day_dt.isoformat(),
                    source_type=self.source_type,
                    followers=sorted(current_followers),
                    following=sorted(current_following),
                    notes="DEMO / ILLUSTRATIVE DATA — synthetically generated series, not real Instagram data.",
                    is_illustrative=True,
                    metadata={
                        "generator": "DemoSimulationCollector.generate_series",
                        "day_index": offset + 1,
                        "total_days": days,
                        "illustrative_only": True,
                    },
                )
            )

        return snapshots
