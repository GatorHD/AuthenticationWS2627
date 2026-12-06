"""/api/v1/auth: the login as a state machine over REST.

POST /auth/login             password correct -> session in state mfa_pending (cookie)
GET  /auth/login             the login in progress (for the second-factor page)
POST /auth/login/mail-code   send a code by mail (a new code replaces the old one)
POST /auth/login/verify      second factor correct -> new session in state authenticated
POST /auth/logout            end the session, whatever its state
"""
from fastapi import APIRouter, Cookie, Depends, Response, status
from pydantic import BaseModel

from app.api import deps
from app.services import auth

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

COOKIE = "mfa_session"


class Credentials(BaseModel):
    email: str
    password: str


class SecondFactor(BaseModel):
    method: str      # 'mail' or 'app'
    code: str


def _set_cookie(response: Response, token: str, max_age, settings) -> None:
    response.set_cookie(COOKIE, token, max_age=int(max_age.total_seconds()),
                        httponly=True, samesite="strict", secure=settings.cookie_secure, path="/api")


def _login_view(session) -> dict:
    return {"state": session.state, "email": session.email, "methods": auth.methods(session)}


@router.post("/login")
def login(body: Credentials, response: Response, users=Depends(deps.users), sessions=Depends(deps.sessions),
          attempts=Depends(deps.attempts), settings=Depends(deps.settings)) -> dict:
    token = auth.login(users, sessions, attempts, body.email, body.password)
    _set_cookie(response, token, auth.PENDING_VALID_FOR, settings)
    return _login_view(sessions.get(token))


@router.get("/login")
def current_login(mfa_session: str | None = Cookie(default=None), sessions=Depends(deps.sessions)) -> dict:
    return _login_view(auth.pending(sessions, mfa_session))


@router.post("/login/mail-code", status_code=status.HTTP_202_ACCEPTED)
def mail_code(mfa_session: str | None = Cookie(default=None),
              sessions=Depends(deps.sessions), settings=Depends(deps.settings)) -> dict:
    auth.send_mail_code(sessions, settings, mfa_session)
    return {"valid_seconds": int(auth.mail_otp.VALID_FOR.total_seconds())}


@router.post("/login/verify")
def verify(body: SecondFactor, response: Response, mfa_session: str | None = Cookie(default=None),
           sessions=Depends(deps.sessions), users=Depends(deps.users), logins=Depends(deps.logins),
           attempts=Depends(deps.attempts), settings=Depends(deps.settings)) -> dict:
    token = auth.verify_second_factor(sessions, users, logins, attempts, mfa_session, body.method, body.code)
    _set_cookie(response, token, auth.SESSION_VALID_FOR, settings)
    return {"state": "authenticated"}


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, mfa_session: str | None = Cookie(default=None),
           sessions=Depends(deps.sessions)) -> Response:
    sessions.delete(mfa_session)
    response.delete_cookie(COOKIE, path="/api")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
