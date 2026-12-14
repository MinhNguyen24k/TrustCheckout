"""Platform admin panel tests — /api/v1/admin (RBAC, merged app).

The platform superadmin is a SEPARATE concept from the
per-organization roles: an org Owner (or org Admin) is NOT a
platform admin and gets 403 on every admin endpoint. The tests
check both directions for every endpoint.
"""

from __future__ import annotations

import asyncio
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import pytest  # noqa: E402
from promote_admin import PromoteError, promote_admin  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models.billing import (  # noqa: E402
    BillingPeriod,
    PaymentOrder,
    PaymentProvider,
    PaymentStatus,
    Plan,
    Subscription,
    SubscriptionStatus,
)
from app.models.findings import DetectionRun, DetectionRunStatus  # noqa: E402
from app.models.identity import Organization, User  # noqa: E402
from app.models.website import Website  # noqa: E402
from tests.conftest import (  # noqa: E402
    authed_org,
    buy_plan,
    create_website,
    login,
    login_as,
    register,
    register_verified,
    unique_email,
    verify,
)

ADMIN_ENDPOINTS = [
    "/api/v1/admin/overview",
    "/api/v1/admin/users",
    "/api/v1/admin/organizations",
    "/api/v1/admin/subscriptions",
    "/api/v1/admin/payment-orders",
    "/api/v1/admin/plans",
    "/api/v1/admin/health",
    "/api/v1/admin/activity",
]


def _db_file(tmp_path) -> str:
    return str(tmp_path / "test.db")


def _set_platform_admin(tmp_path, email: str, value: bool = True) -> None:
    """Flip the flag directly in the test database (the API has no
    way to grant it — only the promote script does)."""
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        user = session.execute(select(User).where(User.email == email)).scalar_one()
        user.is_platform_admin = value
        session.commit()
    engine.dispose()


def _is_platform_admin(tmp_path, email: str) -> bool:
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        user = session.execute(select(User).where(User.email == email)).scalar_one()
        value = bool(user.is_platform_admin)
    engine.dispose()
    return value


def make_admin(client, tmp_path, email: str | None = None) -> str:
    """Register + verify + login a user, then make them a platform
    admin. Returns the email."""
    email = email or unique_email("admin")
    login_as(client, email)
    _set_platform_admin(tmp_path, email, True)
    return email


def test_admin_requires_login(client):
    for path in ADMIN_ENDPOINTS:
        response = client.get(path)
        assert response.status_code == 401, (path, response.text)


@pytest.mark.parametrize("path", ADMIN_ENDPOINTS)
def test_admin_forbidden_for_normal_user(client, tmp_path, path):
    login_as(client, unique_email("user"))
    response = client.get(path)
    assert response.status_code == 403, (path, response.text)


@pytest.mark.parametrize("path", ADMIN_ENDPOINTS)
def test_admin_forbidden_for_org_owner(client, tmp_path, path):
    _client, _org, _email = authed_org(client)
    response = client.get(path)
    assert response.status_code == 403, (path, response.text)


def test_admin_forbidden_for_org_admin_role(client, tmp_path):
    """An org Admin (per-org role) is NOT a platform admin."""
    _client, org, owner_email = authed_org(client)
    member_email = unique_email("member")
    register_verified(client, member_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": member_email, "role": "admin"},
    )
    assert response.status_code == 201, response.text
    login(client, member_email)
    response = client.get("/api/v1/admin/overview")
    assert response.status_code == 403, response.text


def test_admin_overview_counts(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    create_website(client, org["id"])
    buy_plan(client, org["id"], "starter")
    login(client, admin_email)  # back to the admin session
    response = client.get("/api/v1/admin/overview")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["users"] == 2
    assert body["verified_users"] == 2
    assert body["platform_admins"] == 1
    assert body["organizations"] == 1
    assert body["websites"] == 1
    assert body["active_subscriptions_by_plan"] == {"starter": 1}
    assert body["payment_orders_by_status"] == {"paid": 1}
    assert body["audit_jobs"] == 0
    assert body["findings"] == 0


def test_admin_users_list_and_detail(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    # authed_org logged in as the owner; log back in as the admin.
    login(client, admin_email)
    response = client.get("/api/v1/admin/users")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 2
    emails = {item["email"] for item in body["items"]}
    assert {admin_email, owner_email} == emails
    owner = next(item for item in body["items"] if item["email"] == owner_email)
    assert owner["is_platform_admin"] is False

    response = client.get(f"/api/v1/admin/users/{owner['id']}")
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["email"] == owner_email
    assert len(detail["organizations"]) == 1
    assert detail["organizations"][0]["role"] == "owner"
    assert detail["organizations"][0]["organization_id"] == org["id"]

    response = client.get(f"/api/v1/admin/users/{uuid.uuid4()}")
    assert response.status_code == 404, response.text


def test_admin_organizations_list_and_detail(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    create_website(client, org["id"])
    buy_plan(client, org["id"], "starter")
    login(client, admin_email)

    response = client.get("/api/v1/admin/organizations")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["total"] == 1
    summary = body["items"][0]
    assert summary["name"] == org["name"]
    assert summary["members"] == 1
    assert summary["websites"] == 1
    assert summary["plan_code"] == "starter"
    assert summary["subscription_status"] == "active"

    response = client.get(f"/api/v1/admin/organizations/{org['id']}")
    assert response.status_code == 200, response.text
    detail = response.json()
    assert detail["member_list"][0]["email"] == owner_email
    assert detail["member_list"][0]["role"] == "owner"
    assert len(detail["website_list"]) == 1
    assert detail["entitlements"]["websites_used"] == 1
    # Batch 26.28: 1 website per org even on Starter; usage shows
    # browser scans instead of the removed audit quota.
    assert detail["entitlements"]["websites_limit"] == 1
    assert detail["entitlements"]["browser_scans_limit"] == 20
    assert "audits_limit" not in detail["entitlements"]

    response = client.get(f"/api/v1/admin/organizations/{uuid.uuid4()}")
    assert response.status_code == 404, response.text


def test_admin_subscriptions_and_orders_filters(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, admin_email)

    response = client.get("/api/v1/admin/subscriptions?status=active")
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    response = client.get("/api/v1/admin/subscriptions?status=cancelled")
    assert response.json()["total"] == 0
    response = client.get("/api/v1/admin/subscriptions?plan_code=growth")
    assert response.json()["total"] == 0
    response = client.get("/api/v1/admin/subscriptions?plan_code=starter")
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["organization_name"] == org["name"]

    response = client.get("/api/v1/admin/payment-orders?status=paid")
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 1
    assert response.json()["items"][0]["provider"] == "sepay"
    response = client.get("/api/v1/admin/payment-orders?status=pending")
    assert response.json()["total"] == 0
    response = client.get("/api/v1/admin/payment-orders?provider=sepay")
    assert response.json()["total"] == 1


def test_admin_plans_list_and_update(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    buy_plan(client, org["id"], "starter")
    subscription_before = client.get(
        f"/api/v1/organizations/{org['id']}/billing/subscription"
    ).json()
    login(client, admin_email)

    response = client.get("/api/v1/admin/plans")
    assert response.status_code == 200, response.text
    plans = response.json()
    assert len(plans) == 4
    starter = next(p for p in plans if p["code"] == "starter")
    assert starter["price_monthly_vnd"] == 299_000

    # Validation: negative price is a 422.
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"price_monthly_vnd": -1},
    )
    assert response.status_code == 422, response.text
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"max_browser_scans_per_month": -5},
    )
    assert response.status_code == 422, response.text
    response = client.patch(
        f"/api/v1/admin/plans/{uuid.uuid4()}",
        json={"price_monthly_vnd": 1},
    )
    assert response.status_code == 404, response.text

    # Valid update: only the plan row changes.
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"price_monthly_vnd": 349_000, "max_organizations": 5},
    )
    assert response.status_code == 200, response.text
    assert response.json()["price_monthly_vnd"] == 349_000
    assert response.json()["max_organizations"] == 5
    # Batch 26.28: website/audit limits are not plan fields anymore.
    assert "max_websites" not in response.json()
    assert "max_audits_per_month" not in response.json()

    # The existing subscription is untouched (same status + period).
    login(client, owner_email)
    subscription_after = client.get(
        f"/api/v1/organizations/{org['id']}/billing/subscription"
    ).json()
    assert subscription_after["status"] == subscription_before["status"]
    assert subscription_after["start_at"] == subscription_before["start_at"]
    assert subscription_after["end_at"] == subscription_before["end_at"]

    # The change is in the admin action log, with the actor.
    login(client, admin_email)
    response = client.get("/api/v1/admin/activity?action=admin.plan_updated")
    assert response.status_code == 200, response.text
    entries = response.json()["items"]
    assert len(entries) == 1
    assert entries[0]["actor_email"] == admin_email
    assert entries[0]["entity_type"] == "plan"
    assert entries[0]["entity_label"] == "Starter"
    assert entries[0]["detail"]["changes"]["price_monthly_vnd"]["to"] == 349_000


def test_admin_activity_entity_labels(client, tmp_path):
    """The action log shows target names, not raw ids: a user target
    shows the name + email, and the recorded detail still names the
    target after the row is deleted."""
    make_admin(client, tmp_path)
    target_email = unique_email("target")
    response = client.post(
        "/api/v1/admin/users",
        json={"name": "Test User", "email": target_email, "password": "CorrectHorse123"},
    )
    assert response.status_code == 201, response.text
    target_id = response.json()["id"]

    # Grant platform admin: the entry names the target user.
    response = client.patch(
        f"/api/v1/admin/users/{target_id}/platform-admin",
        json={"is_platform_admin": True},
    )
    assert response.status_code == 200, response.text

    response = client.get("/api/v1/admin/activity?action=admin.platform_admin_granted")
    assert response.status_code == 200, response.text
    entries = response.json()["items"]
    assert len(entries) == 1
    assert entries[0]["entity_type"] == "user"
    assert entries[0]["entity_label"] == "Test User"
    assert entries[0]["entity_sublabel"] == target_email

    # The create entry names the user from its recorded detail.
    response = client.get("/api/v1/admin/activity?action=admin.user_created")
    assert response.status_code == 200, response.text
    entries = response.json()["items"]
    assert len(entries) == 1
    assert entries[0]["entity_label"] == "Test User"
    assert entries[0]["entity_sublabel"] == target_email

    # Delete the user: the row is gone, but the log still names the
    # target — the grant entry falls back to the email recorded in
    # its detail, and the create entry keeps the recorded name.
    response = client.delete(f"/api/v1/admin/users/{target_id}")
    assert response.status_code == 200, response.text
    response = client.get("/api/v1/admin/activity?action=admin.platform_admin_granted")
    entries = response.json()["items"]
    assert len(entries) == 1
    assert entries[0]["entity_label"] == target_email
    assert entries[0]["entity_sublabel"] is None
    response = client.get("/api/v1/admin/activity?action=admin.user_created")
    entries = response.json()["items"]
    assert len(entries) == 1
    assert entries[0]["entity_label"] == "Test User"
    assert entries[0]["entity_sublabel"] == target_email


def test_admin_health(client, tmp_path, monkeypatch):
    """Batch 26.73: operational facts only — no duplicate product
    counts, API line present, checked_at from the backend, and a
    disabled audit queue never degrades the whole system."""
    import app.api.v1.health as health_module

    async def disabled_redis(settings):
        return "disabled", ""

    monkeypatch.setattr(health_module, "check_redis", disabled_redis)
    make_admin(client, tmp_path)
    response = client.get("/api/v1/admin/health")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "ok"
    assert body["api"]["status"] == "ok"
    assert body["database"] == {"status": "ok", "detail": ""}
    assert body["redis"] == {"status": "disabled", "detail": ""}
    assert "alembic_head" in body
    assert "counts" not in body
    checked_at = datetime.fromisoformat(body["checked_at"])
    assert checked_at.tzinfo is not None
    assert abs((datetime.now(UTC) - checked_at).total_seconds()) < 60


def test_admin_health_configured_redis_down_is_degraded(client, tmp_path, monkeypatch):
    import app.api.v1.health as health_module

    async def down_redis(settings):
        return "down", "ConnectionError: Error 111 connecting to localhost:6379"

    monkeypatch.setattr(health_module, "check_redis", down_redis)
    make_admin(client, tmp_path)
    body = client.get("/api/v1/admin/health").json()
    assert body["status"] == "degraded"
    assert body["database"]["status"] == "ok"
    assert body["redis"]["status"] == "down"
    assert "ConnectionError" in body["redis"]["detail"]


def test_admin_overview_counts_completed_dark_pattern_scans(client, tmp_path):
    """Batch 26.73: completed DetectionRuns of EVERY source count;
    running/failed runs never do. audit_jobs stays in the API."""
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        assert session.get(Organization, uuid.UUID(org["id"])) is not None
        assert session.get(Website, uuid.UUID(website["id"])) is not None
        for source, status in (
            ("browser", DetectionRunStatus.COMPLETED),
            ("browser", DetectionRunStatus.COMPLETED),
            ("tracking", DetectionRunStatus.COMPLETED),
            ("audit", DetectionRunStatus.COMPLETED),
            ("browser", DetectionRunStatus.RUNNING),
            ("tracking", DetectionRunStatus.FAILED),
        ):
            session.add(
                DetectionRun(
                    organization_id=uuid.UUID(org["id"]),
                    website_id=uuid.UUID(website["id"]),
                    source=source,
                    rules_version="7.0",
                    status=status,
                )
            )
        session.commit()
    engine.dispose()
    make_admin(client, tmp_path)
    body = client.get("/api/v1/admin/overview").json()
    assert body["completed_dark_pattern_scans"] == 4
    assert body["audit_jobs"] == 0


def test_admin_me_flag(client, tmp_path):
    """GET /auth/me exposes is_platform_admin for the frontend nav."""
    make_admin(client, tmp_path)
    response = client.get("/api/v1/auth/me")
    assert response.status_code == 200, response.text
    assert response.json()["is_platform_admin"] is True
    login_as(client, unique_email("plain"))
    response = client.get("/api/v1/auth/me")
    assert response.json()["is_platform_admin"] is False


# ---------------------------------------------------------------------------
# promote_admin.py
# ---------------------------------------------------------------------------


def test_promote_script(client, tmp_path):
    db_url = f"sqlite+aiosqlite:///{_db_file(tmp_path)}"
    # Unverified users cannot be promoted.
    unverified = unique_email("unverified")
    register(client, unverified)
    with pytest.raises(PromoteError) as exc:
        asyncio.run(promote_admin(db_url, unverified))
    assert exc.value.exit_code == 2
    assert "not verified" in str(exc.value)
    assert _is_platform_admin(tmp_path, unverified) is False

    # Unknown email: exit 1.
    with pytest.raises(PromoteError) as exc:
        asyncio.run(promote_admin(db_url, unique_email("ghost")))
    assert exc.value.exit_code == 1

    # Verified user: promote, then a second run is idempotent.
    fresh = unique_email("promote")
    body = register(client, fresh)
    verify(client, body["dev_verification_url"])
    message = asyncio.run(promote_admin(db_url, fresh))
    assert "Promoted" in message
    assert _is_platform_admin(tmp_path, fresh) is True
    message = asyncio.run(promote_admin(db_url, fresh))
    assert "already a platform admin" in message


# ---------------------------------------------------------------------------
# User management (2026-12-05, two-tier RBAC)
# ---------------------------------------------------------------------------

NEW_USER_ENDPOINTS = [
    ("POST", "/api/v1/admin/users"),
    ("PATCH", "/api/v1/admin/users/00000000-0000-0000-0000-000000000000"),
    ("DELETE", "/api/v1/admin/users/00000000-0000-0000-0000-000000000000"),
    ("PATCH", "/api/v1/admin/users/00000000-0000-0000-0000-000000000000/lock"),
    (
        "PATCH",
        "/api/v1/admin/users/00000000-0000-0000-0000-000000000000/platform-admin",
    ),
]


def _admin_user_id(client, email: str) -> str:
    response = client.get("/api/v1/admin/users")
    assert response.status_code == 200, response.text
    user = next(item for item in response.json()["items"] if item["email"] == email)
    return user["id"]


def _request(client, method: str, path: str, **kwargs):
    if method == "DELETE":
        kwargs.pop("json", None)  # TestClient.delete takes no json body
    return getattr(client, method.lower())(path, **kwargs)


def test_admin_new_endpoints_require_login(client):
    for method, path in NEW_USER_ENDPOINTS:
        response = _request(client, method, path, json={})
        assert response.status_code == 401, (method, path, response.text)


@pytest.mark.parametrize("method,path", NEW_USER_ENDPOINTS)
def test_admin_new_endpoints_forbidden_for_normal_user(client, tmp_path, method, path):
    login_as(client, unique_email("user"))
    response = _request(client, method, path, json={})
    assert response.status_code == 403, (method, path, response.text)


@pytest.mark.parametrize("method,path", NEW_USER_ENDPOINTS)
def test_admin_new_endpoints_forbidden_for_org_owner(client, tmp_path, method, path):
    _client, _org, _email = authed_org(client)
    response = _request(client, method, path, json={})
    assert response.status_code == 403, (method, path, response.text)


def test_admin_create_user(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    new_email = unique_email("created")
    response = client.post(
        "/api/v1/admin/users",
        json={"name": "Created User", "email": new_email, "password": "CorrectHorse123"},
    )
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == new_email
    assert body["name"] == "Created User"
    # Created verified + active, not a platform admin.
    assert body["email_verified"] is True
    assert body["is_active"] is True
    assert body["is_platform_admin"] is False

    # The new user can log in immediately and belongs to no org.
    login(client, new_email)
    response = client.get("/api/v1/organizations")
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 0
    login(client, admin_email)

    # Duplicate email: 409.
    response = client.post(
        "/api/v1/admin/users",
        json={"name": "Dup", "email": new_email, "password": "CorrectHorse123"},
    )
    assert response.status_code == 409, response.text
    # Short password and bad email: 422.
    response = client.post(
        "/api/v1/admin/users",
        json={"name": "Short", "email": unique_email("short"), "password": "short"},
    )
    assert response.status_code == 422, response.text
    response = client.post(
        "/api/v1/admin/users",
        json={"name": "Bad", "email": "not-an-email", "password": "CorrectHorse123"},
    )
    assert response.status_code == 422, response.text

    # The creation is in the admin action log.
    response = client.get("/api/v1/admin/activity?action=admin.user_created")
    assert response.status_code == 200, response.text
    entries = response.json()["items"]
    assert len(entries) == 1
    assert entries[0]["actor_email"] == admin_email
    assert entries[0]["detail"]["email"] == new_email


def test_admin_update_user(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    user_email = unique_email("edited")
    register_verified(client, user_email)
    login(client, admin_email)
    user_id = _admin_user_id(client, user_email)

    # Rename only.
    response = client.patch(f"/api/v1/admin/users/{user_id}", json={"name": "Renamed"})
    assert response.status_code == 200, response.text
    assert response.json()["name"] == "Renamed"
    assert response.json()["email_verified"] is True

    # Changing the email resets verification.
    changed = unique_email("changed")
    response = client.patch(f"/api/v1/admin/users/{user_id}", json={"email": changed})
    assert response.status_code == 200, response.text
    assert response.json()["email"] == changed
    assert response.json()["email_verified"] is False

    # Duplicate email: 409. Unknown user: 404.
    response = client.patch(f"/api/v1/admin/users/{user_id}", json={"email": admin_email})
    assert response.status_code == 409, response.text
    response = client.patch(f"/api/v1/admin/users/{uuid.uuid4()}", json={"name": "Ghost"})
    assert response.status_code == 404, response.text


def test_admin_delete_user(client, tmp_path):
    admin_email = make_admin(client, tmp_path)

    # Plain user: delete works, then the user is gone and cannot log in.
    victim = unique_email("victim")
    register_verified(client, victim)
    login(client, admin_email)
    victim_id = _admin_user_id(client, victim)
    response = client.delete(f"/api/v1/admin/users/{victim_id}")
    assert response.status_code == 200, response.text
    assert response.json()["email"] == victim
    response = client.get(f"/api/v1/admin/users/{victim_id}")
    assert response.status_code == 404, response.text
    response = client.post(
        "/api/v1/auth/login", json={"email": victim, "password": "CorrectHorse123"}
    )
    assert response.status_code == 401, response.text
    login(client, admin_email)

    # Unknown user: 404.
    response = client.delete(f"/api/v1/admin/users/{uuid.uuid4()}")
    assert response.status_code == 404, response.text

    # Self-delete: 409.
    admin_id = _admin_user_id(client, admin_email)
    response = client.delete(f"/api/v1/admin/users/{admin_id}")
    assert response.status_code == 409, response.text

    # Sole Owner of an org: 409 — until a second Owner exists.
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)
    owner_id = _admin_user_id(client, owner_email)
    response = client.delete(f"/api/v1/admin/users/{owner_id}")
    assert response.status_code == 409, response.text
    assert "sole Owner" in response.text
    # Add a second Owner, then deleting the first one is allowed.
    second_email = unique_email("owner2")
    register_verified(client, second_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": second_email, "role": "owner"},
    )
    assert response.status_code == 201, response.text
    login(client, admin_email)
    response = client.delete(f"/api/v1/admin/users/{owner_id}")
    assert response.status_code == 200, response.text
    # The org survives with the second Owner.
    response = client.get("/api/v1/admin/organizations")
    assert response.json()["total"] == 1


def test_admin_delete_last_platform_admin_guard(client, tmp_path):
    """Service-level: the last-admin guard is defense in depth —
    at the API level the self-delete guard fires first (the only
    remaining admin is the actor), so it is tested directly."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.services import admin_service

    admin_email = make_admin(client, tmp_path)
    admin_id = uuid.UUID(_admin_user_id(client, admin_email))
    other_id = uuid.uuid4()

    async def _run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{_db_file(tmp_path)}")
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with factory() as session:
            with pytest.raises(Exception, match="last platform admin"):
                await admin_service.delete_user(session, admin_id, other_id)
        await engine.dispose()

    asyncio.run(_run())


def test_admin_lock_unlock_user(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    target = unique_email("locked")
    register_verified(client, target)
    login(client, admin_email)
    target_id = _admin_user_id(client, target)

    # Lock: the user cannot log in any more.
    response = client.patch(f"/api/v1/admin/users/{target_id}/lock", json={"is_active": False})
    assert response.status_code == 200, response.text
    assert response.json()["is_active"] is False
    response = client.post(
        "/api/v1/auth/login", json={"email": target, "password": "CorrectHorse123"}
    )
    assert response.status_code == 403, response.text
    assert "inactive" in response.text

    # Unlock: login works again.
    response = client.patch(f"/api/v1/admin/users/{target_id}/lock", json={"is_active": True})
    assert response.status_code == 200, response.text
    assert response.json()["is_active"] is True
    login(client, target)
    login(client, admin_email)

    # Self-lock: 409.
    admin_id = _admin_user_id(client, admin_email)
    response = client.patch(f"/api/v1/admin/users/{admin_id}/lock", json={"is_active": False})
    assert response.status_code == 409, response.text
    # Unknown user: 404.
    response = client.patch(f"/api/v1/admin/users/{uuid.uuid4()}/lock", json={"is_active": False})
    assert response.status_code == 404, response.text

    # Both actions are in the admin action log.
    response = client.get("/api/v1/admin/activity?action=admin.user_locked")
    assert len(response.json()["items"]) == 1
    response = client.get("/api/v1/admin/activity?action=admin.user_unlocked")
    assert len(response.json()["items"]) == 1


def test_admin_grant_revoke_platform_admin(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    target = unique_email("promoted")
    register_verified(client, target)
    login(client, admin_email)
    target_id = _admin_user_id(client, target)

    # Grant: the user becomes a platform admin.
    response = client.patch(
        f"/api/v1/admin/users/{target_id}/platform-admin",
        json={"is_platform_admin": True},
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_platform_admin"] is True
    login(client, target)
    response = client.get("/api/v1/admin/overview")
    assert response.status_code == 200, response.text
    login(client, admin_email)

    # Revoke: back to a normal user.
    response = client.patch(
        f"/api/v1/admin/users/{target_id}/platform-admin",
        json={"is_platform_admin": False},
    )
    assert response.status_code == 200, response.text
    assert response.json()["is_platform_admin"] is False
    login(client, target)
    response = client.get("/api/v1/admin/overview")
    assert response.status_code == 403, response.text
    login(client, admin_email)

    # Own flag: 409 either way.
    admin_id = _admin_user_id(client, admin_email)
    response = client.patch(
        f"/api/v1/admin/users/{admin_id}/platform-admin",
        json={"is_platform_admin": False},
    )
    assert response.status_code == 409, response.text
    # Unknown user: 404.
    response = client.patch(
        f"/api/v1/admin/users/{uuid.uuid4()}/platform-admin",
        json={"is_platform_admin": True},
    )
    assert response.status_code == 404, response.text


def test_admin_revoke_last_platform_admin_guard(client, tmp_path):
    """Service-level (see the delete-guard test above for why)."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.services import admin_service

    admin_email = make_admin(client, tmp_path)
    admin_id = uuid.UUID(_admin_user_id(client, admin_email))
    other_id = uuid.uuid4()

    async def _run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{_db_file(tmp_path)}")
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with factory() as session:
            with pytest.raises(Exception, match="last platform admin"):
                await admin_service.set_platform_admin(session, admin_id, other_id, False)
        await engine.dispose()

    asyncio.run(_run())


def test_admin_plan_yearly_price(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    # buy_plan commits the seeded plan rows; a bare GET /admin/plans
    # only flushes them (ensure_plans_seeded), so a later PATCH in a
    # new session would 404 on the uncommitted rows.
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, admin_email)
    response = client.get("/api/v1/admin/plans")
    assert response.status_code == 200, response.text
    plans = response.json()
    starter = next(p for p in plans if p["code"] == "starter")
    assert starter["price_yearly_vnd"] == 2_990_000

    # Negative yearly price: 422.
    response = client.patch(f"/api/v1/admin/plans/{starter['id']}", json={"price_yearly_vnd": -1})
    assert response.status_code == 422, response.text

    # Valid yearly update, logged with the change.
    response = client.patch(
        f"/api/v1/admin/plans/{starter['id']}",
        json={"price_yearly_vnd": 2_500_000},
    )
    assert response.status_code == 200, response.text
    assert response.json()["price_yearly_vnd"] == 2_500_000
    assert response.json()["price_monthly_vnd"] == 299_000
    response = client.get("/api/v1/admin/activity?action=admin.plan_updated")
    changes = response.json()["items"][0]["detail"]["changes"]
    assert changes["price_yearly_vnd"]["to"] == 2_500_000


def test_admin_bootstrap_promote(client, tmp_path):
    """PLATFORM_ADMIN_EMAILS: verified users are promoted, everyone
    else is skipped silently."""
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

    from app.core.config import Settings
    from app.services import admin_service

    verified = unique_email("boot")
    register_verified(client, verified)
    unverified = unique_email("boot-no")
    register(client, unverified)

    # Parsing: lowercased, stripped, de-duplicated, blanks dropped.
    settings = Settings(platform_admin_emails=f" {verified.upper()} , {verified},, ")
    assert settings.platform_admin_email_list() == [verified]

    async def _run():
        engine = create_async_engine(f"sqlite+aiosqlite:///{_db_file(tmp_path)}")
        factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
        async with factory() as session:
            promoted = await admin_service.promote_bootstrap_admins(
                session, [verified, unverified, unique_email("ghost")]
            )
            assert promoted == [verified]
            # Second run: already an admin, nothing more to promote.
            assert (await admin_service.promote_bootstrap_admins(session, [verified])) == []
        await engine.dispose()

    asyncio.run(_run())
    assert _is_platform_admin(tmp_path, verified) is True
    assert _is_platform_admin(tmp_path, unverified) is False


def test_admin_bootstrap_never_fails_startup(client, tmp_path):
    """The lifespan bootstrap must never kill startup: with an
    unreachable database it logs a warning and the API still
    comes up (here the global engine points at an in-memory
    SQLite database with no tables)."""
    import os

    from fastapi.testclient import TestClient

    from app.main import create_app

    os.environ["PLATFORM_ADMIN_EMAILS"] = "ghost@example.com"
    try:
        app = create_app()
        with TestClient(app) as tc:
            response = tc.get("/health")
            assert response.status_code == 200, response.text
    finally:
        os.environ.pop("PLATFORM_ADMIN_EMAILS", None)


# ---------------------------------------------------------------------------
# Organization delete + creator (batch #14, additional scope)
# ---------------------------------------------------------------------------


def _seed_billing_rows(tmp_path, org_id, *, sub_status=None, order_status=None):
    """Insert subscription / payment-order rows straight into the
    test DB. The API has no way to create an expired subscription
    or a pending order without paying, and the guards are tested
    per-row, so the rows are seeded here."""
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        plan = session.execute(select(Plan).where(Plan.code == "starter")).scalar_one_or_none()
        if plan is None:
            # Plans are seeded lazily by the billing service; this
            # test never buys anything, so seed the one row it needs.
            plan = Plan(
                code="starter",
                name="Starter",
                price_monthly_vnd=299_000,
                price_yearly_vnd=2_990_000,
                max_websites=3,
                max_audits_per_month=4,
                description="For a small shop getting started with trust analytics.",
                features=["Dark-pattern detection"],
            )
            session.add(plan)
            session.flush()
        now = datetime.now(UTC)
        if sub_status is not None:
            session.add(
                Subscription(
                    organization_id=uuid.UUID(org_id),
                    plan_id=plan.id,
                    status=sub_status,
                    start_at=now - timedelta(days=30),
                    end_at=now + timedelta(days=30),
                    billing_period=BillingPeriod.MONTHLY,
                )
            )
        if order_status is not None:
            session.add(
                PaymentOrder(
                    organization_id=uuid.UUID(org_id),
                    plan_id=plan.id,
                    txn_ref="TC" + uuid.uuid4().hex[:12].upper(),
                    amount_vnd=299000,
                    billing_period=BillingPeriod.MONTHLY,
                    provider=PaymentProvider.SEPAY,
                    status=order_status,
                    order_info="test",
                    payment_url="https://example.com/pay",
                    return_url="https://example.com/return",
                )
            )
        session.commit()
    engine.dispose()


def test_admin_delete_organization_unblocks_sole_owner_delete(client, tmp_path):
    """Alan's live deadlock: the sole Owner cannot be deleted (409)
    and the org could not be deleted either. Deleting the org
    first must unblock the user delete — and the org's data goes
    with it."""
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    create_website(client, org["id"])
    login(client, admin_email)
    owner_id = _admin_user_id(client, owner_email)

    response = client.delete(f"/api/v1/admin/users/{owner_id}")
    assert response.status_code == 409, response.text

    response = client.delete(f"/api/v1/admin/organizations/{org['id']}")
    assert response.status_code == 200, response.text
    assert response.json()["name"] == org["name"]

    response = client.get(f"/api/v1/admin/organizations/{org['id']}")
    assert response.status_code == 404, response.text
    assert client.get("/api/v1/admin/organizations").json()["total"] == 0
    # The website row went with the org.
    assert client.get("/api/v1/admin/overview").json()["websites"] == 0

    response = client.delete(f"/api/v1/admin/users/{owner_id}")
    assert response.status_code == 200, response.text
    assert client.get(f"/api/v1/admin/users/{owner_id}").status_code == 404


def test_admin_delete_organization_refuses_paid_history(client, tmp_path):
    """A real purchase (paid order + active paid subscription) blocks
    the delete — billing history must be preserved."""
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    buy_plan(client, org["id"], "starter")
    login(client, admin_email)

    response = client.delete(f"/api/v1/admin/organizations/{org['id']}")
    assert response.status_code == 409, response.text
    assert client.get(f"/api/v1/admin/organizations/{org['id']}").status_code == 200


def test_admin_delete_organization_guards_are_independent(client, tmp_path):
    """Each guard fires on its own: a paid order alone blocks, and
    an active paid subscription alone blocks."""
    admin_email = make_admin(client, tmp_path)

    _c1, org_paid_order, _ = authed_org(client)
    _seed_billing_rows(tmp_path, org_paid_order["id"], order_status=PaymentStatus.PAID)
    login(client, admin_email)
    response = client.delete(f"/api/v1/admin/organizations/{org_paid_order['id']}")
    assert response.status_code == 409, response.text
    assert "paid" in response.text.lower()

    _c2, org_active_sub, _ = authed_org(client)
    _seed_billing_rows(tmp_path, org_active_sub["id"], sub_status=SubscriptionStatus.ACTIVE)
    login(client, admin_email)
    response = client.delete(f"/api/v1/admin/organizations/{org_active_sub['id']}")
    assert response.status_code == 409, response.text
    assert "subscription" in response.text.lower()


def test_admin_delete_organization_allows_pending_and_expired_rows(client, tmp_path):
    """Pending/failed orders and expired/cancelled subscriptions do
    NOT block: only real paid history does."""
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    create_website(client, org["id"])
    _seed_billing_rows(
        tmp_path,
        org["id"],
        sub_status=SubscriptionStatus.EXPIRED,
        order_status=PaymentStatus.PENDING,
    )
    login(client, admin_email)

    response = client.delete(f"/api/v1/admin/organizations/{org['id']}")
    assert response.status_code == 200, response.text
    assert client.get(f"/api/v1/admin/organizations/{org['id']}").status_code == 404


def test_admin_organizations_show_creator(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    login(client, admin_email)

    body = client.get("/api/v1/admin/organizations").json()
    assert body["total"] == 1
    creator = body["items"][0]["created_by"]
    assert creator is not None
    assert creator["email"] == owner_email
    assert creator["name"] == "Test User"

    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["created_by"]["email"] == owner_email


def test_admin_overview_organizations_on_free(client, tmp_path):
    """Orgs with no Subscription row at all run on implicit Free."""
    admin_email = make_admin(client, tmp_path)
    _c1, org_paid, _ = authed_org(client)
    buy_plan(client, org_paid["id"], "starter")
    _c2, _org_free, _ = authed_org(client)  # never buys anything
    login(client, admin_email)

    body = client.get("/api/v1/admin/overview").json()
    assert body["organizations"] == 2
    assert body["organizations_on_free"] == 1


def test_admin_grant_organization_owner_adds_new_member(client, tmp_path):
    """Batch 26.66: platform admin grants Owner by email to a user
    who is not a member yet — the escape hatch when the org cannot
    be deleted (paid billing history) and its sole Owner cannot be
    deleted either. Both logs record the grant."""
    from app.models.admin import AdminActionLog
    from app.models.reports import ActivityLog

    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    # Paid history: the org itself can never be deleted.
    _seed_billing_rows(tmp_path, org["id"], order_status=PaymentStatus.PAID)
    new_owner_email = unique_email("newowner")
    register_verified(client, new_owner_email)
    login(client, admin_email)

    # Sole Owner cannot be deleted while they are the only Owner.
    owner_id = _admin_user_id(client, owner_email)
    assert client.delete(f"/api/v1/admin/users/{owner_id}").status_code == 409
    assert client.delete(f"/api/v1/admin/organizations/{org['id']}").status_code == 409

    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/owner",
        json={"email": new_owner_email.upper()},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["email"] == new_owner_email
    assert body["role"] == "owner"
    assert body["previous_role"] is None
    assert body["changed"] is True

    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    roles = {m["email"]: m["role"] for m in detail["member_list"]}
    assert roles[owner_email] == "owner"
    assert roles[new_owner_email] == "owner"

    # Logs: admin action log + the org's own activity log.
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        admin_logs = (
            session.execute(
                select(AdminActionLog).where(
                    AdminActionLog.action == "admin.organization_owner_granted"
                )
            )
            .scalars()
            .all()
        )
        assert len(admin_logs) == 1
        assert admin_logs[0].detail["email"] == new_owner_email
        assert admin_logs[0].detail["previous_role"] is None
        activity = (
            session.execute(
                select(ActivityLog).where(
                    ActivityLog.organization_id == uuid.UUID(org["id"]),
                    ActivityLog.action == "member.added",
                )
            )
            .scalars()
            .all()
        )
        assert len(activity) == 1
        assert activity[0].detail["role"] == "owner"
        assert activity[0].detail["source"] == "platform_admin"
    engine.dispose()

    # Idempotent for an existing Owner: no change, no new log row.
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/owner",
        json={"email": new_owner_email},
    )
    assert response.status_code == 200, response.text
    assert response.json()["changed"] is False
    assert response.json()["previous_role"] == "owner"

    # Now the former sole Owner can be deleted; billing history stays.
    response = client.delete(f"/api/v1/admin/users/{owner_id}")
    assert response.status_code == 200, response.text
    assert client.get(f"/api/v1/admin/organizations/{org['id']}").status_code == 200


def test_admin_grant_organization_owner_promotes_existing_member(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner_email = authed_org(client)
    member_email = unique_email("member")
    register_verified(client, member_email)
    # Owner adds them as a plain viewer first.
    login(client, _owner_email)
    response = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": member_email, "role": "viewer"},
    )
    assert response.status_code == 201, response.text
    login(client, admin_email)

    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/owner",
        json={"email": member_email},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["previous_role"] == "viewer"
    assert body["changed"] is True

    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    roles = {m["email"]: m["role"] for m in detail["member_list"]}
    assert roles[member_email] == "owner"
    assert len(detail["member_list"]) == 2  # promoted, not duplicated


def test_admin_grant_organization_owner_unknown_email_and_org(client, tmp_path):
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner = authed_org(client)
    login(client, admin_email)

    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/owner",
        json={"email": unique_email("ghost")},
    )
    assert response.status_code == 404, response.text

    response = client.post(
        f"/api/v1/admin/organizations/{uuid.uuid4()}/owner",
        json={"email": admin_email},
    )
    assert response.status_code == 404, response.text


def test_admin_grant_organization_owner_forbidden_for_non_platform_admin(client, tmp_path):
    # Org Owner is not a platform admin.
    _client, org, owner_email = authed_org(client)
    target_email = unique_email("target")
    register_verified(client, target_email)
    login(client, owner_email)
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/owner",
        json={"email": target_email},
    )
    assert response.status_code == 403, response.text

    # A plain registered user is not either.
    login(client, target_email)
    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/owner",
        json={"email": target_email},
    )
    assert response.status_code == 403, response.text


def test_admin_creator_snapshot_survives_creator_deletion(client, tmp_path):
    """Batch 26.67: after granting another Owner and deleting the
    creator, Admin still shows the historical creator (snapshot,
    account_deleted=True) instead of "unknown creator"."""
    admin_email = make_admin(client, tmp_path)
    _client, org, owner_email = authed_org(client)
    new_owner_email = unique_email("newowner")
    register_verified(client, new_owner_email)
    login(client, admin_email)
    owner_id = _admin_user_id(client, owner_email)

    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/owner",
        json={"email": new_owner_email},
    )
    assert response.status_code == 200, response.text
    assert client.delete(f"/api/v1/admin/users/{owner_id}").status_code == 200

    body = client.get("/api/v1/admin/organizations").json()
    creator = body["items"][0]["created_by"]
    assert creator is not None
    assert creator["id"] is None
    assert creator["email"] == owner_email
    assert creator["name"] == "Test User"
    assert creator["account_deleted"] is True

    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["created_by"]["email"] == owner_email
    assert detail["created_by"]["account_deleted"] is True
    # Current ownership is untouched: the granted Owner remains.
    roles = {m["email"]: m["role"] for m in detail["member_list"]}
    assert roles == {new_owner_email: "owner"}


def test_admin_legacy_org_without_creator_snapshot_is_unknown(client, tmp_path):
    """Batch 26.67: an org with no creator link and no snapshot
    (creator deleted before migration 0028) honestly shows None."""
    from app.models.identity import Organization

    admin_email = make_admin(client, tmp_path)
    _client, org, _owner_email = authed_org(client)
    engine = create_engine(f"sqlite:///{_db_file(tmp_path)}")
    with Session(engine) as session:
        row = session.get(Organization, uuid.UUID(org["id"]))
        row.created_by_id = None
        row.created_by_name = None
        row.created_by_email = None
        session.commit()
    engine.dispose()

    login(client, admin_email)
    body = client.get("/api/v1/admin/organizations").json()
    assert body["items"][0]["created_by"] is None
    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["created_by"] is None


def test_admin_transfer_organization_creator(client, tmp_path):
    """Batch 26.97: platform admin transfers recorded creator; org
    groups under the new creator and that user becomes Owner."""
    admin_email = make_admin(client, tmp_path)
    _client, org, _owner_email = authed_org(client)
    new_creator_email = unique_email("creator")
    register_verified(client, new_creator_email)
    login(client, admin_email)

    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/creator",
        json={"email": new_creator_email.upper()},
    )
    assert response.status_code == 200, response.text
    assert response.json()["email"] == new_creator_email
    assert response.json()["changed"] is True

    detail = client.get(f"/api/v1/admin/organizations/{org['id']}").json()
    assert detail["created_by"]["email"] == new_creator_email
    roles = {m["email"]: m["role"] for m in detail["member_list"]}
    assert roles[new_creator_email] == "owner"

    response = client.post(
        f"/api/v1/admin/organizations/{org['id']}/creator",
        json={"email": unique_email("ghost")},
    )
    assert response.status_code == 404, response.text
