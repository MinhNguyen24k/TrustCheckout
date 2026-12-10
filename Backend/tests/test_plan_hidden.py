"""Hidden (archived) plans (batch 26.68).

A hidden plan disappears from every customer-facing plan list
(public pricing, authenticated plans, the public chatbot's
pricing answer) and can no longer be bought or assigned to a new
subscription — while an existing subscription on it stays active
until it ends or is cancelled, payment history stays readable,
and the platform admin still sees the plan (with ``is_hidden``)
and can unhide it. The delete guard is untouched: a plan with a
subscription or payment order still cannot be deleted (409).
Only a platform admin can hide / unhide (router dependency).
"""

from __future__ import annotations

import uuid

from tests.conftest import authed_org, buy_plan, login, login_as, unique_email
from tests.test_admin_plans import (
    _admin_action_total,
    _assign,
    _create_plan,
    _plan_by_code,
    make_admin,
)


def _hide(client, plan_id: str):
    return client.post(f"/api/v1/admin/plans/{plan_id}/hide")


def _unhide(client, plan_id: str):
    return client.post(f"/api/v1/admin/plans/{plan_id}/unhide")


def _public_plans(client):
    response = client.get("/api/v1/billing/public/plans")
    assert response.status_code == 200, response.text
    return response.json()


def _authed_plans(client):
    response = client.get("/api/v1/billing/plans")
    assert response.status_code == 200, response.text
    return response.json()


def test_hide_plan_with_subscription_keeps_it_active(client, tmp_path):
    """The Siêu Khuyến Mãi case: a plan with a subscription cannot
    be deleted, but hiding it removes it from sale while the
    existing subscription stays active."""
    admin_email = make_admin(client, tmp_path)
    plan = _create_plan(
        client,
        code="sieukm",
        name="Siêu Khuyến Mãi",
        price_monthly_vnd=2000,
        price_yearly_vnd=20000,
    )
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)
    sub = _assign(client, org["id"], plan_code="sieukm")

    response = _hide(client, plan["id"])
    assert response.status_code == 200, response.text
    assert response.json()["is_hidden"] is True
    assert response.json()["code"] == "sieukm"

    # The admin list still shows the hidden plan.
    admin_plans = client.get("/api/v1/admin/plans").json()
    assert next(p for p in admin_plans if p["code"] == "sieukm")["is_hidden"] is True

    # Customer-facing lists no longer offer it.
    assert all(p["code"] != "sieukm" for p in _public_plans(client))
    login(client, owner_email)
    assert all(p["code"] != "sieukm" for p in _authed_plans(client))

    # The existing subscription is still active, with its plan.
    mine = client.get(f"/api/v1/organizations/{org['id']}/billing/subscription").json()
    assert mine["id"] == sub["id"]
    assert mine["status"] == "active"
    assert mine["plan"]["code"] == "sieukm"
    assert mine["plan"]["is_hidden"] is True

    # The delete guard is untouched: still refused (409).
    login(client, admin_email)
    response = client.delete(f"/api/v1/admin/plans/{plan['id']}")
    assert response.status_code == 409, response.text
    assert "subscription" in response.text.lower()

    # The hide is in the admin action log.
    assert _admin_action_total(client, "admin.plan_hidden") == 1
    entry = client.get("/api/v1/admin/activity?action=admin.plan_hidden").json()["items"][0]
    assert entry["actor_email"] == admin_email
    assert entry["detail"]["plan_code"] == "sieukm"


def test_hidden_plan_cannot_be_bought_or_assigned(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    plan = _create_plan(
        client,
        code="sieukm",
        name="Siêu Khuyến Mãi",
        price_monthly_vnd=2000,
        price_yearly_vnd=20000,
    )
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)
    assert _hide(client, plan["id"]).status_code == 200

    # Buying the hidden plan: 422 (before any SePay check — the
    # order is refused even though SePay is not configured here).
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/billing/orders",
        json={"plan_code": "sieukm", "provider": "sepay", "billing_period": "monthly"},
    )
    assert response.status_code == 422, response.text
    assert "hidden" in response.text.lower()

    # Admin assignment of the hidden plan: 422. So is
    # create-organization-with-plan and moving an active
    # subscription onto it.
    login(client, admin_email)
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/subscriptions",
        json={"plan_code": "sieukm", "billing_period": "monthly"},
    )
    assert response.status_code == 422, response.text
    assert "hidden" in response.text.lower()

    target = unique_email("target")
    login_as(client, target)
    # (create-org-with-plan needs the target user's id from the
    # admin users list — fetch it as the admin.)
    login(client, admin_email)
    users = client.get("/api/v1/admin/users").json()["items"]
    target_id = next(u["id"] for u in users if u["email"] == target)
    response = client.post(
        f"/api/v1/admin/users/{target_id}/organizations-with-plan",
        json={"name": "Target Org", "plan_code": "sieukm"},
    )
    assert response.status_code == 422, response.text
    assert "hidden" in response.text.lower()

    # An active subscription cannot be moved onto the hidden plan.
    sub = _assign(client, org["id"], plan_code="starter")
    response = client.patch(
        f"/api/v1/admin/subscriptions/{sub['id']}",
        json={"plan_code": "sieukm"},
    )
    assert response.status_code == 422, response.text
    assert "hidden" in response.text.lower()


def test_unhide_restores_plan_for_sale(client, tmp_path):
    make_admin(client, tmp_path)
    plan = _create_plan(
        client,
        code="sieukm",
        name="Siêu Khuyến Mãi",
        price_monthly_vnd=2000,
        price_yearly_vnd=20000,
    )
    assert _hide(client, plan["id"]).status_code == 200
    assert all(p["code"] != "sieukm" for p in _public_plans(client))

    response = _unhide(client, plan["id"])
    assert response.status_code == 200, response.text
    assert response.json()["is_hidden"] is False
    assert any(p["code"] == "sieukm" for p in _public_plans(client))
    assert _admin_action_total(client, "admin.plan_unhidden") == 1

    # Hiding / unhiding again is idempotent — the second hide in a
    # row writes no duplicate log row (2 hide logs total: the
    # first hide and the re-hide after the unhide).
    assert _hide(client, plan["id"]).status_code == 200
    assert _hide(client, plan["id"]).status_code == 200
    assert _admin_action_total(client, "admin.plan_hidden") == 2


def test_hide_free_plan_refused_and_unknown_plan_404(client, tmp_path):
    make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, make_admin(client, tmp_path, unique_email("admin2")))

    free = _plan_by_code(client, "free")
    response = _hide(client, free["id"])
    assert response.status_code == 409, response.text
    assert "Free" in response.text

    response = _hide(client, str(uuid.uuid4()))
    assert response.status_code == 404, response.text
    response = _unhide(client, str(uuid.uuid4()))
    assert response.status_code == 404, response.text


def test_hide_unhide_require_platform_admin(client, tmp_path):
    # Unauthenticated: 401 (checked before any login).
    assert _hide(client, str(uuid.uuid4())).status_code == 401
    assert _unhide(client, str(uuid.uuid4())).status_code == 401

    make_admin(client, tmp_path)
    plan = _create_plan(
        client,
        code="sieukm",
        name="Siêu Khuyến Mãi",
        price_monthly_vnd=2000,
        price_yearly_vnd=20000,
    )
    plan_id = plan["id"]

    # Normal verified user (not a platform admin): 403.
    login_as(client, unique_email("user"))
    assert _hide(client, plan_id).status_code == 403
    assert _unhide(client, plan_id).status_code == 403

    # Org owner (not a platform admin): 403.
    _client, _org, _owner = authed_org(client)
    assert _hide(client, plan_id).status_code == 403


def test_hidden_seeded_plan_not_quoted_by_public_chat(client, tmp_path):
    """The public chatbot lists only visible plans: hiding
    Starter removes it from the pricing answer and from the
    price of a named plan."""
    make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, make_admin(client, tmp_path, unique_email("admin2")))
    starter = _plan_by_code(client, "starter")
    assert _hide(client, starter["id"]).status_code == 200

    response = client.post(
        "/api/v1/chat/public",
        json={"message": "Các gói giá bao nhiêu?", "language": "vi"},
    )
    assert response.status_code == 200, response.text
    answer = response.json()["answer"]
    assert "Starter" not in answer
    assert "Growth" in answer
    assert "3 gói" in answer

    response = client.post(
        "/api/v1/chat/public",
        json={"message": "Gói Starter giá bao nhiêu?", "language": "vi"},
    )
    assert response.status_code == 200, response.text
    assert "không còn bán" in response.json()["answer"]


def test_hidden_plan_subscription_can_still_be_cancelled(client, tmp_path):
    """Hiding changes nothing for the existing subscriber: the
    subscription stays usable until it ends, and cancelling it
    still works (the org then falls back to Free)."""
    admin_email = make_admin(client, tmp_path)
    plan = _create_plan(
        client,
        code="sieukm",
        name="Siêu Khuyến Mãi",
        price_monthly_vnd=2000,
        price_yearly_vnd=20000,
    )
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)
    sub = _assign(client, org["id"], plan_code="sieukm")
    assert _hide(client, plan["id"]).status_code == 200

    response = client.delete(f"/api/v1/admin/subscriptions/{sub['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    # The cancelled subscription row is kept (history).
    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["plan_code"] == "free"
    cancelled = client.get("/api/v1/admin/subscriptions?status=cancelled").json()
    assert cancelled["total"] == 1
    assert cancelled["items"][0]["plan"]["code"] == "sieukm"
