"""Collector package exports and factory."""

from __future__ import annotations

from src.collectors.authorized_api import AuthorizedApiCollector
from src.collectors.base import BaseCollector, SnapshotPayload
from src.collectors.csv_json import ManualFileCollector
from src.collectors.demo import DemoSimulationCollector

__all__ = [
    "AuthorizedApiCollector",
    "BaseCollector",
    "DemoSimulationCollector",
    "ManualFileCollector",
    "SnapshotPayload",
    "get_collector",
]


def get_collector(source_type: str) -> BaseCollector:
    """Return the collector adapter matching a canonical ``source_type``."""
    if source_type in {"manual_csv", "manual_json"}:
        return ManualFileCollector()
    if source_type == "authorized_export":
        return AuthorizedApiCollector()
    if source_type == "demo_simulation":
        return DemoSimulationCollector()
    raise ValueError(f"Unknown collector source_type '{source_type}'.")
