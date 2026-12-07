"""Audit runner tests (Phase 5).

The runner is exercised directly against its own throwaway SQLite
database (not the API fixture), with a fake collector — except for
the Playwright-missing test, which uses the real
``PlaywrightCollector`` so the loud-failure path is real.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import Settings
from app.models import Base
from app.models.audit import AuditJob, AuditJobStatus, AuditPage
from app.models.identity import Organization
from app.models.website import Website, WebsiteStatus
from app.services import audit_runner
from tests.test_audits import (
    BrokenStartCollector,
    FakeCollector,
    NotImplementedStartCollector,
)


@pytest.fixture()
async def db(tmp_path):
    """A fresh SQLite database with one org, one verified website and
    a helper to create jobs. Yields (session, website, make_job)."""
    db_file = tmp_path / "runner.db"
    sync_engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(sync_engine)
    sync_engine.dispose()
    engine = create_async_engine(f"sqlite+aiosqlite:///{db_file}")
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as session:
        org = Organization(name="Acme", slug=f"acme-{uuid.uuid4().hex[:8]}")
        session.add(org)
        await session.flush()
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

        def make_job(status=AuditJobStatus.QUEUED, **overrides):
            job = AuditJob(
                organization_id=org.id,
                website_id=website.id,
                start_url="https://shop.example.com",
                config={"max_pages": 20, "max_depth": 2, "capture_screenshots": False},
                status=status,
            )
            for key, value in overrides.items():
                setattr(job, key, value)
            session.add(job)
            return job

        yield session, website, make_job
        await session.rollback()
    await engine.dispose()


async def _no_robots(base_url):
    return set()


def _settings(tmp_path):
    return Settings(
        storage_path=str(tmp_path / "storage"),
        audit_request_delay_seconds=0,
    )


async def test_runner_collects_pages_stores_evidence_and_completes(db, tmp_path, monkeypatch):
    session, _, make_job = db
    job = make_job()
    await session.commit()
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_settings(tmp_path), collector=FakeCollector()
    )
    assert result.status == AuditJobStatus.COMPLETED
    assert result.pages_collected == 4
    assert result.pages_failed == 0
    assert result.progress == 100
    assert result.started_at and result.finished_at
    pages = (await session.execute(select(AuditPage))).scalars().all()
    assert len(pages) == 4
    assert [p.url for p in sorted(pages, key=lambda p: p.order_index)] == [
        "https://shop.example.com/",
        "https://shop.example.com/cart",
        "https://shop.example.com/checkout",
        "https://shop.example.com/about",
    ]
    storage = tmp_path / "storage" / "audits" / str(job.id)
    assert (storage / "page-000.html").read_text().startswith("<html>")
    assert len(list(storage.iterdir())) == 4


async def test_runner_partial_failure_and_robots_disallow(db, tmp_path, monkeypatch):
    session, _, make_job = db
    job = make_job()
    await session.commit()

    # /about is disallowed by robots.txt: it must never be fetched,
    # and /checkout fails at fetch time: partial completion.
    async def _robots(base_url):
        return {"/about"}

    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _robots)
    collector = FakeCollector(fail_urls={"https://shop.example.com/checkout"})
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_settings(tmp_path), collector=collector
    )
    assert result.status == AuditJobStatus.PARTIALLY_COMPLETED
    assert result.pages_collected == 2  # home + cart only
    assert result.pages_failed == 1
    assert "https://shop.example.com/about" not in collector.fetched
    assert "https://shop.example.com/checkout" in collector.fetched


async def test_runner_all_pages_fail_is_failed(db, tmp_path, monkeypatch):
    session, _, make_job = db
    job = make_job()
    await session.commit()
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    result = await audit_runner.run_audit_job(
        session,
        job.id,
        settings=_settings(tmp_path),
        collector=FakeCollector(fail_urls={"https://shop.example.com/"}),
    )
    assert result.status == AuditJobStatus.FAILED
    assert result.failure_reason == "No page could be collected"
    assert result.pages_collected == 0
    assert result.pages_failed == 1


@pytest.mark.parametrize(
    "status", [WebsiteStatus.PENDING_VERIFICATION, WebsiteStatus.VERIFICATION_FAILED]
)
async def test_runner_unverified_website_is_scanned(db, tmp_path, monkeypatch, status):
    """2026-12-05 (Alan's decision): the runner no longer refuses
    unverified websites — a pending or failed-verification site is
    crawled like any other registered website."""
    session, website, make_job = db
    website.status = status
    job = make_job()
    await session.commit()
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    collector = FakeCollector()
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_settings(tmp_path), collector=collector
    )
    assert result.status == AuditJobStatus.COMPLETED
    assert result.pages_collected == 4
    assert len(collector.fetched) == 4


async def test_runner_cancelled_before_start_does_not_run(db, tmp_path, monkeypatch):
    session, _, make_job = db
    job = make_job(status=AuditJobStatus.CANCELLED)
    await session.commit()
    collector = FakeCollector()
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_settings(tmp_path), collector=collector
    )
    assert result.status == AuditJobStatus.CANCELLED
    assert result.pages_collected == 0
    assert collector.fetched == []


async def test_runner_missing_job_raises(db, tmp_path):
    session, _, _ = db
    with pytest.raises(ValueError, match="not found"):
        await audit_runner.run_audit_job(
            session, uuid.uuid4(), settings=_settings(tmp_path), collector=FakeCollector()
        )


async def test_runner_collector_start_failure_is_failed_not_stuck(db, tmp_path, monkeypatch):
    """2026-12-05: a collector whose start() raises used to escape
    the runner (only PlaywrightNotAvailableError was caught around
    __aenter__), leaving the job stuck RUNNING and 500ing the
    inline create request. The safety net must fail it with the
    exception as the reason."""
    session, _, make_job = db
    job = make_job()
    await session.commit()
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    monkeypatch.setattr(
        audit_runner.collector_module,
        "build_collector",
        lambda settings: BrokenStartCollector(),
    )
    result = await audit_runner.run_audit_job(session, job.id, settings=_settings(tmp_path))
    assert result.status == AuditJobStatus.FAILED
    assert "driver process exited" in (result.failure_reason or "")
    assert result.pages_collected == 0
    assert result.progress == 100
    assert result.finished_at is not None


async def test_runner_selector_loop_not_implemented_is_failed_not_stuck(db, tmp_path, monkeypatch):
    """2026-12-05 (Alan's traceback): a bare NotImplementedError
    from the driver start has an empty str() — the job must still
    end FAILED with a reason naming the exception, never stuck
    RUNNING."""
    session, _, make_job = db
    job = make_job()
    await session.commit()
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    monkeypatch.setattr(
        audit_runner.collector_module,
        "build_collector",
        lambda settings: NotImplementedStartCollector(),
    )
    result = await audit_runner.run_audit_job(session, job.id, settings=_settings(tmp_path))
    assert result.status == AuditJobStatus.FAILED
    assert "NotImplementedError" in (result.failure_reason or "")
    # The safety net must name the loop problem too (with the
    # --loop fix), not just the exception class.
    assert "Proactor" in (result.failure_reason or "")
    assert "playwright install chromium" not in (result.failure_reason or "")
    assert result.pages_collected == 0
    assert result.progress == 100
    assert result.finished_at is not None


async def test_runner_page_store_failure_is_failed_not_stuck(db, tmp_path, monkeypatch):
    """2026-12-05: store_page() used to be called unguarded in the
    crawl loop, so an evidence-write failure left the job stuck
    RUNNING. Here a file sits where the audits directory should be,
    so the very first store fails — the job must end FAILED with a
    reason, never RUNNING."""
    session, _, make_job = db
    job = make_job()
    await session.commit()
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    storage = tmp_path / "storage"
    storage.mkdir()
    (storage / "audits").write_text("not a directory")
    result = await audit_runner.run_audit_job(
        session, job.id, settings=_settings(tmp_path), collector=FakeCollector()
    )
    assert result.status == AuditJobStatus.FAILED
    assert result.failure_reason
    assert "Unexpected audit failure" in result.failure_reason
    assert result.progress == 100
    assert result.finished_at is not None


async def test_runner_real_collector_without_browser_fails_loudly(db, tmp_path, monkeypatch):
    """The real PlaywrightCollector (no monkeypatch) on a machine
    whose browser binaries are missing must fail the job with the
    install command — never a fake success."""
    session, _, make_job = db
    job = make_job()
    await session.commit()
    monkeypatch.setattr(audit_runner, "fetch_robots_txt", _no_robots)
    result = await audit_runner.run_audit_job(session, job.id, settings=_settings(tmp_path))
    # Either the browser is missing (expected in a bare VM) or it is
    # installed and the crawl fails on the unreachable example host —
    # both are real failures, never a fabricated completed audit.
    assert result.status == AuditJobStatus.FAILED
    assert result.pages_collected == 0
    assert result.failure_reason
