# Chatbots — Decisions

## What was built

Two chatbots, both deterministic (keyword matching), no LLM:

1. **Public sales chatbot** — unauthenticated, floating widget on
   the landing page (`Frontend/src/components/chat.tsx`,
   `PublicChatWidget`). Endpoints `POST /api/v1/chat/public` and
   `GET /api/v1/chat/public/topics`.
2. **Authenticated product assistant** — inside the app, opened
   from the header button in `AppLayout`. Endpoint
   `POST /api/v1/organizations/{org_id}/chat/assistant`, org-scoped
   with the same `overview.read` permission as the overview page
   (every role, including Viewer, may read their own org's data;
   non-members get 404, unauthenticated callers get 401).

Tests: `Backend/tests/test_chatbots.py` (20 tests).

## Why no LLM

No LLM API key exists in this project and none was provisioned for
it. The brief's chatbots are a sales/assistant feature, not a
generative one: the public bot must only repeat documented product
facts, and the assistant must only repeat numbers that already
exist in the database. A deterministic matcher is the honest
implementation of that contract — an LLM would add hallucination
risk (invented prices, invented findings) and an external
dependency for no benefit here. An LLM provider integration is a
documented future option: it would replace `answer_public` /
`answer_assistant` in `app/services/chat_service.py` behind the
same endpoints and response shape, with the knowledge base and the
service layer kept as the retrieval source — it is NOT implemented.

## Public bot: knowledge base as the source of truth

`Backend/app/data/sales_knowledge_base.json` (version 1.0) holds
14 curated entries: what TrustCheckout is, the 12 modules, website
verification, audit, dark patterns, journey, process mining, TRS,
recommendations, reports, VNPay payment, getting started, language
/ theme, and "are you a human?". Every answer is a real product
fact taken from the project documentation — no fake testimonials,
no fake customers, no market claims.

**Prices are NOT in the knowledge base.** Pricing answers are
generated at runtime from `billing_service.PLANS` (the same dict
that seeds the `plans` table), so the bot can never quote a stale
price. A question naming one plan ("Growth giá bao nhiêu?") gets
that plan's price, limits and features; a generic pricing question
lists all four plans. All prices are labelled sample prices, as
they are everywhere else.

Matching: the message is normalized (lowercase, Vietnamese
diacritics stripped, whitespace collapsed) and each entry is scored
by keyword hits; the best-scoring entry wins. Two traps found by
the tests and fixed in the matcher:

- **The brand name contains "checkout"**: without stripping
  "trustcheckout" from the message first, every question
  mentioning the product matched the funnel/checkout keywords.
  The matcher removes the brand name before scoring.
- **Short keywords match inside other words**: "hi" fired inside
  "nhieu", "the" (thẻ) inside "thế nào". Keywords of 3 characters
  or fewer now only match on whole-word boundaries. Two keywords
  were also removed as too ambiguous after diacritic stripping:
  "gia" (giá vs. gia đình — pricing still matches via "bao nhieu"
  / "goi" / plan names) and "the" (thẻ vs. thế).

Out-of-scope questions get an honest fallback ("Tôi chưa có thông
tin này…") that lists what the bot can answer. The bot never
pretends to be human: the "are you a human?" entry says plainly
that it is an automated assistant with no access to user data, and
the widget is labelled "Trợ lý ảo (bot)".

## Public rate limit

`POST /chat/public` is limited to 30 requests / 60 s per client
IP, in memory (`app/api/v1/chat.py`). It is a demo guard, not a
distributed limiter: each worker has its own counter and counters
reset on restart. A production deployment would move this to Redis
(the project already has one). The 31st request in a window gets
429. The assistant endpoint needs no separate limit: it is
authenticated and org-scoped.

## Assistant: real numbers only

The assistant detects one intent per message (findings, risk,
funnel, recommendations, plan, websites, audits, process mining,
overview, greeting) by the same keyword scoring, then calls the
real service layer:

| Intent | Source of the numbers |
| --- | --- |
| findings | `detection_service.finding_counts_by_category` (org-wide) |
| risk | latest `RiskAssessment` row for the org, by `computed_at` |
| funnel | `journey_service.compute_journey` (30 min sessions) |
| recommendations | top 3 `Recommendation` rows by BPS, org-wide |
| plan | `billing_service.get_entitlements` (plan + usage) |
| websites | `Website` rows for the org (first 5) |
| audits | `audit_service.count_audits_for_org` + latest `AuditJob` |
| process mining | `process_mining_service.compute_process_mining` |
| overview | `overview_service.get_overview` counts |

Website-dependent intents (funnel, process mining) accept an
optional `website_id`; when omitted they use the org's first
website (by creation time) and **name it in the answer**, so the
numbers are never unattributed. A `website_id` from another org
is 404, exactly like the REST endpoints. When there is no data the
answer says so ("Chưa có đánh giá rủi ro nào…", "chưa có website
nào…") — it never invents a figure, and it never reports 0 as a
score.

Every answer carries `sources` (e.g. `["risk.latest_assessment"]`)
so the UI can show where a number came from.

## Conversation history: NOT persisted

There is no `ChatMessage` table and no history endpoint. Every
answer is computed from live data at request time, so a stored
answer could go stale (a TRS score changes when a new assessment
is computed). The frontend keeps the current conversation in
component state only; closing the widget/panel discards it.
Persisting history is a future option, not implemented.

## Frontend

- `Frontend/src/components/chat.tsx`: shared `ChatBox` (message
  list + suggested questions + input), `PublicChatWidget` (fixed
  bottom-right button on the landing page; suggested questions
  come from `GET /chat/public/topics`) and `AssistantPanel`
  (dialog in the app layout, opened from the header button;
  shows "no organization" when the user has none).
- `Frontend/src/lib/api.ts`: `chatApi` (public topics/chat,
  assistant chat). `Frontend/src/lib/i18n.tsx`: chat strings in
  vi/en. Both bots are labelled as bots, never as a human agent.
  Every control works or is absent — no dead buttons.
- Suggested questions on input focus (2026-12-04): `ChatBox`
  shows the suggestion chips when the input gains focus and is
  empty (blur hides them after 150 ms so a chip click still
  lands); clicking a chip sends it as the question. Public
  widget shows 6 fixed questions (what-is, pricing, payment,
  risk, getting-started, verification) chosen from
  `GET /chat/public/topics` — each is covered by a test that
  posts it to the public endpoint and asserts a real answer
  (`test_public_suggested_questions_*_are_answerable`). The
  assistant shows 6 questions grounded in its intents
  (findings, TRS, funnel, recommendations, plan, websites).
- Contact line (2026-12-04): the shared `ChatBox` footer shows
  "Liên hệ Zalo / SĐT: 0355359297" (tel: link + zalo.me link),
  and the public bot's out-of-scope fallback answer appends the
  same line. The number appears nowhere else in the UI.
- Matching note (2026-12-04): `normalize()` folds `đ` to `d`
  by hand because `đ` has no NFKD decomposition — without this
  the KB's own sample question "Bắt đầu dùng TrustCheckout như
  thế nào?" never matched its getting-started keywords.

## Gemini — optional LLM layer (grounded-then-AI)

Both bots share one call path, `app/services/gemini_client.py`
(`generate_reply`, Gemini REST `generateContent`, model
`gemini-3.5-flash-lite` by default, temperature 0.2, max 800 output
tokens, 15 s timeout). Settings: `GEMINI_API_KEY` (blank by
default), `GEMINI_MODEL`, `GEMINI_TIMEOUT_SECONDS` (5–60) in
`app/core/config.py`; template values in `Backend/.env.example`.
**Model note (2026-12-07):** `gemini-2.5-flash` was retired by
Google on 2026-12-01 and new keys get HTTP 404 for it, so the
default is now its official replacement `gemini-3.5-flash-lite`.
If Google retires a model again, change `GEMINI_MODEL` in `.env`
— no code change is needed.
The key is read from the environment at runtime only and is never
logged — neither the key nor the full prompt.

Flow (grounded-then-AI): the rule-based layer runs first and
produces the context — for the public bot, the 3 most relevant KB
entries plus the full live pricing table (`build_public_context`);
for the assistant, the answer(s) of the intent handler(s) plus
always the org overview (`build_assistant_context`, all org-scoped).
Gemini receives a locked system prompt (answer ONLY from the
provided context, never invent numbers/prices/features, say plainly
when the context has no answer, reply in the user's language,
~5 sentences max unless listing) and rewrites that context into a
natural answer. Greetings and unmatched messages never call Gemini,
to save quota. Every Gemini answer carries `"source": "gemini"`;
rule-based answers carry `"source": "rule_based"`.

Fallback is silent: no key configured, timeout, 429 or any 4xx/5xx
or unparsable response → `generate_reply` returns `None` and the
caller returns the rule-based answer unchanged. The user never sees
an LLM error.

**Privacy note:** on Google's free tier, content sent to the API
may be used to improve Google's products; on a paid plan it is not
(see Google's AI Studio / Gemini API terms). Recommendation: use a
paid plan when running for real customers; the free tier is fine
for development and demo only.

## Not built

- LLM provider integration (see "Why no LLM") — now implemented
  as the optional Gemini layer above; the rule-based matcher
  remains the fallback and the only behaviour when no key is set.
- Conversation history persistence (see above).
- MCP tools for the chatbots (the MCP server exposes the same
  underlying data through its read-only tools instead).
- A distributed/public rate limiter (in-memory only, see above).
- Proactive messages, typing indicators, file upload in chat,
  or a human handover path (there is no support team to hand
  over to — the bot says so when asked).

## Batch #25 — Mathur 7 labels + IMT (nhóm 3, 2026-12-07)

Nhãn dark-pattern trong chatbot theo taxonomy Mathur 7
(Witte et al. 2025, xem `docs/phase11/DECISIONS.md` — nhóm 3
chỉ làm nhãn/diễn giải, enum + engine thuộc nhóm detection).

- **Sales KB** (`app/data/sales_knowledge_base.json`, v1.0 →
  v1.1): entry `dark-patterns` liệt kê 7 loại Mathur (2019)
  thay cho câu cũ "10 rules in 4 categories"; từ khóa cũ
  (hidden cost, preselection, phí ẩn, chọn trước) vẫn giữ để
  câu hỏi cũ còn match. Entry mới `imt-principles` giải thích
  IMT — 4 nguyên tắc quality / quantity / relevance /
  clarity, ánh xạ đã công bố (scarcity: quantity + relevance;
  sneaking: cả 4), và ghi rõ ánh xạ 5 nhóm còn lại chỉ là đề
  xuất. Không bịa số liệu nào của bài báo ngoài hai ánh xạ
  đã công bố đó.
- **Assistant** (`chat_service._answer_findings`): số lượng
  theo nhóm hiển thị bằng nhãn VI/EN lấy chung từ
  `report_service.CATEGORY_LABELS` (một bảng duy nhất, hai
  mặt báo cáo + chatbot không lệch nhau); code lạ fallback về
  code thô; nhóm có 0 phát hiện được lược khỏi câu trả lời.
- **Không đổi:** đường gọi Gemini (`gemini_client`), system
  prompt VI/EN, fallback rule-based và logic intent — Gemini
  chỉ nhận context đã có nhãn mới, không nhận thêm dữ liệu
  hay chỉ thị mới nào.
