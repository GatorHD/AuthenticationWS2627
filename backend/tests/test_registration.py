import re
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.repositories.tokens import TokenRepository
from app.repositories.users import UserRepository
from app.services import registration


@pytest.fixture
def client(pool, database_url, monkeypatch):
    """API client on the test database; mails are collected instead of sent."""
    sent = []
    monkeypatch.setenv("DATABASE_URL", database_url)
    monkeypatch.setenv("APP_BASE_URL", "http://mfa.test")
    monkeypatch.setattr(registration, "send_mail", lambda _settings, to, subject, body: sent.append((to, subject, body)))
    with TestClient(app) as c:
        c.sent = sent
        yield c


def _register(client, email="new@example.org", password="long-enough", repeat=None):
    return client.post("/api/v1/users", json={"email": email, "password": password,
                                              "repeat": password if repeat is None else repeat})


def _token(mail_body: str) -> str:
    return re.search(r"\?verify=([\w-]+)", mail_body).group(1)


def test_register_creates_unverified_user_and_sends_link(client, pool):
    response = _register(client, "  New@Example.org ")
    assert response.status_code == 202
    user = UserRepository(pool).get_by_email("new@example.org")
    assert user is not None and not user.verified
    to, subject, body = client.sent[-1]
    assert (to, subject) == ("new@example.org", "Confirm your email address")
    assert "http://mfa.test/?verify=" in body


def test_confirmation_link_verifies_once(client, pool):
    _register(client)
    token = _token(client.sent[-1][2])
    assert client.post("/api/v1/users/verify", json={"token": token}).status_code == 204
    assert UserRepository(pool).get_by_email("new@example.org").verified
    again = client.post("/api/v1/users/verify", json={"token": token})
    assert again.status_code == 400
    assert again.headers["content-type"] == "application/problem+json"


def test_taken_address_gets_the_same_answer_and_a_hint_mail(client):
    _register(client)
    response = _register(client, "NEW@example.org", "another-password")
    assert response.status_code == 202 and response.json() == {"status": "accepted"}
    assert client.sent[-1][1] == "Someone tried to register with your address"


def test_expired_link_is_rejected(client, pool):
    user = UserRepository(pool).create("old@example.org", "hash")
    token = TokenRepository(pool).create(user.id, "verify", timedelta(seconds=-1))
    assert client.post("/api/v1/users/verify", json={"token": token}).status_code == 400
    assert not UserRepository(pool).get_by_email("old@example.org").verified


@pytest.mark.parametrize(("email", "password", "repeat", "detail"), [
    ("no-at-sign", "long-enough", "long-enough", "Please enter a valid email address."),
    ("a@nodot", "long-enough", "long-enough", "Please enter a valid email address."),
    ("a@example.org", "short", "short", "The password needs at least 8 characters."),
    ("a@example.org", "long-enough", "different!", "The passwords do not match."),
])
def test_invalid_input_is_a_problem_400(client, email, password, repeat, detail):
    response = _register(client, email, password, repeat)
    assert response.status_code == 400
    assert response.json()["detail"] == detail
    assert client.sent == []


def test_missing_field_is_a_problem_400(client):
    response = client.post("/api/v1/users", json={"email": "a@example.org"})
    assert response.status_code == 400
    assert response.headers["content-type"] == "application/problem+json"
