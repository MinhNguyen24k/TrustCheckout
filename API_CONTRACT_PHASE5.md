# API Contract — Phase 5: Website Audit

Base: `/api/v1`. Auth: HttpOnly cookies (`tc_access`) or
`Authorization: Bearer <access_token>`, as in Phase 2. Error
format: `{"error": {"code", "message"}}` (see Phase 2 contract).
Pagination: `?skip=0&limit=20` (max 100); list responses are
`{"items": [...], "total": N, "skip": 0, "limit": 20}`.

Tenant isolation (as in Phases 2–4): the caller must be a member
of the website's/audit's organisation, else **404** (a foreign
tenant's object is indistinguishable from a missing one).
Inside the org, starting/cancelling an audit needs
`audits:manage` (Owner, Admin, Analyst); **Viewer is read-only**
(writes → 403). Reads need `audits:read` (all four roles).
Unauthenticated callers get 401.

## Lifecycle

```
POST /websites/{id}/audits ──> queued ──> running ──> completed
                                              │         │
                                              │         ├─ some pages failed ──> partially_succeeded
                                              │         └─ start page failed / fatal error ──> failed
                                              └─ cancel (queued/running only) ──> cancelled
```

Audit job statuses: `queued`, `running`, `completed`,
`partially_succeeded`, `failed`, `cancelled`. Audit runs are
**immutable** once terminal (`completed` /
`partially_succeeded` / `failed` / `cancelled`): there is no
update endpoint, and cancelling a terminal audit returns 409.
`cancelled` is also terminal — a worker that picks up a
cancelled job leaves it cancelled.

## Start rules and caps

- The website must be **verified**, else **409** `conflict`
  (`"Website must be verified before an audit can start
  (current status: '…')"`).
- `start_url` defaults to the website's URL. It must be a valid
  http(s) URL **on the verified website's domain** (same-origin),
  else 400 `validation_error`. Audits never scan arbitrary URLs.
- Caps: `max_pages` default 20, max **100**; `max_depth`
  default 2, max **3**; `per_page_timeout_seconds` default 30,
  max 120. Exceeding a cap (or a non-positive value) → 400
  `validation_error` with a clear message.
- `allowed_page_types` is an optional list of page types
  (e.g. `["html"]`); an empty/absent list means no restriction.
  The chosen config is frozen on the job as a snapshot, so later
  default changes cannot change an already-started run.

## Crawl and collection (what the worker does)

- Same-origin BFS from `start_url`, deduplicated by normalised
  URL, bounded by `max_pages` / `max_depth`.
- `robots.txt` is fetched first (SSRF-guarded) and its
  `Disallow` rules for `User-agent: *` are honoured;
  `robots_respected` on the job records whether robots.txt was
  consulted (a 404 — "no restrictions" — counts as respected).
- Every URL is validated with the SSRF guard before fetching
  (http/https only, ports 80/443, no private/loopback/link-local/
  metadata targets, DNS-resolved); the final URL after redirects
  must still be on the website's domain.
- Playwright (headless Chromium) loads each page and collects:
  URL, title, rendered DOM (HTML snapshot, capped at 2 MB),
  meta description presence, form/button counts, console-error
  and failed-request summaries, a PNG screenshot, and the
  internal links found on the page. Forms are never submitted,
  orders are never placed, auth is never bypassed.
- Evidence files live in local storage at
  `audits/<audit_id>/<page_id>/screenshot.png` and
  `.../snapshot.html`; the database stores only the relative
  `stored_path`.

## Findings (objective checks only)

Phase 5 findings are plain observations — **no scores, no
severity numbers, no dark-pattern detection, no trust score**.
Check codes:

| Code | Meaning |
|---|---|
| `missing_title` | Page has no `<title>` (or it is empty) |
| `missing_meta_description` | Page has no meta description |
| `http_error` | Page returned HTTP status ≥ 400 |
| `broken_link` | An internal link (from a collected page) whose target failed during the crawl; the finding lives on the page that contains the link |

Each finding links `page_id` and, where the page has a
screenshot, `evidence_id`.

## Job end states

- `completed` — every collected page succeeded.
- `partially_succeeded` — at least one page failed, but the run
  itself finished (e.g. a page returned 404).
- `failed` — the start page failed, the collector was
  unavailable (e.g. Playwright not installed), or a fatal error
  occurred; `error_message` explains why.
- `cancelled` — cancelled from `queued`/`running`.

## Endpoints

### `POST /websites/{website_id}/audits` → 202

Body (all optional):

```json
{
  "start_url": "https://shop.example.com/",
  "max_pages": 20,
  "max_depth": 2,
  "allowed_page_types": ["html"],
  "per_page_timeout_seconds": 30
}
```

Response:

```json
{ "job_id": "…", "status": "queued" }
```

The job is enqueued on RQ (queue `audits`). If Redis is
unreachable, the worker runs synchronously in-process instead
(same code path; see the Phase 5 decision record) — the
endpoint still returns 202. Poll `GET /audits/{job_id}` for
completion.

### `GET /websites/{website_id}/audits?skip&limit`

List audits for a website, newest first. Items are
`AuditJobOut` (below, without the computed counts in lists).

### `GET /audits/{audit_id}`

Job detail:

```json
{
  "id": "…", "organization_id": "…", "website_id": "…",
  "created_by": "…",
  "status": "completed", "progress": 100,
  "config": {
    "start_url": "https://shop.example.com",
    "max_pages": 20, "max_depth": 2,
    "allowed_page_types": ["html"],
    "per_page_timeout_seconds": 30
  },
  "started_at": "…", "finished_at": "…",
  "error_message": null,
  "pages_collected": 3, "pages_failed": 0,
  "robots_respected": true,
  "created_at": "…", "updated_at": "…",
  "pages_total": 3, "findings_count": 2, "evidence_count": 6
}
```

`pages_total` / `findings_count` / `evidence_count` are computed
at read time. `config` is the frozen start snapshot.

### `GET /audits/{audit_id}/pages?skip&limit`

Paginated collected/attempted pages:

```json
{
  "items": [
    { "id": "…", "audit_id": "…", "website_id": "…",
      "url": "https://shop.example.com/products",
      "title": null, "status_code": 200, "status": "collected",
      "error": null, "load_ms": 120,
      "has_meta_description": false,
      "forms_count": 1, "buttons_count": 3,
      "collected_at": "…" }
  ],
  "total": 3, "skip": 0, "limit": 20
}
```

Page statuses: `pending`, `collected`, `failed`.

### `GET /audits/{audit_id}/findings?skip&limit`

```json
{
  "items": [
    { "id": "…", "audit_id": "…", "page_id": "…",
      "check_code": "missing_meta_description",
      "message": "Page has no meta description",
      "evidence_id": "…", "created_at": "…" }
  ],
  "total": 2, "skip": 0, "limit": 20
}
```

### `GET /audits/{audit_id}/evidence?skip&limit`

```json
{
  "items": [
    { "id": "…", "audit_id": "…", "page_id": "…",
      "finding_id": null, "kind": "screenshot",
      "stored_path": "audits/<audit_id>/<page_id>/screenshot.png",
      "selector": null, "excerpt_text": null,
      "captured_at": "…" }
  ],
  "total": 6, "skip": 0, "limit": 20
}
```

Evidence kinds: `screenshot`, `html_snapshot`, `text_excerpt`
(Phase 5 produces the first two).

### `GET /audits/{audit_id}/evidence/{evidence_id}/file`

Serves the stored bytes (auth + tenant check apply; a missing
stored file is 404). Content types: `image/png` for screenshots,
`text/html` for HTML snapshots.

### `POST /audits/{audit_id}/cancel` → 200

Only from `queued`/`running`, else 409 `conflict`. Returns the
`AuditJobOut` with status `cancelled` and `finished_at` set.

## What the API does NOT return

No scores, severity, trust score, dark-pattern findings, journey,
funnel, process-mining, risk or billing data — those modules do
not exist yet (Phases 6–10). The overview `not_available` list
no longer contains `audits` (Phase 5 makes audits real); it is
now `["dark_patterns", "journeys", "billing"]`. Overview does
NOT include audit counts (that is Phase 7 work).

## Notes for the frontend agent

- The audit flow is: `POST /websites/{id}/audits` → read
  `job_id` from the 202 response → poll
  `GET /audits/{job_id}` until `completed` /
  `partially_succeeded` / `failed` / `cancelled`, showing
  `progress` (0 → 100). The 202 response is NOT the final state.
- `POST` returns 202 even when Redis is down (sync fallback);
  the job still reaches a terminal state shortly after.
- Render findings as a plain list grouped by page; do not invent
  a score or severity from them. `missing_title` /
  `missing_meta_description` / `http_error` / `broken_link` are
  the only check codes in Phase 5.
- Evidence files are fetched via the `/file` endpoint (same auth
  as the API); never construct a storage path URL yourself.
- The worker can take a while on large crawls (up to `max_pages`
  pages × the per-page timeout); poll with a short interval and
  show `progress`.
