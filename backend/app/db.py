"""Database access: waiting for PostgreSQL, schema migrations and the connection pool."""
import logging
import time
from pathlib import Path

import psycopg
from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)

MIGRATIONS_DIR = Path(__file__).resolve().parent.parent / "migrations"
# Advisory lock: if several backend instances start at once, only one migrates at a time.
_MIGRATION_LOCK_ID = 4242


def wait_for_db(url: str, attempts: int = 30, first_delay: float = 0.5, max_delay: float = 5.0) -> None:
    """Retry with exponential backoff until the database answers, or raise after the last attempt."""
    delay = first_delay
    for attempt in range(1, attempts + 1):
        try:
            with psycopg.connect(url, connect_timeout=3) as con:
                con.execute("SELECT 1")
            log.info("Database reachable (attempt %d/%d)", attempt, attempts)
            return
        except psycopg.OperationalError as exc:
            if attempt == attempts:
                raise
            log.warning("Database not reachable (attempt %d/%d, %s), retrying in %.1fs",
                        attempt, attempts, exc.__class__.__name__, delay)
            time.sleep(delay)
            delay = min(delay * 2, max_delay)


def migrate(url: str) -> list[str]:
    """Apply all migrations/NNN_*.sql that are not applied yet, each in its own transaction.

    Returns the versions applied by this call.
    """
    applied = []
    with psycopg.connect(url, autocommit=True) as con:
        con.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_LOCK_ID,))
        try:
            con.execute("CREATE TABLE IF NOT EXISTS schema_migrations ("
                        "version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())")
            done = {row[0] for row in con.execute("SELECT version FROM schema_migrations")}
            for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
                if path.stem in done:
                    continue
                with con.transaction():
                    con.execute(path.read_text(encoding="utf-8"))
                    con.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (path.stem,))
                applied.append(path.stem)
                log.info("Applied migration %s", path.stem)
        finally:
            con.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_LOCK_ID,))
    return applied


def create_pool(url: str) -> ConnectionPool:
    """Connection pool; every connection is checked before use, so a restarted database
    does not leave broken connections behind. Short timeouts: when the database is gone,
    a request fails within a few seconds (503) instead of hanging."""
    pool = ConnectionPool(url, min_size=1, max_size=5, open=False, timeout=5,
                          kwargs={"connect_timeout": 3},
                          check=ConnectionPool.check_connection)
    pool.open(wait=True, timeout=10)
    return pool
