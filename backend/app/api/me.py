"""/api/v1/me: the logged-in account (only after both factors)."""
from fastapi import APIRouter, Cookie, Depends, Response, status
from pydantic import BaseModel

from app.api import deps
from app.api.views import login_rows
from app.services import auth

router = APIRouter(prefix="/api/v1/me", tags=["me"])


@router.get("")
def me(mfa_session: str | None = Cookie(default=None),
       sessions=Depends(deps.sessions), logins=Depends(deps.logins)) -> dict:
    session = auth.authenticated(sessions, mfa_session)
    return {
        "email": session.email,
        "role": "admin" if session.is_admin else "user",
        "mfa_method": session.mfa_method,
        "has_app": session.has_app,
        "login_count": logins.count(session.user_id),
    }


@router.get("/logins")
def my_logins(mfa_session: str | None = Cookie(default=None),
              sessions=Depends(deps.sessions), logins=Depends(deps.logins)) -> list[dict]:
    """The own login history, newest first."""
    session = auth.authenticated(sessions, mfa_session)
    return login_rows(logins.history(session.user_id))


class Code(BaseModel):
    code: str


@router.post("/totp", status_code=status.HTTP_201_CREATED)
def start_totp_setup(mfa_session: str | None = Cookie(default=None), sessions=Depends(deps.sessions)) -> dict:
    """Start setting up the authenticator app: secret, otpauth:// address and QR code."""
    return auth.start_totp_setup(sessions, mfa_session)


@router.post("/totp/confirm", status_code=status.HTTP_204_NO_CONTENT)
def confirm_totp_setup(body: Code, mfa_session: str | None = Cookie(default=None),
                       sessions=Depends(deps.sessions), users=Depends(deps.users)) -> Response:
    auth.confirm_totp_setup(sessions, users, mfa_session, body.code)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
