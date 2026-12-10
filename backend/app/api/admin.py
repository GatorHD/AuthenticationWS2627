"""/api/v1/admin: views for admins only (403 for everyone else)."""
from fastapi import APIRouter, Cookie, Depends

from app.api import deps
from app.api.views import login_rows, utc
from app.services import auth

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])


@router.get("/users")
def all_users(mfa_session: str | None = Cookie(default=None),
              sessions=Depends(deps.sessions), users=Depends(deps.users)) -> list[dict]:
    auth.admin(sessions, mfa_session)
    return [{"email": email, "admin": is_admin, "created": utc(created),
             "last_login": utc(last) if last else None}
            for email, is_admin, created, last in users.list_all()]


@router.get("/logins")
def all_logins(mfa_session: str | None = Cookie(default=None),
               sessions=Depends(deps.sessions), logins=Depends(deps.logins)) -> list[dict]:
    auth.admin(sessions, mfa_session)
    return login_rows(logins.history())
