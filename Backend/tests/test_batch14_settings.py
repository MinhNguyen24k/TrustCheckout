"""Fix batch #14 — Settings page made real.

* Notification emails: risk_computed and recommendation_approved now
  send (to ALL org members, in the org language) alongside the
  audit_completed mail, which itself now reaches all members.
* Session timeout: journey + process-mining endpoints fall back to
  the org's saved ``session_timeout_minutes`` when no query value
  is given (before the org value, after the query value).
* Member roles: Analyst is no longer assignable (422) and no longer
  listed by GET /roles.
* Activity log: entries carry actor_name/actor_email, object_label
  and a vi/en summary built from the stored detail fields.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.models import EmailLog, EmailLogStatus
from app.models.audit import AuditJob, AuditJobStatus
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.reports import OrganizationSettings
from app.models.website import Website, WebsiteStatus
from app.services import audit_runner
from tests.conftest import (
    authed_org,
    create_website,
    register_verified,
    set_free_plan_process_mining_premium,
    unique_email,
)
from tests.test_email import (
    FakeCollector,
    FakeSMTP,
    _all_messages,
    _email_settings,
    _no_robots,
    _patch_smtp,
)
from tests.test_journey import _import_csv
from tests.test_recommendations import _generate
from tests.test_risk import _compute as _compute_risk
from tests.test_risk import _setup as _risk_setup


@pytest.fixture(autouse=True)
def _clear_fake_smtp():
    """FakeSMTP keeps every instance in a class-level list, so
    messages from one test leak into the next unless cleared."""
    FakeSMTP.instances.clear()
    yield
    FakeSMTP.instances.clear()


def _enable_email(monkeypatch):
    """Same env the ``enable_email`` fixture sets, but callable
    mid-test so setup work can run before mail is switched on."""
    monkeypatch.setenv("EMAIL_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_FROM", "noreply@trustcheckout.test")
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://localhost:5173")


def _settings_url(org_id):
    return f"/api/v1/organizations/{org_id}/settings"


def _add_member(client, org_id, email, role="viewer"):
    register_verified(client, email)
    response = client.post(
        f"/api/v1/organizations/{org_id}/members",
        json={"email": email, "role": role},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _put_settings(client, org_id, **json):
    response = client.patch(_settings_url(org_id), json=json)
    assert response.status_code == 200, response.text
    return response.json()


# ---------------------------------------------------------------------------
# A. Notification emails
# ---------------------------------------------------------------------------


def test_risk_computed_sends_to_all_members_when_opted_in(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    member_email = unique_email("member")
    _add_member(client, org["id"], member_email, role="viewer")
    website = create_website(client, org["id"])["website"]

    # Mail is switched on only after every register/verify step: with
    # EMAIL_ENABLED set, the dev verification hook stops exposing the
    # token and register_verified() cannot finish.
    _patch_smtp(monkeypatch)
    _enable_email(monkeypatch)

    body = client.get(_settings_url(org["id"])).json()
    assert body["notifications_sent_by_email"]["risk_computed"] is True
    # The toggle itself defaults to False — opt in before computing.
    _put_settings(client, org["id"], notifications={"risk_computed": True})

    response = _compute_risk(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    assert response.json()["score"] is None  # no data yet: the null-score subject

    messages = _all_messages()
    assert len(messages) == 2
    assert sorted(m["To"] for m in messages) == sorted([owner_email, member_email])
    # The org's default language is Vietnamese, so the subject is too.
    assert messages[0]["Subject"] == (
        "[TrustCheckout] Đã tính điểm rủi ro cho https://shop.example.com: chưa đủ dữ liệu"
    )
    assert "chưa đủ dữ liệu" in messages[0].get_content()


def test_risk_computed_sends_nothing_when_opted_out(client, monkeypatch):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    _put_settings(client, org["id"], notifications={"risk_computed": False})

    # Mail on only after register/verify (see the test above).
    _patch_smtp(monkeypatch)
    _enable_email(monkeypatch)

    response = _compute_risk(client, org["id"], website["id"])
    assert response.status_code == 201, response.text
    assert _all_messages() == []


def test_recommendation_approved_sends_once_on_transition_into_approved(client, monkeypatch):
    # Setup (audit + CSV import + generate) runs with mail OFF, so the
    # only mail in this test comes from the approval below.
    org, website, _job, _dataset, _ = _risk_setup(client, monkeypatch)
    generated = _generate(client, org["id"], website["id"])
    assert generated.status_code == 201, generated.text
    rec = generated.json()["created"][0]

    _patch_smtp(monkeypatch)
    _enable_email(monkeypatch)
    # The toggle defaults to False — opt in before approving. English
    # here so the subject assertion below is in English.
    _put_settings(
        client,
        org["id"],
        default_language="en",
        notifications={"recommendation_approved": True},
    )
    base = (
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}"
        f"/recommendations/{rec['id']}/status"
    )

    moved = client.patch(base, json={"status": "pending_review"})
    assert moved.status_code == 200, moved.text
    assert _all_messages() == []  # not approved yet: nothing sent

    approved = client.patch(base, json={"status": "approved"})
    assert approved.status_code == 200, approved.text
    messages = _all_messages()
    assert len(messages) == 1
    assert messages[0]["Subject"].startswith("[TrustCheckout] Recommendation approved: ")
    assert rec["title"] in messages[0].get_content()

    progressed = client.patch(base, json={"status": "in_progress"})
    assert progressed.status_code == 200, progressed.text
    assert len(_all_messages()) == 1  # leaving approved sends nothing


@pytest.fixture()
async def audit_db_two_members(tmp_path):
    """Fresh SQLite DB: one org, owner + viewer member, one website.
    (Mirrors tests.test_email.audit_db with a second member added.)"""
    from app.models import Base

    db_file = tmp_path / "email-audit-two.db"
    sync_engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        org = Organization(name="Acme", slug=f"acme-{uuid.uuid4().hex[:8]}")
        session.add(org)
        await session.flush()
        owner = User(email="owner@example.com", name="Owner", password_hash="x")
        viewer = User(email="viewer@example.com", name="Viewer", password_hash="x")
        session.add_all([owner, viewer])
        await session.flush()
        session.add_all(
            [
                OrganizationMember(organization_id=org.id, user_id=owner.id, role=Role.OWNER),
                OrganizationMember(organization_id=org.id, user_id=viewer.id, role=Role.VIEWER),
            ]
        )
        website = Website(
            organization_id=org.id,
            name="Shop",
            url="https://shop.example.com",
            domain="shop.example.com",
            status=WebsiteStatus.VERIFIED,
            verified_at=datetime.now(UTC),
        )
        session.add(website)
        await session.flush()
        session.add(
            OrganizationSettings(
                organization_id=org.id,
                timezone="UTC",
                session_timeout_minutes=30,
                default_language="en",
                notify_audit_completed=True,
            )
        )
        job = AuditJob(
            organization_id=org.id,
            website_id=website.id,
            start_url="https://shop.example.com",
            config={"max_pages": 20, "max_depth": 2, "capture_screenshots": False},
            status=AuditJobStatus.QUEUED,
        )
        session.add(job)
        await session.commit()
        yield session, org, job
        await session.rollback()
    await engine.dispose()


async def test_audit_completed_reaches_all_members(audit_db_two_members, tmp_path, monkeypatch):
    session, _, job = audit_db_two_members
    _patch_smtp(monkeypatch)
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_email_settings(tmp_path), collector=FakeCollector()
    )
    assert result.status == AuditJobStatus.COMPLETED
    messages = _all_messages()
    assert len(messages) == 2
    assert sorted(m["To"] for m in messages) == ["owner@example.com", "viewer@example.com"]
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert len(logs) == 2
    assert all(log.template == "audit_completed" for log in logs)
    assert all(log.status == EmailLogStatus.SENT for log in logs)


# ---------------------------------------------------------------------------
# B. Session timeout from the org settings row
# ---------------------------------------------------------------------------

_GAP_ROWS = [
    ("e1", "c1", "Product Viewed", "2026-11-02T10:00:00Z"),
    ("e2", "c1", "Added to Cart", "2026-11-02T10:40:00Z"),
]


def _funnel(client, org_id, website_id, **params):
    return client.get(
        f"/api/v1/organizations/{org_id}/websites/{website_id}/journey/funnel",
        params=params,
    )


def _funnel_sessions_and_timeout(client, org_id, website_id, **params):
    body = _funnel(client, org_id, website_id, **params).json()
    return body["totals"]["total_sessions"], body["scope"]["session_timeout_minutes"]


def test_journey_timeout_default_comes_from_org_settings(client):
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    _import_csv(client, org["id"], website["id"], _GAP_ROWS)

    _put_settings(client, org["id"], session_timeout_minutes=60)
    assert _funnel_sessions_and_timeout(client, org["id"], website["id"]) == (1, 60)

    _put_settings(client, org["id"], session_timeout_minutes=30)
    assert _funnel_sessions_and_timeout(client, org["id"], website["id"]) == (2, 30)

    # An explicit query value still wins over the saved org setting.
    _put_settings(client, org["id"], session_timeout_minutes=60)
    assert _funnel_sessions_and_timeout(
        client, org["id"], website["id"], session_timeout_minutes=30
    ) == (2, 30)


def test_process_mining_timeout_default_comes_from_org_settings(client, tmp_path):
    set_free_plan_process_mining_premium(tmp_path, False)  # existing views ungated (26.45)
    _, org, _ = authed_org(client)
    website = create_website(client, org["id"])["website"]
    _import_csv(client, org["id"], website["id"], _GAP_ROWS)
    url = f"/api/v1/organizations/{org['id']}/websites/{website['id']}/process-mining/case-times"

    _put_settings(client, org["id"], session_timeout_minutes=60)
    assert client.get(url).json()["case_times"]["total_cases"] == 1

    _put_settings(client, org["id"], session_timeout_minutes=30)
    assert client.get(url).json()["case_times"]["total_cases"] == 2

    # An explicit query value still wins over the saved org setting.
    _put_settings(client, org["id"], session_timeout_minutes=60)
    body = client.get(url, params={"session_timeout_minutes": 30}).json()
    assert body["case_times"]["total_cases"] == 2


# ---------------------------------------------------------------------------
# C. Analyst is no longer assignable
# ---------------------------------------------------------------------------


def test_analyst_assignment_rejected_and_roles_listing_excludes_analyst(client):
    _, org, owner_email = authed_org(client)
    member_email = unique_email("member")

    register_verified(client, member_email)
    add = client.post(
        f"/api/v1/organizations/{org['id']}/members",
        json={"email": member_email, "role": "analyst"},
    )
    assert add.status_code == 422, add.text
    assert "Analyst" in add.json()["error"]["message"]

    viewer = _add_member(client, org["id"], unique_email("viewer2"), role="viewer")
    change = client.patch(
        f"/api/v1/organizations/{org['id']}/members/{viewer['user_id']}",
        json={"role": "analyst"},
    )
    assert change.status_code == 422, change.text

    roles = client.get(f"/api/v1/organizations/{org['id']}/roles")
    assert roles.status_code == 200, roles.text
    assert {item["role"] for item in roles.json()["roles"]} == {
        "owner",
        "admin",
        "viewer",
    }


# ---------------------------------------------------------------------------
# E. Activity log enrichment
# ---------------------------------------------------------------------------


def test_activity_log_entries_carry_actor_object_label_and_summary(client, monkeypatch):
    _, org, owner_email = authed_org(client)
    website = create_website(client, org["id"])["website"]
    member_email = unique_email("member")
    _add_member(client, org["id"], member_email, role="viewer")
    _compute_risk(client, org["id"], website["id"])

    listing = client.get(f"/api/v1/organizations/{org['id']}/activity-log")
    assert listing.status_code == 200, listing.text
    entries = {item["action"]: item for item in listing.json()["items"]}

    added = entries["member.added"]
    assert added["actor_name"] == "Test User"
    assert added["actor_email"] == owner_email
    assert member_email in (added["object_label"] or "")
    assert added["summary"]["vi"] == f"Thêm thành viên {member_email} (Chỉ xem)"
    assert added["summary"]["en"] == f"Added member {member_email} (Viewer)"

    computed = entries["risk.computed"]
    assert computed["actor_email"] == owner_email
    assert "shop.example.com" in (computed["object_label"] or "")
    assert computed["summary"]["vi"] == "Đã tính điểm rủi ro: chưa đủ dữ liệu"
    assert computed["summary"]["en"] == "Computed risk score: insufficient data"
