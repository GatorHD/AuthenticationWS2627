"""Repository for the users table: the only place that knows its SQL."""
from dataclasses import dataclass
from datetime import datetime

from psycopg.rows import class_row
from psycopg_pool import ConnectionPool

_COLUMNS = "id, email, password_hash, is_admin, verified, created_at"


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

    def mark_verified(self, user_id: int) -> None:
        with self._pool.connection() as con:
            con.execute("UPDATE users SET verified = true WHERE id = %s", (user_id,))

    def get_by_id(self, user_id: int) -> User | None:
        with self._pool.connection() as con:
            cur = con.cursor(row_factory=class_row(User))
            return cur.execute(f"SELECT {_COLUMNS} FROM users WHERE id = %s", (user_id,)).fetchone()

    def get_by_email(self, email: str) -> User | None:
        with self._pool.connection() as con:
            cur = con.cursor(row_factory=class_row(User))
            return cur.execute(f"SELECT {_COLUMNS} FROM users WHERE email = %s",
                               (normalize_email(email),)).fetchone()
