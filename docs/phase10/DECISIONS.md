# Phase 10 decisions — Recommendation Engine (2026-12-01)

Decisions actually made while implementing Phase 10 (Workflow 9:
Recommendation Engine). No Phase 1–9 behaviour was changed except
the permission map (below), the overview's `recommendations` module
(now a real count of stored recommendations instead of
`not_implemented`), and the app version (`0.9.0` → `0.10.0`).

## The formula is the brief's formula, not a new one

- **Chosen: BPS = 0.40·I + 0.30·R + 0.20·F + 0.10·C, formula
  version `BPS-1.0`**, exactly as proposed in the master prompt
  (Workflow 9) and Phase 0. All components are normalised to
  0–100. BPS is a **proposed prioritization model, not an
  objectively validated industry standard** — the API response,
  the stored recommendation and this document all say so.
- **No new weights were invented for the headline formula.** The
  only numbers this phase adds are the *mappings* from real data
  to the four named components, and those mappings are the
  decisions documented here. A future phase that changes any of
  them must bump the formula version (`BPS-1.1`, …) and must not
  touch stored rows — a stored recommendation keeps the score it
  was generated with, and a re-generation creates a new row.

## I — Business Impact: a different measure per source

BPS is one formula applied to three different kinds of evidence,
so Impact cannot be a single measurement. Each mapping is the
closest measurable proxy for "how much does this problem cost
the business", stated here so it can be challenged:

- **Finding: the TRS severity value** (high 100, medium 60,
  low 25 — the same values Phase 9 uses for S). A confirmed
  high-severity dark pattern is the highest-impact single item.
- **Journey: `100 · drop-off rate` at the step** — the share of
  sessions that reached the previous funnel step but not this
  one. A step that loses 30% of its arrivals has Impact 30.
- **Bottleneck: `100 · (transitions through the slow step / all
  transitions)`** — the share of observed traffic that waits
  there. The slowest transition is only worth fixing first if
  traffic actually goes through it.

## R — Risk: the latest TRS score, or missing

- **R is the latest stored TRS score for the website (Phase 9).**
  Risk is a property of the website, not of one finding, so every
  recommendation generated in one run shares the same R.
- **No assessment, or an assessment with a null score, means R
  is missing (`null`), not 0** — 0 would claim the website was
  measured low-risk. The weight renormalises away, exactly as
  TRS does for its own missing components.

## F — Frequency: how much of the problem is this item

- **Finding: `100 · (counted findings sharing the rule / all
  counted findings)`** — the share of the counted problem that
  is this pattern. Counted = confirmed + unreviewed (the Phase 9
  definition); dismissed / false-positive findings are excluded.
  In the test fixture every rule appears once, so every finding
  has F = 10.
- **Journey: `100 · (sessions lost at the step / all sessions)`**
  — the absolute loss, as distinct from Impact, which is the
  conditional loss at that step. A step can have high Impact
  (loses most of its arrivals) but low Frequency (few sessions
  ever reach it).
- **Bottleneck: `100 · (traces containing the slow transition /
  all traces)`** — how widespread the wait is across cases.

## C — Feasibility: fixed proposed values, labelled as such

The platform does not measure implementation effort, and no
honest 0–100 measurement of it exists in the data. So C is a
fixed proposed value per source, and the response carries it in
the open so a reader can see it is a judgement, not a
measurement:

- **Finding, by category:** preselection 90 (changing a default
  is usually a one-line change), scarcity 80 (copy change),
  sneaking 60 (checkout logic), hidden costs 50 (pricing and
  checkout copy together).
- **Journey: 60** (checkout-flow work — page, form or payment
  friction).
- **Bottleneck: 50** (process / operations changes typically
  need cross-team work).

If a future phase records real effort estimates, C should come
from those and the formula version must bump.

## Missing components renormalise; priority thresholds

- Same rule as TRS: the score is the weighted mean over the
  components that are present, and `components.weights_used`
  lists exactly which ones produced it. No component present →
  `score: null`, `priority: null`.
- **Priority: Low < 25, Medium < 50, High < 75, Critical ≥ 75**
  — the same round thresholds as the TRS bands, so a BPS of 67
  and a TRS of 67 mean the same urgency in the UI.

## One recommendation per evidence item, no generic advice

- **Finding:** one per *confirmed* finding. Unreviewed findings
  generate nothing — a signal is not a verdict, and recommending
  action on an unreviewed signal would treat detection as proof.
- **Journey:** one per funnel step with drop-off (steps after
  Product Viewed where `dropoff_sessions > 0`). A step nobody
  drops off at needs no recommendation.
- **Bottleneck:** one, for the slowest transition only. The
  second-slowest transition is evidence for the same
  investigation, not a second ticket.
- **No risk-only recommendation.** A high TRS with no finding,
  no drop-off and no bottleneck produces no recommendation —
  the score is already the R component of every recommendation
  that does exist, and a recommendation without a concrete
  source would be generic advice.
- **Suggested actions are rule-based templates** filled from the
  evidence (page URL, matched text, step names, waiting time).
  No LLM is involved, and every recommendation cites its
  evidence: finding ids, the risk assessment id, the funnel step
  and its drop-off counts, or the bottleneck transition and its
  waiting-time statistics.

## Deduplication: open recommendations block, terminal ones do not

- A re-generation **skips** a source that already has an *open*
  recommendation (any non-terminal status) and returns it in
  `skipped` — generating twice must not create duplicate tickets.
- A **terminal** recommendation (Completed, Rejected, Cancelled)
  does **not** block a fresh one for the same source, so a
  problem that recurs after completion can be raised again. The
  new recommendation is a new row; the old one keeps its history.

## Lifecycle: the brief's states, with two management gates

- **States:** Draft → Pending Review → Approved → In Progress →
  Completed, plus Rejected and Cancelled. Pending Review may
  return to Draft for rework — otherwise a reviewer who wants
  changes would have to reject the idea outright.
- **Approving / rejecting requires Owner / Admin.** The master
  prompt says human approval is required before an improvement
  is treated as an approved business action, and approval is a
  management decision — an Analyst may move a recommendation
  through the other transitions but gets 403 on approve/reject.
- **Invalid transitions are 409**, including moving out of a
  terminal status and moving to the status the recommendation
  already has.
- **Content is editable only while Draft.** Once under review,
  the text is frozen; sending it back to Draft is the rework
  path, so the history shows the change instead of silently
  rewriting approved text. Assignee and due date may be changed
  at any non-terminal stage.
- **Every transition is recorded** in `recommendation_history`
  with the actor, the from/to statuses and an optional note.
  History rows are append-only. One real defect was found while
  testing: history `created_at` used the server default, which
  is second-precision on SQLite, so same-second rows had no
  deterministic order — history rows are now stamped client-side
  with microsecond precision (`recommendation_service._add_history`).

## Permissions and scope

- **New permissions `recommendation.read` (every role,
  including Viewer), `recommendation.generate` and
  `recommendation.update` (Owner / Admin / Analyst).**
  Generating and updating are writes; a Viewer may read
  recommendations and their history but may not generate or
  move one.
- **Scope is enforced the same way as Phases 7–9**: the website
  must belong to the org, and a `dataset_id` / `audit_job_id`
  must belong to that org *and* that website, otherwise 404.
  Journey and process mining use the same scope (dataset /
  date range / session timeout); process mining uses its Phase 8
  default of one trace per case, as in Phase 9.

## What Phase 10 does not do

- **No improvement measurement.** The master prompt asks for
  measured outcomes after improvements (Workflow 9 /
  Phase 10 deliverables). A recommendation records
  `expected_outcome` and `completed_at`, but there is no
  before/after comparison yet — that needs a re-audit /
  re-computation after completion, which is a Phase 11 report
  concern. `expected_outcome` is a statement of intent, not a
  measured result, and nothing in the API presents it as one.
- **No notifications, no assignment workflow beyond assignee +
  due date.** There is no "assign to a team", no email, no
  deadline reminder — those are not in Workflow 9.
- **No bulk generation across websites.** Generation is scoped
  to one website at a time, like risk computation.
- **No frontend data beyond the recommendation response.** The
  response (BPS, priority, components, evidence, status,
  history) is enough for a frontend recommendation board and a
  detail view.

## Generate endpoint accepts a body-less POST (2026-12-05)

`POST .../recommendations/generate` declared a required
`GenerateRecommendationsRequest` body, but every field of that schema
has a default and the frontend calls the endpoint with no body at
all (`api.post(url)`). FastAPI rejected those calls with 422
"Request validation failed" — seen live when Alan clicked
"Tạo khuyến nghị" three times (the list itself loaded fine, 200).
The fix makes the body optional (`body: ... | None = None`, last
parameter so the Depends parameters keep working) and substitutes
the default request when it is absent. Regression tests cover a
body-less POST → 201 with real recommendations, `{}` → 201, and an
explicit `dataset_id` → 201 with the id in `inputs.scope`.
`POST .../risk/compute` had the identical latent pattern
(`ComputeRiskRequest` is all-optional); it was fixed the same way
even though the frontend happens to send `{}` there, so it never
422'd in practice. The sweep found no other instance: every other
required body either has a required field or is always called with
a body (settings / recommendation updates, report generation,
billing orders, chat); body-less POSTs without a body parameter
(logout, audit cancel, website suspend, detection trigger) are
unaffected.

## Batch #10: formatted detail + plain-language explanation (2026-12-06)

The recommendation detail dialog showed "Thành phần BPS" and "Bằng
chứng" as raw JSON `<pre>` blocks — the same readability complaint
Alan raised on the Risk page (batch #9). Fixed frontend-only
(`Frontend/src/pages/recommendations.tsx`, `RecommendationDialog`):

- **BPS components** render as a table (Value / Weight /
  Contribution / total). The weight shown is the *renormalised*
  weight (stored weight ÷ sum of stored weights), so value × weight
  = contribution per row and the total row equals the displayed BPS
  score — exactly the backend's `compute_bps`. The total is summed
  from the unrounded contributions, so rounding the per-row values
  to 1 decimal can never move it by 0.1. Missing components show
  "—". Raw JSON kept as a collapsed `<details>`.
- **Evidence** renders as a readable field list, shaped by the
  source type (journey: funnel step, sessions reached/dropped,
  rates as percentages; bottleneck: transition, median/mean wait as
  plain durations, traces, fitness as a percentage; finding: rule,
  category, severity, confidence, same-rule counts), with a
  key-presence fallback and a generic scalar key/value list for
  unknown shapes. Missing fields show "—". Raw JSON kept as a
  collapsed `<details>`.
- **Plain-language explanation** ("Giải thích đơn giản" / "In plain
  language") sits between the problem/action block and the
  components table, deterministic from the recommendation's real
  data only (source type, evidence, components, score, priority),
  in the selected UI language: what the recommendation asks for,
  the numbers behind it, the biggest score driver, the step to look
  at first plus re-measuring afterwards, and the honest clause that
  feasibility is a fixed value set by BPS-1.0, not a measured cost.
  Null score and empty evidence are stated plainly instead of
  inventing anything.

Untouched: the backend-generated English title / problem / action /
expected-outcome text (stored in the DB), the assignment and due-date
form, the status-transition buttons, and the history table.
Verified by execution against Alan's 5 real recommendations
(31.0938 / 29.0938 / 26.5223 / 26.4271 / 14.0938): every
components-table total equals the displayed score at 1 decimal,
and the VI/EN sentences read correctly; edge cases checked are a
missing risk component (renormalised weights), a null score with
empty evidence, and a finding recommendation.

## Batch #11: Vietnamese titles and descriptions, rendered on read (2026-12-06)

English is the canonical stored text: generation stores English and
never changes. Vietnamese is rendered ON READ in the backend
(`localise_recommendation_texts` in `recommendation_service.py`),
re-derived deterministically from the stored evidence, so
recommendations created before this batch get Vietnamese without
regeneration and without a migration. API: `?lang=vi|en` on list /
get / generate (default `en`; anything else is 422); the frontend
passes the selected UI language and refetches on toggle (the
`recommendations` query key includes `lang`).

- **Journey / bottleneck:** fully re-rendered in Vietnamese from
  the evidence (title, problem, action, outcome), with Vietnamese
  names for the canonical funnel activities only (unknown activities
  fall back to the English name). The bottleneck problem keeps
  seconds ("1200 giây"), mirroring the English template.
- **Finding:** action and outcome are Vietnamese (per-category
  templates mirroring `ACTION_BY_CATEGORY`); the problem is
  Vietnamese from the evidence fields but has no explanation
  clause. The **title stays exactly as stored English**: it is the
  detection engine's title and is not in the evidence, so it cannot
  be re-derived; the full explanation still lives on the Findings
  page where the finding itself is shown.
- **Fallback:** any source whose evidence lacks a required field
  falls back to the stored English for the whole recommendation —
  the localiser never crashes and never invents text.
- **Untouched:** report snapshots stay English (frozen;
  `report_service.py` calls `recommendation_response` with the
  default `en`), the MCP server likewise, and the stored rows
  themselves are never rewritten by a read.

Verified by execution against Alan's 5 real recommendations
(31.0938 / 29.0938 / 26.5223 / 26.4271 / 14.0938): all five VI
titles render correctly from the stored evidence, e.g. "Giảm tỉ lệ
bỏ dở tại Khởi tạo thanh toán (Bắt đầu thanh toán → Khởi tạo thanh
toán)" and "Điều tra chuyển đổi chậm nhất: Xem sản phẩm → Hoàn tất
đơn hàng".

## Batch #25 — Mathur 7 templates, fix-first order, BPS unchanged (2026-12-07)

Mathur 7 group 2 (risk + recommendations). The detection engine
now emits 7 categories (RULES_VERSION 7.0); this batch makes
recommendations work for all of them. The detection group had
flagged that generation would crash on a new-category finding
(`FEASIBILITY_BY_CATEGORY[finding.category]` with no fallback)
— that crash is closed here.

- **Decision: BPS-1.0 is unchanged.** The formula, the weights
  and the priority thresholds are exactly as before. What
  changes are the *inputs* for the new categories (a feasibility
  value per category) and the *generation order* — neither is
  part of the formula. No migration: the new data rides on the
  existing evidence JSON.
- **New templates + feasibility** (same style as the old ones:
  filled from the finding's own page URL and matched text, no
  LLM, no invented numbers), in
  `ACTION_BY_CATEGORY_MATHUR7` / `..._VI`, with
  `FEASIBILITY_BY_CATEGORY_MATHUR7`:
  - misdirection 70 (layout change), social_proof 80 (copy
    change), forced_action 60 (checkout-flow change),
    obstruction 50 (flow + account backend), urgency 80 (copy
    change). The values are proposed judgements on the same
    scale as the old ones, not measured costs.
  - The tables are keyed by category *string*, and the
    resolvers (`action_template_for_category`,
    `feasibility_for_category`, `category_label_for`, …) accept
    a `PatternCategory` or a raw string — the VI renderer reads
    the category from stored evidence, which is always a
    string. A category with no template gets a generic
    evidence-based action instead of a crash, so generation
    never fails on a category the tables do not know yet; the
    VI renderer falls back to the stored English for such a
    category, as before.
  - Worked example of a re-filed rule: PR-01 (pre-checked paid
    add-on) is now forced_action, so its feasibility is 60, not
    the old preselection 90 — its BPS in the e2e fixture moves
    from 72.8571 to 68.5714 with the formula untouched.
- **Fix-first order** (Witte et al. 2025: sneaking causes direct
  financial harm and draws the strongest reaction; forced_action
  and obstruction do the same — they take money or block the
  exit). `CATEGORY_FIX_PRIORITY`: rank 1 sneaking /
  forced_action / obstruction; rank 2 hidden_costs /
  preselection (the other money-related categories); rank 3
  urgency / scarcity / social_proof (pressure cues). Finding
  candidates are generated in that order (rank, then page, then
  rule) and the rank is stored on the evidence as
  `fix_priority_rank` so the UI can show why a fix comes first.
  The rank does **not** enter BPS — the list endpoint still
  orders by BPS.
- **Habituation note on scarcity.** The scarcity templates (EN
  + VI) now add: returning visitors may become less sensitive to
  scarcity wording over time (habituation), but the stock figure
  must still be genuine — verify it is real and current. The
  note is a warning, not an excuse: habituation lowers
  sensitivity, it does not make an unverified scarcity claim
  acceptable.

## Batch 26.78: Premium issues as a fourth source (Premium only)

- Organizations with Premium active additionally generate Draft
  recommendations from the top 5 Thực trạng hiện tại issues with
  priority_score >= 40 (`source_type = premium_issue`, dedupe key
  `premium_issue:<issue id>`). Free generation is unchanged.
- BPS-1.0 formula unchanged. Premium mapping (new design
  judgement): I = 0.7·priority_score + 0.3·money_score when a
  20%-scenario money value and average order value exist
  (money_score = scenario money / average order value, capped at
  100), else I = priority_score; R = latest TRS;
  F = 100·affected cases / all cases; C fixed by issue type
  (dark-pattern drop 70, skipped/unexpected/backward 60,
  SLA/bottleneck 50).
- Evidence stores the whole issue snapshot, the 20% scenario
  impact (labelled, never summed across nested steps), preliminary
  finding counts, and the standard-process owner becomes assignee
  when still a member. An open Premium remediation task for the
  same bottleneck transition blocks a duplicate premium row.
- Missing standard process / event data: normal sources still
  generate; the result summary says why no Premium rows were made.
