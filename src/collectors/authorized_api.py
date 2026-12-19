"""Placeholder adapter for official Meta / Instagram authorized APIs or exports.

Compliance guarantee:
    Instagram's official APIs do NOT provide full follower/following username
    lists for arbitrary public accounts. This adapter never scrapes, bypasses
    login walls, rotates proxies, or stores user passwords/cookies.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from src.collectors.base import BaseCollector, SnapshotPayload

AuthorizedProviderFn = Callable[[str, str], dict[str, Any]]


class AuthorizedApiCollector(BaseCollector):
    """Adapter boundary for future authorized business-account exports or APIs."""

    source_type = "authorized_export"
    display_name = "Authorized API / Meta export"
    description = (
        "Placeholder interface for authorized Meta business/creator exports or "
        "approved API integrations. Cannot fetch arbitrary public account lists."
    )
    is_illustrative = False
    supports_arbitrary_public_profiles = False

    def __init__(self, provider: AuthorizedProviderFn | None = None) -> None:
        self._provider = provider

    @property
    def is_configured(self) -> bool:
        """Return True only when an explicit authorized provider callable is attached."""
        return self._provider is not None

    def collect(
        self,
        account_username: str,
        snapshot_date: str,
        **kwargs: Any,
    ) -> SnapshotPayload:
        """Invoke the configured authorized provider or raise a clear honest error."""
        if self._provider is None:
            raise NotImplementedError(
                "No authorized Meta API provider is configured. Instagram's official APIs "
                "do not expose full follower/following username lists for arbitrary public "
                "accounts. Please import a user-provided CSV/JSON snapshot or use Demo mode "
                "for illustrative exploration."
            )

        raw = self._provider(account_username, snapshot_date)
        return SnapshotPayload(
            account_username=account_username,
            snapshot_date=snapshot_date,
            source_type=self.source_type,
            followers=list(raw.get("followers", [])),
            following=list(raw.get("following", [])),
            actual_event_times=dict(raw.get("actual_event_times", {})),
            notes=raw.get("notes") or "Authorized export snapshot.",
            is_illustrative=False,
            metadata={"provider": raw.get("provider_name", "custom_authorized_provider")},
        )
