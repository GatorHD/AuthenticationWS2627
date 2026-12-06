"""Shared dependencies for the routers: settings and repositories from the app state."""
from datetime import timedelta

from fastapi import Request

from app.config import Settings
from app.repositories.attempts import AttemptRepository
from app.repositories.logins import LoginRepository
from app.repositories.sessions import SessionRepository
from app.repositories.tokens import TokenRepository
from app.repositories.users import UserRepository


def settings(request: Request) -> Settings:
    return request.app.state.settings


def users(request: Request) -> UserRepository:
    return UserRepository(request.app.state.pool)


def tokens(request: Request) -> TokenRepository:
    return TokenRepository(request.app.state.pool)


def sessions(request: Request) -> SessionRepository:
    return SessionRepository(request.app.state.pool)


def logins(request: Request) -> LoginRepository:
    return LoginRepository(request.app.state.pool)


MAX_FAILURES = 5
LOCK_FOR = timedelta(minutes=15)


def attempts(request: Request) -> AttemptRepository:
    return AttemptRepository(request.app.state.pool, MAX_FAILURES, LOCK_FOR,
                             request.app.state.settings.lockout_enabled)
