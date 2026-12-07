# SePay — Decisions (the only billing provider, bank transfer)

> **2026-12-03 decision (Alan): SePay is the only payment provider.**
> VNPay and PayOS were removed entirely — their code (`vnpay.py`,
> `payos.py`), router endpoints, provider columns (migration
> `0013_remove_vnpay_payos.py`), tests and frontend pages are gone —
> and MoMo/ZaloPay will never be built. This file's sections below
> were written when SePay was the third provider alongside VNPay and
> PayOS; the flow they describe is unchanged, only the other two
> providers no longer exist.

## 1. Provider seam (VNPay + PayOS + SePay, open to a fourth)

SePay is the third implementation of the provider seam defined in
`Backend/app/services/payment_providers.py` (`PROVIDERS =
("vnpay", "payos", "sepay")`, `FUTURE_PROVIDERS = ("momo",
"zalopay")`). The seam contract is unchanged: each provider module
is pure functions plus one create-payment path and one verified
callback path, and `billing_service.py` keeps owning the shared
rules (one active subscription, renewal +1 month, plan change needs
`confirm_plan_change`, entitlements, activity log, receipt email).
All three providers activate through the same
`_activate_paid_order()` tail, so a SePay payment cannot produce a
different subscription outcome than a VNPay or PayOS one.

The one thing SePay changes about the shape of an order is that
there is **no hosted payment page and no API call at order time**:
creating a SePay order only mints a payment code. The response
carries transfer instructions instead of a redirect URL
(`payment_url` is `""` — an empty string, never a fake URL), and
the frontend shows them on `/app/billing/sepay-transfer`, which
polls the order until the webhook activates it.

## 2. SePay facts (verified against the official docs, 2026-12-03)

Sources (all read 2026-12-03):

- Webhook integration (payload, valid response, idempotency):
  https://developer.sepay.vn/vi/sepay-webhooks/tich-hop-webhook
- Webhook authentication (HMAC-SHA256, API Key, OAuth 2.0):
  https://developer.sepay.vn/vi/sepay-webhooks/xac-thuc
- Test mode quick start (Test mode, test bank account, webhook,
  simulate transaction):
  https://developer.sepay.vn/vi/sepay-webhooks/test-mode/bat-dau-nhanh
- Simulate transaction (form fields, processing pipeline):
  https://developer.sepay.vn/vi/tien-ich-khac/test-mode/mo-phong-giao-dich
- SePay CLI sandbox (`sandbox init/simulate`, `webhook listen`):
  https://developer.sepay.vn/vi/agents/cli/sandbox

Facts the code relies on:

- **Bank transfer, not checkout.** The customer transfers money to
  the merchant's bank account with a payment code in the transfer
  content; SePay POSTs a webhook when it detects the transfer.
  There is no payment URL, no redirect, no return URL.
- **Webhook auth is chosen per webhook** in the SePay dashboard
  (my.sepay.vn, Test mode or Live): None / API Key / HMAC-SHA256
  (recommended) / OAuth 2.0. This backend implements HMAC-SHA256
  only — Alan must pick it when creating the webhook. A webhook
  created with "Không xác thực" would be accepted by nobody here:
  verification requires a secret, and an unconfigured secret means
  every webhook is rejected (code `97`).
- **HMAC-SHA256** (docs, "Cách SePay ký"): timestamp (Unix
  seconds) + "." + raw body, HMAC-SHA256 with the webhook Secret
  Key, sent as `X-SePay-Signature: sha256={hex}` plus
  `X-SePay-Timestamp: {timestamp}`. The signature covers the **raw
  body bytes** — re-serialising parsed JSON does not reproduce it
  (the handler reads `await request.body()` before parsing).
  Timestamps more than 5 minutes off are rejected (anti-replay,
  per SePay's own example code).
- **Webhook payload** (JSON): `id` (SePay transaction id, stable
  across retries — use as the dedup key), `gateway` (bank name,
  e.g. `BIDV`), `transactionDate` (`YYYY-MM-DD HH:mm:ss`, Vietnam
  time), `accountNumber`, `subAccount` (VA, may be `""`),
  `code` (payment code parsed from the transfer content, may be
  `null`), `content` (original transfer content),
  `transferType` (`"in"` / `"out"`), `transferAmount` (VND,
  always positive), `accumulated`, `referenceCode`, `description`.
- **Valid response**: HTTP 200 or 201 **with body exactly
  `{"success": true}`**. SePay counts anything else as a failed
  delivery — even HTTP 200 with a different body — and retries.
  This backend therefore answers a processed webhook with exactly
  `{"success": true}` (no `code`/`message` fields on success);
  rejected webhooks answer `{"success": false, "code": "..",
  "message": ".."}`. Retries of a rejection are harmless:
  verification is stateless and activation is idempotent.
  (Fixed during completion of this phase: the first version
  returned `code`/`message` on success too, which the docs rule
  out.)
- **Retries and idempotency.** SePay retries delivery up to 7× on
  a failed answer. The same transaction can also arrive twice from
  a manual replay. This backend dedupes on the order: a webhook
  for an already-paid order answers `00` and changes nothing
  (the SePay transaction id is stored on the order as
  `sepay_transaction_id`).
- **Payment codes are at most 10 characters** and are detected in
  the transfer content against the prefixes configured at
  Company → General settings → Payment code structure. This
  backend uses `"TC"` + 8 digits (exactly 10 chars) and also
  extracts the code from `content` itself, so matching does not
  depend on the dashboard prefix configuration — and does not
  depend on SePay's `code` field being populated either (it is
  `null` when no configured prefix matches).
- **Test mode is fully separate from Live.** "Mô phỏng giao dịch"
  (Simulate transaction) creates a mock incoming transfer and
  fires webhooks exactly like a real one; no real money moves.
  Test-mode webhooks only receive simulated transactions. A
  webhook URL can be a public URL (a tunnel) or received via
  SePay CLI `webhook listen` (no tunnel needed for localhost).
  SSL verification is off in Test mode, so plain-HTTP endpoints
  are accepted there.
- **VietQR image (optional).** The public VietQR Quick Link
  service builds a scannable QR from real order data —
  `https://img.vietqr.io/image/<BANK_ID>-<ACCOUNT_NO>-<TEMPLATE>.png?amount=...&addInfo=...&accountName=...`
  where BANK_ID is the bank BIN, common name or NAPAS short name
  (e.g. `970418`, `Vietinbank`, `BIDV`). No API key, no stored
  image — the URL is derived from the order at response time
  (`sepay.build_vietqr_url`, template `compact2`).

## 3. Webhook handling (`POST /billing/sepay/webhook`)

Order of checks in `billing_service.process_sepay_webhook`:
signature (HMAC-SHA256 over the raw body, timestamp within 5
minutes) first, then payload parses as JSON, then
`transferType == "in"` (an outgoing transfer is ignored with
`00`, it is not a payment to us), then the payment code
(`code` field, falling back to extraction from `content`), then
the order, then duplicate (already-paid → `00` "Already
confirmed"), then the receiving account number (a transfer to a
different account with the right code is not our payment; skipped
when the payload carries no account number), then the amount.
Only then is the order marked Paid and the subscription
activated through the shared path.

Codes (same vocabulary as the VNPay IPN / payOS webhook): `00`
processed, `01` order not found, `04` invalid amount, `97`
invalid signature. The router always answers HTTP 200.

Two deliberate behaviours worth knowing:

- **No "failed payment" signal.** SePay has no failed-payment
  callback: a transfer either arrives or it does not. A mismatched
  amount leaves the order pending (code `04`) — the customer can
  retry the transfer with the right amount — and the order is
  never marked failed by this webhook.
- **Half-configured SePay is unconfigured.** Order creation
  requires the webhook secret AND all four bank details
  (`SEPAY_WEBHOOK_SECRET`, `SEPAY_BANK_CODE`, `SEPAY_BANK_NAME`,
  `SEPAY_ACCOUNT_NUMBER`, `SEPAY_ACCOUNT_HOLDER`); otherwise the
  endpoint answers 503 `sepay_not_configured` and the frontend
  labels the method unavailable. The transfer instructions would
  be wrong without the bank details, so there is no partial mode.

## 4. What is NOT built

- MoMo, ZaloPay (next providers on the same seam).
- API Key / OAuth 2.0 webhook auth (HMAC-SHA256 only — the
  recommended method).
- Virtual accounts (VA): the payload's `subAccount` is stored
  nowhere; matching is by payment code + account number only.
- Refunds, invoices, proration, recurring auto-charge (open
  decision), MCP billing tools.
- A live SePay Sandbox payment with real keys (pending Alan —
  see §5).

## 5. Live-test steps for Alan (needs his SePay account)

0. Update the local project to the SePay zip first: back up
   `Backend/.env` elsewhere (it holds your real VNPay keys),
   extract the new zip over the old folder, then restore `.env`.
   The SePay code (migration `0012_sepay`, the
   `/billing/sepay/webhook` endpoint, the transfer page) exists
   only in the new zip — without it, Billing shows no SePay
   option.
1. Create a free account at https://sepay.vn (dashboard
   https://my.sepay.vn). In the sidebar, switch on **Test mode**.
2. In Test mode → **Tài khoản ngân hàng** → **Thêm tài khoản**,
   create a test bank account (tab **Tạo thủ công**).
3. In Test mode → **Tích hợp Webhook** → **Thêm webhook**:
   name it, set the URL to
   `https://<your-public-domain>/api/v1/billing/sepay/webhook`
   (a tunnel like the cloudflared one used for VNPay works; or
   pick **Nhận qua SePay CLI** and run `sepay webhook listen`
   instead — no tunnel needed), set **Phương thức xác thực** to
   **HMAC-SHA256**, and copy the Secret Key shown once.
4. Put the secret and the receiving bank details in
   `Backend/.env` (never paste them in chat, never commit them):
   `SEPAY_WEBHOOK_SECRET=...`, `SEPAY_BANK_CODE=...` (BIN, e.g.
   `970418`, or NAPAS short name, e.g. `BIDV`),
   `SEPAY_BANK_NAME=...`, `SEPAY_ACCOUNT_NUMBER=...`,
   `SEPAY_ACCOUNT_HOLDER=...`. Run `alembic upgrade head`
   (migration `0012_sepay`) BEFORE restarting the backend, so
   the new columns exist when it starts.
5. Start the backend and frontend, buy a plan with **SePay** as
   the payment method, and follow the transfer instructions
   (bank, account, exact amount, payment code in the content).
6. In Test mode → **Mô phỏng giao dịch**, pick the test bank
   account, set **Loại giao dịch** to **Tiền vào**, the exact
   plan amount, and the payment code in **Nội dung chuyển
   khoản**, then **Gửi giao dịch thử**. The subscription must
   become Active and the transfer page must flip from pending to
   paid. Check the result in Test mode → **Tích hợp Webhook** →
   tab **Lịch sử gửi** (a processed delivery shows success).
7. The same flow with placeholder keys and a locally signed
   webhook was exercised end to end in this environment (see
   §6); the only step that needs a real SePay account is the
   simulated transfer in the dashboard.

## 6. Verification in this environment

- **Backend pytest: 374 passed, 0 warnings** (350 before + 24
  new SePay tests). **MCP suite: 27 passed.** `ruff check` +
  `ruff format --check` clean.
- **Frontend**: `npx tsc -b` clean, `npm run build` clean,
  oxlint 13 warnings / 0 errors (unchanged baseline).
- **Live E2E** (17 steps, all green) against the real backend
  with placeholder SePay settings and a locally signed webhook
  (no SePay account, no real money): register → verify → login
  → org → providers shows sepay configured, vnpay/payos not →
  create SePay Growth order `TC40F99627F309`, payment code
  `TC42124381`, transfer instructions with the test BIDV bank
  details and a VietQR URL, `payment_url` empty → VNPay/PayOS
  orders 503 `not_configured` on the same org → signed
  simulated webhook answers exactly `{"success": true}` →
  subscription **Active Growth**, entitlements 10 websites →
  duplicate webhook no-op, `end_at` unchanged.
- **Zip**: 654,572 bytes, **251 files** (246 before + 5 new SePay
  files), verified directly with `unzip -l` (count) and `unzip -t`
  (clean), plus a direct project-vs-zip diff (0 missing, 0 extra);
  no `.env`, `trustcheckout-phase1/` prefix kept.
