"""REST API of the MFA service.

All routes live under /api, because the nginx gateway forwards /api/* unchanged.
"""
import logging
import time
import uuid
from contextlib import asynccontextmanager

import psycopg
import redis
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from psycopg_pool import PoolTimeout

from app import observability, problems
from app.api import admin as admin_api
from app.api import auth as auth_api
from app.api import me as me_api
from app.api import password_resets as password_resets_api
from app.api import users as users_api
from app.config import Settings
from app.db import create_pool, migrate, wait_for_db
from app.mailer import _queue
from app.repositories.users import UserRepository
from app.services.accounts import ensure_admin

observability.setup_logging()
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
    version="0.13.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    lifespan=lifespan,
)
problems.install(app)

# Which backend instance answered: the container's hostname. With several instances
# behind the nginx gateway this shows the load balancing at work.
INSTANCE = observability.INSTANCE


@app.middleware("http")
async def observe(request: Request, call_next):
    """Request ID, X-Instance header, one structured log line and metrics per request."""
    rid = request.headers.get("X-Request-ID") or uuid.uuid4().hex
    token = observability.request_id.set(rid)
    start = time.perf_counter()
    try:
        response = await call_next(request)
    finally:
        observability.request_id.reset(token)
    seconds = time.perf_counter() - start
    # The route template (e.g. /api/v1/password-resets/{token}), never the raw path:
    # tokens must not end up in metrics, and the number of label values stays small.
    route = getattr(request.scope.get("route"), "path", "unmatched")
    if route != "/api/metrics":
        observability.HTTP_REQUESTS.labels(request.method, route, response.status_code).inc()
        observability.HTTP_LATENCY.labels(route).observe(seconds)
        observability.request_id.set(rid)
        log.info("request", extra={"fields": {"method": request.method, "route": route,
                                              "status": response.status_code, "ms": round(seconds * 1000, 1)}})
        observability.request_id.set("-")
    response.headers["X-Instance"] = INSTANCE
    response.headers["X-Request-ID"] = rid
    return response


@app.get("/api/metrics", include_in_schema=False)
def metrics(request: Request) -> Response:
    """Prometheus metrics of this instance. Blocked at the gateway: only Prometheus reads
    it, directly over the internal network."""
    try:
        for state, size in _queue(request.app.state.settings.redis_url).sizes().items():
            observability.MAIL_QUEUE.labels(state).set(size)
    except redis.RedisError:
        pass
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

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
    """Readiness: the database answers (503 while it does not). The mail queue is only
    reported: without it the login still works, mails just wait."""
    try:
        _queue(request.app.state.settings.redis_url).redis.ping()
        mail_queue = "ok"
    except redis.RedisError:
        mail_queue = "unreachable"
    try:
        with request.app.state.pool.connection(timeout=2) as con:
            con.execute("SELECT 1")
    except (psycopg.OperationalError, PoolTimeout):
        return JSONResponse({"status": "not ready", "database": "unreachable", "mail_queue": mail_queue},
                            status_code=503)
    return JSONResponse({"status": "ready", "database": "ok", "mail_queue": mail_queue})
