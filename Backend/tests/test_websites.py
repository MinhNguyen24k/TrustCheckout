"""Website tests — CRUD, URL validation, duplicate domains, RBAC,
organization scoping (Workflow 2)."""

from __future__ import annotations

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


def _create(client, org_id, url="https://shop.example.com", name="Shop"):
    return client.post(
        f"/api/v1/organizations/{org_id}/websites",
        json={"name": name, "url": url, "category": "fashion"},
    )


def test_create_website_requires_auth(client):
    response = client.post(
        "/api/v1/organizations/00000000-0000-0000-0000-000000000000/websites",
        json={"name": "Shop", "url": "https://shop.example.com"},
    )
    assert response.status_code == 401


def test_create_website_success_and_verification_token(client):
    _, org, _ = authed_org(client)
    response = _create(client, org["id"], url="https://Shop.Example.com/")
    assert response.status_code == 201, response.text
    body = response.json()
    website = body["website"]
    assert website["status"] == "pending_verification"
    assert website["domain"] == "shop.example.com"
    assert website["url"] == "https://shop.example.com"
    assert website["organization_id"] == org["id"]
    assert body["verification"]["method"] == "meta_tag"
    assert body["verification"]["token"]
    assert "trustcheckout-verification" in body["verification"]["instructions"]


def test_create_website_rejects_bad_urls(client):
    _, org, _ = authed_org(client)
    for bad_url in [
        "ftp://shop.example.com",
        "not-a-url",
        "http://localhost:3000",
        "https://",
    ]:
        response = _create(client, org["id"], url=bad_url)
        assert response.status_code in {400, 422}, (bad_url, response.text)


def test_duplicate_domain_same_org_conflicts_other_org_ok(client):
    _, org, owner_email = authed_org(client)
    assert _create(client, org["id"]).status_code == 201
    response = _create(client, org["id"], url="https://shop.example.com/other-path")
    assert response.status_code == 409

    # Same domain in a different organization is allowed.
    _, org2, _ = authed_org(client, unique_email("owner2"))
    assert _create(client, org2["id"]).status_code == 201


def test_list_websites_pagination_and_status_filter(client, monkeypatch):
    _, org, _ = authed_org(client)
    # Phase B: the Free plan allows 1 website; this test needs 3.
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    for i in range(3):
        assert _create(client, org["id"], url=f"https://shop{i}.example.com").status_code == 201
    response = client.get(f"/api/v1/organizations/{org['id']}/websites?page=1&page_size=2")
    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 3
    assert body["pages"] == 2
    assert len(body["items"]) == 2

    response = client.get(f"/api/v1/organizations/{org['id']}/websites?status=verified")
    assert response.json()["total"] == 0
    response = client.get(f"/api/v1/organizations/{org['id']}/websites?q=shop1")
    assert response.json()["total"] == 1


def test_get_website_cross_org_is_404(client):
    _, org, _ = authed_org(client)
    website = _create(client, org["id"]).json()["website"]
    login_as(client, unique_email("other"))
    assert (
        client.get(f"/api/v1/organizations/{org['id']}/websites/{website['id']}").status_code == 404
    )


def test_update_website_and_domain_change_resets_verification(client):
    _, org, _ = authed_org(client)
    website = _create(client, org["id"]).json()["website"]
    response = client.patch(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}",
        json={"name": "Renamed Shop"},
    )
    assert response.status_code == 200
    assert response.json()["name"] == "Renamed Shop"
    assert response.json()["status"] == "pending_verification"

    response = client.patch(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}",
        json={"url": "https://newshop.example.com"},
    )
    assert response.status_code == 200
    assert response.json()["domain"] == "newshop.example.com"
    assert response.json()["status"] == "pending_verification"


def test_update_url_to_duplicate_domain_conflicts(client, monkeypatch):
    _, org, _ = authed_org(client)
    # Phase B: the Free plan allows 1 website; this test needs 2.
    enable_sepay(monkeypatch)
    buy_plan(client, org["id"], "growth")
    _create(client, org["id"], url="https://a.example.com")
    website2 = _create(client, org["id"], url="https://b.example.com").json()["website"]
    response = client.patch(
        f"/api/v1/organizations/{org['id']}/websites/{website2['id']}",
        json={"url": "https://a.example.com"},
    )
    assert response.status_code == 409


def test_viewer_cannot_create_website(client):
    _, org, owner_email = authed_org(client)
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    login(client, viewer_email)
    response = _create(client, org["id"])
    assert response.status_code == 403


def test_analyst_can_create_but_not_archive(client, tmp_path):
    _, org, owner_email = authed_org(client)
    analyst_email = unique_email("analyst")
    register_verified(client, analyst_email)
    login(client, owner_email)
    # Batch #14: analyst memberships are seeded directly — the API
    # no longer assigns the deprecated role (422).
    seed_member(tmp_path, org["id"], analyst_email, "analyst")
    login(client, analyst_email)
    website = _create(client, org["id"]).json()["website"]
    assert website["status"] == "pending_verification"
    response = client.post(f"/api/v1/organizations/{org['id']}/websites/{website['id']}/archive")
    assert response.status_code == 403


def test_archive_then_same_domain_can_be_registered_again(client):
    _, org, _ = authed_org(client)
    website = _create(client, org["id"]).json()["website"]
    response = client.post(f"/api/v1/organizations/{org['id']}/websites/{website['id']}/archive")
    assert response.status_code == 200
    assert response.json()["status"] == "archived"
    assert _create(client, org["id"]).status_code == 201


def test_suspend_website(client):
    _, org, _ = authed_org(client)
    website = _create(client, org["id"]).json()["website"]
    response = client.post(f"/api/v1/organizations/{org['id']}/websites/{website['id']}/suspend")
    assert response.status_code == 200
    assert response.json()["status"] == "suspended"
