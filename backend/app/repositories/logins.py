"""Repository for the history of successful logins (both factors)."""
from datetime import datetime

from psycopg_pool import ConnectionPool

from app.repositories.users import NOT_A_TEST_ACCOUNT


class LoginRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def record(self, user_id: int, method: str) -> None:
        with self._pool.connection() as con:
            con.execute("INSERT INTO logins (user_id, method) VALUES (%s, %s)", (user_id, method))

    def count(self, user_id: int) -> int:
        with self._pool.connection() as con:
            return con.execute("SELECT count(*) FROM logins WHERE user_id = %s", (user_id,)).fetchone()[0]

    def history(self, user_id: int | None = None) -> list[tuple[str, str, datetime]]:
        """(email, method, time), newest first. With user_id: that account's logins.
        Without: all logins except those of test accounts (admin view)."""
        sql = "SELECT u.email, l.method, l.logged_in_at FROM logins l JOIN users u ON u.id = l.user_id"
        args: tuple = ()
        if user_id is not None:
            sql += " WHERE l.user_id = %s"
            args = (user_id,)
        else:
            sql += f" WHERE {NOT_A_TEST_ACCOUNT}"
        with self._pool.connection() as con:
            return con.execute(sql + " ORDER BY l.id DESC", args).fetchall()
