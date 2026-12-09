"""Organization-creation limit per plan (batch #22, 2026-12-06).

The loophole: website/audit limits are enforced PER ORGANIZATION,
but org creation was unlimited, so a Free user could create endless
orgs and keep getting more websites/audits. The limit is per user:
count the orgs where the user is OWNER, cap = MAX ``max_organizations``
across the plans of those orgs (Free 1, Starter 3, Growth 10,
Enterprise 50). Platform admins bypass it; existing orgs are never
deleted or blocked.
"""

from __future__ import annotations

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.models.identity import User
from tests.conftest import (
    buy_plan,
    create_org,
    login,
    login_as,
    register_verified,
    unique_email,
)


def _set_platform_admin(tmp_path, email: str, value: bool = True) -> None:
    """Flip the flag directly in the test database (the API has no
    way to grant it — only the promote script does)."""
    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(engine) as session:
        user = session.execute(select(User).where(User.email == email)).scalar_one()
        user.is_platform_admin = value
        session.commit()
    engine.dispose()


def _err_message(response) -> str:
    """HTTPException details arrive in the standard error envelope
    (``{"error": {"message": ...}}``), not under ``detail``."""
    return response.json()["error"]["message"]


def _seed_plans(tmp_path) -> None:
    """Insert the four plan rows straight into the test DB, committed.

    The API seeds plans with a flush only, so a bare GET /admin/plans
    leaves rows that vanish when the request session closes (the next
    request re-seeds with new ids and a PATCH by the old id 404s).
    In production the rows persist once any billing write commits
    them; here the seed is committed up front, mirroring that state.
    Values come from the real ``PLANS`` seed dict."""
    from app.models.billing import Plan
    from app.services.billing_service import PLANS

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(engine) as session:
        for code, spec in PLANS.items():
            session.add(
                Plan(
                    code=code,
                    name=spec["name"],
                    price_monthly_vnd=spec["price_monthly_vnd"],
                    price_yearly_vnd=spec["price_yearly_vnd"],
                    # Legacy columns (batch 26.28), no longer in PLANS.
                    max_websites=1,
                    max_audits_per_month=None,
                    max_organizations=spec["max_organizations"],
                    description=spec["description"],
                    features=spec["features"],
                    is_sample=True,
                )
            )
        session.commit()
    engine.dispose()


def _create_org_raw(client, name: str = "Another Corp"):
    return client.post("/api/v1/organizations", json={"name": name})


def _admin_client(client, tmp_path):
    """A logged-in platform admin; returns (client, admin_email)."""
    email = unique_email("admin")
    login_as(client, email)
    _set_platform_admin(tmp_path, email)
    return client, email


def _free_plan_id(client) -> str:
    response = client.get("/api/v1/admin/plans")
    assert response.status_code == 200, response.text
    for plan in response.json():
        if plan["code"] == "free":
            return plan["id"]
    raise AssertionError("free plan not found in admin plan list")


def test_seed_max_organizations(client):
    """The four seeded plans carry Free 1 / Starter 3 / Growth 10 /
    Enterprise 50 (public endpoint, no auth)."""
    response = client.get("/api/v1/billing/public/plans")
    assert response.status_code == 200, response.text
    limits = {p["code"]: p["max_organizations"] for p in response.json()}
    assert limits == {"free": 1, "starter": 3, "growth": 10, "enterprise": 50}


def test_first_org_always_allowed(client):
    """A user who owns no org yet gets the Free limit (1), so the
    first org is always creatable."""
    login_as(client, unique_email("first"))
    assert _create_org_raw(client).status_code == 201


def test_free_user_second_org_blocked(client):
    """Free (limit 1): owning one org, the second create is 403 and
    names the plan and the usage."""
    login_as(client, unique_email("free"))
    create_org(client, "First Org")
    response = _create_org_raw(client, "Second Org")
    assert response.status_code == 403, response.text
    assert "Organization limit reached" in _err_message(response)
    assert "Free" in _err_message(response)
    assert "(1/1)" in _err_message(response)


def test_starter_org_raises_cap(client):
    """Buying Starter on the first org raises the cap to 3: two
    more orgs are allowed, the fourth create is 403 (Starter)."""
    login_as(client, unique_email("starter"))
    org = create_org(client, "Starter Org")
    buy_plan(client, org["id"], "starter")
    assert _create_org_raw(client, "Second Org").status_code == 201
    assert _create_org_raw(client, "Third Org").status_code == 201
    response = _create_org_raw(client, "Fourth Org")
    assert response.status_code == 403, response.text
    assert "Starter" in _err_message(response)
    assert "(3/3)" in _err_message(response)


def test_platform_admin_bypass(client, tmp_path):
    """Platform admins are not capped: a Free-plan admin owns one
    org, then creates two more without hitting the cap. The flag is
    read from the DB on every request, so no re-login is needed
    after promoting."""
    email = unique_email("adminbypass")
    login_as(client, email)
    create_org(client, "First Org")
    _set_platform_admin(tmp_path, email)
    assert _create_org_raw(client, "Second Org").status_code == 201
    assert _create_org_raw(client, "Third Org").status_code == 201


def test_invited_viewer_org_does_not_count(client):
    """Being invited as Viewer to someone else's org neither counts
    toward your own usage nor raises your cap: A owns one Free org,
    is a Viewer in B's org, and still cannot create a second org."""
    owner_a = unique_email("ownerA")
    login_as(client, owner_a)
    create_org(client, "A Org")

    owner_b = unique_email("ownerB")
    register_verified(client, owner_b)
    login(client, owner_b)
    org_b = create_org(client, "B Org")
    response = client.post(
        f"/api/v1/organizations/{org_b['id']}/members",
        json={"email": owner_a, "role": "viewer"},
    )
    assert response.status_code == 201, response.text

    login(client, owner_a)
    response = _create_org_raw(client, "Second Org")
    assert response.status_code == 403, response.text
    assert "(1/1)" in _err_message(response)

    # The invite itself still works: A can see B's org in the list.
    response = client.get("/api/v1/organizations")
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 2


def test_admin_patch_max_organizations(client, tmp_path):
    """Admin PATCH accepts max_organizations; raising Free to 2
    lets a Free user create a second org. Negative values are 422."""
    _admin_client(client, tmp_path)
    _seed_plans(tmp_path)
    plan_id = _free_plan_id(client)
    response = client.patch(f"/api/v1/admin/plans/{plan_id}", json={"max_organizations": 2})
    assert response.status_code == 200, response.text
    assert response.json()["max_organizations"] == 2

    response = client.patch(f"/api/v1/admin/plans/{plan_id}", json={"max_organizations": -1})
    assert response.status_code == 422, response.text

    email = unique_email("patched")
    login_as(client, email)
    create_org(client, "First Org")
    assert _create_org_raw(client, "Second Org").status_code == 201
    assert _create_org_raw(client, "Third Org").status_code == 403


def test_entitlements_include_org_usage(client):
    """GET /entitlements reports the requesting user's org usage
    and limit, and the plan row carries max_organizations."""
    login_as(client, unique_email("ent"))
    org = create_org(client, "Ent Org")
    response = client.get(f"/api/v1/organizations/{org['id']}/billing/entitlements")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["organizations_used"] == 1
    assert body["organizations_limit"] == 1
    assert body["plan"]["max_organizations"] == 1


def test_over_limit_user_keeps_existing_orgs(client, tmp_path):
    """Lowering the limit never deletes or blocks existing orgs: a
    user who already owns 2 orgs keeps listing and using them, and
    only creating a third is blocked."""
    _admin_client(client, tmp_path)
    _seed_plans(tmp_path)
    plan_id = _free_plan_id(client)
    assert (
        client.patch(f"/api/v1/admin/plans/{plan_id}", json={"max_organizations": 2}).status_code
        == 200
    )

    email = unique_email("over")
    login_as(client, email)
    create_org(client, "First Org")
    create_org(client, "Second Org")

    # The admin lowers Free back to 1; the user now owns 2 > 1.
    _, admin_email = _admin_client(client, tmp_path)
    assert (
        client.patch(f"/api/v1/admin/plans/{plan_id}", json={"max_organizations": 1}).status_code
        == 200
    )
    _ = admin_email

    login(client, email)
    response = client.get("/api/v1/organizations")
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 2
    response = _create_org_raw(client, "Third Org")
    assert response.status_code == 403, response.text
    assert "(2/1)" in _err_message(response)
