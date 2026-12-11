# Admin panel — Decisions (merged into the app, RBAC)

> **2026-12-03 decision (Alan): the admin panel is merged into the
> same app, NOT a separate admin app.** The platform superadmin is a
> separate concept from the per-organization roles
> (Owner/Admin/Analyst/Viewer). Backend enforces 403 for non-admins
> on every admin endpoint; the frontend hiding the `/admin` section
> is cosmetic only.

## 1. Two different kinds of "admin"

| | Per-org role | Platform superadmin |
|---|---|---|
| Scope | One organization | The whole platform |
| Values | Owner / Admin / Analyst / Viewer (`Role`) | `users.is_platform_admin` (boolean) |
| Grants | Joining an org (`organization_members`) | The `promote_admin.py` CLI script, the admin API (`PATCH /admin/users/{id}/platform-admin`, by an existing superadmin) or the `PLATFORM_ADMIN_EMAILS` env var on startup (see §2) |
| Sees | That org's data | All users, orgs, subscriptions, orders |
| An org Owner/Admin is a platform admin? | — | **No** — an org Owner gets 403 on `/admin/*` |

## 2. Bootstrap: the first admin

There is no default admin account and no hardcoded email anywhere
in the code. Three ways to grant the flag:

1. **CLI (local):** promote an existing verified, active user from
   `Backend/` (so the `.env` there is read):

   ```bash
   python scripts/promote_admin.py user@example.com
   ```

   Exit codes: `0` promoted (or already an admin), `1` no such user,
   `2` user has not verified their email or is inactive.
2. **API:** an existing superadmin grants it from the Users tab
   (`PATCH /api/v1/admin/users/{id}/platform-admin`). Guards in §9
   apply (not your own flag, not the last admin).
3. **Env var (deploy bootstrap):** `PLATFORM_ADMIN_EMAILS` —
   comma-separated emails of already-verified users. On app
   startup the app promotes the listed users (verified + active
   only; unknown, unverified or inactive emails are skipped
   silently). This exists because the CLI needs a server shell,
   which PaaS deploys (Render free) do not reliably offer. Set it
   in the Render dashboard (or `.env` locally); the startup step
   never fails startup — any database error is logged and the API
   still comes up.

The flag is read from the database on every request
(`get_current_user`), so no re-login is needed after promoting.

## 3. Endpoints (`/api/v1/admin`, all require platform admin)

| Endpoint | What it returns |
|---|---|
| `GET /admin/overview` | Real counts only: users, verified users, platform admins, orgs, websites, active subscriptions by plan, payment orders by status, audit jobs, findings |
| `GET /admin/users` (+ `/{user_id}`) | Paginated users; detail adds the user's orgs with role, plan and subscription status |
| `POST /admin/users` | Create a user directly (name + email + password, 201). Created verified + active, belonging to no org yet — the user creates their org at first login. Duplicate email → 409 |
| `PATCH /admin/users/{user_id}` | Edit name and/or email. Changing the email resets email verification (the new address was never verified) |
| `DELETE /admin/users/{user_id}` | Delete a user (200 with the deleted id + email). Guards in §9 |
| `PATCH /admin/users/{user_id}/lock` | Lock (`is_active=false`) or unlock an account. A locked account cannot log in and its refresh tokens stop working |
| `PATCH /admin/users/{user_id}/platform-admin` | Grant or revoke the platform superadmin flag. Guards in §9 |
| `GET /admin/organizations` (+ `/{org_id}`) | Paginated orgs; detail adds members, websites and usage vs plan limits (via `billing_service.get_entitlements`) |
| `GET /admin/subscriptions` | Filters: `plan_code`, `status` |
| `GET /admin/payment-orders` | Filters: `plan_code`, `status`, `provider` (always `sepay`) |
| `GET /admin/plans` | All plans, hidden ones included (with `is_hidden`), plus the database `id` the edit form needs |
| `POST /admin/plans` | Create a plan (batch #23, §11). Code must be unique (409); admin-created plans are not sample plans |
| `POST /admin/plans/{plan_id}/hide` | Hide a plan (batch 26.68, §11): leaves every customer-facing plan list, cannot be bought/assigned again; existing subscriptions keep working. Free cannot be hidden (409) |
| `POST /admin/plans/{plan_id}/unhide` | Unhide a plan (batch 26.68, §11): it is for sale and assignable again |
| `PATCH /admin/plans/{plan_id}` | Update name / price (monthly AND yearly) / limits / description / features; prices and limits are never negative (422 otherwise). An explicit null sets a nullable limit (audits, organizations, browser scans) to unlimited (batch #23, §11) |
| `DELETE /admin/plans/{plan_id}` | Delete a plan (batch #23, §11). Refused (409) for a seeded plan and for a plan with any subscription or payment order |
| `POST /admin/organizations/{org_id}/subscriptions` | Assign a plan to an org without payment (batch #23, §11). The new subscription becomes the single Active one |
| `PATCH /admin/subscriptions/{subscription_id}` | Edit a customer's subscription in place: plan / billing period / end date (batch #23, §11). Only an Active subscription (409 otherwise) |
| `DELETE /admin/subscriptions/{subscription_id}` | Cancel a customer's subscription immediately (batch #23, §11). The row is kept; only Active can be cancelled (409 otherwise) |
| `GET /admin/users/{user_id}/customer-detail` | Read-only customer detail (batch #23, §11): the user, their orgs, and per org what the customer did and the results |
| `GET /admin/health` | Overall/API/database/Redis status, Alembic head, checked_at (batch 26.73; no product counts) |
| `GET /admin/activity` | Append-only admin action log (who did what, when); filter by `action` |

All responses use the existing error envelope (`{"error": {...}}`).
Unauthenticated → 401, non-admin → 403, unknown id → 404, guard
violations → 409 (see §9).

## 4. Plan updates do not touch subscriptions

`PATCH /admin/plans/{id}` changes only the plan row. No
subscription row is touched: existing subscriptions keep their
status and period (`start_at` / `end_at`). The plan row is the
live definition — new purchases use the new price/limits, and a
subscription's displayed plan reflects the current definition
because it references the same row. The change is written to the
admin action log (`admin.plan_updated`, with the changed fields).

Creating a plan (`POST /admin/plans`, batch #23, §11) does not
touch subscriptions either. The plan code is the stable
identifier and can never change; admin-created plans are not
sample plans (`is_sample=False`).

**Explicit nulls (batch #23):** a PATCH that sends `null` for a
nullable limit (`max_audits_per_month`, `max_organizations`,
`max_browser_scans_per_month`) sets that limit to unlimited.
Before batch #23 nulls were ignored entirely, so a blank "max
audits" field in the admin form silently kept the old limit even
though the label said "blank = unlimited". Nulls for
non-nullable fields (name, prices, `max_websites`, description)
are still ignored, and `features: null` means "not provided".

## 5. Admin action log

`admin_action_log` is a separate, append-only table from the
per-org `activity_log`: admin actions are platform-level and may
have no organization at all (e.g. editing a plan), so
`organization_id` is nullable here. Only mutating admin actions
are logged (today: plan updates, user created/updated/deleted,
user locked/unlocked, platform admin granted/revoked). Reads are
not logged.

## 6. Frontend (`/app/admin`)

- The nav entry ("Quản trị" / "Admin") renders only when
  `GET /auth/me` reports `is_platform_admin: true` — the flag
  comes from the existing auth call, no second auth call.
- Six sections: Overview, Users, Organizations, Plans &
  payments, Plans (edit form), Health & log. All data is real;
  empty states are honest ("Chưa có…" / "No … yet").
- Users tab: add-user form (name + email + password; the account
  is created verified + active, no org yet), per-row actions —
  lock/unlock, grant/revoke platform admin, delete (with
  `window.confirm`), and an edit form (name/email) in the user
  detail card. The actor's own row has its actions disabled (the
  backend would 409 anyway); the own row is marked with a "Bạn" /
  "You" badge.
- Plans tab: the table shows monthly and yearly prices; the edit
  form edits both (yearly = stored `price_yearly_vnd`, validated
  ≥ 0 like the monthly price). Batch #23: the table also shows the
  browser-scan quota, the edit form edits every limit (websites,
  audits/month, organizations, browser scans/month), the name and
  the features list (one per line); an Add-plan form creates a
  plan (code, name, prices, all limits, description, features);
  a Delete button removes a plan, disabled for seeded plans (the
  backend would 409 anyway).
- Billing tab (batch #23): the subscriptions table shows the
  billing period and per-row Edit / Cancel actions (only for
  Active subscriptions); the edit panel changes the plan and/or
  the end date.
- Organizations tab (batch #23): the org detail shows the current
  subscription (plan, status, period, end date) with Cancel, and
  an Assign-plan form (plan + period, no payment) that replaces
  the active subscription.
- Users tab (batch #23): the user detail shows the plan and
  subscription of each org, and a "Chi tiết khách hàng /
  Customer detail" panel with per-org activity and results —
  websites, audits (count + latest), findings (counts by
  category/severity/status + latest), journey sessions,
  process-mining traces, latest TRS, recommendations and reports.
- VI/EN copy follows the existing i18n pattern; light/dark works
  through the existing theme tokens.

## 7. Deliberately NOT built

- **No user impersonation** ("log in as this user") — a superadmin
  never acts with another user's identity.
- **No editing payment orders** — orders are the financial record;
  they are read-only (the SePay webhook is the only thing that
  changes an order's status). The superadmin manages billing
  through plan prices (monthly + yearly) and the subscription
  views. (Subscriptions themselves became admin-editable in batch
  #23, §11 — assign / edit / cancel — but orders stay read-only.)
- **No in-app server configuration** — server config stays in
  environment variables (e.g. Render dashboard); the panel only
  shows system health read-only.

## 8. Verification (2026-12-03, updated 2026-12-05)

- Backend pytest: 26 original tests in `tests/test_admin.py` —
  permission tests for every endpoint in both directions
  (unauthenticated → 401, normal user and org Owner/Admin →
  403, superadmin → 200), plan-update validation (422/404),
  subscription untouched by plan edits, admin action log entry,
  and the promote script (unverified → exit 2, unknown → exit 1,
  promote + idempotent re-run) — plus 20 new tests in the
  2026-12-05 batch (user create/update/delete/lock/grant-revoke
  happy paths, every guard above, yearly price PATCH, and the
  `PLATFORM_ADMIN_EMAILS` bootstrap).
- Migration `0014_platform_admin` (head): upgrade + downgrade
  verified on a fresh SQLite database.
- Live smoke against real uvicorn: CLI promote → `/auth/me`
  flag → admin 200 / user 403 on all 8 endpoints → plan PATCH
  200 + activity entry.
- Frontend: `tsc -b` + `npm run build` pass, oxlint 13 warnings /
  0 errors (baseline unchanged).

## 9. User-management guards (2026-12-05, two-tier RBAC)

Alan's decision (2026-12-05): TWO tiers only — Super admin +
Customer, no middle Admin tier. The superadmin powers built in
this batch:

| Guard | Behaviour |
|---|---|
| Cannot delete yourself | `DELETE /admin/users/{own_id}` → 409 |
| Cannot lock yourself | `PATCH …/lock {"is_active": false}` on your own account → 409 (another admin can lock you) |
| Cannot change your own flag | `PATCH …/platform-admin` on your own account → 409 |
| Last platform admin | Deleting the last platform admin, or revoking their flag → 409 |
| Sole Owner | Deleting a user who is the sole Owner of an organization → 409 naming the org (add another Owner first) |

The last-admin checks are defense in depth: at the API level the
self-guards fire first, because the only remaining admin is the
actor — they guard direct service calls and future callers. They
are tested at the service level in `tests/test_admin.py`.

Deleting a user removes their org memberships and sessions (ORM
cascades) and the database cascades email verifications; audit
jobs, findings, orders and the action log keep their rows with
the user reference set to NULL (`ondelete="SET NULL"`), so
history is preserved.

Changing a user's email resets `email_verified_at` — the new
address was never verified, so the user must verify it before
signing in again.

No migration in this batch: all of it uses columns that already
exist (`users.is_active`, `users.is_platform_admin`,
`plans.price_yearly_vnd`).

## 10. Organization delete + creator (2026-12-06, batch #14)

Alan hit a deadlock live: deleting a user answered 409 "sole Owner
of abc", and the org itself could not be deleted at all — there
was no org-delete endpoint. Both are built now.

### Delete

`DELETE /api/v1/admin/organizations/{org_id}` (platform admin
only, logged to `admin_action_log` as `admin.organization_deleted`).
It deletes the org and all of its data — members, websites, audits
(+ pages + evidence DB rows), detection runs, findings, datasets,
import jobs, events, risk assessments, recommendations (+ history),
reports, activity log, settings, subscriptions and payment orders
— deleted explicitly, children first, in `admin_service.delete_organization`.
Explicit deletes (not DB cascades) because SQLite does not enforce
FK cascades in this app (no `PRAGMA foreign_keys=ON`), so the ORM
delete of the org row alone would orphan rows on SQLite; Postgres
would cascade, but explicit deletes behave identically on both.
EmailLog rows are left alone (delivery history, no FK) and the
admin action log keeps the record of the delete. Evidence files on
disk under `storage/uploads` are left in place — they are not
served, and the DB rows pointing at them are gone.

**Guard (409):** the delete is refused when the org has a paid
payment order (`status = paid`) or an active paid subscription
(`status = active` and `plan.code != "free"`) — billing history
must be preserved. Pending/failed orders and expired/cancelled
subscriptions do not block. This unblocks the deadlock: after the
org is deleted, its former sole-owner user can be deleted too
(tested as that exact sequence in `tests/test_admin.py`).

### Creator

`organizations.created_by_id` (migration `0017_org_created_by`,
nullable FK to `users.id`, `ON DELETE SET NULL`), set at org
creation and backfilled from the earliest OWNER membership of each
org (orgs with no owner membership keep NULL and display "—").
The admin Organizations list and org detail show "Người tạo /
Created by" (name + email). The frontend delete button is a row
action with a `window.confirm` naming the org and warning that
everything inside it is deleted.

### Billing empty states (not a bug)

The subscriptions list only contains `Subscription` rows, which
are created on purchase — Free is implicit, never materialised —
so in a DB with no purchases both billing tables are legitimately
empty. The copy now says so (VI/EN), and the subscriptions section
shows a real count from the overview response,
`organizations_on_free` — the number of orgs with no Subscription
row at all. No billing logic changed; no Free subscriptions were
materialised.

## 11. Plans CRUD + subscription management + customer detail (2026-12-07, batch #23, tasks 4–5)

### Plans CRUD

- `POST /api/v1/admin/plans` creates a plan (code, name, prices
  monthly/yearly, all limits including `max_browser_scans_per_month`,
  description, features). The code must be unique (409) and matches
  `^[a-z0-9][a-z0-9_-]*$` (422 otherwise); prices and limits are
  never negative (422). Admin-created plans are not sample plans
  (`is_sample=False`) — their prices/limits are set by the admin.
- `DELETE /api/v1/admin/plans/{id}` deletes a plan. **The delete
  rule (409):** a seeded plan (`is_sample=True` — Free / Starter /
  Growth / Enterprise) can never be deleted, because
  `ensure_plans_seeded` would recreate it on the next billing call
  and Free is the implicit default for orgs with no subscription;
  and any plan referenced by a Subscription row or a PaymentOrder
  row of *any* status cannot be deleted — billing history must be
  preserved, and the foreign keys are `ondelete="RESTRICT"`. Only
  an admin-created plan nobody ever bought can be deleted.
- `POST /api/v1/admin/plans/{id}/hide` / `.../unhide` hide or
  unhide a plan (batch 26.68). A hidden plan disappears from the
  public pricing page, the in-app plans page, the public and
  authenticated plan APIs and the public chatbot's pricing
  answer, and can no longer be bought (422) or assigned to a new
  subscription (422, including create-organization-with-plan and
  moving an active subscription onto it). Existing subscriptions
  on the plan keep working until they end or are cancelled, and
  payment orders / subscriptions keep referencing the plan row,
  so billing history is preserved. The Free plan cannot be
  hidden (409 — it is the implicit default). Hiding is the only
  way to retire a plan that has subscriptions or orders (e.g.
  the live 2,000 VND "Siêu Khuyến Mãi" test plan): the delete
  guard above still refuses it. Both actions are written to the
  admin action log (`admin.plan_hidden` / `admin.plan_unhidden`);
  a request that changes nothing writes no duplicate entry. The
  admin plans list still shows hidden plans (with a "Đã ẩn" /
  "Hidden" label); hiding a featured plan keeps its badge, so
  unhiding restores it.
- `PATCH /admin/plans/{id}` now also edits the name, the features
  list and `max_browser_scans_per_month` (see §4 for the explicit
  null rule). Quota enforcement itself did not change.
- `billing_service.list_plans` now returns the four seeded plans
  first (in `PLANS` order) and then admin-created plans oldest
  first — before this batch it returned only the seeded codes, so
  an admin-created plan would have been invisible in the admin
  list and unbuyable in the customer plans list.

### Subscription management (no payment)

- `POST /api/v1/admin/organizations/{org_id}/subscriptions`
  assigns a plan: a new Active subscription is created (1 month
  for monthly, 12 months for yearly, or the given `end_at`) and
  an existing Active subscription is superseded — the same rule
  as a paid plan change. The Free plan cannot be assigned (422):
  it is the implicit default, so an org goes back to Free by
  cancelling its paid subscription. `end_at` must be in the future
  (422 otherwise).
- `PATCH /api/v1/admin/subscriptions/{id}` edits a subscription
  in place: plan and/or billing period and/or end date. An admin
  override, not a purchase — no payment, no order. Only an Active
  subscription can be edited (409 otherwise); an unknown plan code
  is 404.
- `DELETE /api/v1/admin/subscriptions/{id}` cancels immediately:
  the status becomes `cancelled` and the org falls back to the
  implicit Free plan. The row is kept — billing history is never
  hard-deleted by an admin click. Only an Active subscription can
  be cancelled (409 otherwise).
- Every assign / edit / cancel is written to the admin action log
  (`admin.subscription_assigned` / `admin.subscription_updated` /
  `admin.subscription_cancelled`) AND to the org's own activity
  log (`subscription.changed`, with `source: admin_assigned` /
  `admin_updated` / `admin_cancelled`), so the customer sees the
  change in their activity feed. All three endpoints are platform
  admin only (401/403 like the rest of `/admin`); the existing
  self-delete / last-admin guards are unaffected (they guard user
  management, not subscriptions).
- The user detail and the organizations list/detail now also
  expose `subscription_id` and `subscription_billing_period` per
  org, so the frontend can link a row to its edit/cancel controls.

### Customer detail (read-only)

`GET /api/v1/admin/users/{user_id}/customer-detail` returns the
user (as in `get_user_detail`) plus, per organization, an
`activity` block: websites (count + list), audits (count + latest
5), findings (total, counts by category/severity/status, latest
5 with their real source — audit or browser), journey sessions
(count), process-mining traces (count), risk assessments (count),
latest TRS (or null when there is none), recommendations (count +
latest 5 by BPS) and reports (count + latest 5, content excluded).
It reuses the per-module count/list helpers
(`audit_service`, `detection_service`, `journey_service`,
`process_mining_service`, `risk_service`,
`recommendation_service`, `report_service`) and writes nothing.
The frontend shows it in the Users tab as a per-org panel
("Chi tiết khách hàng / Customer detail"), loaded on demand.

### Verification (2026-12-07)

- Backend pytest: 27 new tests in `tests/test_admin_plans.py`
  (permission gates for all 6 new endpoints in both directions,
  plan create validation + duplicate code, delete of an unused
  custom plan, seeded-plan and in-use refusals, browser-scan PATCH
  + explicit-null limits, assign happy path + replace-active +
  validation, edit + cancel happy paths + 409s, customer detail
  with real data and for a user without orgs, subscription fields
  on the user/org endpoints) — 80 passed together with the
  existing `tests/test_admin.py`, and the full backend suite was
  re-run for the `list_plans` change.
- Frontend: `tsc -b` + `npm run build` pass, oxlint 0 warnings /
  0 errors on the touched files.
- No migration in this batch: everything uses columns that already
  exist (the browser-scan column came from migration 0020, a
  parallel batch). No backend audit/verification API was touched —
  the UI-only removal of audit creation / website verification is
  a separate batch #23 item.


## Batch 26.73 (2026-12-11) — Overview scans, honest health

- Overview no longer shows an "Audit jobs" card: the full-audit UI
  is hidden (26.72), so it sat at 0 beside real findings. The card
  is now completed dark-pattern scans — `DetectionRun` rows with
  status `completed`, every source (browser, tracking, audit).
  `audit_jobs` stays in the overview API for compatibility; the
  audit backend, tables and old rows are untouched.
- Health is operations only: overall status, API, database,
  Redis/audit queue, Alembic head, `checked_at`. The duplicate
  users/organizations/websites/audit-jobs counts line is removed
  from both the API and the UI.
- Redis semantics: Redis is only the RQ queue for the full
  Playwright audit worker. Blank/absent `REDIS_URL` = worker not
  enabled (`disabled`, never degrades the service — the Render
  demo shape); configured and answering = `ok`; configured but
  unreachable = `down` and overall `degraded`. One shared rule
  (`health.overall_status`) serves `/api/v1/health` and admin
  health. Docker Compose still sets `redis://redis:6379/0`; audit
  dispatch falls back inline on blank; the queue worker exits with
  a clear message if started without a URL (`--job-id` still runs
  one job directly). No new env flag: Alan adds nothing on Render
  unless a localhost `REDIS_URL` was set explicitly, which must be
  removed/blanked.
- UI statuses are localized VI/EN (no raw `degraded`/`ok`/`down`/
  `disabled` in Vietnamese); a raw connection error appears only
  as a small secondary line when a configured dependency is down.
- No migration.
