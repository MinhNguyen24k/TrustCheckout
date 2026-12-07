"""MCP test setup — Phase 12.

Runs against the same throwaway-SQLite-per-test setup as the Backend
suite, and reuses the Backend fixtures (the Phase 9/10 end-to-end
fixture: a Phase 6 audit with 10 findings over 4 pages, and the
10-case / 30-event CSV import). The ``seed`` fixture additionally
computes a risk assessment, confirms two findings, generates
recommendations and a management-summary report, then builds an
authenticated :class:`McpContext` for the org owner — so every MCP
test asserts against real values, never invented ones.

The directory is named ``mcp_tests`` (not ``tests``) on purpose:
the Backend package already has a ``tests`` namespace, and a second
one on ``sys.path`` would shadow ``tests.conftest`` when the Backend
test helpers are imported below.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

# Backend first: `tests.*` must resolve to Backend/tests, not this dir.
# (Inline paths, not assignments, so ruff E402 stays silent here —
# the same pattern as Backend/tests/conftest.py.)
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Backend"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "MCP"))

os.environ.setdefault("ENV", "dev")
os.environ.setdefault("SECRET_KEY", "test-only-not-a-real-secret-key-32b")
os.environ.setdefault("DATABASE_URL", "sqlite+aiosqlite://")
os.environ.setdefault("DEV_EXPOSE_VERIFICATION_TOKEN", "true")
os.environ.setdefault("STORAGE_PATH", tempfile.mkdtemp(prefix="tc-mcp-uploads-"))
# Fake SePay settings (Phase B): the seed fixture buys Growth so
# MCP tests that create a second website or audit are not blocked by
# the Free plan's quotas (1 website, 1 audit/month).
os.environ.setdefault("SEPAY_WEBHOOK_SECRET", "test-sepay-webhook-secret")
os.environ.setdefault("SEPAY_BANK_CODE", "970418")
os.environ.setdefault("SEPAY_BANK_NAME", "BIDV")
os.environ.setdefault("SEPAY_ACCOUNT_NUMBER", "1234567890")
os.environ.setdefault("SEPAY_ACCOUNT_HOLDER", "NGUYEN VAN A")

import pytest
from app.core.config import get_settings
from app.core.database import get_db
from app.main import create_app
from app.models import Base
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from server.context import McpEnvironment, build_context


@pytest.fixture()
def test_db(tmp_path):
    db_file = tmp_path / "test.db"
    sync_engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    async_engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(async_engine, class_=AsyncSession, expire_on_commit=False)
    yield db_file, factory
    asyncio.run(async_engine.dispose())


@pytest.fixture()
def client(test_db):
    _, factory = test_db

    async def _override_get_db():
        async with factory() as session:
            yield session

    app = create_app()
    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
async def seed(client, test_db, monkeypatch):
    """Full real fixture + an authenticated McpContext for the owner.

    Returns a dict: client, org, website, job, dataset, risk, report,
    owner_email, token, ctx (McpContext), env (McpEnvironment),
    factory, db_file.
    """
    from tests.test_recommendations import _confirm_findings
    from tests.test_risk import _setup

    _, factory = test_db
    org, website, job, dataset, owner_email = _setup(client, monkeypatch)

    # Phase B: the seed org gets Growth (real flow: order + signed
    # SePay webhook) so later tests may create a second website or
    # audit.
    from tests.conftest import buy_plan

    buy_plan(client, org["id"], "growth")

    risk_response = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/risk/compute",
        json={},
    )
    assert risk_response.status_code == 201, risk_response.text
    risk = risk_response.json()

    _confirm_findings(client, org["id"], {"PR-01", "SC-01"})

    recs_response = client.post(
        f"/api/v1/organizations/{org['id']}/websites/{website['id']}/recommendations/generate",
        json={},
    )
    assert recs_response.status_code == 201, recs_response.text
    recs = recs_response.json()
    assert len(recs["created"]) == 7, recs

    report_response = client.post(
        f"/api/v1/organizations/{org['id']}/reports",
        json={"report_type": "management_summary", "website_id": website["id"]},
    )
    assert report_response.status_code == 201, report_response.text
    report = report_response.json()

    # Log back in as the owner (the fixture helpers leave the client
    # authenticated as the owner already, but be explicit) and take
    # the real access JWT out of the cookie jar.
    from tests.conftest import login

    login(client, owner_email)
    token = client.cookies.get("tc_access")
    assert token, "tc_access cookie must be set after login"

    settings = get_settings()
    env = McpEnvironment(settings=settings, session_factory=factory, startup_token=token)
    ctx = await build_context(env)
    return {
        "client": client,
        "org": org,
        "website": website,
        "job": job,
        "dataset": dataset,
        "risk": risk,
        "recs": recs,
        "report": report,
        "owner_email": owner_email,
        "token": token,
        "ctx": ctx,
        "env": env,
        "factory": factory,
        "db_file": test_db[0],
    }
