"""REST API of the MFA service.

All routes live under /api, because the nginx gateway forwards /api/* unchanged.
"""
import logging
import socket
from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg_pool import PoolTimeout

from app import problems
from app.api import admin as admin_api
from app.api import auth as auth_api
from app.api import me as me_api
from app.api import password_resets as password_resets_api
from app.api import users as users_api
from app.config import Settings
from app.db import create_pool, migrate, wait_for_db
from app.repositories.users import UserRepository
from app.services.accounts import ensure_admin

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings.from_env()
    wait_for_db(settings.database_url, settings.db_connect_attempts)
    migrate(settings.database_url)
    pool = create_pool(settings.database_url)
    if ensure_admin(UserRepository(pool), settings.admin_email, settings.admin_password):
        log.info("Created admin account %s", settings.admin_email)
    app.state.pool = pool
    app.state.settings = settings
    yield
    pool.close()


app = FastAPI(
    title="MFA Service API",
    version="0.11.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
problems.install(app)

# Which backend instance answered: the container's hostname. With several instances
# behind the nginx gateway this shows the load balancing at work.
INSTANCE = socket.gethostname()


@app.middleware("http")
async def instance_header(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Instance"] = INSTANCE
    return response

app.include_router(users_api.router)
app.include_router(auth_api.router)
app.include_router(me_api.router)
app.include_router(admin_api.router)
app.include_router(password_resets_api.router)


@app.get("/api/health")
def health() -> dict:
    """Liveness: the process is up and answers requests."""
    return {"status": "ok", "instance": INSTANCE}


@app.get("/api/ready")
def ready(request: Request) -> JSONResponse:
    """Readiness: the database answers. 503 while it does not."""
    try:
        with request.app.state.pool.connection(timeout=2) as con:
            con.execute("SELECT 1")
    except (psycopg.OperationalError, PoolTimeout):
        return JSONResponse({"status": "not ready", "database": "unreachable"}, status_code=503)
    return JSONResponse({"status": "ready", "database": "ok"})
