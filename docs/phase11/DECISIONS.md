# Phase 11 decisions — Reports and Settings (Workflows 10 + 11)

## Report types

All seven report types from Workflow 10 are implemented:
`audit`, `dark_pattern_findings`, `customer_journey`,
`process_mining`, `risk_assessment`, `management_summary`,
`improvement_progress`. The five single-source types require a
website; management summary and improvement progress may be
org-wide (`website_id` null) or for one website. That split is a
judgement, not in the brief: a management summary for the whole
organization is the report a manager actually asks for, while a
funnel or a DFG for "the whole org" would mix websites with
different checkouts into one meaningless funnel.

## Reports are stored snapshots, not live views

A generated report copies its sections into `reports.content` and
never changes afterwards. Rationale: Workflow 10 requires a report
to be traceable back to its underlying data, and a report that
silently changes when a finding is reviewed afterwards is not
traceable — it is a live dashboard wearing a report's name. The
cost is storage (one JSON blob per report, bounded by the findings
/ recommendations it contains); the benefit is that a report shown
to a manager in December still says what it said in December.
Re-generating creates a new row.

## Synchronous generation, not an async job

Workflow 10 says "system generates report asynchronously". This
phase generates synchronously and stores `status: "generated"`.
Rationale: every section is either a stored row or one of the
on-demand computations Phases 7–10 already run inside a request
(journey, process mining, risk inputs). Adding an RQ job, a job
table and a polling endpoint for a computation that takes seconds
on the data sizes this project targets would be over-engineering
(master prompt §3.1). If a future report ever needs minutes (very
large event imports), the honest move is to add a real job then —
not to invent `queued` / `failed` states now for a job that does
not exist.

## Exports: JSON + CSV, no PDF

Workflow 10 says "Start with CSV and HTML/PDF only when the
implementation is reliable." JSON (the stored snapshot) and CSV
(one real table per report type) are implemented. PDF is **not
implemented** in this phase: no PDF library is a dependency of
this project, and adding reportlab/weasyprint for a first PDF
would also need layout, fonts (Vietnamese) and pagination work
that this phase does not do. The export endpoint answers
`pdf_not_implemented` (422) for `format=pdf` instead of returning
a fake file.

> Update (PDF phase, 2026-12-02): PDF export is now implemented
> with reportlab — see `docs/pdf/DECISIONS.md`. The 422 path and
> this paragraph are historical.

CSV tables (one per type, see `report_service.build_csv`):

| Report type | One row per |
| --- | --- |
| audit | audit job |
| dark_pattern_findings | finding |
| customer_journey | funnel step |
| process_mining | DFG edge |
| risk_assessment | stored risk assessment |
| management_summary | key metric (metric, value) |
| improvement_progress | recommendation |

## What a section contains (and what it does not)

- **Audit section**: job rows + counts by status, pages
  collected/failed (the job's own counters), evidence file count.
  It does not re-count pages from `audit_pages` — the job counters
  are the source of truth and the page rows agree with them by
  construction.
- **Findings section**: every finding in scope, plus counts by
  category / severity / status. Unreviewed findings are listed as
  unreviewed, never promoted.
- **Journey / process-mining sections**: the full Phase 7 / Phase 8
  response bodies, computed on demand for the report's scope
  (dataset, date range, session timeout). For an org-wide report
  these sections are `null` with a note — a funnel needs a website.
- **Risk section**: the latest assessment plus *all* stored
  assessments for the website (newest first), so the report shows
  the score and its history.
- **Improvement progress**: recommendation counts by status /
  priority and the items, plus the risk trend (first vs latest
  stored TRS, with the delta). The delta is a difference between
  two stored scores, not a claim that the recommendations caused
  it — the limitations say so explicitly.

## Settings

- One `organization_settings` row per organization; reading
  settings returns documented defaults when no row exists (no row
  is created by a read). Updating upserts.
- Fields: `timezone` (IANA name, validated with `zoneinfo`),
  `session_timeout_minutes` (1–1440, default 30 — the Phase 7
  default), `default_language` (`vi` / `en`), and three
  notification preferences. The notification preferences are
  **stored fields only**: there is no SMTP integration and nothing
  is sent. The response says so
  (`notifications_are_stored_preferences_only: true`) so no one
  mistakes a stored preference for a working notification.
- Settings update requires `org.update` (Owner / Admin) — the same
  permission as updating the organization itself. Any member may
  read settings.

## User management: nothing duplicated

Phase 2 already provides list / add / change-role / remove
members under `/organizations/{org_id}/members`. This phase adds
no second member API. What was missing was discoverability: `GET
.../roles` returns the real role → permission map from
`ROLE_PERMISSIONS`, so a frontend (and a test) can show what each
role may do without a hand-written copy that drifts.

## Activity log

- Append-only `activity_log` rows: `audit.created`,
  `finding.reviewed`, `risk.computed`,
  `recommendation.status_changed`, `report.generated`,
  `settings.updated`, `member.added`, `member.role_changed`,
  `member.removed`. Each records actor, action, entity type/id,
  a small detail dict, and a client-stamped `created_at`
  (microsecond precision, same reason as
  `RecommendationHistory`: SQLite's server default is
  second-precision, so same-second rows would have no
  deterministic order).
- The log entry is added in the same transaction as the action it
  describes (the `record` helper does not commit; the caller's
  flow does), so a rolled-back action leaves no log row claiming
  it happened.
- Hooks live in the services that own the action
  (`audit_service.create_audit`, `detection_service.review_finding`,
  `risk_service.compute_risk_assessment`,
  `recommendation_service.change_status`,
  `organization_service` member functions,
  `report_service.generate_report`,
  `settings_service.update_settings`), not in the routers — the
  log follows the business operation, not the HTTP call.
- The log is readable by every role (`activity_log.read`); it is
  never writable through the API.

## Permissions added

`report.read` and `activity_log.read` for every role (both are
read-only); `report.generate` for Owner / Admin / Analyst only.
A Viewer may read reports, settings, roles and the log, but may
not generate a report or change settings.

## What is NOT in this phase

- PDF export (see above) and HTML export — neither is implemented.
- Email sending (no SMTP integration) — notification preferences
  are stored only.
- API keys and integrations (Workflow 11 lists them, with "Do not
  build every enterprise feature in the MVP") — not implemented;
  they belong to a later phase, not to this one. No endpoint, key
  or config field pretends they exist.
- Scheduled / recurring reports — generation is on demand only.
- Report deletion — reports are history; no delete endpoint is
  provided in this phase.

## Formatted in-app report detail (2026-12-05)

The Reports page detail panel used to render the stored snapshot as
raw JSON only (summary + full content in scrollable `<pre>` blocks);
Alan reported he "can't view details". The panel now renders a
formatted detail that mirrors `pdf_export.py` section for section
(audit jobs table, findings table, journey funnel table, process
mining DFG edges / variants / bottlenecks, risk latest + history,
recommendations table, risk trend), with a key/value summary and
header (organisation, website, period, methodology, limitations).
Only real snapshot values are shown; a missing value renders as
"—", never as an invented number, and variant percentages are
converted from the stored fractions (×100). The raw JSON is kept as
a collapsed `<details>` fallback, not the default view. VI/EN +
light/dark follow the existing page pattern.

## Batch #14 — Settings page made real (2026-12-06)

Alan asked why several Settings fields only stored a value without
doing anything. This batch wires them up (or removes them where
there is nothing real to show).

### Notification emails — all three types, all members

`notify_audit_completed`, `notify_risk_computed` and
`notify_recommendation_approved` now all send real email (see
`docs/email/DECISIONS.md` for the trigger / subject / recipient
table). Two changes in one:

- Audit mail used to go to org Owners only; it now goes to **all
  org members** (every role, ordered by join date), same as the two
  new ones. Language is the org's `default_language` for every
  recipient.
- The hooks are best-effort and never fail the main operation:
  audit runner (existing hook, recipients only), risk compute
  (after commit), recommendation status change (only on a
  transition *into* Approved). The Settings page now says so per
  checkbox ("Gửi email cho mọi thành viên khi…") and the SMTP note
  reads "Email chỉ được gửi khi đã cấu hình SMTP; nếu chưa cấu
  hình thì lựa chọn chỉ được lưu lại." `notifications_sent_by_email`
  is `True` for all three.

### Stored-only settings, wired

- **Session timeout** is the journey sessionization gap, not the
  login session — the label now says so ("Khoảng ngắt phiên hành
  trình (phút, 1–1440)"). Journey and process-mining endpoints
  resolve it as: explicit query value → the org's saved
  `session_timeout_minutes` → global env default. One deliberate
  deviation: process mining has **no** global-default fallback —
  with neither a query value nor an org value a case stays one
  trace, however long it spans (wiring the global 30-minute
  default would silently split traces and change every PM number).
  Risk compute and recommendation generation still use their own
  internal defaults (30 min journey / no-split PM); the org value
  is wired into the journey + PM *read* endpoints only.
- **Timezone** is now used for date display: one helper,
  `Frontend/src/lib/dates.ts` (`useOrgTimezone()` reads the cached
  settings query; `fmtDate(value, timeZone)` in
  `components/common.tsx` passes it to `toLocaleString`). Converted
  pages: Audits, Websites, Findings, Data, Journey, Process Mining
  (incl. the CaseTimeline drill-down), Risk, Recommendations,
  Reports, Billing, Settings. The Admin page was left untouched
  (platform scope, not org scope). The backend keeps storing UTC;
  only display converts.
- **Default language** already drove org emails; the two new
  notification mails use it too.

### Member roles — admin + viewer only

Assignable roles are now ADMIN and VIEWER only. OWNER stays as the
creator's system-assigned role (shown read-only, last-owner guards
unchanged). ANALYST is deprecated and unassignable: the add-member
and role-change endpoints reject `role=analyst` with 422, the
Settings add form and role dropdowns offer only admin/viewer, and
GET /roles no longer lists analyst. The `Role.ANALYST` enum value
and its permission map entry are kept (existing memberships keep
working; no Postgres enum migration). No invitation email is sent
when adding a member — the person must already have a
TrustCheckout account (404 otherwise, 409 when already a member);
only an Owner can add another Owner (backend guard kept even
though the form no longer offers owner).

### Removed placeholder cards

The Chatbots and API keys "Not implemented / Planned" cards are
gone from the Settings page. The chatbot features themselves are
unchanged — only the two placeholder cards were removed (their
i18n keys were used nowhere else).

### Activity log — human-readable

`entry_response` now carries `actor_name` / `actor_email`
(resolved from the actor user id; raw id when the user is gone),
`object_label` (website URL + short job id for audits, scanned URL
for browser scans, website + score/band for risk, report type for
reports, member email for member actions, org name for settings)
and a `summary` dict `{vi, en}` built only from the stored detail
fields (one shape per action; `None` for unknown actions, so the
frontend falls back to the raw JSON). The Settings page shows
actor name (email as subtext), object label (type as subtext) and
the summary in the UI language; raw ids stay reachable as `title`
tooltips. Action + object-type filters still work.

## Batch #18 — Executive summary on the Management Summary (2026-12-06)

The Management Summary already aggregated every section, but a
manager had to read six sections to learn where the problem is and
what to do first. The report now carries a plain-language
executive summary ("Tóm tắt điều hành" / "Executive summary") as
its first section, in the app detail and in the PDF export.

### Stored in the snapshot, built from the snapshot

`content["sections"]["executive_summary"]` is built at generation
time from data already collected in the same snapshot — latest TRS
score/band + the component that drives it, counted dark-pattern
findings (confirmed + unreviewed; dismissed / false-positive are
reported separately, never counted as a problem), the journey
funnel (overall conversion + top abandonment step), process-mining
conformance (fitness + slowest transition) and the top 3 OPEN
recommendations by BPS. The builder (`build_executive_summary` in
`report_service.py`) is a pure function of those inputs, so the
text is unit-testable and re-derivable from a stored report.
Both languages are pre-rendered (`text_vi` / `text_en`) with the
structured `facts` they were built from, so the text is auditable.
No LLM, no API key — the same deterministic style as the
plain-language explanations on the Risk / Recommendations pages
(batches #9–#11). No migration: the section lives inside the
existing snapshot JSON.

Two judgement calls, both deliberate:

- **Findings counted, not total.** The headline counts only
  counted findings (confirmed + unreviewed) — the same set TRS
  scores. A report whose 10 findings were all dismissed after
  review says "no findings need attention (10 dismissed)", not
  "10 dark patterns found". The summary dict's `total_findings`
  is unchanged (all findings); only the narrative uses counted.
- **Action lines are titles only.** Each "do first" line is the
  recommendation title. The stored `suggested_action` repeats the
  step already named in the title (and, for journey
  recommendations, the same generic checklist in every line), so
  including it would triple the section without adding anything a
  manager needs here. The full action text stays in
  `facts.top_actions` and in the report's own Recommendations
  section directly below. Vietnamese tokenizes multi-syllable
  words, so the VI text runs ~155 words against the ~150-word
  guideline; the EN text is ~104 words. Both are three short
  paragraphs.

### Honest missing data

A signal that is absent produces no sentence about it. No scored
assessment → "no overall risk level can be stated". No journey /
mining data → the sentences are omitted; an org-wide report says
so plainly and tells the reader to generate it for a specific
website to include those parts. No recommendations → "no
recommendations have been created yet" instead of invented
actions. A zero TRS score says the measured data showed no risk
signal (it does not claim the website is safe).

### Rendering

- **App:** the detail renders the executive summary as the first
  formatted section of a Management Summary, in the UI language.
  Reports created before this batch have no `executive_summary`
  key — the detail renders nothing for it, no error.
- **PDF:** the same section opens the Management Summary PDF, in
  the org's `default_language` (platform default `vi` when no
  settings row exists yet). The PDF falls back to English when
  the DejaVu font is unavailable (Helvetica has no Vietnamese
  glyphs — on Alan's Windows machine the PDF executive summary
  will be English until DejaVu Sans is installed; the rest of the
  PDF is English-only already). The arrow "→" inside titles is
  replaced with "->" in that fallback for the same reason.

## Batch #19 — Timezone dropdown + session-timeout helper (2026-12-06)

The org Settings page had a free-text timezone input: the user had
to know the exact IANA name and a typo failed server validation.
It is now a searchable dropdown, and the session-timeout field has a
one-line helper so nobody mistakes it for the login timeout.

### Timezone dropdown

- New `Frontend/src/lib/timezones.ts` (pure, no React): the list
  comes from `Intl.supportedValuesOf('timeZone')` — the runtime's
  own IANA database — plus `EXTRA_ZONES`, because that runtime list
  omits a few zones the backend's tzdata accepts: it lists the ICU
  alias instead of the tzdb name (`Asia/Saigon` for
  `Asia/Ho_Chi_Minh`, `Asia/Calcutta` for `Asia/Kolkata`,
  `Pacific/Enderbury` for `Pacific/Kanton`) and omits `UTC`
  entirely. The backend's default (`Asia/Ho_Chi_Minh`) is therefore
  always pickable. Verified by executing the module in Node 24
  (422 zones; see the checks below).
- New `Frontend/src/components/TimezoneSelect.tsx`: a small combobox
  built from the shared `Input` (Radix Select cannot filter ~400
  zones; no new dependency). Type to filter, arrows + Enter to pick,
  Escape to close. Common zones first (`Asia/Ho_Chi_Minh` at the
  top), then the rest alphabetically, each with its live GMT offset
  (e.g. `Asia/Ho_Chi_Minh (GMT+7)`). Rendered rows are capped at 100
  with a "refine your search" note. Blurring without picking reverts
  the text to the saved zone — a half-typed query is never mistaken
  for the setting.
- The stored value is always present and selectable
  (`buildZoneGroups` prepends it when the runtime list lacks it), so
  opening the dropdown can never silently reset a saved zone.
  Saving uses the same API and the same server-side `ZoneInfo`
  validation; no backend change, no migration.

### Session-timeout helper

One muted line under the field, VI/EN, in the same helper style as
the notification descriptions: it is the maximum gap between two
consecutive events in one customer journey session (a longer gap
starts a new session) and it does not affect sign-in. Field
behaviour, range (1–1440) and label are unchanged.

### Verification

- Executed the zone logic directly (compiled `timezones.ts` with
  the project tsc, 17 checks in Node): 422 zones, no duplicates,
  `Asia/Ho_Chi_Minh` first in the common group, an unknown stored
  zone is kept exactly once, filtering works, offsets correct
  (`Asia/Ho_Chi_Minh` → `GMT+7`). The first run caught the real
  `supportedValuesOf` alias gap above — that is why `EXTRA_ZONES`
  exists.
- Frontend build + typecheck pass; oxlint 13 warnings / 0 errors
  (baseline unchanged).

## Batch #25 — Mathur 7: Report + Chatbot, nhóm 3 (2026-12-07)

Nhóm 3 trong batch #25 (nhóm detection mở rộng taxonomy song
song — enum + engine thuộc về nhóm đó, xem
`docs/phase6/DECISIONS.md`). Việc của nhóm này chỉ là nhãn và
diễn giải trong báo cáo + chatbot, không đổi detection, risk,
recommendation hay frontend.

### Nguồn học thuật (trích dẫn duy nhất được dùng)

- Mathur et al. (2019): 7 loại dark pattern — sneaking,
  urgency, misdirection, social proof, scarcity, forced action,
  obstruction.
- Witte et al. (2025), *European Journal of Marketing* 59(13),
  áp dụng Information Manipulation Theory (IMT, McCornack 1992)
  lên taxonomy của Mathur: IMT có 4 nguyên tắc của thông tin
  trung thực — quality (chất lượng), quantity (lượng thông tin),
  relevance (tính liên quan), clarity (tính rõ ràng). Kết quả
  đã công bố mà batch này dùng: **scarcity vi phạm quantity +
  relevance; sneaking vi phạm cả 4 nguyên tắc.** Không dùng số
  liệu nào khác của bài báo — không có số liệu nào khác được
  đưa cho batch này.

### Bảng nhãn VI/EN (`report_service.CATEGORY_LABELS`)

| Category | VI | EN |
| --- | --- | --- |
| sneaking | Lén lút | Sneaking |
| urgency | Gấp gáp | Urgency |
| misdirection | Đánh lạc hướng | Misdirection |
| social_proof | Bằng chứng xã hội | Social proof |
| scarcity | Khan hiếm | Scarcity |
| forced_action | Ép buộc hành động | Forced action |
| obstruction | Cản trở | Obstruction |
| hidden_costs *(deprecated, giữ cho finding cũ)* | Chi phí ẩn | Hidden costs |
| preselection *(deprecated, giữ cho finding cũ)* | Chọn trước | Preselection |

### Report `by_category`

`_findings_section` đếm theo chuỗi category thô nên đã đếm
đúng mọi loại mới mà không cần sửa logic — 7 loại mới và 2
loại cũ đều xuất hiện khi finding cũ/mới có chúng. Snapshot
thêm `findings.by_category_labels` (nhãn của các loại đang có
mặt) để frontend sau này dùng mà không phải hard-code nhãn;
`by_category` và từng row vẫn giữ code thô.

### Executive summary diễn giải theo IMT

`build_executive_summary` thêm fact
`top_category_imt_principles` (danh sách nguyên tắc, hoặc
`None`) và chỉ thêm câu diễn giải khi top category có ánh xạ
**đã công bố** (`IMT_VIOLATIONS_PUBLISHED`: scarcity →
quantity + relevance; sneaking → cả 4). Ví dụ (VI): "Theo
khung IMT (Witte và cộng sự, 2025), nhóm Khan hiếm vi phạm
nguyên tắc lượng thông tin và tính liên quan." Top category
khác — kể cả 5 loại Mathur còn lại và 2 loại cũ — chỉ được
nêu tên + số lượng, không có câu IMT nào. Câu này chỉ diễn
giải từ số liệu thật trong snapshot (top category đã đếm),
không bịa số, không bịa kết luận.

### Ánh xạ IMT cho 5 loại còn lại: ĐỀ XUẤT, chưa áp dụng

Bảng dưới là **đề xuất, không phải kết quả công bố** — nó
khớp với `maxims` từng rule mà nhóm detection gắn trong
`detection_engine.py` (RULES_VERSION 7.0), và được ghi ở đây
để hai nhóm không đề xuất hai bảng khác nhau. Nó KHÔNG có
trong code của nhóm 3: executive summary không dùng nó, và
chatbot nói rõ nó chỉ là đề xuất. Alan duyệt mới áp vào code.

| Category | Nguyên tắc vi phạm (đề xuất) |
| --- | --- |
| urgency | quantity + relevance |
| misdirection | quality + clarity |
| social_proof | quality + relevance |
| forced_action | quantity + clarity |
| obstruction | quantity + clarity |

### Chatbot (phần thuộc nhóm 3 — xem thêm `docs/chatbots/DECISIONS.md`)

- KB sales (`sales_knowledge_base.json`, v1.1): entry
  `dark-patterns` liệt kê 7 loại Mathur thay cho "10 quy tắc
  thuộc 4 nhóm"; entry mới `imt-principles` giải thích IMT và
  chỉ nêu ánh xạ đã công bố cho scarcity/sneaking, phần còn
  lại ghi rõ là đề xuất.
- Assistant (`chat_service._answer_findings`): số lượng theo
  nhóm hiển thị bằng nhãn VI/EN chung với báo cáo
  (`report_service.CATEGORY_LABELS`), loại 0 phát hiện được
  lược bỏ; đường gọi Gemini và system prompt không đổi.
