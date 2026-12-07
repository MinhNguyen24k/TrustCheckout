"""Website verification tests — meta-tag / file methods and SSRF guards.

The fetch is monkeypatched so no real network is needed for the
happy/failure paths; the SSRF guards are tested against the real
``fetch_url_text`` (it must reject private addresses before any
request is made).
"""

from __future__ import annotations

import pytest

import app.services.website_verification as verifier
from tests.conftest import authed_org


def _create(client, org_id, url="https://shop.example.com"):
    response = client.post(
        f"/api/v1/organizations/{org_id}/websites",
        json={"name": "Shop", "url": url},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_verification_instructions_for_both_methods(client):
    _, org, _ = authed_org(client)
    body = _create(client, org["id"])
    website_id = body["website"]["id"]
    token = body["verification"]["token"]

    response = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website_id}/verification",
        json={"method": "file"},
    )
    assert response.status_code == 200
    data = response.json()
    assert data["method"] == "file"
    assert data["token"] != token  # a new row means a new token
    assert ".well-known/trustcheckout-verification.txt" in data["instructions"]


def test_verify_meta_tag_success(client, monkeypatch):
    _, org, _ = authed_org(client)
    body = _create(client, org["id"])
    website_id = body["website"]["id"]
    token = body["verification"]["token"]

    async def fake_fetch(url: str) -> str:
        return (
            f'<html><head><meta name="trustcheckout-verification" content="{token}"></head></html>'
        )

    monkeypatch.setattr(verifier, "fetch_url_text", fake_fetch)
    response = client.post(f"/api/v1/organizations/{org['id']}/websites/{website_id}/verify")
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["verified"] is True
    assert data["status"] == "verified"
    assert data["attempts"] == 1

    website = client.get(f"/api/v1/organizations/{org['id']}/websites/{website_id}").json()
    assert website["status"] == "verified"
    assert website["verified_at"] is not None


def test_verify_meta_tag_missing_fails_and_records_attempt(client, monkeypatch):
    _, org, _ = authed_org(client)
    body = _create(client, org["id"])
    website_id = body["website"]["id"]

    async def fake_fetch(url: str) -> str:
        return "<html><head><title>No tag here</title></head></html>"

    monkeypatch.setattr(verifier, "fetch_url_text", fake_fetch)
    response = client.post(f"/api/v1/organizations/{org['id']}/websites/{website_id}/verify")
    assert response.status_code == 200
    data = response.json()
    assert data["verified"] is False
    assert data["status"] == "verification_failed"

    website = client.get(f"/api/v1/organizations/{org['id']}/websites/{website_id}").json()
    assert website["status"] == "verification_failed"


def test_verify_file_success(client, monkeypatch):
    _, org, _ = authed_org(client)
    body = _create(client, org["id"])
    website_id = body["website"]["id"]
    file_verification = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website_id}/verification",
        json={"method": "file"},
    ).json()
    token = file_verification["token"]

    async def fake_fetch(url: str) -> str:
        assert url.endswith("/.well-known/trustcheckout-verification.txt")
        return token + "\n"

    monkeypatch.setattr(verifier, "fetch_url_text", fake_fetch)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website_id}/verify",
        json={"method": "file"},
    )
    assert response.json()["verified"] is True
    assert response.json()["status"] == "verified"


def test_verify_cross_org_is_404(client):
    _, org, _ = authed_org(client)
    body = _create(client, org["id"])
    from tests.conftest import login_as, unique_email

    login_as(client, unique_email("other"))
    response = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{body['website']['id']}/verify"
    )
    assert response.status_code == 404


async def test_fetch_rejects_private_and_localhost_addresses():
    with pytest.raises(ValueError):
        await verifier.fetch_url_text("http://127.0.0.1/admin")
    with pytest.raises(ValueError):
        await verifier.fetch_url_text("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(ValueError):
        await verifier.fetch_url_text("http://localhost:8000/health")


async def test_fetch_rejects_non_http_schemes():
    with pytest.raises(ValueError):
        await verifier.fetch_url_text("ftp://example.com/file.txt")
    with pytest.raises(ValueError):
        await verifier.fetch_url_text("file:///etc/passwd")
