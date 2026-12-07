# Phase 5 decisions — Website Audit (2026-12-01)

Decisions actually made while implementing Phase 5 (Workflow 3:
Website Audit). No Phase 1–4 behaviour was changed except the
permission map (below), the overview's `audits` module (now a real
count), and the Compose `worker` service (now the real RQ worker).

## Background jobs: RQ, not Celery

- **Chosen: RQ** (Redis Queue), one queue (`audits`), one worker
  process (`python -m app.worker.audit_worker`).
- **Why RQ fits this project now:** the only background work in
  Phases 5–6 is "run this audit job". RQ is a function call plus a
  Redis list: no broker configuration, no separate result backend,
  no task-registration ceremony, and the job function is plain
  Python (`run_audit_job_task(job_id)`). Celery would add a broker
  app, task decorators, serialization settings and a second
  configuration surface for a workload that is a single job type
  with a 30-minute timeout and two retries.
- **What Celery would buy later:** periodic scheduling (recurring
  audits), task chains/canvases, and routing to multiple queues.
  None of those are in scope before Phase 11 (reports) at the
  earliest. If recurring audits arrive, the seam is small: the
  dispatch function (`audit_dispatch.dispatch_audit_job`) is the only
  place that knows about RQ, and the runner is queue-agnostic.
- **Retries:** RQ `Retry(max=2, interval=[60, 300])` — a transient
  browser crash retries twice. A job that fails because the browser
  is missing or the site is unreachable is recorded as `failed` by
  the runner itself, so retries do not mask a real failure.
- **New dependency: `rq>=1.15`.** Redis was already a dependency.

## Execution modes: RQ when Redis is up, inline otherwise

- **Chosen:** dispatch pings Redis first. Reachable → enqueue on
  RQ, API returns 202 immediately (`execution_mode="rq"`).
  Unreachable (or enqueue raises) → the audit runs synchronously
  in the API process, in the request that created the job
  (`execution_mode="inline"`), and the 202 response already carries
  the job's final status.
- **Why inline exists:** a developer can exercise the whole audit
  flow with no Redis and no worker. It is labelled on the job row,
  in the API response and in the README — it is a local-dev
  fallback, not a production path: the request blocks for the whole
  crawl, so a 20-page audit holds one API worker for minutes.
- **The decision is per job**, so a deployment that gains Redis
  starts using the worker for new jobs without a restart.

## Playwright: real browser, fail loudly, no fake audits

- **Chosen:** the `PlaywrightCollector` launches a real Chromium
  and loads each page (`domcontentloaded`, per-page timeout from
  `AUDIT_PAGE_TIMEOUT_SECONDS`). It returns the final URL, title,
  HTTP status, load time, HTML and the page's links.
- **Missing browser = failed job, not a fake success.** If the
  `playwright` package or the Chromium binaries are missing, the
  collector raises `PlaywrightNotAvailableError` with the exact
  install command, and the runner records the job as `failed` with
  that message. The worker also runs `check_playwright_available()`
  at startup and logs a warning, so the problem is visible before
  the first job is dequeued.
- **Build note (found while verifying):** `playwright install
  chromium` downloads to the OS temp dir. In this VM `/tmp` is a
  512 MB tmpfs, so the ~200 MB download failed with `ENOSPC`
  until `TMPDIR` was pointed at a directory on the main disk.
  The README records this; on a normal machine it is not an issue.
- **New dependency: `playwright>=1.49`** (library only). The
  browser binaries are installed separately and are *not* in the
  API Docker image; the worker image is built with
  `--build-arg INSTALL_PLAYWRIGHT_BROWSERS=true`.

## Crawl scope and safety (Workflow 3 security requirements)

- **Same domain only.** The crawl starts at the website URL (or a
  caller-supplied same-domain `start_url`) and follows only links
  whose host equals the website's domain. Off-domain links,
  `mailto:`/`tel:`/`javascript:`, fragments and non-page files
  (images, PDFs, archives, …) are never followed — see
  `audit_collector.normalize_page_url` / `is_in_scope`.
- **SSRF:** every URL is checked with the Phase 2 guard
  (`assert_public_url`, shared with the verification fetcher)
  before the browser loads it: the hostname must resolve to a
  public address. Localhost, private ranges and the cloud metadata
  address are rejected.
- **Robots:** the runner fetches `/robots.txt` once per audit and
  honours `Disallow` for our crawler (a group naming
  `TrustCheckout-Audit` beats the `*` group; `Allow` cancels a
  matching `Disallow`). A robots.txt that cannot be fetched means
  "no rules known" — the crawl proceeds.
- **Bounds:** `max_pages` (1–100, default 20) and `max_depth`
  (0–3, default 2) come from the caller, capped by validation, and
  are frozen into the job's `config` JSON so a run is reproducible
  from the row alone. A 0.25 s delay between pages
  (`AUDIT_REQUEST_DELAY_SECONDS`) keeps the crawl polite.
- **No forms are submitted, no orders placed, no login attempted.**
  The collector only loads pages and reads their DOM.

## Evidence: HTML snapshots on disk, rows in the DB

- **Chosen:** one HTML snapshot file per collected page under
  `STORAGE_PATH/audits/<job_id>/page-<nnn>.html`, one
  `AuditEvidence` row per file (kind, relative path, content type,
  size). The file name never contains user input.
- **Screenshots are opt-in** (`capture_screenshots`, default
  `false`): one PNG per page is heavy, and the Phase 6 rule engine
  reads the DOM, not pixels. When enabled, screenshots are stored
  the same way (`page-<nnn>.png`).
- **Caps:** 2 MiB HTML per page (`AUDIT_MAX_HTML_BYTES`), 50 MiB
  total evidence per audit (`AUDIT_MAX_EVIDENCE_MB`). Pages beyond
  the cap are still recorded as collected — only the snapshot is
  skipped, so the report never invents a page that was not visited.

## Job statuses: the prompt's six, with `completed`

- The master prompt lists Queued / Running / Succeeded / Partially
  Succeeded / Failed / Cancelled. The implementation uses
  `completed` instead of `succeeded` (consistent with the Phase 4
  import jobs, which already use `completed`) and
  `partially_completed` for a run where at least one page was
  collected but at least one failed. `failed` means *no* page could
  be collected. Cancel is honoured between pages (the runner
  re-reads the job row before each page) and before the run starts
  (a job cancelled while queued is never scanned).

## Permissions and overview

- **New permissions** `audit.create`, `audit.read`,
  `audit.cancel`. Owner/Admin/Analyst hold all three; Viewer holds
  `audit.read` only (an Analyst may run audits, a Viewer may only
  inspect them).
- **Overview:** the `audits` module is now a real count of the
  org's audit jobs (`available`, Phase 5) instead of
  `not_implemented`.

## Not implemented in Phase 5 (labelled, not faked)

- **Dark-pattern detection** — Phase 6 reads these pages and
  evidence; the audit report's `summary.findings` is explicitly
  `null` until then.
- **Recurring / scheduled audits** — no scheduler. RQ has no
  built-in cron; that is a Phase 11+ decision.
- **Entitlement / quota checks** — no plan limits are enforced on
  audits yet (billing track, Phases A–B). Any registered,
  non-archived website can be audited any number of times
  (since 2026-12-05; before that date only verified websites).
- **Audit deletion / re-run** — there is no delete endpoint and no
  re-run button; a new audit is a new job, and history is kept.
- **Evidence download endpoint** — evidence files are on disk
  under `STORAGE_PATH` and listed in the report by relative path;
  there is no `GET .../evidence/{id}/download` yet (Phase 11
  reports will need one).

## Audits no longer require ownership verification (2026-12-05)

- **Decision (Alan, 2026-12-05):** a deep audit (Playwright crawl)
  may run on **any registered website — the user's own site or a
  competitor's — with no distinction**. Ownership verification is
  now an **optional ownership proof (a badge) only, never a
  blocker**. This supersedes the original Phase 5 rule (verified
  websites only, master prompt §9 / Workflow 2 acceptance
  criteria), which was a policy choice, not a technical limit: the
  crawler only fetches public pages and never needed ownership.
- **What changed:** the 409 gate in `audit_service.create_audit`
  (now 409 only for an **archived** website), the runner's
  "no longer verified" re-check in `audit_runner.run_audit_job`,
  the MCP `create_audit_job` description, the audit/website
  frontend copy, the sales chatbot knowledge base, and the landing
  copy ("Quét có ủy quyền" / "Authorised scanning only" removed).
- **What did NOT change:** the SSRF guard, the same-domain BFS
  crawl, robots.txt respect, the monthly audit quota, org scoping,
  and the `audit.create` / `audit.read` / `audit.cancel` RBAC
  permissions.
- **Honest risks (state these in the thesis, do not hide them):**
  crawling a competitor's site may breach that site's terms of
  use; large sites may block the crawler with anti-bot defences
  (Cloudflare etc.) and return partial data; there is **no crawl
  rate limiting built yet** — the audit can send many requests in
  a short time. A rate limiter / crawl-delay setting is future
  work. The landing-page FAQ says this plainly.


## Stuck RUNNING jobs: the runner must never raise (2026-12-05)

- **Bug (seen live on Alan's Windows machine, no Redis):** clicking
  "Bắt đầu audit" returned **500 "Internal server error"** while
  the job row stayed `status=running`, `progress 0%` forever. The
  audit list itself loaded fine — the failure was in the RUN phase.
  With no Redis, dispatch runs the job **inline, synchronously
  inside POST /audits**, so any exception escaping the runner
  became a 500 and the job (already committed as RUNNING) was
  never finalised.
- **Mechanism (verified in code):** `run_audit_job` promised
  "Never raises for a failed crawl" but could raise in three
  places: (1) `PlaywrightCollector.__aenter__` wrapped only the
  `import playwright` and `chromium.launch()` calls —
  `async_playwright().start()` was **not** wrapped, so a
  driver-start failure propagated; (2) `store_page()` (DB flush +
  evidence file writes) was called inside the crawl loop with no
  guard; (3) the `_refresh_job` / final status commit after the
  loop were unguarded. The job is marked RUNNING and committed
  **before** all of these, so any raise stranded it.
- **What changed:** `audit_runner.run_audit_job` now wraps
  everything after the RUNNING commit in a safety net —
  `_mark_failed_unexpected` rolls back, re-reads the job, marks it
  FAILED with the truncated exception as `failure_reason`
  (`progress 100`, `finished_at` set) and returns it instead of
  raising, so POST /audits returns 202 with a failed job whose
  reason the UI can show. A job that already reached a terminal
  status is left untouched (a late failure, e.g. a refresh after
  the final commit, must not rewrite a good outcome).
  `PlaywrightCollector.__aenter__` now also wraps
  `async_playwright().start()` into `PlaywrightNotAvailableError`
  with the `playwright install chromium` guidance. The audits page
  shows `failure_reason` under the status badge of failed jobs in
  the history table (it was already shown in the report card).
- **What did NOT change:** per-page failure handling (one bad page
  still records a failed AuditPage and the crawl continues), quota
  counting, billing rules, crawl semantics, RBAC.
- **Tests:** collector start-failure → `PlaywrightNotAvailableError`;
  runner start-failure and first-page-store failure → FAILED, never
  RUNNING; create endpoint with a broken-start collector → 202 with
  a failed job (see `test_audit_runner.py`,
  `test_audit_collector.py`, `test_audits.py`).


## Windows Selector loop cannot start Playwright: force Proactor (2026-12-05)

- **Root cause — PROVEN by Alan's backend traceback, not guessed:**
  POST /audits → inline dispatch (no Redis) → `run_audit_job` →
  `collector.__aenter__` → `async_playwright().start()` → Playwright
  `transport.connect()` → `asyncio.create_subprocess_exec` →
  `BaseEventLoop._make_subprocess_transport` raises
  `NotImplementedError`. On Windows only `ProactorEventLoop`
  supports subprocesses; the running loop was a `SelectorEventLoop`.
  Playwright 1.65.3 **was** installed (`pip list`) — this was not a
  missing package and not a missing Chromium; the failure happened
  at driver start, before `chromium.launch()`. Python's docs say
  Proactor has been the Windows default since 3.8, yet this runtime
  ended up with a Selector loop, so the fix selects Proactor
  explicitly instead of relying on the default.
- **Fix:** new `app/core/event_loop.py` — `ensure_windows_proactor_loop()`
  sets `WindowsProactorEventLoopPolicy` on win32 (DeprecationWarning
  suppressed locally around the set call; policies are deprecated
  since Python 3.14, removed in 3.16). It is called at import time
  in `app/main.py` (uvicorn imports the app before creating its
  event loop), and the RQ worker passes
  `windows_proactor_loop_factory` (the function itself, returning a
  Proactor instance on win32, a `SelectorEventLoop` instance
  elsewhere) to its `asyncio.run` calls. The API
  logs the running loop type at startup
  (`Event loop: ProactorEventLoop`) so the next backend log proves
  the fix took effect. Strictly win32-guarded: Linux (Render) is
  untouched. **But see the follow-up below: the policy alone did
  NOT fix the uvicorn server — the `--loop` factory is the real
  lever.**
- **Failure reasons now name bare exceptions:** a bare
  `NotImplementedError` has an empty `str()`, so both the
  collector's driver-start message and the runner's safety-net
  reason fall back to the exception class name
  (`str(exc) or type(exc).__name__`) — a failed job shows
  "NotImplementedError" instead of an empty detail.
- **psycopg caveat:** `psycopg` async needs `add_reader`, i.e. the
  Selector loop. Locally Alan uses SQLite/aiosqlite, so there is no
  conflict. On Linux the win32 guard skips the policy entirely. A
  Windows + PostgreSQL setup would need audits run via the worker
  process (which uses `loop_factory` per call) rather than inline
  in the API process.
- **Tests:** policy helper sets Proactor on win32 (monkeypatched)
  and is a no-op elsewhere; loop factory returns a Proactor
  instance on win32 (for both `use_subprocess=True` and `False`)
  and a `SelectorEventLoop` instance elsewhere; bare
  `NotImplementedError` from the driver start → FAILED job with
  the exception named, POST /audits → 202 (see
  `test_event_loop.py`, `test_audit_runner.py`,
  `test_audit_collector.py`, `test_audits.py`). Quota counting was
  **not** changed in this batch.

### Why the first fix did not take effect (2026-12-05, follow-up)

- **Proven by Alan's new log + job `e02cb3b8`:** after applying
  the 822,791-byte zip (fresh DB), the startup line still read
  `Event loop: _WindowsSelectorEventLoop` and the audit failed
  cleanly in ~4 s with "Playwright driver failed to start:
  NotImplementedError. Run: playwright install chromium" — 0
  pages, POST /audits → 202 (the safety net worked: no 500, no
  stuck job). The alembic INFO lines in the same paste are not
  an error — all 15 migrations ran fine.
- **Root cause, proven from uvicorn 0.55's own source (installed
  in the VM venv):** Alan runs `uvicorn ... --reload`, so
  `config.use_subprocess` is True. uvicorn >= 0.36 removed
  `setup_event_loop`; `Server.run()` does
  `asyncio_run(self.serve(...), loop_factory=self.config.get_loop_factory())`,
  and with loop="auto" that resolves to
  `asyncio_loop_factory(use_subprocess=True)` → `SelectorEventLoop`
  on Windows (`loops/asyncio.py`: Proactor only `if sys.platform
  == "win32" and not use_subprocess`). `asyncio.Runner` creates
  the loop from that explicit factory and never consults the global
  event-loop policy — so `ensure_windows_proactor_loop()` at import
  time is ignored entirely. The policy lever was the wrong lever;
  the factory is the real one.
- **Fix:** `windows_proactor_loop_factory(use_subprocess=False)`
  now returns a `ProactorEventLoop` **instance** on win32
  **regardless** of `use_subprocess`, and a `SelectorEventLoop`
  instance elsewhere. It must return an instance, not the loop
  class: `asyncio.Runner` calls the factory once with no arguments
  and uses the return value AS the loop (proven by a Runner smoke
  check in the VM — returning the class crashes at startup). The
  RQ worker passes the factory itself
  (`loop_factory=windows_proactor_loop_factory`, not the result of
  calling it) to its `asyncio.run` calls. Windows dev must run:

  ```bash
  uvicorn app.main:app --reload --port 8000 --loop app.core.event_loop:windows_proactor_loop_factory
  ```

  A custom `--loop` import is passed straight to
  `asyncio.Runner` as the loop factory (uvicorn only calls the
  factory with `use_subprocess=...` for its built-in loop names).
  No-code alternative: run **without** `--reload`
  (`uvicorn app.main:app --port 8000`) and uvicorn picks Proactor
  by itself on Windows.
- **Misleading failure message fixed:** the job reason used to say
  "Playwright driver failed to start: NotImplementedError. Run:
  playwright install chromium" — the install hint is wrong for a
  loop failure. `_driver_start_error()` in `audit_collector.py`
  now appends the install hint only for a genuinely missing
  executable (`ExecutableDoesNotExistError` / "Executable doesn't
  exist"); a `NotImplementedError` names the Windows event loop
  and the `--loop` flag instead; other start failures keep their
  detail with no hint.
- **Tests:** factory returns a Proactor instance on win32 for
  both `use_subprocess=True` and `False`, a Selector instance off
  win32; NotImplementedError start → FAILED job whose reason names
  Proactor and has no install hint; missing-executable start →
  reason keeps the hint (see `test_event_loop.py`,
  `test_audit_collector.py`, `test_audits.py`). Quota counting
  was **not** changed in this batch.


## Inline audits run in the background: POST /audits returns 202 immediately (2026-12-05)

- **Bug (seen live on Alan's Windows machine, Chromium installed,
  no Redis):** clicking "Bắt đầu audit" (20 pages, depth 3)
  started the crawl — the backend log shows the robots.txt fetch
  — but the POST never returned within the frontend's 15-second
  axios timeout, so the UI showed "request timeout" while the
  backend kept crawling. He clicked twice more → both POSTs
  returned **403**: the still-running first job already counted
  toward the Free 1/1 monthly audit quota. The first POST has no
  access-log line at all, because uvicorn logs only after the
  response is sent — it was still in flight. (The "timed-out" job
  did finish in the background: 20/20 pages, 79,725 ms.)
- **Mechanism (verified in code):** `dispatch_audit_job`'s inline
  path did `await run_audit_job(...)` — the endpoint awaited the
  ENTIRE crawl before returning 202. Its docstring even admitted
  "The request blocks until the crawl finishes". A real crawl
  takes minutes; the frontend gives up at 15 s. The frontend
  already polls `GET /audits` every 3 s, so it was built for
  async progress — the backend just never returned fast enough
  to let it work.
- **What changed:** the inline path now schedules the crawl as a
  background `asyncio.create_task` and returns `"inline"`
  immediately. The task opens its OWN `AsyncSession` from a
  factory bound to the request session's engine (the worker
  pattern in `app.worker.audit_worker`) — the request session
  cannot be reused, it is closed when the response returns and
  must not be shared across tasks. The task is kept in a
  module-level set (asyncio only holds weak references to tasks)
  and shielded: `run_audit_job` records crawl failures on the
  job row, and anything else is logged instead of dying
  silently. `POST /audits` still returns 202 with the job as
  queued/running; the list shows it running with pages growing.
  A server shutdown mid-crawl can abandon an in-flight inline
  job (it stays RUNNING), the same as before — the RQ path is
  the one that survives restarts.
- **What did NOT change:** quota counting (the 403-on-retry trap
  this caused goes away because the POST now returns 202 in
  milliseconds — there is no timeout left to retry through),
  crawl semantics, the RQ path, RBAC.
- **Tests:** endpoint test with a slow (2 s) stubbed collector —
  POST returns 202 in well under the crawl duration while the job
  is still queued/running, and the background task completes it
  afterwards; existing tests that asserted the inline POST
  returns the job's FINAL status now poll until the job is
  terminal instead (see `test_audits.py`,
  `test_audit_dispatch.py`, `test_findings.py`).

## Batch #8: silent token refresh, evidence viewer, drag-and-drop CSV, DFG wait-mode fix (2026-12-06)

Four small fixes from Alan's live Test5 session on 2026-12-06.
No migration. No change to quota counting, billing rules, crawl
semantics, RBAC, or SePay code.

### Silent token refresh (frontend only)

- **Symptom:** after logging in, every authenticated request
  started returning 401 "Authentication required" about 15
  minutes later, and the app behaved as if the user had logged
  out (live log 2026-12-06: login 01:56:22 UTC, first 401
  02:13:55 UTC).
- **Root cause (proven in code):** the access JWT in the
  HttpOnly `tc_access` cookie lasts 15 minutes. The backend
  already has `POST /auth/refresh` (30-day rotating refresh
  token in the `tc_refresh` cookie), but the frontend NEVER
  called it — no axios response interceptor existed, and
  `AuthProvider.refresh()` only calls `GET /auth/me`, which
  re-checks who you are but does not renew the token.
- **What changed:** `Frontend/src/lib/api.ts` now has a
  response interceptor on the shared `api` instance: on a 401
  it calls `POST /auth/refresh` once and retries the original
  request once. Rules: concurrent 401s share one in-flight
  refresh promise (no refresh storm); the auth endpoints
  themselves (`/auth/login`, `/auth/register`, `/auth/refresh`,
  `/auth/google`, `/auth/verify-email`) are never intercepted,
  so a failing login/refresh stays a plain 401 and cannot loop;
  exactly one retry per request; a failed refresh rejects, so
  the app treats the user as logged out exactly as before.
  The mount-time `GET /auth/me` call now succeeds via
  refresh+retry instead of logging the user out. No new
  user-facing strings — the fix is invisible. The 15 s timeout
  and `withCredentials` are unchanged.
- **What did NOT change:** the backend (the refresh endpoint
  and token lifetimes are untouched), the login/logout flow,
  RBAC.

### Evidence viewer / download (backend + frontend)

- **Symptom:** Alan ticked "Chụp ảnh màn hình các trang" and
  the audit completed with 40 evidence files, but no screenshot
  was visible anywhere in the app — "hình như nó không chụp
  được".
- **Root cause (proven in code):** screenshots WERE captured —
  the collector calls `page.screenshot(type="png")` and the
  runner stores `page-NNN.png` as an `AuditEvidence` row of
  kind `screenshot`; 40 files = 20 HTML + 20 PNG exactly (20
  files if screenshots had failed). The gap was display only:
  the report API already returned the `evidences` list, but the
  frontend only rendered the two summary counts
  (`evidenceFiles`/`evidenceBytes`), and there was NO endpoint
  to fetch an evidence file.
- **What changed:** backend — new
  `GET /organizations/{org_id}/websites/{website_id}/audits/{audit_id}/evidence/{evidence_id}`
  behind `require_permission("audit.read")`, in the same nested
  route style as the other audit endpoints. It reuses
  `get_audit` for org/website/job scoping and a new
  `get_audit_evidence` service helper that 404s unless the row
  belongs to that job; the file is resolved under
  `settings.storage_path` and the resolved path is checked to
  stay inside the storage root (path traversal guard — a
  tampered `stored_filename` can never escape it); missing row
  or missing file is a 404; the file is served inline with its
  stored content type via `FileResponse`. Frontend — new
  `auditApi.evidenceFileUrl(...)` helper returning the full API
  URL (plain `<img>`/`<a>` navigation: the cookies are
  HttpOnly SameSite=Lax, path `/`, so a same-site request from
  `localhost:5173` to `localhost:8000` carries them — no
  fetch+blob workaround needed); the audit report now renders
  the evidences list — lazy-loaded thumbnail `<img>` for
  screenshots (click opens the full image in a new tab),
  filename + size + kind badge + the collected page's URL, and
  an Open / Download link for every file (the `download`
  attribute on the anchor). `AuditReport.evidences` in
  `Frontend/src/lib/types.ts` is now a proper `AuditEvidence`
  type matching the backend's `AuditEvidenceResponse` instead
  of `Record<string, unknown>[]`.
- **What did NOT change:** the collector, the runner, the
  evidence storage layout and caps, the report summary counts,
  detection.

### Drag-and-drop CSV upload (frontend only)

- **Symptom:** the Data Management upload was a plain
  `<input type="file" accept=".csv">` — click-to-browse only.
  Alan asked for drag-and-drop (second time; first asked
  2026-12-05, deferred).
- **What changed:** `Frontend/src/pages/data.tsx` — the file
  picker area is now a dashed drop zone: `onDragOver`
  (preventDefault + highlight), `onDragLeave` (clears the
  highlight only when the pointer really leaves the zone),
  `onDrop` (preventDefault, takes the first dropped file into
  the same `selectFile` handler the input uses, so the upload /
  mapping / preview / quality-report flow behaves identically).
  The click-to-browse input is unchanged inside the zone. A
  dropped non-CSV file is rejected by the same rule the picker
  already hints (`.csv` extension) and shows the page's
  existing error style. The zone shows the selected file's name.
  VI/EN strings added in the page's existing i18n style; no new
  dependency. No live drag test is possible in this VM — the
  verification is build + typecheck + lint.

### DFG wait mode showed "—" on every edge (frontend only)

- **Symptom (found live by Alan while testing batch #7):** the
  Process Mining diagram's frequency mode shows edge counts
  fine, but switching to wait-time mode ("Thời gian chờ") shows
  "—" on every edge instead of wait times.
- **Root cause (proven in code):** a lookup-key mismatch.
  `DfgDiagram.tsx` builds edge keys as `${from}→${to}`
  (Unicode arrow U+2192) and looks waits up with them, while
  `process-mining.tsx`'s `diagramMaps` built the map with
  `${from_activity} -> ${to_activity}` (ASCII hyphen +
  greater-than). Every lookup missed, so every label fell back
  to "—". The backend data was fine
  (`analyse_bottlenecks` returns median/mean/min/max seconds
  per transition; the demo's slowest is Product Viewed →
  Order Completed, median 1200 s).
- **What changed:** `edgeKey` now lives in `Frontend/src/lib/dfg.ts`
  and both `DfgDiagram.tsx` and `diagramMaps` in `process-mining.tsx`
  import it from there — one shared function, so the two sides cannot
  drift apart again (not just a string-literal change in one place).
  (It is in lib, not exported from the component file, so oxlint's
  `react/only-export-components` stays quiet — 13 warnings, 0 errors,
  same as before the batch.)
  A grep confirms `diagramMaps` was the only place building
  these keys; the other "→" occurrences are display strings or
  a React element key, not lookups. Expected result: wait mode
  shows "1200s"-style labels, edges colour slate→red by median
  wait, and the selected-edge detail panel shows
  median/mean/min/max.
- **What did NOT change:** the backend, the bottleneck
  computation, the diagram layout.

### Tests

- Backend (new, `tests/test_audits.py`): a
  `ScreenshotCollector` fake that returns real PNG bytes when
  `capture_screenshots` is on, plus 6 endpoint tests — 200 PNG
  (bytes + content type), 200 HTML, 401 unauthenticated, 404
  for another org's evidence, 404 for a wrong job id, 404 for
  a missing file on disk, 404 for a tampered `stored_filename`
  escaping the storage root.
- Frontend: no test runner exists in this repo, so build +
  typecheck + oxlint are the verification, as in previous
  batches. The interceptor and the drop zone were not
  click-tested live in this VM — Alan's browser check is the
  live verification.

## Batch #23 — server-audit creation removed from the UI (not the backend)

- The "Tạo audit mới" form / "Bắt đầu audit" button were removed
  from `Frontend/src/pages/audits.tsx`. The Chrome extension +
  paste-HTML browser scan is now the primary (only) scan path in
  the UI, with a per-scan report (see `docs/browser-scan/
  DECISIONS.md`, batch #23).
- UI-only removal. `POST /audits` (audit creation), the audit read
  endpoints, the audit history/report/evidence views, the RQ
  worker and all audit backend tests are kept: reports, TRS,
  recommendations, findings and the E2E flow all read
  AuditJob/DetectionRun history, so deleting the backend would
  break them, require a data migration and lose evidence. The
  create-audit endpoint stays in code but is unlinked from the UI.
