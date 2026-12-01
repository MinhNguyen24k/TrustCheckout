"""Health endpoint tests (Phase 1).

These are the only backend tests in Phase 1. They assert the two
health endpoints return HTTP 200 with the expected payload. They do
not assert anything about the database, Redis, authentication or
business logic — none of that exists yet.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_returns_skeleton_metadata() -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "trustcheckout-backend"
    assert body["phase"] == "2-identity-website"


def test_health_endpoint() -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "trustcheckout-backend",
    }


def test_api_v1_health_endpoint() -> None:
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "trustcheckout-backend",
    }
