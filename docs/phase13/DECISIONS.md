# Phase 13 — System Validation and Demonstration

## Decisions

### 1. Validation is executable, not a checklist document

Phase 13 adds no business endpoint and no migration. Its deliverables
are tests and scripts that actually run:

- `Backend/tests/test_e2e_full_flow.py` — the whole business flow
  (Workflows 1–11) through the real API, asserting the real outputs
  at every step, including the exact numbers the fixture produces.
- `Backend/tests/test_security_phase13.py` — the authorization
  matrix, the SSRF guard, input validation and secret hygiene, all
  as assertions.
- `Backend/tests/test_performance_phase13.py` — one timed call per
  heavy endpoint on the fixture data, with a generous upper bound.
- `Backend/scripts/demo_scenario.py` — the demonstration scenario
  as a runnable script whose printed numbers are the expected
  outputs in `docs/phase13/DEMO.md`.

A validation phase that only *describes* checks would be AI slop:
a check that never runs proves nothing. Everything in this phase
runs in CI the same way the earlier phases' tests do.

### 2. The E2E test reuses the shared fixture, it does not invent one

The E2E flow uses the exact fixture the earlier phases already pin:

- the Phase 6 fixture site (4 pages, 10 findings — 3 scarcity,
  2 sneaking, 2 hidden costs, 3 preselection),
- the Phase 7/8 demo dataset (`tests/fixtures/demo_events.csv`,
  10 cases / 30 events, funnel 10 → 7 → 5 → 3 → 2, conversion 0.2,
  fitness ≈ 0.7133).

The demo CSV is generated from the same `PLAN` the
process-mining tests use, and `test_demo_dataset_matches_the_test_fixture`
asserts the file and the test fixture are identical — the file and
the fixture cannot drift apart silently. The E2E test asserts the
numbers that follow from those inputs (TRS, BPS, report summary,
overview counts) rather than copying numbers from the earlier
tests: where a value depends on the flow (e.g. TRS after two
findings are confirmed, S = 64.1667 instead of the all-unreviewed
61.0), the test recomputes it from the returned components and
weights, so the stored score must match the formula exactly.

### 3. The audit in the E2E flow and the demo uses the fixture collector

A completed audit against a real public site cannot run in this
VM: public hostnames resolve to CGNAT addresses the SSRF guard
correctly rejects, and the browser cannot tunnel out (Phase 5
caveat, still true). The E2E test and the demo script therefore
use the Phase 6 fixture collector, and both say so in their
docstrings/headers. The crawl, detection, review and reporting
all run through the real code paths — only the page source is a
fixture. On a normal machine the same API calls work with the
real Playwright crawl; the demo document (`DEMO.md`) lists the
exact substitution. Hiding this would be AI slop; labelling it
is the honest state.

### 4. Re-generation semantics surfaced by the E2E test

While writing the E2E test, the second `recommendations/generate`
call created 1 recommendation instead of 0. That is the
documented Phase 10 rule, not a bug: a terminal (Completed)
recommendation does not block a fresh one for the same source,
and the E2E flow had completed the PR-01 recommendation. The
test now asserts exactly that (1 created for PR-01, 6 skipped)
and the re-generation check was moved after the report, so the
report snapshot still shows the 7 recommendations of the flow.
The first draft of the test asserted `created == []`, which was
wrong — the test caught the author's misunderstanding, which is
what the test is for.

### 5. Performance: timing, not load testing

No load-test tool (k6, Locust, wrk) was run and no throughput
figure is claimed. The performance test times one real call per
heavy endpoint on the fixture data and asserts a generous 30 s
upper bound per call. Observed values on this VM are 0.02–0.11 s
(see `PERFORMANCE.md`). The bound exists to catch a regression
(an N+1 query, an unbounded replay), not to claim the system is
fast under load. A load test against a single-user SQLite
TestClient would measure the test harness, not the product, and
would be a fabricated result if presented as one. Real load
testing belongs on the deployed PostgreSQL + Redis stack and is
listed as future work.

### 6. Security checks: what was checked, and what was not

Checked and passing (see `SECURITY.md`):

- Viewer read-only on every write endpoint; Analyst cannot
  approve/reject recommendations; cross-org access is 404, never
  403; unauthenticated access is 401.
- The SSRF hostname validator rejects localhost, private,
  loopback, link-local, reserved and cloud-metadata addresses,
  and non-http(s) schemes are refused before resolution.
- Bad payloads are 422 with the error envelope.
- No `.env` file is in the repository; `.env.example` holds no
  real secret value; no long literal is assigned to a
  secret-looking variable in the shipped source.

Not checked (out of scope, labelled as such):

- No penetration test, no dependency-vulnerability scan
  (`pip-audit` / `safety` was not run — see `SECURITY.md`), no
  rate-limit verification under load (there is no rate limiting
  implemented yet — see "Not implemented"), no production TLS /
  CORS review against a real deployment (there is no deployment
  here; `ENV=prod` guards are covered by the Phase 1 config
  tests only).

### 7. No new tables, no migration, no API change

Phase 13 changes no business behaviour. The only code additions
are tests, one script, one fixture file and documentation. The
Alembic head stays at `0008_phase11` (23 tables). This is
deliberate: a validation phase that quietly changes behaviour
would invalidate the thing it validates.

### 8. The final academic report is Markdown, not PDF

The master prompt (§13, Phase 13) asks for a final academic
report. It is delivered as `docs/phase13/REPORT.md`. No PDF
library is a dependency of this project, and generating a PDF
through an ad-hoc tool would be a one-off artefact that cannot
be regenerated from the repository. Markdown is the project's
documentation format (every `DECISIONS.md` is Markdown), it
renders on GitHub and in any editor, and it is versionable.
PDF export of reports is a separate, still-unimplemented feature
(Phase 11, `format=pdf` → 422) — the two are not conflated.

## Files added in Phase 13

| File | Purpose |
| --- | --- |
| `Backend/tests/fixtures/demo_events.csv` | Labelled demo dataset: 10 cases, 30 events |
| `Backend/tests/test_e2e_full_flow.py` | Full business-flow E2E test + empty-website honesty test |
| `Backend/tests/test_security_phase13.py` | Authz matrix, SSRF guard, validation, secret hygiene |
| `Backend/tests/test_performance_phase13.py` | Timed heavy-endpoint checks on fixture data |
| `Backend/scripts/demo_scenario.py` | Runnable demonstration scenario |
| `docs/phase13/DECISIONS.md` | This file |
| `docs/phase13/DEMO.md` | Demonstration scenario with recorded outputs |
| `docs/phase13/SECURITY.md` | Security check results |
| `docs/phase13/PERFORMANCE.md` | Performance results |
| `docs/phase13/REPORT.md` | Final academic report |
