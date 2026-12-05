import base64
import re
import time

import pytest

from app import totp
from app.passwords import hash_password
from app.repositories.users import UserRepository


def _code(secret: str, offset_steps: int = 0) -> str:
    key = base64.b32decode(secret)
    return totp.code_at(key, int(time.time() // totp.PERIOD) + offset_steps)


def _login_with_mail(client):
    assert client.post("/api/v1/auth/login",
                       json={"email": "alice@example.org", "password": "correct-horse"}).status_code == 200
    assert client.post("/api/v1/auth/login/mail-code").status_code == 202
    code = re.search(r"code is (\d{6})", client.sent[-1][2]).group(1)
    assert client.post("/api/v1/auth/login/verify", json={"method": "mail", "code": code}).status_code == 200


@pytest.fixture
def logged_in(client, pool):
    UserRepository(pool).create("alice@example.org", hash_password("correct-horse"), verified=True)
    _login_with_mail(client)
    return client


@pytest.fixture
def with_app(logged_in):
    """Logged in, authenticator app set up; returns (client, secret)."""
    secret = logged_in.post("/api/v1/me/totp").json()["secret"]
    assert logged_in.post("/api/v1/me/totp/confirm", json={"code": _code(secret)}).status_code == 204
    return logged_in, secret


def test_setup_returns_secret_uri_and_qr_code(logged_in):
    response = logged_in.post("/api/v1/me/totp")
    assert response.status_code == 201
    body = response.json()
    assert re.fullmatch(r"[A-Z2-7]{32}", body["secret"])
    assert body["otpauth_uri"].startswith("otpauth://totp/MFA%20Service%3Aalice%40example.org?")
    assert body["qr_code"].startswith("data:image/svg+xml;base64,")


def test_confirm_activates_the_app(with_app, pool):
    client, secret = with_app
    assert client.get("/api/v1/me").json()["has_app"] is True
    assert UserRepository(pool).get_totp(UserRepository(pool).get_by_email("alice@example.org").id)[0] == secret
    with pool.connection() as con:
        assert con.execute("SELECT totp_pending_secret FROM sessions").fetchone()[0] is None


def test_wrong_confirmation_code_keeps_the_app_off(logged_in):
    secret = logged_in.post("/api/v1/me/totp").json()["secret"]
    wrong = "000000" if _code(secret) != "000000" else "111111"
    response = logged_in.post("/api/v1/me/totp/confirm", json={"code": wrong})
    assert response.status_code == 400 and "does not match" in response.json()["detail"]
    assert logged_in.get("/api/v1/me").json()["has_app"] is False


def test_confirm_without_setup_and_second_setup(with_app):
    client, _ = with_app
    assert client.post("/api/v1/me/totp/confirm", json={"code": "123456"}).status_code == 400
    assert client.post("/api/v1/me/totp").status_code == 409


def test_setup_needs_both_factors(client):
    assert client.post("/api/v1/me/totp").status_code == 401


def test_login_with_the_app(with_app):
    client, secret = with_app
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "alice@example.org", "password": "correct-horse"})
    assert client.get("/api/v1/auth/login").json()["methods"] == ["app", "mail"]
    # The confirmation used the current time step, so the next one is the first unused code
    response = client.post("/api/v1/auth/login/verify", json={"method": "app", "code": _code(secret, 1)})
    assert response.status_code == 200
    assert client.get("/api/v1/me").json()["mfa_method"] == "app"


def test_a_used_app_code_does_not_work_again(with_app):
    client, secret = with_app
    code = _code(secret, 1)
    for expected in (200, 401):
        client.post("/api/v1/auth/logout")
        client.post("/api/v1/auth/login", json={"email": "alice@example.org", "password": "correct-horse"})
        response = client.post("/api/v1/auth/login/verify", json={"method": "app", "code": code})
        assert response.status_code == expected
    assert "already been used" in response.json()["detail"]


def test_wrong_app_code(with_app):
    client, secret = with_app
    client.post("/api/v1/auth/logout")
    client.post("/api/v1/auth/login", json={"email": "alice@example.org", "password": "correct-horse"})
    valid = {_code(secret, d) for d in (-1, 0, 1)}
    wrong = next(c for c in ("000000", "111111", "222222", "333333") if c not in valid)
    assert client.post("/api/v1/auth/login/verify", json={"method": "app", "code": wrong}).status_code == 401
