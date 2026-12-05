# AuthenticationWS2627

Multi-factor authentication as a distributed system: project for the course Distributed Systems, HFT Stuttgart, winter semester 2026/27.

> **Status:** v0.1.0, project skeleton. All four containers start; the login follows in the next iterations.

## Architecture

```mermaid
flowchart LR
    B[Browser] -->|HTTP :8080| GW[frontend<br/>nginx: pages + API gateway]
    GW -->|/api/* REST| BE[backend<br/>FastAPI]
    BE -->|SQL| DB[(db<br/>PostgreSQL)]
    BE -->|SMTP| MAIL[mail<br/>Mailpit]
    B -.->|:8025 web UI| MAIL
```

| Container | Technology | Purpose | Host port |
|---|---|---|---|
| `frontend` | nginx | Serves the pages and forwards `/api/*` to the backend (single entry point) | `8080` |
| `backend` | Python 3.12, FastAPI | REST API with the application logic | none, only reachable through `frontend` |
| `db` | PostgreSQL 16 | Persistent storage (volume `pgdata`) | none |
| `mail` | Mailpit | Catches all outgoing mail and shows it in a web UI | `8025` |

## Getting started

Requires Docker with Docker Compose.

```bash
git clone https://github.com/GatorHD/AuthenticationWS2627.git
cd AuthenticationWS2627
cp .env.example .env    # change the database password
docker compose up --build
```

- Application: http://localhost:8080
- API health check: http://localhost:8080/api/health
- API documentation (OpenAPI): http://localhost:8080/api/docs
- Mailpit: http://localhost:8025

If another project already uses port 8080 or 8025, set `FRONTEND_PORT` and `MAILPIT_PORT` in `.env`.

## Tests

```bash
docker compose run --rm --no-deps backend pytest
```
