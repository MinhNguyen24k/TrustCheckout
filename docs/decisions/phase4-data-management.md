# Decision record — Phase 4 Data Management

Date: 2026-12-01. Status: implemented (Phase 4). Source of truth for
the API shape is `API_CONTRACT_PHASE4.md`; this file records the
*why* behind the choices.

## 1. Background jobs: RQ, not Celery

- RQ (`rq>=1.15,<2`, Redis-backed, queue name `imports`) was
  chosen over Celery. The Phase 0 open decision (Celery vs RQ) is
  settled for Phase 4 as RQ: the only background job is the CSV
  import, which needs enqueue + run + mark-done and nothing else —
  no periodic scheduling, no chains, no routing, no result backend
  beyond the job row itself. Celery would add a second broker
  dependency and a heavier worker for no Phase 4 benefit.
- Worker entrypoint: `app/workers/import_worker.py`, function
  `process_import_job(job_id)` (with an injectable `db` session
  for tests). Started with `python -m app.workers.import_worker`
  (the `worker` service in `Infra/docker-compose.yml`) or the
  `rq worker imports` CLI — the function is importable at
  `app.workers.import_worker.process_import_job`.
- **Synchronous fallback (decided):** if Redis is unreachable at
  enqueue time, the API does NOT fail the confirm. It logs a
  warning and runs the same worker function in-process via FastAPI
  `BackgroundTasks`. Same code path, same result; the only
  difference is where it executes. Rationale: a down Redis must
  not block a demo/local import, and the fallback is explicitly
  visible in logs. In production the worker service should be
  running, so the fallback is the exception, not the norm.
- The worker never raises for a bad file: it marks the job
  `failed` with `error_message` and returns a status dict, so RQ
  does not retry a deterministically bad import forever.

## 2. Validation policy: quarantine, don't reject

- Bad rows are quarantined: valid rows are imported, bad rows are
  listed as `ValidationError` rows and counted in the
  `DataQualityReport`. The file is never rejected wholesale for
  containing bad rows, and no bad row is silently discarded
  (Workflow 5 rule: "Do not silently discard invalid records").
- A mapping that misses a REQUIRED canonical field
  (`case_id`, `activity`, `timestamp`) is a 400 reject — there is
  no valid import without them.
- Zero valid rows → the job ends `failed` with a report showing
  `valid_rows: 0` (both at mapping dry-run and in the worker).

## 3. CSV parsing: stdlib `csv`, no pandas (yet)

- Parsing is Python's stdlib `csv`, streaming row-by-row
  (`csv.DictReader`), in `app/services/data_quality.py`. Reasons:
  deterministic behaviour, low memory on a 10 MB / 100k-row file,
  no extra dependency for a job that is just column mapping +
  timestamp parsing. Pandas is deferred: it becomes justified in
  Phase 7/8 if analytics needs vectorised operations over events.
  The validation logic is pure (no DB, no HTTP) so it can be
  swapped without touching the API.
- Limits: `.csv` only, max 10 MB, max 100,000 rows, UTF-8 or
  UTF-8-SIG, else 400 with a clear `validation_error` message.
  Duplicate header columns and an empty file are also 400s.

## 4. Canonical schema and `event_id`

- Canonical fields: `event_id`, `case_id`, `activity`,
  `timestamp`, `page_url` (optional), `resource` (optional),
  `attributes` (optional). `case_id`, `activity`, `timestamp` are
  REQUIRED in every mapping; `event_id` is optional.
- `event_id` unmapped or empty → deterministic
  `row-{dataset_id}-{row_number}` (row_number is the 1-based data
  row). Deterministic, so a rerun generates the same ids.
- Duplicate `event_id` inside one file → `duplicate_event_id`
  error on the later row; the first occurrence wins (the later
  row is quarantined, not imported).
- Timestamps: ISO 8601 (Python 3.11+ `fromisoformat`, `Z`
  included), `%Y-%m-%d %H:%M:%S`, `%d/%m/%Y %H:%M`, and epoch
  seconds — all normalised to UTC. Naive values are read as UTC
  (documented contract, matching the Phase 2 `ensure_aware` rule).
- Out-of-order timestamps per `case_id` are a WARNING counted in
  `out_of_order_events`; those rows are still valid and imported.
- `missing_by_field` counts missing values for the REQUIRED
  fields only (`case_id`/`activity`/`timestamp`) — those are the
  fields whose absence is a data-quality problem. Empty optional
  fields are normal, not missing data.
- `attributes`: a JSON object is stored as-is; plain (non-JSON)
  text is stored as `{"raw": <value>}`; a JSON value that is not
  an object is an `invalid_type` error. That is the only
  `invalid_type` trigger in Phase 4.

## 5. Storage: local adapter, never the database

- `app/core/storage.py` — `LocalStorageAdapter`, root from
  `STORAGE_PATH` (default `Infra/storage`, resolved against the
  repository root so it works from any working directory; in
  Compose it is `/data/storage`, a named volume shared by backend
  and worker). Files live at
  `datasets/<website_id>/<job_id>/<filename>`. The database stores
  only the relative `stored_path`.
- The adapter is the storage boundary: an S3-compatible adapter
  can be added behind the same interface later without touching
  services. Path traversal is rejected (`..` escapes outside the
  root raise `ValueError`).

## 6. Mapping snapshot + idempotent reruns

- `import_jobs` carries two mapping references: `mapping_id`
  (the reusable saved mapping, nullable) and `mapping_snapshot`
  (the mapping JSON frozen at mapping time — two extra columns
  beyond the task's table list, recorded here). The worker uses
  the snapshot, so editing a saved mapping later cannot change
  what a confirm/rerun imports.
- `import_jobs.columns` (also extra) stores the header columns
  detected at upload, so the mapping UI can be rendered without
  re-reading the file.
- Reruns are idempotent: the worker deletes all events of the
  dataset and re-inserts the valid rows, so a rerun yields the
  same event count (verified by test).
- Confirm is only allowed from `validated`; rerun only from
  `completed`/`failed`. Mapping is only allowed from `uploaded`/
  `validated`. Other transitions are 400s.

## 7. Tenancy, roles, activity log

- Same rules as Phases 2–3: membership is checked first and a
  non-member gets 404 on every endpoint; inside the org, writes
  need `imports:manage` / `datasets:manage` (Owner/Admin/Analyst)
  and Viewer is read-only (`imports:read` / `datasets:read`).
  Permissions are enforced in the service layer.
- ActivityLog entries: `dataset.created` (upload),
  `import.completed` (worker success), `dataset.archived`
  (archive). Restore additionally logs `dataset.restored`.
- Archived datasets are excluded from the default list
  (`?include_archived=true` includes them); their events stay
  stored. Restoring an archived dataset returns it to `ready`
  (it was ready before archiving — unlike websites, no
  re-verification concept exists for datasets).

## 8. Overview update

- `not_available` in both overview responses no longer lists
  `datasets` (Phase 4 makes datasets real). It is now
  `["audits", "dark_patterns", "journeys", "billing"]`. The
  overview itself does not report dataset counts yet — that is
  Phase 7 (journey) work, not an overview KPI.

## 9. Docker image now ships Alembic (Phase 4 fix)

- Problem found while reconciling Phase 4: the Phase 1
  `Backend/Dockerfile` never copied `alembic.ini` or `migrations/`,
  and compose runs no migration step, so `docker compose up` left
  the database without tables (Alan hit this in Phase 2
  acceptance: register failed with missing tables).
- Fix (this phase, `Backend/Dockerfile`): `COPY alembic.ini ./`
  and `COPY migrations ./migrations`. The operator still runs
  migrations manually after the stack is up:
  `docker compose -f Infra/docker-compose.yml exec backend alembic upgrade head`.
  Documented in `docs/phase4-local-dev.md`. No auto-migration on
  boot — that stays an explicit operator step.
