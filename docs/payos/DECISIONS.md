# PayOS — Decisions (second billing provider)

> **Historical record — the PayOS integration was removed on 2026-12-03**
> (Alan's SePay-only decision). The code, tests and frontend pages are
> gone; this file is kept only as a record of what was built.

PayOS is the second payment gateway in TrustCheckout, added after
VNPay (Phase B). Alan chose the order on 2026-12-02: **PayOS first,
then MoMo and ZaloPay later**, so customers can pick a payment
method. MoMo and ZaloPay are NOT built here — the provider seam
below is what makes adding them later a small, contained change.

## 1. Provider seam (VNPay + PayOS, open to a third)

`Backend/app/services/payment_providers.py` is the seam. It does
not implement any gateway; it records the contract every provider
module must satisfy and the set of known providers:

- `PROVIDERS = ("vnpay", "payos")` — the providers the API accepts.
- `FUTURE_PROVIDERS = ("momo", "zalopay")` — named, not implemented.
- Each provider module (e.g. `services/vnpay.py`,
  `services/payos.py`) provides: `is_configured(settings)`, a
  create-payment function, and a verify-callback function.
- `services/billing_service.py` owns the shared rules and never
  delegates them: one active subscription per org, same plan =
  renewal +1 month, different plan needs `confirm_plan_change`
  (409 otherwise), entitlements, activity log, receipt email.
  Both providers call the same `_activate_paid_order()` tail, so a
  paid PayOS order and a paid VNPay order produce identical
  subscription state.

`PaymentOrder` carries `provider` (`vnpay`/`payos`, default
`vnpay` for existing rows) plus PayOS-only columns
`payos_order_code` (numeric, unique), `payos_payment_link_id`,
`payos_reference`. Migration: `0011_payos.py`.

## 2. PayOS facts (verified against the official docs, 2026-12-02)

Sources: https://payos.vn/docs (Tạo Link thanh toán, Webhook),
https://payos.vn/docs/api (API reference), and the official
payOS Node SDK's `src/utils/convertObjToQueryStr.ts` (the
canonicalisation algorithm). The signature facts below were
proven against payOS's own published test vector before any code
was written (see §3).

- **Create payment link**: `POST https://api-merchant.payos.vn/v2/payment-requests`,
  headers `x-client-id` / `x-api-key`. Body:
  `orderCode` (integer, unique), `amount` (plain VND integer —
  **no ×100**, unlike VNPay), `description` (max 25 chars),
  `returnUrl`, `cancelUrl`, `signature`. Success: `code "00"`,
  `data.checkoutUrl`, `data.paymentLinkId`, `data.qrCode`, and a
  response `signature` over `data` that must be verified.
  The HTTP client is built with `trust_env=False`, so the call
  goes directly to payOS: httpx otherwise reads
  `HTTP(S)_PROXY`/`NO_PROXY` from the environment, and a
  `NO_PROXY` entry with a bracketed IPv6 address (common in
  container runtimes — this VM's own proxy vars trigger it)
  makes client construction itself raise `InvalidURL`, so the
  order would 500 before any network call.
- **Signature**: HMAC-SHA256 with the checksum key over a
  canonical string — object keys deep-sorted alphabetically
  (arrays keep order, objects inside are sorted), values
  serialised (nested objects/arrays as compact JSON, `null` as
  `""`, booleans as `true`/`false`, everything else as a plain
  string), joined as
  `encodeURIComponent(key)=encodeURIComponent(value)` with `&`.
  The same function signs the 5-field payment request
  (`amount, cancelUrl, description, orderCode, returnUrl`), the
  webhook `data`, and the create-link response `data`. Python
  equivalent of `encodeURIComponent` is
  `urllib.parse.quote(s, safe="!~*'()")` — the apostrophe matters
  (see §3).
- **`orderCode` is numeric and unique.** The VNPay transaction
  reference (`TC` + 12 hex chars) does NOT work for payOS. Each
  PayOS order gets a random 10-digit integer, generated until it
  is unique in the `payment_orders` table (10 tries, then 500).
- **Webhook**: payOS POSTs JSON
  `{code, desc, success, data, signature}` to the URL configured
  **in the payOS dashboard** (my.payos.vn, per payment channel).
  The create-link API takes **no per-request webhook URL**, and
  this backend never sends one — `payos_webhook_url` in config /
  `.env.example` is documentation only, exactly like
  `vnpay_ipn_url`. When the webhook URL is saved, payOS sends a
  test request; the endpoint must answer 2xx.
  The signature covers `data` only. Webhook `data` fields
  (API-reference sample): `orderCode, amount, description,
  accountNumber, reference, transactionDateTime, currency,
  paymentLinkId, code, desc, counterAccountBankId,
  counterAccountBankName, counterAccountName,
  counterAccountNumber, virtualAccountName,
  virtualAccountNumber`.
  Activation requires all three: envelope `success` is true,
  envelope `code == "00"`, and `data.code == "00"`.
- **Sandbox vs production**: one API host
  (`api-merchant.payos.vn`); the credentials decide the
  environment. There is also a confirm-webhook-URL API
  (`POST /v2/webhooks/confirm` with `{"webhookUrl": ...}`) — the
  dashboard is the primary path and is what Alan should use.
- **Description limit**: 25 chars. The backend builds
  `"TC {plan name}"` (e.g. `"TC Growth"`); payOS notes a 9-char
  limit only for receiving bank accounts not linked through
  payOS — not applicable here, since payOS generates the
  receiving account.

## 3. Signature test vectors (proof, not just code)

The published payOS payout vector (docs, "Kiểm tra dữ liệu với
signature") reproduces **exactly** with the URL-encoded
canonicalisation and **fails** with the plain (unencoded) form:

- Checksum key:
  `6e91f59952acc8918c49c4a8e380136d66d1fbbf3375926840a8a7e434d4b325`
- Expected signature:
  `34d500c4e17feaad8fab528ac3ae089353e276ca9fb4c6654c06ffdfbd88cc5d`
- The data is the docs' payout list (1 payout, 3 transactions,
  pagination) — note the field is `transactionDatetime`
  (lowercase `t`) in the payout payload, while the webhook
  payload uses `transactionDateTime` (capital `T`); payOS is
  inconsistent here and both spellings are tested as written.

Two further fixed vectors live in `Backend/tests/test_payos.py`:
a payment-request vector (amount 799000, orderCode 1234567890,
description `"TC Growth"`) and a webhook-sample vector (API
reference sample, orderCode 123, amount 3000), each computed with
an independent `hmac` call in the test.

## 4. Webhook handling (`POST /billing/payos/webhook`)

Public, always HTTP 200 with `{"code", "desc"}` using VNPay's
vocabulary so both providers report the same way:

| code | meaning |
| --- | --- |
| `00` | processed — includes duplicate webhooks (`Already confirmed`, no state change) and failed payments (order marked failed, no subscription) |
| `01` | order not found (unknown `orderCode`) |
| `04` | amount mismatch |
| `97` | invalid signature |

Checks run in this order: signature → order → duplicate →
amount → outcome. A duplicate webhook is a no-op (the
subscription `end_at` does not move). The browser return URL
(`GET /billing/payos/return`, frontend route
`/billing/payos-return`) is display only — it never activates
anything, exactly like the VNPay return page; it polls the
backend while the order is pending so the status flips to paid
once the webhook arrives.

## 5. What is NOT built

- MoMo, ZaloPay (next, same seam), SePay.
- Refunds, invoices, proration.
- Recurring auto-charge (the open architecture decision — payOS
  supports recurring via its own subscription APIs, but that is a
  separate decision, not part of this integration).
- MCP billing tools for payOS (the MCP server's billing surface
  is read-only today and unchanged).
- A real PayOS Sandbox payment: no Sandbox keys exist in this
  environment. Live-test steps for Alan are in §6.

## 6. Live-test steps for Alan (needs his Sandbox keys)

1. Register a free Sandbox account at https://payos.vn, then
   create a payment channel at https://my.payos.vn and copy the
   **Client ID**, **API Key** and **Checksum Key**.
2. Put the three keys in `Backend/.env` (never paste them in
   chat, never commit them):
   `PAYOS_CLIENT_ID=...`, `PAYOS_API_KEY=...`,
   `PAYOS_CHECKSUM_KEY=...`.
3. In the payOS dashboard, set the webhook URL for the channel
   to `https://<your-public-domain>/api/v1/billing/payos/webhook`
   (a tunnel like the cloudflared one used for VNPay works;
   payOS sends a test request when the URL is saved — the
   endpoint must answer 2xx).
4. Start the backend and frontend, buy a plan with **PayOS** as
   the payment method, pay on the payOS checkout page, and check
   that the subscription becomes Active and the return page flips
   from pending to paid.
5. The same flow with placeholder keys and a local mock payOS
   server was exercised end to end in this environment (see §7);
   the only step that needs real keys is the real checkout page.

## 7. Verification in this environment

- Backend 324 + MCP 27 passed before this change; after it the
  full suites were re-run (see the delivery report for the final
  counts). 24 new PayOS tests in `Backend/tests/test_payos.py`:
  signature vectors (§3), order-code generation, HTTP layer
  (mock transport), create-order validation + 503, providers
  endpoint, webhook valid / bad signature / wrong key / amount
  mismatch / unknown order / failed payment / duplicate no-op,
  renewal + plan-change lifecycle, return endpoint, and
  VNPay + PayOS orders coexisting.
- `ruff check` + `ruff format --check` clean for Backend; MCP
  package untouched.
- Frontend: `npm run build` + typecheck clean; the Billing page
  shows a VNPay/PayOS picker, labels PayOS "not configured" from
  the backend flag when its keys are blank, and the
  `/billing/payos-return` route polls while pending.
- Live E2E with a local mock payOS API (placeholder keys,
  `PAYOS_API_BASE_URL` pointed at the mock): create order →
  checkout URL → signed webhook → subscription Active → duplicate
  webhook no-op, over real HTTP against the running server.
