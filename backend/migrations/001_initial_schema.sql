-- Initial schema. Applied once by the migration runner in app/db.py.

-- Accounts. Email is stored normalized (trimmed, lower case); the password only as an Argon2id hash.
CREATE TABLE users (
    id             BIGSERIAL PRIMARY KEY,
    email          TEXT        NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash  TEXT        NOT NULL,
    is_admin       BOOLEAN     NOT NULL DEFAULT false,
    verified       BOOLEAN     NOT NULL DEFAULT false,
    totp_secret    TEXT,                 -- set once the authenticator app is confirmed
    totp_last_step BIGINT,               -- last used TOTP time step, so a code works only once
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Login state machine (mfa_pending -> authenticated). Lives in the database, not in a backend
-- process, so every backend instance can continue a login another instance started.
CREATE TABLE sessions (
    token_hash           TEXT PRIMARY KEY,   -- SHA-256 of the cookie value
    user_id              BIGINT      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    state                TEXT        NOT NULL CHECK (state IN ('mfa_pending', 'authenticated')),
    mfa_method           TEXT        CHECK (mfa_method IN ('mail', 'app')),
    mail_code_hash       TEXT,
    mail_code_expires_at TIMESTAMPTZ,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at           TIMESTAMPTZ NOT NULL
);
CREATE INDEX sessions_user_id_idx ON sessions (user_id);

-- Single-use links from mails (email confirmation, password reset), stored only as hashes.
CREATE TABLE tokens (
    token_hash TEXT PRIMARY KEY,
    user_id    BIGINT      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    purpose    TEXT        NOT NULL CHECK (purpose IN ('verify', 'reset')),
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX tokens_user_purpose_idx ON tokens (user_id, purpose);

-- Failed attempts per email address, also for unknown addresses, so the answer
-- does not reveal whether an account exists.
CREATE TABLE attempts (
    email        TEXT PRIMARY KEY,
    failed       INTEGER NOT NULL DEFAULT 0,
    locked_until TIMESTAMPTZ
);

-- Successful logins (both factors).
CREATE TABLE logins (
    id           BIGSERIAL PRIMARY KEY,
    user_id      BIGINT      NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    method       TEXT        NOT NULL CHECK (method IN ('mail', 'app')),
    logged_in_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX logins_user_id_idx ON logins (user_id, id DESC);
