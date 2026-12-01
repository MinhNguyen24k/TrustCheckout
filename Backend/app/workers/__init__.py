"""Background workers package (Phase 4).

Long-running work runs here, enqueued through Redis with RQ
(decision recorded in docs/decisions/phase4-data-management.md):
``app.workers.import_worker`` processes CSV imports. Start it with
``python -m app.workers.import_worker`` (or ``rq worker imports``).
When Redis is unreachable at enqueue time, the API runs the same
worker function synchronously in-process via FastAPI BackgroundTasks.
"""
