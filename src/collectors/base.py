"""Pluggable, compliance-first snapshot collector interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from src.config import SOURCE_LABELS, SOURCE_TYPES
from src.db.database import utc_now_iso
from src.utils.validators import (
    normalize_username_list,
    parse_instagram_input,
    validate_iso_date,
)


@dataclass(frozen=True)
class SnapshotPayload:
    """Standardized snapshot output produced by every collector adapter.

    Separates:
        - ``snapshot_date``: The date the snapshot represents (YYYY-MM-DD).
        - ``collected_at``: When the collector produced/read this payload (UTC ISO).
        - ``actual_event_times``: Optional exact event timestamps provided by an
          authorized export source (keyed by ``(relation, username)`` where
          ``relation`` is ``"follower"`` or ``"following"``). Left empty when unknown.
    """

    account_username: str
    snapshot_date: str
    source_type: str
    followers: list[str]
    following: list[str]
    collected_at: str = field(default_factory=utc_now_iso)
    actual_event_times: dict[tuple[str, str], str] = field(default_factory=dict)
    notes: str | None = None
    is_illustrative: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.source_type not in SOURCE_TYPES:
            raise ValueError(f"Unsupported source_type '{self.source_type}'.")
        parsed = parse_instagram_input(self.account_username)
        object.__setattr__(self, "account_username", parsed.username)
        object.__setattr__(self, "snapshot_date", validate_iso_date(self.snapshot_date))

        norm_followers = normalize_username_list(self.followers)
        norm_following = normalize_username_list(self.following)
        object.__setattr__(self, "followers", norm_followers.usernames)
        object.__setattr__(self, "following", norm_following.usernames)

        merged_meta = dict(self.metadata)
        merged_meta.setdefault("followers_duplicates_removed", norm_followers.duplicates_removed)
        merged_meta.setdefault("following_duplicates_removed", norm_following.duplicates_removed)
        merged_meta.setdefault("followers_rejected", norm_followers.rejected)
        merged_meta.setdefault("following_rejected", norm_following.rejected)
        object.__setattr__(self, "metadata", merged_meta)

    @property
    def source_label(self) -> str:
        """Human-readable provenance label for UI badges."""
        return SOURCE_LABELS.get(self.source_type, self.source_type)

    @property
    def followers_count(self) -> int:
        return len(self.followers)

    @property
    def following_count(self) -> int:
        return len(self.following)


class BaseCollector(ABC):
    """Abstract base class implemented by every authorized/manual/demo collector."""

    source_type: str
    display_name: str
    description: str
    is_illustrative: bool = False
    supports_arbitrary_public_profiles: bool = False

    @abstractmethod
    def collect(
        self,
        account_username: str,
        snapshot_date: str,
        **kwargs: Any,
    ) -> SnapshotPayload:
        """Produce a normalized ``SnapshotPayload`` for one account and date."""

    def capabilities(self) -> dict[str, Any]:
        """Return honest capability metadata for UI disclosure."""
        return {
            "source_type": self.source_type,
            "display_name": self.display_name,
            "description": self.description,
            "is_illustrative": self.is_illustrative,
            "supports_arbitrary_public_profiles": self.supports_arbitrary_public_profiles,
        }
