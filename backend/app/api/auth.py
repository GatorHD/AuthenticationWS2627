"""/api/v1/auth: the login as a state machine over REST.

POST /auth/login     password correct -> session in state mfa_pending (cookie)
GET  /auth/login     the login in progress (for the second-factor page)
POST /auth/logout    end the session, whatever its state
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


def _login_view(session) -> dict:
    return {"state": session.state, "email": session.email, "methods": auth.methods(session)}


@router.post("/login")
def login(body: Credentials, response: Response,
          users=Depends(deps.users), sessions=Depends(deps.sessions), settings=Depends(deps.settings)) -> dict:
    token = auth.login(users, sessions, body.email, body.password)
    response.set_cookie(COOKIE, token, max_age=int(auth.PENDING_VALID_FOR.total_seconds()),
                        httponly=True, samesite="strict", secure=settings.cookie_secure, path="/api")
    return _login_view(sessions.get(token))


@router.get("/login")
def current_login(mfa_session: str | None = Cookie(default=None), sessions=Depends(deps.sessions)) -> dict:
    return _login_view(auth.pending(sessions, mfa_session))


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response, mfa_session: str | None = Cookie(default=None),
           sessions=Depends(deps.sessions)) -> Response:
    sessions.delete(mfa_session)
    response.delete_cookie(COOKIE, path="/api")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
