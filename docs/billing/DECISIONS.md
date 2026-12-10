# Billing — Decisions (Phase B, SePay only since 2026-12-03)

> **2026-12-03 decision (Alan): SePay is the only payment provider.**
> VNPay and PayOS were removed entirely (see `docs/sepay/DECISIONS.md`
> and migration `0013_remove_vnpay_payos.py`); MoMo/ZaloPay will never
> be built. The sections below were written when VNPay was first and
> are kept as the record of the original billing rules, which are
> unchanged — only the provider changed.

## Provider: VNPay Sandbox first

VNPay is the first payment provider because the user already has a
BIDV account (BIDV is a supported customer payment method on VNPay)
and VNPay Sandbox is free with test cards — no real money, no
merchant contract needed to develop against it. MoMo / ZaloPay /
SePay are **not** implemented; they are future providers behind the
same `PaymentOrder` / `Subscription` shape, not a rewrite.

## IPN-only activation (never redirect-as-proof)

The single most important rule: **a subscription becomes Active
only after the server verifies a signed VNPay IPN.** The browser
return URL (`GET /billing/vnpay/return`) only displays the order's
*stored* status — a customer who returns from VNPay while the IPN
has not arrived yet still sees `pending`. This is the correct
behaviour: the return redirect is user-controlled and forgeable,
the IPN is server-to-server and signed.

IPN verification order (VNPay spec): signature first, then order
exists, then amount, then payment outcome. A failed signature
answers RspCode `97` and touches nothing; a wrong amount answers
`04`; an unknown order answers `01`; a duplicate IPN for an
already-paid order answers `02` and changes nothing.

A failed payment at the gateway (ResponseCode / TransactionStatus
not `00`) still answers `00`: the IPN itself was received and
processed, and the order is recorded as `failed`. Returning a
non-00 code would make VNPay retry a notification whose outcome is
already final.

## Signature details

- HMAC-SHA512 over the sorted `vnp_*` parameters (excluding
  `vnp_SecureHash` / `vnp_SecureHashType`), values URL-encoded with
  `quote_plus` (space becomes `+`, as in VNPay's own samples).
- The digest is compared case-insensitively: our code emits
  lowercase hex, VNPay's samples emit uppercase.
- `vnp_CreateDate` / `vnp_ExpireDate` are GMT+7 (fixed UTC+7
  offset, no tz database): VNPay's servers run on Vietnam time, so
  a UTC timestamp would make the payment link look expired.
- `vnp_Amount` is the VND amount ×100, per VNPay spec.

## One active subscription per organization

- Same plan while Active = **renewal**: the same subscription row
  extends by one calendar month from its current end (or from now
  if it already ended). `add_months` clamps the day (Jan 31 + 1
  month = Feb 28).
- Different plan = **plan change**: the order needs
  `confirm_plan_change=true` (otherwise 409), and only after a
  verified IPN the old subscription becomes `superseded` and the
  new one becomes the single Active one.
- Payment history keeps every order, each with the current status
  of the subscription it activated (`subscription_status`).
- Cancel is **cancel at period end**: the subscription stays Active
  and usable until `end_at`, then expires. There is no immediate
  revoke and no prorated refund (refunds are not implemented).

The invariant is enforced in `billing_service`, not by a partial
unique index: a `postgresql_where` partial index renders
differently on PostgreSQL and SQLite (the test suite runs on
SQLite), so the service is the single enforcement point and the
tests assert it (renewal keeps one row, plan change leaves exactly
one Active subscription).

## Plans: defined in code, stored in the database

The four plans (Free 0₫ / Starter 299,000₫ / Growth 799,000₫ /
Enterprise 2,990,000₫ per month; Free 1 website + 1 audit/month,
Starter 3 + 4, Growth 10 + unlimited, Enterprise 50 + unlimited)
are the **prototype's sample values**, labelled `is_sample` on
every response. They are defined once in `PLANS`
(`billing_service.py`); `ensure_plans_seeded` writes them into the
`plans` table on demand (so the table is correct under Alembic
migrations *and* under the test suite, which uses `create_all`
and never runs migrations), and migration `0009_billing` seeds the
same rows for production databases. Prices/limits are therefore
data, not `if plan == "premium"` branches in business code.

A new organization has no subscription row and is on the **Free**
plan by derivation (`get_current_plan`).

## Yearly billing period (2026-12-04, Alan's decision)

- Two periods: **"monthly"** (1 calendar month) and **"yearly"**
  (12 calendar months). The order carries `billing_period`, the
  subscription stores it, and both are exposed in the API
  responses (migration `0015_yearly_billing`).
- **Yearly price = 10 monthly payments (2 months free)**, stored
  per plan as `price_yearly_vnd` — never computed at runtime:
  Free 0₫, Starter 2,990,000₫/năm, Growth 7,990,000₫/năm,
  Enterprise 29,900,000₫/năm. The rule is documented as the
  `YEARLY_MONTHS_CHARGED = 10` constant where the seed lives
  (`billing_service.py`); the migration backfills existing rows
  as `price_monthly_vnd * 10`.
- **Renewal vs change** uses plan AND period: the same plan in
  the same period renews the same subscription (monthly +1 month,
  yearly +12 months from its current end). Changing the plan OR
  the period needs `confirm_plan_change=true` (otherwise 409) and
  supersedes the old subscription after a verified webhook.
- **Quotas stay monthly**: a yearly plan has the same monthly
  website/audit limits as the same plan bought monthly (e.g.
  Growth yearly still allows 10 websites and unlimited audits per
  month). The period only changes how long the subscription lasts
  and how much one payment costs.
- Free has no yearly price path: creating an order for Free is a
  422 whatever the period, because Free needs no payment.
- Known limitation: the admin panel's plan PATCH covers
  `price_monthly_vnd` only — the yearly price is seeded and is
  not editable from the admin UI yet (it can be changed in the
  database or the seed; a yearly-price field in the admin form is
  future work, not a silent default).

## Entitlements: enforced, not shown-only

- Website creation: count of non-archived websites < plan limit
  (Free: 1). Archived websites free their slot.
- Audit creation: audits created in the current UTC calendar month
  < plan limit (Free: 1; Growth/Enterprise: unlimited).
- `GET /billing/entitlements` returns the effective plan and both
  usages, so the frontend can show limits honestly.

Enforcement changed existing behaviour, so five existing tests
that legitimately need more than the Free quota now buy Growth
through the real flow first (`buy_plan` in `tests/conftest.py`:
order + locally signed IPN, fake keys): overview website counts,
website pagination, duplicate-domain update, journey wrong-scope,
audit cross-website. See `tests/test_billing.py` for the Free-limit
tests themselves.

## Batch #21 — plan `features` rewritten to match reality (2026-12-06)

- **The old lists implied gating that never existed.** The seeded
  `features` said Free gets "Basic dark-pattern detection" +
  "Overview", Starter adds "CSV import" / "Funnel analytics" /
  "Basic reports", Growth adds "Process mining" / "Risk assessment"
  / "Recommendation engine" / "Advanced reports", Enterprise is
  "Everything in Growth" — but the code enforces only
  `max_websites` and `max_audits_per_month`. A Free org could
  already use CSV import, journey, process mining, risk,
  recommendations and reports. The bullets were display-only
  fiction, so they were rewritten, not enforced.
- **New lists:** all four plans carry the same analysis set —
  Dark-pattern detection, CSV import, Customer journey analytics,
  Process mining, Risk assessment, Recommendation engine, Reports,
  Overview. Enterprise adds only its two honest extras ("Custom
  limits on request", "Hỗ trợ ưu tiên"). Plans differ
  only in `max_websites` / `max_audits_per_month` (rendered as
  numbers on the cards) and price. Batch 26.68: the "(sample
  terms)" / "(sample)" labels are gone — the Enterprise
  description is "For larger businesses with custom needs." and
  the support line is "Hỗ trợ ưu tiên" (English cards map it to
  "Priority support"); migration `0030_enterprise_copy` rewrites
  exactly those two strings on existing Enterprise rows, so
  admin edits to prices/limits/other features survive.
- **Descriptions carry no numbers:** the Free description was
  "Try TrustCheckout on one website." — stale the moment an admin
  changes the limit. It is now "Try TrustCheckout for free."
  (Vietnamese copy in `Frontend/src/lib/planDisplay.ts` updated
  to match). The other three descriptions already stated no
  number and are unchanged.
- **Existing rows:** one-time data migration
  `0018_plan_features_truthful` sets `features` (+ the Free
  `description`) for the four plan codes. Prices, `max_websites`
  and `max_audits_per_month` are untouched — including admin
  edits. (Known live inconsistency, NOT fixed by this batch: the
  Free row Alan edited shows 3 websites / 19 audits per month,
  which beats Starter's 4 audits per month; he should correct it
  in the admin panel.)
- **Why a migration, not a startup sync:** the admin can edit
  `features` via plan PATCH; syncing the seed on startup would
  silently overwrite those edits. The seed in `billing_service.py`
  is the source of truth for NEW databases only.
- Regression test `test_plan_features_do_not_imply_unenforced_gating`
  in `tests/test_billing.py` pins the rule (same list on
  free/starter/growth, Enterprise extras only, no "Basic" /
  "Advanced" / "Everything in" wording, no digit in any
  description).

## Batch #22 — organization creation capped per plan (2026-12-06)

- **The loophole (found by Alan live):** website limits
  (`max_websites`) and audit limits (`max_audits_per_month`) are
  enforced PER ORGANIZATION, but org creation itself was unlimited
  — a Free user could create endless orgs and keep getting more
  websites and audits. New `Plan.max_organizations` (NULL =
  unlimited): Free 1, Starter 3, Growth 10, Enterprise 50.
- **Counting rule:** the count is the organizations where the user
  is OWNER. Being invited to someone else's org as Viewer or Admin
  never consumes the caller's own quota. (Being promoted to Owner
  of an org someone else created does count — you are an Owner
  there — but that needs an existing Owner to promote you.)
- **Effective limit:** MAX `max_organizations` across the plans of
  the user's OWNED orgs — a Starter org raises the cap to 3. The
  limit derives from owned orgs only, not from every membership:
  otherwise being invited as a Viewer to a paid org would silently
  raise your own creation cap. A user who owns no org yet gets the
  Free plan's limit, so creating the first org is always allowed.
  NULL on any owned org's plan means unlimited.
- **Enforcement:** `billing_service.check_organization_limit`,
  called from `organization_service.create_organization` (the same
  pattern as `check_website_limit` in the website service). Over
  the limit → 403 naming the plan and the usage, e.g.
  "Organization limit reached for the Free plan (1/1). Upgrade the
  plan to create more organizations." The detail is English, like
  the website/audit limit errors; the create-org dialog surfaces
  it verbatim. Platform admins (`is_platform_admin`) bypass the
  limit. Existing orgs are never deleted or blocked — only creating
  a NEW org is gated, so a user who already owns more orgs than
  their limit keeps using them and just cannot create more.
- **Surface:** `GET /entitlements` (per-org endpoint) now also
  returns `organizations_used` / `organizations_limit` for the
  requesting user, and the Billing page shows the row next to the
  website/audit usage. `plan_response` exposes `max_organizations`;
  admin plan PATCH accepts it (blank in the admin form = unlimited,
  same as audits — note the pre-existing quirk that an explicit
  NULL is ignored by `admin_service.update_plan`, so unlimited can
  only be set by leaving the field blank on a plan that already has
  NULL, not by clearing a set value).
- **Migration:** `0019_plan_max_organizations` adds the column and
  seeds the four values by plan code; prices, `max_websites`,
  `max_audits_per_month` and `features` are untouched.
- **Consequence (told to Alan):** this closes the new-org
  audit-quota workaround he used while testing — to retest, delete
  the old org (org delete exists since batch #14) or raise the
  limit in the admin panel.
- Tests: `tests/test_organization_limits.py` (9 tests: seed values,
  first org allowed, Free second create 403, Starter raises the cap
  to 3, platform-admin bypass, invited Viewer org does not count,
  admin PATCH accepts the field + 422 on negative, entitlements
  include org usage/limit, over-limit user keeps existing orgs).

## Batch #23, task 3 — browser-scan quota per plan (2026-12-07)

- **The gap:** a browser scan creates no AuditJob, so the monthly
  audit quota never counted it — a Free org could scan unlimited
  pages through the app form or the Chrome extension. New
  `Plan.max_browser_scans_per_month` (NULL = unlimited): Free 5,
  Starter 20, Growth 100, Enterprise unlimited. One scan = one page.
- **Counting rule:** `DetectionRun` rows with `source="browser"`
  created in the current UTC calendar month, per organization (the
  same month window as the audit quota). Audit runs never count
  here, and browser scans never count toward the audit quota.
- **Enforcement:** `billing_service.check_browser_scan_limit`,
  called from `create_browser_scan` in `app.api.v1.findings` before
  the HTML is stored or scanned — over the limit the request is
  rejected with 403 naming the plan and the usage, e.g.
  "Monthly browser scan limit reached for the Free plan (5/5).
  Upgrade the plan to run more browser scans." A rejected request
  creates no DetectionRun and consumes nothing.
- **Surface:** `GET /entitlements` returns
  `browser_scans_used_this_month` / `browser_scans_limit`
  (`null` limit = unlimited); `plan_response` exposes
  `max_browser_scans_per_month` on the plan list / public plans.
  The Audits page is meant to show a "Browser scans used/limit"
  line from those two fields (frontend wiring not in this batch).
  Admin plan PATCH does NOT accept the field yet — the limit is
  seed-only until the admin form is extended (same pattern as
  `max_organizations` in batch #22, which was added to PATCH in
  the same batch; here it was left out deliberately so the admin
  files stay untouched).
- **Migration:** `0020_plan_max_browser_scans` adds the column and
  seeds the four values by plan code; prices, `max_websites`,
  `max_audits_per_month`, `max_organizations` and `features` are
  untouched, including admin edits.
- Tests: `tests/test_browser_scan_quota.py` (5 tests: Free capped at
  5 with 403 + rejected scan consumes nothing, entitlements show
  usage without touching the audit quota, Starter capped at 20,
  Enterprise unlimited, quota isolated per organization) plus plan
  seed / public-plan field / entitlements-default assertions in
  `tests/test_billing.py`. (The per-scan report built in the same
  batch is documented in `docs/browser-scan/DECISIONS.md`.)

## What is NOT built

- **Recurring auto-charge** (the open architecture decision):
  VNPay tokenization / recurring billing is not implemented.
  Renewal happens when the customer pays again.
- **Refunds** (VNPay QueryDR / refund API): no endpoint.
- **MoMo / ZaloPay / SePay**: no code.
- **Invoices / receipts**: no document is generated.
- **Proration** on plan change: the new plan starts a fresh month
  at full price; the old plan's remaining time is not credited.
- **MCP tools for billing**: deliberately not exposed (money
  actions stay in the app UI).
- **Frontend**: the Pricing & Billing UI still lives only in the
  prototype artifact; the real frontend migration is the next step.
- **Live VNPay Sandbox call**: no real Sandbox keys exist in this
  environment, so no request was ever sent to VNPay. The payment
  URL is built and signed exactly per spec (unit-tested against a
  fixed HMAC vector), and the IPN flow is tested with locally
  signed IPNs. Alan must supply `vnp_TmnCode` / `vnp_HashSecret`
  from https://sandbox.vnpayment.vn/devreg/ and configure the IPN
  URL in the Sandbox merchant portal before a live test.
