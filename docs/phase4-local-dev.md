# Phase 4 — Data Management: local development

Phase 4 adds **CSV import, field mapping, validation / data-quality
reports, datasets and events** on top of Phase 3. Backend version
0.4.0, phase `4-data-management`.

## What Phase 4 adds

### Backend (`Backend/`, version 0.4.0)

- `POST /api/v1/websites/{website_id}/imports` (multipart CSV) →
  creates an `ImportJob` (status `uploaded`) + a draft `Dataset`,
  detects header columns, stores the file under
  `datasets/<website_id>/<job_id>/<filename>` in local storage
  (`STORAGE_PATH`, default `Infra/storage`).
- `POST /api/v1/imports/{job_id}/mapping` → validates the mapping
  (required `case_id`/`activity`/`timestamp`), runs a validation
  dry-run, stores a `DataQualityReport` + `ValidationError` rows,
  job status becomes `validated` (or `failed` with zero valid rows).
- `POST /api/v1/imports/{job_id}/confirm` → enqueues the job on RQ
  (queue `imports`); `POST /imports/{job_id}/rerun` re-runs a
  completed/failed job (idempotent — events are replaced).
- Datasets: `GET /websites/{id}/datasets` (archived excluded by
  default, `?include_archived=true`), `GET /datasets/{id}` (with
  quality summary + first 20 events), archive/restore,
  `GET /datasets/{id}/events` (filters `case_id`, `activity`).
- Saved mappings: `GET`/`POST /websites/{id}/field-mappings`.
- New code: `app/models/data.py`, `app/core/storage.py`,
  `app/services/data_quality.py`, `app/services/import_service.py`,
  `app/services/dataset_service.py`, `app/repositories/data.py`,
  `app/api/v1/imports.py`, `app/api/v1/datasets.py`,
  `app/workers/import_worker.py`, migration
  `Backend/migrations/versions/0002_phase4_data_management.py`,
  `tests/test_data_management.py` (18 tests).
- RQ (`rq>=1.15,<2`) and `python-multipart` added to
  `Backend/pyproject.toml`.
- Overview `not_available` no longer lists `datasets`.
- The `worker` service was added to `Infra/docker-compose.yml`
  (command `python -m app.workers.import_worker`), sharing the
  `trustcheckout-storage` volume with the backend.

### Behaviour notes

- **Validation policy:** quarantine, don't reject. Bad rows are
  listed in the error report; valid rows are imported. Mapping
  missing a required field → 400. Zero valid rows → job `failed`.
- **Timestamps:** ISO 8601, `%Y-%m-%d %H:%M:%S`, `%d/%m/%Y %H:%M`,
  epoch seconds — normalised to UTC. Out-of-order timestamps per
  `case_id` are a warning count, not an error.
- **Redis down?** Confirm still works: the API logs a warning and
  runs the worker synchronously in-process (FastAPI
  BackgroundTasks) — same code path. Start the `worker` service
  for real async processing.
- **RBAC:** Viewer is read-only (upload/mapping/confirm/rerun/
  archive/restore → 403). Non-members get 404 everywhere.

## What Phase 4 does NOT add

Website audits / Playwright (Phase 5), Dark Pattern detection
(Phase 6), customer journeys (Phase 7), Process Mining (Phase 8),
risk / recommendation engines (Phases 9–10), billing, chatbot,
MCP tools (Phase 12). Datasets exist, but nothing consumes them
for analytics yet — that is Phase 7.

## Run it

```bash
# Backend tests (from Backend/)
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest            # 56 tests, incl. 18 new data-management tests
ruff check app tests   # clean (0 findings)

# Apply migrations (needs a real database; NOT run here — no Docker)
alembic upgrade head   # 0001 -> 0002

# Start the worker (needs Redis + DATABASE_URL)
python -m app.workers.import_worker
# ...or: rq worker imports

# With Docker Compose, see docs/phase1-local-dev.md:
docker compose -f Infra/docker-compose.yml up --build
# then http://localhost:8000/api/v1/health
# IMPORTANT: compose does NOT run migrations automatically, and the
# app does not auto-create tables. After the stack is up, run once:
docker compose -f Infra/docker-compose.yml exec backend alembic upgrade head
# (0001 -> 0002; the Phase 4 image now ships alembic.ini + migrations,
# so this works inside the container. Without it, registering / any
# DB-backed call fails with missing tables.)
# Local alternative (no Docker): from Backend/ with a local Postgres,
# DATABASE_URL=postgresql+psycopg://trustcheckout:trustcheckout@localhost:5432/trustcheckout alembic upgrade head
```

## Verification status

- Verified in this working copy: `pytest` 56 passed;
  `ruff check app tests` clean; Alembic `upgrade head` /
  `downgrade 0001` / `upgrade head` verified against a scratch
  SQLite file (all 6 new tables + indexes created, revision
  `0002`).
- NOT verified here: `docker compose up` (no Docker in this
  environment), the migration against a live PostgreSQL, the RQ
  worker against a live Redis (the enqueue path is exercised in
  tests only via its Redis-unreachable fallback + direct worker
  calls), and any browser eyeballing (backend-only phase).
- Tests use an in-memory SQLite database and a per-test tmp
  storage dir (`STORAGE_PATH` overridden); no test file is ever
  written into the repo.
