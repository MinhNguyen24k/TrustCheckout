"""Security checks (Phase 13, master prompt §9).

These are executable checks, not a checklist document: every
assertion below actually runs against the real app.

1. Authorization matrix — Viewer is read-only on every write, an
   Analyst may not approve recommendations, non-members get 404
   (the org's existence is never leaked), unauthenticated callers
   get 401.
2. SSRF guard — the hostname validator rejects localhost, private,
   loopback, link-local, reserved and cloud-metadata addresses
   before any fetch happens.
3. Input validation — bad payloads are 422, never silently accepted.
4. Secret hygiene — no ``.env`` file lives in the repository and
   ``.env.example`` contains no real secret values (only blanks and
   the clearly-marked dev default).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

import app.services.website_verification as verifier
from tests.conftest import (
    authed_org,
    create_website,
    login,
    register_verified,
    seed_member,
    unique_email,
)
from tests.test_risk import _setup

REPO_ROOT = Path(__file__).resolve().parents[2]


def _add_member(client, org_id, email, role):
    register_verified(client, email)
    response = client.post(
        f"/api/v1/organizations/{org_id}/members", json={"email": email, "role": role}
    )
    assert response.status_code == 201, response.text
    login(client, email)


def test_viewer_is_read_only_everywhere(client, monkeypatch):
    """Every write endpoint in the product must refuse a Viewer."""
    org, website, _, _, owner_email = _setup(client, monkeypatch)
    org_id, website_id = org["id"], website["id"]
    _add_member(client, org_id, unique_email("viewer"), "viewer")

    # Reads still work for a Viewer.
    assert client.get(f"/api/v1/organizations/{org_id}/overview").status_code == 200
    assert client.get(f"/api/v1/organizations/{org_id}/websites").status_code == 200
    assert (
        client.get(
            f"/api/v1/organizations/{org_id}/websites/{website_id}/journey/funnel"
        ).status_code
        == 200
    )
    assert client.get(f"/api/v1/organizations/{org_id}/reports").status_code == 200
    assert client.get(f"/api/v1/organizations/{org_id}/activity-log").status_code == 200

    # Every write is 403.
    writes = [
        (
            "POST",
            f"/api/v1/organizations/{org_id}/websites",
            {"name": "X", "url": "https://x.example.com"},
        ),
        ("POST", f"/api/v1/organizations/{org_id}/websites/{website_id}/audits", {}),
        (
            "POST",
            f"/api/v1/organizations/{org_id}/websites/{website_id}/risk/compute",
            {},
        ),
        (
            "POST",
            f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/generate",
            {},
        ),
        (
            "POST",
            f"/api/v1/organizations/{org_id}/reports",
            {"report_type": "management_summary"},
        ),
        ("PATCH", f"/api/v1/organizations/{org_id}/settings", {"timezone": "UTC"}),
        (
            "POST",
            f"/api/v1/organizations/{org_id}/members",
            {"email": "nobody@example.com", "role": "analyst"},
        ),
        ("PATCH", f"/api/v1/organizations/{org_id}", {"name": "Renamed"}),
    ]
    for method, url, payload in writes:
        response = (
            client.request(method, url, json=payload)
            if payload is not None
            else client.request(method, url)
        )
        assert response.status_code == 403, (method, url, response.status_code, response.text)

    # The import upload is multipart, so it is checked separately
    # (the JSON-body call above would fail validation first).
    upload = client.post(
        f"/api/v1/organizations/{org_id}/imports",
        data={"website_id": website_id},
        files={"file": ("events.csv", b"event_id\n", "text/csv")},
    )
    assert upload.status_code == 403, upload.text


def test_analyst_cannot_approve_recommendations(client, monkeypatch, tmp_path):
    """Approving/rejecting is a management decision (Phase 10)."""
    org, website, _, _, owner_email = _setup(client, monkeypatch)
    org_id, website_id = org["id"], website["id"]
    from tests.test_recommendations import _confirm_findings, _generate

    _confirm_findings(client, org_id, {"PR-01", "SC-01"})
    created = _generate(client, org_id, website_id).json()["created"]
    rec_id = created[0]["id"]
    rec_url = (
        f"/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/{rec_id}/status"
    )
    # The owner may move it to Pending Review; the Analyst may not
    # approve it from there.
    assert client.patch(rec_url, json={"status": "pending_review"}).status_code == 200
    # Batch #14: the analyst membership is seeded directly — the API
    # no longer assigns the deprecated role (422).
    analyst_email = unique_email("analyst")
    register_verified(client, analyst_email)
    seed_member(tmp_path, org_id, analyst_email, "analyst")
    login(client, analyst_email)
    assert client.patch(rec_url, json={"status": "approved"}).status_code == 403
    assert client.patch(rec_url, json={"status": "rejected"}).status_code == 403
    # …but the Analyst may still read it.
    assert client.get(rec_url.rsplit("/status", 1)[0]).status_code == 200


def test_cross_org_access_is_404_not_403(client, monkeypatch):
    """A member of org B sees org A's data as not-found, never as
    forbidden — the existence of the other org is not leaked."""
    org, website, _, _, _ = _setup(client, monkeypatch)
    _, other_org, _ = authed_org(client, unique_email("other-owner"))
    other_id = other_org["id"]
    for url in (
        f"/api/v1/organizations/{org['id']}",
        f"/api/v1/organizations/{org['id']}/websites",
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}",
        f"/api/v1/organizations/{org['id']}/overview",
        f"/api/v1/organizations/{org['id']}/findings",
        f"/api/v1/organizations/{org['id']}/reports",
        f"/api/v1/organizations/{org['id']}/activity-log",
        f"/api/v1/organizations/{org['id']}/settings",
    ):
        response = client.get(url)
        assert response.status_code == 404, (url, response.status_code)
    # And org A cannot see org B's (empty) data either — it is a
    # different org, not an error.
    assert client.get(f"/api/v1/organizations/{other_id}/websites").status_code == 200


def test_unauthenticated_is_401_on_protected_routes(client):
    """No session cookie, no access — on every protected group."""
    _, org, _ = authed_org(client)
    org_id = org["id"]
    # Log out (the fixture client then holds no valid session) and
    # re-check every group. Logout itself is the Phase 2 behaviour:
    # after it, ``me`` is 401.
    assert client.post("/api/v1/auth/logout").status_code == 200
    for url in (
        "/api/v1/organizations",
        f"/api/v1/organizations/{org_id}",
        f"/api/v1/organizations/{org_id}/overview",
        f"/api/v1/organizations/{org_id}/websites",
        f"/api/v1/organizations/{org_id}/findings",
        f"/api/v1/organizations/{org_id}/reports",
        f"/api/v1/organizations/{org_id}/activity-log",
        f"/api/v1/organizations/{org_id}/settings",
        "/api/v1/auth/me",
    ):
        response = client.get(url)
        assert response.status_code == 401, (url, response.status_code, response.text)


@pytest.mark.parametrize(
    "hostname",
    [
        "localhost",
        "metadata.google.internal",
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.1",
        "172.16.0.9",
        "169.254.169.254",
        "0.0.0.0",
        "::1",
    ],
)
def test_ssrf_guard_rejects_non_public_hosts(hostname, monkeypatch):
    """The validator must reject the address before any fetch. The
    guard resolves the hostname, so these are exercised through
    ``_validate_host`` directly — no network request is made."""
    with pytest.raises(ValueError):
        verifier._validate_host(hostname, 443)


def test_ssrf_guard_rejects_non_http_schemes():
    """Only http/https may be fetched — file://, ftp://, gopher://
    and friends are refused before resolution."""
    import asyncio

    for url in ("file:///etc/passwd", "ftp://example.com/x", "gopher://example.com/"):
        with pytest.raises(ValueError, match="Only http"):
            asyncio.run(verifier.fetch_url_text(url))


def test_input_validation_rejects_bad_payloads(client, monkeypatch):
    """Malformed input is a 422 with the error envelope, never a
    silently-accepted or half-created record."""
    # Bad email + weak password.
    bad = client.post(
        "/api/v1/auth/register",
        json={"name": "X", "email": "not-an-email", "password": "short"},
    )
    assert bad.status_code == 422, bad.text
    assert bad.json()["error"]["code"] == "validation_error"

    _, org, _ = authed_org(client)
    org_id = org["id"]
    # Bad website URL.
    bad_site = client.post(
        f"/api/v1/organizations/{org_id}/websites",
        json={"name": "X", "url": "not-a-url"},
    )
    assert bad_site.status_code == 422, bad_site.text

    # Non-CSV upload.
    website = create_website(client, org_id)["website"]
    bad_upload = client.post(
        f"/api/v1/organizations/{org_id}/imports",
        data={"website_id": website["id"]},
        files={"file": ("events.txt", b"hello", "text/plain")},
    )
    assert bad_upload.status_code in (400, 422), bad_upload.text

    # Inverted date range on the funnel.
    bad_range = client.get(
        f"/api/v1/organizations/{org_id}/websites/{website['id']}/journey/funnel",
        params={"start": "2026-11-03T00:00:00Z", "end": "2026-11-01T00:00:00Z"},
    )
    assert bad_range.status_code == 422, bad_range.text

    # Bad timezone / language on settings.
    bad_settings = client.patch(
        f"/api/v1/organizations/{org_id}/settings",
        json={"timezone": "Not/AZone", "default_language": "xx"},
    )
    assert bad_settings.status_code == 422, bad_settings.text

    # Unknown report type.
    bad_report = client.post(
        f"/api/v1/organizations/{org_id}/reports",
        json={"report_type": "not_a_report"},
    )
    assert bad_report.status_code == 422, bad_report.text


def test_no_env_file_and_no_real_secrets_in_env_example():
    """Secret hygiene, checked on the actual repository tree:
    no ``.env`` file is committed, and ``.env.example`` holds no
    real secret value — only blanks and the clearly-marked dev
    default for SECRET_KEY."""
    assert not (REPO_ROOT / ".env").exists()
    assert not (REPO_ROOT / "Backend" / ".env").exists()
    example = (REPO_ROOT / ".env.example").read_text()
    for line in example.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip("\"'")
        if key in {"SECRET_KEY", "SEPAY_WEBHOOK_SECRET", "GOOGLE_CLIENT_SECRET"}:
            assert value in {
                "",
                "dev-only-not-a-real-secret",
                "dev-only-change-me-before-production",
                "change-me-in-prod",
            }, (key, value)
        if key in {"GOOGLE_CLIENT_ID"}:
            assert value == "", (key, value)


def test_no_hardcoded_secret_assignments_in_source():
    """A coarse grep over the shipped source (app, MCP server,
    Infra, workflows): no assignment of a long literal to a
    secret-looking variable name. The test SECRET_KEY in the test
    suite itself is excluded — it is labelled test-only and never
    signs production tokens."""
    secret_re = re.compile(
        r"(?i)(secret|password|api[_-]?key|hash_secret|client_secret)\s*=\s*['\"][^'\"]{12,}['\"]"
    )
    offenders = []
    for root in ("Backend/app", "Backend/alembic", "MCP/server", "Infra", ".github"):
        for path in (REPO_ROOT / root).rglob("*"):
            if path.is_file() and path.suffix in {".py", ".yml", ".yaml"}:
                for lineno, line in enumerate(path.read_text(errors="ignore").splitlines(), 1):
                    if secret_re.search(line):
                        offenders.append(f"{path.relative_to(REPO_ROOT)}:{lineno}")
    assert offenders == [], offenders
