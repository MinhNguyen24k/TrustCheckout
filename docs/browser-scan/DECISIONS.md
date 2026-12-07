# Browser scan — "Quét trang đang mở" (batch #13, 2026-12-06)

## Why it exists

The server audit crawls with Playwright. That works on most
sites — Alan's own Profreehost site gave 20/20 pages — but big
platforms detect the automated browser and block it. Proven live
on 2026-12-06: an Etsy listing audit failed with "No page could
be collected" (robots.txt fetched 200 OK, then the page load
failed in ~1 s), and a Shopee audit collected only the homepage
with 0 findings. The detection engine was never the problem: the
same rules fire 10/10 on the offline test page. The bottleneck is
**collection**, not detection.

The browser scan moves collection into the user's own browser:
the user opens the page, the Chrome extension (or the in-app form)
takes the live rendered DOM and sends it to the same rule engine.
A real browser with the user's own session is not blocked by
anti-bot checks.

## How it differs from an audit crawl

| | Audit crawl | Browser scan |
|---|---|---|
| Collection | Playwright, server-side | User's browser / pasted HTML |
| Pages | up to 100, follows same-domain links | exactly 1 — the page being viewed |
| AuditJob created | yes | **no** |
| Monthly audit quota | consumed | **not consumed** |
| Screenshots / evidence files | yes | stored HTML + visible-tab PNG on extension scans (batch #20) |
| Detection rules | same 10 rules, same engine | same 10 rules, same engine |
| Findings + review flow | yes | yes, identical |
| Works on Etsy/Shopee | no (blocked) | yes (real browser) |

## Batch #20 — extension-first card + screenshot evidence (2026-12-06)

The in-app paste-HTML form was the slowest way to scan: copy the
page source, paste it, scan. The extension does the same in one
click, so the Audits page now leads with it:

- The "Quét trang đang mở" card is a compact extension-first
  card: what the extension does, the three install steps
  (`chrome://extensions` → Developer mode → Load unpacked →
  select the `BrowserExtension` folder), and that it reads the
  live page from the user's own browser (blocked and logged-in
  pages work).
- The paste-HTML form is still there, collapsed inside a
  `<details>` ("Quét bằng cách dán HTML"). It is the only path
  for machines without the extension, for saved `.html` files,
  and for the dark-pattern test page — so it was demoted, not
  deleted. The inline run summary + findings table still render
  after a scan from the collapsed form.

### Screenshot evidence

Every extension scan now also captures the visible tab as a PNG
and sends it with the scan (`screenshot` field, a
`data:image/png;base64,...` data URL):

- **Viewport only.** `chrome.tabs.captureVisibleTab` photographs
  the visible area of the tab — never the full scrollable page.
  The UI and the README say so; the feature never claims
  full-page capture.
- **No new permission.** The call needs `activeTab` or host
  permission; the manifest already declares `activeTab` plus
  `http/https` host permissions, and the call runs from the
  popup on the Scan click (a user gesture, so the grant is
  live). Verified against Chrome's own docs, not assumed.
- **Best-effort.** Capture is evidence, not the scan: a failed
  capture (restricted page, capture denied) or an oversize PNG
  leaves the scan running exactly as before, just without a
  thumbnail.
- **Storage, no migration.** The PNG is stored next to the
  submitted HTML at `browser-scans/<run-id>.png` — the path is
  derived from the run id by convention, exactly like
  `html_path`, so no new column exists and no migration was
  needed. Cap: 2 MB decoded (413 above, 422 for a non-PNG
  data URL or bad base64). A storage failure never fails the
  scan.
- **Serving.** `GET .../browser-scans/{run_id}/screenshot`
  (permission `finding.read`, org-scoped) serves the file inline
  as `image/png`, with the same traversal guard as the audit
  evidence endpoint (batch #8). A scan without a screenshot is
  a 404, not an error. The file is never served as HTML.
- **Where it shows.** The run and each finding carry
  `screenshot_url` (the API path; the caller prefixes its API
  origin). The finding detail dialog shows it as a thumbnail
  (click → full image in a new tab); the Audits page scan
  result shows it too. Paste-HTML findings have no screenshot
  — the dialog simply shows no thumbnail section.

The comparison table above now reads "Screenshots / evidence
files: yes — the visible-tab PNG (extension scans only)" for
the browser-scan column; the "no screenshots" limit bullet
below is superseded by this section.

## API

`POST /api/v1/organizations/{org_id}/websites/{website_id}/browser-scans`
(permission `detection.run` — Owner/Admin/Analyst; Viewer is
read-only and gets 403).

Body: `{url, html, title?}` — `url` must be http/https, `html`
is required, max 5 MB (413 above that; 422 for a bad URL).
Response (201): `{run, findings}` — the same shape as the manual
detection trigger, so the app and the extension share one
response contract.

The run has `source="browser"`, `audit_job_id=null`,
`pages_scanned=1`, `findings_created=N`, `rules_version` pinned,
and `html_path="browser-scans/<run-id>.html"`. Each finding has
`source="browser"`, `audit_job_id=null`, `audit_page_id=null`,
status `unreviewed`, and the usual rule/category/severity/
confidence/matched_text/selector fields.

## Data model (migration 0016)

`detection_runs.audit_job_id`, `findings.audit_job_id` and
`findings.audit_page_id` became nullable — a browser scan has
neither a job nor a collected page row. `detection_runs.source`
(`"audit"` / `"browser"`, default `"audit"` for all pre-existing
rows) marks the origin, and `detection_runs.html_path` records
where the submitted HTML is stored. No fake AuditJob row is ever
created: a fake job would pollute the monthly audit quota, which
counts AuditJob rows.

The findings list endpoint's website filter now joins through
`DetectionRun` (which always carries `website_id`) instead of
through `AuditJob` — the old join silently dropped browser
findings, whose `audit_job_id` is NULL.

## Where browser findings show up

- **Findings page**: all findings, org-wide, with a visible
  "Trình duyệt / Browser" badge (vs "Kiểm toán / Audit").
- **Human review**: identical flow — a browser finding can be
  confirmed / dismissed / marked false positive, and reviewed
  findings are never re-created or superseded.
- **Risk (TRS)**: browser findings feed the website's risk
  inputs the same way audit findings do, because they are real
  findings on a real page of that website (severity/confidence
  counted, one scanned page). This is deliberate, not a leak.
- **Audit reports**: unchanged — a report is scoped to one audit
  job, and browser scans belong to no job, so they never appear
  in an audit report.
- **Overview / chat assistant counts**: org-wide finding counts
  include browser findings (they are real findings).

## Security notes

- **User-supplied HTML is never executed or rendered.** It is
  stored as a file under `storage/uploads/browser-scans/` and is
  never served back by any endpoint; the UI shows only
  `matched_text` / `selector` as plain text (React escapes it).
  The 5 MB cap and the http/https-only URL rule are enforced
  server-side.
- **The extension never logs or stores the token.** The access
  JWT is read from the HttpOnly `tc_access` cookie via the
  `cookies` API, kept in the popup's memory only, and sent as a
  Bearer header. The login form posts to `/auth/login` with
  credentials included so the cookie lands on the API origin.
- **No `chrome-extension://` origin in backend CORS.** Fetches
  from an extension page to a host in `host_permissions` are
  CORS-exempt, so the backend needs no change for the extension.
- **The extension only sends the current tab's HTML when the
  user clicks "Scan this page".** Nothing is sent on page load
  or in the background, and no other tab is read.
- **Auth is unchanged.** `get_current_user` already accepted
  `Authorization: Bearer` alongside the cookie (used by MCP);
  the extension relies on that — no auth code was touched.

## Limits (stated honestly, not hidden)

- One page at a time; no deep crawl, no link following.
- The user must be able to open the page themselves.
- Evidence per scan is the stored HTML plus — for extension
  scans only (batch #20) — the visible-tab screenshot. A
  paste-HTML scan has no screenshot; a failed capture leaves
  the scan without one. Neither is a full-page capture.
- A site that shows the user a captcha page will be scanned as
  the captcha page: the findings (or lack of them) describe what
  was actually submitted, nothing more.
- Anti-bot blocking is an arms race: a real browser is not
  blocked today, but no approach guarantees it forever.

## Files

- Backend: `app/api/v1/findings.py` (endpoint),
  `app/services/detection_service.py` (`run_browser_scan`),
  `app/schemas/findings.py` (`BrowserScanCreate`),
  `app/models/findings.py` (nullable ids, `source`, `html_path`),
  `alembic/versions/0016_browser_scan.py`,
  `app/services/activity_log_service.py` (`browser_scan.created`).
- Frontend: `src/pages/audits.tsx` (scan card),
  `src/pages/findings.tsx` (source badge),
  `src/lib/api.ts` (`auditApi.browserScan`),
  `src/lib/types.ts` (`BrowserScanResult`, `source`).
- Extension: `BrowserExtension/` (manifest, popup, content
  script, icons, README).
- Tests: `Backend/tests/test_browser_scans.py` (8 tests) +
  `Backend/tests/fixtures/dark_pattern_test_page.html`.

## Batch #23 — per-scan report (backend, 2026-12-07)

- **The gap:** a browser scan produced no report — only a
  DetectionRun (`source="browser"`) + findings + screenshot — while
  an audit had `GET /audits/{id}/report`. With server audit
  creation gone from the UI, the extension is the primary scan path,
  so one scan needs a readable report of its own.
- **Read one scan:** `GET /organizations/{org}/websites/{website}
/browser-scans/{run_id}` (permission `finding.read`, so Viewers
  may read it). Returns `{run, url, findings, total_findings,
  by_category, by_severity, by_status}`; `run` is the standard
  DetectionRun shape — `pages_scanned` is always 1 (one scan =
  one page), `findings_created` the count, `html_path` the stored
  submitted HTML (`browser-scans/<run-id>.html`, for
  reproducibility), `screenshot_url` the visible-tab PNG when the
  scan carried one, `started_at` / `finished_at` the time. `url`
  is the scanned page URL, `null` only when the scan found nothing
  (the run itself stores no URL). An audit run's id, or a run from
  another website or org, is a 404.
- **Report scoped to one scan:** `POST /reports` with
  `report_type="dark_pattern_findings"` and `detection_run_id`
  generates a normal stored Report whose findings section holds
  ONLY that run's findings (counts from the run's real findings,
  nothing invented); `scope.detection_run_id` records the run and
  the website is derived from it when `website_id` is not given.
  Any other report type with `detection_run_id` is a 422, an audit
  run's id is a 422, and another org's run is a 404. No new column:
  the run id lives in the report's stored `scope` JSON, like
  `audit_job_id`. (The quota for these scans — Free 5/month — is
  documented in `docs/billing/DECISIONS.md`.)
- **Bug fixed on the way:** website-wide findings reports already
  included browser findings, but their rows rendered
  `audit_job_id` as the string `"None"` (`str(None)`); it is now a
  real null.
- Tests: `tests/test_browser_scan_report.py` (10 tests: single-scan
  read incl. the 10-finding grouping, 404s, auth + Viewer read,
  per-scan report isolation from a second scan on the same website,
  website derived from the run, 422s, cross-org 404, website-wide
  report including browser findings with null `audit_job_id`).
