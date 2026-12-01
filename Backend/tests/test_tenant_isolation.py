"""Tenant-isolation tests (Phase 2).

Rule: a user who is not a member of an organization gets 404 (not
403) for that org and everything in it — other tenants' objects are
indistinguishable from missing ones. Unauthenticated requests get 401.
"""

from tests.helpers import make_org, make_verified_user, make_website


def test_user_b_cannot_see_user_a_org_or_website(client):
    a_client, _a = make_verified_user("a@example.com")
    b_client, _b = make_verified_user("b@example.com")
    org = make_org(a_client, "A Corp")
    website = make_website(a_client, org["id"])

    # Organization detail / members / website list: 404 for B.
    assert b_client.get(f"/api/v1/organizations/{org['id']}").status_code == 404
    assert b_client.get(f"/api/v1/organizations/{org['id']}/members").status_code == 404
    assert b_client.get(f"/api/v1/organizations/{org['id']}/websites").status_code == 404
    # Website detail / update / archive: 404 for B.
    assert b_client.get(f"/api/v1/websites/{website['id']}").status_code == 404
    assert b_client.patch(
        f"/api/v1/websites/{website['id']}", json={"name": "Hijacked"}
    ).status_code == 404
    assert b_client.post(f"/api/v1/websites/{website['id']}/archive").status_code == 404
    # Creating a website in A's org: 404 for B.
    assert b_client.post(
        f"/api/v1/organizations/{org['id']}/websites",
        json={"name": "Evil", "url": "https://evil.example.com"},
    ).status_code == 404


def test_org_listing_only_shows_my_orgs(client):
    a_client, _a = make_verified_user("a2@example.com")
    b_client, _b = make_verified_user("b2@example.com")
    org_a = make_org(a_client, "A Corp")
    make_org(b_client, "B Corp")
    a_orgs = a_client.get("/api/v1/organizations").json()
    assert a_orgs["total"] == 1
    assert a_orgs["items"][0]["id"] == org_a["id"]
    b_orgs = b_client.get("/api/v1/organizations").json()
    assert b_orgs["total"] == 1
    assert b_orgs["items"][0]["id"] != org_a["id"]


def test_unauthenticated_requests_return_401(client):
    a_client, _a = make_verified_user("a3@example.com")
    org = make_org(a_client, "A Corp")
    website = make_website(a_client, org["id"])
    assert client.get(f"/api/v1/organizations/{org['id']}").status_code == 401
    assert client.get(f"/api/v1/websites/{website['id']}").status_code == 401
    assert client.get("/api/v1/organizations").status_code == 401
