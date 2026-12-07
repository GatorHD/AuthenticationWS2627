# AuthenticationWS2627

Multi-factor authentication as a distributed system: project for the course Distributed Systems, HFT Stuttgart, winter semester 2026/27.

> **Status:** v0.14.0, all features of the original app, load balancing, rate limiting, resilience, asynchronous mail, observability, and automated tests (84 backend tests, 95 % coverage, end-to-end smoke test, CI on GitHub).

## Architecture

```mermaid
flowchart LR
    B[Browser] -->|HTTP :8080| GW[frontend<br/>nginx: pages + API gateway]
    GW -->|/api/* REST<br/>round robin| BE1[backend #1<br/>FastAPI]
    GW -->|/api/* REST<br/>round robin| BE2[backend #2<br/>FastAPI]
    BE1 & BE2 -->|SQL| DB[(db<br/>PostgreSQL)]
    BE1 & BE2 -->|LPUSH mail| Q[(redis<br/>mail queue)]
    Q -->|BLMOVE| W[mail-worker]
    W -->|SMTP| MAIL[mail<br/>Mailpit]
    B -.->|:8025 web UI| MAIL
```

| Container | Technology | Purpose | Host port |
|---|---|---|---|
| `frontend` | nginx | Serves the pages, forwards `/api/*` to the backend instances (single entry point, load balancing, rate limiting) | `8080` |
| `backend` | Python 3.12, FastAPI | REST API with the application logic; 2 instances by default (`BACKEND_REPLICAS`) | none, only reachable through `frontend` |
| `db` | PostgreSQL 16 | Persistent storage (volume `pgdata`) | none |
| `redis` | Redis 7.4 | Queue for outgoing mails, append-only file (volume `redisdata`) | none |
| `mail-worker` | same image as `backend` | Takes mails from the queue and delivers them over SMTP, with retries | none |
| `prometheus`, `grafana` | Prometheus 2.55, Grafana 11.3 | Optional (profile `observability`): metrics and dashboard | `9090`, `3000` |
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
| POST | `/api/v1/auth/login` | Login step 1 (`email`, `password`). Starts a login in state `mfa_pending` and sets the session cookie | `200` / `401` / `403` (not confirmed) / `423` (locked) |
| GET | `/api/v1/auth/login` | The login in progress: account and the second factors it can use | `200` / `401` |
| POST | `/api/v1/auth/login/mail-code` | Sends a 6-digit code by mail (valid for 5 minutes); a new code replaces the old one | `202` / `401` / `503` (mail server down) |
| POST | `/api/v1/auth/login/verify` | Login step 2 (`method`: `mail` or `app`, `code`). Replaces the pending session with a new authenticated one (new cookie) | `200` / `401` (wrong or used) / `410` (expired) |
| POST | `/api/v1/auth/logout` | Ends the session, whatever its state | `204` |
| GET | `/api/v1/me` | The logged-in account: email, role, second factor of this session, number of logins | `200` / `401` |
| POST | `/api/v1/password-resets` | Request a reset link (`email`). Same answer for every address; the link is valid for 30 minutes and works once | `202` |
| PUT | `/api/v1/password-resets/{token}` | Set a new password (`password`, `repeat`). Only the password changes, the second factor stays | `204` / `400` |
| GET | `/api/v1/me/logins` | The own login history, newest first | `200` / `401` |
| GET | `/api/v1/admin/users` | All accounts (admins only) | `200` / `401` / `403` |
| GET | `/api/v1/admin/logins` | All logins, newest first (admins only) | `200` / `401` / `403` |
| POST | `/api/v1/me/totp` | Start setting up the authenticator app: secret, `otpauth://` address and QR code (SVG) | `201` / `401` / `409` (already active) |
| POST | `/api/v1/me/totp/confirm` | Confirm the setup with a first code from the app (`code`) | `204` / `400` |

**Lockout:** 5 failed attempts (password or code) lock the address for 15 minutes (`423`). The counter is kept per address in the database, also for unknown addresses, so it holds across tabs, sessions and backend instances, and is counted with one atomic statement. A wrong code that triggers the lock also ends the half-finished login. `LOCKOUT_ENABLED=false` switches it off, only for experiments against your own setup.

TOTP is our own implementation of RFC 6238 (`backend/app/totp.py`, tested with the RFC test vectors), taken over from the original project: SHA-1, 6 digits, 30-second steps, one step of clock drift allowed. A code works only once: the last used time step is stored, and the check is a single conditional `UPDATE`, so two backend instances cannot both accept the same code. Try it with Ente Auth, 2FAS, Google or Microsoft Authenticator.

The login is a small state machine kept in the `sessions` table (`mfa_pending` → `authenticated`), not in a backend process, so any backend instance can continue a login another one started. The mail code is stored only as a hash in the pending session. After the second factor the pending session is replaced by a new one with a fresh token, in one transaction: a parallel request with the same code (maybe on another instance) finds nothing to replace. The cookie `mfa_session` holds a random token (`HttpOnly`, `SameSite=Strict`, path `/api`); the database stores only its hash. Set `COOKIE_SECURE=true` when the app runs behind HTTPS.

Try the registration: create an account on the start page, open the mail in Mailpit and click the link.

## Patterns: gateway, load balancing, rate limiting

- **API gateway:** the browser talks only to nginx on port 8080. Pages and API share one origin, so there is no CORS and the session cookie stays `HttpOnly`. The backend has no port on the host.
- **Stateless backend, load balancing:** all state (sessions, codes, lockout counters) is in PostgreSQL, so any instance can answer any request. nginx distributes requests round robin over all instances; it resolves the service name `backend` through Docker's DNS every 5 seconds, so scaling needs no restart. Every API answer carries the header `X-Instance` (shown small in the bottom right corner of the pages).
- **Rate limiting:** nginx lets 5 requests per second per client address through to `/api/v1/auth/` (bursts of 10) and answers the rest with `429`, in the same problem+json format as the backend.

Try it:

```bash
python scripts/demo_load_balancing.py http://localhost:8080 admin@mfa.local admin
python scripts/demo_rate_limit.py http://localhost:8080
docker compose up -d --scale backend=3 --no-recreate     # a third instance joins without restarting nginx
```

## Pattern: asynchronous mail (producer / consumer)

The backend does not send mail itself. It pushes each mail (login code, confirmation and reset links) into a Redis list and answers at once; the `mail-worker` container takes mails from there and delivers them to the mail server.

- **Decoupled:** a slow or failing mail server never slows down or breaks a request. Requesting a login code takes about 20 ms even while Mailpit is down.
- **Retries with backoff:** a mail that cannot be delivered is tried again after 2, 4, 8 ... seconds (at most 60). After 10 attempts it moves to a dead list (`mail:dead`) for inspection.
- **No mail lost:** taking a mail moves it atomically from `mail:queue` to `mail:processing` (`BLMOVE`). If the worker crashes while sending, the mail goes back to the queue at the next start (at-least-once delivery). Redis writes an append-only file, so queued mails survive a restart.
- If Redis itself is down, requesting a login code answers `503` ("The mail service is not reachable"); `/api/ready` reports `mail_queue: unreachable` but stays ready, because everything else still works.

Try it (stops and starts Mailpit itself):

```bash
python scripts/demo_async_mail.py http://localhost:8080 http://localhost:8025 admin@mfa.local admin
```

## Observability

- **Request ID across services:** nginx gives every request an ID and sends it to the backend as `X-Request-ID`; the backend writes it into its log lines and returns it in the response. The same ID appears in the gateway's access log and in the log of the backend instance that handled the request.
- **Structured logs:** gateway, backend and mail-worker log one JSON object per line (`docker compose logs backend`), e.g. `{"level": "INFO", "instance": "db8a1876146b", "request_id": "de885a3f…", "message": "request", "method": "GET", "route": "/api/health", "status": 200, "ms": 0.7}`. Login codes and tokens are never logged.
- **Metrics:** every backend instance serves `/api/metrics` and the mail-worker serves `:9100/metrics` in the Prometheus format: requests and answer times per route, completed logins per second factor, failed login steps, lockouts, mails sent / retried / dead, and the size of the mail queue. The gateway blocks `/api/metrics`; Prometheus reads it directly over the internal network. Routes are recorded as templates (`/api/v1/password-resets/{token}`), so no token ends up in a metric.
- **Prometheus and Grafana** (optional profile): Prometheus finds the backend instances itself through Docker's DNS, so a scaled-up instance shows up without a config change. Grafana comes with the dashboard "MFA Service".

```bash
docker compose --profile observability up -d
```

- Grafana: http://localhost:3000 (dashboard visible without login; admin password `GRAFANA_ADMIN_PASSWORD`)
- Prometheus: http://localhost:9090 (Status → Targets shows every backend instance)

![Grafana dashboard](docs/observability-dashboard.png)

## Frontend

Plain HTML, CSS and JavaScript without a build step, served by nginx (`frontend/public/`).

- `css/tokens.css`: colours, fonts and radii, taken 1:1 from the original Streamlit app
- `css/components.css`: tabs, form card, inputs with password reveal, buttons, cards, chips
- `css/landing.css`: layout of the start page
- `js/ui.js`: tab switching (also with the arrow keys), password reveal, alerts
- `js/api.js`: small client for the REST API, reads problem+json errors, shows which instance answered
- `js/landing.js`: login step 1, registration and the confirmation link (`?verify=`)
- `second-factor.html`, `mail-code.html`: choice of the second factor and the mail code (only with a login in progress)
- `app-code.html`: the code from the authenticator app
- `account.html`, `totp-setup.html`: the logged-in page and the app setup (only after both factors)
- `forgot.html`, `reset-password.html`: forgotten password; the reset link `?reset=` is taken out of the address bar at once
- `docs/reference/`: screenshots of the original app, the template for the rebuild

The fonts Source Sans Pro and Source Code Pro are licensed under the SIL Open Font License (`frontend/public/fonts/OFL.txt`).

## Health and startup

| Endpoint | Meaning |
|---|---|
| `GET /api/health` | Liveness: the backend process answers |
| `GET /api/ready` | Readiness: the database answers too; `503` while it does not |

- Compose starts the backend only after PostgreSQL reports healthy (`pg_isready`).
- The backend also waits on its own: it retries the database connection with exponential backoff (up to 30 attempts), so it survives a database that comes up late.
- On startup the backend applies the numbered SQL files in `backend/migrations/` that are not applied yet (for example `002_totp_setup.sql` was applied to the running database by a plain restart). A PostgreSQL advisory lock makes sure only one backend instance migrates at a time.
- If the database goes away at runtime, every request that needs it fails within about 5 seconds with `503` and the message "The database is not reachable right now" (short pool and connect timeouts) instead of hanging; `/api/ready` answers `503` as well. Once the database is back, the connection pool reconnects without a restart.
- If one backend instance fails, nginx sends requests to the others: a connection error or timeout makes it try the next instance and leave the failed one out for 10 seconds (passive health check). A `503` from the backend itself is passed through unchanged. If no instance answers at all, nginx returns `503` in the same problem+json format.
- The frontend sends a GET request once more after 300 ms when the gateway could not reach a backend, so the one request that is in flight at the moment an instance fails does not show an error. GET is idempotent; POST is never repeated.
- All containers use `restart: unless-stopped` and come back after a crash or a Docker restart.

Try both failure scenarios with one script (it stops and starts the containers itself):

```bash
python scripts/demo_resilience.py http://localhost:8080 admin@mfa.local admin
```

## Tests

**Backend tests** run in the backend container against their own database `mfa_test` (created and removed for each run) and the real Redis and Mailpit containers, on keys of their own:

```bash
docker compose run --rm backend pytest --cov=app
```

84 tests, 95 % line coverage. They cover registration, both second factors (including the RFC 6238 test vectors), sessions, lockout, password reset, roles, the mail queue and worker, the error format and observability.

**Smoke test** against the running system, through the gateway like a browser; it reads codes and links from Mailpit's API (29 checks: registration and confirmation, login with mail code, app setup and app login, history, password reset, lockout, rate limit, roles, load balancing):

```bash
python scripts/smoke_test.py http://localhost:8080 http://localhost:8025
```

**CI:** GitHub Actions (`.github/workflows/ci.yml`) builds all containers on every push, runs the backend tests and then the smoke test.
