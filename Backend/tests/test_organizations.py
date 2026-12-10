"""Organization tests — create / read / update / members / RBAC.

Covers Workflow 1 acceptance criteria: users cannot access other
organizations' data, unauthorized users cannot access protected routes.
"""

from __future__ import annotations

from tests.conftest import (
    authed_org,
    create_org,
    login,
    login_as,
    register_verified,
    unique_email,
)


def test_create_org_requires_auth(client):
    assert client.post("/api/v1/organizations", json={"name": "X"}).status_code == 401


def test_create_org_makes_caller_owner(client):
    email = unique_email()
    login_as(client, email)
    org = create_org(client, "Acme Corp")
    assert org["role"] == "owner"
    assert org["name"] == "Acme Corp"
    assert org["slug"].startswith("acme-corp-")


def test_list_orgs_shows_only_mine(client):
    _, org1, _ = authed_org(client, unique_email("a"))
    response = client.get("/api/v1/organizations")
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["id"] == org1["id"]

    # A second user sees none of the first user's organizations.
    login_as(client, unique_email("b"))
    response = client.get("/api/v1/organizations")
    assert response.json()["total"] == 0


def test_get_org_as_non_member_is_404(client):
    _, org, _ = authed_org(client, unique_email("a"))
    login_as(client, unique_email("b"))
    assert client.get(f"/api/v1/organizations/{org['id']}").status_code == 404


def test_update_org_as_owner_and_as_non_member(client):
    _, org, owner_email = authed_org(client, unique_email("a"))
    response = client.patch(f"/api/v1/organizations/{org['id']}", json={"name": "Acme Renamed"})
    assert response.status_code == 200
    assert response.json()["name"] == "Acme Renamed"

    login_as(client, unique_email("b"))
    assert (
        client.patch(f"/api/v1/organizations/{org['id']}", json={"name": "Hijack"}).status_code
        == 404
    )
    login(client, owner_email)
    response = client.get(f"/api/v1/organizations/{org['id']}")
    assert response.json()["name"] == "Acme Renamed"


def test_add_member_and_list_members(client):
    _, org, owner_email = authed_org(client, unique_email("owner"))
    member_email = unique_email("member")
    register_verified(client, member_email)
    login(client, owner_email)  # back to the owner session
    # Batch #14: only admin/viewer are assignable via the API now
    # (analyst is deprecated); the add+list flow is exercised with
    # a viewer.
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": member_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "viewer"
    assert response.json()["email"] == member_email

    response = client.get(f"/api/v1/organizations/{org['id']}/members")
    assert response.status_code == 200
    assert response.json()["total"] == 2  # owner + viewer


def test_add_member_unknown_email_404_and_duplicate_409(client):
    _, org, owner_email = authed_org(client)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": "ghost@example.com", "role": "viewer"},
    )
    assert response.status_code == 404

    member_email = unique_email("member")
    register_verified(client, member_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": member_email, "role": "viewer"},
    )
    assert response.status_code == 201
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": member_email, "role": "viewer"},
    )
    assert response.status_code == 409


def test_viewer_cannot_invite_members(client):
    _, org, owner_email = authed_org(client, unique_email("owner"))
    viewer_email = unique_email("viewer")
    register_verified(client, viewer_email)
    login(client, owner_email)
    client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": viewer_email, "role": "viewer"},
    )
    login(client, viewer_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": unique_email("x"), "role": "viewer"},
    )
    assert response.status_code == 403


def test_only_owner_can_promote_to_owner(client):
    _, org, owner_email = authed_org(client)
    admin_email = unique_email("admin")
    register_verified(client, admin_email)
    login(client, owner_email)
    client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": admin_email, "role": "admin"},
    )
    members = client.get(f"/api/v1/organizations/{org['id']}/members").json()["items"]
    admin = next(m for m in members if m["email"] == admin_email)

    # Admin (not owner) cannot add or promote anyone to owner.
    candidate_email = unique_email("candidate")
    register_verified(client, candidate_email)
    login(client, admin_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": candidate_email, "role": "owner"},
    )
    assert response.status_code == 403
    response = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{admin['user_id']}",
        json={"role": "owner"},
    )
    assert response.status_code == 403

    # A current Owner can both add a new Owner and promote an
    # existing member to Owner (batch 26.65 UI flow).
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": candidate_email, "role": "owner"},
    )
    assert response.status_code == 201, response.text
    assert response.json()["role"] == "owner"
    response = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{admin['user_id']}",
        json={"role": "owner"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["role"] == "owner"


def test_last_owner_cannot_be_demoted_or_removed(client):
    _, org, owner_email = authed_org(client)
    members = client.get(f"/api/v1/organizations/{org['id']}/members").json()["items"]
    solo = members[0]
    assert solo["role"] == "owner"
    response = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{solo['user_id']}",
        json={"role": "admin"},
    )
    assert response.status_code == 400
    response = client.delete(f"/api/v1/organizations/{org['id']}/members/{solo['user_id']}")
    assert response.status_code == 400
    # The owner is still there.
    login(client, owner_email)
    members = client.get(f"/api/v1/organizations/{org['id']}/members").json()["items"]
    assert len(members) == 1
