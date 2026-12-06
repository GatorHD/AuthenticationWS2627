"""Repository for failed attempts per email address and the lockout.

The counter lives in the database, so it holds across new tabs, new sessions and all
backend instances. It also counts unknown addresses, so the answer looks the same
whether an account exists or not.
"""
from datetime import timedelta

from psycopg_pool import ConnectionPool

from app.repositories.users import normalize_email


class AttemptRepository:
    def __init__(self, pool: ConnectionPool, max_failures: int, lock_for: timedelta, enabled: bool) -> None:
        self._pool = pool
        self.max_failures = max_failures
        self.lock_for = lock_for
        self.enabled = enabled

    def locked_for(self, email: str) -> int:
        """Seconds the address is still locked, 0 if not locked."""
        if not self.enabled:
            return 0
        with self._pool.connection() as con:
            row = con.execute("SELECT ceil(extract(epoch FROM locked_until - now())) FROM attempts "
                              "WHERE email = %s AND locked_until > now()", (normalize_email(email),)).fetchone()
        return int(row[0]) if row else 0

    def record_failure(self, email: str) -> bool:
        """Count one failed attempt (password or code). True if the address is locked now.

        One statement: concurrent failures on several backend instances are all counted.
        """
        with self._pool.connection() as con:
            failed = con.execute(
                "INSERT INTO attempts (email, failed) VALUES (%s, 1) "
                "ON CONFLICT (email) DO UPDATE SET failed = attempts.failed + 1 RETURNING failed",
                (normalize_email(email),)).fetchone()[0]
            if self.enabled and failed >= self.max_failures:
                con.execute("UPDATE attempts SET failed = 0, locked_until = now() + %s WHERE email = %s",
                            (self.lock_for, normalize_email(email)))
                return True
        return False

    def clear(self, email: str) -> None:
        """Only after a full login (or a password reset). Clearing it after the password alone
        would let someone who knows the password guess codes forever."""
        with self._pool.connection() as con:
            con.execute("DELETE FROM attempts WHERE email = %s", (normalize_email(email),))
