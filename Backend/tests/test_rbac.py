"""RBAC tests (Phase 2).

Roles: Owner > Admin > Analyst > Viewer.
- Viewer: read only — cannot create websites, cannot update them.
- Analyst: websites + verification, but no member management.
- Admin: member management EXCEPT Owner roles/removal.
- Owner: everything, but the last Owner can neither be demoted nor
  removed (last-Owner guard).

Memberships for non-owner roles are inserted directly in test setup
(``add_member_direct``): Phase 2 has no invite/add-member endpoint.
"""

from app.security.permissions import Role
from tests.helpers import (
    add_member_direct,
    make_org,
    make_verified_user,
    make_website,
)


def _setup_org_with_roles(client):
    """Owner + one member of each other role. Returns dict of clients/org."""
    owner_client, owner = make_verified_user("owner@example.com")
    org = make_org(owner_client, "RBAC Corp")
    members = {}
    for role, email in [
        (Role.ADMIN, "admin@example.com"),
        (Role.ANALYST, "analyst@example.com"),
        (Role.VIEWER, "viewer@example.com"),
    ]:
        member_client, member = make_verified_user(email)
        add_member_direct(org["id"], member["id"], role)
        members[role.value] = (member_client, member)
    members["owner"] = (owner_client, owner)
    members["org"] = org
    return members


def test_viewer_cannot_create_or_update_website(client):
    ctx = _setup_org_with_roles(client)
    viewer_client, _ = ctx["viewer"]
    org = ctx["org"]
    create = viewer_client.post(
        f"/api/v1/organizations/{org['id']}/websites",
        json={"name": "Shop", "url": "https://shop.example.com"},
    )
    assert create.status_code == 403
    assert create.json()["error"]["code"] == "forbidden"
    website = make_website(ctx["owner"][0], org["id"])
    update = viewer_client.patch(f"/api/v1/websites/{website['id']}", json={"name": "Nope"})
    assert update.status_code == 403


def test_analyst_can_manage_websites_but_not_members(client):
    ctx = _setup_org_with_roles(client)
    analyst_client, analyst = ctx["analyst"]
    org = ctx["org"]
    website = make_website(analyst_client, org["id"], url="https://analyst.example.com")
    assert website["status"] == "pending_verification"
    updated = analyst_client.patch(
        f"/api/v1/websites/{website['id']}", json={"name": "Renamed"}
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Renamed"
    # Analyst cannot change member roles.
    response = analyst_client.patch(
        f"/api/v1/organizations/{org['id']}/members/{analyst['id']}",
        json={"role": "admin"},
    )
    assert response.status_code == 403
    # Analyst cannot remove members either.
    assert analyst_client.delete(
        f"/api/v1/organizations/{org['id']}/members/{analyst['id']}"
    ).status_code == 403


def test_admin_can_manage_analyst_but_not_owner(client):
    ctx = _setup_org_with_roles(client)
    admin_client, _admin = ctx["admin"]
    _analyst_client, analyst = ctx["analyst"]
    _owner_client, owner = ctx["owner"]
    org = ctx["org"]
    # Admin CAN promote an Analyst to Admin.
    promoted = admin_client.patch(
        f"/api/v1/organizations/{org['id']}/members/{analyst['id']}",
        json={"role": "admin"},
    )
    assert promoted.status_code == 200
    assert promoted.json()["role"] == "admin"
    # Admin CANNOT change the Owner's role.
    assert admin_client.patch(
        f"/api/v1/organizations/{org['id']}/members/{owner['id']}",
        json={"role": "admin"},
    ).status_code == 403
    # Admin CANNOT promote anyone to Owner.
    assert admin_client.patch(
        f"/api/v1/organizations/{org['id']}/members/{analyst['id']}",
        json={"role": "owner"},
    ).status_code == 403
    # Admin CANNOT remove the Owner.
    assert admin_client.delete(
        f"/api/v1/organizations/{org['id']}/members/{owner['id']}"
    ).status_code == 403
    # Admin CAN remove a (now Admin) member.
    assert admin_client.delete(
        f"/api/v1/organizations/{org['id']}/members/{analyst['id']}"
    ).status_code == 200


def test_last_owner_guard(client):
    owner_client, owner = make_verified_user("sole-owner@example.com")
    org = make_org(owner_client, "Solo Corp")
    # The sole Owner cannot demote themself.
    demote = owner_client.patch(
        f"/api/v1/organizations/{org['id']}/members/{owner['id']}",
        json={"role": "admin"},
    )
    assert demote.status_code == 403
    # The sole Owner cannot remove themself.
    remove = owner_client.delete(f"/api/v1/organizations/{org['id']}/members/{owner['id']}")
    assert remove.status_code == 403
    # The org still lists its Owner.
    members = owner_client.get(f"/api/v1/organizations/{org['id']}/members").json()
    assert members["total"] == 1
    assert members["items"][0]["role"] == "owner"
