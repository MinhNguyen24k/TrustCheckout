"""Business Overview tests (Phase 3, extended in Phase 11): real
aggregates from Phase 2 rows, module availability, and tenant/RBAC
rules. Every module now has a real data source (reports arrived in
Phase 11), so no module is ``not_implemented`` any more."""

from __future__ import annotations

import app.services.website_verification as verifier
from tests.conftest import (
    authed_org,
    buy_plan,
    enable_sepay,
    login,
    login_as,
    register_verified,
    seed_member,
    unique_email,
)


def _create(client, org_id, url, name="Shop"):
    response = client.post(
        f"/api/v1/organizations/{org_id}/websites",
        json={"name": name, "url": url},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _overview(client, org_id):
    return client.get(f"/api/v1/organizations/{org_id}/overview")


def _add_member(client, org_id, email, role):
    response = client.post(
        f"/api/v1/organizations/{org_id}/members",
        json={"email": email, "role": role},
    )
    assert response.status_code == 201, response.text


def test_overview_requires_auth(client):
    response = client.get("/api/v1/organizations/00000000-0000-0000-0000-000000000000/overview")
    assert response.status_code == 401


def test_overview_empty_org_has_zero_counts_and_labelled_modules(client):
    _, org, _ = authed_org(client)
    response = _overview(client, org["id"])
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["organization"]["id"] == org["id"]
    assert body["organization"]["name"] == "Acme Corp"
    assert body["generated_at"]

    websites = body["websites"]
    assert websites["total"] == 0
    assert websites["by_status"] == {
        "pending_verification": 0,
        "verified": 0,
        "verification_failed": 0,
        "suspended": 0,
        "archived": 0,
    }
    assert websites["verified"] == 0
    assert websites["verified_percentage"] is None  # no denominator, not 0%
    assert body["members"] == {
        "total": 1,
        "by_role": {"owner": 1, "admin": 0, "analyst": 0, "viewer": 0},
    }
    assert body["recent_websites"] == []
    assert body["verification"] == {
        "total_attempts": 0,
        "successful_verifications": 0,
        "websites_with_attempts": 0,
        "recent_attempts": [],
    }
    # No module invents a number: every future module is labelled,
    # with a null count and the phase that will build it. Datasets
    # (Phase 4), audits (Phase 5), dark patterns (Phase 6) and
    # customer journey (Phase 7) are real modules now, so they
    # report a real count (0).
    assert body["modules"] == {
        "audits": {
            "status": "available",
            "phase": 5,
            "label": "Website Audit (Playwright crawl) is available.",
            "count": 0,
        },
        "dark_patterns": {
            "status": "available",
            "phase": 6,
            "label": "Dark Pattern Detection (rule-based findings) is available.",
            "count": 0,
        },
        "datasets": {
            "status": "available",
            "phase": 4,
            "label": "Data Management (CSV import) is available.",
            "count": 0,
        },
        "customer_journey": {
            "status": "available",
            "phase": 7,
            "label": "Customer Journey Analytics is available.",
            "count": 0,
        },
        "process_mining": {
            "status": "available",
            "phase": 8,
            "label": "Process Mining is available.",
            "count": 0,
        },
        "risk_assessments": {
            "status": "available",
            "phase": 9,
            "label": "Risk Assessment (TRS) is available.",
            "count": 0,
        },
        "recommendations": {
            "status": "available",
            "phase": 10,
            "label": "Recommendation Engine (BPS) is available.",
            "count": 0,
        },
        "reports": {
            "status": "available",
            "phase": 11,
            "label": "Reports and Settings are available.",
            "count": 0,
        },
    }


def test_overview_website_status_counts_and_recent_websites(client, monkeypatch):
    _, org, _ = authed_org(client)
    org_id = org["id"]
    # Phase B: the Free plan allows 1 website; this test needs 3.
    enable_sepay(monkeypatch)
    buy_plan(client, org_id, "growth")
    site_a = _create(client, org_id, "https://a.example.com")["website"]
    site_b = _create(client, org_id, "https://b.example.com")["website"]
    _create(client, org_id, "https://c.example.com")

    assert (
        client.post(f"/api/v1/organizations/{org_id}/websites/{site_a['id']}/suspend").status_code
        == 200
    )
    assert (
        client.post(f"/api/v1/organizations/{org_id}/websites/{site_b['id']}/archive").status_code
        == 200
    )

    body = _overview(client, org_id).json()
    websites = body["websites"]
    assert websites["total"] == 3
    assert websites["by_status"] == {
        "pending_verification": 1,
        "verified": 0,
        "verification_failed": 0,
        "suspended": 1,
        "archived": 1,
    }
    assert websites["verified_percentage"] == 0.0
    assert {w["domain"] for w in body["recent_websites"]} == {
        "a.example.com",
        "b.example.com",
        "c.example.com",
    }


def test_overview_verification_attempts_and_percentage(client, monkeypatch):
    _, org, _ = authed_org(client)
    org_id = org["id"]
    # Phase B: the Free plan allows 1 website; this test needs 2.
    enable_sepay(monkeypatch)
    buy_plan(client, org_id, "growth")
    good = _create(client, org_id, "https://good.example.com")
    bad = _create(client, org_id, "https://bad.example.com")
    good_token = good["verification"]["token"]

    async def fake_fetch(url: str) -> str:
        if "good.example.com" in url:
            return (
                f'<html><head><meta name="trustcheckout-verification" '
                f'content="{good_token}"></head></html>'
            )
        return "<html><head><title>No tag here</title></head></html>"

    monkeypatch.setattr(verifier, "fetch_url_text", fake_fetch)
    assert (
        client.post(
            f"/api/v1/organizations/{org_id}/websites/{good['website']['id']}/verify"
        ).json()["verified"]
        is True
    )
    assert (
        client.post(
            f"/api/v1/organizations/{org_id}/websites/{bad['website']['id']}/verify"
        ).json()["verified"]
        is False
    )

    body = _overview(client, org_id).json()
    assert body["websites"]["verified"] == 1
    assert body["websites"]["verification_failed"] == 1
    assert body["websites"]["verified_percentage"] == 50.0
    verification = body["verification"]
    assert verification["total_attempts"] == 2
    assert verification["successful_verifications"] == 1
    assert verification["websites_with_attempts"] == 2
    assert len(verification["recent_attempts"]) == 2
    by_domain = {a["domain"]: a for a in verification["recent_attempts"]}
    assert by_domain["good.example.com"]["verified"] is True
    assert by_domain["good.example.com"]["attempts"] == 1
    assert by_domain["bad.example.com"]["verified"] is False
    assert by_domain["bad.example.com"]["last_error"]


def test_overview_cross_org_is_404_and_unknown_org_is_404(client):
    _, org, _ = authed_org(client)
    login_as(client, unique_email("other"))
    assert _overview(client, org["id"]).status_code == 404
    assert _overview(client, "00000000-0000-0000-0000-000000000000").status_code == 404


def test_overview_member_counts_and_viewer_can_read(client, tmp_path):
    _, org, owner_email = authed_org(client)
    org_id = org["id"]
    analyst_email = unique_email("analyst")
    viewer_email = unique_email("viewer")
    register_verified(client, analyst_email)
    register_verified(client, viewer_email)
    login(client, owner_email)
    # Batch #14: the analyst membership is seeded directly — the API
    # no longer assigns the deprecated role (422).
    seed_member(tmp_path, org_id, analyst_email, "analyst")
    _add_member(client, org_id, viewer_email, "viewer")

    body = _overview(client, org_id).json()
    assert body["members"] == {
        "total": 3,
        "by_role": {"owner": 1, "admin": 0, "analyst": 1, "viewer": 1},
    }

    login(client, viewer_email)
    response = _overview(client, org_id)
    assert response.status_code == 200, response.text
    assert response.json()["members"]["total"] == 3
