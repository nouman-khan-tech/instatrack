"""SQLite database connection, initialization, and health helpers.

Designed with clean boundaries so migrating to PostgreSQL later only requires
swapping the connection/placeholder adapter while reusing the same schema semantics.
"""

from __future__ import annotations

import re
import sqlite3
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.config import EXPECTED_TABLES, SCHEMA_PATH, get_settings

SCHEMA_VERSION = 3
_transaction: ContextVar[tuple[Path, sqlite3.Connection] | None] = ContextVar("sqlite_transaction", default=None)


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 format (seconds precision)."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def get_db_path(db_path: Path | None = None) -> Path:
    """Resolve the active SQLite database path and ensure its parent exists."""
    resolved = db_path if db_path is not None else get_settings().db_path
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    """Create a configured SQLite connection with foreign keys and Row access."""
    resolved = get_db_path(db_path)
    conn = sqlite3.connect(str(resolved), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def backup_bytes(db_path: Path | None = None) -> bytes:
    """Create a consistent SQLite backup, including committed WAL contents."""
    with tempfile.TemporaryDirectory() as directory:
        target = Path(directory) / "backup.db"
        source = connect(db_path)
        destination = sqlite3.connect(target)
        try:
            source.backup(destination)
            destination.execute("PRAGMA journal_mode = DELETE")
        finally:
            destination.close()
            source.close()
        return target.read_bytes()


def export_bundle(db_path: Path | None = None) -> dict[str, Any]:
    """Export all application data from one consistent read transaction."""
    tables = ("accounts", "snapshots", "followers", "following", "changes",
              "monitoring_logs", "notifications", "profile_observations", "live_monitors")
    init_db(db_path)
    with db_session(db_path) as conn:
        conn.execute("BEGIN")
        return {"exported_at": utc_now_iso(), "schema_version": 1, **{
            table: [dict(row) for row in conn.execute(f"SELECT * FROM {table}")]
            for table in tables
        }}


@contextmanager
def db_session(db_path: Path | None = None) -> Generator[sqlite3.Connection, None, None]:
    """Yield a transactional SQLite connection that commits cleanly or rolls back."""
    active = _transaction.get()
    if active and active[0] == get_db_path(db_path).resolve():
        yield active[1]
        return
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@contextmanager
def atomic_write(db_path: Path | None = None) -> Generator[None, None, None]:
    """Share one SQLite transaction across repository operations."""
    path = get_db_path(db_path).resolve()
    active = _transaction.get()
    if active and active[0] == path:
        yield
        return
    conn = connect(path)
    token = _transaction.set((path, conn))
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        _transaction.reset(token)
        conn.close()


def init_db(db_path: Path | None = None, schema_path: Path = SCHEMA_PATH) -> Path:
    """Initialize the database schema idempotently and return the database path."""
    if not schema_path.exists():
        raise FileNotFoundError(f"Schema file not found: {schema_path}")

    resolved = get_db_path(db_path)
    active = _transaction.get()
    if active and active[0] == resolved.resolve():
        return resolved
    schema_sql = schema_path.read_text(encoding="utf-8")

    # Older databases restrict source_type with CHECK constraints. Rebuild only
    # those two tables, preserving rows and IDs. The schema recreates indexes.
    conn = connect(resolved)
    try:
        if schema_path == SCHEMA_PATH and conn.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION:
            return resolved
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN IMMEDIATE")
        for table in ("snapshots", "changes", "live_monitors"):
            row = conn.execute(
                "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone()
            marker = "'meta'" if table == "live_monitors" else "live_public"
            if row and marker not in row["sql"]:
                match = re.search(
                    rf"CREATE TABLE IF NOT EXISTS {table} [(].*?[)];", schema_sql, re.S
                )
                if not match:
                    raise RuntimeError(f"Missing migration definition for {table}")
                definition = match.group().replace(f"IF NOT EXISTS {table}", f"{table}_new", 1)
                conn.execute(definition)
                conn.execute(f"INSERT INTO {table}_new SELECT * FROM {table}")
                conn.execute(f"DROP TABLE {table}")
                conn.execute(f"ALTER TABLE {table}_new RENAME TO {table}")
        columns = {row["name"] for row in conn.execute("PRAGMA table_info(monitoring_logs)")}
        if columns and "source_type" not in columns:
            conn.execute("ALTER TABLE monitoring_logs ADD COLUMN source_type TEXT")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()

    with db_session(resolved) as conn:
        conn.executescript(schema_sql)
        if schema_path == SCHEMA_PATH:
            conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    return resolved


def list_tables(db_path: Path | None = None) -> list[str]:
    """List user tables currently present in the SQLite database."""
    with db_session(db_path) as conn:
        rows = conn.execute(
            """
            SELECT name
            FROM sqlite_master
            WHERE type = 'table' AND name NOT LIKE 'sqlite_%'
            ORDER BY name
            """
        ).fetchall()
    return [str(row["name"]) for row in rows]


def get_health_summary(db_path: Path | None = None) -> dict[str, Any]:
    """Return database health diagnostics and row counts across expected tables."""
    resolved = init_db(db_path)
    existing_tables = set(list_tables(resolved))
    missing_tables = [t for t in EXPECTED_TABLES if t not in existing_tables]

    table_counts: dict[str, int] = {}
    with db_session(resolved) as conn:
        for table in EXPECTED_TABLES:
            if table in existing_tables:
                # Table names come strictly from the EXPECTED_TABLES allowlist.
                row = conn.execute(f"SELECT COUNT(*) AS cnt FROM {table}").fetchone()
                table_counts[table] = int(row["cnt"]) if row is not None else 0
            else:
                table_counts[table] = 0

    return {
        "ok": len(missing_tables) == 0,
        "backend": "sqlite",
        "db_path": str(resolved),
        "db_size_bytes": resolved.stat().st_size if resolved.exists() else 0,
        "tables_expected": len(EXPECTED_TABLES),
        "tables_present": len(EXPECTED_TABLES) - len(missing_tables),
        "missing_tables": missing_tables,
        "table_counts": table_counts,
        "checked_at": utc_now_iso(),
    }
