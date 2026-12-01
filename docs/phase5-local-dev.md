# Phase 5 — Website Audit: local development

Phase 5 adds **website audits** on top of Phase 4. Backend version
0.5.0, phase `5-website-audit`.

## What Phase 5 adds

### Backend (`Backend/`, version 0.5.0)

- `POST /api/v1/websites/{website_id}/audits` → 202
  `{job_id, status: "queued"}` (verified website only, else 409;
  same-origin start URL; caps `max_pages` ≤ 100, `max_depth` ≤ 3,
  per-page timeout ≤ 120 s).
- `GET /api/v1/websites/{id}/audits` (paginated list),
  `GET /api/v1/audits/{id}` (status, progress, counts, frozen
  config snapshot, started/finished),
  `GET /api/v1/audits/{id}/pages|findings|evidence`,
  `GET /api/v1/audits/{id}/evidence/{evidence_id}/file`
  (serves the stored screenshot / HTML snapshot),
  `POST /api/v1/audits/{id}/cancel` (queued/running only, else 409).
- New code: `app/models/audit.py` (AuditJob, AuditPage, Evidence,
  AuditFinding), `app/repositories/audit.py`,
  `app/services/audit_service.py`, `app/schemas/audit.py`,
  `app/api/v1/audits.py`, `app/workers/audit_worker.py`
  (RQ queue `audits`, Playwright headless-Chromium collector,
  same-origin BFS, robots.txt, objective checks only), migration
  `Backend/migrations/versions/0003_phase5_website_audit.py`,
  `tests/test_audits.py` (19 tests, fake collector — no browser).
- `playwright>=1.49,<2` added to `Backend/pyproject.toml`
  (worker-only, lazy import — the API and pytest never require
  Playwright installed).
- Permissions `audits:read` / `audits:manage` (Owner/Admin/
  Analyst write; Viewer read-only), in the same pattern as
  Phase 4's `imports:*` / `datasets:*`.
- Overview `not_available` no longer lists `audits` (overview
  itself gains NO audit counts — that is Phase 7 work).
- The `audit-worker` service was added to
  `Infra/docker-compose.yml` (Playwright image,
  `Backend/Dockerfile.audit-worker`, command
  `python -m app.workers.audit_worker`), sharing the
  `trustcheckout-storage` volume with the backend.

### Behaviour notes

- **Objective checks only:** `missing_title`,
  `missing_meta_description`, `http_error` (≥ 400),
  `broken_link`. No scores, no severity numbers, no dark-pattern
  or trust-score judgements — those are later phases.
- **Safety:** same-origin crawl only (verified website's domain),
  every URL SSRF-validated before fetching, redirects must stay
  on-domain, robots.txt Disallow honoured (`robots_respected`
  recorded on the job), forms never submitted, orders never
  placed, auth never bypassed.
- **End states:** `completed` (all pages ok),
  `partially_succeeded` (some pages failed),
  `failed` (start page failed / collector unavailable / fatal
  error, with `error_message`), `cancelled`. Terminal jobs are
  immutable — no update endpoint, cancel of a terminal job → 409.
- **Redis down?** Starting an audit still works: the API logs a
  warning and runs the worker synchronously in-process (FastAPI
  BackgroundTasks) — same code path. Start the `audit-worker`
  service for real async processing.
- **RBAC:** Viewer is read-only (start/cancel → 403).
  Non-members get 404 everywhere.

## What Phase 5 does NOT add

Dark Pattern detection (Phase 6), customer journeys (Phase 7),
Process Mining (Phase 8), risk / recommendation engines
(Phases 9–10), billing, chatbot, MCP tools (Phase 12). Audits
exist, but nothing consumes them for analytics yet — that is
Phase 7. The audit worker does NOT populate the Phase 2
`website_pages` table (audit pages live in the audit-scoped
`audit_pages` table), so the overview `pages_count` is still 0.

## Run it

```bash
# Backend tests (from Backend/)
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest            # 75 tests, incl. 19 new audit tests
ruff check app tests   # clean (0 findings)

# Apply migrations (needs a real database; NOT run here — no Docker)
alembic upgrade head   # 0002 -> 0003

# Start the audit worker (needs Redis + DATABASE_URL + Playwright)
pip install -e .            # installs playwright (already in pyproject)
playwright install chromium # browsers + OS deps (not needed in the
                            # audit-worker image — it ships them)
python -m app.workers.audit_worker
# ...or: rq worker audits

# With Docker Compose, see docs/phase1-local-dev.md:
docker compose -f Infra/docker-compose.yml up --build
# then http://localhost:8000/api/v1/health
# IMPORTANT: compose does NOT run migrations automatically, and the
# app does not auto-create tables. After the stack is up, run once:
docker compose -f Infra/docker-compose.yml exec backend alembic upgrade head
# (0002 -> 0003; the images ship alembic.ini + migrations, so this
# works inside the container. Without it, registering / any
# DB-backed call fails with missing tables.)
```

## Verification status

- Verified in this working copy: `pytest` 75 passed (19 new
  audit tests, fake collector — no browser, no network);
  `ruff check app tests` clean; Alembic `upgrade head` /
  `downgrade 0002` / `upgrade head` verified against a scratch
  SQLite file (all 4 new tables + indexes created, revision
  `0003`); `docker-compose.yml` YAML-validated.
- NOT verified here: `docker compose up` (no Docker in this
  environment), the migration against a live PostgreSQL, the RQ
  audit worker against a live Redis, and any real Playwright
  crawl — **Playwright is not installed in this environment and
  no browser test was run or claimed**. The production collector
  (`collect_page`) is exercised only by code review, not by an
  actual Chromium run; the first real crawl must be eyeballed
  against a verified test site before Phase 5 is called done in
  production.
- Tests use an in-memory SQLite database and a per-test tmp
  storage dir (`STORAGE_PATH` overridden); no test file is ever
  written into the repo.
