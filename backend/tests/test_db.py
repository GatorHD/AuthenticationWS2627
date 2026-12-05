import psycopg
import pytest

from app.db import migrate, wait_for_db


def test_migrations_run_only_once(pool, database_url):
    assert migrate(database_url) == []  # the pool fixture already migrated
    with pool.connection() as con:
        versions = [row[0] for row in con.execute("SELECT version FROM schema_migrations")]
    assert versions == ["001_initial_schema", "002_totp_setup"]


def test_all_tables_exist(pool):
    with pool.connection() as con:
        tables = {row[0] for row in con.execute(
            "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")}
    assert {"users", "sessions", "tokens", "attempts", "logins", "schema_migrations"} <= tables


def test_wait_for_db_gives_up_after_the_last_attempt():
    with pytest.raises(psycopg.OperationalError):
        wait_for_db("postgresql://nobody@127.0.0.1:1/none", attempts=2, first_delay=0.01)
