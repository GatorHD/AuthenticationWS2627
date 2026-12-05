"""Login, step 1 (password) and logout."""
from datetime import timedelta

from app.passwords import hash_password, verify_password
from app.problems import Problem
from app.repositories.sessions import Session, SessionRepository
from app.repositories.users import UserRepository

PENDING_VALID_FOR = timedelta(minutes=10)   # time to finish the second factor
WRONG_LOGIN = "Email or password is wrong."
NOT_VERIFIED = ("Please confirm your email address first: open the link we sent you. "
                "No mail? Use 'Forgot password?' to get a new link.")

# Checked when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = hash_password("dummy-password-for-timing")


def methods(session: Session) -> list[str]:
    """Second factors this account can use: mail always, the app once it is set up."""
    return ["app", "mail"] if session.has_app else ["mail"]


def login(users: UserRepository, sessions: SessionRepository, email: str, password: str) -> str:
    """Check the password and start a login in state mfa_pending. Returns the session token."""
    user = users.get_by_email(email)
    password_ok = verify_password(user.password_hash if user else _DUMMY_HASH, password)
    if user is None or not password_ok:
        raise Problem(401, WRONG_LOGIN)           # same text for unknown email and wrong password
    if not user.verified:
        raise Problem(403, NOT_VERIFIED)          # only shown to someone who knows the password
    return sessions.create(user.id, "mfa_pending", PENDING_VALID_FOR)


def pending(sessions: SessionRepository, token: str | None) -> Session:
    session = sessions.get(token)
    if session is None or session.state != "mfa_pending":
        raise Problem(401, "No login in progress. Please log in again.")
    return session
