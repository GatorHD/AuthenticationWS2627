"""/api/v1/me: the logged-in account (only after both factors)."""
from fastapi import APIRouter, Cookie, Depends

from app.api import deps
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
