# Phase 8 decisions — Process Mining (2026-12-01)

Decisions actually made while implementing Phase 8 (Workflow 7:
Process Mining). No Phase 1–7 behaviour was changed except the
permission map (below), the overview's `process_mining` module (now
a real count of distinct cases), and the app version
(`0.7.0` → `0.8.0`).

## PM4Py is used — after two install attempts

- **Chosen: PM4Py 2.7.23.15 as the discovery/conformance engine**
  (`pm4py.discover_dfg`, `pm4py.get_variants`, token-based replay),
  added to `pyproject.toml` as `pm4py>=2.7`. It pulls pandas, numpy
  and scipy (~150 MB installed).
- **The first install failed**: the scipy wheel download truncated
  at 7.1/35.3 MB (network, not pip). The retry with
  `--resume-retries 10` and a disk-backed `TMPDIR` (this VM's `/tmp`
  is a 512 MB tmpfs, 82% full at the time) succeeded. That fragility
  is real: a fresh `pip install -e ".[dev]"` on a constrained network
  may need the same retry. The Dockerfile installs from
  `pyproject.toml`, so the dependency is declared, not vendored.
- **What PM4Py does here, and what it does not.** PM4Py discovers
  the DFG and the variants, and replays traces against the canonical
  funnel Petri net. Bottleneck waiting times and the deviation
  explanations are pure Python over the same traces — PM4Py's
  performance tooling (e.g. the performance spectrum) answers a
  different question (service time per activity) and would have made
  the median/mean per *transition* harder to reproduce, so it was
  not used. No other miner is implemented: Alpha / Heuristics /
  Inductive Miner produce Petri nets / process trees, which the
  Phase 8 acceptance criteria (DFG, variants, bottlenecks,
  conformance) do not ask for. Adding one later is a new endpoint,
  not a rewrite — the traces are already built.
- **Licence flag.** PM4Py is AGPL v3. For this graduate project
  that is acceptable (the code is not distributed as a closed
  commercial product), but it is a real constraint: if TrustCheckout
  were ever sold as closed-source software, the PM4Py dependency
  would need a commercial licence or replacement by the pure-Python
  DFG/variant code, which the service already mirrors in structure.
  The pure-Python bottleneck/deviation code and the unit tests pin
  the exact DFG counts, so a swap would be caught by the tests.
- **Noise.** Importing PM4Py prints a banner to stdout and token
  replay prints tqdm progress bars to stderr. That is PM4Py's
  behaviour, not application logging; it is harmless in server logs
  and was left as-is rather than monkey-patched.

## Traces: one case is one trace, unless the caller asks to split

- **Chosen:** group by `case_id`, order by (timestamp, event_id).
  By default a case is *one* trace, however long it spans.
  `session_timeout_minutes` (optional, 1–1440) splits a case the
  same way Phase 7 sessionizes — a new trace when the gap since the
  previous event *exceeds* the timeout — reusing
  `journey_service.sessionize`, not a second implementation.
- **Why the default differs from Phase 7's 30 minutes:** Phase 7
  measures a *session* (a visit), Phase 8 measures a *process
  instance* (a case). A checkout case that deliberates for hours —
  a B2B quote, a customer returning the next day — is still one
  process instance; splitting it at 30 minutes would cut real
  variants in half and invent a "case" boundary the source data
  never had. The filter exists with the same name, range and
  semantics as Phase 7, so a caller that wants session-scoped mining
  gets exactly Phase 7's splitting; the response's `scope.grouping`
  states which rule was applied.
- **No deduplication.** Consecutive duplicate activities stay in the
  trace and produce a self-loop edge (`Product Viewed →
  Product Viewed`). Deduplicating would hide rework, which is
  exactly what a process miner is meant to see.

## DFG and variants: counts are the counts in the data

- The DFG edge count is the number of times the transition occurs
  between consecutive events across all traces; the node counts are
  event counts and trace counts per activity; start/end activities
  are counted per trace. Variants are distinct activity sequences
  (including duplicates) with trace counts and percentages.
- The variants are discovered with `pm4py.get_variants` and the
  trace keys are matched back by activity sequence; a safety net
  keeps any trace PM4Py did not return as its own variant, so a
  future PM4Py version that normalises a sequence cannot silently
  drop a case. The unit tests pin the exact DFG and variants of a
  4-case log (including the self-loop) and a 10-case API fixture.

## Bottlenecks: median waiting time per transition

- **Chosen:** for every DFG transition, the waiting times are the
  seconds between the two consecutive events in each trace; the
  ranking is by median (descending), then mean (descending), then
  the transition name. The slowest transition is the bottleneck.
- **Why median first:** a single 20-minute jump (a customer who
  left the tab open) would dominate a mean; the median says how
  long the *typical* transition takes, and the mean/min/max are
  reported alongside so an outlier is visible rather than hidden.
  A single observation's median is that observation — a transition
  seen once is ranked by its one waiting time, which the `count`
  field makes obvious.

## Conformance: token replay fitness, mean over cases

- **Chosen:** the reference model is the canonical funnel
  (Product Viewed → Added to Cart → Checkout Started → Payment
  Initiated → Order Completed) as a hand-built sequential Petri net;
  fitness per case is PM4Py's token-based replay `trace_fitness`.
  `overall_fitness` is the arithmetic mean of the per-case fitness
  values — each case weighted equally — and `null` when there are no
  cases. A case is *conforming* iff its fitness is exactly 1.0,
  which for a sequential net means its trace is exactly the
  canonical sequence.
- **Why the mean, not PM4Py's `log_fitness`:** on the probe log
  (perfect, jump, out-of-order, repeated-first-step) PM4Py's
  `log_fitness` was 0.7059 while the mean of the per-case fitness
  values was 0.6667. The log fitness weights by tokens consumed
  and produced across the whole log, so a long trace counts more
  than a short one; the mean treats every customer journey equally,
  which is the unit the rest of the platform counts (sessions in
  Phase 7, cases here). The formula is stated on the response and
  in the service docstring, so the number can be reproduced from
  the per-case list.
- **Token replay fitness is not "fraction of steps completed".**
  A product-only case scores 0.5, not 0.2: replay consumes and
  produces tokens, and the fitness is a ratio over token counts,
  not over steps. That is PM4Py's documented behaviour and is why
  the per-case deviations are reported alongside the number — the
  number alone does not say *what* went wrong.
- **Deviations are explained, not just scored.** Per case:
  `missing_step` (a canonical step never occurs), `out_of_order`
  (a step whose first occurrence precedes an earlier canonical
  step's — e.g. Checkout Started before Added to Cart),
  `unexpected_activity` (outside the canonical funnel, e.g. Payment
  Failed) and `repeated_activity` (a step occurring more than once;
  the funnel model has each step once). A deviation is a difference
  from the reference model, not automatically an error: viewing two
  products is normal behaviour and is reported as
  `repeated_activity`, not as a failure. The reference model is a
  funnel, not a law.

## No new table, no migration, no cache

- **Chosen: compute on demand from the stored events**, same as
  Phase 7. The head stays at `0005_phase6`. A mining result is a
  pure function of (website, dataset, date range, timeout); the
  response carries the scope, the method (PM4Py version and the
  algorithm per section) and `computed_at`, so any number can be
  reproduced by re-running the same request. The seam for a future
  cache is `compute_process_mining`, keyed by that scope.

## Permissions and scope

- **New permission `process_mining.read`, granted to every role**
  (Owner / Admin / Analyst / Viewer). Process mining is read-only,
  like journey analytics.
- Scope is enforced the same way as Phase 7: the website must
  belong to the org, and a `dataset_id` must belong to that org
  *and* that website, otherwise 404. The dataset-scoped endpoints
  (`/datasets/{id}/process-mining/*`) are the same computation with
  the dataset fixed. The overview's `process_mining` module is now
  a real count — the number of distinct cases in the org — instead
  of `not_implemented`.

## What Phase 8 does not do

- **No process model beyond the DFG.** Alpha/Heuristics/Inductive
  Miner, process trees and Petri-net discovery are not implemented;
  the DFG plus variants is what the acceptance criteria ask for,
  and the canonical funnel is the only reference model.
- **No risk input yet.** Phase 9 will consume the bottleneck and
  conformance results (notably the slowest transitions and the
  non-conforming rate); it should call
  `process_mining_service.compute_process_mining` rather than
  duplicating the computation.
- **No frontend graph data beyond the DFG.** The DFG response
  (nodes with counts, edges with counts, start/end activities) is
  enough for a frontend graph renderer; layout is a frontend
  concern.

## Variant percentages are fractions, not percents (2026-12-05)

The backend sends variant `percentage` as a fraction (0.2), but the
page rendered it directly with "%" (0.2%). The render now
multiplies by 100 (20.0%). The sweep found no other fraction
rendered with "%" on this page or the journey page (journey's
`pct()` already multiplies; its bar width is computed as a
percentage from counts).

## Batch #7 — Process Mining upgrade, items A–I (2026-12-05)

Alan approved building all must-have + nice-to-have items from the
"Xưởng Quy Trình" comparison report
(`workspace/goals/trustcheckout-platform-build/files/process-mining-doi-chieu-xuong-quy-trinh.md`).
All numbers come from the user's real imported CSVs; nothing is
simulated and no new data is stored. No migration.

### (A+D) Drawable DFG diagram + conformance overlay
- `Frontend/src/components/DfgDiagram.tsx`: hand-rolled layered SVG
  layout — no dagre, no new dependency. Nodes are layered by funnel
  order (Payment Failed is a branch off Payment Initiated); node size
  by frequency, edge thickness by count. Backward edges route below
  the diagram, self-loops arc above the node.
- Mode toggle frequency / wait time (slow edges red in wait mode).
- Sliders hide rare activities (default 70%) / rare paths (default
  20%), like the demo. **Decided semantics: canonical funnel steps
  and backbone edges (consecutive funnel steps) are ALWAYS shown;
  the sliders filter only non-canonical activities/paths**, so the
  diagram never loses its backbone on small data.
- Click a node/edge → detail panel (counts, wait stats for edges).
- Conformance overlay: each funnel node shows the share of cases
  that skipped that step (badge), plus a "Bỏ qua từng bước phễu"
  summary table. Backend: `check_conformance` also returns
  `skipped_steps` (per canonical step: cases + share).
- The diagram ADDS to the page; the DFG tables stay.

### (B) Per-case drill-down timeline
- Click a conformance-table case row → timeline panel
  (`CaseTimeline.tsx`): steps in time order, timestamp per step,
  wait since the previous step, deviation flags attached to the
  step they belong to; steps the case never did are listed
  separately (missing_step has no event). The case's path is
  highlighted on the DFG diagram (amber, others dimmed).
- Backend: optional `case_id` filter on the existing
  `GET /datasets/{id}/events` endpoint (max_length 200) — no
  duplicate endpoint. Frontend fetches the case's events
  (paginated, capped at 2000 per dataset).

### (C) Before/after comparison of two datasets
- New endpoint `GET /websites/{id}/process-mining/compare?
  dataset_a_id&dataset_b_id`: runs `compute_process_mining` for
  both dataset scopes on the same website + journey funnel
  (30-min session timeout, Phase 7 default) for overall conversion,
  and diffs the headline metrics with a better/worse flag:
  overall conversion, fitness, avg case time, avg completed-case
  time, slowest median wait, variant count. 422 if the two datasets
  are the same; 404 if a dataset belongs to another website/org.
- **Variant count is flagged "fewer = better"** (fewer distinct
  sequences = a more standardised process), documented in the UI.
- Frontend: pick A and B (same website), metrics side by side with
  flags, plus one DFG diagram per side reusing the (A) renderer.
  Honest empty state when fewer than 2 datasets exist — the user
  needs to import a second CSV to use this.

### (E) Dotted chart
- `Frontend/src/components/DottedChart.tsx`: one row per case, one
  dot per event, red × for repeats (2nd+ occurrence of the same
  activity in the same case). Dots coloured by activity; x axis is
  seconds since the first event in scope. Data from the events
  endpoint, paginated, capped at 2000 events per dataset with a
  note when capped.

### (F) Bottleneck filters + KPI chips (frontend-only)
- Min-count filter (only pairs occurring ≥ N times) + sort by
  average / total / median wait. KPI chips: cases with rework
  (any `repeated_activity` deviation), extra repeat occurrences,
  total wait (Σ mean × count). Backend already returned count +
  median/mean, so no backend change.

### (G) Case-time histogram + avg completed-case time
- Backend `analyse_case_times(traces)`: durations first→last event
  per trace; 8 equal-width histogram bins (single bin when all
  durations equal); mean/median overall and for completed cases
  (trace contains Order Completed); empty input → nulls + empty
  bins. New endpoint `GET .../process-mining/case-times`.
  Frontend renders the histogram bars + four stat cards.

### (H) Repeat counts per activity (light version)
- Backend `check_conformance` also returns `repeat_summary` (per
  activity: traces_with_repeat, extra_occurrences,
  total_occurrences, sorted by extra desc). Frontend table. No
  manual classification, no cutoff.

### (I) Top-5 improvement points in reports
- Rendered from the snapshot's stored data inside the formatted
  report detail (`reports.tsx` MiningSection) — no change to report
  creation. One per problem type: longest wait, most repeats, most
  skipped step, most common deviation type, most common
  non-conforming variant (vs the reference-model steps stored in
  the snapshot). Only items with evidence are shown. This is a
  report-layer summary only — NOT a new recommendation engine;
  Recommendations/BPS already does that job.

### Deliberately NOT built (per the no-ML decision)
- Isolation Forest anomaly detection, Markov next-step prediction,
  SNA, BPMN editor, CTE/cost, working-day toggle, AI image-to-BPMN,
  miners comparison. The demo's hand-made fitness formula was NOT
  adopted — PM4Py token-based replay stays the conformance
  algorithm. The demo's simulated data was NOT imported.
