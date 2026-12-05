"""Repository for the history of successful logins (both factors)."""
from psycopg_pool import ConnectionPool


class LoginRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def record(self, user_id: int, method: str) -> None:
        with self._pool.connection() as con:
            con.execute("INSERT INTO logins (user_id, method) VALUES (%s, %s)", (user_id, method))

    def count(self, user_id: int) -> int:
        with self._pool.connection() as con:
            return con.execute("SELECT count(*) FROM logins WHERE user_id = %s", (user_id,)).fetchone()[0]
