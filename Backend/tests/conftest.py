"""Shared test fixtures — Phase 2.

No live PostgreSQL or Redis is required. Tests run against a fresh
file-based SQLite database per test (aiosqlite for the app, a sync
engine only for DDL). Each test gets a fresh schema and the app's
``get_db`` dependency is overridden with a session bound to that test
database, so every HTTP call exercises the real routers, services and
SQLAlchemy models.
"""

from __future__ import annotations

import asyncio
import os
import tempfile

os.environ.setdefault("ENV", "dev")
os.environ.setdefault("SECRET_KEY", "test-only-not-a-real-secret-key-32b")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")
os.environ.setdefault("DEV_EXPOSE_VERIFICATION_TOKEN", "true")
# Uploaded CSVs land in a throwaway directory per test run, never in
# the repository's storage/ folder.
os.environ.setdefault("STORAGE_PATH", tempfile.mkdtemp(prefix="tc-uploads-"))

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import get_db
from app.main import create_app
from app.models import Base


@pytest.fixture()
def client(tmp_path):
    db_file = tmp_path / "test.db"
    sync_engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()

    async_engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)

    async def _override_get_db():
        async with factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()
    asyncio.run(async_engine.dispose())


# ---------------------------------------------------------------------------
# Helpers shared by the Phase 2 test modules.
# ---------------------------------------------------------------------------

_counter = [0]


def unique_email(prefix: str = "user") -> str:
    _counter[0] += 1
    return f"{prefix}{_counter[0]}@example.com"


def register(client: TestClient, email: str, password: str = "CorrectHorse123") -> dict:
    response = client.post(
        "/api/v1/auth/register",
        json={"name": "Test User", "email": email, "password": password},
    )
    assert response.status_code == 201, response.text
    return response.json()


def verify(client: TestClient, dev_url: str) -> dict:
    token = dev_url.split("token=", 1)[1]
    response = client.post("/api/v1/auth/verify-email", json={"token": token})
    assert response.status_code == 200, response.text
    return response.json()


def register_verified(client: TestClient, email: str, password: str = "CorrectHorse123") -> dict:
    body = register(client, email, password)
    assert body["dev_verification_url"], "dev verification URL must be exposed in tests"
    verify(client, body["dev_verification_url"])
    return body


def login(client: TestClient, email: str, password: str = "CorrectHorse123") -> dict:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def login_as(client: TestClient, email: str, password: str = "CorrectHorse123") -> TestClient:
    """Register + verify + login; the client's cookie jar then holds the
    session, so later calls are authenticated as this user."""
    register_verified(client, email, password)
    login(client, email, password)
    return client


def seed_member(tmp_path, org_id: str, email: str, role: str) -> None:
    """Insert a membership row straight into the test DB, bypassing
    the API. Batch #14: the API no longer assigns the deprecated
    Analyst role, but existing analyst memberships still carry its
    permissions — the permission tests for that role seed one this
    way instead of posting to /members (which now answers 422)."""
    import uuid

    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models.identity import OrganizationMember, Role, User

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(engine) as session:
        user = session.execute(select(User).where(User.email == email)).scalar_one()
        session.add(
            OrganizationMember(
                organization_id=uuid.UUID(org_id),
                user_id=user.id,
                role=Role(role),
            )
        )
        session.commit()
    engine.dispose()


def create_org(client: TestClient, name: str = "Acme Corp") -> dict:
    response = client.post("/api/v1/organizations", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()


def authed_org(client: TestClient, email: str | None = None) -> tuple[TestClient, dict, str]:
    """A logged-in user who owns one organization.
    Returns (client, org, owner_email) so tests can log back in as the owner."""
    email = email or unique_email("owner")
    login_as(client, email)
    return client, create_org(client), email


def create_website(client: TestClient, org_id: str, url: str = "https://shop.example.com") -> dict:
    """Create a website in the caller's org; returns the create response
    (``{"website": ..., "verification": ...}``)."""
    response = client.post(
        f"/api/v1/organizations/{org_id}/websites",
        json={"name": "Shop", "url": url},
    )
    assert response.status_code == 201, response.text
    return response.json()


# ---------------------------------------------------------------------------
# Email helpers — SMTP with a fake server, no real mail.
# ---------------------------------------------------------------------------


def enable_email(monkeypatch) -> None:
    """Point the app at a (fake) SMTP server for this test.

    ``Settings`` is built fresh per request, so ``setenv`` takes
    effect on the next HTTP call. Tests monkeypatch ``smtplib.SMTP``
    with a fake, so nothing ever leaves the process.
    """
    monkeypatch.setenv("EMAIL_ENABLED", "true")
    monkeypatch.setenv("SMTP_HOST", "127.0.0.1")
    monkeypatch.setenv("SMTP_PORT", "1025")
    monkeypatch.setenv("SMTP_FROM", "noreply@trustcheckout.test")
    monkeypatch.setenv("FRONTEND_BASE_URL", "http://localhost:5173")


# ---------------------------------------------------------------------------
# Billing helpers — SePay only (since 2026-12-03; VNPay and PayOS
# were removed). Test settings, simulated webhook, no real money.
# ---------------------------------------------------------------------------

TEST_SEPAY_WEBHOOK_SECRET = "test-sepay-webhook-secret"
TEST_SEPAY_BANK_CODE = "970418"  # BIDV BIN (also the VietQR bank id).
TEST_SEPAY_BANK_NAME = "BIDV"
TEST_SEPAY_ACCOUNT_NUMBER = "1234567890"
TEST_SEPAY_ACCOUNT_HOLDER = "NGUYEN VAN A"

_SEPAY_TEST_ENV = {
    "SEPAY_WEBHOOK_SECRET": TEST_SEPAY_WEBHOOK_SECRET,
    "SEPAY_BANK_CODE": TEST_SEPAY_BANK_CODE,
    "SEPAY_BANK_NAME": TEST_SEPAY_BANK_NAME,
    "SEPAY_ACCOUNT_NUMBER": TEST_SEPAY_ACCOUNT_NUMBER,
    "SEPAY_ACCOUNT_HOLDER": TEST_SEPAY_ACCOUNT_HOLDER,
}


def enable_sepay(monkeypatch) -> None:
    """Point the app at fake SePay settings for this test.

    ``Settings`` is built fresh per request, so ``setenv`` takes
    effect on the next HTTP call. The values are test-only; no real
    SePay account exists in this environment.
    """
    for key, value in _SEPAY_TEST_ENV.items():
        monkeypatch.setenv(key, value)


def sign_sepay_webhook(
    raw_body: bytes, timestamp: int, secret: str = TEST_SEPAY_WEBHOOK_SECRET
) -> str:
    """Sign a raw webhook body exactly the way SePay signs it."""
    from app.services import sepay

    return sepay.sign_webhook(timestamp, raw_body, secret)


def simulate_sepay_webhook(client: TestClient, order: dict, **overrides) -> dict:
    """Send a signed SePay webhook for ``order`` (as returned by
    create order).

    The signature covers the RAW body bytes, so the payload is
    serialised once and the exact bytes are posted with
    ``content=``. Extra ``overrides`` replace individual webhook
    fields (``transferAmount``, ``code``, ``content``), the
    ``timestamp`` or the ``signature`` so negative cases can be
    exercised. Returns the parsed ``{"success": ..., "code": ...,
    "message": ...}`` body.
    """
    import json
    import time

    payload = {
        "id": 123456789,
        "gateway": "BIDV",
        "transactionDate": "2026-12-03 10:00:00",
        "accountNumber": TEST_SEPAY_ACCOUNT_NUMBER,
        "subAccount": "",
        "code": order["sepay_payment_code"],
        "content": order["sepay_transfer_content"],
        "transferType": "in",
        "transferAmount": order["amount_vnd"],
        "accumulated": order["amount_vnd"],
        "referenceCode": "SB123456789",
        "description": "",
    }
    payload.update({k: v for k, v in overrides.items() if k not in ("timestamp", "signature")})
    raw_body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    timestamp = overrides.get("timestamp", int(time.time()))
    signature = overrides.get("signature", sign_sepay_webhook(raw_body, timestamp))
    response = client.post(
        "/api/v1/billing/sepay/webhook",
        content=raw_body,
        headers={
            "Content-Type": "application/json",
            "X-SePay-Signature": signature,
            "X-SePay-Timestamp": str(timestamp),
        },
    )
    assert response.status_code == 200, response.text
    return response.json()


def buy_plan(
    client: TestClient,
    org_id: str,
    plan_code: str,
    confirm_plan_change: bool = False,
    billing_period: str = "monthly",
) -> dict:
    """Buy a plan through the real flow: order -> signed SePay
    webhook -> Active.

    Sets the test SePay settings in ``os.environ`` for the duration
    of the call (restored afterwards), so callers do not need to
    enable SePay first. Returns the created order (status ``paid``
    after the simulated webhook).
    """
    previous = {key: os.environ.get(key) for key in _SEPAY_TEST_ENV}
    os.environ.update(_SEPAY_TEST_ENV)
    try:
        response = client.post(
            f"/api/v1/organizations/{org_id}/billing/orders",
            json={
                "plan_code": plan_code,
                "provider": "sepay",
                "billing_period": billing_period,
                "confirm_plan_change": confirm_plan_change,
            },
        )
        assert response.status_code == 201, response.text
        order = response.json()
        body = simulate_sepay_webhook(client, order)
        assert body == {"success": True}, body
        return order
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def set_free_plan_process_mining_level(tmp_path, level: int) -> None:
    """Set the Free plan's Process Mining premium level in the test DB.

    Batch 26.44: the level gates only the NEW premium features
    (1 none, 2 tracking + alerts, 3 + segments/step config/
    simulation, 4 + remediation/dark-pattern impact); the
    existing mining views work at every level. Tests raise the
    level here instead of buying a plan.
    """
    from sqlalchemy import select
    from sqlalchemy.orm import Session

    from app.models.billing import Plan

    engine = create_engine(f"sqlite:///{tmp_path / 'test.db'}")
    with Session(engine) as session:
        plan = session.execute(select(Plan).where(Plan.code == "free")).scalar_one_or_none()
        if plan is None:
            plan = Plan(
                code="free",
                name="Free",
                price_monthly_vnd=0,
                price_yearly_vnd=0,
                max_websites=1,
                max_audits_per_month=None,
                max_browser_scans_per_month=5,
                max_organizations=1,
                description="Try TrustCheckout for free.",
                features=[],
                is_sample=True,
                process_mining_level=level,
            )
            session.add(plan)
        else:
            plan.process_mining_level = level
        session.commit()
    engine.dispose()
