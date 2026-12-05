"""Test fixtures: a separate database mfa_test next to the real one, recreated per test run."""
import os

import psycopg
import pytest
from psycopg import conninfo, sql

from app.db import create_pool, migrate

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
