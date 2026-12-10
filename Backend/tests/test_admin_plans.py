"""Platform admin Plans CRUD + subscription management (batch #23).

- Plans: POST /admin/plans (create), DELETE /admin/plans/{id}
  (refused for seeded plans and for any plan with a subscription
  or payment order), PATCH keeps working (now also persists
  ``max_browser_scans_per_month`` and an explicit null sets a
  nullable limit to unlimited).
- Subscriptions: POST /admin/organizations/{id}/subscriptions
  (assign a plan without payment), PATCH /admin/subscriptions/{id}
  (change plan / period / end date), DELETE /admin/subscriptions/{id}
  (cancel immediately).
- Customer detail: GET /admin/users/{id}/customer-detail —
  read-only, what the customer did and the results.
"""

from __future__ import annotations

import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pytest  # noqa: E402
from sqlalchemy import create_engine, func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models.billing import (  # noqa: E402
    BillingPeriod,
    PaymentOrder,
    PaymentProvider,
    PaymentStatus,
)
from app.models.reports import ActivityLog  # noqa: E402
from tests.conftest import (  # noqa: E402
    authed_org,
    buy_plan,
    create_website,
    login,
    login_as,
    register_verified,
    unique_email,
)

ZERO_UUID = "00000000-0000-0000-0000-000000000000"


def _db_file(tmp_path) -> str:
    return str(tmp_path / "test.db")


def _set_platform_admin(tmp_path, email: str, value: bool = True) -> None:
    from app.models.identity import User

    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        user = session.execute(select(User).where(User.email == email)).scalar_one()
        user.is_platform_admin = value
        session.commit()
    engine.dispose()


def make_admin(client, tmp_path, email: str | None = None) -> str:
    """Register + verify + login a user, then make them a platform
    admin. Returns the email."""
    email = email or unique_email("admin")
    login_as(client, email)
    _set_platform_admin(tmp_path, email, True)
    return email


def _admin_user_id(client, email: str) -> str:
    response = client.get("/api/v1/admin/users")
    assert response.status_code == 200, response.text
    user = next(item for item in response.json()["items"] if item["email"] == email)
    return user["id"]


def _request(client, method: str, path: str, **kwargs):
    if method in ("DELETE", "GET"):
        kwargs.pop("json", None)  # TestClient.delete/get take no json body
    return getattr(client, method.lower())(path, **kwargs)


def _plan_body(**overrides) -> dict:
    body = {
        "code": "custom",
        "name": "Custom",
        "price_monthly_vnd": 199_000,
        "price_yearly_vnd": 1_990_000,
        "max_organizations": 2,
        "max_browser_scans_per_month": 25,
        "description": "A custom plan created by the platform admin.",
        "features": ["Dark-pattern detection", "Reports"],
    }
    body.update(overrides)
    return body


def _create_plan(client, **overrides) -> dict:
    response = client.post("/api/v1/admin/plans", json=_plan_body(**overrides))
    assert response.status_code == 201, response.text
    return response.json()


def _plan_by_code(client, code: str) -> dict:
    response = client.get("/api/v1/admin/plans")
    assert response.status_code == 200, response.text
    return next(p for p in response.json() if p["code"] == code)


def _assign(client, org_id: str, plan_code: str = "starter", **overrides) -> dict:
    payload = {"plan_code": plan_code, "billing_period": "monthly"}
    payload.update(overrides)
    response = client.post(f"/api/v1/admin/organizations/{org_id}/subscriptions", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _admin_action_total(client, action: str) -> int:
    response = client.get(f"/api/v1/admin/activity?action={action}")
    assert response.status_code == 200, response.text
    return response.json()["total"]


def _org_activity_count(tmp_path, org_id: str, action: str) -> int:
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        count = session.execute(
            select(func.count())
            .select_from(ActivityLog)
            .where(
                ActivityLog.organization_id == uuid.UUID(org_id),
                ActivityLog.action == action,
            )
        ).scalar_one()
    engine.dispose()
    return int(count)


def _seed_order_for_plan(tmp_path, org_id: str, plan_id: str) -> None:
    """A paid order referencing the given plan (the API has no way
    to buy a custom plan — only seeded plans are sold)."""
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        session.add(
            PaymentOrder(
                organization_id=uuid.UUID(org_id),
                plan_id=uuid.UUID(plan_id),
                txn_ref="TC" + uuid.uuid4().hex[:12].upper(),
                amount_vnd=199000,
                billing_period=BillingPeriod.MONTHLY,
                provider=PaymentProvider.SEPAY,
                status=PaymentStatus.PAID,
                order_info="test",
                payment_url="https://example.com/pay",
                return_url="https://example.com/return",
            )
        )
        session.commit()
    engine.dispose()


# ---------------------------------------------------------------------------
# Permission gates for the new endpoints
# ---------------------------------------------------------------------------

NEW_ADMIN_ENDPOINTS = [
    ("POST", "/api/v1/admin/plans"),
    ("DELETE", f"/api/v1/admin/plans/{ZERO_UUID}"),
    ("POST", f"/api/v1/admin/organizations/{ZERO_UUID}/subscriptions"),
    ("PATCH", f"/api/v1/admin/subscriptions/{ZERO_UUID}"),
    ("DELETE", f"/api/v1/admin/subscriptions/{ZERO_UUID}"),
    ("GET", f"/api/v1/admin/users/{ZERO_UUID}/customer-detail"),
]


def test_admin_plans_new_endpoints_require_login(client):
    for method, path in NEW_ADMIN_ENDPOINTS:
        response = _request(client, method, path, json={})
        assert response.status_code == 401, (method, path, response.text)


@pytest.mark.parametrize("method,path", NEW_ADMIN_ENDPOINTS)
def test_admin_plans_new_endpoints_forbidden_for_normal_user(client, tmp_path, method, path):
    login_as(client, unique_email("user"))
    response = _request(client, method, path, json={})
    assert response.status_code == 403, (method, path, response.text)


@pytest.mark.parametrize("method,path", NEW_ADMIN_ENDPOINTS)
def test_admin_plans_new_endpoints_forbidden_for_org_owner(client, tmp_path, method, path):
    _client, _org, _email = authed_org(client)
    response = _request(client, method, path, json={})
    assert response.status_code == 403, (method, path, response.text)


# ---------------------------------------------------------------------------
# Plans CRUD
# ---------------------------------------------------------------------------


def test_admin_create_plan(client, tmp_path):
    admin_email = make_admin(client, tmp_path)

    response = client.post("/api/v1/admin/plans", json=_plan_body())
    assert response.status_code == 201, response.text
    plan = response.json()
    assert plan["code"] == "custom"
    assert plan["name"] == "Custom"
    assert plan["price_monthly_vnd"] == 199_000
    assert plan["price_yearly_vnd"] == 1_990_000
    # Batch 26.28: created without website/audit limit fields.
    assert "max_websites" not in plan
    assert "max_audits_per_month" not in plan
    assert plan["max_organizations"] == 2
    assert plan["max_browser_scans_per_month"] == 25
    assert plan["description"].startswith("A custom plan")
    assert plan["features"] == ["Dark-pattern detection", "Reports"]
    # Admin-created plans are not sample plans.
    assert plan["is_sample"] is False

    # The new plan shows up in the list (5 plans now).
    plans = client.get("/api/v1/admin/plans").json()
    assert len(plans) == 5
    assert next(p for p in plans if p["code"] == "custom")["id"] == plan["id"]

    # The creation is in the admin action log.
    assert _admin_action_total(client, "admin.plan_created") == 1
    entry = client.get("/api/v1/admin/activity?action=admin.plan_created").json()["items"][0]
    assert entry["actor_email"] == admin_email
    assert entry["detail"]["plan_code"] == "custom"


def test_admin_create_plan_validation(client, tmp_path):
    make_admin(client, tmp_path)
    _create_plan(client)

    # Duplicate code: 409.
    response = client.post("/api/v1/admin/plans", json=_plan_body())
    assert response.status_code == 409, response.text
    # Bad code (uppercase / spaces): 422.
    response = client.post("/api/v1/admin/plans", json=_plan_body(code="Bad Code!"))
    assert response.status_code == 422, response.text
    # Negative price / limits: 422.
    response = client.post("/api/v1/admin/plans", json=_plan_body(code="neg", price_monthly_vnd=-1))
    assert response.status_code == 422, response.text
    response = client.post(
        "/api/v1/admin/plans",
        json=_plan_body(code="neg2", max_browser_scans_per_month=-5),
    )
    assert response.status_code == 422, response.text


def test_admin_delete_plan_unused_custom(client, tmp_path):
    make_admin(client, tmp_path)
    plan = _create_plan(client)

    response = client.delete(f"/api/v1/admin/plans/{plan['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["code"] == "custom"

    plans = client.get("/api/v1/admin/plans").json()
    assert len(plans) == 4
    assert all(p["code"] != "custom" for p in plans)
    assert _admin_action_total(client, "admin.plan_deleted") == 1


def test_admin_delete_plan_seeded_refused(client, tmp_path):
    make_admin(client, tmp_path)
    # buy_plan commits the seeded plan rows (see test_admin.py).
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, make_admin(client, tmp_path, unique_email("admin2")))

    for code in ("free", "starter", "growth", "enterprise"):
        plan = _plan_by_code(client, code)
        response = client.delete(f"/api/v1/admin/plans/{plan['id']}")
        assert response.status_code == 409, (code, response.text)
        assert "seeded" in response.text.lower()

    # Unknown plan: 404.
    response = client.delete(f"/api/v1/admin/plans/{uuid.uuid4()}")
    assert response.status_code == 404, response.text


def test_admin_delete_plan_in_use_refused(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    plan = _create_plan(client)
    _client, org, _owner = authed_org(client)
    login(client, admin_email)

    # A subscription referencing the plan blocks the delete.
    _assign(client, org["id"], plan_code="custom")
    login(client, admin_email)
    response = client.delete(f"/api/v1/admin/plans/{plan['id']}")
    assert response.status_code == 409, response.text
    assert "subscription" in response.text.lower()

    # A payment order referencing the plan blocks it too — tested
    # on a second plan with an order but no subscription, because
    # the cancelled subscription row above still references the
    # first plan (any subscription row blocks, by design).
    plan2 = _create_plan(client, code="custom2", name="Custom 2")
    _seed_order_for_plan(tmp_path, org["id"], plan2["id"])
    response = client.delete(f"/api/v1/admin/plans/{plan2['id']}")
    assert response.status_code == 409, response.text
    assert "payment order" in response.text.lower()


def test_admin_update_plan_browser_scans_and_null_limits(client, tmp_path):
    make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, make_admin(client, tmp_path, unique_email("admin2")))
    starter = _plan_by_code(client, "starter")

    # Browser-scan quota is editable and persisted.
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"max_browser_scans_per_month": 42},
    )
    assert response.status_code == 200, response.text
    assert response.json()["max_browser_scans_per_month"] == 42

    # An explicit null sets a nullable limit to unlimited.
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"max_browser_scans_per_month": None, "max_organizations": None},
    )
    assert response.status_code == 200, response.text
    assert response.json()["max_browser_scans_per_month"] is None
    assert response.json()["max_organizations"] is None

    # A null for a non-nullable field is ignored, not an error.
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"price_monthly_vnd": None},
    )
    assert response.status_code == 200, response.text
    assert response.json()["price_monthly_vnd"] == 299_000


# ---------------------------------------------------------------------------
# Subscription management
# ---------------------------------------------------------------------------


def test_admin_assign_subscription(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)

    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/subscriptions",
        json={"plan_code": "starter", "billing_period": "monthly"},
    )
    assert response.status_code == 201, response.text
    sub = response.json()
    assert sub["status"] == "active"
    assert sub["plan"]["code"] == "starter"
    assert sub["billing_period"] == "monthly"
    assert sub["start_at"] is not None
    assert sub["end_at"] is not None
    start = datetime.fromisoformat(sub["start_at"])
    end = datetime.fromisoformat(sub["end_at"])
    assert 28 <= (end - start).days <= 31

    # The org is on Starter now.
    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["plan_code"] == "starter"
    assert detail["subscription_status"] == "active"
    assert detail["subscription_id"] == sub["id"]
    assert detail["subscription_billing_period"] == "monthly"

    # Logged in the admin action log and in the org's activity log.
    assert _admin_action_total(client, "admin.subscription_assigned") == 1
    assert _org_activity_count(tmp_path, org["id"], "subscription.changed") == 1

    # The customer sees the plan in their own billing view.
    login(client, owner_email)
    mine = client.get(f"/api/v1/organizations/{org['id']}/billing/subscription").json()
    assert mine["status"] == "active"
    assert mine["plan"]["code"] == "starter"


def test_admin_assign_subscription_replaces_active(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    login(client, admin_email)

    first = _assign(client, org["id"], "starter")
    second = _assign(client, org["id"], "growth", billing_period="yearly")
    assert second["plan"]["code"] == "growth"
    assert second["billing_period"] == "yearly"
    assert second["id"] != first["id"]

    active = client.get("/api/v1/admin/subscriptions?status=active").json()
    assert active["total"] == 1
    assert active["items"][0]["id"] == second["id"]
    superseded = client.get("/api/v1/admin/subscriptions?status=superseded").json()
    assert superseded["total"] == 1
    assert superseded["items"][0]["id"] == first["id"]


def test_admin_assign_subscription_validation(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    login(client, admin_email)

    # Free cannot be assigned — it is the implicit default.
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/subscriptions",
        json={"plan_code": "free"},
    )
    assert response.status_code == 422, response.text
    # Unknown plan: 404. Unknown org: 404.
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/subscriptions",
        json={"plan_code": "nope"},
    )
    assert response.status_code == 404, response.text
    response = client.post(
        f"/api/v1/admin/organizations/{uuid.uuid4()}/subscriptions",
        json={"plan_code": "starter"},
    )
    assert response.status_code == 404, response.text
    # An end date in the past: 422.
    past = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/subscriptions",
        json={"plan_code": "starter", "end_at": past},
    )
    assert response.status_code == 422, response.text
    # Bad billing period: 422.
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/subscriptions",
        json={"plan_code": "starter", "billing_period": "weekly"},
    )
    assert response.status_code == 422, response.text


def test_admin_update_subscription(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    login(client, admin_email)
    sub = _assign(client, org["id"], "starter")

    # Change the plan and the end date.
    new_end = (datetime.now(UTC) + timedelta(days=90)).isoformat()
    response = client.patch(
        f"/api/v1/admin/subscriptions/{sub['id']}",
        json={"plan_code": "growth", "end_at": new_end},
    )
    assert response.status_code == 200, response.text
    assert response.json()["plan"]["code"] == "growth"
    # SQLite stores datetimes without the timezone, so the response
    # echoes a naive ISO string — compare parsed values, not text.
    resp_end = datetime.fromisoformat(response.json()["end_at"]).replace(tzinfo=UTC)
    assert resp_end == datetime.fromisoformat(new_end)
    assert response.json()["status"] == "active"

    # The org follows the new plan immediately (no payment).
    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["plan_code"] == "growth"
    assert _admin_action_total(client, "admin.subscription_updated") == 1
    assert _org_activity_count(tmp_path, org["id"], "subscription.changed") == 2

    # Unknown plan: 404. Unknown subscription: 404.
    response = client.patch(f"/api/v1/admin/subscriptions/{sub['id']}", json={"plan_code": "nope"})
    assert response.status_code == 404, response.text
    response = client.patch(
        f"/api/v1/admin/subscriptions/{uuid.uuid4()}", json={"plan_code": "growth"}
    )
    assert response.status_code == 404, response.text

    # A cancelled subscription cannot be edited (409).
    response = client.delete(f"/api/v1/admin/subscriptions/{sub['id']}")
    assert response.status_code == 200, response.text
    response = client.patch(
        f"/api/v1/admin/subscriptions/{sub['id']}", json={"plan_code": "starter"}
    )
    assert response.status_code == 409, response.text


def test_admin_cancel_subscription(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)
    sub = _assign(client, org["id"], "starter")

    response = client.delete(f"/api/v1/admin/subscriptions/{sub['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    # The org falls back to the implicit Free plan; the row is kept.
    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["plan_code"] == "free"
    assert detail["subscription_status"] is None
    cancelled = client.get("/api/v1/admin/subscriptions?status=cancelled").json()
    assert cancelled["total"] == 1
    assert _admin_action_total(client, "admin.subscription_cancelled") == 1
    assert _org_activity_count(tmp_path, org["id"], "subscription.changed") == 2

    # Cancelling again: 409. Unknown subscription: 404.
    response = client.delete(f"/api/v1/admin/subscriptions/{sub['id']}")
    assert response.status_code == 409, response.text
    response = client.delete(f"/api/v1/admin/subscriptions/{uuid.uuid4()}")
    assert response.status_code == 404, response.text


# ---------------------------------------------------------------------------
# Customer detail + plan/subscription fields on existing endpoints
# ---------------------------------------------------------------------------


def test_admin_customer_detail(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    create_website(client, org["id"])
    buy_plan(client, org["id"], "starter")
    login(client, admin_email)
    owner_id = _admin_user_id(client, owner_email)

    response = client.get(f"/api/v1/admin/users/{owner_id}/customer-detail")
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["email"] == owner_email
    assert len(detail["organizations"]) == 1
    entry = detail["organizations"][0]
    assert entry["organization_id"] == org["id"]
    assert entry["plan_code"] == "starter"
    assert entry["subscription_status"] == "active"

    activity = entry["activity"]
    assert activity["websites"]["count"] == 1
    assert activity["websites"]["items"][0]["url"] == "https://shop.example.com"
    assert activity["audits"]["count"] == 0
    assert activity["audits"]["latest"] == []
    assert activity["findings"]["total"] == 0
    assert activity["findings"]["latest"] == []
    assert activity["journey"]["sessions"] == 0
    assert activity["process_mining"]["traces"] == 0
    assert activity["risk_assessments"]["count"] == 0
    assert activity["latest_trs"] is None
    assert activity["recommendations"]["count"] == 0
    assert activity["recommendations"]["latest"] == []
    assert activity["reports"]["count"] == 0
    assert activity["reports"]["latest"] == []

    # Unknown user: 404.
    response = client.get(f"/api/v1/admin/users/{uuid.uuid4()}/customer-detail")
    assert response.status_code == 404, response.text


def test_admin_customer_detail_user_without_orgs(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    lonely = unique_email("lonely")
    register_verified(client, lonely)
    login(client, admin_email)
    lonely_id = _admin_user_id(client, lonely)

    response = client.get(f"/api/v1/admin/users/{lonely_id}/customer-detail")
    assert response.status_code == 200, response.text
    assert response.json()["organizations"] == []


def test_admin_user_and_org_detail_include_subscription(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)
    sub = _assign(client, org["id"], "growth", billing_period="yearly")
    owner_id = _admin_user_id(client, owner_email)

    user_detail = client.get(f"/api/v1/admin/users/{owner_id}").json()
    org_entry = user_detail["organizations"][0]
    assert org_entry["subscription_id"] == sub["id"]
    assert org_entry["subscription_billing_period"] == "yearly"

    orgs = client.get("/api/v1/admin/organizations").json()["items"]
    assert orgs[0]["subscription_id"] == sub["id"]
    assert orgs[0]["subscription_billing_period"] == "yearly"


def test_featured_plan_single_and_admin_chosen(client, tmp_path):
    """Batch 26.29: Growth featured by default; admin moves the flag
    and exactly one plan stays featured; public plans expose it."""
    make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, make_admin(client, tmp_path, unique_email("admin2")))
    plans = client.get("/api/v1/admin/plans").json()
    featured = [p["code"] for p in plans if p["is_featured"]]
    assert featured == ["growth"]
    starter = next(p for p in plans if p["code"] == "starter")
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}", json={"is_featured": True}
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_featured"] is True
    plans = client.get("/api/v1/admin/plans").json()
    assert [p["code"] for p in plans if p["is_featured"]] == ["starter"]
    public = client.get("/api/v1/billing/plans").json()
    assert [p["code"] for p in public if p["is_featured"]] == ["starter"]


def test_process_mining_premium_defaults_and_admin_editable(client, tmp_path):
    """Batch 26.45: seeded premium switch is off for Free and on
    for the paid plans, public plans expose it, and the admin can
    flip a plan's switch. It gates only the new premium features."""
    make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, make_admin(client, tmp_path, unique_email("admin2")))
    plans = client.get("/api/v1/admin/plans").json()
    enabled = {p["code"]: p["process_mining_premium_enabled"] for p in plans}
    assert enabled == {
        "free": False,
        "starter": True,
        "growth": True,
        "enterprise": True,
    }
    public = client.get("/api/v1/billing/plans").json()
    assert {p["code"]: p["process_mining_premium_enabled"] for p in public} == enabled

    starter = next(p for p in plans if p["code"] == "starter")
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"process_mining_premium_enabled": False},
    )
    assert response.status_code == 200, response.text
    assert response.json()["process_mining_premium_enabled"] is False
    free = next(p for p in plans if p["code"] == "free")
    response = client.patch(
        f"/api/v1/admin/plans/{free['id']}",
        json={"process_mining_premium_enabled": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["process_mining_premium_enabled"] is True
