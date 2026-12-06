import re

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.passwords import hash_password
from app.repositories.users import UserRepository
from app.services import password_reset

LOCKED = re.compile(r"Too many failed attempts\. Please try again in 1[45] minutes\.")


@pytest.fixture
def alice(pool):
    return UserRepository(pool).create("alice@example.org", hash_password("correct-horse"), verified=True)


def _login(client, password="correct-horse", email="alice@example.org"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _reset_token(client) -> str:
    return re.search(r"\?reset=([\w-]+)", client.sent[-1][2]).group(1)


# --- Lockout -------------------------------------------------------------------

def test_fifth_wrong_password_locks_the_account(client, alice):
    for _ in range(4):
        assert _login(client, "wrong").status_code == 401
    response = _login(client, "wrong")
    assert response.status_code == 423 and LOCKED.fullmatch(response.json()["detail"])
    assert _login(client).status_code == 423          # even the right password is refused now


def test_unknown_addresses_lock_the_same_way(client):
    for _ in range(4):
        _login(client, "x", "nobody@example.org")
    response = _login(client, "x", "nobody@example.org")
    assert response.status_code == 423 and LOCKED.fullmatch(response.json()["detail"])


def test_wrong_codes_count_and_end_the_login(client, alice):
    _login(client)
    client.post("/api/v1/auth/login/mail-code")
    code = re.search(r"code is (\d{6})", client.sent[-1][2]).group(1)
    wrong = "000000" if code != "000000" else "111111"
    for _ in range(4):
        assert client.post("/api/v1/auth/login/verify", json={"method": "mail", "code": wrong}).status_code == 401
    response = client.post("/api/v1/auth/login/verify", json={"method": "mail", "code": wrong})
    assert response.status_code == 423
    assert client.get("/api/v1/auth/login").status_code == 401   # the half-finished login is gone


def test_a_full_login_resets_the_counter(client, alice, pool):
    for _ in range(3):
        _login(client, "wrong")
    _login(client)
    client.post("/api/v1/auth/login/mail-code")
    code = re.search(r"code is (\d{6})", client.sent[-1][2]).group(1)
    assert client.post("/api/v1/auth/login/verify", json={"method": "mail", "code": code}).status_code == 200
    with pool.connection() as con:
        assert con.execute("SELECT count(*) FROM attempts").fetchone()[0] == 0


def test_lockout_can_be_switched_off_for_experiments(pool, database_url, monkeypatch, alice):
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("LOCKOUT_ENABLED", "false")
    with TestClient(app) as client:
        for _ in range(8):
            assert _login(client, "wrong").status_code == 401
        assert _login(client).status_code == 200


# --- Password reset ------------------------------------------------------------

def test_reset_link_for_existing_account_only(client, alice):
    for email in ("alice@example.org", "nobody@example.org"):
        response = client.post("/api/v1/password-resets", json={"email": email})
        assert response.status_code == 202 and response.json()["status"] == "accepted"
    assert [(to, subject) for to, subject, _ in client.sent] == [("alice@example.org", "Reset your password")]


def test_reset_sets_a_new_password_once(client, alice):
    client.post("/api/v1/password-resets", json={"email": "alice@example.org"})
    token = _reset_token(client)
    body = {"password": "new-password-1", "repeat": "new-password-1"}
    assert client.put(f"/api/v1/password-resets/{token}", json=body).status_code == 204
    assert client.sent[-1][1] == "Your password was changed"
    assert _login(client, "correct-horse").status_code == 401
    assert _login(client, "new-password-1").status_code == 200
    again = client.put(f"/api/v1/password-resets/{token}", json=body)
    assert again.status_code == 400 and again.json()["detail"] == password_reset.INVALID_LINK


def test_a_typo_does_not_burn_the_link(client, alice):
    client.post("/api/v1/password-resets", json={"email": "alice@example.org"})
    token = _reset_token(client)
    short = client.put(f"/api/v1/password-resets/{token}", json={"password": "short", "repeat": "short"})
    assert short.status_code == 400 and short.json()["detail"] == "The password needs at least 8 characters."
    assert client.put(f"/api/v1/password-resets/{token}",
                      json={"password": "long-enough", "repeat": "long-enough"}).status_code == 204


def test_reset_keeps_the_app_and_lifts_the_lock(client, alice, pool):
    users = UserRepository(pool)
    users.enable_totp(alice.id, "JBSWY3DPEHPK3PXP", 1)
    for _ in range(5):
        _login(client, "wrong")
    client.post("/api/v1/password-resets", json={"email": "alice@example.org"})
    client.put(f"/api/v1/password-resets/{_reset_token(client)}",
               json={"password": "new-password-1", "repeat": "new-password-1"})
    assert users.get_totp(alice.id)[0] == "JBSWY3DPEHPK3PXP"     # second factor stays
    assert _login(client, "new-password-1").json()["methods"] == ["app", "mail"]


def test_reset_confirms_an_unverified_address(client, pool):
    UserRepository(pool).create("bob@example.org", hash_password("old-password"))
    client.post("/api/v1/password-resets", json={"email": "bob@example.org"})
    client.put(f"/api/v1/password-resets/{_reset_token(client)}",
               json={"password": "new-password-1", "repeat": "new-password-1"})
    assert UserRepository(pool).get_by_email("bob@example.org").verified
