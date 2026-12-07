"""Login as a state machine: password (step 1), second factor (step 2), session."""
import math
from datetime import timedelta

from app import totp
from app.observability import LOCKOUTS, LOGIN_FAILURES, LOGINS
from app.config import Settings
from app.passwords import hash_password, verify_password
from app.problems import Problem
from app.repositories.attempts import AttemptRepository
from app.repositories.logins import LoginRepository
from app.repositories.sessions import Session, SessionRepository
from app.repositories.users import UserRepository
from app.services import mail_otp

PENDING_VALID_FOR = timedelta(minutes=10)   # time to finish the second factor
SESSION_VALID_FOR = timedelta(hours=8)      # an authenticated session
NO_APP = ("No authenticator app is set up for this account yet. "
          "Log in with Mail, then choose 'Set up authenticator app'.")
WRONG_LOGIN = "Email or password is wrong."
NOT_VERIFIED = ("Please confirm your email address first: open the link we sent you. "
                "No mail? Use 'Forgot password?' to get a new link.")

# Checked when the email is unknown, so a wrong email takes as long as a wrong password.
_DUMMY_HASH = hash_password("dummy-password-for-timing")


def lock_message(seconds: int) -> str:
    """The same text for every address, registered or not."""
    minutes = max(1, math.ceil(seconds / 60))
    return f"Too many failed attempts. Please try again in {minutes} minute{'s' if minutes > 1 else ''}."


def _locked(attempts: AttemptRepository, email: str) -> Problem:
    return Problem(423, lock_message(attempts.locked_for(email)))


def methods(session: Session) -> list[str]:
    """Second factors this account can use: mail always, the app once it is set up."""
    return ["app", "mail"] if session.has_app else ["mail"]


def login(users: UserRepository, sessions: SessionRepository, attempts: AttemptRepository,
          email: str, password: str) -> str:
    """Check the password and start a login in state mfa_pending. Returns the session token."""
    if attempts.locked_for(email):
        raise _locked(attempts, email)
    user = users.get_by_email(email)
    password_ok = verify_password(user.password_hash if user else _DUMMY_HASH, password)
    if user is None or not password_ok:
        LOGIN_FAILURES.labels("password").inc()
        if attempts.record_failure(email):        # counted for unknown addresses too
            LOCKOUTS.inc()
            raise _locked(attempts, email)
        raise Problem(401, WRONG_LOGIN)           # same text for unknown email and wrong password
    if not user.verified:
        raise Problem(403, NOT_VERIFIED)          # only shown to someone who knows the password
    return sessions.create(user.id, "mfa_pending", PENDING_VALID_FOR)


def pending(sessions: SessionRepository, token: str | None) -> Session:
    session = sessions.get(token)
    if session is None or session.state != "mfa_pending":
        raise Problem(401, "No login in progress. Please log in again.")
    return session


def authenticated(sessions: SessionRepository, token: str | None) -> Session:
    session = sessions.get(token)
    if session is None or session.state != "authenticated":
        raise Problem(401, "Please log in.")
    return session


def admin(sessions: SessionRepository, token: str | None) -> Session:
    session = authenticated(sessions, token)
    if not session.is_admin:
        raise Problem(403, "This page is for admins only.")
    return session


def send_mail_code(sessions: SessionRepository, settings: Settings, token: str | None) -> None:
    """Queue a new code for the mail-worker; only then does it replace the older one."""
    session = pending(sessions, token)
    code = mail_otp.new_code()
    try:
        mail_otp.send(settings, session.email, code)
    except OSError as exc:            # the mail queue (Redis) is down
        raise Problem(503, "The mail service is not reachable right now. Please try again in a moment.") from exc
    sessions.set_mail_code(token, mail_otp.code_hash(code), mail_otp.VALID_FOR)


def verify_second_factor(sessions: SessionRepository, users: UserRepository, logins: LoginRepository,
                         attempts: AttemptRepository, token: str | None, method: str, code: str) -> str:
    """Check the second factor. Returns the token of the new authenticated session.

    A wrong code counts against the account. When the account gets locked (maybe from
    another tab), the half-finished login ends: the caller goes back to the start page.
    """
    session = pending(sessions, token)

    def failed(message: str) -> Problem:
        LOGIN_FAILURES.labels("code").inc()
        if attempts.record_failure(session.email):
            LOCKOUTS.inc()
            sessions.delete(token)
            return _locked(attempts, session.email)
        return Problem(401, message)

    if attempts.locked_for(session.email):
        sessions.delete(token)
        raise _locked(attempts, session.email)
    if method == "mail":
        result = mail_otp.check(session.mail_code_hash, session.mail_code_valid, code)
        if result == "expired":
            raise Problem(410, "The code has expired. Please request a new one.")
        if result == "wrong":
            raise failed("The code is wrong.")
    elif method == "app":
        secret, last_step = users.get_totp(session.user_id)
        if secret is None:
            raise Problem(400, NO_APP)
        step = totp.matching_step(secret, code, last_step)
        if step is None or not users.use_totp_step(session.user_id, step):
            raise failed("The code is wrong or has already been used. Wait for the next code.")
    else:
        raise Problem(400, "Unknown method. Use 'mail' or 'app'.")
    new_token = sessions.authenticate(token, method, SESSION_VALID_FOR)
    if new_token is None:            # the code was just used by another request
        raise Problem(401, "No login in progress. Please log in again.")
    attempts.clear(session.email)
    logins.record(session.user_id, method)
    LOGINS.labels(method).inc()
    return new_token


def start_totp_setup(sessions: SessionRepository, token: str | None) -> dict:
    """New secret for the authenticator app; it waits in the session until confirmed."""
    session = authenticated(sessions, token)
    if session.has_app:
        raise Problem(409, "The authenticator app is already active for this account.")
    secret = totp.new_secret()
    sessions.set_totp_pending(token, secret)
    uri = totp.provisioning_uri(secret, session.email)
    return {"secret": secret, "otpauth_uri": uri, "qr_code": totp.qr_svg_data_url(uri),
            "digits": totp.DIGITS, "period": totp.PERIOD, "algorithm": "SHA1"}


def confirm_totp_setup(sessions: SessionRepository, users: UserRepository, token: str | None, code: str) -> None:
    session = authenticated(sessions, token)
    if not session.totp_pending_secret:
        raise Problem(400, "No setup in progress. Start it again with 'Set up authenticator app'.")
    step = totp.matching_step(session.totp_pending_secret, code, None)
    if step is None:
        raise Problem(400, "The code does not match. Check that the phone's time is set automatically.")
    users.enable_totp(session.user_id, session.totp_pending_secret, step)
    sessions.set_totp_pending(token, None)
