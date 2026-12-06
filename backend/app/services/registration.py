"""Registration with email confirmation (F-01 of the original project)."""
import logging
from datetime import timedelta
from urllib.parse import urlencode

from app.config import Settings
from app.mailer import send_mail
from app.passwords import hash_password
from app.problems import Problem
from app.repositories.tokens import TokenRepository
from app.repositories.users import UserRepository

log = logging.getLogger(__name__)

MIN_PASSWORD_LENGTH = 8
VERIFY_VALID_FOR = timedelta(hours=24)


def validate(email: str, password: str, repeat: str) -> None:
    """Same rules and messages as the original app."""
    if "@" not in email or "." not in email.split("@")[-1]:
        raise Problem(400, "Please enter a valid email address.")
    validate_password(password, repeat)


def validate_password(password: str, repeat: str) -> None:
    """Password rules for registration and reset."""
    if len(password) < MIN_PASSWORD_LENGTH:
        raise Problem(400, f"The password needs at least {MIN_PASSWORD_LENGTH} characters.")
    if password != repeat:
        raise Problem(400, "The passwords do not match.")


def register(users: UserRepository, tokens: TokenRepository, settings: Settings,
             email: str, password: str):
    """Create the account and return the mail job to run after the response.

    The caller answers the same way whether the address is new or taken; only the mail
    differs, and only the owner of the mailbox can read it.
    """
    validate(email, password, password)
    user = users.create(email, hash_password(password))
    if user is not None:
        link = f"{settings.app_base_url}/?{urlencode({'verify': tokens.create(user.id, 'verify', VERIFY_VALID_FOR)})}"
        hours = int(VERIFY_VALID_FOR.total_seconds() // 3600)
        subject = "Confirm your email address"
        body = ("Welcome to MFA Service.\n\n"
                f"Confirm your address with this link (valid for {hours} hours):\n{link}\n\n"
                "If you did not create an account, ignore this mail.")
        to = user.email
    else:
        to = email.strip().lower()
        subject = "Someone tried to register with your address"
        body = ("Someone tried to create a new account with this email address, "
                "but an account already exists.\n\n"
                "If this was you and you forgot your password, use 'Forgot password?' "
                f"on the login page: {settings.app_base_url}\n"
                "If it was not you, you can ignore this mail.")

    def job() -> None:
        try:
            send_mail(settings, to, subject, body)
        except OSError as exc:  # nobody waits for the result; the log shows it
            log.warning("Registration mail could not be sent: %s", exc.__class__.__name__)

    return job


def verify(users: UserRepository, tokens: TokenRepository, token: str) -> bool:
    user_id = tokens.use(token, "verify")
    if user_id is None:
        return False
    users.mark_verified(user_id)
    return True
