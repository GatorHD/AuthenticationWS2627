# AuthenticationWS2627

Multi-factor authentication as a distributed system: project for the course Distributed Systems, HFT Stuttgart, winter semester 2026/27.

> **Status:** v0.6.0, complete login with password and a code by mail. The authenticator app follows in the next iteration.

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
- API documentation (OpenAPI): http://localhost:8080/api/docs
- Mailpit: http://localhost:8025
- Admin account (created on the first start): `ADMIN_EMAIL` / `ADMIN_PASSWORD` from `.env`, default `admin@mfa.local` / `admin`

If another project already uses port 8080 or 8025, set `FRONTEND_PORT` and `MAILPIT_PORT` in `.env`.

## API

All routes are under `/api/v1` and documented at `/api/docs`. Errors use one format, `application/problem+json` (RFC 9457), and the frontend shows their `detail` text.

| Method | Path | Purpose | Answer |
|---|---|---|---|
| POST | `/api/v1/users` | Register (`email`, `password`, `repeat`). The same answer for a new and a taken address; the mail goes out after the response | `202` / `400` |
| POST | `/api/v1/users/verify` | Confirm the address with the token from the mail link (`token`); a token works once and for 24 hours | `204` / `400` |
| POST | `/api/v1/auth/login` | Login step 1 (`email`, `password`). Starts a login in state `mfa_pending` and sets the session cookie | `200` / `401` / `403` (not confirmed) |
| GET | `/api/v1/auth/login` | The login in progress: account and the second factors it can use | `200` / `401` |
| POST | `/api/v1/auth/login/mail-code` | Sends a 6-digit code by mail (valid for 5 minutes); a new code replaces the old one | `202` / `401` / `503` (mail server down) |
| POST | `/api/v1/auth/login/verify` | Login step 2 (`method`: `mail`, `code`). Replaces the pending session with a new authenticated one (new cookie) | `200` / `401` (wrong) / `410` (expired) |
| POST | `/api/v1/auth/logout` | Ends the session, whatever its state | `204` |
| GET | `/api/v1/me` | The logged-in account: email, role, second factor of this session, number of logins | `200` / `401` |

The login is a small state machine kept in the `sessions` table (`mfa_pending` → `authenticated`), not in a backend process, so any backend instance can continue a login another one started. The mail code is stored only as a hash in the pending session. After the second factor the pending session is replaced by a new one with a fresh token, in one transaction: a parallel request with the same code (maybe on another instance) finds nothing to replace. The cookie `mfa_session` holds a random token (`HttpOnly`, `SameSite=Strict`, path `/api`); the database stores only its hash. Set `COOKIE_SECURE=true` when the app runs behind HTTPS.

Try the registration: create an account on the start page, open the mail in Mailpit and click the link.

## Frontend

Plain HTML, CSS and JavaScript without a build step, served by nginx (`frontend/public/`).

- `css/tokens.css`: colours, fonts and radii, taken 1:1 from the original Streamlit app
- `css/components.css`: tabs, form card, inputs with password reveal, buttons, cards, chips
- `css/landing.css`: layout of the start page
- `js/ui.js`: tab switching (also with the arrow keys), password reveal, alerts
- `js/api.js`: small client for the REST API, reads problem+json errors
- `js/landing.js`: login step 1, registration and the confirmation link (`?verify=`)
- `second-factor.html`, `mail-code.html`: choice of the second factor and the mail code (only with a login in progress)
- `account.html`: the logged-in page (only after both factors)
- `docs/reference/`: screenshots of the original app, the template for the rebuild

The font Source Sans Pro is licensed under the SIL Open Font License (`frontend/public/fonts/OFL.txt`).

## Health and startup

| Endpoint | Meaning |
|---|---|
| `GET /api/health` | Liveness: the backend process answers |
| `GET /api/ready` | Readiness: the database answers too; `503` while it does not |

- Compose starts the backend only after PostgreSQL reports healthy (`pg_isready`).
- The backend also waits on its own: it retries the database connection with exponential backoff (up to 30 attempts), so it survives a database that comes up late.
- On startup the backend applies the numbered SQL files in `backend/migrations/` that are not applied yet. A PostgreSQL advisory lock makes sure only one backend instance migrates at a time.
- If the database goes away at runtime, `/api/ready` answers `503`; once it is back, the connection pool reconnects without a restart.

Try it:

```bash
docker compose stop db && curl -i http://localhost:8080/api/ready   # 503
docker compose start db && sleep 5 && curl -i http://localhost:8080/api/ready   # 200
```

## Tests

The tests run in the backend container against their own database `mfa_test`, which is created and removed for each run.

```bash
docker compose run --rm backend pytest
```
