import re

import pytest

from app.passwords import hash_password
from app.repositories.users import UserRepository

ISO_UTC = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+00:00")


def _login(client, email, password):
    client.post("/api/v1/auth/logout")
    assert client.post("/api/v1/auth/login", json={"email": email, "password": password}).status_code == 200
    assert client.post("/api/v1/auth/login/mail-code").status_code == 202
    code = re.search(r"code is (\d{6})", client.sent[-1][2]).group(1)
    assert client.post("/api/v1/auth/login/verify", json={"method": "mail", "code": code}).status_code == 200


@pytest.fixture
def people(client, pool):
    users = UserRepository(pool)
    users.create("alice@example.org", hash_password("alice-password"), verified=True)
    users.create("boss@example.org", hash_password("boss-password"), verified=True, is_admin=True)
    _login(client, "alice@example.org", "alice-password")
    _login(client, "boss@example.org", "boss-password")
    _login(client, "alice@example.org", "alice-password")   # alice is logged in now
    return client


def test_own_history_shows_only_own_logins_newest_first(people):
    rows = people.get("/api/v1/me/logins").json()
    assert [r["account"] for r in rows] == ["alice@example.org", "alice@example.org"]
    assert all(r["method"] == "Mail" and ISO_UTC.fullmatch(r["time"]) for r in rows)
    assert rows[0]["time"] >= rows[1]["time"]
    assert people.get("/api/v1/me").json()["login_count"] == 2


def test_admin_views_are_forbidden_for_users(people):
    for path in ("/api/v1/admin/users", "/api/v1/admin/logins"):
        response = people.get(path)
        assert response.status_code == 403
        assert response.headers["content-type"] == "application/problem+json"


def test_admin_sees_all_users_and_all_logins(people):
    _login(people, "boss@example.org", "boss-password")
    users = people.get("/api/v1/admin/users").json()
    # admin@mfa.local is created by the app's startup, so it is the oldest account
    assert [(u["email"], u["admin"]) for u in users] == [
        ("admin@mfa.local", True), ("alice@example.org", False), ("boss@example.org", True)]
    assert all(ISO_UTC.fullmatch(u["created"]) for u in users)
    # last login: none yet for the startup admin, the latest login for the others
    assert users[0]["last_login"] is None
    assert all(ISO_UTC.fullmatch(u["last_login"]) for u in users[1:])
    logins = people.get("/api/v1/admin/logins").json()
    assert [r["account"] for r in logins] == ["boss@example.org", "alice@example.org",
                                              "boss@example.org", "alice@example.org"]


def test_history_and_admin_views_need_a_login(client):
    for path in ("/api/v1/me/logins", "/api/v1/admin/users", "/api/v1/admin/logins"):
        assert client.get(path).status_code == 401


def test_admin_views_hide_test_accounts(people, pool):
    """Accounts of the smoke and browser tests stay usable but do not show up for admins."""
    users = UserRepository(pool)
    for email in ("smoke-1796681903@example.org", "e2e-unverified@example.org", "design-1@example.org"):
        users.create(email, hash_password("test-password"), verified=True)
    _login(people, "smoke-1796681903@example.org", "test-password")
    assert people.get("/api/v1/me").json()["login_count"] == 1      # works like a real account
    _login(people, "boss@example.org", "boss-password")
    emails = [u["email"] for u in people.get("/api/v1/admin/users").json()]
    assert emails == ["admin@mfa.local", "alice@example.org", "boss@example.org"]
    accounts = {r["account"] for r in people.get("/api/v1/admin/logins").json()}
    assert accounts == {"alice@example.org", "boss@example.org"}
