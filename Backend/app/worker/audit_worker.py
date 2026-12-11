"""TrustCheckout audit worker (Phase 5).

The RQ worker process. It listens on the ``audits`` queue and runs
one audit job at a time:

    python -m app.worker.audit_worker            # listen on the queue
    python -m app.worker.audit_worker --burst    # drain the queue, then exit
    python -m app.worker.audit_worker --job-id <uuid>
                                                 # run one job now, then exit

``run_audit_job_task`` is the RQ job function: RQ imports it by
reference (``app.worker.audit_worker.run_audit_job_task``), so it must
stay importable with no arguments besides the job id string. It is a
plain sync function because RQ workers are sync; it drives the async
runner with ``asyncio.run`` and its own database session (the worker
is a separate process from the API, so it cannot reuse a request
session).

At startup the worker checks Playwright availability and logs a
clear warning when the browser is missing — jobs then fail with the
same message instead of dying silently in the queue.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import uuid

from app.core.config import get_settings
from app.core.database import get_session_factory
from app.core.event_loop import windows_proactor_loop_factory
from app.services.audit_collector import check_playwright_available
from app.services.audit_runner import run_audit_job

logger = logging.getLogger(__name__)


async def _run_one(job_id: uuid.UUID) -> dict:
    settings = get_settings()
    factory = get_session_factory(settings)
    async with factory() as session:
        job = await run_audit_job(session, job_id, settings=settings)
        return {
            "job_id": str(job.id),
            "status": job.status.value,
            "pages_collected": job.pages_collected,
            "pages_failed": job.pages_failed,
            "failure_reason": job.failure_reason,
        }


def run_audit_job_task(job_id: str) -> dict:
    """RQ job function. Returns a small summary dict (RQ stores the
    result); a missing job row is reported, not raised, so RQ does not
    retry a job that can never succeed."""
    try:
        parsed = uuid.UUID(job_id)
    except ValueError:
        return {"job_id": job_id, "status": "failed", "failure_reason": "Invalid job id"}
    try:
        # 2026-12-05: ProactorEventLoop on Windows — the default
        # loop can be a Selector loop, which cannot start
        # Playwright's driver subprocess (NotImplementedError).
        # Pass the factory itself: asyncio.Runner calls it with no
        # arguments and uses the returned instance as the loop.
        return asyncio.run(_run_one(parsed), loop_factory=windows_proactor_loop_factory)
    except ValueError as exc:
        return {"job_id": job_id, "status": "failed", "failure_reason": str(exc)}


def main(argv: list[str] | None = None) -> int:
    from app.core.logging import configure_logging

    settings = get_settings()
    configure_logging(settings.log_level)
    parser = argparse.ArgumentParser(description="TrustCheckout audit worker")
    parser.add_argument("--job-id", default=None, help="Run one audit job and exit")
    parser.add_argument("--burst", action="store_true", help="Drain the queue once, then exit")
    args = parser.parse_args(argv)

    if args.job_id:
        result = run_audit_job_task(args.job_id)
        logger.info("Audit job finished: %s", result)
        return 0 if result["status"] in {"completed", "partially_completed"} else 1

    if not settings.redis_url:
        # Batch 26.73: blank REDIS_URL = audit worker not enabled.
        # Listening on a queue that cannot exist would only crash
        # inside redis-py; say what to set instead. (--job-id above
        # still works without Redis: it runs one job directly.)
        logger.error(
            "REDIS_URL is blank, so the audit worker is not enabled in this "
            "environment. Set REDIS_URL (e.g. redis://localhost:6379/0, or "
            "redis://redis:6379/0 in Docker Compose) to run the queue worker."
        )
        return 2

    ok, detail = asyncio.run(
        check_playwright_available(), loop_factory=windows_proactor_loop_factory
    )
    if ok:
        logger.info("Playwright check: %s", detail)
    else:
        logger.warning("Playwright check FAILED: %s", detail)

    import redis as redis_lib
    from rq import Queue, Worker

    connection = redis_lib.Redis.from_url(settings.redis_url)
    queue = Queue(settings.audit_queue_name, connection=connection)
    logger.info(
        "Audit worker listening on queue %r (Redis %s)",
        settings.audit_queue_name,
        settings.redis_url,
    )
    worker = Worker([queue], connection=connection)
    worker.work(burst=args.burst)
    return 0


if __name__ == "__main__":
    sys.exit(main())
