# Phase 9 decisions — Risk Assessment (2026-12-01)

Decisions actually made while implementing Phase 9 (Workflow 8:
Risk Assessment). No Phase 1–8 behaviour was changed except the
permission map (below), the overview's `risk_assessments` module
(now a real count of stored assessments instead of
`not_implemented`), and the app version (`0.8.0` → `0.9.0`).

## The formula is the brief's formula, not a new one

- **Chosen: TRS = 0.30·S + 0.25·V + 0.25·U + 0.20·E, formula
  version `TRS-1.0`**, exactly as proposed in the master prompt
  (Workflow 8) and Phase 0. All components are normalised to
  0–100. TRS is a **proposed academic model, not an established
  legal or industry standard** — the API response, the stored
  assessment and this document all say so, and every factor is
  explained below and in the service docstring.
- **No new weights were invented for the headline formula.** The
  only numbers this phase adds are the *mappings* from real data
  to the four named components, and those mappings are the
  decisions documented here. A future phase that changes any of
  them must bump the formula version (`TRS-1.1`, …) and must not
  touch stored rows — see "History is append-only" below.

## S — Severity: review-weighted mean of severity values

- **Severity values: high = 100, medium = 60, low = 25.** The
  spacing is deliberate: a low finding is a quarter of a high one,
  not a third — a page full of low-severity wording should not
  score like a page with a high-severity trap. These are proposed
  values for this academic model, not measured harms.
- **Review weights: confirmed = 1.0, unreviewed = 0.5,
  dismissed / false_positive = excluded.** A confirmed finding
  counts in full; an unreviewed finding is a signal, not a
  verdict, so it counts half; a finding a human dismissed is not
  a dark pattern and must not raise the score at all — excluding
  it (rather than down-weighting it) is what "dismissed" means.
- **No counted findings, but a completed detection run in scope:
  S = 0.** The site was looked at and nothing counted was found,
  so the severity risk from detected patterns is zero. No
  detection run at all: S is missing (`null`), not 0 — 0 would
  claim a measurement that was never made.

## V — Visibility: where the findings show up

- **V = 0.7 · (pages with counted findings / pages scanned) +
  0.3 · (distinct categories / 4), scaled to 0–100.** Pages
  scanned comes from the completed detection runs in scope.
  The 0.7 / 0.3 split says breadth across the site matters more
  than breadth across categories: one finding on every page is
  more visible than four categories on a single page. The split
  is a proposed judgement, stated here so it can be challenged.
- **No completed run, or a run that scanned no pages: V is
  missing.** A run that scanned pages but found nothing gives
  V = 0, which is a real measurement.

## U — User Control: journey drop-off + process non-conformance

- **U = 100 · mean of the behavioural sub-signals that exist:**
  journey drop-off (`1 − overall_conversion`, Phase 7 funnel)
  and process-mining non-conformance (`1 − overall_fitness`,
  Phase 8 token replay). Each sub-signal is a rate of users (or
  cases) *not* completing the checkout as modelled, which is the
  closest measurable proxy the platform has for "the user lost
  control of the checkout". Abandonment and non-conformance have
  innocent causes too (a customer who changed their mind, a
  legitimate variant) — U is a risk *signal*, and the response
  carries the raw conversion/fitness underneath it so the number
  is never the only story.
- **The slowest bottleneck is evidence, not a number.** Waiting
  time (Phase 8 bottlenecks) has no agreed 0–100 scale in the
  brief, and any cap ("600 s = 100") would be an invented
  threshold driving the score. So `TRS-1.0` does **not** convert
  the bottleneck into a component: the slowest transition and its
  median waiting time are stored in the assessment's `inputs`
  alongside U, and Phase 10 (recommendations) is the place that
  should act on them. This is a deliberate omission, documented
  here rather than hidden.

## E — Evidence Confidence: review-weighted mean confidence

- **E is the review-weighted mean of the counted findings'
  `confidence`** (the documented Phase 6 heuristic, 0–100, same
  review weights as S). Confidence is a property of the *evidence
  for* a finding, so with no counted findings E is missing —
  there is no evidence to be confident about — even when S = 0
  from a clean run.

## Missing components renormalise; no input at all means no score

- **A missing component's weight is renormalised away**: the
  score is the weighted mean over the components that are present.
  The alternative — treating a missing component as 0 — would
  punish a website for not having imported event data yet, and
  would make two assessments with different evidence bases
  incomparable in a hidden way. Renormalisation is visible: the
  response's `components.weights_used` lists exactly which
  components (and weights) produced the score.
- **No component present → `score: null`, `band: null`,
  `status: "insufficient_data"`.** A null score is stored as a
  real assessment row (so the attempt is on record), but it is
  never 0: 0 would claim the website was measured safe.

## Bands: fixed thresholds, stated on the response

- **Low < 25, Medium < 50, High < 75, Critical ≥ 75.** The
  thresholds are round numbers on the 0–100 scale, chosen so the
  worked example in the tests (58.1428 under TRS-1.1) lands in
  High. They are proposed thresholds for this academic model;
  changing them is a formula-version change, not a silent edit.

## History is append-only; scores are reproducible

- **Chosen: one new `risk_assessments` row per compute; stored
  rows are never updated.** The master prompt requires that a
  scoring-rule change must not silently modify historical scores,
  and the only way to guarantee that is to never update. The row
  stores `formula_version`, the four components, the weights
  used, the full input snapshot (finding counts by status /
  severity / category, pages scanned, funnel conversion,
  conformance fitness, slowest bottleneck) and the scope
  (dataset / audit job / date range / timeouts), plus
  `computed_at` and `computed_by_id`. A score can be reproduced
  from the row alone: apply the row's recorded
  `formula_version` to the stored components.
- **Inputs are collected, not duplicated.** The service calls
  `journey_service.compute_journey` and
  `process_mining_service.compute_process_mining` and reads
  Phase 6 rows directly — it does not re-implement the funnel,
  the DFG or token replay. Journey uses the Phase 7 default
  timeout (30 min, overridable per compute); process mining uses
  its Phase 8 default (one trace per case, no split). Both are
  recorded in the stored scope, so a later reader knows exactly
  which defaults applied.

## Permissions and scope

- **New permissions `risk.read` (every role, including Viewer)
  and `risk.compute` (Owner / Admin / Analyst).** Computing is a
  write — it creates a stored assessment — so a Viewer may read
  assessments but may not compute one. Scope is enforced the
  same way as Phases 7–8: the website must belong to the org,
  and a `dataset_id` / `audit_job_id` must belong to that org
  *and* that website, otherwise 404. The dataset- and
  audit-scoped computes are the same computation with the scope
  fixed, not separate endpoints.

## What Phase 9 does not do

- **No recommendations.** TRS is an input to Phase 10 (BPS);
  this phase stores the score and its evidence and stops there.
- **No per-finding risk, no trend, no report.** A finding's
  individual contribution is visible in the component inputs,
  but there is no per-finding score, no time-series endpoint and
  no risk report — those are Phase 10 / 11 concerns.
- **No frontend data beyond the assessment response.** The
  response (score, band, components, inputs, scope) is enough
  for a frontend risk card and a reproducibility view.

## Batch #9 — formatted snapshot + plain-language explanation (2026-12-06)

Frontend-only (`Frontend/src/pages/risk.tsx`); no backend change, no
migration.

- **Why:** the input snapshot rendered as raw JSON in a `<pre>`
  block, which a non-technical reader cannot use — the same complaint
  class as the reports page before batch #4. The user also asked for
  a plain-language explanation of the risk, in the language selected
  on the page.
- **Formatted snapshot:** the inputs now render as tables/cards per
  section (findings counts + pages/categories/runs, by_severity /
  by_category only when non-empty; journey totals + conversion as a
  percentage + top abandonment step; process mining totals + fitness
  + conforming/non-conforming + slowest transition; formula as plain
  text), mirroring the batch #4 pattern from `reports.tsx`. Missing
  sections show "—" / "No data", never invented values. The raw JSON
  is kept as a collapsed `<details>` element.
- **Plain-language explanation** ("Giải thích đơn giản" / "In plain
  language"), placed right after the score/band block, before the
  components table. Deterministic, built only from the assessment's
  real data — no LLM, no invented numbers: one overall sentence
  (score out of 100 + band in plain words + the honest caveat that
  the score reflects only what was measured); one short sentence per
  component that has data (S from findings counts, V from
  pages_with_findings/pages_scanned, U from journey conversion and
  process-mining conforming share, E null stated plainly as
  unassessable with no findings to judge against); one "what drives
  the score most" line (largest value × renormalised-weight
  contribution, reusing the page's `weightsUsed`; score 0 says so
  because no risk signals were found); one or two concrete next
  steps taken only from the snapshot (top abandonment step,
  slowest transition) or an honest "no specific next step" line.
  For a null score (`insufficient_data`) the explanation says there
  is not enough data yet and names which input is actually missing
  (no completed detection run / no journey data / no process-mining
  data). All strings live in the page's VI/EN `STRINGS` table and
  follow the existing language toggle.
- **Untouched:** the formula alert, the components table, the
  history table, the backend, the PDF export.

## Batch #25 — IMT display, TRS unchanged (2026-12-07)

Mathur 7 group 2 (risk + recommendations). Witte et al. 2025
analyse dark patterns through Information Manipulation Theory:
scarcity violates quantity + relevance, sneaking violates all
four maxims, and violating quality + quantity together is what
raises perceived manipulation. This batch surfaces that view on
the risk assessment — it does not change the score.

- **Decision: TRS-1.0 is unchanged.** The formula, the weights,
  the components and the bands are exactly as before. The new
  IMT profile is display-only: it never enters the score, so a
  stored assessment's score stays reproducible from its four
  components alone. No migration: the profile lives in the
  existing JSON `inputs` column.
- **What is stored:** `inputs.findings.imt`, computed by
  `compute_imt_profile` in `risk_service.py` from the same
  review-weighted counted findings (confirmed 1.0, unreviewed
  0.5; dismissed / false-positive excluded): `by_maxim`
  (review-weighted sum per maxim), `most_violated` (every maxim
  tied at the highest sum, canonical order), `dominant_category`
  (highest review-weighted counted weight),
  `by_category`, `unmapped_findings` (counted findings neither
  source covers — they contribute to no maxim rather than being
  guessed at), `category_fallback_findings`, and `source`. No
  counted findings means empty `most_violated` and a null
  `dominant_category` — never an invented leader.
  `assessment_response` also carries the profile top-level as
  `imt` (rows computed before this batch report `None` there).
- **Where the maxims come from:** the detection engine itself.
  Every rule in `detection_engine.RULES` (version 7.0) carries a
  `maxims` field, and the profile reads it live via
  `detection_engine.get_rule` — this service owns no copy of the
  rule table, so a rule change in the engine is picked up here
  with no edit. The deprecated `SC-02` alias still resolves, so
  findings stored under 6.1 still map. A counted finding whose
  rule is unknown to the engine (or carries no maxims) falls
  back to `CATEGORY_MAXIMS`, which mirrors the engine's
  per-category table (including the deprecated categories:
  hidden_costs is sneaking per the new taxonomy, preselection
  is forced_action); the profile's `source` says when that
  fallback was used (`detection_rule_maxims` vs
  `detection_rule_maxims_with_category_fallback`).
- **Old findings keep their category.** A finding stored before
  batch #25 keeps `hidden_costs` / `preselection` in
  `by_category` — nothing is rewritten — but its maxims come
  from its rule id (HC-01/HC-02 resolve to all four maxims,
  PR-01–PR-03 to quantity + clarity), so the profile is
  consistent across old and new rows.

### Proposal implemented as TRS-1.1 (see below)

- **V = 0.7 · (pages with findings / pages scanned) + 0.3 ·
  (distinct categories / 4).** The `/ 4` was the old taxonomy
  size; with 7 active categories the denominator is now 7 —
  implemented as `TRS-1.1` below, with Alan's decision
  (2026-12-07). Same for any future idea of feeding IMT into TRS
  (e.g. quality + quantity violations raising S): display-only
  for now; a scoring use would be a versioned formula change,
  not a silent edit.

## TRS-1.1 — V's category denominator is 7 (2026-12-07)

Alan's decision (2026-12-07): the `/ 4` in V's category term was
the old taxonomy size, and with 7 active Mathur categories it
let V reach 122.5 (0.7 · 100 + 0.3 · 100 · 7/4). The denominator
is now 7. Nothing else changes: S, U, E, the 0.30 / 0.25 / 0.25 /
0.20 weights, the weight renormalisation and the bands are
exactly as in TRS-1.0.

- **V = 0.7 · (pages with counted findings / pages scanned) +
  0.3 · (distinct categories / 7), scaled to 0–100**, with the
  result clamped to 100 as a defensive bound only. With the /7
  denominator both ratios are ≤ 1, so the clamp should never
  bite; it guards against a caller passing a raw
  (pre-normalisation) distinct count above 7.
- **`MAX_DISTINCT_CATEGORIES = 7`** is a named constant in
  `risk_service.py` (no bare `/ 7` in the formula).
- **Deprecated categories fold into their Mathur 7 successor
  when distinct categories are counted** — `hidden_costs` →
  `sneaking`, `preselection` → `forced_action` — so the distinct
  count can never exceed 7: a pre-batch-#25 `hidden_costs`
  finding and a `sneaking` finding count as one category, never
  two. The folding applies **only** to the distinct-category
  count used by V. `by_category` in the stored snapshot keeps
  the category as stored (`hidden_costs` stays `hidden_costs`),
  and stored findings are never rewritten — the same rule as
  batch #25's IMT profile, which already maps those categories
  to the same successors.
- **No migration.** The change is code-only; the assessment row
  already stores `formula_version` and the full input snapshot.
- **Old scores are NOT recomputed.** A row stored under
  `TRS-1.0` keeps its score, its components and its
  `formula_version` forever — stored rows are never updated
  ("History is append-only" above). Only new computations use
  `TRS-1.1`. Because the denominator change lowers V (and
  therefore the score) for any site with more than 0 distinct
  categories, **a TRS-1.0 score and a TRS-1.1 score are not
  directly comparable** — a drop after this change is the
  formula changing, not the website getting safer. Any trend
  view must group by `formula_version`.
- **Worked example (unit test):** 2/4 pages with findings, 2
  distinct categories → V = 35 + 8.5714 = 43.5714 (was 50.0
  under TRS-1.0); with S = 69.0, U = 55.0, E = 64.0 the score
  is 58.1428 (was 59.75), still High.

### Follow-up (not this group's file)

- The HTTP response model `RiskAssessmentResponse`
  (`app/schemas/risk.py`) has no `imt` field, so the top-level
  `imt` in `assessment_response` is dropped over HTTP — the
  profile is reachable today only through
  `inputs.findings.imt`. Adding `imt: dict | None = None` to
  that schema is a one-line follow-up for whoever owns the API
  schema; the frontend risk card should read the profile from
  the snapshot until then.

## Batch 26.78: Premium supplementary assessment (not in TRS)

- Premium organizations get a supplementary process-deviation
  summary (issue count, SLA-breaching steps, skipped/unexpected/
  backward/repeat counts, top issue) stored beside the assessment
  and shown on the Risk page as “Đánh giá bổ sung Cao cấp”.
- It is deliberately NOT folded into TRS-1.1: the score stays
  comparable across plans and historical assessments stay
  reproducible. `included_in_trs` is stored as false.
