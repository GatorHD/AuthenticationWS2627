from fastapi.testclient import TestClient

from app.main import app
from app.passwords import verify_password
from app.repositories.users import UserRepository
from app.services.accounts import ensure_admin


def test_create_and_find_user_with_normalized_email(pool):
    users = UserRepository(pool)
    created = users.create("  Alice@Example.ORG ", "hash")
    assert created.email == "alice@example.org"
    assert not created.is_admin and not created.verified
    assert users.get_by_email("ALICE@example.org") == created


def test_taken_email_returns_none(pool):
    users = UserRepository(pool)
    assert users.create("bob@example.org", "hash") is not None
    assert users.create("BOB@example.org", "other") is None


def test_unknown_email_returns_none(pool):
    assert UserRepository(pool).get_by_email("nobody@example.org") is None


def test_ensure_admin_creates_the_admin_once_with_hashed_password(pool):
    users = UserRepository(pool)
    assert ensure_admin(users, "admin@mfa.local", "secret-admin") is True
    assert ensure_admin(users, "admin@mfa.local", "secret-admin") is False
    admin = users.get_by_email("admin@mfa.local")
    assert admin.is_admin and admin.verified
    assert admin.password_hash != "secret-admin"
    assert verify_password(admin.password_hash, "secret-admin")


def test_ready_reports_the_database(pool, database_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database_url)
    with TestClient(app) as client:  # runs the startup: wait, migrate, pool, admin
        response = client.get("/api/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok", "mail_queue": "ok"}
