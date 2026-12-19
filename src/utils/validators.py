"""Instagram username and profile URL normalization & validation utilities.

Enforces strict handle rules and rejects non-Instagram hosts or reserved paths
such as /p/, /reel/, /stories/, /explore/, or /accounts/.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from urllib.parse import urlparse

ALLOWED_HOSTS: frozenset[str] = frozenset(
    {
        "instagram.com",
        "www.instagram.com",
        "m.instagram.com",
    }
)

RESERVED_PATHS: frozenset[str] = frozenset(
    {
        "about",
        "accounts",
        "api",
        "challenge",
        "developer",
        "direct",
        "explore",
        "legal",
        "p",
        "privacy",
        "reel",
        "reels",
        "s",
        "stories",
        "tags",
        "tv",
    }
)

# Instagram handle format: 1-30 chars, lowercase letters, digits, underscores, dots.
USERNAME_RE = re.compile(r"^[a-z0-9._]{1,30}$")


@dataclass(frozen=True)
class ParsedProfile:
    """Validated and canonicalized Instagram profile identifier."""

    username: str
    profile_url: str


@dataclass(frozen=True)
class NormalizedListResult:
    """Outcome of normalizing and deduplicating a batch of raw usernames."""

    usernames: list[str]
    duplicates_removed: int
    rejected: list[str]


def normalize_username(raw: str) -> str:
    """Normalize a raw username string (strip whitespace, leading '@', lowercase)."""
    return raw.strip().lstrip("@").strip().lower()


def validate_username(raw: str) -> tuple[bool, str, str]:
    """Validate an Instagram username.

    Returns:
        Tuple of ``(is_valid, normalized_username, error_message)``.
    """
    username = normalize_username(raw)
    if not username:
        return False, "", "Username cannot be empty."
    if len(username) > 30:
        return False, username, "Username cannot exceed 30 characters."
    if not USERNAME_RE.match(username):
        return (
            False,
            username,
            "Username may only contain letters, numbers, periods, and underscores.",
        )
    if username.startswith(".") or username.endswith("."):
        return False, username, "Username cannot start or end with a period."
    if ".." in username:
        return False, username, "Username cannot contain consecutive periods."
    if username in RESERVED_PATHS:
        return False, username, f"'{username}' is a reserved Instagram path, not a username."
    return True, username, ""


def build_profile_url(username: str) -> str:
    """Build the canonical HTTPS profile URL for a validated username."""
    is_valid, normalized, err = validate_username(username)
    if not is_valid:
        raise ValueError(err)
    return f"https://www.instagram.com/{normalized}/"


def parse_instagram_input(raw: str) -> ParsedProfile:
    """Parse either an Instagram username (`@handle`/`handle`) or profile URL.

    Raises:
        ValueError: If the input is empty, points to another domain, targets a
            reserved path (post/reel/story), or contains an invalid username.
    """
    value = raw.strip()
    if not value:
        raise ValueError("Please enter an Instagram username or profile URL.")

    # Handle URLs with or without an explicit scheme (e.g. instagram.com/user).
    looks_like_url = (
        value.startswith(("http://", "https://"))
        or "instagram.com/" in value.lower()
        or value.lower().startswith("www.instagram.com")
    )

    if looks_like_url:
        candidate = value if value.startswith(("http://", "https://")) else f"https://{value}"
        parsed = urlparse(candidate)
        host = (parsed.hostname or "").lower()
        if host not in ALLOWED_HOSTS:
            raise ValueError(
                f"Unsupported host '{host or value}'. Use an instagram.com profile URL or username."
            )

        segments = [seg for seg in parsed.path.split("/") if seg]
        if not segments:
            raise ValueError("Profile URL is missing a username segment.")

        first = segments[0].lower()
        if first in RESERVED_PATHS:
            raise ValueError(
                f"URL points to reserved Instagram section '/{first}/', not a profile."
            )

        if len(segments) > 1 and segments[1].lower() not in {"followers", "following", "reels", "tagged"}:
            raise ValueError(
                "URL appears to point to a specific post or sub-page rather than a profile."
            )

        raw_username = segments[0]
    else:
        raw_username = value

    is_valid, normalized, err = validate_username(raw_username)
    if not is_valid:
        raise ValueError(err)

    return ParsedProfile(
        username=normalized,
        profile_url=f"https://www.instagram.com/{normalized}/",
    )


def normalize_username_list(raw_items: Iterable[str]) -> NormalizedListResult:
    """Normalize, validate, and deduplicate usernames while tracking rejects."""
    seen: set[str] = set()
    accepted: list[str] = []
    rejected: list[str] = []
    duplicates_removed = 0

    for item in raw_items:
        text = str(item) if item is not None else ""
        if not text.strip():
            continue

        is_valid, normalized, _ = validate_username(text)
        if not is_valid:
            rejected.append(text.strip())
            continue

        if normalized in seen:
            duplicates_removed += 1
            continue

        seen.add(normalized)
        accepted.append(normalized)

    return NormalizedListResult(
        usernames=sorted(accepted),
        duplicates_removed=duplicates_removed,
        rejected=rejected,
    )


def validate_iso_date(raw: str | date) -> str:
    """Validate and return a canonical ISO date string (YYYY-MM-DD)."""
    if isinstance(raw, date):
        return raw.isoformat()
    text = raw.strip()
    try:
        parsed = date.fromisoformat(text)
    except ValueError as exc:
        raise ValueError(f"Invalid date '{raw}'. Expected YYYY-MM-DD format.") from exc
    return parsed.isoformat()
