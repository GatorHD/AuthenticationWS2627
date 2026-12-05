"""/api/v1/users: registration and email confirmation."""
from fastapi import APIRouter, BackgroundTasks, Depends, Response, status
from pydantic import BaseModel

from app.api import deps
from app.problems import Problem
from app.services import registration

router = APIRouter(prefix="/api/v1/users", tags=["users"])


class Registration(BaseModel):
    email: str
    password: str
    repeat: str


class Confirmation(BaseModel):
    token: str


@router.post("", status_code=status.HTTP_202_ACCEPTED)
def register(body: Registration, background: BackgroundTasks,
             users=Depends(deps.users), tokens=Depends(deps.tokens), settings=Depends(deps.settings)) -> dict:
    """Same answer for a new and a taken address. The mail goes out after the response."""
    registration.validate(body.email, body.password, body.repeat)
    background.add_task(registration.register(users, tokens, settings, body.email, body.password))
    return {"status": "accepted"}


@router.post("/verify", status_code=status.HTTP_204_NO_CONTENT)
def verify(body: Confirmation, users=Depends(deps.users), tokens=Depends(deps.tokens)) -> Response:
    if not registration.verify(users, tokens, body.token):
        raise Problem(400, "This confirmation link is invalid or has expired. "
                           "Use 'Forgot password?' to get a new link.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
