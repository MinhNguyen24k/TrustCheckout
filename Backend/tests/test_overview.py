"""Overview tests (Phase 3).

Covers: organisation overview counts (websites by status, members
by role, recent activity), website overview (verification summary,
pages_count, recent activity), the ``not_available`` list of future
modules, tenant isolation (non-member -> 404), authentication
(anonymous -> 401), and read access for the Viewer role.

The verification fetch is faked with ``monkeypatch`` on
``website_service.fetch_url_content`` — no real network access
happens in these tests. Nothing here asserts a metric that has no
real source: audits, dark patterns, journeys and datasets must NOT
appear as data in any overview response.
"""

from fastapi.testclient import TestClient

from app.main import app
from app.security.permissions import Role
from app.services import website_service
from tests.helpers import (
    add_member_direct,
    make_org,
    make_verified_user,
    make_website,
)


def _verify_website(owner_client, website, url: str):
    """Start meta-tag verification and fake a successful check."""
    started = owner_client.post(
        f"/api/v1/websites/{website['id']}/verification/start",
        json={"method": "meta_tag"},
    ).json()
    return started["token"]


def _setup_org_with_websites(client, monkeypatch):
    """Org with one verified and one pending website. Returns
    (owner_client, org, verified_website, pending_website)."""
    owner_client, _ = make_verified_user("ov-owner@example.com")
    org = make_org(owner_client, "Overview Corp")
    verified_site = make_website(
        owner_client, org["id"], url="https://verified.example.com", name="Verified Shop"
    )
    token = _verify_website(owner_client, verified_site, "https://verified.example.com")

    def fake_fetch(url: str) -> str:
        return (
            "<html><head>"
            f'<meta name="trustcheckout-verification" content="{token}">'
            "</head></html>"
        )

    monkeypatch.setattr(website_service, "fetch_url_content", fake_fetch)
    checked = owner_client.post(
        f"/api/v1/websites/{verified_site['id']}/verification/check"
    )
    assert checked.status_code == 200, checked.text
    assert checked.json()["status"] == "verified"
    pending_site = make_website(
        owner_client, org["id"], url="https://pending.example.com", name="Pending Shop"
    )
    return owner_client, org, verified_site, pending_site


def test_organization_overview_counts(client, monkeypatch):
    owner_client, org, _verified_site, _pending_site = _setup_org_with_websites(
        client, monkeypatch
    )
    # Add a Viewer member so the member counts are non-trivial.
    _, viewer = make_verified_user("ov-viewer@example.com")
    add_member_direct(org["id"], viewer["id"], Role.VIEWER)

    response = owner_client.get(f"/api/v1/organizations/{org['id']}/overview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["organization_id"] == org["id"]
    assert body["organization_name"] == "Overview Corp"
    assert body["websites"]["total"] == 2
    assert body["websites"]["verified"] == 1
    assert body["websites"]["pending_verification"] == 1
    assert body["websites"]["verification_failed"] == 0
    assert body["websites"]["archived"] == 0
    assert body["members_total"] == 2
    assert body["members_by_role"]["owner"] == 1
    assert body["members_by_role"]["viewer"] == 1
    assert body["members_by_role"]["admin"] == 0
    # Recent activity is real ActivityLog rows, newest first.
    actions = [item["action"] for item in body["recent_activity"]]
    assert "website.created" in actions
    assert "organization.created" in actions
    assert all(item["actor_email"] for item in body["recent_activity"])
    # Future modules are listed as not available, never as data.
    # Phase 5: audits exist now, so they are no longer "not available".
    assert "audits" not in body["not_available"]
    assert "dark_patterns" in body["not_available"]
    assert "audits" not in body
    assert "dark_patterns" not in body
    assert "trust_score" not in body


def test_website_overview_verified_site(client, monkeypatch):
    owner_client, _org, verified_site, _ = _setup_org_with_websites(client, monkeypatch)
    response = owner_client.get(
        f"/api/v1/websites/{verified_site['id']}/overview"
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["website"]["id"] == verified_site["id"]
    assert body["website"]["status"] == "verified"
    assert body["website"]["domain"] == "verified.example.com"
    assert body["verification"] is not None
    assert body["verification"]["status"] == "verified"
    assert body["verification"]["method"] == "meta_tag"
    assert body["verification"]["attempts"] == 1
    assert body["verification"]["verified_at"]
    assert "token" not in body["verification"]
    # No pages collected yet: the Phase 5 audit worker has not run.
    assert body["pages_count"] == 0
    actions = [item["action"] for item in body["recent_activity"]]
    assert "website.verified" in actions
    assert "website.created" in actions
    # Phase 5: audits exist now (see test_audits.py).
    assert "audits" not in body["not_available"]


def test_website_overview_without_verification(client):
    owner_client, _ = make_verified_user("ov-nostart@example.com")
    org = make_org(owner_client, "NoStart Corp")
    website = make_website(owner_client, org["id"], url="https://nostart.example.com")
    response = owner_client.get(f"/api/v1/websites/{website['id']}/overview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["verification"] is None
    assert body["pages_count"] == 0
    assert body["recent_activity"]  # website.created is logged


def test_overview_tenant_isolation(client, monkeypatch):
    owner_client, org, verified_site, _ = _setup_org_with_websites(client, monkeypatch)
    outsider_client, _ = make_verified_user("ov-outsider@example.com")
    org_response = outsider_client.get(f"/api/v1/organizations/{org['id']}/overview")
    assert org_response.status_code == 404
    site_response = outsider_client.get(
        f"/api/v1/websites/{verified_site['id']}/overview"
    )
    assert site_response.status_code == 404
    # A missing website is indistinguishable from a foreign one.
    missing = owner_client.get(
        "/api/v1/websites/00000000-0000-0000-0000-000000000000/overview"
    )
    assert missing.status_code == 404


def test_overview_requires_authentication(client, monkeypatch):
    _owner_client, org, verified_site, _ = _setup_org_with_websites(client, monkeypatch)
    anonymous = TestClient(app)
    assert (
        anonymous.get(f"/api/v1/organizations/{org['id']}/overview").status_code == 401
    )
    assert (
        anonymous.get(f"/api/v1/websites/{verified_site['id']}/overview").status_code
        == 401
    )


def test_overview_viewer_can_read(client, monkeypatch):
    _owner_client, org, verified_site, _ = _setup_org_with_websites(client, monkeypatch)
    _, viewer = make_verified_user("ov-viewer2@example.com")
    add_member_direct(org["id"], viewer["id"], Role.VIEWER)
    # Log in as the Viewer member (fresh client, same account).
    from tests.helpers import login

    viewer_client = TestClient(app)
    logged_in = login(viewer_client, "ov-viewer2@example.com")
    assert logged_in.status_code == 200, logged_in.text
    assert (
        viewer_client.get(f"/api/v1/organizations/{org['id']}/overview").status_code
        == 200
    )
    assert (
        viewer_client.get(f"/api/v1/websites/{verified_site['id']}/overview").status_code
        == 200
    )
