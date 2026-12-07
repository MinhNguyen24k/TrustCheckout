"""Admin "create organization + assign plan in one call"
(POST /api/v1/admin/users/{user_id}/organizations-with-plan).

For users the admin created by hand, who have never logged in and
therefore own no organization yet — ``assign_subscription`` alone
needs an existing organization id, so it cannot serve them.

Covered here:
- happy path: org created with the user as Owner + Active
  subscription on the requested plan/period (monthly default,
  yearly explicit), written to the admin action log and to the
  org's activity log;
- user not found -> 404; Free plan -> 422; unknown plan -> 404;
  bad period -> 422 — and in every failure case NO orphan org is
  left behind (the org creation is rolled back with the failed
  plan assignment);
- org limit is NOT relaxed for the admin: a user who already owns
  an org on the Free plan (limit 1) gets 403, exactly as
  ``create_organization`` enforces it;
- a non-admin gets 403 from the router-level superadmin guard.
"""

from __future__ import annotations

import sys
import uuid
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from sqlalchemy import create_engine, func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models.identity import User  # noqa: E402
from app.models.reports import ActivityLog  # noqa: E402
from tests.conftest import (  # noqa: E402
    create_org,
    login,
    login_as,
    register_verified,
    unique_email,
)

ZERO_UUID = "00000000-0000-0000-0000-000000000000"


def _db_file(tmp_path) -> str:
    return str(tmp_path / "test.db")


def _set_platform_admin(tmp_path, email: str, value: bool = True) -> None:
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


def _admin_create_user(client, email: str | None = None) -> dict:
    """A user created by hand by the admin: verified, active, and
    owning no organization yet — the case this endpoint is for."""
    email = email or unique_email("customer")
    response = client.post(
        "/api/v1/admin/users",
        json={"name": "Customer", "email": email, "password": "CorrectHorse123"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _err_message(response) -> str:
    """HTTPException details arrive in the standard error envelope
    (``{"error": {"message": ...}}``), not under ``detail``."""
    return response.json()["error"]["message"]


def _create_with_plan(client, user_id: str, **overrides):
    payload = {"name": "Acme Corp", "plan_code": "starter"}
    payload.update(overrides)
    return client.post(f"/api/v1/admin/users/{user_id}/organizations-with-plan", json=payload)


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


def _total_orgs(client) -> int:
    response = client.get("/api/v1/admin/organizations")
    assert response.status_code == 200, response.text
    return response.json()["total"]


def test_create_org_with_plan_happy_path(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    target = _admin_create_user(client)

    response = _create_with_plan(client, target["id"])
    assert response.status_code == 201, response.text
    body = response.json()

    org = body["organization"]
    assert org["name"] == "Acme Corp"
    assert org["slug"].startswith("acme-corp")
    assert org["role"] == "owner"

    sub = body["subscription"]
    assert sub["status"] == "active"
    assert sub["plan"]["code"] == "starter"
    assert sub["billing_period"] == "monthly"
    assert sub["organization_id"] == org["id"]
    start = datetime.fromisoformat(sub["start_at"])
    end = datetime.fromisoformat(sub["end_at"])
    assert 28 <= (end - start).days <= 31

    # Exactly one org exists, and the target user owns it on Starter.
    assert _total_orgs(client) == 1
    detail = client.get(f"/api/v1/admin/users/{target['id']}").json()
    assert len(detail["organizations"]) == 1
    assert detail["organizations"][0]["organization_id"] == org["id"]
    assert detail["organizations"][0]["role"] == "owner"
    assert detail["organizations"][0]["plan_code"] == "starter"
    assert detail["organizations"][0]["subscription_id"] == sub["id"]

    # Logged like assign_subscription: admin action log + org activity.
    assert _admin_action_total(client, "admin.subscription_assigned") == 1
    assert _org_activity_count(tmp_path, org["id"], "subscription.changed") == 1

    # The customer sees the plan in their own billing view.
    login(client, target["email"])
    mine = client.get(f"/api/v1/organizations/{org['id']}/billing/subscription").json()
    assert mine["status"] == "active"
    assert mine["plan"]["code"] == "starter"
    login(client, admin_email)


def test_create_org_with_plan_yearly(client, tmp_path):
    make_admin(client, tmp_path)
    target = _admin_create_user(client)

    response = _create_with_plan(client, target["id"], plan_code="growth", billing_period="yearly")
    assert response.status_code == 201, response.text
    sub = response.json()["subscription"]
    assert sub["plan"]["code"] == "growth"
    assert sub["billing_period"] == "yearly"
    start = datetime.fromisoformat(sub["start_at"])
    end = datetime.fromisoformat(sub["end_at"])
    assert 360 <= (end - start).days <= 366


def test_create_org_with_plan_user_not_found(client, tmp_path):
    make_admin(client, tmp_path)

    response = _create_with_plan(client, ZERO_UUID)
    assert response.status_code == 404, response.text
    assert _total_orgs(client) == 0


def test_create_org_with_plan_free_plan_rejected_and_no_orphan(client, tmp_path):
    make_admin(client, tmp_path)
    target = _admin_create_user(client)

    response = _create_with_plan(client, target["id"], plan_code="free")
    assert response.status_code == 422, response.text
    # The failed plan assignment rolled the org creation back too.
    assert _total_orgs(client) == 0
    assert _admin_action_total(client, "admin.subscription_assigned") == 0


def test_create_org_with_plan_unknown_plan_rejected_and_no_orphan(client, tmp_path):
    make_admin(client, tmp_path)
    target = _admin_create_user(client)

    # Unknown plan: 404, following get_plan / assign_subscription.
    response = _create_with_plan(client, target["id"], plan_code="nope")
    assert response.status_code == 404, response.text
    assert _total_orgs(client) == 0


def test_create_org_with_plan_bad_period_rejected_and_no_orphan(client, tmp_path):
    make_admin(client, tmp_path)
    target = _admin_create_user(client)

    response = _create_with_plan(client, target["id"], billing_period="weekly")
    assert response.status_code == 422, response.text
    assert _total_orgs(client) == 0


def test_create_org_with_plan_org_limit_not_relaxed_for_admin(client, tmp_path):
    # The target user already owns one org on the Free plan, whose
    # max_organizations is 1 — the limit check inside
    # create_organization must still fire (403), exactly as if the
    # user had tried to create the org themselves. The admin does
    # not get to bypass it on the user's behalf.
    owner_email = unique_email("owner")
    login_as(client, owner_email)
    existing = create_org(client, "First Org")
    assert existing["role"] == "owner"

    admin_email = make_admin(client, tmp_path)
    owner_id = next(
        item["id"]
        for item in client.get("/api/v1/admin/users").json()["items"]
        if item["email"] == owner_email
    )
    login(client, admin_email)

    response = _create_with_plan(client, owner_id, name="Second Org")
    assert response.status_code == 403, response.text
    assert "Organization limit reached" in _err_message(response)
    # No second org was created for that user.
    detail = client.get(f"/api/v1/admin/users/{owner_id}").json()
    assert len(detail["organizations"]) == 1
    assert detail["organizations"][0]["organization_id"] == existing["id"]


def test_create_org_with_plan_requires_platform_admin(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    target = _admin_create_user(client)

    # A regular user (not a platform admin) gets 403 before any
    # handler code runs — the router-level require_platform_admin.
    regular_email = unique_email("regular")
    register_verified(client, regular_email)
    login(client, regular_email)

    response = _create_with_plan(client, target["id"])
    assert response.status_code == 403, response.text
    login(client, admin_email)
    # No org was created for the target user.
    assert _total_orgs(client) == 0
