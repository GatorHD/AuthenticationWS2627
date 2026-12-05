import pytest

from app.passwords import hash_password
from app.repositories.users import UserRepository
from app.services.auth import NOT_VERIFIED, WRONG_LOGIN


@pytest.fixture
def alice(pool):
    return UserRepository(pool).create("alice@example.org", hash_password("correct-horse"), verified=True)


def _login(client, email="alice@example.org", password="correct-horse"):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_correct_password_starts_a_pending_login_with_cookie(client, alice):
    response = _login(client, "ALICE@example.org")
    assert response.status_code == 200
    assert response.json() == {"state": "mfa_pending", "email": "alice@example.org", "methods": ["mail"]}
    cookie = response.headers["set-cookie"]
    assert "mfa_session=" in cookie and "HttpOnly" in cookie and "Path=/api" in cookie
    assert "samesite=strict" in cookie.lower()


def test_pending_login_can_be_read_back(client, alice):
    _login(client)
    response = client.get("/api/v1/auth/login")
    assert response.status_code == 200 and response.json()["state"] == "mfa_pending"


def test_session_is_stored_only_as_hash(client, alice, pool):
    token = _login(client).cookies["mfa_session"]
    with pool.connection() as con:
        stored = con.execute("SELECT token_hash, state FROM sessions").fetchall()
    assert len(stored) == 1 and stored[0][0] != token and stored[0][1] == "mfa_pending"


@pytest.mark.parametrize(("email", "password"), [
    ("alice@example.org", "wrong-password"),
    ("nobody@example.org", "correct-horse"),
])
def test_wrong_email_or_password_gives_the_same_401(client, alice, email, password):
    response = _login(client, email, password)
    assert response.status_code == 401
    assert response.headers["content-type"] == "application/problem+json"
    assert response.json()["detail"] == WRONG_LOGIN
    assert "set-cookie" not in response.headers


def test_unverified_account_with_correct_password_gets_403(client, pool):
    UserRepository(pool).create("bob@example.org", hash_password("correct-horse"))
    response = _login(client, "bob@example.org")
    assert response.status_code == 403 and response.json()["detail"] == NOT_VERIFIED


def test_without_cookie_there_is_no_login_in_progress(client):
    assert client.get("/api/v1/auth/login").status_code == 401


def test_logout_ends_the_session(client, alice, pool):
    _login(client)
    response = client.post("/api/v1/auth/logout")
    assert response.status_code == 204
    assert client.get("/api/v1/auth/login").status_code == 401
    with pool.connection() as con:
        assert con.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0


def test_logout_without_session_is_fine(client):
    assert client.post("/api/v1/auth/logout").status_code == 204
