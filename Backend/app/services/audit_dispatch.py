"""Audit job dispatch (Phase 5).

Two execution paths, chosen at dispatch time — never silently:

- **RQ** (``execution_mode="rq"``): when Redis is reachable, the job
  is enqueued on the ``audits`` RQ queue and the API returns 202
  immediately. The worker (``app.worker.audit_worker``) picks it up.
  This is the production path.
- **Inline** (``execution_mode="inline"``): when Redis is *not*
  reachable, the audit runs in the API process as a background
  ``asyncio`` task, in a session of its own. The create request
  returns 202 immediately — the frontend polls ``GET /audits``
  for progress — so a real crawl (minutes) never hits the
  frontend's request timeout. This is still a local-dev fallback
  only: it exists so a developer can exercise the whole audit
  flow with no Redis and no worker running. It is labelled on
  the job row itself.

  2026-12-05: the inline path used to ``await`` the whole crawl
  inside the create request. A real 20-page crawl takes minutes
  while the frontend gives up after 15 s (axios timeout), so the
  UI showed "request timeout" even though the crawl was still
  running — and a retry click then hit the Free 1/1 quota with a
  403, because the still-running first job already counted. The
  background task fixes both: POST returns 202 in milliseconds
  and the list shows the job running with pages growing.

  A server shutdown mid-crawl can abandon an in-flight inline
  job (it stays RUNNING in the database), the same as before —
  the RQ path is the one that survives restarts.

The dispatch decision is made per job, so a deployment that gains
Redis mid-flight starts using the worker for new jobs without a
restart or a config change.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings
from app.models.audit import AuditJob
from app.services.audit_runner import run_audit_job

logger = logging.getLogger(__name__)

# Background inline tasks are kept in a module-level set: asyncio
# only holds weak references to tasks, so a task created with
# create_task and then dropped can disappear mid-crawl. Entries
# are discarded by the done-callback when the task finishes.
_inline_tasks: set[asyncio.Task[None]] = set()


def _inline_session_factory(db: AsyncSession) -> async_sessionmaker[AsyncSession]:
    """A session factory bound to the same engine as the request
    session, so the background task reads and writes the same
    database. The request session itself cannot be reused: it is
    closed when the response returns, and an AsyncSession must
    not be shared across tasks."""
    return async_sessionmaker(db.bind, class_=AsyncSession, expire_on_commit=False)


async def _run_inline_job(
    factory: async_sessionmaker[AsyncSession], job_id: uuid.UUID, settings: Settings
) -> None:
    """Background wrapper for an inline audit. Opens its own
    session (the worker pattern in ``app.worker.audit_worker``)
    and runs the job to completion. Never raises: ``run_audit_job``
    records crawl failures on the job row and only raises for a
    missing job row, and even that is logged here instead of
    dying silently — a background task has no caller to report
    to."""
    try:
        async with factory() as session:
            await run_audit_job(session, job_id, settings=settings)
    except Exception:
        logger.exception("Inline audit job %s failed unexpectedly", job_id)


async def _redis_reachable(settings: Settings) -> bool:
    """True when a Redis PING succeeds within ~2 seconds. Runs the
    blocking client in a thread so the event loop is not stalled.
    A blank REDIS_URL (batch 26.73) means no audit worker is enabled
    here, so the job goes inline without pinging anything."""
    if not settings.redis_url:
        return False

    def _ping() -> bool:
        import redis as redis_lib

        client = redis_lib.Redis.from_url(
            settings.redis_url, socket_connect_timeout=2.0, socket_timeout=2.0
        )
        try:
            return bool(client.ping())
        except Exception:
            return False
        finally:
            client.close()

    return await asyncio.to_thread(_ping)


def _enqueue_rq(settings: Settings, job_id: uuid.UUID) -> None:
    """Enqueue the job on the RQ queue. Raises on failure so the
    caller can fall back to inline execution."""
    import redis as redis_lib
    from rq import Queue, Retry

    from app.worker.audit_worker import run_audit_job_task

    connection = redis_lib.Redis.from_url(settings.redis_url)
    queue = Queue(settings.audit_queue_name, connection=connection)
    queue.enqueue(
        run_audit_job_task,
        str(job_id),
        job_timeout=settings.audit_job_timeout_seconds,
        retry=Retry(max=2, interval=[60, 300]),
    )


async def dispatch_audit_job(db: AsyncSession, job: AuditJob, *, settings: Settings) -> str:
    """Dispatch ``job`` and return its execution mode ("rq" or
    "inline"). The mode is stored on the job row. The inline path
    only schedules the crawl — it never awaits it, so the caller
    returns 202 immediately and the job's progress is observed
    by polling."""
    if await _redis_reachable(settings):
        try:
            await asyncio.to_thread(_enqueue_rq, settings, job.id)
        except Exception:
            pass
        else:
            job.execution_mode = "rq"
            await db.commit()
            await db.refresh(job)
            return "rq"
    # No Redis (or enqueue failed): run it here, in the background.
    job.execution_mode = "inline"
    await db.commit()
    await db.refresh(job)
    task = asyncio.create_task(_run_inline_job(_inline_session_factory(db), job.id, settings))
    _inline_tasks.add(task)
    task.add_done_callback(_inline_tasks.discard)
    return "inline"
