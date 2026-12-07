# Phase 6 decisions — Dark Pattern Detection (2026-12-01)

Decisions actually made while implementing Phase 6 (Workflow 4:
Dark Pattern Detection). No Phase 1–5 behaviour was changed
except the permission map (below), the audit report's
`summary.findings` (now real counts instead of `null`), the
overview's `dark_patterns` module (now a real count), and the
audit runner (detection now runs automatically on completion).

## Rule-based detection, no LLM

- **Chosen: transparent, explainable rules** over the HTML
  snapshots Phase 5 stores, as the master prompt requires
  ("Do not begin with an opaque LLM-only detector"). The engine
  (`app/services/detection_engine.py`) is pure: it takes one
  page's HTML and returns rule matches. No database, no network,
  no new dependency — parsing uses the standard library
  (`html.parser`), so nothing new was installed.
- **Rule catalogue (rules version `6.1`, 10 rules):**

  | Rule | Category | Severity | Base conf. | What it matches |
  | --- | --- | --- | --- | --- |
  | SC-01 | scarcity | medium | 80 | "Only N left / remaining / in stock", N ≤ 20 (a large number is not scarcity); also Vietnamese "chỉ còn N" |
  | SC-02 | scarcity | medium | 70 | Countdown timer: an element whose class/id names a countdown/timer with a digit in its text, or "offer ends in …" wording |
  | SC-03 | scarcity | low | 60 | "limited stock / limited availability / while stocks last / selling fast / almost gone" |
  | SN-01 | sneaking | medium | 65 | "We've added … to your cart/order" or a free/complimentary gift "added to your cart" |
  | SN-02 | sneaking | high | 70 | A trial/subscription that auto-enrols or charges afterwards ("will be charged after your free trial") |
  | HC-01 | hidden_costs | low | 60 | A named fee (shipping/service/handling/…) with a money amount on the page |
  | HC-02 | hidden_costs | medium | 70 | "Shipping / tax / fees calculated (or added) at checkout" |
  | PR-01 | preselection | high | 85 | A pre-checked checkbox for a paid extra (insurance, warranty, protection, add-on, gift wrap, …) |
  | PR-02 | preselection | medium | 80 | A pre-checked checkbox for marketing/newsletter/consent |
  | PR-03 | preselection | medium | 75 | A `<select>` whose selected `<option>` is a paid option (premium, express, priority, …) |

- **One finding per rule per page.** A page that says "Only 2
  left" twice produces one SC-01, not two — the strongest match
  (highest confidence, then deepest/most specific element) wins.
  The matched text, the DOM selector and the rule's explanation
  are stored on the finding, so a reviewer can see exactly why
  it fired.

## Confidence formula (heuristic, not a probability)

```
confidence = clamp(base_confidence
                   + 10 if the page is a checkout/cart/payment page
                   - 15 if the match is inside <header>/<nav>/<footer>
                   , 30, 95)
```

- The checkout bonus applies because the same wording matters
  more where the visitor is about to pay.
- The boilerplate penalty applies because headers, navs and
  footers repeat site-wide text (e.g. a "free shipping" banner)
  that is not a page-specific pattern. The penalty also taints
  ancestors: a `<body>` that merely *contains* a `<footer>` match
  cannot escape it (this was a real bug found by the unit tests —
  the `<body>` element inherits its children's text).
- The cap at 95 is deliberate: a rule match is never "certain".
  The floor at 30 keeps a weak signal recorded as weak instead
  of dropping it. Confidence is a prioritisation aid for the
  reviewer, not a probability and not a legal judgement.

## False-positive limits (per rule, documented on the finding)

- **SC-01:** only fires for N ≤ 20; "Only 480 left" and "Only
  the best products" do not fire. A genuinely low stock figure
  is still a signal — the reviewer must check it is real.
- **SC-02:** a plain time ("open 09:00–18:00") or the word
  "timer" with no digits does not fire.
- **SN-01:** a plain "X has been added to your cart"
  confirmation after the visitor clicked "add" does **not** fire;
  only "we added" / gift-added wording does. Static HTML cannot
  prove the visitor did not choose the item — the reviewer must
  check.
- **SN-02 / HC-01 / HC-02:** static HTML cannot tell whether a
  fee was disclosed on an *earlier* page, or whether a trial
  charge was explained at sign-up. These findings always need
  the reviewer to compare pages (product vs cart vs checkout).
- **PR-01 / PR-02:** a pre-checked box is a DOM fact (the
  checkbox really is checked), but the reviewer must confirm the
  extra is optional/charged (PR-01) or really a marketing
  opt-in rather than a required terms agreement (PR-02).
- **PR-03:** a selected `<option>` is a DOM fact; the reviewer
  must confirm the selected option really costs extra.

## What the engine does NOT detect

- JavaScript-only timers, prices or checkboxes (the engine reads
  the stored HTML snapshot, not a live rendered page).
- Whether a fee appeared on an earlier page (no cross-page price
  comparison yet — that is a Phase 9 risk input, not a Phase 6
  rule).
- Whether the visitor chose an add-on (no interaction data).
- Legality, manipulative intent, or compliance: a finding is a
  signal, the human review is the verdict, and a legal
  assessment is out of scope entirely (master prompt §3.3).

## Detection runs and re-runs

- **A run is one pass over one audit** (`DetectionRun`, with
  `rules_version` pinned so findings are reproducible from the
  stored evidence + the rule version). It records pages scanned,
  findings created, start/finish times and any error.
- **Manual trigger:** `POST .../audits/{id}/detect` (201, with
  the run and its findings). Only a completed or
  partially_completed audit can be analysed (409 otherwise) —
  there is nothing to analyse on a queued/running/failed job.
- **Automatic trigger:** the audit runner calls detection when
  an audit finishes (completed or partially_completed), best
  effort: a detection failure is logged and never rewrites the
  audit's own outcome, and the manual endpoint can re-run it.
- **Re-run semantics:** a re-run supersedes the previous run's
  *unreviewed* findings (deleted, so counts do not double) and
  **keeps** every reviewed finding — a human decision is never
  silently rewritten, and a rule that already has a reviewed
  finding on the same page is not re-created. This is covered by
  `test_manual_rerun_supersedes_unreviewed_keeps_reviewed`.

## Human review

- **Statuses:** `unreviewed` → `confirmed` / `dismissed` /
  `false_positive` (the master prompt's Potential / Confirmed /
  Rejected, with `false_positive` as the rejected-with-reason
  case). The review records reviewer, `reviewed_at` and an
  optional note — the audit trail for why a signal was confirmed
  or rejected.
- **Reviewed findings are final:** reviewing an already-reviewed
  finding is a 409. An invalid review status is a 422.
- **Permissions:** `finding.read` (all roles),
  `finding.review` and `detection.run` (Owner/Admin/Analyst;
  Viewer is read-only).

## Audit report and overview

- The audit report's `summary.findings` is now real counts
  (`total`, `by_category`, `by_status`, `by_severity`) from the
  findings table, plus `detection_runs`. Zero means no findings
  were recorded for that audit — either no detection run yet, or
  no rule matched — never a claim that the site has no dark
  patterns.
- The overview's `dark_patterns` module is now a real count of
  the org's findings (`available`, Phase 6).

## Not implemented in Phase 6 (labelled, not faked)

- **Cross-page price comparison** for hidden costs (needs the
  product-page price vs the checkout total — a Phase 9 input).
- **JavaScript-rendered content** — the engine reads the HTML
  snapshot; a page whose prices only appear after JS runs is
  analysed on its snapshot only.
- **Rule tuning UI / custom rules** — rules are code
  (`RULES` in `detection_engine.py`) with a version string; a
  new rule version means a code change and a re-run, not a
  dashboard toggle.
- **Evidence download endpoint** — findings link to evidence by
  id and relative filename; downloading the file is still a
  Phase 11 report feature.
- **ML/LLM detection** — deliberately not started; the
  rule-based engine is the explainable baseline the master
  prompt requires first.

## Batch #13 — browser scan (2026-12-06)

Server-side Playwright is blocked by anti-bot protection on big
platforms (Etsy audit: robots.txt 200 OK, then the page load
failed in ~1 s, "No page could be collected"; Shopee: only the
homepage collected). The engine was never at fault — the same
rules fire 10/10 on the offline test page. So detection gained a
second collection path: `POST .../websites/{id}/browser-scans`
runs the same 10 rules over HTML the user supplies (in-app form
on the Audits page, or the `BrowserExtension/` Chrome extension
capturing the live DOM of the page the user is viewing). A scan
creates a `DetectionRun` with `source="browser"` and findings but
no AuditJob, so it never consumes the monthly audit quota;
migration `0016_browser_scan` makes `audit_job_id` /
`audit_page_id` nullable and adds `source` + `html_path` (the
submitted HTML is stored under `storage/uploads/browser-scans/`
and never served back as executable HTML). Findings show a
"Trình duyệt / Browser" badge on the Findings page and go through
the same review flow; they feed the website's risk inputs like
any real finding. Full rationale, API and limits:
`docs/browser-scan/DECISIONS.md`.

## Batch #17 — finding detail in VI/EN + tidier evidence (2026-12-06)

Alan's first live browser-scan findings (5 real findings from Etsy:
SC-01 on the listing, SC-02 + HC-02 on the cart) showed the detail
dialog in English only, with raw enum values (scarcity, medium,
unreviewed) and the CSS selector next to the matched text. Two
decisions, both about display only — no rule, score, review flow or
write path changed:

- **Localised on read, same pattern as batch #11.** Rule titles +
  explanations are translated in
  `detection_engine.RULE_TEXTS_VI` (all 10 rules) and served through
  `?lang=vi|en` on the findings list + get endpoints (invalid → 422);
  `finding_response(..., lang)` falls back to the stored English when
  a rule id is unknown. English stays canonical in storage, in report
  snapshots and in the MCP server (its `finding_response` calls pass
  no `lang`). The matched text is evidence from the scanned page and
  is never translated. The frontend passes the UI language (query keys
  include it) and maps category / severity / status to VI/EN labels
  via the shared `Frontend/src/lib/findingLabels.ts` — on the
  Findings page, in the Audits-page scan-result table and report
  summary counts, and in the report detail's findings section
  (snapshots untouched, labels only).
- **Evidence kept, selector tucked away.** The matched text stays
  visible as a quote — it is the proof for why the rule fired.
  The CSS selector (and the evidence filename) moved into a collapsed
  `<details>` labelled "Chi tiết kỹ thuật" / "Technical details" in
  the finding detail dialog; everything else in the dialog is
  unchanged.

## Batch #25 — Mathur 7 taxonomy + IMT maxims (2026-12-07)

The Phase 6 taxonomy (4 categories, 10 rules) did not match the
literature the product cites. Witte et al. 2025 (Eur. J. Marketing
59(13)) use Mathur et al. 2019: 7 dark-pattern types — sneaking,
urgency, scarcity, misdirection, social proof, forced action,
obstruction — and analyse them through Information Manipulation
Theory (IMT): 4 maxims, quality, quantity, relevance, clarity.
The paper's own results: scarcity violates quantity + relevance;
sneaking violates all four. This batch re-aligns the engine on
that taxonomy. Rules version `7.0`, 15 rules, 7 active categories.

### Re-mapping of the 10 old rules (no stored finding rewritten)

| Rule | Old category | New category | Why |
| --- | --- | --- | --- |
| SC-01 | scarcity | scarcity | unchanged |
| SC-02 → **UR-01** | scarcity | urgency | A countdown was never scarcity — it is urgency. The rule id changed; `SC-02` stays resolvable as a deprecated alias in `_RULE_BY_ID` (and in `RULE_TEXTS_VI`) so findings stored under 6.1 still look up and still localise to Vietnamese. The engine never emits `SC-02` any more. |
| SC-03 | scarcity | scarcity | unchanged |
| SN-01, SN-02 | sneaking | sneaking | unchanged |
| HC-01, HC-02 | hidden_costs | sneaking | Mathur: hidden costs are a form of sneaking. Rule ids unchanged. |
| PR-01, PR-02, PR-03 | preselection | forced_action | Mathur: preselection forces a choice the visitor did not make. Rule ids unchanged. |

`PatternCategory` keeps `hidden_costs` and `preselection` as
deprecated members so findings stored before batch #25 keep
their original category; no rule in 7.0 emits them. Severities
and base confidences of the 10 old rules are unchanged.

### New rules (one real rule per new Mathur type)

| Rule | Category | Severity | Base conf. | What it matches |
| --- | --- | --- | --- | --- |
| UR-02 | urgency | medium | 70 | Offer ends today/tonight, "only N hours left", VI "ưu đãi kết thúc hôm nay" / "chỉ còn N giờ" |
| MI-01 | misdirection | medium | 65 | Confirmshaming decline option: "No, I don't want to save money", "No thanks, I don't want this free offer", VI "Không, tôi không muốn tiết kiệm tiền" |
| SP-01 | social_proof | low | 60 | "N people are viewing / have bought this" (N ≥ 2), VI "N người đang xem / đã mua" |
| FA-01 | forced_action | medium | 70 | Account / sign-up / log-in required to checkout or place an order, VI "phải tạo tài khoản để thanh toán" |
| OB-01 | obstruction | medium | 65 | Cancelling requires a phone call ("To cancel, please call us…", "Cancellation by phone only"), VI "hủy … gọi điện / qua điện thoại" |

Every new rule has a Vietnamese title + explanation in
`RULE_TEXTS_VI`. No rule was invented weakly to fill the table:
all five are static text/DOM checks in the engine's existing
style (`html.parser`, no JS, no LLM).

### False-positive limits (new rules)

- **UR-02:** a timetable is not a deadline — "Only 5 hours
  left until the store opens" does not fire (guard in
  `_best_text_match`). "Offer ends next week" does not fire.
- **MI-01:** a plain "No thanks" does not fire, and neither
  does declining marketing emails ("No, I don't want marketing
  emails") — the rule needs a benefit word (save / discount /
  free / deal / offer / money, VI tiết kiệm / giảm giá / miễn
  phí / ưu đãi / khuyến mãi) after the refusal.
- **SP-01:** no number, no fire ("People love our products");
  no viewing/buying verb, no fire ("2 people work in our
  shop"); a crowd of one does not fire ("1 people are viewing").
  The engine cannot verify the claimed number — same reviewer
  duty as SC-01: a fixed figure shown to every visitor would be
  misleading.
- **FA-01:** an account offered as a benefit does not fire
  ("Create an account for faster checkout next time"), and
  neither does guest checkout ("Guest checkout available — no
  account needed"). The reviewer must confirm guest checkout is
  really unavailable.
- **OB-01:** a phone number with no cancellation wording does
  not fire; and when the same element also offers cancelling
  online ("You can cancel online or by phone"), the rule does
  not fire — the phone is an option, not the only way out.

### IMT maxims (`DetectionRule.maxims`)

Every rule now carries the IMT maxims it violates (subset of
quality / quantity / relevance / clarity). The mapping from the
paper itself: scarcity = quantity + relevance; sneaking = all
four. The other five mappings are **proposed, not direct
experimental results** — they are reasoned by analogy and must
be read as a proposal, not as a finding of Witte et al.:

| Category | Maxims | Basis of the proposal |
| --- | --- | --- |
| urgency | quantity, relevance | Same as scarcity in the paper: a deadline withholds how much time/choice the visitor really has, and is relevant to the purchase decision. |
| misdirection | clarity, quality | Shaming / steering wording obscures the real choice (clarity) and misrepresents what declining means (quality). |
| social_proof | quality, relevance | A crowd claim asserts a fact about other people (quality — true or not) that is relevant to the decision. |
| forced_action | quantity, clarity | Forcing an account / a default withholds the guest/no-extra option (quantity) and hides that the choice was already made (clarity). |
| obstruction | quantity, clarity | Hiding the easy exit withholds the cancellation path (quantity) and obscures how to leave (clarity). |

`sneaking` rules (including HC-01/HC-02, now sneaking) carry
all four maxims; `scarcity` and `urgency` rules carry quantity
+ relevance. The mapping is pinned by
`test_imt_maxims_mapping` so a later change is deliberate.

### Migration: yes, 0021 is needed — but only for column length

`findings.category` is `Enum(PatternCategory, native_enum=False)`
(migration 0005). Verified by compiling the table DDL with the
project's SQLAlchemy 2.1.10 PostgreSQL dialect: this renders as
a plain `VARCHAR` with **no CHECK constraint** — the allowed
values are enforced only in application code. So there is no
CHECK constraint to widen, and old values stay valid with no
data rewrite. What does need a migration:

- The live PostgreSQL column is `VARCHAR(12)` (longest old
  value: `hidden_costs` / `preselection`, 12 chars). The new
  value `forced_action` is **13 chars** — inserting a PR-01 /
  PR-02 / PR-03 / FA-01 finding on the un-migrated database
  fails with `value too long for type character varying(12)`.
  The other new values fit (urgency 7, misdirection 12,
  social_proof 12, obstruction 11), so the failure would be
  partial and easy to miss: only forced-action findings would
  fail. Migration 0021 should be `ALTER TABLE findings ALTER
  COLUMN category TYPE VARCHAR(13)` (or a rounder VARCHAR(20)
  for headroom); downgrade narrows it back to VARCHAR(12).
- SQLite test databases need nothing: they ignore VARCHAR
  length and are rebuilt from the new metadata by `create_all`.

This group did **not** create migration 0021 (per the batch
brief — the coordinator decides).

### What was NOT done / known limits

- No rule was deferred: all five requested new rules are
  implemented with positive + negative tests.
- The engine still cannot verify whether a claimed stock
  figure, countdown, crowd size or "ends today" deadline is
  real — same reviewer duty as the old rules. It still cannot
  see JS-only content or compare prices across pages.
- The shared fixture `tests/fixtures/dark_pattern_test_page.html`
  was deliberately **not** extended with new-rule blocks: it
  still fires exactly the 10 pre-#25 rules (SC-02 now as UR-01)
  and none of the 5 new ones (pinned by
  `test_fixture_page_fires_old_rules_only`), so the counts the
  browser-scan / findings tests rely on stay at 10. New-rule
  positives live as inline HTML in `test_detection_rules.py`.

### Follow-ups for other groups (out of this group's scope)

- **`tests/test_findings.py` and `tests/test_browser_scans.py`
  need updating** (7 failures after this batch, all expected):
  `SC-02` → `UR-01` in the expected rule sets, `by_category`
  scarcity 3 → 2 plus urgency 1, `RULES_VERSION` 6.1 → 7.0,
  and `test_localise_rule_texts_all_rules` asserts
  `set(RULE_TEXTS_VI) == {rule.rule_id}` — the intentional extra
  `SC-02` key (deprecated alias, keeps old findings localised)
  needs an explicit allowance there.
- **`recommendation_service.py` will crash on a new-category
  finding**: `FEASIBILITY_BY_CATEGORY[finding.category]` and
  `CATEGORY_LABEL[finding.category]` (lines ~560–562) and
  `CATEGORY_LABEL_VI[cat]` (~line 313) index by category with no
  fallback. The recommendation group must add urgency /
  misdirection / social_proof / forced_action / obstruction
  (keeping hidden_costs / preselection for old findings) or the
  first confirmed finding in a new category breaks
  recommendation generation. `report_service.py` is safe (it
  uses `.get(..., cat)` fallbacks); the frontend findings labels
  are a frontend-group item.
