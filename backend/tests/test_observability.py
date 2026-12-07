import json
import logging
import re

from app import observability
from app.passwords import hash_password
from app.repositories.users import UserRepository


def test_request_id_from_the_gateway_is_kept(client):
    response = client.get("/api/health", headers={"X-Request-ID": "abc123"})
    assert response.headers["X-Request-ID"] == "abc123"


def test_request_id_is_created_when_missing(client):
    assert re.fullmatch(r"[0-9a-f]{32}", client.get("/api/health").headers["X-Request-ID"])


def test_log_lines_are_json_with_the_request_id():
    record = logging.LogRecord("app.test", logging.INFO, __file__, 1, "hello %s", ("world",), None)
    record.fields = {"status": 200}
    token = observability.request_id.set("rid-1")
    try:
        line = json.loads(observability.JsonFormatter().format(record))
    finally:
        observability.request_id.reset(token)
    assert line["message"] == "hello world" and line["request_id"] == "rid-1" and line["status"] == 200
    assert line["instance"] == observability.INSTANCE


def test_metrics_count_logins_and_failures(client, pool):
    UserRepository(pool).create("alice@example.org", hash_password("correct-horse"), verified=True)
    client.post("/api/v1/auth/login", json={"email": "alice@example.org", "password": "wrong"})
    client.post("/api/v1/auth/login", json={"email": "alice@example.org", "password": "correct-horse"})
    client.post("/api/v1/auth/login/mail-code")
    code = re.search(r"code is (\d{6})", client.sent[-1][2]).group(1)
    client.post("/api/v1/auth/login/verify", json={"method": "mail", "code": code})
    text = client.get("/api/metrics").text
    assert re.search(r'^mfa_logins_total\{method="mail"\} [1-9]', text, re.M)
    assert re.search(r'^mfa_login_failures_total\{step="password"\} [1-9]', text, re.M)
    # routes appear as templates, never with tokens in them
    assert 'route="/api/v1/auth/login"' in text
    assert "/api/metrics" not in re.findall(r'route="([^"]+)"', text)
