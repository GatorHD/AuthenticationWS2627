"""Forgotten password: reset link by mail, single use, valid for 30 minutes.

A reset changes only the password. The second factor stays active, so a reset alone
cannot be used to get around MFA.
"""
import logging
from datetime import timedelta
from urllib.parse import urlencode

from app.config import Settings
from app.mailer import send_mail
from app.passwords import hash_password
from app.problems import Problem
from app.repositories.attempts import AttemptRepository
from app.repositories.tokens import TokenRepository
from app.repositories.users import UserRepository
from app.services import registration

log = logging.getLogger(__name__)

RESET_VALID_FOR = timedelta(minutes=30)
INVALID_LINK = "This link is invalid, already used or expired. Request a new one with 'Forgot password?'."


def _send(settings: Settings, to: str, subject: str, body: str) -> None:
    try:
        send_mail(settings, to, subject, body)
    except OSError as exc:  # nobody waits for the result; the log shows it
        log.warning("Password mail could not be sent: %s", exc.__class__.__name__)


def request_link(users: UserRepository, tokens: TokenRepository, settings: Settings, email: str) -> None:
    """Send a reset link if the account exists; otherwise do nothing, silently.

    Runs after the response, so the answer takes equally long for every address.
    """
    user = users.get_by_email(email)
    if user is None:
        return
    minutes = int(RESET_VALID_FOR.total_seconds() // 60)
    link = f"{settings.app_base_url}/?{urlencode({'reset': tokens.create(user.id, 'reset', RESET_VALID_FOR)})}"
    _send(settings, user.email, "Reset your password",
          "Someone asked to reset the password of your MFA Service account.\n\n"
          f"Set a new password with this link (valid for {minutes} minutes, works once):\n{link}\n\n"
          "Your second factor stays active: after the reset you still need it to log in.\n"
          "If you did not ask for this, ignore this mail. Your password stays the same.")


def reset(users: UserRepository, tokens: TokenRepository, attempts: AttemptRepository, settings: Settings,
          token: str, password: str, repeat: str):
    """Set the new password. Returns the 'password changed' mail job.

    The input is checked first, so a typo does not burn the link.
    """
    registration.validate_password(password, repeat)   # same rules as for registration
    user_id = tokens.use(token, "reset")
    if user_id is None:
        raise Problem(400, INVALID_LINK)
    user = users.get_by_id(user_id)
    # Also confirms the address: whoever has the link has access to the mailbox.
    users.set_password(user_id, hash_password(password))
    attempts.clear(user.email)
    return lambda: _send(settings, user.email, "Your password was changed",
                         "The password of your MFA Service account was just changed.\n\n"
                         "If this was not you, someone has access to your mailbox. Secure it and reset "
                         "your password again.")
