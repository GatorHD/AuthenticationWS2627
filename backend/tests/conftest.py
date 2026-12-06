"""Test fixtures: a separate database mfa_test next to the real one, recreated per test run."""
import os

import psycopg
import pytest
from psycopg import conninfo, sql

from fastapi.testclient import TestClient

from app.db import create_pool, migrate
from app.main import app
from app.services import mail_otp, password_reset, registration

TEST_DB = "mfa_test"
TABLES = "users, sessions, tokens, attempts, logins"


@pytest.fixture(scope="session")
def database_url():
    base_url = os.environ.get("DATABASE_URL")
    if not base_url:
        pytest.skip("DATABASE_URL not set: run the tests with docker compose run --rm backend pytest")
    with psycopg.connect(base_url, autocommit=True) as con:
        con.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(TEST_DB)))
        con.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEST_DB)))
    yield conninfo.make_conninfo(base_url, dbname=TEST_DB)
    with psycopg.connect(base_url, autocommit=True) as con:
        con.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(TEST_DB)))


@pytest.fixture
def pool(database_url):
    """Migrated test database with empty tables."""
    migrate(database_url)
    pool = create_pool(database_url)
    with pool.connection() as con:
        con.execute(f"TRUNCATE {TABLES} RESTART IDENTITY CASCADE")
    yield pool
    pool.close()


@pytest.fixture
def client(pool, database_url, monkeypatch):
    """API client on the test database; mails are collected instead of sent."""
    sent = []
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_BASE_URL", "http://mfa.test")
    collect = lambda _settings, to, subject, body: sent.append((to, subject, body))  # noqa: E731
    monkeypatch.setattr(registration, "send_mail", collect)
    monkeypatch.setattr(mail_otp, "send_mail", collect)
    monkeypatch.setattr(password_reset, "send_mail", collect)
    with TestClient(app) as c:
        c.sent = sent
        yield c
