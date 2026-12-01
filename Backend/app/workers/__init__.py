"""Background workers package (Phase 1 skeleton).

Long-running work (Playwright audit, CSV import, Process Mining,
report generation) runs here, enqueued through Redis. The queue
technology decision (Celery vs RQ/ARQ) is still open in Phase 0,
Section M — do not add a worker framework here until that decision
is made in Phase 1/2. No worker exists yet.
"""
