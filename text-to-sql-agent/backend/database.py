"""Read-only PostgreSQL database connection management."""

from __future__ import annotations

import logging
import os
import sys
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator, Optional


def ensure_windows_libpq_on_path() -> None:
    """Discover PostgreSQL's signed libpq.dll on Windows for psycopg."""
    if sys.platform != "win32":
        return
    pg_root = Path(r"C:\Program Files\PostgreSQL")
    if not pg_root.exists():
        return
    for ver_dir in sorted(pg_root.iterdir(), key=lambda p: p.name, reverse=True):
        bin_dir = ver_dir / "bin"
        if (bin_dir / "libpq.dll").exists():
            bin_str = str(bin_dir)
            if bin_str not in os.environ.get("PATH", ""):
                os.environ["PATH"] = bin_str + os.pathsep + os.environ.get("PATH", "")
            if hasattr(os, "add_dll_directory"):
                os.add_dll_directory(bin_str)
            break


ensure_windows_libpq_on_path()

import psycopg
from psycopg_pool import ConnectionPool

from backend.config import get_settings

logger = logging.getLogger(__name__)

_pool: Optional[ConnectionPool] = None


def init_db_pool() -> ConnectionPool:
    """Initialize the read-only PostgreSQL connection pool."""
    global _pool
    if _pool is None:
        settings = get_settings()
        _pool = ConnectionPool(
            conninfo=settings.DATABASE_URL,
            min_size=1,
            max_size=5,
            open=True,
            kwargs={"autocommit": False},
        )
    return _pool


def close_db_pool() -> None:
    """Close the PostgreSQL connection pool cleanly."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def get_readonly_connection() -> Iterator[psycopg.Connection]:
    """
    Yield a PostgreSQL connection configured for read-only analytical execution.

    Every checkout resets/rolls back safely and enforces read-only transactions
    plus statement and lock timeouts.
    """
    settings = get_settings()
    pool = init_db_pool()
    with pool.connection() as conn:
        try:
            conn.rollback()
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(
                    f"SET LOCAL statement_timeout = '{int(settings.QUERY_TIMEOUT_SECONDS * 1000)}'"
                )
                cur.execute(
                    f"SET LOCAL lock_timeout = '{int(settings.LOCK_TIMEOUT_SECONDS * 1000)}'"
                )
            yield conn
            conn.rollback()
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            raise


def check_database_health() -> dict:
    """Check read-only database connectivity, active role, and approved schema."""
    settings = get_settings()
    try:
        with get_readonly_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT current_user")
                role = cur.fetchone()[0]
                cur.execute(
                    """
                    SELECT COUNT(*)
                    FROM information_schema.tables
                    WHERE table_schema = %s
                      AND table_name = ANY(%s)
                    """,
                    (settings.APPROVED_SCHEMA, list(settings.APPROVED_TABLES)),
                )
                table_count = cur.fetchone()[0]
                return {
                    "connected": True,
                    "role": role,
                    "schema_ready": table_count == len(settings.APPROVED_TABLES),
                    "error": None,
                }
    except Exception as exc:
        logger.warning("Database health check failed: %s", type(exc).__name__)
        return {
            "connected": False,
            "role": None,
            "schema_ready": False,
            "error": str(exc).splitlines()[0],
        }
