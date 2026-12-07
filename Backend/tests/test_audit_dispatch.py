"""Audit dispatch tests (Phase 5).

The two execution paths are both exercised against the real API:
- Redis up → the job is enqueued on the RQ ``audits`` queue (a
  fakeredis stand-in for a real Redis server; no server is needed)
  and the API returns 202 with the job still queued.
- Redis up but enqueue fails → the dispatch falls back to the inline
  runner instead of losing the job.
- Redis down → inline (covered by tests/test_audits.py).
"""

from __future__ import annotations

import fakeredis
import pytest
from rq import Queue

from app.services import audit_dispatch
from tests.conftest import authed_org
from tests.test_audits import FakeCollector, _audits_url, _verified_website, _wait_for_job


@pytest.fixture()
def fake_redis(monkeypatch):
    fake = fakeredis.FakeRedis()
    monkeypatch.setattr("redis.Redis.from_url", lambda url, **kwargs: fake)
    return fake


async def test_dispatch_enqueues_on_rq_when_redis_is_up(client, monkeypatch, fake_redis):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)

    async def _redis_up(settings):
        return True

    monkeypatch.setattr(audit_dispatch, "_redis_reachable", _redis_up)
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["execution_mode"] == "rq"
    assert body["job"]["status"] == "queued"  # the worker has not run it

    queue = Queue("audits", connection=fake_redis)
    assert queue.count == 1
    job = queue.jobs[0]
    assert job.func_name == "app.worker.audit_worker.run_audit_job_task"
    assert job.args == (body["job"]["id"],)


async def test_dispatch_falls_back_to_inline_when_enqueue_fails(client, monkeypatch, fake_redis):
    _, org, _ = authed_org(client)
    website = _verified_website(client, org["id"], monkeypatch=monkeypatch)

    async def _redis_up(settings):
        return True

    def _enqueue_fails(settings, job_id):
        raise ConnectionError("Redis died between ping and enqueue")

    monkeypatch.setattr(audit_dispatch, "_redis_reachable", _redis_up)
    monkeypatch.setattr(audit_dispatch, "_enqueue_rq", _enqueue_fails)
    monkeypatch.setattr(
        "app.services.audit_collector.build_collector", lambda settings: FakeCollector()
    )
    response = client.post(_audits_url(org["id"], website["id"]), json={})
    assert response.status_code == 202, response.text
    body = response.json()
    assert body["execution_mode"] == "inline"
    # The inline crawl now runs in the background (2026-12-05):
    # POST returns 202 while the job is still running.
    job = _wait_for_job(client, org["id"], website["id"], body["job"]["id"])
    assert job["status"] == "completed"
    assert Queue("audits", connection=fake_redis).count == 0
