"""/api/v1/password-resets: forgotten password."""
from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from pydantic import BaseModel

from app.api import deps
from app.services import password_reset

router = APIRouter(prefix="/api/v1/password-resets", tags=["password-resets"])


class ResetRequest(BaseModel):
    email: str


class NewPassword(BaseModel):
    password: str
    repeat: str


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def request_link(body: ResetRequest, background: BackgroundTasks, users=Depends(deps.users),
                 tokens=Depends(deps.tokens), settings=Depends(deps.settings)) -> dict:
    """Same answer for every address; the lookup and the mail run after the response."""
    background.add_task(password_reset.request_link, users, tokens, settings, body.email)
    return {"status": "accepted", "valid_minutes": int(password_reset.RESET_VALID_FOR.total_seconds() // 60)}


@router.put("/{token}", status_code=status.HTTP_204_NO_CONTENT)
def set_password(token: str, body: NewPassword, background: BackgroundTasks, users=Depends(deps.users),
                 tokens=Depends(deps.tokens), attempts=Depends(deps.attempts),
                 settings=Depends(deps.settings)) -> Response:
    background.add_task(password_reset.reset(users, tokens, attempts, settings, token, body.password, body.repeat))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
