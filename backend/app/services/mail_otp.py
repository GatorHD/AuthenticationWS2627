"""Second factor by mail: 6-digit code, valid for 5 minutes, single use.

Only the hash of the code is stored (in the pending session); codes are compared
in constant time.
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from app.config import Settings
from app.mailer import send_mail

CODE_LENGTH = 6
VALID_FOR = timedelta(minutes=5)


def code_hash(code: str) -> str:
    return hashlib.sha256(code.strip().encode()).hexdigest()


def new_code() -> str:
    return "".join(secrets.choice("0123456789") for _ in range(CODE_LENGTH))


def check(stored_hash: str | None, still_valid: bool, entered: str) -> str:
    """Return 'ok', 'expired' or 'wrong'."""
    if not stored_hash or not still_valid:
        return "expired"
    return "ok" if hmac.compare_digest(stored_hash, code_hash(entered)) else "wrong"


def send(settings: Settings, to: str, code: str) -> None:
    minutes = int(VALID_FOR.total_seconds() // 60)
    send_mail(settings, to, f"Your login code: {code}",
              f"Your login code is {code}\n\n"
              f"It is valid for {minutes} minutes and can be used only once.\n"
              "If you did not try to log in, someone knows your password: change it.")
