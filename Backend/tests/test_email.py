"""Email tests — real SMTP path with a fake server, no real mail.

``smtplib.SMTP`` is monkeypatched with a fake that records every
message, so the full register -> verify -> IPN receipt flow is
exercised without any network. The audit-completed notification is
covered at the service level with the runner's own database
fixture (the same pattern as ``test_audit_runner.py``).
"""

from __future__ import annotations

import re
import smtplib
import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.models import Base, EmailLog, EmailLogStatus
from app.models.audit import AuditJob, AuditJobStatus
from app.models.identity import Organization, OrganizationMember, Role, User
from app.models.reports import OrganizationSettings
from app.models.website import Website, WebsiteStatus
from app.services import audit_runner, email_service
from tests.conftest import (
    authed_org,
    buy_plan,
    enable_email,
    enable_sepay,
    register,
    unique_email,
)
from tests.test_audits import FakeCollector


class FakeSMTP:
    """A stand-in for ``smtplib.SMTP`` that records sent messages."""

    instances: list[FakeSMTP] = []
    fail_send: bool = False

    def __init__(self, *args, **kwargs):
        self.messages: list = []
        FakeSMTP.instances.append(self)

    def ehlo(self):
        return None

    def starttls(self):
        return None

    def login(self, username, password):
        return None

    def send_message(self, message):
        if FakeSMTP.fail_send:
            raise smtplib.SMTPException("simulated SMTP outage")
        self.messages.append(message)

    def quit(self):
        return None


@pytest.fixture(autouse=True)
def _reset_fake_smtp():
    FakeSMTP.instances.clear()
    FakeSMTP.fail_send = False
    yield
    FakeSMTP.instances.clear()


def _all_messages() -> list:
    return [m for instance in FakeSMTP.instances for m in instance.messages]


def _patch_smtp(monkeypatch):
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(smtplib, "SMTP_SSL", FakeSMTP)


# ---------------------------------------------------------------------------
# Template rendering.
# ---------------------------------------------------------------------------


def test_render_template_subject_body_and_language_fallback():
    subject, body = email_service.render_template(
        "verify", "vi", {"name": "Lan", "verify_url": "http://x/verify-email?token=abc"}
    )
    assert "Xác minh" in subject
    assert "Lan" in body
    assert "http://x/verify-email?token=abc" in body
    # Unknown language falls back to English.
    subject, _ = email_service.render_template(
        "verify", "fr", {"name": "Lan", "verify_url": "http://x"}
    )
    assert "Verify your email" in subject
    with pytest.raises(ValueError):
        email_service.render_template("no_such_template", "en", {})


def test_verification_url_points_at_frontend_route():
    settings = Settings(frontend_base_url="https://app.example.com/")
    url = email_service.verification_url(settings, "tok123")
    assert url == "https://app.example.com/verify-email?token=tok123"


def test_prod_rejects_dev_verification_hook():
    with pytest.raises(Exception):  # pydantic ValidationError
        Settings(
            env="prod",
            secret_key="a-real-secret-key-that-is-long-enough-1",
            dev_expose_verification_token=True,
        )


# ---------------------------------------------------------------------------
# Register / verify over HTTP.
# ---------------------------------------------------------------------------


def test_register_sends_verification_email_and_hides_dev_url(client, monkeypatch):
    enable_email(monkeypatch)
    _patch_smtp(monkeypatch)
    email = unique_email("verify")
    body = register(client, email)
    assert body["dev_verification_url"] is None
    messages = _all_messages()
    assert len(messages) == 1
    message = messages[0]
    assert message["To"] == email
    assert "verify" in message["Subject"].lower() or "Xác minh" in message["Subject"]
    text = message.get_content()
    assert "/verify-email?token=" in text
    assert "token=" in text


def test_register_smtp_failure_does_not_break_register(client, monkeypatch):
    enable_email(monkeypatch)
    _patch_smtp(monkeypatch)
    FakeSMTP.fail_send = True
    body = register(client, unique_email("smtpdown"))
    assert body["dev_verification_url"] is None
    # Registration succeeded even though the mail failed.
    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": body["user"]["email"], "password": "CorrectHorse123"},
    )
    # Unverified accounts cannot log in — but that is the 403 for
    # verification, not a 500 from the failed mail.
    assert login_response.status_code == 403


def test_register_without_email_keeps_dev_hook(client, monkeypatch):
    _patch_smtp(monkeypatch)
    body = register(client, unique_email("noemail"))
    assert body["dev_verification_url"] is not None
    assert body["dev_verification_url"].startswith("/api/v1/auth/verify-email?token=")
    assert _all_messages() == []


def test_verify_email_sends_confirmation_email(client, monkeypatch):
    enable_email(monkeypatch)
    _patch_smtp(monkeypatch)
    email = unique_email("confirm")
    register(client, email)
    assert len(_all_messages()) == 1
    token = re.search(r"token=([A-Za-z0-9_-]+)", _all_messages()[0].get_content()).group(1)
    response = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert response.status_code == 200
    messages = _all_messages()
    assert len(messages) == 2
    assert messages[1]["To"] == email
    assert (
        "verified" in messages[1]["Subject"].lower() or "xác minh" in messages[1]["Subject"].lower()
    )


# ---------------------------------------------------------------------------
# Payment receipt over HTTP (IPN path).
# ---------------------------------------------------------------------------


def test_ipn_paid_sends_receipt_email(client, monkeypatch):
    enable_sepay(monkeypatch)
    _patch_smtp(monkeypatch)
    client, org, owner_email = authed_org(client)
    # Enable email only now: registration above uses the dev
    # verification hook, which is hidden once email is configured.
    enable_email(monkeypatch)
    buy_plan(client, org["id"], "growth")
    messages = _all_messages()
    assert len(messages) == 1
    message = messages[0]
    assert message["To"] == owner_email
    assert "Growth" in message["Subject"]
    text = message.get_content()
    assert "799.000" in text  # Vietnamese thousands separator
    assert "TC" in text  # the txn ref


def test_ipn_paid_without_email_sends_nothing(client, monkeypatch):
    enable_sepay(monkeypatch)
    _patch_smtp(monkeypatch)
    client, org, _ = authed_org(client)
    buy_plan(client, org["id"], "growth")
    assert _all_messages() == []


# ---------------------------------------------------------------------------
# Audit-completed notification at the service level.
# ---------------------------------------------------------------------------


@pytest.fixture()
async def audit_db(tmp_path):
    """Fresh SQLite DB: one org, one owner, one verified website."""
    db_file = tmp_path / "email-audit.db"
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
        session.add(owner)
        await session.flush()
        session.add(OrganizationMember(organization_id=org.id, user_id=owner.id, role=Role.OWNER))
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
        settings_row = OrganizationSettings(
            organization_id=org.id,
            timezone="UTC",
            session_timeout_minutes=30,
            default_language="en",
            notify_audit_completed=True,
        )
        session.add(settings_row)
        job = AuditJob(
            organization_id=org.id,
            website_id=website.id,
            start_url="https://shop.example.com",
            config={"max_pages": 20, "max_depth": 2, "capture_screenshots": False},
            status=AuditJobStatus.QUEUED,
        )
        session.add(job)
        await session.commit()
        yield session, org, job, settings_row
        await session.rollback()
    await engine.dispose()


def _email_settings(tmp_path):
    return Settings(
        storage_path=str(tmp_path / "storage"),
        audit_request_delay_seconds=0,
        email_enabled=True,
        smtp_host="127.0.0.1",
        smtp_port=1025,
        smtp_from="noreply@trustcheckout.test",
        frontend_base_url="http://localhost:5173",
    )


async def _no_robots(base_url):
    return set()


async def test_audit_completed_sends_email_when_opted_in(audit_db, tmp_path, monkeypatch):
    session, _, job, _ = audit_db
    _patch_smtp(monkeypatch)
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_email_settings(tmp_path), collector=FakeCollector()
    )
    assert result.status == AuditJobStatus.COMPLETED
    messages = _all_messages()
    assert len(messages) == 1
    assert messages[0]["To"] == "owner@example.com"
    assert "shop.example.com" in messages[0].get_content()
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].template == "audit_completed"
    assert logs[0].status == EmailLogStatus.SENT


async def test_audit_completed_sends_nothing_when_opted_out(audit_db, tmp_path, monkeypatch):
    session, _, job, settings_row = audit_db
    settings_row.notify_audit_completed = False
    await session.commit()
    _patch_smtp(monkeypatch)
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_email_settings(tmp_path), collector=FakeCollector()
    )
    assert result.status == AuditJobStatus.COMPLETED
    assert _all_messages() == []
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert logs == []


async def test_send_email_records_failed_log_on_smtp_error(audit_db, tmp_path, monkeypatch):
    session, org, _, _ = audit_db
    _patch_smtp(monkeypatch)
    FakeSMTP.fail_send = True
    settings = _email_settings(tmp_path)
    sent = await email_service.send_email(
        session,
        settings,
        to="owner@example.com",
        template="verify",
        language="en",
        context={"name": "Owner", "verify_url": "http://localhost:5173/verify-email?token=x"},
        organization_id=org.id,
    )
    assert sent is False
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert len(logs) == 1
    assert logs[0].status == EmailLogStatus.FAILED
    assert logs[0].error and "simulated SMTP outage" in logs[0].error
    assert logs[0].recipient == "owner@example.com"


async def test_send_email_does_nothing_when_not_configured(audit_db, tmp_path, monkeypatch):
    session, org, _, _ = audit_db
    _patch_smtp(monkeypatch)
    settings = Settings(storage_path=str(tmp_path / "storage"))
    assert settings.email_configured() is False
    sent = await email_service.send_email(
        session,
        settings,
        to="owner@example.com",
        template="verify",
        language="en",
        context={"name": "Owner", "verify_url": "http://x"},
        organization_id=org.id,
    )
    assert sent is False
    assert _all_messages() == []
    logs = (await session.execute(select(EmailLog))).scalars().all()
    assert logs == []
