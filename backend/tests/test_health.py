from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_health_is_ok():
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_every_answer_names_the_instance():
    response = client.get("/api/health")
    assert response.headers["X-Instance"] == response.json()["instance"]
    assert client.get("/api/v1/does-not-exist").headers["X-Instance"]


def test_api_docs_are_served_under_api():
    assert client.get("/api/openapi.json").status_code == 200
