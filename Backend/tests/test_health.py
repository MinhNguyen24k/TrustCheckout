"""Health endpoint tests (Phase 1, updated for Phase 3).

They assert the two health endpoints return HTTP 200 with the
expected payload, and that the root metadata reports the current
phase. They do not assert anything about the database, Redis,
authentication or business logic.
"""

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_root_returns_skeleton_metadata() -> None:
    response = client.get("/")
    assert response.status_code == 200
    body = response.json()
    assert body["service"] == "trustcheckout-backend"
    assert body["version"] == "0.3.0"
    assert body["phase"] == "3-business-overview"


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
