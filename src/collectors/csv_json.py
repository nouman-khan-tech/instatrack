"""Manual CSV and JSON snapshot importer collector.

Supports:
1. CSV (wide format): columns ``followers``, ``following`` (optional ``snapshot_date``, ``notes``).
2. CSV (long format): columns ``list_type``/``type`` (``follower``/``followers`` or
   ``following``), ``username``, and optional ``actual_event_time`` / ``timestamp``.
3. JSON (InstaTrack format):
   ``{"snapshot_date": "YYYY-MM-DD", "followers": [...], "following": [...], "notes": "..."}``
4. JSON (Meta "Download Your Information" style exports) containing
   ``string_list_data`` entries with ``value`` and optional Unix ``timestamp``.
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.collectors.base import BaseCollector, SnapshotPayload
from src.utils.validators import normalize_username


def _unix_or_iso_to_iso(value: Any) -> str | None:
    """Convert an optional Unix epoch or ISO timestamp string into UTC ISO-8601."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=timezone.utc).replace(microsecond=0).isoformat()
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        return datetime.fromtimestamp(int(text), tz=timezone.utc).replace(microsecond=0).isoformat()
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()
    except ValueError:
        return None


def _extract_meta_entries(raw_list: Any, relation: str) -> tuple[list[str], dict[tuple[str, str], str]]:
    """Extract usernames (and optional exact event times) from plain or Meta-style lists."""
    usernames: list[str] = []
    event_times: dict[tuple[str, str], str] = {}

    if not isinstance(raw_list, list):
        return usernames, event_times

    for item in raw_list:
        if isinstance(item, str):
            usernames.append(item)
            continue
        if not isinstance(item, dict):
            continue

        # Standard Meta export shape: {"string_list_data": [{"value": "user", "timestamp": ...}]}
        sld = item.get("string_list_data")
        if isinstance(sld, list) and sld:
            for entry in sld:
                if not isinstance(entry, dict):
                    continue
                val = entry.get("value") or item.get("title")
                if not val:
                    continue
                usernames.append(str(val))
                ts = _unix_or_iso_to_iso(entry.get("timestamp"))
                if ts:
                    event_times[(relation, normalize_username(str(val)))] = ts
            continue

        # Simple dict shape: {"username": "user", "actual_event_time": "..."}
        val = item.get("username") or item.get("value") or item.get("title")
        if val:
            usernames.append(str(val))
            ts = _unix_or_iso_to_iso(
                item.get("actual_event_time") or item.get("timestamp")
            )
            if ts:
                event_times[(relation, normalize_username(str(val)))] = ts

    return usernames, event_times


class ManualFileCollector(BaseCollector):
    """Imports user-provided CSV or JSON snapshot lists without any scraping."""

    source_type = "manual_csv"
    display_name = "Manual CSV / JSON import"
    description = (
        "Parses user-provided follower and following username lists from CSV or JSON "
        "(including Meta 'Download Your Information' style JSON exports)."
    )
    is_illustrative = False
    supports_arbitrary_public_profiles = False

    def collect(
        self,
        account_username: str,
        snapshot_date: str,
        **kwargs: Any,
    ) -> SnapshotPayload:
        """Load a snapshot from ``file_path``, ``content`` + ``file_format``, or uploaded bytes.

        Expected kwargs:
            - ``file_path``: Path or str to a `.csv` or `.json` file, OR
            - ``content``: raw str/bytes content and ``file_format`` (``"csv"`` or ``"json"``).
            - Optional ``notes`` override.
            - Optional ``source_type`` (defaults to ``"manual_csv"`` / ``"manual_json"``).
        """
        file_path = kwargs.get("file_path")
        content = kwargs.get("content")
        file_format = (kwargs.get("file_format") or "").strip().lower()
        notes_override = kwargs.get("notes")
        source_type_override = kwargs.get("source_type")

        if file_path is not None:
            path = Path(file_path)
            if not path.exists():
                raise FileNotFoundError(f"Import file not found: {path}")
            raw_text = path.read_text(encoding="utf-8-sig")
            if not file_format:
                file_format = path.suffix.lstrip(".").lower()
            origin_label = path.name
        elif content is not None:
            raw_text = content.decode("utf-8-sig") if isinstance(content, (bytes, bytearray)) else str(content)
            origin_label = f"uploaded_{file_format or 'data'}"
        else:
            raise ValueError("Provide either 'file_path' or 'content' to ManualFileCollector.collect().")

        if file_format == "csv":
            return self._parse_csv(
                account_username=account_username,
                snapshot_date=snapshot_date,
                raw_text=raw_text,
                origin_label=origin_label,
                notes_override=notes_override,
                source_type=source_type_override or "manual_csv",
            )
        if file_format == "json":
            return self._parse_json(
                account_username=account_username,
                snapshot_date=snapshot_date,
                raw_text=raw_text,
                origin_label=origin_label,
                notes_override=notes_override,
                source_type=source_type_override or "manual_json",
            )
        raise ValueError(f"Unsupported import format '{file_format}'. Use 'csv' or 'json'.")

    def _parse_csv(
        self,
        account_username: str,
        snapshot_date: str,
        raw_text: str,
        origin_label: str,
        notes_override: str | None,
        source_type: str,
    ) -> SnapshotPayload:
        reader = csv.DictReader(io.StringIO(raw_text))
        if not reader.fieldnames:
            raise ValueError("CSV file is empty or missing a header row.")

        headers = {h.strip().lower(): h for h in reader.fieldnames if h}
        followers: list[str] = []
        following: list[str] = []
        event_times: dict[tuple[str, str], str] = {}
        rows_read = 0

        # Long format: list_type/type + username
        type_col = headers.get("list_type") or headers.get("type") or headers.get("relation")
        user_col = headers.get("username")
        time_col = headers.get("actual_event_time") or headers.get("timestamp")

        if type_col and user_col:
            for row in reader:
                rows_read += 1
                rel_raw = (row.get(type_col) or "").strip().lower()
                uname = (row.get(user_col) or "").strip()
                if not uname:
                    continue
                if rel_raw in {"follower", "followers"}:
                    followers.append(uname)
                    relation = "follower"
                elif rel_raw in {"following", "followings"}:
                    following.append(uname)
                    relation = "following"
                else:
                    raise ValueError(
                        f"Unknown list_type '{rel_raw}' at row {rows_read}. "
                        "Use 'follower' or 'following'."
                    )
                if time_col and row.get(time_col):
                    ts = _unix_or_iso_to_iso(row[time_col])
                    if ts:
                        event_times[(relation, normalize_username(uname))] = ts
            csv_shape = "long"
        # Wide format: followers and/or following columns side by side
        elif "followers" in headers or "following" in headers:
            f_col = headers.get("followers")
            g_col = headers.get("following")
            for row in reader:
                rows_read += 1
                if f_col and (row.get(f_col) or "").strip():
                    followers.append(str(row[f_col]))
                if g_col and (row.get(g_col) or "").strip():
                    following.append(str(row[g_col]))
            csv_shape = "wide"
        else:
            raise ValueError(
                "Unrecognized CSV columns. Use either wide format ('followers,following') "
                "or long format ('list_type,username[,actual_event_time]')."
            )

        if not followers and not following:
            raise ValueError("CSV contains no follower or following usernames.")

        return SnapshotPayload(
            account_username=account_username,
            snapshot_date=snapshot_date,
            source_type=source_type,
            followers=followers,
            following=following,
            actual_event_times=event_times,
            notes=notes_override or f"Manual CSV import ({origin_label}, {csv_shape} format).",
            is_illustrative=False,
            metadata={"origin": origin_label, "format": "csv", "csv_shape": csv_shape, "rows_read": rows_read,
                      "complete_relationships": (csv_shape == "long" and bool(followers) and bool(following)) or
                      ("followers" in headers and "following" in headers)},
        )

    def _parse_json(
        self,
        account_username: str,
        snapshot_date: str,
        raw_text: str,
        origin_label: str,
        notes_override: str | None,
        source_type: str,
    ) -> SnapshotPayload:
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON file: {exc}") from exc

        if not isinstance(data, dict):
            raise ValueError("JSON root must be an object containing follower/following lists.")

        raw_followers = data.get("followers")
        if raw_followers is None:
            raw_followers = data.get("relationships_followers", [])

        raw_following = data.get("following")
        if raw_following is None:
            raw_following = data.get("relationships_following", [])

        if not isinstance(raw_followers, list) or not isinstance(raw_following, list):
            raise ValueError("Follower and following values must be lists.")

        followers, f_times = _extract_meta_entries(raw_followers, "follower")
        following, g_times = _extract_meta_entries(raw_following, "following")

        merged_times = {**f_times, **g_times}
        effective_date = str(data.get("snapshot_date") or snapshot_date)
        effective_notes = (
            notes_override
            or data.get("notes")
            or f"Manual JSON import ({origin_label})."
        )

        return SnapshotPayload(
            account_username=account_username,
            snapshot_date=effective_date,
            source_type=source_type,
            followers=followers,
            following=following,
            actual_event_times=merged_times,
            notes=str(effective_notes),
            is_illustrative=False,
            metadata={
                "origin": origin_label,
                "format": "json",
                "complete_relationships": any(isinstance(data.get(k), list) for k in ("followers", "relationships_followers"))
                and any(isinstance(data.get(k), list) for k in ("following", "relationships_following")),
                "event_times_found": len(merged_times),
            },
        )
