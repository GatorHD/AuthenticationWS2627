"""Repository for the users table: the only place that knows its SQL."""
from dataclasses import dataclass
from datetime import datetime

from psycopg.rows import class_row
from psycopg_pool import ConnectionPool

_COLUMNS = "id, email, password_hash, is_admin, verified, created_at"

# Accounts that the automated tests create against a running installation
# (scripts/smoke_test.py and the browser tests): smoke-…, e2e-…, design-… at example.org.
# They stay in the database, so tests run like real users, but the admin views hide them.
NOT_A_TEST_ACCOUNT = r"u.email !~ '^(smoke|e2e|design)-[^@]*@example\.org$'"


@dataclass(frozen=True)
class User:
    id: int
    email: str
    password_hash: str
    is_admin: bool
    verified: bool
    created_at: datetime


def normalize_email(email: str) -> str:
    return email.strip().lower()


class UserRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create(self, email: str, password_hash: str, *,
               is_admin: bool = False, verified: bool = False) -> User | None:
        """Insert a new user. Returns None if the email is already taken."""
        with self._pool.connection() as con:
            cur = con.cursor(row_factory=class_row(User))
            return cur.execute(
                "INSERT INTO users (email, password_hash, is_admin, verified) "
                "VALUES (%s, %s, %s, %s) ON CONFLICT (email) DO NOTHING "
                f"RETURNING {_COLUMNS}",
                (normalize_email(email), password_hash, is_admin, verified),
            ).fetchone()

    def set_password(self, user_id: int, password_hash: str) -> None:
        """New password after a reset; also confirms the address. The second factor stays."""
        with self._pool.connection() as con:
            con.execute("UPDATE users SET password_hash = %s, verified = true WHERE id = %s",
                        (password_hash, user_id))

    def mark_verified(self, user_id: int) -> None:
        with self._pool.connection() as con:
            con.execute("UPDATE users SET verified = true WHERE id = %s", (user_id,))

    def get_totp(self, user_id: int) -> tuple[str | None, int | None]:
        """(secret, last used time step); secret is None if no app is set up."""
        with self._pool.connection() as con:
            row = con.execute("SELECT totp_secret, totp_last_step FROM users WHERE id = %s",
                              (user_id,)).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def enable_totp(self, user_id: int, secret: str, step: int) -> None:
        """Store the secret after the user confirmed a first code (that step counts as used)."""
        with self._pool.connection() as con:
            con.execute("UPDATE users SET totp_secret = %s, totp_last_step = %s WHERE id = %s",
                        (secret, step, user_id))

    def use_totp_step(self, user_id: int, step: int) -> bool:
        """Mark a time step as used. False if it (or a later one) was used already.

        The condition in the UPDATE makes this atomic: of two requests with the same code,
        maybe on two backend instances, only one changes the row.
        """
        with self._pool.connection() as con:
            cur = con.execute("UPDATE users SET totp_last_step = %s WHERE id = %s "
                              "AND (totp_last_step IS NULL OR totp_last_step < %s)", (step, user_id, step))
        return cur.rowcount == 1

    def get_by_id(self, user_id: int) -> User | None:
        with self._pool.connection() as con:
            cur = con.cursor(row_factory=class_row(User))
            return cur.execute(f"SELECT {_COLUMNS} FROM users WHERE id = %s", (user_id,)).fetchone()

    def list_all(self) -> list[tuple[str, bool, datetime, datetime | None]]:
        """(email, is_admin, created_at, last login or None), oldest account first, without test accounts."""
        with self._pool.connection() as con:
            return con.execute(
                "SELECT u.email, u.is_admin, u.created_at, max(l.logged_in_at) "
                "FROM users u LEFT JOIN logins l ON l.user_id = u.id "
                f"WHERE {NOT_A_TEST_ACCOUNT} "
                "GROUP BY u.id ORDER BY u.created_at, u.id").fetchall()

    def get_by_email(self, email: str) -> User | None:
        with self._pool.connection() as con:
            cur = con.cursor(row_factory=class_row(User))
            return cur.execute(f"SELECT {_COLUMNS} FROM users WHERE email = %s",
                               (normalize_email(email),)).fetchone()
