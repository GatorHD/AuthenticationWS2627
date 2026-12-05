"""Repository for single-use links (email confirmation, password reset).

Only the SHA-256 hash of a token is stored; the token itself exists only in the mail.
"""
import hashlib
import secrets
from datetime import timedelta

from psycopg_pool import ConnectionPool


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class TokenRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create(self, user_id: int, purpose: str, valid_for: timedelta) -> str:
        """New random token; older tokens of the same user and purpose become invalid."""
        token = secrets.token_urlsafe(32)
        with self._pool.connection() as con:
            con.execute("DELETE FROM tokens WHERE user_id = %s AND purpose = %s", (user_id, purpose))
            con.execute("INSERT INTO tokens (token_hash, user_id, purpose, expires_at) "
                        "VALUES (%s, %s, %s, now() + %s)", (_hash(token), user_id, purpose, valid_for))
        return token

    def use(self, token: str, purpose: str) -> int | None:
        """Redeem a token once. Returns the user id, or None if unknown, used or expired.

        DELETE ... RETURNING is atomic: if two requests (maybe on two backend instances)
        redeem the same token at once, only one of them gets the row.
        """
        with self._pool.connection() as con:
            row = con.execute("DELETE FROM tokens WHERE token_hash = %s AND purpose = %s "
                              "RETURNING user_id, expires_at > now()",
                              (_hash(token or ""), purpose)).fetchone()
        if row is None or not row[1]:
            return None
        return row[0]
