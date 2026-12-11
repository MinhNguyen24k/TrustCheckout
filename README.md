# TrustCheckout — Phase 13: System Validation and Demonstration

**Status: Phases 0–13 complete, plus Billing (SePay only), the
real Frontend, Email (SMTP), PDF export and the two chatbots.**
This completes the order Alan chose (Billing → Frontend → Email →
PDF → chatbots) — see "What is NOT implemented yet" below for what
still remains.

TrustCheckout is a B2B SaaS platform that helps e-commerce businesses audit
their own websites, detect dark patterns in checkout, analyse customer
journeys with event data and process mining, quantify transparency risk,
receive explainable, prioritised recommendations, and report on all of
it. See
`docs/phase1/DECISIONS.md`, `docs/phase2/DECISIONS.md`,
`docs/phase3/DECISIONS.md`, `docs/phase4/DECISIONS.md`,
`docs/phase5/DECISIONS.md`, `docs/phase6/DECISIONS.md`,
`docs/phase7/DECISIONS.md`, `docs/phase8/DECISIONS.md`,
`docs/phase9/DECISIONS.md`, `docs/phase10/DECISIONS.md`,
`docs/phase11/DECISIONS.md`, `docs/phase12/DECISIONS.md`,
`docs/phase13/DECISIONS.md` (plus `DEMO.md`, `SECURITY.md`,
`PERFORMANCE.md` and the final academic report
`docs/phase13/REPORT.md`), and `docs/billing/DECISIONS.md` for the
SePay billing track, and the Phase 0
architecture document (`trustcheckout-phase0-architecture.pdf`, delivered
separately) for the agreed design.

## What Phase B adds (Billing — SePay only)

> **2026-12-03 decision (Alan): SePay is the only payment provider.**
> VNPay and PayOS were removed entirely (migration
> `0013_remove_vnpay_payos.py` drops their columns; their code,
> tests and frontend pages are gone), and MoMo/ZaloPay will never
> be built. The sections below describe the current SePay-only
> billing. `docs/payos/DECISIONS.md` is kept as a historical
> record of the removed PayOS integration.

- **Plans** (`GET /api/v1/billing/plans`): the four sample plans —
  Free 0₫ (1 website, 1 audit/month), Starter 299,000₫/month
  (3 websites, 4 audits/month), Growth 799,000₫/month (10 websites,
  unlimited audits fair use), Enterprise 2,990,000₫/month (50
  websites, unlimited audits). Prices and limits are **sample**
  values from the prototype, labelled `is_sample` on every
  response — not surveyed market prices. Plans are defined once in
  code (`PLANS` in `billing_service.py`) and stored in the `plans`
  table; a new organization has no subscription row and is on the
  Free plan by derivation.
- **Payment orders** (`POST /organizations/{org_id}/billing/orders`,
  Owner/Admin): creates a pending SePay bank-transfer order — no
  hosted payment page, no redirect URL. The response carries the
  transfer instructions (bank, account, exact amount, a `TC` +
  8 digits payment code, VietQR URL — see
  `docs/sepay/DECISIONS.md`). The Free plan needs no payment
  (422). Without the SePay settings configured it answers 503
  `sepay_not_configured` — it never fakes instructions.
  `provider` must be `"sepay"` (anything else is 422).
  `GET /billing/providers` lists the single provider with a
  `configured` flag, which is what the frontend uses — an
  unconfigured SePay is shown as unavailable, never faked as
  working.
- **Webhook-only activation** (`POST /billing/sepay/webhook`): the
  ONLY place a payment becomes Paid. The webhook verifies the
  HMAC-SHA256 signature over the raw body (`X-SePay-Signature`,
  `X-SePay-Timestamp`, ±5 min anti-replay), the payment code and
  the amount, then activates the subscription; a duplicate webhook
  answers `00` and changes nothing. It always answers HTTP 200
  with exactly `{"success": true}` when processed (any other body
  counts as a failed delivery at SePay; rejected webhooks answer
  `{"success": false, "code": ..., "message": ...}` with `01`
  unknown order, `04` amount mismatch, `97` bad signature).
  There is no return URL: the customer transfers manually and
  watches the transfer page (frontend
  `/app/billing/sepay-transfer`), which polls the order until the
  webhook activates it.
- **One active subscription per organization**: repurchasing the
  same plan renews it (same row, +1 calendar month); changing plan
  needs `confirm_plan_change=true` (otherwise 409) and, after a
  verified webhook, the old subscription becomes Superseded and the new
  one is the single Active one. Payment history keeps every order
  with the current status of the subscription it activated.
  Cancel (`POST .../subscription/cancel`) is cancel-at-period-end.
- **Entitlements** (`GET .../billing/entitlements`): effective plan
  + usage. Limits are **enforced**, not shown-only: website
  creation (non-archived count vs plan limit; archived websites
  free their slot) and audit creation (audits this UTC calendar
  month vs plan limit) answer 403 `Website limit reached` /
  `Monthly audit limit reached` at the quota.
- **Permissions**: `billing.read` (every role, including Viewer),
  `billing.purchase` (Owner/Admin only). Cross-org access is 404.
  Payments and subscription changes are recorded in the activity
  log (`payment.completed`, `subscription.changed`).
- **Data**: models `Plan`, `Subscription`, `PaymentOrder`;
  Alembic migrations `0009_billing.py` (24 tables),
  `0011_payos.py` and `0012_sepay.py` (historical — they added the
  provider column and the SePay columns), and
  `0013_remove_vnpay_payos.py` (drops the VNPay/PayOS columns and
  changes the provider default to `"sepay"`; a database holding
  vnpay/payos orders needs a fresh DB).
  **Tests**: 30 billing tests (transfer instructions, provider
  validation + 503, webhook valid/invalid/duplicate/amount-mismatch/
  unknown-order, renewal, plan change, cancel, both limits,
  cross-org isolation, activity log) and 24 SePay tests
  (HMAC-SHA256 over the raw body, stale-timestamp rejection,
  payment-code generation/extraction, transfer instructions,
  provider validation + 503, full create → webhook → Active flow).
- **Not built**: recurring auto-charge (the open decision),
  refunds, invoices, proration, MCP billing tools. A live SePay
  Test-mode payment was verified on 2026-12-03 (simulated transfer
  → webhook → Active); see `docs/sepay/DECISIONS.md` for what Alan
  must supply.

## What Phase 2 adds (Workflows 1 + 2)

- **Auth** (`/api/v1/auth/*`): register (email+password, validation,
  email-verification token flow), login, logout, logout-all, refresh with
  rotation, `me`, and Google OAuth login (server-side ID-token verification
  with `google-auth`; returns 503 `google_not_configured` when
  `GOOGLE_CLIENT_ID` is unset). Passwords are hashed with **Argon2id**.
  JWT access tokens (15 min, HS256) are issued in a secure HttpOnly cookie
  (`tc_access`); refresh tokens are opaque, SHA-256-hashed in the
  `sessions` table, and rotated on every refresh. The frontend
  silently refreshes the access token on a 401 and retries the
  request once (batch #8), so a session no longer dies after
  15 minutes. Login is refused (403)
  until the email is verified.
- **Organizations** (`/api/v1/organizations/*`): create/list/get/update,
  memberships with roles **Owner / Admin / Analyst / Viewer**, and RBAC
  permission checks on every route. Non-members get 404 for an org (the
  org's existence is not leaked). The last Owner cannot be demoted or
  removed.
- **Websites** (`/api/v1/organizations/{org_id}/websites/*`): CRUD scoped
  to the organization, URL validation, duplicate-domain rule per org
  (409; an archived website frees its domain for re-registration),
  statuses Pending Verification / Verified / Verification Failed /
  Suspended / Archived, and an ownership-verification workflow (meta tag
  or `/.well-known/trustcheckout-verification.txt` file) with a
  SSRF-hardened fetcher. **No website scanning happens here** — the audit
  crawl is Phase 5.
- **Tenant isolation is real**: every query for org data filters on
  `organization_id` (the Phase 1 `OrganizationScopedMixin`), and tests
  prove cross-org access returns 404.
- **Data**: SQLAlchemy models `User`, `Organization`,
  `OrganizationMember`, `Session`, `EmailVerification`, `Website`,
  `WebsiteVerification`; Alembic migration `0002_phase2.py`.
- **Tests**: 53 pytest tests (unit + API), all passing — register/login,
  wrong password, unverified login, cross-org isolation, website CRUD,
  verification success/failure (mocked fetch), Viewer permission denial,
  JWT cookie handling, refresh rotation, logout-all revocation.

## What Phase 3 adds (Business Overview)

- **Overview** (`GET /api/v1/organizations/{org_id}/overview`): a
  read-only snapshot aggregating only real Phase 2 data — websites
  by verification status (`total`, `by_status` for all five statuses,
  `verified_percentage`, which is `null` when the org has no websites),
  members by role, the 5 most recent websites, and the verification
  summary (total attempts, successful verifications, websites with
  attempts, 5 most recent attempts with method/attempts/last error).
  Any member may read it, including Viewer (new `overview.read`
  permission, granted to all roles); non-members get 404,
  unauthenticated callers get 401.
- **No fake KPIs**: audits, dark patterns, datasets, customer
  journey, process mining, risk, recommendations and reports have no
  tables yet, so each is returned as
  `{"status": "not_implemented", "phase": N, "label": "...", "count": null}`
  — `null`, not `0`, because there is nothing to count yet. See
  `docs/phase3/DECISIONS.md`.
- **No new tables, no migration** in Phase 3 — the overview reads
  Phase 2 tables only. **Tests**: 6 new overview tests, 59 pytest
  tests in total, all passing.

## What Phase 4 adds (Data Management, Workflow 5)

- **CSV import** (`/api/v1/organizations/{org_id}/imports/*`): three
  steps — **upload** a CSV (multipart, `.csv` only, 10 MB limit,
  stored under `STORAGE_PATH` as `{import_job_id}.csv`, columns
  detected, mapping auto-suggested), **preview** with a caller-supplied
  column mapping (validates every row, commits nothing), **confirm**
  (valid rows become a Dataset). Job statuses: `queued` → `previewed`
  → `processing` → `completed` / `partially_completed` / `failed`.
  Confirming with zero valid rows fails the job (422) and creates no
  dataset.
- **Canonical event schema** (master prompt, Workflow 5): `event_id`,
  `case_id`, `activity`, `timestamp` (required), `page_url`,
  `resource`, `attributes` (optional). Aliases are accepted when
  mapping (`session_id`/`user_id` → `case_id`, `event_type` →
  `activity`); unmapped source columns are kept inside `attributes`,
  so no source data is silently discarded. Timestamps are normalized
  to UTC (naive timestamps read as UTC).
- **Validation + DataQualityReport**: per-row errors with stable
  codes (`missing_required`, `invalid_timestamp`, `invalid_url`,
  `invalid_attributes`, `duplicate_event_id`, `value_too_long`,
  `out_of_order`), stored as `ImportError` rows (first 1,000) with a
  per-code breakdown counting every error on the job. Invalid rows
  are reported, never silently discarded.
- **Idempotency**: `event_id` is unique per website (unique index on
  `website_id, event_id`), so re-importing a file only imports rows
  that were never committed. The same `event_id` may be imported for
  a different website.
- **Datasets** (`/api/v1/organizations/{org_id}/datasets/*`): list/get
  a dataset, list its events (paginated, `activity` + `start`/`end`
  filters), delete a dataset (Owner/Admin only; events are deleted,
  the import job and its quality report are kept with `dataset_id`
  cleared). Datasets only count validated rows.
- **Permissions**: `import.create`, `import.read`, `dataset.read`,
  `dataset.delete` — Owner/Admin hold all four, Analyst may import
  but not delete, Viewer is read-only.
- **Overview**: the `datasets` module is now a real count
  (`{"status": "available", "phase": 4, "count": N}`) instead of
  `not_implemented`.
- **Data**: models `Dataset`, `ImportJob`, `ImportError`, `Event`;
  Alembic migration `0003_phase4.py`; indexes for event queries.
  **Tests**: 22 new tests (9 pure-validation unit tests + 13 API
  tests), 81 pytest tests in total, all passing.

## What Phase 5 adds (Website Audit, Workflow 3)

- **Audit jobs** (`/api/v1/organizations/{org_id}/websites/{website_id}/audits/*`):
  create (202, returns the queued job), list (paginated, `status` filter),
  get, cancel, and a report endpoint. Job statuses: `queued` → `running` →
  `completed` / `partially_completed` / `failed`, plus `cancelled`. A job
  carries `progress` (0–100), `started_at` / `finished_at`, `failure_reason`
  and `execution_mode` (`rq` or `inline`).
- **Any registered website (since 2026-12-05).** Creating an audit
  works for any registered, non-archived website — the user's own
  site or a competitor's; ownership verification is an optional
  proof only, never a prerequisite (Alan's decision 2026-12-05,
  superseding the original verified-only rule). Only an archived
  website is a 409.
- **Playwright worker** (`Backend/app/worker/audit_worker.py`): a real
  Chromium crawl — homepage + same-domain links, bounded by `max_pages`
  (1–100, default 20) and `max_depth` (0–3, default 2). Per page it
  captures URL, title, HTTP status, load time and an HTML snapshot stored
  under `STORAGE_PATH/audits/<job_id>/page-<nnn>.html` (one
  `AuditEvidence` row per file). Screenshots are opt-in per audit
  (`capture_screenshots`, default off). Robots.txt `Disallow` rules for
  the TrustCheckout crawler are honoured; every URL is SSRF-checked
  before loading. No forms are submitted, no orders placed.
- **Background jobs — RQ, not Celery** (see `docs/phase5/DECISIONS.md`):
  when Redis is reachable the job is enqueued on the `audits` RQ queue
  (2 retries) and the worker picks it up; when Redis is down the audit
  runs synchronously in the API process (labelled `inline` — local-dev
  fallback only, the request blocks for the whole crawl). The worker can
  also run one job directly: `python -m app.worker.audit_worker --job-id <uuid>`.
- **Missing browser fails loudly.** If Playwright or its Chromium binaries
  are missing, the job is `failed` with the exact install command
  (`playwright install chromium`) — never a fake completed audit.
- **Audit report** (`GET .../audits/{id}/report`): the job, summary counts
  (pages collected/failed/attempted, evidence files/bytes, duration) and
  the per-page list with errors. Evidence files are viewable from the
  report — screenshot thumbnails open the full image, and every file can
  be opened or downloaded (batch #8;
  `GET .../audits/{id}/evidence/{evidence_id}`).
  `summary.findings` is explicitly `null` —
  dark-pattern detection is Phase 6.
- **Permissions**: `audit.create`, `audit.read`, `audit.cancel` —
  Owner/Admin/Analyst may run and cancel audits, Viewer is read-only.
- **Overview**: the `audits` module is now a real count of the org's audit
  jobs instead of `not_implemented`.
- **Data**: models `AuditJob`, `AuditPage`, `AuditEvidence`; Alembic
  migration `0004_phase5.py`. **Tests**: 24 new tests (7 collector unit
  tests, 7 runner tests, 8 API tests, 2 dispatch tests), 105 pytest
  tests in total, all passing.


## What Phase 6 adds (Dark Pattern Detection, Workflow 4)

- **Rule-based detection** (`app/services/detection_engine.py`,
  rules version `6.1`): 10 named, testable rules in the 4
  categories from the master prompt — **Scarcity** (SC-01 "Only N
  left" with N ≤ 20, SC-02 countdown timer, SC-03 limited-stock
  wording), **Sneaking** (SN-01 item added to the cart/order,
  SN-02 auto-enrolled trial/subscription), **Hidden Costs** (HC-01
  fee with an amount, HC-02 costs calculated only at checkout),
  **Preselection** (PR-01 pre-checked paid add-on, PR-02
  pre-checked marketing consent, PR-03 pre-selected paid option).
  Pure functions over the stored HTML snapshots (stdlib
  `html.parser`, no new dependency, no LLM). One finding per rule
  per page; each finding records the rule, category, severity,
  confidence, matched text, DOM selector, explanation and the
  evidence (HTML snapshot) it came from.
- **Confidence** is a documented heuristic, not a probability:
  `clamp(base + 10 if checkout/cart/payment page − 15 if inside
  <header>/<nav>/<footer>, 30, 95)`. Base confidence is fixed per
  rule (60–85). See `docs/phase6/DECISIONS.md` for the rule
  catalogue, the false-positive limits of every rule, and what
  the engine does **not** detect (JS-only content, whether a fee
  was disclosed on an earlier page, legality/intent).
- **Detection runs** (`POST .../audits/{audit_id}/detect`, 201):
  one run per audit, with `rules_version` pinned, pages scanned,
  findings created and timings. Detection also runs
  **automatically** when an audit finishes (best effort — a
  detection failure never rewrites the audit outcome). Only a
  completed/partially_completed audit can be analysed (409
  otherwise). A re-run supersedes the previous run's *unreviewed*
  findings and keeps every reviewed finding, so a human decision
  is never silently rewritten.
- **Human review** (`POST .../findings/{id}/review`): findings
  start `unreviewed` and only a human may move them to
  `confirmed` / `dismissed` / `false_positive`, with reviewer,
  `reviewed_at` and an optional note. Reviewing an
  already-reviewed finding is a 409.
- **Findings API**: list findings per audit and org-wide
  (`/api/v1/organizations/{org_id}/findings`), filtered by
  `category`, `severity`, `status`, `audit_id`, `website_id`;
  get one finding; list detection runs per audit. All
  organization-scoped, cross-org access is 404.
- **Audit report**: `summary.findings` is now real counts
  (`total`, `by_category`, `by_status`, `by_severity`) plus
  `detection_runs` — zero means no findings were recorded, never
  a claim that the site has no dark patterns.
- **Permissions**: `finding.read` (all roles), `finding.review`
  and `detection.run` (Owner/Admin/Analyst; Viewer read-only).
- **Overview**: the `dark_patterns` module is now a real count
  of the org's findings instead of `not_implemented`.
- **Data**: models `DetectionRun`, `Finding`; Alembic migration
  `0005_phase6.py`. **Tests**: 34 new tests (27 pure rule tests
  with positive + negative fixtures per rule, 7 API tests),
  141 pytest tests in total, all passing.
- **Browser scan (batch #13, 2026-12-06)**: `POST
  .../websites/{website_id}/browser-scans` runs the same 10 rules
  over HTML the user supplies — pasted in the Audits page form or
  captured by the Chrome extension (`BrowserExtension/`, Manifest
  V3) from the page the user is viewing. It exists because the
  server crawl is blocked by anti-bot protection on big platforms
  (Etsy, Shopee): the user's own real browser is not blocked. A
  scan creates a `DetectionRun` with `source="browser"` and
  findings, but **no AuditJob and no quota consumption**; the
  submitted HTML is stored under `storage/uploads/browser-scans/`
  for reproducibility and is never served back as executable HTML.
  Findings carry a "Trình duyệt / Browser" badge in the app.
  Migration `0016_browser_scan` makes `audit_job_id` /
  `audit_page_id` nullable and adds `source` + `html_path`. See
  `docs/browser-scan/DECISIONS.md`.

## What Phase 7 adds (Customer Journey Analytics, Workflow 6)

- **Funnel** (`GET .../websites/{website_id}/journey/funnel`, and
  `GET .../datasets/{dataset_id}/journey/funnel`): the ordered
  checkout funnel over the validated events Phase 4 imports —
  **Product Viewed → Added to Cart → Checkout Started → Payment
  Initiated → Order Completed** (master prompt, Workflow 6). A
  session counts for a step only if it reached every previous step
  earlier in the same session. Per step: sessions reached,
  conversion from the previous step, overall conversion, drop-off
  count and rate. Rates are `null` when the denominator is 0, never
  a fabricated 0%. The response also carries median seconds between
  adjacent steps, median session and checkout durations, the top
  abandonment step, and unordered per-activity counts
  (`activity_counts`) — where a session that jumps straight to
  Order Completed shows up, even though the ordered funnel does
  not count it there. No numbers come from anywhere but stored
  events: the brief's example (2,000 → 1,200 → 900 → 700 → 550)
  is illustrative only and is never used.
- **Sessionization**: events are grouped by `case_id` and a new
  session starts when the gap since the previous event exceeds the
  session timeout — default **30 minutes**
  (`JOURNEY_SESSION_TIMEOUT_MINUTES`, overridable per request
  `session_timeout_minutes`, 1–1440). A gap of exactly the timeout
  stays in the same session; sessions never span cases.
- **Sessions** (`GET .../journey/sessions`, website- or
  dataset-scoped, paginated, newest first): each session's case,
  start/end, duration, event count, activity sequence, funnel
  steps reached and whether it completed, with the funnel summary
  included in the same response. Filters on both endpoints:
  `dataset_id`, `start`/`end` (inclusive, applied to events),
  `session_timeout_minutes`. An inverted date range is 422.
- **Permissions**: `journey.read` — every role, including Viewer
  (journey analytics is read-only). A non-member gets 404; a
  `dataset_id` from another org or another website is 404.
- **Overview**: the `customer_journey` module is now a real count
  of the org's sessions (default timeout) instead of
  `not_implemented`.
- **Data**: no new table, no migration — the funnel is computed on
  demand from `events` and is reproducible from the scope in the
  response (`computed_at`, dataset, date range, timeout). See
  `docs/phase7/DECISIONS.md` for why, and for the ordered-funnel
  and sessionization rationale. **Tests**: 20 new tests (10 pure
  sessionization/funnel unit tests + 10 API tests), 161 pytest
  tests in total, all passing.

## What Phase 8 adds (Process Mining, Workflow 7)

- **Directly-follows graph** (`GET .../websites/{website_id}/process-mining/dfg`,
  and `GET .../datasets/{dataset_id}/process-mining/dfg`): the observed
  process discovered with **PM4Py 2.7.23.15** (`discover_dfg`) over the
  validated events Phase 4 imports — nodes per activity (event count,
  trace count, start/end trace counts), edges per transition (count),
  start/end activities. Consecutive duplicate activities produce a
  self-loop edge; the log is not deduplicated, so the counts are the
  counts in the data.
- **Variants** (`GET .../process-mining/variants`, website- or
  dataset-scoped): distinct activity sequences discovered with PM4Py
  (`get_variants`), each with trace count, percentage and trace keys.
- **Bottlenecks** (`GET .../process-mining/bottlenecks`): waiting time
  per transition — the seconds between consecutive events in each
  trace — with count, median, mean, min and max, ranked by median
  (descending), then mean, then the transition name. The slowest
  transition is reported as the bottleneck.
- **Conformance** (`GET .../process-mining/conformance`): token-based
  replay (PM4Py) against the canonical checkout funnel expressed as
  a sequential Petri net (Product Viewed → Added to Cart → Checkout
  Started → Payment Initiated → Order Completed). Per-case
  `trace_fitness`, `overall_fitness` = the mean of the per-case
  fitness values (each case weighted equally), `null` when there are
  no cases, conforming cases (fitness exactly 1.0), and per-case
  deviations in plain terms: `missing_step`, `out_of_order`,
  `unexpected_activity`, `repeated_activity`. A deviation is a
  difference from the reference model, not automatically an error.
- **Traces**: one trace per `case_id`, ordered by (timestamp,
  event_id). By default a case is one trace, however long it spans;
  `session_timeout_minutes` (1–1440, optional) splits a case the
  same way Phase 7 sessionizes. Filters on all endpoints:
  `dataset_id`, `start`/`end` (inclusive, applied to events). An
  inverted date range is 422. An empty scope returns an empty DFG,
  no variants, no bottlenecks and `overall_fitness: null` — never
  fabricated data.
- **Permissions**: `process_mining.read` — every role, including
  Viewer (process mining is read-only). A non-member gets 404; a
  `dataset_id` from another org or another website is 404.
- **Overview**: the `process_mining` module is now a real count of
  the org's distinct cases instead of `not_implemented`.
- **Data**: no new table, no migration — mining is computed on
  demand from `events` and is reproducible from the scope + method
  in the response (PM4Py version, algorithm per section,
  `computed_at`). See `docs/phase8/DECISIONS.md` for the PM4Py
  install (first attempt failed on a truncated scipy download;
  the retry with `--resume-retries` succeeded), the AGPL v3 licence
  flag, the trace-grouping rationale, and why `overall_fitness` is
  the mean rather than PM4Py's `log_fitness`. **Tests**: 17 new
  tests (7 pure DFG/variant/bottleneck/conformance unit tests +
  10 API tests), 178 pytest tests in total, all passing.

## What Phase 9 adds (Risk Assessment, Workflow 8)

- **Transparency Risk Score (TRS)** (`POST .../websites/{website_id}/risk/compute`,
  `GET .../risk`, `GET .../risk/latest`, `GET .../risk/{assessment_id}`):
  `TRS = 0.30·S + 0.25·V + 0.25·U + 0.20·E`, formula version `TRS-1.1`,
  all components normalised to 0–100. This is the **proposed academic
  model** from the master prompt / Phase 0, not an established legal or
  industry standard. Bands: score < 25 Low, < 50 Medium, < 75 High,
  otherwise Critical. TRS-1.1 differs from TRS-1.0 only in V's category
  denominator (4 → 7, the Mathur 7 types); scores stored under TRS-1.0
  were not recalculated and are not directly comparable to TRS-1.1 scores.
- **Components from real computed data only** — S (Severity) is the
  review-weighted mean severity of counted findings (confirmed weight
  1.0, unreviewed 0.5, dismissed / false-positive excluded; high 100,
  medium 60, low 25); V (Visibility) is
  `0.7·(pages with findings / pages scanned) + 0.3·(distinct categories / 7)`;
  U (User Control) is `100·mean` of the journey drop-off
  (`1 − overall_conversion`, Phase 7) and the process-mining
  non-conformance (`1 − overall_fitness`, Phase 8); E (Evidence
  Confidence) is the review-weighted mean finding confidence. The
  slowest bottleneck transition is stored as evidence alongside U,
  not converted into a number (waiting time has no agreed 0–100
  scale in the brief — see `docs/phase9/DECISIONS.md`).
- **Missing data is honest**: a component with no input is `null`
  and its weight is renormalised away (the response lists
  `weights_used`); when no component has any input the score is
  `null` with status `insufficient_data` — never 0, which would claim
  the website was measured safe. A clean completed detection run
  (no counted findings) gives S = 0 and V = 0, which is a real
  measurement.
- **Assessments are append-only history**: every compute stores a
  new `risk_assessments` row (score, band, components, weights,
  full input snapshot, scope, `computed_at`, `computed_by_id`);
  stored rows are never updated, so a later formula version cannot
  silently rewrite an earlier score. Scope: optional `dataset_id` /
  `audit_job_id` (must belong to the org and website, else 404),
  `start`/`end` (inverted range is 422), `session_timeout_minutes`
  for the journey (default 30; process mining uses its Phase 8
  default of one trace per case).
- **Permissions**: `risk.read` — every role, including Viewer;
  `risk.compute` — Owner / Admin / Analyst only (a Viewer may read
  assessments but may not compute one). Non-members get 404.
- **Overview**: the `risk_assessments` module is now a real count of
  stored assessments instead of `not_implemented`.
- **Data**: new model `RiskAssessment`; Alembic migration
  `0006_phase9.py`. **Tests**: 20 new tests (14 pure TRS unit tests
  with hand-computed exact scores, including the 9-case band
  parametrisation, + 6 API tests), 198 pytest tests in total, all
  passing.

## What Phase 10 adds (Recommendation Engine, Workflow 9)

- **Business Priority Score (BPS)** (`POST .../websites/{website_id}/recommendations/generate`,
  `GET .../recommendations`, `GET .../recommendations/{id}`):
  `BPS = 0.40·I + 0.30·R + 0.20·F + 0.10·C`, formula version `BPS-1.0`,
  all components normalised to 0–100. This is the **proposed
  academic model** from the master prompt / Phase 0, not an
  objectively validated industry standard. Priority: score < 25 Low,
  < 50 Medium, < 75 High, otherwise Critical.
- **Components from real computed data only** — I (Business Impact)
  is the TRS severity value for a finding (high 100, medium 60, low
  25), `100 · drop-off rate` for a funnel step, or `100 · (slow
  transitions / all transitions)` for a bottleneck; R (Risk) is the
  latest TRS score for the website, or `null` when there is none;
  F (Frequency) is the share of counted findings sharing the rule,
  the share of sessions lost at the step, or the share of traces
  containing the slow transition; C (Feasibility) is a fixed
  proposed value per source (finding by category: preselection 90,
  scarcity 80, sneaking 60, hidden costs 50; journey 60; bottleneck
  50 — a judgement, not a measurement, and labelled as such in
  `docs/phase10/DECISIONS.md`). Missing components renormalise
  their weight away, as in Phase 9; no component present means
  `bps_score: null` and `priority: null`.
- **Generation is one recommendation per evidence item** — one per
  *confirmed* finding (unreviewed findings generate nothing), one
  per funnel step with drop-off, one for the slowest bottleneck
  transition. No risk-only recommendation: a high TRS with no
  finding, no drop-off and no bottleneck creates nothing. Every
  recommendation cites its evidence (finding ids, risk assessment
  id, funnel step with drop-off counts, bottleneck transition with
  waiting-time statistics) and its suggested action is a rule-based
  template filled from that evidence — no LLM, no generic advice.
  A re-generation **skips** sources that already have an open
  recommendation (returned in `skipped`); a terminal
  (Completed / Rejected / Cancelled) recommendation does not block
  a fresh one for the same source.
- **Lifecycle**: Draft → Pending Review → Approved → In Progress →
  Completed, plus Rejected and Cancelled (Pending Review may return
  to Draft for rework). Invalid transitions are 409. **Approving /
  rejecting requires Owner / Admin** — an Analyst gets 403.
  Every transition is recorded in `RecommendationHistory` with
  actor, from/to statuses and an optional note; content is editable
  only while Draft (409 otherwise), while assignee and due date may
  be set at any non-terminal stage.
- **Permissions**: `recommendation.read` — every role, including
  Viewer; `recommendation.generate` and `recommendation.update` —
  Owner / Admin / Analyst only. Non-members get 404.
- **Overview**: the `recommendations` module is now a real count of
  stored recommendations instead of `not_implemented`.
- **Data**: new models `Recommendation`, `RecommendationHistory`;
  Alembic migration `0007_phase10.py`. **Tests**: 20 new tests (14
  pure BPS unit tests with hand-computed exact scores, including
  the 9-case priority parametrisation, + 6 API tests), 218 pytest
  tests in total, all passing.

## What Phase 11 adds (Reports and Settings, Workflows 10 + 11)

- **Reports** (`POST /api/v1/organizations/{org_id}/reports`,
  `GET .../reports`, `GET .../reports/{id}`,
  `GET .../reports/{id}/export`): all seven report types from
  Workflow 10 — audit, dark-pattern findings, customer journey,
  process mining, risk assessment, management summary,
  improvement progress. A report aggregates only real data: the
  latest risk assessment (TRS), findings summary, journey funnel,
  process-mining summary and recommendations summary, with the
  report type, scope (website, date range, dataset/audit ids),
  `generated_at` and `generated_by`. The five single-source types
  require a website; management summary and improvement progress
  may be org-wide or for one website.
- **Reports are stored snapshots.** The generated content is saved
  as JSON on the report row and never changes afterwards — a later
  finding review or new recommendation does not rewrite a report
  already shown to a manager. Re-generating creates a new row.
  Generation is synchronous (`status: "generated"`); see
  `docs/phase11/DECISIONS.md` for why there is no async job.
- **Exports**: JSON (the stored snapshot), CSV (one real table
  per report type — per audit job, per finding, per funnel step,
  per DFG edge, per risk assessment, per key metric, per
  recommendation) and **PDF** (`format=pdf`, real reportlab output
  from the same snapshot — see `docs/pdf/DECISIONS.md`). HTML export
  is not built.
- **Settings** (`GET` / `PATCH /api/v1/organizations/{org_id}/settings`):
  one settings row per organization — timezone (IANA, validated),
  session timeout default (1–1440, default 30), default language
  (`vi` / `en`), and notification preferences.
  `notify_audit_completed` sends a real email to the org owners
  when SMTP is configured (see "What Email adds"); the other two
  preferences are stored only for now. Reading settings returns the
  documented defaults when no row exists; updating upserts
  (Owner / Admin only).
- **Roles** (`GET .../roles`): the real role → permission map, so
  a frontend can show what each role may do. User management
  itself (list / add / change role / remove members) already
  exists in Phase 2 and is not duplicated here.
- **Activity log** (`GET .../activity-log`, filters `action` /
  `entity_type` / `actor_id` / `start` / `end`): append-only
  record of key actions — `audit.created`, `finding.reviewed`,
  `risk.computed`, `recommendation.status_changed`,
  `report.generated`, `settings.updated`, `member.added`,
  `member.role_changed`, `member.removed` — each with actor,
  entity and timestamp. The entry is recorded in the same
  transaction as the action it describes.
- **Permissions**: `report.read` and `activity_log.read` — every
  role, including Viewer; `report.generate` — Owner / Admin /
  Analyst only. Non-members get 404.
- **Overview**: the `reports` module is now a real count of stored
  reports instead of `not_implemented` — every overview module now
  has a real data source.
- **Data**: new models `Report`, `OrganizationSettings`,
  `ActivityLog`; Alembic migration `0008_phase11.py`. **Tests**:
  10 new API tests (management-summary end-to-end with exact
  values, every report type + CSV matching its JSON, snapshot
  immutability, settings validation, activity-log recording and
  filters, Viewer read-only, cross-org 404, validation errors,
  overview count), 228 pytest tests in total, all passing. The
  Phase 3 overview test was updated: `reports` is now an
  available module with a real count (0 for an empty org), not
  `not_implemented`.

## What Phase 12 adds (MCP Integration, Workflow 12)

- **MCP server** (`MCP/`, official MCP Python SDK `mcp==2.3.0`,
  `MCPServer` — the v2 API; `FastMCP` was renamed in mcp 2.x).
  It is an **optional add-on**: the REST API works fully when the
  server is not running, and the server never starts the API.
  See `MCP/README.md` and `docs/phase12/DECISIONS.md`.
- **Auth**: the caller authenticates with a TrustCheckout **access
  JWT** — the same token login issues. No anonymous mode, no
  separate MCP credential store (logout revokes MCP access too).
  stdio takes the token from `MCP_ACCESS_TOKEN` at startup
  (validated at startup — a bad token exits immediately with a
  clear message); streamable HTTP takes it per request from
  `Authorization: Bearer <token>` (a missing header is never
  silently authenticated as the startup user). Every tool /
  resource / prompt then checks organization membership
  (non-members get `not_found`, exactly like the REST API).
- **14 tools** — 13 read-only, 1 gated write. Reads call the real
  Phase 1–11 service layer: `list_organizations`,
  `get_organization_overview`, `list_websites`,
  `get_website_details`, `list_audit_jobs`, `get_audit_status`,
  `list_dark_pattern_findings`, `get_finding_evidence` (the stored
  HTML snapshot, first 2,000 characters, with a note that the full
  file reproduces the detection), `get_customer_journey_summary`,
  `get_process_mining_summary`, `get_risk_assessment`,
  `list_recommendations`, `list_reports`. The write tool,
  `create_audit_job`, needs **both** the `audit.create` role
  permission **and** an explicit `confirm=true` argument (the
  client's human approval); without it, it fails with
  `approval_required` and creates nothing. It goes through the same
  `create_audit` + dispatch path as `POST /audits`, so the
  archived-website check (409) applies unchanged.
  `create_report_job` is deliberately not exposed (see
  `docs/phase12/DECISIONS.md`).
- **5 resources** (`trustcheckout://…`): organization overview,
  website, latest risk assessment, audit report, report snapshot.
- **4 prompts**: `explain_website_audit`,
  `summarize_checkout_abandonment`,
  `explain_dark_pattern_finding`, `prioritize_recommendations`.
  Each embeds the real data verbatim with source IDs plus the
  guardrails (findings are signals, not proof; TRS/BPS are proposed
  academic models; no inventing numbers; no approving
  recommendations — a human decides).
- **Errors**: handler errors carry a stable code
  (`unauthenticated` / `forbidden` / `not_found` / `validation` /
  `conflict` / `approval_required`) and reach the client as an
  `is_error` result reading e.g.
  `[not_found] No risk assessment has been computed for this website
  yet`. Every tool call writes one structured log line (tool, user,
  org, arguments with secret-looking keys redacted, duration,
  outcome).
- **Run**: `MCP_ACCESS_TOKEN=<access JWT> python -m server.main
  --transport stdio` (from `MCP/`), or `--transport
  streamable-http --port 8001` for hosted clients. Claude Desktop
  config example in `MCP/README.md`.
- **Tests**: 27 new tests in `MCP/mcp_tests/` (24 handler /
  resource / prompt tests + 3 protocol tests that drive the real
  server over stdio and live streamable HTTP with a real MCP
  client), 255 pytest tests in total across Backend (228) + MCP
  (27), all passing.

## What Phase 13 adds (System Validation and Demonstration, final phase)

Phase 13 adds **no business endpoint and no migration** — it
validates everything Phases 1–12 built, with executable checks
instead of a checklist document. See `docs/phase13/DECISIONS.md`,
`DEMO.md`, `SECURITY.md`, `PERFORMANCE.md` and the final
academic report `docs/phase13/REPORT.md`.

- **End-to-end test** (`Backend/tests/test_e2e_full_flow.py`):
  the whole business flow through the real API — register →
  verify → login → organization → website → verification → CSV
  import → audit → detection → human review → funnel → process
  mining → risk → recommendations (+ full lifecycle) → report →
  export → settings → overview → activity log — asserting the
  real outputs at every step (funnel 10 → 7 → 5 → 3 → 2,
  conversion 0.2, fitness ≈ 0.7133, TRS recomputed from the
  returned components, 7 recommendations, report snapshot
  values, all 8 overview modules `available`). Plus an
  empty-website test: every step returns an honest empty result
  (funnel all zeros with `null` rates, TRS `null` /
  `insufficient_data`, 0 recommendations), never a fabricated
  number. The audit in the E2E test uses the Phase 6 fixture
  collector — a completed audit against a real public site still
  cannot run in this VM (SSRF guard + blocked browser egress);
  the docstring says so.
- **Demo dataset** (`Backend/tests/fixtures/demo_events.csv`):
  the labelled 10-case / 30-event dataset, generated from the
  same plan the process-mining tests use; a test asserts the
  file and the test fixture are identical, so they cannot drift.
- **Demo script** (`Backend/scripts/demo_scenario.py`): the
  whole demonstration as a runnable script —
  `cd Backend && python scripts/demo_scenario.py` (~5 s) — whose
  printed numbers are the expected outputs in
  `docs/phase13/DEMO.md` (TRS 69.4583 High, top recommendation
  BPS 71.8375, 7 recommendations, 1 report).
- **Security checks** (`Backend/tests/test_security_phase13.py`):
  the authorization matrix as one test (Viewer read-only on
  every write, Analyst cannot approve recommendations,
  cross-org 404 never 403, unauthenticated 401), the SSRF guard
  (localhost / private / loopback / link-local / metadata /
  non-http(s) all rejected before any fetch), input validation
  (bad payloads → 422 with the error envelope), and secret
  hygiene (no `.env` in the repo, `.env.example` holds no real
  secret, no long literal assigned to a secret-looking variable
  in the shipped source). What was *not* checked — penetration
  test, dependency-vulnerability scan, rate limiting (not
  implemented), production TLS review — is listed in
  `docs/phase13/SECURITY.md`, not claimed.
- **Performance checks** (`Backend/tests/test_performance_phase13.py`):
  one timed call per heavy endpoint on the fixture data
  (slowest: risk compute, 0.104 s; all inside a 30 s bound).
  No load-test tool was run and no throughput figure is
  claimed — a load test against a single-user SQLite TestClient
  would measure the harness, not the product. See
  `docs/phase13/PERFORMANCE.md`.
- **Tests**: 21 new tests (2 E2E, 18 security, 1 performance),
  **249 pytest tests in Backend + 27 in MCP = 276 in total, all
  passing.**

## Frontend (real app, built from scratch)

`Frontend/` is a real React 19 + TypeScript + Vite + Tailwind CSS 4 app
with shadcn-style UI components, wired to the real `/api/v1` backend.
Alan's Shadcn Admin repo was never provided, so there was nothing to
migrate verbatim — the app was built from scratch following the stack
and the target structure in `docs/phase1/MIGRATION.md`. See
`docs/frontend/DECISIONS.md` for the stack and wire-shape decisions.

- **Run**: `cd Frontend && npm install && npm run dev` (serves on
  `http://localhost:5173` — the backend's default `CORS_ORIGINS` allow
  this origin; `npm run preview` uses the same port for the same
  reason). The backend must run on `http://localhost:8000` (or set
  `VITE_API_URL` in `Frontend/.env`, see `Frontend/.env.example`).
- **Build / typecheck**: `npm run build` (tsc + vite) and
  `npm run typecheck` (`tsc -b`) — both must pass.
- **Auth**: real register/login against `/auth/*` (JWT HttpOnly cookie,
  `withCredentials`); email-verification state is handled, Google login
  calls the real `/auth/google` when `VITE_GOOGLE_CLIENT_ID` is set and
  otherwise shows as unavailable — never a fake Google login.
- **Sections**: the same 12 as the prototype — Overview, Website
  Management, Website Audit, Dark Pattern Detection, Data Management,
  Customer Journey, Process Mining, Risk Assessment, Recommendations,
  Reports, Pricing & Billing, Settings — every one wired to the real
  endpoints (CSV upload → preview → confirm, audit jobs, finding
  review, funnel/sessions, DFG/variants/bottlenecks/conformance, risk
  compute, recommendation lifecycle, report JSON/CSV export, org
  settings, activity log, billing plans/subscription/orders + SePay
  checkout: create order → transfer instructions page polls while
  pending until the webhook confirms, then Paid).
- **VI/EN + light/dark** work across the whole app (persisted in
  `localStorage`).
- **No AI slop**: no fake KPIs, no dead buttons, no invented data.
  Empty states say what is empty; TRS/fitness `null` renders as "—"
  with an honest note. API keys and recurring billing are labelled
  Not implemented / Planned in the UI, never rendered as working.
  The two chatbots answer only from the curated knowledge base and
  the org's real data, and say plainly when they do not know.
- **Verified 2026-12-02** with a real Chromium browser against
  `vite preview` + the backend (SQLite, test VNPay keys): register →
  verify → login → org → website → CSV import (30 events) → funnel →
  risk compute (TRS 54.3333 High, journey-only) and a Growth/BIDV
  purchase creating a real pending order with a
  `sandbox.vnpayment.vn` payment URL. See `docs/frontend/DECISIONS.md`.

## What Email adds (SMTP, real outgoing mail)

- **SMTP mailer** (`Backend/app/services/email_service.py`, stdlib
  `smtplib` only — no new dependency): configured with
  `EMAIL_ENABLED` / `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` /
  `SMTP_PASSWORD` / `SMTP_FROM` / `SMTP_USE_TLS` /
  `SMTP_TIMEOUT_SECONDS` / `FRONTEND_BASE_URL`. Port 465 uses
  implicit TLS, otherwise STARTTLS when enabled. Blank host (or
  `EMAIL_ENABLED=false`) means no mail is sent.
- **Verification email on register** — the link points at the
  frontend route `{FRONTEND_BASE_URL}/verify-email?token=...`.
  When email is configured the register response **never** exposes
  the token (`dev_verification_url` is null); the dev hook
  (`DEV_EXPOSE_VERIFICATION_TOKEN`) only works in dev *and* only
  when email is not configured, and `ENV=prod` now rejects it
  outright. A verification-confirmation email is sent after a
  successful verify.
- **Payment receipt** — after a verified IPN activates a
  subscription, the payer (order creator) gets a receipt email
  (plan, amount in VND, txn ref, paid time), in the org's
  `default_language`.
- **Audit-completed notification** — only when the org opted in
  (`notify_audit_completed` in org settings): the org's owners get
  an email with website, status, pages collected/failed and the
  dark-pattern finding count.
- **Failure semantics**: mail never fails the triggering operation.
  Register still registers, a paid IPN still activates, an audit
  still completes. Every attempt is recorded in the new `email_log`
  table (recipient, template, subject, sent/failed + short error —
  never the body, which contains the verification token). Templates
  are plain-text files under `Backend/app/templates/email/` in
  `vi` and `en`; verification mail defaults to Vietnamese (no
  language preference exists yet for a brand-new account).
- **Not built**: resend/retry endpoint for failed mail, failed-
  payment emails, per-user language preference, HTML email
  (plain text only). See `docs/email/DECISIONS.md`.

## What is NOT implemented yet

- **Email follow-ups** — no resend/retry endpoint for a failed
  email (check `email_log` and re-trigger the operation instead),
  no failed-payment email, no per-user language preference, and
  plain-text mail only (no HTML templates).
- **HTML report export** — PDF is implemented (`format=pdf`,
  reportlab); HTML export is not built (it would need a second
  renderer for the same content).
- **API keys and integrations** — Workflow 11 lists them, with "Do not
  build every enterprise feature in the MVP". No API-key or
  integration endpoint, key or config field exists yet.
- **Scheduled / recurring reports** — report generation is on demand
  only. There is no report deletion either: reports are history.
- **Async import processing** — Phase 4 confirm runs synchronously;
  the `processing` status exists so a Phase 5 worker can take over
  large files without changing the API.
- **Object storage (S3-compatible)** — uploads use the local storage
  adapter under `STORAGE_PATH` (Phase 0 §5.3 allows this); the setting
  is the seam a future adapter plugs into.
- **Billing follow-ups** — recurring auto-charge (the open
  decision), refunds, invoices/receipts,
  proration on plan change, MCP billing tools. The SePay bank-transfer
  + webhook flow itself is implemented (Phase B above) and was verified
  live in SePay Test mode on 2026-12-03.
- **Recurring / scheduled audits, audit deletion / re-run, evidence
  download endpoint** — not in Phase 5; see `docs/phase5/DECISIONS.md`.
- **Frontend migration** — the existing Shadcn Admin repo is **not** in
  this folder and was **not** migrated here (see
  `docs/phase1/MIGRATION.md`). Instead, a real Frontend was built from
  scratch in `Frontend/` (see "Frontend" above), wired to the real
  backend.
- **MCP** — Phase 12 is implemented (see above). Not exposed as
  MCP tools: report generation (`create_report_job` — a human
  should choose the scope in the app) and any write other than the
  gated `create_audit_job`.
- **Rate limiting** — the master prompt lists it as a minimum
  security requirement, but no phase implemented it. No
  rate-limit behaviour exists to rely on.
- **Chatbots** — the public sales chatbot (landing-page widget,
  curated knowledge base + live plan table, no LLM) and the
  authenticated product assistant (answers from the org's real
  data) are implemented. See `docs/chatbots/DECISIONS.md`.
- **Load testing / penetration testing / dependency-vulnerability
  scan** — not run (see `docs/phase13/SECURITY.md` and
  `docs/phase13/PERFORMANCE.md`).

## Quick start (without Docker)

Requires Python 3.12.

```bash
cd Backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
cp ../.env.example .env        # edit DATABASE_URL / REDIS_URL if needed
alembic upgrade head           # creates the Phase 1 + Phase 2 tables
uvicorn app.main:app --reload --port 8000
curl http://localhost:8000/health
curl http://localhost:8000/api/v1/health
```

Without PostgreSQL running, `/api/v1/health` reports `degraded`
(and 503) — that is the intended behaviour, not an error. The app still
starts and `/health` still returns 200. Auth, website and import
endpoints only need the database; Redis is only the RQ queue for the
full Playwright audit worker (Phase 5). Since batch 26.73 a blank or
absent `REDIS_URL` means that worker is not enabled: health reports
Redis as `disabled`, the service is not degraded for that alone, and
audits run inline in the API process. A configured but unreachable
Redis still reports `down` and makes the service `degraded`.

**Running audits locally — install the browser first:**

```bash
pip install playwright
playwright install chromium   # downloads ~200 MB of browser binaries
```

If the download fails with `ENOSPC: no space left on device`, the
OS temp dir is too small (in the build VM `/tmp` is a 512 MB tmpfs):
point `TMPDIR` at a directory on the main disk first, e.g.
`TMPDIR=$HOME/tmp-playwright playwright install chromium`.

**On Windows, the uvicorn command needs `--loop`** — with
`--reload`, uvicorn picks the Selector event loop, which cannot
start Playwright's driver subprocess, and audits fail with
`NotImplementedError` (see `docs/phase5/DECISIONS.md`):

```bash
uvicorn app.main:app --reload --port 8000 --loop app.core.event_loop:windows_proactor_loop_factory
```

(Running without `--reload` also works on Windows: uvicorn then
picks the Proactor loop by itself.)

Then start the API **and** the worker (two terminals; the worker
needs Redis — without it, audits fall back to inline execution):

```bash
# terminal 1: API (as above)
uvicorn app.main:app --reload --port 8000
# terminal 1 on Windows: add --loop (see above) or audits fail with NotImplementedError
uvicorn app.main:app --reload --port 8000 --loop app.core.event_loop:windows_proactor_loop_factory
# terminal 2: audit worker (listens on the RQ "audits" queue)
python -m app.worker.audit_worker
# one job only, then exit (useful for debugging):
python -m app.worker.audit_worker --job-id <AUDIT_JOB_ID>
```

**Local dev without PostgreSQL:** point `DATABASE_URL` at SQLite
(four slashes for an absolute path — three slashes is a *relative* path
in SQLAlchemy and fails with "unable to open database file"):

```bash
DATABASE_URL="sqlite+aiosqlite:////tmp/trustcheckout.db" alembic upgrade head
DATABASE_URL="sqlite+aiosqlite:////tmp/trustcheckout.db" uvicorn app.main:app --port 8000
```

SQLite is a dev convenience only; production is PostgreSQL. The test
suite uses its own throwaway SQLite file per test.

**End-to-end smoke test** (with `DEV_EXPOSE_VERIFICATION_TOKEN=true`):

```bash
# register (dev_verification_url is returned only in dev)
curl -s -c cookies.txt -X POST localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"name":"Ada","email":"ada@example.com","password":"CorrectHorseBatteryStaple1!"}'
# verify using the token from the response, then login (sets tc_access/tc_refresh cookies)
curl -s -X POST "localhost:8000/api/v1/auth/verify-email?token=<TOKEN>"
curl -s -c cookies.txt -X POST localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"ada@example.com","password":"CorrectHorseBatteryStaple1!"}'
# create an org, then a website (replace ORG_ID)
curl -s -b cookies.txt -X POST localhost:8000/api/v1/organizations \
  -H 'Content-Type: application/json' -d '{"name":"Acme Shop"}'
curl -s -b cookies.txt -X POST localhost:8000/api/v1/organizations/<ORG_ID>/websites \
  -H 'Content-Type: application/json' \
  -d '{"name":"Acme Shop","url":"https://example.com","category":"fashion"}'
```

## Quick start (with Docker)

Requires Docker and Docker Compose (not available in the build VM used for
this skeleton, so this path was **not** run here — see "Verification" below).

```bash
cp .env.example .env           # fill in SECRET_KEY; leave SePay keys blank until configured
docker compose -f Infra/docker-compose.yml up -d --build
curl http://localhost:8000/api/v1/health
docker compose -f Infra/docker-compose.yml down
```

The API waits for `db` and `redis` to be healthy before starting.
PostgreSQL data lives in a named Docker volume (`trustcheckout-db-data`).
The `worker` service is built with the Playwright browsers installed
(`INSTALL_PLAYWRIGHT_BROWSERS=true`) and runs
`python -m app.worker.audit_worker`.

## Deploy demo miễn phí (Vercel + Render)

Frontend lên Vercel (free), backend + PostgreSQL lên Render (free, không
cần thẻ). File `render.yaml` ở gốc repo (Blueprint: 1 web service +
1 database Postgres free), file `Frontend/vercel.json` (SPA fallback).
Hướng dẫn từng bước — tài khoản cần tạo, biến môi trường phải nhập trên
dashboard, UptimeRobot giữ backend không ngủ, đổi webhook SePay sang URL
Render, giới hạn của gói free và checklist ngày demo — ở
`docs/deploy/DEMO_FREE.md`.

## Tests

```bash
cd Backend
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
python -m pytest -q
ruff check app tests alembic
ruff format --check app tests alembic
```

Tests use `TestClient` with a throwaway file-based SQLite database per
test (PostgreSQL is not required to run them); the health-check tests
monkeypatch the DB/Redis probes. Google login tests monkeypatch the
server-side token verification — no call to Google is made. Uploaded
CSVs in tests land in a throwaway temp directory (`STORAGE_PATH` is
set to one by `tests/conftest.py`), never in the repository's
`storage/` folder. Run pytest as `python -m pytest`, not bare
`pytest`: the test modules import `tests.conftest`, which needs the
project root on `sys.path`.

MCP tests live in `MCP/mcp_tests/` and run the same way from `MCP/`
(see `MCP/README.md`); they reuse the Backend fixtures and drive
the real MCP server over stdio and live streamable HTTP.

## Environment variables

Copy `.env.example` to `.env`. Key variables:

| Variable | Default (dev) | Notes |
| --- | --- | --- |
| `ENV` | `dev` | `dev` / `prod`. `prod` requires `SECRET_KEY` and forbids CORS `*`. |
| `DATABASE_URL` | `postgresql+psycopg_async://trustcheckout:trustcheckout@localhost:5432/trustcheckout` | Async SQLAlchemy URL. SQLite (`sqlite+aiosqlite:////abs/path.db`) works for local dev. |
| `REDIS_URL` | *(blank)* | RQ queue for the full Playwright audit worker only. Blank/absent = worker not enabled (health: Redis `disabled`, audits inline). Docker Compose sets `redis://redis:6379/0`; a local Redis is `redis://localhost:6379/0`. |
| `SECRET_KEY` | *(none — dev default is a clearly-marked dev value)* | **Required in prod.** Signs the JWTs (there is no separate `JWT_SECRET` variable by design — see `docs/phase2/DECISIONS.md`). Never commit a real value. |
| `CORS_ORIGINS` | `http://localhost:5173,http://localhost:3000` | Comma-separated. No `*` in prod. |
| `LOG_LEVEL` | `INFO` | |
| `GOOGLE_CLIENT_ID` | *(blank)* | Google OAuth. Blank = `/auth/google` returns 503 `google_not_configured`. Set it to enable real Google login. |
| `GOOGLE_CLIENT_SECRET` | *(blank)* | Reserved for a future server-side code exchange; the Phase 2 flow verifies ID tokens and does not use it. |
| `JWT_ACCESS_TOKEN_EXPIRES_MINUTES` | `15` | Access-token lifetime. |
| `JWT_REFRESH_TOKEN_EXPIRES_DAYS` | `30` | Refresh-token lifetime. |
| `DEV_EXPOSE_VERIFICATION_TOKEN` | `false` | **Dev only.** When `true`, register returns the verification URL and logs it. Never `true` in prod. |
| `STORAGE_PATH` | `storage/uploads` | Local directory for uploaded CSVs (Phase 4) and audit evidence (Phase 5, `audits/<job_id>/`). Files are stored as `{import_job_id}.csv` / `page-<nnn>.html`. |
| `MAX_UPLOAD_SIZE_MB` | `10` | Maximum CSV upload size. Larger files are rejected with 413. |
| `MAX_IMPORT_ROWS` | `100000` | Maximum data rows per import. Larger files are rejected at preview with 422. |
| `JOURNEY_SESSION_TIMEOUT_MINUTES` | `30` | Default session timeout (minutes) for journey analytics. A new session starts when the gap since the previous event in the same case exceeds it. Overridable per request (1–1440). |
| `AUDIT_MAX_PAGES` | `20` | Default crawl page limit when the caller does not set `max_pages`. |
| `AUDIT_MAX_DEPTH` | `2` | Default crawl depth when the caller does not set `max_depth`. |
| `AUDIT_PAGE_TIMEOUT_SECONDS` | `30` | Per-page Playwright navigation timeout. |
| `AUDIT_MAX_HTML_BYTES` | `2097152` | HTML snapshot cap per page (2 MiB). |
| `AUDIT_MAX_EVIDENCE_MB` | `50` | Total evidence cap per audit (MiB). |
| `AUDIT_REQUEST_DELAY_SECONDS` | `0.25` | Delay between page loads in a crawl. |
| `AUDIT_CAPTURE_SCREENSHOTS` | `false` | Default for the `capture_screenshots` audit option. |
| `AUDIT_QUEUE_NAME` | `audits` | RQ queue the worker listens on. |
| `AUDIT_JOB_TIMEOUT_SECONDS` | `1800` | RQ job timeout for one audit (30 min). |
| `SEPAY_WEBHOOK_SECRET` | *(blank)* | SePay webhook HMAC secret (Test mode → Tích hợp Webhook). Blank = `/billing/orders` answers 503 `sepay_not_configured`. |
| `SEPAY_BANK_CODE`, `SEPAY_BANK_NAME`, `SEPAY_ACCOUNT_NUMBER`, `SEPAY_ACCOUNT_HOLDER` | *(blank)* | The merchant's receiving bank account for transfer instructions (e.g. BIDV). Blank = 503 `sepay_not_configured`. |
| `SEPAY_WEBHOOK_URL` | `http://localhost:8000/api/v1/billing/sepay/webhook` | Documentation only: the webhook destination is set in the SePay dashboard, never sent by the backend. |
| `MCP_TRANSPORT` | `stdio` | MCP transport: `stdio` (default) or `streamable-http`. |
| `MCP_ACCESS_TOKEN` | *(blank)* | Required for stdio: an access JWT from a login. Leave blank for streamable HTTP (token per request). |
| `MCP_HTTP_HOST`, `MCP_HTTP_PORT` | `127.0.0.1`, `8001` | Bind address for streamable HTTP. |

## Endpoints (the complete list — nothing else exists)

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/health` | Liveness: `{"status": "ok", "service": "trustcheckout-api"}` |
| `GET` | `/api/v1/health` | Readiness: `{"status": "ok"\|"degraded", "checks": {"database": {...}, "redis": {...}}}` |
| `POST` | `/api/v1/auth/register` | Register (201). Dev only: returns `dev_verification_url`. |
| `POST` | `/api/v1/auth/verify-email` | Verify email. Token as JSON body `{"token": ...}` or `?token=...`. |
| `POST` | `/api/v1/auth/login` | Login. 403 if email unverified. Sets `tc_access` + `tc_refresh` HttpOnly cookies. |
| `POST` | `/api/v1/auth/refresh` | Rotate refresh token, issue a new access cookie. |
| `POST` | `/api/v1/auth/logout` | Revoke this session, clear cookies. |
| `POST` | `/api/v1/auth/logout-all` | Revoke all sessions for the user. |
| `GET` | `/api/v1/auth/me` | Current user. |
| `POST` | `/api/v1/auth/google` | Google login with an ID token. 503 when not configured. |
| `POST` | `/api/v1/organizations` | Create organization (caller becomes Owner). |
| `GET` | `/api/v1/organizations` | List my organizations (paginated). |
| `GET` | `/api/v1/organizations/{org_id}` | Get org. 404 for non-members. |
| `PATCH` | `/api/v1/organizations/{org_id}` | Update org (Owner/Admin). |
| `GET` | `/api/v1/organizations/{org_id}/members` | List members. |
| `POST` | `/api/v1/organizations/{org_id}/members` | Add member by email (Owner/Admin). |
| `PATCH` | `/api/v1/organizations/{org_id}/members/{user_id}` | Change a member's role (Owner only for Owner role). |
| `DELETE` | `/api/v1/organizations/{org_id}/members/{user_id}` | Remove a member. Last Owner is protected. |
| `GET` | `/api/v1/organizations/{org_id}/overview` | Business overview: real website/member/verification aggregates and real counts for every module (Phase 3, extended to Phase 11). |
| `POST` | `/api/v1/organizations/{org_id}/websites` | Create website (Owner/Admin/Analyst). 409 on duplicate domain. |
| `GET` | `/api/v1/organizations/{org_id}/websites` | List websites (paginated, `status` + `q` filters). |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}` | Get website. |
| `PATCH` | `/api/v1/organizations/{org_id}/websites/{website_id}` | Update website. Changing the URL resets verification. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/archive` | Archive website. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/suspend` | Suspend website. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/verification` | Create/get verification instructions (meta tag or file). |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/verify` | Attempt verification (optional `{"method": "file"}`). |
| `POST` | `/api/v1/organizations/{org_id}/imports` | Upload a CSV (multipart: `file`, `website_id`, optional `name`). 201 with detected columns + suggested mapping. |
| `GET` | `/api/v1/organizations/{org_id}/imports` | List import jobs (paginated, `status` + `website_id` filters). |
| `GET` | `/api/v1/organizations/{org_id}/imports/{import_id}` | Get an import job incl. quality report. |
| `GET` | `/api/v1/organizations/{org_id}/imports/{import_id}/errors` | List validation errors (paginated, row order). |
| `POST` | `/api/v1/organizations/{org_id}/imports/{import_id}/preview` | Validate rows against a column mapping (no commit). |
| `POST` | `/api/v1/organizations/{org_id}/imports/{import_id}/confirm` | Commit valid rows as a Dataset (201). 422 when no row is valid. |
| `GET` | `/api/v1/organizations/{org_id}/datasets` | List datasets (paginated, `website_id` filter). |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}` | Get a dataset. |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}/events` | List events (paginated, `activity` + `start`/`end` filters). |
| `DELETE` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}` | Delete a dataset + its events (Owner/Admin). Import job kept. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits` | Create an audit job (202). 409 when the website is archived. Owner/Admin/Analyst. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits` | List audit jobs (paginated, `status` filter). |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}` | Get an audit job. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}/report` | Audit report: job, summary counts, pages, evidence list. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}/cancel` | Cancel a queued/running audit. 409 otherwise. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}/detect` | Run dark-pattern detection over a completed audit (201, run + findings). 409 when the audit is not completed. Owner/Admin/Analyst. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}/detection-runs` | List detection runs for an audit (paginated). |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/audits/{audit_id}/findings` | List findings for an audit (paginated, `category` + `severity` + `status` filters). |
| `GET` | `/api/v1/organizations/{org_id}/findings` | List findings org-wide (paginated, `category` + `severity` + `status` + `audit_id` + `website_id` filters). |
| `GET` | `/api/v1/organizations/{org_id}/findings/{finding_id}` | Get one finding, with its evidence reference. |
| `POST` | `/api/v1/organizations/{org_id}/findings/{finding_id}/review` | Human review: `confirmed` / `dismissed` / `false_positive` + optional note. 409 if already reviewed. Owner/Admin/Analyst. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/journey/funnel` | Checkout funnel over the website's events (optional `dataset_id`, `start`/`end`, `session_timeout_minutes`). |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/journey/sessions` | Paginated sessions for the funnel (newest first), with the funnel summary included. |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}/journey/funnel` | Checkout funnel scoped to one dataset. |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}/journey/sessions` | Paginated sessions for one dataset. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/process-mining/dfg` | Directly-follows graph (PM4Py) over the website's events (optional `dataset_id`, `start`/`end`, `session_timeout_minutes`). |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/process-mining/variants` | Process variants with trace counts. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/process-mining/bottlenecks` | Waiting time per transition, slowest first. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/process-mining/conformance` | Token-replay fitness vs the canonical funnel, with per-case deviations. |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}/process-mining/dfg` | DFG scoped to one dataset. |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}/process-mining/variants` | Variants scoped to one dataset. |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}/process-mining/bottlenecks` | Bottlenecks scoped to one dataset. |
| `GET` | `/api/v1/organizations/{org_id}/datasets/{dataset_id}/process-mining/conformance` | Conformance scoped to one dataset. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/risk/compute` | Compute a new TRS assessment (201). Owner/Admin/Analyst. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/risk` | List risk assessments, newest first (paginated). |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/risk/latest` | Newest risk assessment. 404 when none computed. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/risk/{assessment_id}` | One stored risk assessment, with the input snapshot. |
| `POST` | `/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/generate` | Generate Draft BPS recommendations from real findings/journey/process-mining/risk inputs (201). Owner/Admin/Analyst. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/recommendations` | List recommendations, highest BPS first (paginated, `status` + `priority` + `source_type` + `assignee_id` filters). |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/{recommendation_id}` | Get one recommendation, with BPS components and evidence. |
| `GET` | `/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/{recommendation_id}/history` | Lifecycle history for a recommendation (paginated). |
| `PATCH` | `/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/{recommendation_id}/status` | Move through the lifecycle. 409 on an invalid transition; approving/rejecting as Analyst is 403. Owner/Admin/Analyst. |
| `PATCH` | `/api/v1/organizations/{org_id}/websites/{website_id}/recommendations/{recommendation_id}` | Assign, set a due date, edit content while Draft (409 otherwise). Owner/Admin/Analyst. |
| `POST` | `/api/v1/organizations/{org_id}/reports` | Generate a report from real data and store the snapshot (201). Owner/Admin/Analyst. |
| `GET` | `/api/v1/organizations/{org_id}/reports` | List reports, newest first (paginated, `report_type` + `website_id` filters; snapshots omitted). |
| `GET` | `/api/v1/organizations/{org_id}/reports/{report_id}` | One stored report, with its snapshot content. |
| `GET` | `/api/v1/organizations/{org_id}/reports/{report_id}/export` | Export the stored snapshot as JSON (`format=json`, default), CSV (`format=csv`) or PDF (`format=pdf`, real reportlab file). |
| `GET` | `/api/v1/organizations/{org_id}/settings` | Organization settings (defaults when none saved). |
| `PATCH` | `/api/v1/organizations/{org_id}/settings` | Update settings (upsert). Owner/Admin. |
| `GET` | `/api/v1/organizations/{org_id}/roles` | Roles and the real permission map. |
| `GET` | `/api/v1/organizations/{org_id}/activity-log` | Append-only activity log, newest first (paginated, `action` + `entity_type` + `actor_id` + `start`/`end` filters). |
| `GET` | `/api/v1/billing/plans` | The four sample plans. |
| `POST` | `/api/v1/organizations/{org_id}/billing/orders` | Create a SePay payment order, returns the bank transfer instructions (201). `provider` must be `sepay`; 422 on anything else. 503 `sepay_not_configured` without the SePay settings. Owner/Admin. |
| `GET` | `/api/v1/billing/providers` | Payment providers with a `configured` flag (SePay only). Verified user. |
| `GET` | `/api/v1/organizations/{org_id}/billing/orders` | Payment history, newest first (paginated). |
| `GET` | `/api/v1/organizations/{org_id}/billing/orders/{order_id}` | One payment order, with its subscription status. |
| `GET` | `/api/v1/organizations/{org_id}/billing/subscription` | Current subscription, or `null` (Free plan). |
| `POST` | `/api/v1/organizations/{org_id}/billing/subscription/cancel` | Cancel at period end. Owner/Admin. |
| `GET` | `/api/v1/organizations/{org_id}/billing/entitlements` | Effective plan + website/audit usage vs limits. |
| `POST` | `/api/v1/billing/sepay/webhook` | SePay webhook — the only activation path. Verifies the HMAC-SHA256 signature over the raw body, payment code and amount; duplicate is a no-op. Always HTTP 200 with exactly `{"success": true}` when processed. Public. |
| `GET` | `/api/v1/chat/public/topics` | Suggested questions the public sales bot can answer (public). |
| `POST` | `/api/v1/chat/public` | Public sales bot — answers from the curated knowledge base + live plan table. Rate-limited 30 req / 60 s per IP (in-memory). Public. |
| `POST` | `/api/v1/organizations/{org_id}/chat/assistant` | Product assistant — answers from the org's real data. Any org member (Viewer included). |
| `GET` | `/docs` | OpenAPI docs (FastAPI, dev only in practice) |
| `GET` | `/openapi.json` | OpenAPI schema |

Every error response uses the envelope
`{"error": {"code": "...", "message": "...", "details": ...}}`.

## Verification (what was actually run for this delivery, 2026-12-01)

- `pytest -q`: **53 passed** in ~24 s (unit + API tests, throwaway
  SQLite per test; no PostgreSQL/Redis needed).
- `ruff check app tests alembic` and `ruff format --check app tests
  alembic`: all checks passed.
- `alembic upgrade head` against a file SQLite database: ran
  `0001_initial` → `0002_phase2`; tables created: `users`,
  `organizations`, `organization_members`, `sessions`,
  `email_verifications`, `websites`, `website_verifications`,
  `alembic_version` at `0002_phase2`.
- `uvicorn` started locally (SQLite + `DEV_EXPOSE_VERIFICATION_TOKEN=true`)
  and the full flow was curled end-to-end: register → verify-email via
  `?token=` → login (HttpOnly `tc_access`/`tc_refresh` cookies set) →
  `me` → create org → create website (201, verification token + meta-tag
  instructions returned) → duplicate domain → **409** → list websites
  (1 item, paginated) → verify attempt → refresh → logout → `me` → **401**.
  Login before verification → **403**; wrong password → **401**.
  Exact responses are in the delivery report.
- Live verify attempt caveat: in this VM, DNS resolves `example.com` to
  a non-public address, so the SSRF guard blocked the fetch
  (`"Hostname 'example.com' resolves to a non-public address"`,
  `verified: false`, attempt recorded, status `verification_failed`).
  That is the guard working as designed. The *success* path (meta tag
  found → `verified`, file found → `verified`) is covered by pytest
  with a mocked fetcher.
- `docker compose -f Infra/docker-compose.yml config` was **not** run here:
  Docker is not installed in this VM (`docker: command not found`). The
  Compose file is unchanged from Phase 1 and is validated by CI
  (`docker compose config` step in `.github/workflows/ci.yml`); run
  `docker compose up` on a machine with Docker before relying on it.

## Verification (Phase 3, 2026-12-01)

- `pytest -q`: **59 passed** (53 Phase 1+2 tests + 6 new overview
  tests), in ~27 s. `ruff check` and `ruff format --check` pass.
- No migration in Phase 3: `alembic upgrade head` still ends at
  `0002_phase2` (verified in the live run below).
- `uvicorn` started locally (SQLite, `DEV_EXPOSE_VERIFICATION_TOKEN=true`)
  and the overview was curled end-to-end: register → verify → login →
  create org → create 3 websites → suspend 1 → archive 1 → overview.
  The overview returned `websites.total: 3` with
  `by_status: {pending_verification: 1, verified: 0,
  verification_failed: 0, suspended: 1, archived: 1}`,
  `verified_percentage: 0.0`, `members.total: 1`, all 3 websites in
  `recent_websites`, `verification.total_attempts: 0`, and all eight
  future modules as `not_implemented` with `count: null`. Unauthenticated
  overview → **401** (`Authentication required`); another user's
  overview of the same org → **404** (`Organization not found`).
  `/api/v1/health` reported `degraded` because Redis was not running
  (database check `ok`) — the intended behaviour, not an error.

## Next step: Phase 7 — Customer Journey Analytics

Event processing, sessionization, funnel metrics, conversion and
drop-off analysis over the datasets Phase 4 imports (Workflow 6).

## Verification (Phase 4, 2026-12-01)

- `python -m pytest -q`: **81 passed** (59 Phase 1–3 tests + 22 new:
  9 pure-validation unit tests, 13 API tests), in ~40 s.
  `ruff check` and `ruff format --check` pass.
- `alembic upgrade head` against a file SQLite database: ran
  `0001_initial` → `0002_phase2` → `0003_phase4`; tables created:
  `datasets`, `import_jobs`, `import_errors`, `events` (plus the
  Phase 1–2 tables), head at `0003_phase4`. Downgrade to `0002_phase2`
  and back up to `0003_phase4` also ran cleanly. Note: the first
  version of `0003_phase4` used a circular FK between `datasets` and
  `import_jobs` and failed on SQLite (ALTER ADD CONSTRAINT is not
  supported there); it was replaced with the one-directional link
  (`ImportJob.dataset_id` only) — see `docs/phase4/DECISIONS.md`.
- `uvicorn` started locally (SQLite,
  `DEV_EXPOSE_VERIFICATION_TOKEN=true`) and the import was curled
  end-to-end with `tests/fixtures/sample_events.csv`: register →
  verify → login → create org → create website → upload CSV (201,
  6 columns detected, suggested mapping
  `event_id/session_id/event_type/timestamp/page_url`) → preview
  (200, quality report `total 10, valid 6, invalid 4, duplicates 1`,
  breakdown `duplicate_event_id 1, missing_required 1,
  invalid_timestamp 1, out_of_order 1`) → confirm (201, job
  `partially_completed`, dataset `total_events 6`) → events filtered
  by `activity=Product Viewed` (3: `e-001`, `e-004`, `e-009`) →
  overview `modules.datasets` = `{"status": "available", "phase": 4,
  "count": 1}` → unauthenticated events → **401** → delete dataset →
  events → **404**. `/api/v1/health` reported `degraded` because
  Redis was not running (database check `ok`) — the intended
  behaviour, not an error.
- `docker compose -f Infra/docker-compose.yml config` was **not** run here:
  Docker is not installed in this VM (`docker: command not found`). The
  Compose file is unchanged from Phase 1 and is validated by CI
  (`docker compose config` step in `.github/workflows/ci.yml`); run
  `docker compose up` on a machine with Docker before relying on it.

## Next step: Phase 7 — Customer Journey Analytics

Event processing, sessionization, funnel metrics, conversion and
drop-off analysis over the datasets Phase 4 imports (Workflow 6).

## Verification (Phase 5, 2026-12-01)

- `python -m pytest -q`: **107 passed** (81 Phase 1–4 tests + 26 new:
  7 collector unit tests, 7 runner tests, 10 API tests, 2 dispatch
  tests), in ~58 s. `ruff check` and `ruff format --check` pass.
- `alembic upgrade head` against a file SQLite database: ran
  `0001_initial` → `0002_phase2` → `0003_phase4` → `0004_phase5`;
  tables created: `audit_jobs`, `audit_pages`, `audit_evidences`
  (plus the Phase 1–4 tables), head at `0004_phase5`. Downgrade to
  `0003_phase4` and back up to `0004_phase5` also ran cleanly.
- `uvicorn` started locally (SQLite,
  `DEV_EXPOSE_VERIFICATION_TOKEN=true`) and the audit was curled
  end-to-end with the **real** Playwright collector: register →
  verify → login → create org → create website (`https://example.com`)
  → audit on the unverified website → **409** ("Website must be
  verified…") → website marked verified directly in the DB (see the
  caveat below) → audit → **202**, `execution_mode: inline`, job
  `failed`, `pages_collected: 0`, `pages_failed: 1`,
  `failure_reason: "No page could be collected"`, report page error
  `"Hostname 'example.com' resolves to a non-public address"`.
  (Historical note: that 409 was the pre-2026-12-05 verified-only
  rule; since 2026-12-05 an audit on an unverified website
  returns 202.)
  The RQ worker entrypoint was also run live:
  `python -m app.worker.audit_worker --job-id <uuid>` picked up a
  queued job and recorded the same honest failure (exit code 1).
- **Live-audit caveat (VM limitation, not a code bug):** in this VM
  public hostnames resolve to CGNAT addresses (e.g. `example.com` →
  `198.18.235.96`), which the SSRF guard correctly rejects, and the
  browser cannot tunnel out through the VM's egress proxy
  (`ERR_TUNNEL_CONNECTION_FAILED`). The real browser *does* launch
  and render here (verified: a `data:` page loads with its title,
  `check_playwright_available()` returns True), and the mocked-
  collector tests prove the crawl, BFS discovery, robots handling,
  partial failure, cancellation and report counts. But a
  **completed** audit against a real public site could not be run
  in this VM — run one on a normal machine (or against a site whose
  DNS resolves publicly) before demoing a completed audit.
- **Playwright install caveat:** `playwright install chromium`
  first failed with `ENOSPC` because this VM's `/tmp` is a 512 MB
  tmpfs; it succeeded with `TMPDIR=$HOME/tmp-playwright`. The
  README records this. Chromium is installed in the build VM only —
  it is *not* in the zip (install it on the target machine, or use
  the worker Docker image).
- `docker compose -f Infra/docker-compose.yml config` was **not** run here:
  Docker is not installed in this VM (`docker: command not found`). The
  Compose file is validated by CI; run `docker compose up` on a machine
  with Docker before relying on it.

## Verification (Phase 6, 2026-12-01)

- `python -m pytest -q`: **141 passed** (107 Phase 1–5 tests + 34
  new: 27 pure rule tests with a positive + a negative fixture per
  rule, 7 API tests), in ~72 s. `ruff check` and `ruff format
  --check` pass. Two real defects were found and fixed while
  testing: SC-01 fired on "Only 480 left" (now requires N ≤ 20),
  and the boilerplate penalty was escaped by `<body>` inheriting
  footer text (boilerplate taint now propagates to ancestors).
- `alembic upgrade head` against a file SQLite database: ran
  `0001_initial` → … → `0005_phase6`; tables created:
  `detection_runs`, `findings` (plus the Phase 1–5 tables), head
  at `0005_phase6`. Downgrade to `0004_phase5` and back up to
  `0005_phase6` also ran cleanly.
- `uvicorn` started locally (SQLite,
  `DEV_EXPOSE_VERIFICATION_TOKEN=true`) and the flow was curled
  end-to-end: register → verify → login → create org → create
  website → a completed **fixture** audit was seeded directly in
  the DB (4 pages with pattern HTML + evidence files, see the
  caveat below) → `POST .../detect` → **201**, run `completed`,
  `pages_scanned: 4`, `findings_created: 6` (SC-01, SC-02, SN-01,
  HC-01, HC-02, PR-01) → findings filtered by
  `category=preselection` (1) → review PR-01 → **200**
  `confirmed` with reviewer and note → review the same finding
  again → **409** → audit report `findings.total: 6`,
  `by_category: {scarcity: 2, sneaking: 1, hidden_costs: 2,
  preselection: 1}`, `by_status: {unreviewed: 5, confirmed: 1}` →
  overview `modules.dark_patterns` = `{"status": "available",
  "phase": 6, "count": 6}` → unauthenticated findings → **401**.
  `/api/v1/health` reported `degraded` because Redis was not
  running (database check `ok`) — the intended behaviour, not an
  error.
- **Live-detection caveat (VM limitation, not a code bug):** the
  audit in the live run was a seeded fixture, not a real crawl —
  a completed audit against a real public site still cannot run
  in this VM (Phase 5 caveat: SSRF guard rejects CGNAT-resolved
  hostnames, browser egress blocked). The detection itself ran
  on real stored evidence files through the real API, and the
  auto-detection path (audit completion → findings) is covered
  by the API tests with the fake collector. Run a real crawl +
  auto-detection on a normal machine before demoing it.
- `docker compose -f Infra/docker-compose.yml config` was **not**
  run here: Docker is not installed in this VM (`docker: command
  not found`). The Compose file is unchanged from Phase 5 and is
  validated by CI; run `docker compose up` on a machine with
  Docker before relying on it.

## Verification (Phase 7, 2026-12-01)

- `python -m pytest -q`: **161 passed** (141 Phase 1–6 tests + 20
  new: 10 pure sessionization/funnel unit tests, 10 API tests), in
  ~80 s. `ruff check` and `ruff format --check` pass (two real
  lint findings fixed while testing: an unused import and an unused
  variable).
- No migration in Phase 7: `alembic current` still ends at
  `0005_phase6` (head) — the funnel is computed on demand from
  `events`, by design; see `docs/phase7/DECISIONS.md`.
- `uvicorn` started locally (SQLite,
  `DEV_EXPOSE_VERIFICATION_TOKEN=<redacted> and the funnel was
  curled end-to-end with a 10-case fixture CSV: register → verify
  → login → create org → create website → upload CSV (201) →
  preview → confirm (201, dataset `total_events: 30`) → funnel
  `totals: {total_events: 30, total_cases: 10, total_sessions: 10,
  completed_sessions: 2}`, steps reached `[10, 8, 6, 4, 2]`,
  step conversions `0.8 / 0.75 / 0.667 / 0.5`, overall conversion
  to Order Completed `0.2`, median times between steps
  `[150.0, 120.0, 90.0, 120.0]` seconds, median session and
  checkout durations both `240.0` seconds, top abandonment step
  `Added to Cart` → dataset-scoped funnel returned the identical
  funnel and totals → sessions page 1 (`page_size=3`) total 10,
  first session `c10`, 4 steps reached → overview
  `modules.customer_journey` =
  `{"status": "available", "phase": 7, "count": 10}` →
  unauthenticated funnel → **401** → empty website funnel →
  totals all 0, steps `[0, 0, 0, 0, 0]`, rates `null`.
  `/api/v1/health` reported `degraded` because Redis was not
  running (database check `ok`) — the intended behaviour, not an
  error.
- `docker compose -f Infra/docker-compose.yml config` was **not**
  run here: Docker is not installed in this VM (`docker: command
  not found`). The Compose file is unchanged from Phase 5 and is
  validated by CI; run `docker compose up` on a machine with
  Docker before relying on it.

## Verification (Phase 8, 2026-12-01)

- `python -m pytest -q`: **178 passed** (161 Phase 1–7 tests + 17
  new: 7 pure DFG/variant/bottleneck/conformance unit tests, 10 API
  tests), in ~890 s in this VM — the suite is slow here (every test
  pays ~7 s of app/test-client setup, including tests that predate
  Phase 8; the 10 slowest are setups, not mining computations).
  `ruff check` and `ruff format --check` pass (two real lint
  findings fixed while testing: unused imports and 7 over-long
  lines; two hand-counted fixture expectations were also wrong and
  were corrected to the values the service actually computes —
  the 1-minute timeout split gives 23 traces / 7 transitions, not
  21 / 8 — see `docs/phase8/DECISIONS.md` for the counting rule).
- No migration in Phase 8: `alembic current` still ends at
  `0005_phase6` (head) — mining is computed on demand from
  `events`, by design; see `docs/phase8/DECISIONS.md`.
- PM4Py: the first `pip install pm4py` failed (scipy wheel
  truncated at 7.1/35.3 MB); the retry with `--resume-retries 10`
  and a disk-backed `TMPDIR` installed **PM4Py 2.7.23.15**
  successfully. The DFG/variant/conformance numbers below are the
  values PM4Py itself returned, cross-checked against hand counts.
- `uvicorn` started locally (SQLite,
  `DEV_EXPOSE_VERIFICATION_TOKEN=true`) and the flow was curled
  end-to-end with a 10-case fixture CSV: register → verify → login
  → create org → create website → upload CSV (201) → preview (30
  valid, 0 invalid) → confirm (201, dataset `total_events: 30`) →
  DFG `totals: {total_events: 30, total_cases: 10, total_traces: 10,
  total_transitions: 20}`, edges PV→AC 6, AC→CS 5, CS→PI 3, PI→OC
  2, PV→OC 1, PV→CS 1, CS→AC 1, CS→Payment Failed 1 → variants 8
  (full funnel 2, product-only 2, six singletons) → bottlenecks
  slowest PV→OC median 1200 s, then PV→CS 180 s, then the four
  120 s transitions (AC→CS mean 132, PV→AC mean 130, PI→OC mean
  120, CS→PI mean 100) → conformance `overall_fitness:
  0.7133333333333334`, conforming 2 (c01, c06), per-case fitness
  c02 0.8, c03 0.667, c04 0.5, c05 0.5, c07 0.75, c08 0.667, c09
  0.5, c10 0.75, c04 flagged `out_of_order` on Checkout Started,
  c10 flagged `unexpected_activity` on Payment Failed →
  dataset-scoped DFG identical → overview
  `modules.process_mining` =
  `{"status": "available", "phase": 8, "count": 10}` → empty
  website → empty DFG, `overall_fitness: null` →
  unauthenticated DFG → **401**. `/api/v1/health` reported
  `degraded` because Redis was not running (database check `ok`) —
  the intended behaviour, not an error.
- `docker compose -f Infra/docker-compose.yml config` was **not**
  run here: Docker is not installed in this VM (`docker: command
  not found`). The Compose file is unchanged from Phase 5 and is
  validated by CI; run `docker compose up` on a machine with
  Docker before relying on it.

## Verification (Phase 9, 2026-12-01)

- `python -m pytest -q`: **198 passed** (178 Phase 1–8 tests + 20
  new: 14 pure TRS unit tests with hand-computed exact scores — the
  worked example S=69.0, V=50.0, U=55.0, E=64.0, TRS=59.75 High —
  + 6 API tests), in ~101 s in this VM. `ruff check` and
  `ruff format --check` pass (one real bug found by the first test
  run and fixed: `Finding` has no `website_id` column — the website
  scope lives on its `DetectionRun`, so the risk query now joins
  through it; plus import sorting and 2 over-long lines).
- Alembic: `alembic history` ends at `0006_phase9` (head); offline
  `alembic upgrade head --sql` generates `CREATE TABLE
  risk_assessments` correctly.
- `uvicorn` started locally (SQLite, `DEV_EXPOSE_VERIFICATION_TOKEN=true`,
  no DB/Redis running otherwise) and the flow was exercised with
  real curl: register → verify → login → create org → create
  website → `POST .../risk/compute` on the empty website → 201
  with `score: null`, `band: null`, `status: "insufficient_data"`
  and all four components `null` → `GET .../risk/latest` returns
  the same assessment → `GET .../risk` total 1 → overview
  `modules.risk_assessments` =
  `{"status": "available", "phase": 9, "count": 1}` →
  unauthenticated compute → **401**. The scored case is covered by
  the API tests (not by this curl run, which had no audit/CSV
  fixture): the 10-finding / 10-case fixture gives S=61.0,
  V=82.5, U≈54.335, overall fitness ≈0.7133, band High, and a
  second compute reproduces the identical score.
- `docker compose` was **not** run here: Docker is not installed
  in this VM (`docker: command not found`). The Compose file is
  unchanged from Phase 5 and is validated by CI; run
  `docker compose up` on a machine with Docker before relying on it.

## Verification (Phase 10, 2026-12-01)

- `python -m pytest -q`: **218 passed** (198 Phase 1–9 tests + 20
  new: 14 pure BPS unit tests with hand-computed exact scores — the
  worked example I=80, R=60, F=40, C=90, BPS=67.0 High — + 6 API
  tests), in ~116 s in this VM. `ruff check` and
  `ruff format --check` pass. Three real defects were found and
  fixed while testing: (1) `select(Finding).join("detection_run")`
  raises `ArgumentError` in SQLAlchemy 2 — the findings query now
  joins `DetectionRun` explicitly, as Phase 9 does; (2) a duplicate
  index on `recommendation_history.recommendation_id` (both
  `index=True` and `__table_args__`); (3) history `created_at`
  used the server default, which is second-precision on SQLite,
  so same-second rows had no deterministic order — history rows
  are now stamped client-side with microsecond precision. The
  Phase 3 overview test was also updated: `recommendations` is
  now an available module with a real count (0 for an empty org),
  not `not_implemented`.
- Alembic: `alembic upgrade head` against a file SQLite database
  ran `0001_initial` → … → `0007_phase10`; tables created:
  `recommendations`, `recommendation_history` (plus the Phase 1–9
  tables, 20 in total), head at `0007_phase10`. Downgrade to
  `0006_phase9` and back up to `0007_phase10` also ran cleanly.
- `uvicorn` started locally (SQLite,
  `DEV_EXPOSE_VERIFICATION_TOKEN=true`) and the flow was curled
  end-to-end: register → verify → login → create org → create
  website → `POST .../recommendations/generate` on the empty
  website → **201** with `created: []`, `skipped: []` and inputs
  all zero / null (no finding, no session, no bottleneck — nothing
  to recommend from is a result, not an error) → list total 0 →
  overview `modules.recommendations` =
  `{"status": "available", "phase": 10, "count": 0}` →
  unauthenticated generate → **401** → unknown website → **404**.
  `/api/v1/health` reported `degraded` because Redis was not
  running (database check `ok`) — the intended behaviour, not an
  error. The scored generation is covered by the API tests (not
  by this curl run, which had no audit/CSV fixture): the
  10-finding / 10-case fixture generates 7 recommendations —
  PR-01 BPS 72.8571 High, SC-01 48.5714 Medium, Added to Cart
  34.2857 Medium, slowest bottleneck Product Viewed →
  Order Completed 12.8571 Low — a second generation creates 0
  and skips 7, and the full lifecycle (Draft → Pending Review →
  Approved → In Progress → Completed, Analyst approve 403) is
  exercised there.
- `docker compose` was **not** run here: Docker is not installed
  in this VM (`docker: command not found`). The Compose file is
  unchanged from Phase 5 and is validated by CI; run
  `docker compose up` on a machine with Docker before relying on it.

## Verification (Phase 11, 2026-12-01)

- `python -m pytest -q`: **228 passed** (218 Phase 1–10 tests + 10
  new Phase 11 API tests), in ~149 s in this VM. `ruff check` and
  `ruff format --check` pass. Two real defects were found and fixed
  while testing: (1) a duplicate index on `activity_log.organization_id`
  (both `index=True` on the mixin column and an explicit
  `__table_args__` index with the same name — SQLite rejects it;
  the explicit index was removed, as the mixin already creates
  one); (2) the Phase 3 overview test still expected `reports` as
  `not_implemented` — it now expects the available module with a
  real count. The management-summary test also caught a missing
  `top_abandonment_step` in the summary, which was added.
- Alembic: `alembic upgrade head` against a file SQLite database
  ran `0001_initial` → … → `0008_phase11`; tables created:
  `reports`, `organization_settings`, `activity_log` (plus the
  Phase 1–10 tables, 23 in total), head at `0008_phase11`.
  Downgrade to `0007_phase10` and back up to `0008_phase11` also
  ran cleanly.
- `uvicorn` started locally (SQLite, dev verification token
  exposed) and the full flow was curled end-to-end: register → verify →
  login → create org → create website → import
  `tests/fixtures/sample_events.csv` (10 rows: 6 valid, 4 invalid,
  1 duplicate; job `partially_completed`, dataset 6 events) →
  `POST .../risk/compute` → **201**, score **68.0556 High** from
  the journey input alone (U = 68.0556, weights renormalised over
  the single present component; S/V/E null — no findings) →
  `POST .../reports` (management summary) → **201**,
  `trs_score 68.0556`, `total_sessions 3`, `overall_conversion
  0.0`, `overall_fitness 0.6389`, funnel CSV `[3, 1, 1, 0, 0]` →
  export JSON (same snapshot) and CSV (metric rows match) →
  export `format=pdf` → **200** (real PDF; in Phase 11 this was 422 `pdf_not_implemented`) →
  settings GET (defaults) → PATCH timezone `Asia/Ho_Chi_Minh`,
  language `vi`, notification on → **200** → activity log total
  6 (`report.generated`, `risk.computed`, `settings.updated`, …)
  → overview `modules.reports` =
  `{"status": "available", "phase": 11, "count": 3}` →
  unauthenticated reports → **401**. `/api/v1/health` reported
  `degraded` because Redis was not running (database check `ok`) —
  the intended behaviour, not an error. The scored fixture with
  findings (10 findings, TRS, 7 recommendations) is covered by
  the API tests, not by this curl run, which had no audit in this
  VM (a completed audit against a real public site still cannot
  run here — see the Phase 5 caveat).
- `docker compose` was **not** run here: Docker is not installed
  in this VM (`docker: command not found`). The Compose file is
  unchanged from Phase 5 and is validated by CI; run
  `docker compose up` on a machine with Docker before relying on it.

## Verification (Phase 12, 2026-12-01)

- `python -m pytest -q` in `Backend/`: **228 passed** in ~140 s.
  `python -m pytest -q` in `MCP/`: **27 passed** (24 handler /
  resource / prompt tests + 3 protocol tests) in ~86 s.
  `ruff check` and `ruff format --check` pass for both packages.
  Total: **255 tests, all passing**.
- One pre-existing failure surfaced while running the full suite:
  `test_refresh_rotates_and_old_refresh_token_is_rejected` failed
  (old refresh token accepted after rotation, expected 401). The
  server was **not** at fault — probed with an explicit `Cookie`
  header, the old token is correctly rejected with 401. The test
  relied on httpx's deprecated per-request `cookies={...}` argument,
  which httpx 0.29 (upgraded when the `mcp` SDK was installed) no
  longer lets override the client cookie jar, so the request sent
  the *new* token instead of the old one. Fixed in the test only
  (clear the jar, set the old token on the client instance — the
  form httpx itself recommends); the server code is unchanged.
- Live end-to-end (manual smoke run, real MCP client over stdio
  against `python -m server.main --transport stdio`): register →
  verify → login → create org → create website, then
  `list_tools` returned **14 tools**; `get_organization_overview`
  returned the real org (`websites.total 1`,
  `pending_verification 1`); `list_websites` returned the created
  website; `get_risk_assessment` for a website with no assessment
  returned `is_error` with
  `[not_found] No risk assessment has been computed for this website
  yet`; the website resource returned the real website JSON; the
  `summarize_checkout_abandonment` prompt rendered with the real
  (empty) funnel data embedded. The protocol tests cover the same
  ground against the seeded fixture (funnel `[10, 7, 5, 3, 2]`,
  fitness ≈ 0.7133) over stdio *and* live streamable HTTP with a
  Bearer token (and the no-token rejection).
- `docker compose` was **not** run here: Docker is not installed in
  this VM. The new `mcp` Compose service (opt-in `--profile mcp`)
  and `MCP/Dockerfile` are validated by CI (`docker build` step)
  and by YAML parsing here; run `docker compose up` on a machine
  with Docker before relying on them.

## Verification (Phase 13, 2026-12-02)

- `python -m pytest -q` in `Backend/`: **249 passed** in 151.84 s
  (228 Phase 1–12 tests + 21 new: 2 E2E, 18 security,
  1 performance). `python -m pytest -q` in `MCP/`: **27 passed**
  in 91.89 s. `ruff check` and `ruff format --check` pass for
  both packages. **Total: 276 tests, all passing.**
- The E2E test caught two real authoring mistakes while being
  written (response-shape assumptions: the quality report uses
  `total_rows`/`valid_rows`, the funnel's top-abandonment step
  and the conformance fitness live under nested keys) and one
  real behaviour worth asserting: a second recommendation
  generation creates 1 fresh recommendation for the source whose
  recommendation reached Completed, and skips the other 6 —
  the documented Phase 10 rule, not a duplicate. See
  `docs/phase13/DECISIONS.md` §4.
- `python scripts/demo_scenario.py` runs the whole demonstration
  in ~5 s with the recorded outputs in `docs/phase13/DEMO.md`:
  10 findings (2 confirmed), funnel 10 → 7 → 5 → 3 → 2
  (conversion 0.2), fitness 0.7133, TRS 69.4583 High
  (S 64.1667, V 82.5, U 54.3333, E 80.0), 7 recommendations
  (top BPS 71.8375 High), 1 report, all 8 overview modules
  `available`.
- No migration in Phase 13: `alembic current` still ends at
  `0008_phase11` (23 tables) — a validation phase must not change
  what it validates.
- `docker compose` was **not** run here: Docker is not installed
  in this VM. The Compose file is unchanged from Phase 5 and is
  validated by CI; run `docker compose up` on a machine with
  Docker before relying on it.

## Project complete — what comes next

Phases 0–13 are done for the backend + MCP, and Billing (SePay
only), the real Frontend, Email (SMTP), PDF export and the two
chatbots are done too — the order Alan chose is complete. The
remaining work is: **(1)** rate limiting, API keys, scheduled
reports and recurring audits, S3 storage and evidence download,
**(2)** load testing and a dependency-vulnerability scan on the
deployed stack, **(3)** the open recurring-billing decision and the
other billing follow-ups. Each is a future
phase of its own, with the same verification discipline as
Phases 1–13.

## Verification (Email, 2026-12-02)

- New tests `Backend/tests/test_email.py`: 13 tests — template
  rendering (vi/en + fallback), verification-URL shape, prod
  rejects the dev hook, register sends the verification email and
  hides the dev URL, SMTP failure does not break register, dev
  hook still works with email off, verify sends the confirmation
  email, IPN paid sends the receipt (and sends nothing with email
  off), audit-completed email only when opted in (and never when
  opted out), failed sends are logged, nothing is sent when email
  is not configured.
- Full suites from scratch: **Backend 292 passed, MCP 27 passed,
  0 warnings**; `ruff check` + `ruff format --check` clean in both
  packages. One pre-existing test needed a one-line update:
  `test_production_accepts_explicit_origins` now passes
  `dev_expose_verification_token=False` explicitly, because the
  test environment sets the dev hook globally and prod now rejects
  it (the test's own assertion is unchanged).
- Frontend: `npm run build` passes, `tsc` typecheck passes,
  oxlint 13 warnings / 0 errors (unchanged from the Frontend
  delivery — the only frontend change is the "check your inbox"
  line on the register page).
- Live end-to-end (uvicorn :8000 + the debug SMTP sink on
  :1025, fresh SQLite, test VNPay keys): register → real
  verification email arrives at the sink with the link
  `http://localhost:5173/verify-email?token=...` and
  `dev_verification_url: null` → verify via the token from the
  email → 200, `email_verified: true` → confirmation email →
  org → Growth order → signed IPN `RspCode 00` → receipt email.
  `email_log` shows all four rows (`verify` sent,
  `verification_confirmed` sent, `payment_receipt` sent) plus an
  earlier `failed` row from a deliberate misconfiguration
  (STARTTLS against the plain sink), proving the failure path is
  recorded and registration still succeeds.
- Zip re-packed and verified: 277 files, `unzip -t` clean,
  file list diffed against the project and identical, no `.env`
  or secret inside. Email tests re-run from the unzipped copy:
  17 passed.

## Verification (Chatbots, 2026-12-02)

- New tests `Backend/tests/test_chatbots.py`: 20 tests — public
  pricing from the live plan table (all four sample prices),
  single-plan price, modules, English question, out-of-scope
  honesty (no invented price), "not human" answer, topics list,
  message validation, public rate limit (30 then 429);
  assistant 401 unauthenticated, cross-org 404, findings count
  (10), TRS 69.4583 (high) from the real assessment, top
  abandonment Added to Cart, top-3 recommendations, Free plan
  by default, empty-org honest "no data" answers, out-of-scope
  fallback, foreign `website_id` 404, greeting.
- Full suites from scratch: **Backend 324 passed, MCP 27 passed,
  0 warnings**; `ruff check` + `ruff format --check` clean in both
  packages. Two matcher bugs were found by the tests and fixed at
  source: the brand name "TrustCheckout" contains "checkout"
  (stripped before matching) and 3-character keywords matching
  inside other words ("hi" in "nhieu", "the" in "thế nào" — short
  keywords now match whole words only).
- Frontend: `npm run build` passes, `tsc` typecheck passes,
  oxlint 13 warnings / 0 errors (unchanged from the Frontend
  delivery). `vite preview` serves the landing page (200) and the
  built bundle contains the chat endpoints and the new vi/en chat
  strings.
- Live end-to-end (uvicorn :8000, fresh SQLite after
  `alembic upgrade head`, demo CSV import): public bot lists the
  4 plans with real prices and refuses the weather question
  honestly; the assistant answers from the imported 30 events —
  funnel Product Viewed 10 → Added to Cart 7 → Checkout Started 5
  → Payment Initiated 3 → Order Completed 2, overall conversion
  20.0%, top abandonment Added to Cart; plan Free (0 ₫/tháng,
  1/1 website, 0/1 audit); no findings and no risk assessment yet,
  both answered honestly; unauthenticated assistant call is 401.
- This completes the order Alan chose: Billing → Frontend →
  Email → PDF → chatbots. Docker was not run (not installed in
  this VM).

## Verification (Landing fixes, 2026-12-04)

- Removed the "Hoạt động với nền tảng bạn đang dùng" section from
  the landing page and its FAQ entry ("Các nền tảng nào được hỗ
  trợ?") in both VI and EN; 7 FAQs remain and no `#platforms`
  anchor or copy reference is left.
- Pricing cards no longer repeat limits: new
  `Frontend/src/lib/planDisplay.ts` filters count-like features
  ("1 website", "4 audits/month", "Unlimited audits") that the
  card already renders from `max_websites` /
  `max_audits_per_month`, the seed in `billing_service.py` no
  longer writes them, plan descriptions are Vietnamese when the
  UI is VI, and "1 website" uses the singular (no "1 websites").
  Wired into both the landing page and the Billing page.
- Sidebar wordmark now links to `/app`; a "Về trang chủ" /
  "Back to website" link at the bottom of the sidebar goes to
  `/`; signing out now returns to `/` instead of the login page.
- New organisations default to Vietnamese + `Asia/Ho_Chi_Minh`:
  `settings_service.DEFAULTS` and the `OrganizationSettings`
  model defaults are `vi` / `Asia/Ho_Chi_Minh`, so a new org with
  no settings row reads those values.
- Full suites from scratch: **Backend 377 passed, MCP 27 passed**;
  `ruff check` + `ruff format --check` clean. Frontend:
  `npm run build` (tsc + vite) passes, oxlint 13 warnings /
  0 errors (unchanged).
- Zip re-packed and verified: file list diffed against the
  project, `unzip -t` clean, no `.env` or secret inside.
- Yearly billing is still undecided: monthly-only remains the
  plan (the template's yearly toggle was invented pricing), and
  adding a yearly term needs backend work (12-month term, yearly
  price), not just a UI toggle.

## Verification (Fix batch #2, 2026-12-04)

- OrgProvider stale-id fallback (`Frontend/src/lib/auth.tsx`):
  a `tc-org-id` stored in localStorage that is not in the current
  org list (e.g. after switching local folders / databases) now
  falls back to the first org and persists it, instead of leaving
  the dashboard stuck on "Bạn chưa thuộc tổ chức nào". Verified
  by code review + `tsc` + build — the frontend has no test
  harness (no vitest), so no unit test was added.
- Landing header now respects signed-in state: logged-in users
  see "Vào app" / "Open app" (→ `/app`) instead of "Đăng nhập"
  / "Bắt đầu miễn phí" (`navEnterApp` in `landingCopy.ts`).
- Members table: the delete button is disabled on your own row
  and on the last remaining Owner (with a tooltip reason),
  mirroring the backend rule in `remove_member` ("An organization
  must keep at least one Owner"). The backend rule is unchanged.
- Activity-log filters: the values already defaulted to all, but
  the placeholders ("risk_computed" / "report") looked like
  active filters — they now show "Tất cả" / "All", so an empty
  state truthfully means no activity.
- Footer legal links: "Điều khoản / Chính sách bảo mật / Liên hệ"
  had no routes (no `/terms`, `/privacy`, `/contact`; `*` →
  `/`), so no links were added — the dead copy keys were removed
  from `landingCopy.ts` instead. Desktop and mobile footers now
  agree (no legal links anywhere).
- Full suites from scratch: **Backend 377 passed, MCP 27 passed**;
  `ruff check` + `ruff format --check` clean. Frontend:
  `npm run build` (tsc + vite) passes, oxlint 13 warnings /
  0 errors (unchanged). Built bundle checked: no platforms
  heading, no "1websites", "Vào app" present, no legal-link
  text in `dist`.
- Zip re-packed and verified: file list diffed against the
  project, `unzip -t` clean, no `.env` or secret inside.

## Verification (Yearly billing, 2026-12-04)

- Yearly billing period (Alan's decision 2026-12-04): yearly price
  is 10 monthly payments (2 months free), stored per plan as
  `price_yearly_vnd` — Free 0₫, Starter 2,990,000₫/năm, Growth
  7,990,000₫/năm, Enterprise 29,900,000₫/năm. Migration
  `0015_yearly_billing` adds `plans.price_yearly_vnd` (backfilled
  as monthly × 10) plus `billing_period` on `subscriptions` and
  `payment_orders` (default "monthly"); upgrade/downgrade
  round-trip verified on a scratch SQLite database.
- Order creation accepts `billing_period` ("monthly" | "yearly",
  anything else 422); the amount is the plan's stored price for
  that period. Renewal = same plan AND same period (monthly +1
  month, yearly +12 months); changing plan OR period needs
  `confirm_plan_change` (otherwise 409) and supersedes the old
  subscription after a verified webhook. Quotas stay monthly.
- Live smoke (SQLite, fake SePay settings, locally signed HMAC
  webhook): yearly Growth order TC556A915F7FEA, 7,990,000₫,
  webhook `{"success": true}` → subscription Active yearly,
  2026-12-04T09:34:22 → 2027-12-04T09:34:22 (exactly +12 months).
- Frontend: Tháng/Năm toggle on the landing pricing section and
  the in-app billing page (monthly default), yearly prices from
  the API only, "Tiết kiệm 2 tháng" note, subscription card and
  payment history show the period; VI/EN + light/dark.
- Full suites from scratch: **Backend 385 passed, MCP 27 passed**;
  `ruff check` + `ruff format --check` clean. Frontend:
  `npm run build` (tsc + vite) passes, oxlint 13 warnings /
  0 errors (unchanged). Vite preview served the landing (HTTP
  200); public plans endpoint returns the yearly prices; built
  bundles contain the toggle copy and `price_yearly_vnd`.
- Known limitation: the admin panel's plan PATCH covers
  `price_monthly_vnd` only — the yearly price is seeded and is
  not editable from the admin UI yet.
- Zip re-packed and verified: file list diffed against the
  project, `unzip -t` clean, no `.env` or secret inside.
