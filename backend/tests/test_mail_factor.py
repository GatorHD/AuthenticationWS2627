import re

import pytest

from app.passwords import hash_password
from app.repositories.users import UserRepository
from app.services import mail_otp


@pytest.fixture
def pending(client, pool):
    """A login after step 1 (password correct)."""
    UserRepository(pool).create("alice@example.org", hash_password("correct-horse"), verified=True)
    assert client.post("/api/v1/auth/login",
                       json={"email": "alice@example.org", "password": "correct-horse"}).status_code == 200
    return client


def _send_code(client) -> str:
    assert client.post("/api/v1/auth/login/mail-code").status_code == 202
    to, subject, body = client.sent[-1]
    assert to == "alice@example.org"
    return re.search(r"code is (\d{6})", body).group(1)


def _verify(client, code, method="mail"):
    return client.post("/api/v1/auth/login/verify", json={"method": method, "code": code})


def test_full_login_with_mail_code(pending):
    code = _send_code(pending)
    old_cookie = pending.cookies["mfa_session"]
    response = _verify(pending, code)
    assert response.status_code == 200 and response.json() == {"state": "authenticated"}
    assert pending.cookies["mfa_session"] != old_cookie          # fresh token after the login
    me = pending.get("/api/v1/me").json()
    assert me == {"email": "alice@example.org", "role": "user", "mfa_method": "mail",
                  "has_app": False, "login_count": 1}
    assert pending.get("/api/v1/auth/login").status_code == 401  # no longer pending


def test_old_cookie_is_worthless_after_the_login(pending):
    code = _send_code(pending)
    old_cookie = pending.cookies["mfa_session"]
    _verify(pending, code)
    pending.cookies.clear()
    pending.cookies.set("mfa_session", old_cookie, path="/api")
    assert _verify(pending, code).status_code == 401
    assert pending.get("/api/v1/me").status_code == 401


def test_wrong_code_then_right_code(pending):
    code = _send_code(pending)
    wrong = "000000" if code != "000000" else "111111"
    response = _verify(pending, wrong)
    assert response.status_code == 401 and response.json()["detail"] == "The code is wrong."
    assert _verify(pending, code).status_code == 200


def test_without_a_sent_code_it_counts_as_expired(pending):
    assert _verify(pending, "123456").status_code == 410


def test_expired_code_is_rejected(pending, pool):
    code = _send_code(pending)
    with pool.connection() as con:
        con.execute("UPDATE sessions SET mail_code_expires_at = now() - interval '1 second'")
    response = _verify(pending, code)
    assert response.status_code == 410
    assert response.json()["detail"] == "The code has expired. Please request a new one."


def test_new_code_makes_the_old_one_invalid(pending):
    first = _send_code(pending)
    second = _send_code(pending)
    if first != second:
        assert _verify(pending, first).status_code == 401
    assert _verify(pending, second).status_code == 200


def test_only_the_code_hash_is_stored(pending, pool):
    code = _send_code(pending)
    with pool.connection() as con:
        stored = con.execute("SELECT mail_code_hash FROM sessions").fetchone()[0]
    assert stored == mail_otp.code_hash(code) and code not in stored


def test_mail_queue_down_is_a_503(pending, monkeypatch):
    def refuse(*_args):
        raise ConnectionRefusedError()
    monkeypatch.setattr(mail_otp, "send_mail", refuse)
    response = pending.post("/api/v1/auth/login/mail-code")
    assert response.status_code == 503
    assert "mail service is not reachable" in response.json()["detail"]


def test_app_without_setup_is_refused(pending):
    response = _verify(pending, "123456", method="app")
    assert response.status_code == 400 and "No authenticator app" in response.json()["detail"]


def test_mail_code_needs_a_login_in_progress(client):
    assert client.post("/api/v1/auth/login/mail-code").status_code == 401
    assert _verify(client, "123456").status_code == 401


def test_me_needs_both_factors(pending):
    assert pending.get("/api/v1/me").status_code == 401
