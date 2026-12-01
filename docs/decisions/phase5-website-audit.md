# Decision record — Phase 5 Website Audit

Date: 2026-12-01. Status: implemented (Phase 5). Source of truth for
the API shape is `API_CONTRACT_PHASE5.md`; this file records the
*why* behind the choices.

## 1. Background jobs: RQ queue "audits", same pattern as Phase 4

- The audit worker reuses the Phase 4 RQ decision (RQ, not Celery:
  the job needs enqueue + run + mark-done and nothing else).
  Queue name is `audits`, separate from the `imports` queue, so
  a long crawl cannot starve CSV imports and each worker can
  scale independently.
- Worker entrypoint: `app/workers/audit_worker.py`, function
  `process_audit_job(audit_id)` (injectable `db` session, plus
  injectable `collector` / `robots_fetcher` — see §2). Started
  with `python -m app.workers.audit_worker` (the `audit-worker`
  service in `Infra/docker-compose.yml`) or `rq worker audits`.
- **Synchronous fallback (decided, same as Phase 4):** if Redis
  is unreachable at enqueue time, the API does NOT fail the
  start. It logs a warning and runs the same worker function
  in-process via FastAPI BackgroundTasks. Same code path, same
  result. Rationale: a down Redis must not block a demo/local
  audit. In production the `audit-worker` service should be
  running, so the fallback is the exception, not the norm.
- The worker never raises for a deterministic failure: it marks
  the job `failed` with `error_message` and returns a status
  dict, so RQ does not retry a deterministically bad audit
  forever. Terminal jobs are immutable — the worker returns
  immediately if it picks up an already-terminal (incl.
  cancelled) job, and never re-opens one.

## 2. Playwright, lazy import + injectable collector

- The production collector is `collect_page` in
  `app/workers/audit_worker.py`, using Playwright's **sync API**
  with headless Chromium. Sync (not async) was chosen because
  the worker is a plain RQ function with no event loop, and the
  crawl is sequential BFS — there is nothing to parallelise in
  Phase 5.
- **Lazy import (decided):** `playwright` is imported inside
  `collect_page`, never at module import time. The API server,
  the import worker and `pytest` must all work on machines
  without Playwright (or a browser) installed; only the
  audit-worker process needs it. `playwright>=1.49,<2` is
  declared in `pyproject.toml` so the audit-worker image gets it.
- **Injectable collector (decided):** `process_audit_job` takes
  a `collector` parameter (`url -> CollectedPage`), and the
  module has a `COLLECTOR` override used when the API's sync
  fallback calls the worker with no arguments. Tests install a
  fake collector and run the whole audit end-to-end with no
  browser and no network. The fake returns the same
  `CollectedPage` dataclass the production collector returns,
  so the worker logic (BFS, checks, evidence, end states) is
  tested, not mocked away. SSRF/DNS validation lives inside the
  production collector (and the robots fetch), not in the worker
  loop, so an injected collector is never asked to do DNS — a
  test double is trusted by construction.
- HTML snapshots are capped at 2 MB per page (truncated, not
  rejected): a runaway page must not fill the storage volume.

## 3. Same-origin crawl only, robots.txt respected

- Only the verified website's domain is crawled. The start URL
  must be same-origin as the website's domain at start time
  (400 otherwise), every link is filtered to that domain before
  enqueueing, and the production collector re-checks the final
  (post-redirect) URL's host — a redirect off-domain fails the
  page. This is the Workflow 3 "scan only authorized websites"
  rule, enforced at three layers (service, worker, collector).
- robots.txt is fetched first (SSRF-guarded httpx, 10 s
  timeout) and `Disallow` rules for `User-agent: *` are
  honoured for crawl paths; `robots_respected` on the job
  records whether robots.txt was consulted (404 = "no
  restrictions" counts as respected; a fetch failure records
  False and the crawl proceeds, visibly flagged). A page blocked
  by robots.txt is recorded as a failed page with that reason,
  not silently skipped.

## 4. Caps

- `max_pages` default 20, max 100; `max_depth` default 2, max 3;
  per-page timeout default 30 s, max 120 s. Exceeding a cap is a
  400 with a clear message (not a silent clamp — the caller
  asked for something the service will not do). The config is
  frozen as a JSON snapshot on the job, so a run's behaviour
  cannot change after it starts.
- `allowed_page_types` filters crawl links by file extension
  (extensionless / `.html` / `.htm` / `.php` count as `html`);
  an empty list means no restriction. Kept deliberately simple:
  Phase 5 has no MIME sniffing and no content-type negotiation.

## 5. Objective checks only — no scores, no dark patterns

- Findings are observations, not judgements: `missing_title`,
  `missing_meta_description`, `http_error` (status ≥ 400),
  `broken_link` (an internal link whose target failed during
  the crawl; the finding lives on the page containing the
  link). Each finding links `page_id` and, where the page has a
  screenshot, `evidence_id`.
- Deliberately NOT in Phase 5: scores, severity numbers, trust
  scores, dark-pattern detection, journey/funnel analysis.
  Those need the Phase 6+ engines and must not be faked by
  dressing up these four checks. The schema has no score field
  at all, so nothing downstream can mistake a Phase 5 finding
  for a risk rating.

## 6. Evidence storage layout

- Evidence files are stored by the existing local storage
  adapter under `audits/<audit_id>/<page_id>/screenshot.png`
  and `.../snapshot.html`; the DB stores only `stored_path`.
  Same layout convention as Phase 4's
  `datasets/<website_id>/<job_id>/<filename>`, so the future
  S3-compatible adapter can serve both without changes.
- `Evidence.finding_id` is a plain UUID column, NOT a foreign
  key: `AuditFinding.evidence_id` already references Evidence,
  so a second FK would create a mutual FK cycle between the two
  tables. The worker writes both sides of the link in one
  commit. The migration creates `audit_evidence` before
  `audit_findings` for the same reason.
- Audit pages are audit-scoped (`audit_pages`); the Phase 2
  `website_pages` table is left as-is and is NOT populated by
  the audit worker, so the overview `pages_count` stays 0 until
  a later phase decides what website-scoped pages mean.

## 7. Audit-worker image choice

- `Backend/Dockerfile.audit-worker` is based on
  `mcr.microsoft.com/playwright/python:v1.49.0-jammy`, which
  ships Chromium and its OS dependencies — no
  `playwright install` step is needed in the image. The API
  backend and the import worker keep the plain
  `python:3.12-slim` image (`Backend/Dockerfile`): shipping a
  browser in the API image would bloat every replica for a
  dependency only the audit worker uses.
- The audit-worker service shares `DATABASE_URL`, `REDIS_URL`
  and the `trustcheckout-storage` volume with the backend, like
  the Phase 4 `worker` service. The existing `backend` /
  `worker` / `frontend` services were not changed.
- Local development without Docker still needs
  `playwright install chromium` after `pip install -e .`
  (documented in `docs/phase5-local-dev.md`).
