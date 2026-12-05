"""REST API of the MFA service.

All routes live under /api, because the nginx gateway forwards /api/* unchanged.
"""
from fastapi import FastAPI

app = FastAPI(
    title="MFA Service API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)


@app.get("/api/health")
def health() -> dict:
    """Liveness: the process is up and answers requests."""
    return {"status": "ok"}
