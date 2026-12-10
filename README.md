# AuthenticationWS2627

Multi-factor authentication as a distributed system. A login with a password and a second factor (a code by mail or from an authenticator app), built from independent containers behind an API gateway: load-balanced, stateless backend instances, a database, a message queue with its own worker, and monitoring.

Project for the course **Distributed Systems**, HFT Stuttgart, winter semester 2026/27 (PVL lab). Team of two students.

> **Version 1.4.0.** All features of the original single-process Streamlit app, rebuilt as a distributed system; 85 backend tests (95 % coverage), an end-to-end smoke test and CI on GitHub.

![Start page](docs/screenshots/1-start-page.png)

## Contents

- [PVL requirements](#pvl-requirements)
- [Architecture](#architecture)
- [Open-source tools and their purpose](#open-source-tools-and-their-purpose)
- [Getting started](#getting-started)
- [Using the application](#using-the-application)
- [Distributed systems patterns, with demos](#distributed-systems-patterns-with-demos)
- [API](#api)
- [Tests and CI](#tests-and-ci)
- [Configuration](#configuration)
- [Project structure](#project-structure)
- [How it was built](#how-it-was-built)

## PVL requirements

| Requirement | Where it is met |
|---|---|
| At least 2 services in separate containers, networked protocol | 6 services in 7 containers (+2 optional): gateway, 2 backend instances, database, message queue, mail worker, mail server. HTTP/REST, SQL, Redis protocol, SMTP ([Architecture](#architecture)) |
| A `Dockerfile` per service, start with one command | [`backend/Dockerfile`](backend/Dockerfile), [`frontend/Dockerfile`](frontend/Dockerfile); `docker compose up --build` ([Getting started](#getting-started)) |
| At least one OSS/CNCF tool that enhances the system | **nginx** (gateway, load balancing, rate limiting, failover), **Redis** (message queue for asynchronous mail), **Prometheus** and **Grafana** (metrics, dashboard), PostgreSQL, Mailpit ([Tools](#open-source-tools-and-their-purpose)) |
| README: architecture, tool and purpose, build/run/test, demonstration of metrics or resilience | This file. Each pattern comes with a demo script ([Patterns](#distributed-systems-patterns-with-demos)), metrics with a Grafana dashboard ([Observability](#7-observability-request-ids-json-logs-metrics)) |
| Code quality: structured, modular, maintainable | Backend in layers (API → services → repositories), one error format, configuration by environment, 84 tests with 95 % coverage, CI ([Tests](#tests-and-ci), [Structure](#project-structure)) |
| Deliverables: code, Dockerfiles, compose file, README, optional screenshots | This repository; screenshots in [`docs/`](docs/) |

## Architecture

The app explains this itself on the page **Architecture** (link in the top bar, `/architecture`): a container diagram whose boxes follow the live status, a sequence diagram of one login across both backend instances, and what each container does and what happens when it stops.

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
    P[prometheus] -.->|scrape| BE1 & BE2 & W
    G[grafana] -.-> P
```

| Container | Technology | Purpose | Host port |
|---|---|---|---|
| `frontend` | nginx 1.27 | Serves the pages; API gateway for `/api/*`: load balancing, rate limiting, failover, request IDs | `8080` |
| `backend` | Python 3.12, FastAPI | REST API with the application logic; stateless, 2 instances by default | none (only through the gateway) |
| `db` | PostgreSQL 16 | Accounts, sessions, tokens, lockout counters, login history | none |
| `redis` | Redis 7.4 | Queue for outgoing mails (append-only file) | none |
| `mail-worker` | same image as `backend` | Takes mails from the queue and delivers them over SMTP, with retries | none |
| `mail` | Mailpit | Local mail server: catches every mail and shows it in a web UI | `8025` |
| `prometheus`, `grafana` | Prometheus 2.55, Grafana 11.3 | Optional (profile `observability`): metrics and dashboard | `9090`, `3000` |

**A login across instances.** The login is a small state machine stored in the database, so each step can land on another backend instance:

```mermaid
sequenceDiagram
    participant B as Browser
    participant G as nginx gateway
    participant B1 as backend #1
    participant B2 as backend #2
    participant D as PostgreSQL
    participant R as Redis
    participant W as mail-worker
    B->>G: POST /api/v1/auth/login (email, password)
    G->>B1: round robin
    B1->>D: check password hash, create session "mfa_pending"
    B1-->>B: 200 + cookie mfa_session
    B->>G: POST /api/v1/auth/login/mail-code
    G->>B2: round robin
    B2->>D: store hash of the new code in the session
    B2->>R: queue the mail
    B2-->>B: 202 at once
    R->>W: BLMOVE
    W->>W: SMTP to Mailpit (retries if down)
    B->>G: POST /api/v1/auth/login/verify (mail, code)
    G->>B1: round robin
    B1->>D: compare hash, replace session by a new "authenticated" one
    B1-->>B: 200 + new cookie
```

## Open-source tools and their purpose

| Tool | What it does here | Why it makes the system better |
|---|---|---|
| **nginx** | API gateway in front of the backend instances | One entry point (no CORS, `HttpOnly` cookie), round-robin load balancing with DNS-based discovery of new instances, passive health checks and failover, rate limiting of the login endpoints (`429`), request IDs, JSON access log |
| **Redis** | Message queue between backend and mail worker | Asynchronous mail: a request never waits for the mail server, mails survive a mail server outage and a worker crash (retries, at-least-once delivery) |
| **Prometheus** | Collects metrics from every backend instance and the worker | Finds instances itself through Docker's DNS; makes load balancing, logins, failures, lockouts and the mail queue visible |
| **Grafana** | Dashboard "MFA Service" on top of Prometheus | One view for the demo of load balancing and failures |
| **PostgreSQL** | Shared state of all instances | Lets the backend stay stateless; atomic statements keep single-use codes and lockout counters correct across instances |
| **Mailpit** | Local mail server with web UI and REST API | Nothing leaves the machine; tests read codes and links from its API |

## Getting started

Requires Docker with Docker Compose (and Python 3 for the demo scripts, standard library only).

```bash
git clone https://github.com/GatorHD/AuthenticationWS2627.git
cd AuthenticationWS2627
cp .env.example .env              # optionally change passwords and ports
docker compose up -d --build --wait
```

| What | Address |
|---|---|
| Application | http://localhost:8080 |
| Mailpit (all mails, including login codes) | http://localhost:8025 |
| API documentation (OpenAPI) | http://localhost:8080/api/docs |
| Admin account (created on the first start) | `admin@mfa.local` / `admin` (from `.env`) |

With monitoring: `docker compose --profile observability up -d --wait`, then Grafana on http://localhost:3000 and Prometheus on http://localhost:9090.

If another program already uses port 8080 or 8025, set `FRONTEND_PORT` and `MAILPIT_PORT` in `.env` and use those ports in the addresses and commands below. Stop with `docker compose down` (add `-v` to also delete the data).

## Using the application

1. **Create an account** on the start page (tab "Create account"). Open the mail in Mailpit and click the confirmation link.
2. **Log in** with email and password, choose **Code by email**, and enter the 6-digit code from Mailpit.
3. On the logged-in page, **set up the authenticator app**: scan the QR code with Ente Auth, 2FAS, Google or Microsoft Authenticator and confirm one code. From then on you can log in with **Authenticator app**.
4. **Forgot password?** sends a reset link; afterwards the second factor is still required.

| Choose the second factor | Code from the mail | Logged in (admin) |
|---|---|---|
| ![Second factor](docs/screenshots/2-second-factor.png) | ![Mail code](docs/screenshots/3-mail-code.png) | ![Logged in](docs/screenshots/4-logged-in.png) |

The bar at the top shows the live state of gateway, backend, database and mail queue (read from `/api/ready` every 5 seconds); stop a container and it turns to "down". The line under each form shows which backend instance answered the last request and its request ID.

## Distributed systems patterns, with demos

The demo scripts need only Python's standard library. Run them from the project folder against the running system; the scripts for scenarios 4 to 6 stop and start containers themselves.

### 1. API gateway

The browser talks only to nginx. Pages and API share one origin, so there is no CORS and the session cookie can stay `HttpOnly` and `SameSite=Strict`. The backend instances have no port on the host. Errors that nginx produces itself (`429`, `503`) use the same problem+json format as the backend.

### 2. Stateless services and load balancing

All state (sessions, codes, lockout counters) is in PostgreSQL, so any instance can answer any request. nginx distributes requests round robin; it resolves the service name `backend` through Docker's DNS every 5 seconds, so instances can be added or removed without a restart. Every answer carries the header `X-Instance`.

```bash
python scripts/demo_load_balancing.py http://localhost:8080 admin@mfa.local admin
docker compose up -d --scale backend=3 --no-recreate     # a third instance joins, no restart
```

The script sends 10 requests (they split evenly between the instances), then starts a login and reads it back six times: the requests land on different instances, the login is the same each time.

### 3. Rate limiting

nginx lets 5 requests per second per client address through to `/api/v1/auth/` (bursts of 10) and answers the rest with `429` before they reach the backend.

```bash
python scripts/demo_rate_limit.py http://localhost:8080
```

Typical result: of 40 simultaneous login attempts, about 6 reach the backend and 34 are stopped with `429`.

### 4. Resilience: failing instance, failing database

- **A backend instance fails:** nginx tries the next instance on a connection error or timeout and leaves the failed one out for 10 seconds (passive health check). The frontend repeats an idempotent GET once after 300 ms, for the one request that may be in flight at the moment of the failure.
- **The database fails:** short pool and connect timeouts; every request that needs the database answers within about 5 seconds with `503` ("The database is not reachable right now") instead of hanging. When the database is back, the connection pool reconnects without a restart.
- **Startup:** Compose starts the backend only after PostgreSQL is healthy; the backend also retries the connection with exponential backoff. All containers restart automatically (`restart: unless-stopped`).

```bash
python scripts/demo_resilience.py http://localhost:8080 admin@mfa.local admin
```

The script stops one backend instance (10 of 10 requests are still answered, by the other instance), starts it again, then stops the database (`503` within seconds) and starts it again (ready after a few seconds, no restart).

### 5. Asynchronous communication: producer / consumer

The backend does not send mail itself. It pushes each mail into a Redis list and answers at once; the `mail-worker` takes mails from there (`BLMOVE` into a processing list) and delivers them. A failed delivery is retried after 2, 4, 8 ... seconds (at most 60); after 10 attempts the mail moves to a dead list. Mails taken by a worker that crashes go back to the queue at its next start (at-least-once delivery), and Redis keeps the queue on disk.

```bash
python scripts/demo_async_mail.py http://localhost:8080 http://localhost:8025 admin@mfa.local admin
```

The script stops Mailpit and requests a login code: the request still answers in about 20 ms, the mail waits in the queue while the worker retries, and it arrives as soon as Mailpit runs again.

### 6. Consistency without locks in the application

Several instances work on the same data at the same time, so single-use operations are single SQL statements:

- A mail code or reset link can be redeemed only once: `DELETE … RETURNING` removes the token and returns it in one step.
- An authenticator code works only once: `UPDATE … WHERE last_step < step` succeeds for exactly one request.
- Finishing a login replaces the pending session by a new authenticated one in one transaction (also a fresh cookie, so an old one is worthless).
- Failed attempts are counted with `INSERT … ON CONFLICT DO UPDATE … RETURNING`, so parallel failures on different instances are all counted.
- Schema migrations run at startup under a PostgreSQL advisory lock, so two instances starting together do not migrate twice.

### 7. Observability: request IDs, JSON logs, metrics

- nginx gives every request an ID (`X-Request-ID`); the backend writes it into its log lines and returns it. The same ID links the gateway's access log with the log of the instance that handled the request.
- Gateway, backend and worker log one JSON object per line (`docker compose logs backend`). Codes and tokens are never logged.
- Every backend instance serves Prometheus metrics at `/api/metrics` (blocked at the gateway, read by Prometheus over the internal network), the worker on port 9100: requests and answer times per route template, completed logins per second factor, failed login steps, lockouts, mails sent / retried / dead, size of the mail queue.

```bash
docker compose --profile observability up -d --wait
```

Open Grafana (http://localhost:3000, no login needed) and run one of the demo scripts above: the dashboard shows the requests split between the instances, logins, failures, lockouts and the mail queue. Prometheus (http://localhost:9090 → Status → Targets) lists every backend instance it discovered.

![Grafana dashboard](docs/observability-dashboard.png)

### 8. Configuration and health

Configuration comes only from environment variables (12-factor): the same images run everywhere ([Configuration](#configuration)). Every instance has a liveness endpoint (`GET /api/health`) and a readiness endpoint (`GET /api/ready`: database reachable, mail queue reported); Compose uses the readiness endpoint as health check.

## API

All routes are under `/api/v1` and documented at `/api/docs`. Errors use one format, `application/problem+json` (RFC 9457); the frontend shows their `detail` text.

| Method | Path | Purpose | Answer |
|---|---|---|---|
| POST | `/api/v1/users` | Register (`email`, `password`, `repeat`). The same answer for a new and a taken address | `202` / `400` |
| POST | `/api/v1/users/verify` | Confirm the address with the token from the mail (`token`); works once, 24 hours | `204` / `400` |
| POST | `/api/v1/auth/login` | Step 1 (`email`, `password`): starts a login in state `mfa_pending`, sets the cookie | `200` / `401` / `403` (not confirmed) / `423` (locked) / `429` |
| GET | `/api/v1/auth/login` | The login in progress: account and possible second factors | `200` / `401` |
| POST | `/api/v1/auth/login/mail-code` | Queue a 6-digit code (5 minutes); a new code replaces the old one | `202` / `401` / `503` |
| POST | `/api/v1/auth/login/verify` | Step 2 (`method`: `mail` or `app`, `code`): new authenticated session and cookie | `200` / `401` / `410` (expired) / `423` |
| POST | `/api/v1/auth/logout` | End the session | `204` |
| GET | `/api/v1/me` | The logged-in account: email, role, second factor, number of logins | `200` / `401` |
| GET | `/api/v1/me/logins` | Own login history, newest first | `200` / `401` |
| POST | `/api/v1/me/totp` | Start the app setup: secret, `otpauth://` address, QR code (SVG) | `201` / `401` / `409` |
| POST | `/api/v1/me/totp/confirm` | Confirm the setup with a first code (`code`) | `204` / `400` |
| POST | `/api/v1/password-resets` | Request a reset link (`email`), same answer for every address; 30 minutes, once | `202` |
| PUT | `/api/v1/password-resets/{token}` | Set a new password (`password`, `repeat`); the second factor stays | `204` / `400` |
| GET | `/api/v1/admin/users` | All accounts with creation time and last login, without test accounts (admins only) | `200` / `401` / `403` |
| GET | `/api/v1/admin/logins` | All logins, without test accounts (admins only) | `200` / `401` / `403` |
| GET | `/api/health`, `/api/ready` | Liveness, readiness | `200` / `503` |

**Security rules taken over from the original project:** passwords only as Argon2id hashes; codes, tokens and session IDs only as SHA-256 hashes; codes compared in constant time; the same answer whether an address exists or not; 5 failed attempts (password or code) lock the address for 15 minutes; a password reset never switches off the second factor. TOTP is our own implementation of RFC 6238 ([`backend/app/totp.py`](backend/app/totp.py)), tested with the RFC test vectors.

## Tests and CI

```bash
docker compose run --rm backend pytest --cov=app          # 85 backend tests, 95 % coverage
python scripts/smoke_test.py http://localhost:8080 http://localhost:8025   # 29 end-to-end checks
```

- **Backend tests** run in the backend container against their own database `mfa_test` (created and removed for each run) and the real Redis and Mailpit containers, on keys of their own. They cover registration, both second factors, sessions, lockout, password reset, roles, the mail queue and worker, the error format and observability.
- **Smoke test** against the running system, through the gateway like a browser; it reads codes and links from Mailpit's API: registration and confirmation, login with mail code, app setup and app login, history, password reset, lockout, rate limit, roles, load balancing. Its accounts (`smoke-…@example.org`) stay in the database and work like real ones, but the admin views leave them out.
- **CI:** GitHub Actions ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)) builds all containers on every push from a clean checkout, runs the backend tests and then the smoke test.

## Configuration

All settings come from `.env` (copy [`.env.example`](.env.example)); every value has a default for local use.

| Variable | Default | Meaning |
|---|---|---|
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD` | `mfa`, `mfa`, `change-me` | Database; the password applies from the first start of the volume |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | `admin@mfa.local`, `admin` | Admin account created on the first start |
| `BACKEND_REPLICAS` | `2` | Number of backend instances behind the gateway |
| `LOCKOUT_ENABLED` | `true` | `false` only for experiments against your own setup |
| `APP_BASE_URL` | `http://localhost:<FRONTEND_PORT>` | Address used in the links sent by mail |
| `FRONTEND_PORT`, `MAILPIT_PORT` | `8080`, `8025` | Host ports of the application and Mailpit |
| `PROMETHEUS_PORT`, `GRAFANA_PORT`, `GRAFANA_ADMIN_PASSWORD` | `9090`, `3000`, `admin` | Monitoring (profile `observability`) |
| `COOKIE_SECURE` | `false` | Set to `true` behind HTTPS |

## Project structure

```text
backend/                  FastAPI service (also used as mail-worker)
  app/api/                routes: users, auth, me, admin, password-resets
  app/services/           logic: registration, login state machine, mail code, reset
  app/repositories/       SQL per table: users, sessions, tokens, attempts, logins
  app/mail_queue.py       Redis queue (producer side and worker side)
  app/mail_worker.py      consumer: delivers mails with retries
  app/observability.py    request IDs, JSON logs, metrics
  app/totp.py             RFC 6238, own implementation
  migrations/             numbered SQL files, applied at startup
  tests/                  84 tests
frontend/
  nginx.conf              API gateway
  public/                 HTML, CSS, JavaScript (no build step)
observability/            Prometheus config, Grafana provisioning and dashboard
scripts/                  demo scripts and the smoke test
docs/                     screenshots; reference/ = screenshots of the original app
docker-compose.yml        all services; profile "observability" for monitoring
```

## How it was built

The starting point was our earlier project for the course "Current Topics in IT Security": a single Streamlit process with SQLite that held the login state in the browser session. Here the same functionality was rebuilt step by step as a distributed system; each step is a tagged version on `main`:

| Version | Step |
|---|---|
| v0.1.0 | Project skeleton with four containers |
| v0.2.0 | Database schema, migrations and repository layer |
| v0.3.0 | Frontend design system and start page, 1:1 like the original |
| v0.4.0 | Registration with email confirmation |
| v0.5.0 | Login step 1 with session and logout |
| v0.6.0 | Second factor by mail, logged-in page |
| v0.7.0 | Second factor by authenticator app (TOTP) |
| v0.8.0 | Login history and admin views |
| v0.9.0 | Lockout and password reset |
| v0.10.0 | Load balancing and rate limiting at the gateway |
| v0.11.0 | Resilience against failing instances and database |
| v0.12.0 | Asynchronous mail through a Redis queue |
| v0.13.0 | Observability: request IDs, JSON logs, metrics, Grafana |
| v0.14.0 | End-to-end smoke test, coverage and CI |
| v1.0.0 | Documentation for the submission |
| v1.1.0 | New interface design: navy and white, live system status |
| v1.2.0 | Last login per account in the admin view |
| v1.3.0 | Admin views hide the accounts of the automated tests |
| v1.4.0 | Architecture page with container and sequence diagrams |

Up to v1.0.0 the user interface was a 1:1 rebuild of the original in plain HTML, CSS and JavaScript (screenshots of the original are in [`docs/reference/`](docs/reference/)). Since v1.1.0 it has its own design with the same functions: a navy half that explains each step and a white half with the form, a status bar for the distributed system, and the login steps as a sequence. It is still plain HTML, CSS and JavaScript without a build step.

The fonts IBM Plex Sans and IBM Plex Mono are licensed under the SIL Open Font License ([`frontend/public/fonts/OFL.txt`](frontend/public/fonts/OFL.txt)).
