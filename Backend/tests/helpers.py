"""Shared HTTP helpers for the Phase 2 API tests.

Each helper takes a TestClient. ``make_verified_user`` returns a
FRESH TestClient (its own cookie jar) logged in as a verified user,
so tests can act as several users at once.
"""

import uuid
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from app.main import app
from app.models.organization import OrganizationMember
from app.security.permissions import Role
from tests.db import TestingSessionLocal

DEFAULT_PASSWORD = "Password123"


def register(client: TestClient, email: str, password: str = DEFAULT_PASSWORD,
             full_name: str = "Test User"):
    return client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "full_name": full_name},
    )


def verify_from_register_response(client: TestClient, register_response):
    """Follow the dev-only verification_url from a register response."""
    url = register_response.json()["verification_url"]
    assert url, "register response had no dev-only verification_url"
    token = parse_qs(urlparse(url).query)["token"][0]
    return client.get("/api/v1/auth/verify-email", params={"token": token})


def login(client: TestClient, email: str, password: str = DEFAULT_PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def make_verified_user(email: str, password: str = DEFAULT_PASSWORD,
                       full_name: str = "Test User") -> tuple[TestClient, dict]:
    """Register + verify + log in. Returns (client, user_dict)."""
    client = TestClient(app)
    response = register(client, email, password, full_name)
    assert response.status_code == 201, response.text
    verified = verify_from_register_response(client, response)
    assert verified.status_code == 200, verified.text
    logged_in = login(client, email, password)
    assert logged_in.status_code == 200, logged_in.text
    return client, logged_in.json()["user"]


def make_unverified_user(email: str, password: str = DEFAULT_PASSWORD,
                         full_name: str = "Test User") -> tuple[TestClient, dict]:
    """Register + log in WITHOUT verifying email."""
    client = TestClient(app)
    response = register(client, email, password, full_name)
    assert response.status_code == 201, response.text
    logged_in = login(client, email, password)
    assert logged_in.status_code == 200, logged_in.text
    return client, logged_in.json()["user"]


def make_org(client: TestClient, name: str = "Acme Corp") -> dict:
    response = client.post("/api/v1/organizations", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def make_website(client: TestClient, org_id: str, url: str = "https://example.com",
                 name: str = "Example Shop") -> dict:
    response = client.post(
        f"/api/v1/organizations/{org_id}/websites",
        json={"name": name, "url": url},
    )
    assert response.status_code == 201, response.text
    return response.json()


def add_member_direct(org_id: str, user_id: str, role: Role) -> None:
    """Insert a membership row directly (Phase 2 has no invite/add
    endpoint yet — this is test setup, not an API under test)."""
    db = TestingSessionLocal()
    try:
        db.add(
            OrganizationMember(
                organization_id=uuid.UUID(org_id),
                user_id=uuid.UUID(user_id),
                role=role.value,
            )
        )
        db.commit()
    finally:
        db.close()
