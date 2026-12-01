# Phase 5 Frontend Notes — Website Audit

Date: 2026-12-01. Scope: frontend only (`Frontend/`). Backend and Infra
were built by a separate agent; this document covers what the frontend
assumes and implements.

## API contract used

`API_CONTRACT_PHASE5.md` did not exist when this frontend was written,
so the calls follow the endpoints agreed with the Backend agent:

| Call | Endpoint |
| --- | --- |
| Start audit | `POST /api/v1/websites/{website_id}/audits` → 202 `{job_id, status: "queued"}` |
| List audits | `GET /api/v1/websites/{website_id}/audits?skip&limit` |
| Audit detail | `GET /api/v1/audits/{audit_id}` |
| Pages | `GET /api/v1/audits/{audit_id}/pages?skip&limit` |
| Findings | `GET /api/v1/audits/{audit_id}/findings?skip&limit` |
| Evidence | `GET /api/v1/audits/{audit_id}/evidence?skip&limit` |
| Evidence file | `GET /api/v1/audits/{audit_id}/evidence/{evidence_id}/file` (bytes) |
| Cancel | `POST /api/v1/audits/{audit_id}/cancel` |

Audit statuses: `queued`, `running`, `completed`, `partially_succeeded`,
`failed`, `cancelled` (first two are non-terminal). Start body:
`{start_url?, max_pages (default 20, max 100), max_depth (default 2, max 3)}`.

**Assumptions to re-check against the real backend** (types are
deliberately tolerant — optional fields render as "—" when absent):

- The start response carries the audit id as `job_id`; the code also
  accepts an `audit_id` field if the backend returns one.
- Detail counts are `pages_collected` / `pages_failed`; config is
  `config: {start_url, max_pages, max_depth, page_types?}`.
- Pages carry `url, title, http_status, load_time_ms, status
  (collected|failed|pending), error_reason`.
- Findings carry `check_code, message, severity?, page_url?,
  evidence_id?`.
- Evidence carries `type ("screenshot" | "html_snapshot"), selector?,
  excerpt?, filename?, page_url?`.
- If the backend names any of these differently, update
  `src/types/index.ts` and the matching component — the API layer
  itself needs no changes.

Pagination and auth follow Phase 4: `?skip&limit` lists,
`{"items", "total", "skip", "limit"}` responses, HttpOnly cookies
plus in-memory Bearer token, 401 → silent refresh → `/login`.

## Routes

- `/websites/$websiteId/audits` — `AuditListPage` (history + Start form).
- `/audits/$auditId` — `AuditDetailPage`.
- Both are protected (`requireAuth`, same as other app routes).
- Entry point: the website detail card on `/websites` gained a
  "Kiểm tra website / Website audits" button (`websites.goToAudits`).
  The top nav was **not** changed: it has no per-website section
  (Dashboard / Overview / Organizations / Websites), and no nav
  redesign was in scope.

## Components (`src/features/audits/`)

- `AuditListPage.tsx` — audit table (started, status badge, progress,
  pages collected/failed, duration), loading / empty / error states,
  20-per-page pagination. No polling here.
- `StartAuditForm.tsx` — inline card (same pattern as the Phase 2
  website create form; the UI kit has no modal component). Step 1:
  start URL (default = website URL, must stay on the website's
  domain), max pages (1–100), crawl depth (0–3), page-type
  checkboxes. Step 2: **scope confirmation** — domain, start URL,
  max pages, depth, page types — which the user must explicitly
  confirm before anything is submitted (human-in-the-loop).
  On success it navigates to the new audit's detail page.
  Phase 5 collects HTML pages only: the CSS / JS / Images / PDF
  checkboxes are shown **disabled with an explanatory note**, not
  silently available.
- `AuditDetailPage.tsx` — status badge + progress bar, counts,
  started/finished, duration, config summary, cancel button, and
  paginated Pages / Findings / Evidence cards.
  - Polling: `GET /audits/{id}` refetches every 2 s while status is
    `queued`/`running` and stops on any terminal status (same
    `refetchInterval` callback pattern as the Phase 4 import wizard).
  - Pages table: URL (external link), title, HTTP status, load time,
    collection status badge, error reason for failed pages.
  - Findings: check code (monospace), message, severity when present,
    linked page, anchor link to the matching evidence item.
  - Evidence: screenshot items render the image; HTML snapshot items
    offer "Open in a new tab" / "Download". Selector and excerpt are
    shown when present.
- `AuditStatusBadge.tsx` — badges for audit statuses and page
  collection statuses (light/dark aware, same pattern as
  `WebsiteStatusBadge`).
- `useCanManage.ts` — see "Permissions" below.

## Evidence files and auth

The file endpoint needs auth, and a plain `<img src>` would not send
cross-origin credentials, so files are fetched through the axios layer
(`fetchEvidenceFile`, `responseType: "blob"`) and shown via an object
URL (`EvidenceImage`; revoked on unmount). HTML snapshots are opened
or downloaded the same way. No direct links to the file endpoint are
rendered.

## Permissions

Neither the auth store nor the org store exposes the user's role for
the current organisation (`User` has no role field; roles live on org
memberships). `useCanManage` therefore derives it: `GET
/websites/{id}` → organisation id → `GET
/organizations/{org_id}/members` → match the signed-in user by id →
manage = role is not `Viewer`. The hook returns `null` while the role
is unknown (loading, lookup failed, or user not in the member list);
callers treat `null` as "show the action and let the API enforce it",
so a failed lookup never hides an action the user is allowed to do.
The backend remains the enforcer (Viewers get 403 on writes). The
Start form is replaced by a Viewer note when the role is positively
`Viewer`; the Cancel button is hidden the same way.

## i18n

New `audit` section in `src/locales/vi.json` and `en.json`: **108
keys each**, verified 1:1 by flattening both files and comparing key
sets (script in `/tmp/merge_audit_i18n.py`, parity check in
`/tmp/check_audit_keys.py`). Plus `websites.goToAudits` in both files.
Total keys: 479 vi / 479 en. All user-facing strings in the new
components go through `t()`; the only non-`t()` strings are the
language-neutral duration format (`45s`, `2m 05s`, `1h 05m` — see
`formatDurationMs`/`formatDurationBetween` in `src/lib/utils.ts`)
and the literal `"—"` placeholder. Existing `data.*` keys were reused
for pagination and the "View details" link.

One fix worth knowing: the first merge accidentally dropped the
`audit.pageTypes` label because the same key was defined twice in the
merge script (string label, then nested object). It is now split into
`audit.pageTypes` (label) and `audit.pageTypeOptions.{html,css,js,
images,pdf}`; the key-usage check script catches this class of error
(all 96 `audit.*`/`websites.*`/`data.*`/`common.*`/`validation.*` keys
used in the feature resolve in `vi.json`).

## Theme

All new components use the existing design tokens (`bg-card`,
`bg-muted`, `text-muted-foreground`, `border-border`, `bg-primary`,
etc.) and the existing `Button`/`Card`/`Input`/`Label`/`Field`/`Alert`
components. No hardcoded white/black backgrounds or text colours.
Badge colours follow the `WebsiteStatusBadge` pattern with explicit
`dark:` variants.

## Verification (2026-12-01, real folder)

- `npm run typecheck` — pass (`tsc --noEmit`).
- `npm run build` — pass (`tsc -b && vite build`, 710 kB JS bundle;
  the >500 kB chunk-size warning is pre-existing, no new dependency
  was added).
- `npm run lint` — **cannot run**: the repo has no ESLint config file
  (`eslint.config.*` missing), so ESLint 9 exits with "couldn't find
  an eslint.config file". Pre-existing, unrelated to Phase 5.
- `npm test` — the script is the Phase 1 placeholder (`echo "No
  frontend tests…" && exit 0`); no test runner is configured, so none
  was added, per the task.
- i18n parity: 479 keys vi = 479 keys en; 108 `audit.*` keys each.

## What is NOT implemented / not verified

- **No Dark Pattern findings UI** — that is Phase 6. The findings
  list shows only the raw crawl findings Phase 5 returns, and the
  findings card says so.
- **No Shadcn Admin migration** — still pending, as before.
- **No end-to-end verification against a live backend**: the Phase 5
  backend endpoints did not exist yet when this frontend was built
  (no audit code under `Backend/` at the time; `API_CONTRACT_PHASE5.md`
  was absent). `docker compose up`, login → start audit → polling →
  evidence rendering have **not** been exercised against a real
  server. Re-check the field-name assumptions above once the backend
  lands.
- **Overview page untouched**: it still lists `audits` under
  "not available" (`overview.notAvailable.audits`) because that list
  comes from the backend overview endpoint, which the Backend agent
  owns. Once the backend reports audits as available, that entry
  disappears on its own.
- No new dependencies were added (TanStack Query/Router, axios,
  react-hook-form, zod were already declared).

## Files created / changed

Created:

- `Frontend/src/features/audits/AuditListPage.tsx`
- `Frontend/src/features/audits/AuditDetailPage.tsx`
- `Frontend/src/features/audits/StartAuditForm.tsx`
- `Frontend/src/features/audits/AuditStatusBadge.tsx`
- `Frontend/src/features/audits/useCanManage.ts`
- `docs/phase5-frontend-notes.md` (this file)

Changed:

- `Frontend/src/types/index.ts` — Phase 5 audit types
  (`Audit`, `AuditStatus`, `AuditConfig`, `StartAuditRequest`,
  `StartAuditResponse`, `AuditPage`, `AuditFinding`, `AuditEvidence`,
  `TERMINAL_AUDIT_STATUSES`).
- `Frontend/src/lib/api.ts` — `startAudit`, `listAudits`, `getAudit`,
  `listAuditPages`, `listAuditFindings`, `listAuditEvidence`,
  `fetchEvidenceFile`, `cancelAudit`.
- `Frontend/src/lib/utils.ts` — `formatDurationMs`,
  `formatDurationBetween`.
- `Frontend/src/routes/router.tsx` — `/websites/$websiteId/audits`,
  `/audits/$auditId`.
- `Frontend/src/features/websites/WebsiteList.tsx` — "Audits" button
  in the website detail actions.
- `Frontend/src/locales/vi.json`, `en.json` — `audit` section
  (108 keys each) + `websites.goToAudits`.
