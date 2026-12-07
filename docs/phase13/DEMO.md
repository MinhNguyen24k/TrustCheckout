# Phase 13 — Demonstration Scenario

This is the complete demonstration a reviewer can follow to see
every TrustCheckout workflow produce real numbers. The expected
outputs below are the **actual outputs** of the runnable script
`Backend/scripts/demo_scenario.py`, recorded 2026-12-02. The
script is the authoritative version: if its output and this
document ever disagree, the script is right and this document is
stale.

## Run it

```bash
cd Backend
python scripts/demo_scenario.py
```

The script runs the real API in-process (TestClient + a throwaway
SQLite database). It takes about 5 seconds. It prints one section
per workflow step; the numbers below are copied from that run
(UUIDs differ on every run — they are identifiers, not results).

## What the demo uses (labelled, not hidden)

- **Event data — demo dataset.** `tests/fixtures/demo_events.csv`:
  10 cases, 30 events, 2026-11-02. Two cases complete the full
  funnel, one jumps straight to Order Completed, one is
  out-of-order, two stop at Product Viewed, one ends in Payment
  Failed. It is demo data, and the script says so when it runs.
- **Website audit — fixture site.** The crawl uses the Phase 6
  fixture collector: a 4-page site whose pages contain one dark
  pattern per category (scarcity on the product page, sneaking in
  the cart, hidden costs + preselection at checkout). A completed
  audit against a real public site **cannot run in this VM**:
  public hostnames resolve to CGNAT addresses the SSRF guard
  correctly rejects, and the browser cannot tunnel out (Phase 5
  caveat). On a normal machine, use the real Playwright crawl and
  a real website — the API calls are identical; only the page
  source changes.

## The scenario, step by step

### 1. Register, verify email, log in

A user registers (`demo-owner@example.com`), verifies with the
dev verification URL, and logs in. Login before verification is
403; a wrong password is 401 (Phase 2 tests).

### 2. Create organization

`Acme Shop` — the caller becomes Owner.

### 3. Register website and verify ownership

`https://shop.example.com` starts as `pending_verification` and
becomes `verified` after the meta-tag check. (In this run the
fetch is mocked — see above. The success path with a real fetch
is covered by the Phase 2 mocked-fetcher tests.)

### 4. Import the demo event dataset (CSV)

Upload → preview → confirm of `demo_events.csv`:

```
quality report: total_rows 30, valid_rows 30, invalid_rows 0,
                duplicate_rows 0, error_breakdown {}
dataset events: 30
```

### 5. Run a website audit and detect dark patterns

```
audit status: completed
pages collected: 4
findings: 10
findings by category: scarcity 3, sneaking 2, hidden_costs 2,
                      preselection 3
```

Detection runs automatically when the audit completes; the 10
findings are one per rule (rules v6.1).

### 6. Review two findings (human decision, not automation)

`SC-01` (Only 2 left in stock) and `PR-01` (pre-checked paid
add-on) are confirmed by the human reviewer. The other 8 stay
unreviewed. A finding cannot be confirmed by the detector, and
an already-reviewed finding cannot be re-reviewed (409).

### 7. Customer journey funnel

```
sessions: 10
steps reached: [10, 7, 5, 3, 2]
overall conversion: 0.2
top abandonment step: Added to Cart
```

### 8. Process mining (PM4Py)

```
overall fitness: 0.7133
conforming cases: 2
slowest transition: Product Viewed -> Order Completed
                    (median 1200.0s)
```

### 9. Risk assessment (TRS-1.1)

> The values in this section were recorded under TRS-1.0 (V
> denominator 4). Under TRS-1.1 (denominator 7) the same demo
> data scores differently — re-run the demo to refresh them;
> do not compare the recorded value directly with a TRS-1.1 score.

```
TRS score: 69.4583
band: high
components: severity 64.1667, visibility 82.5,
            user_control 54.3333, evidence_confidence 80.0
weights_used: severity 0.3, visibility 0.25,
              user_control 0.25, evidence_confidence 0.2
```

Note the severity: with all 10 findings unreviewed it would be
61.0 (Phase 9 fixture). Confirming PR-01 (high) and SC-01
(medium) raises it to 64.1667 — the confirmed findings count
in full (weight 1.0), the unreviewed ones at half weight (0.5).
The score is reproducible from the stored inputs and the
formula version pinned on the assessment — `TRS-1.0` for this
recorded run; recomputing gives the identical score.

### 10. Recommendations (BPS-1.0) and approval

```
recommendations created: 7
top recommendation: "A paid add-on is pre-checked"
                    (BPS 71.8375, high)
lifecycle: draft -> pending_review -> approved
           -> in_progress -> completed
```

The top recommendation is the PR-01 one. Its lifecycle is
driven by the human: Draft → Pending Review → Approved → In
Progress → Completed, with one history entry per transition.

### 11. Management summary report

```
report summary: trs_score 69.4583, trs_band high,
                total_findings 10, confirmed_findings 2,
                total_sessions 10, overall_conversion 0.2,
                top_abandonment_step "Added to Cart",
                overall_fitness 0.7133,
                total_recommendations 7, open_recommendations 6
CSV export rows: 10
PDF export bytes: 52461
PDF title line: Management Summary — Shop — 2026-12-02
PDF contains TRS score: 69.4583
```

The report is a stored snapshot: confirming another finding
afterwards does not rewrite it.

### 12. Business overview

```
module datasets:          available (count 1)
module audits:            available (count 1)
module dark_patterns:     available (count 10)
module customer_journey:  available (count 10)
module process_mining:    available (count 10)
module risk_assessments:  available (count 1)
module recommendations:   available (count 7)
module reports:           available (count 1)
```

Every overview module now has a real data source — no module
is `not_implemented` any more.

## One-line summary (from the script)

> 10 findings (2 confirmed), funnel 10 → 7 → 5 → 3 → 2
> (conversion 0.2), fitness 0.7133, TRS 69.4583 (high),
> 7 recommendations, 1 report.

## If you run it against a live server instead

The script is in-process by design (it must work anywhere,
including this VM). The same flow against a running API is the
`curl` sequence in the README ("End-to-end smoke test" plus the
import/audit/risk/report calls), with two differences on this VM:
website verification and the audit crawl need a publicly
resolvable site — run them on a normal machine, or use the
script's mocked paths. The E2E test
(`Backend/tests/test_e2e_full_flow.py`) is the same flow as
assertions.
