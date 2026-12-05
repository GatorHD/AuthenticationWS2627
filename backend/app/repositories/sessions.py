"""Repository for login sessions: the login state machine lives in the database.

The cookie holds a random token; only its SHA-256 hash is stored, so a stolen database
does not contain usable session cookies.
"""
import hashlib
import secrets
from dataclasses import dataclass
from datetime import timedelta

from psycopg.rows import class_row
from psycopg_pool import ConnectionPool


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


@dataclass(frozen=True)
class Session:
    user_id: int
    email: str
    is_admin: bool
    has_app: bool
    state: str               # 'mfa_pending' or 'authenticated'
    mfa_method: str | None
    mail_code_hash: str | None
    mail_code_valid: bool    # a code was sent and has not expired
    totp_pending_secret: str | None   # authenticator app being set up


class SessionRepository:
    def __init__(self, pool: ConnectionPool) -> None:
        self._pool = pool

    def create(self, user_id: int, state: str, valid_for: timedelta) -> str:
        token = secrets.token_urlsafe(32)
        with self._pool.connection() as con:
            con.execute("INSERT INTO sessions (token_hash, user_id, state, expires_at) "
                        "VALUES (%s, %s, %s, now() + %s)", (_hash(token), user_id, state, valid_for))
        return token

    def get(self, token: str | None) -> Session | None:
        """The session behind a cookie value, or None if unknown or expired."""
        if not token:
            return None
        with self._pool.connection() as con:
            cur = con.cursor(row_factory=class_row(Session))
            return cur.execute(
                "SELECT u.id AS user_id, u.email, u.is_admin, u.totp_secret IS NOT NULL AS has_app, "
                "s.state, s.mfa_method, s.mail_code_hash, "
                "coalesce(s.mail_code_expires_at > now(), false) AS mail_code_valid, s.totp_pending_secret "
                "FROM sessions s JOIN users u ON u.id = s.user_id "
                "WHERE s.token_hash = %s AND s.expires_at > now()", (_hash(token),)).fetchone()

    def set_mail_code(self, token: str, code_hash: str, valid_for: timedelta) -> None:
        """Store the hash of a new mail code; an older code of this login becomes invalid."""
        with self._pool.connection() as con:
            con.execute("UPDATE sessions SET mail_code_hash = %s, mail_code_expires_at = now() + %s "
                        "WHERE token_hash = %s", (code_hash, valid_for, _hash(token)))

    def set_totp_pending(self, token: str, secret: str | None) -> None:
        with self._pool.connection() as con:
            con.execute("UPDATE sessions SET totp_pending_secret = %s WHERE token_hash = %s",
                        (secret, _hash(token)))

    def authenticate(self, token: str, method: str, valid_for: timedelta) -> str | None:
        """Finish the login: replace the pending session with a new authenticated one.

        A fresh token after the second factor means a cookie seen before the login is
        worthless afterwards. Returns None if the pending session was already used,
        e.g. by a parallel request on another backend instance.
        """
        new_token = secrets.token_urlsafe(32)
        with self._pool.connection() as con, con.transaction():
            row = con.execute("DELETE FROM sessions WHERE token_hash = %s AND state = 'mfa_pending' "
                              "RETURNING user_id", (_hash(token),)).fetchone()
            if row is None:
                return None
            con.execute("INSERT INTO sessions (token_hash, user_id, state, mfa_method, expires_at) "
                        "VALUES (%s, %s, 'authenticated', %s, now() + %s)",
                        (_hash(new_token), row[0], method, valid_for))
        return new_token

    def delete(self, token: str | None) -> None:
        if not token:
            return
        with self._pool.connection() as con:
            con.execute("DELETE FROM sessions WHERE token_hash = %s", (_hash(token),))
