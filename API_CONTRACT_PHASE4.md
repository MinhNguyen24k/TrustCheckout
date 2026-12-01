# API Contract — Phase 4: Data Management

Base: `/api/v1`. Auth: HttpOnly cookies (`tc_access`) or
`Authorization: Bearer <access_token>`, as in Phase 2. Error
format: `{"error": {"code", "message"}}` (see Phase 2 contract).
Pagination: `?skip=0&limit=20` (max 100); list responses are
`{"items": [...], "total": N, "skip": 0, "limit": 20}`.

Tenant isolation (as in Phases 2–3): the caller must be a member
of the website's/dataset's/job's organisation, else **404** (a
foreign tenant's object is indistinguishable from a missing one).
Inside the org, writes need `imports:manage` / `datasets:manage`
(Owner, Admin, Analyst); **Viewer is read-only** (writes → 403).
Unauthenticated callers get 401.

## Lifecycle

```
upload CSV ──> uploaded ──> mapping ──> validated ──> confirm ──> running ──> completed
                  │             │            │                       │
                  │             │            └─ 0 valid rows ──> failed
                  │             └─ bad mapping ──> 400 (stays uploaded)
                  └─ draft Dataset created at upload; status ready on completion
completed/failed ──> rerun ──> running ──> completed (same dataset id, events replaced)
```

Import job statuses: `uploaded`, `mapping`, `validating`,
`validated`, `running`, `completed`, `failed`. (`mapping` and
`validating` are transient — clients normally only ever see
`uploaded`, `validated`, `running`, `completed`, `failed`.)
Dataset statuses: `draft`, `ready`, `archived`.

## File rules

- `.csv` only, max **10 MB**, max **100,000 rows**, UTF-8 or
  UTF-8-SIG, non-empty header without duplicate column names —
  otherwise 400 `validation_error` with a clear message.
- Raw files are never stored in the database. They live in local
  storage at `datasets/<website_id>/<job_id>/<filename>`; the job
  stores only the relative `stored_path`.

## Canonical event schema

| Field | Required | Notes |
|---|---|---|
| `event_id` | no | Duplicate in one file → `duplicate_event_id` (first wins). Unmapped/empty → deterministic `row-{dataset_id}-{row_number}` |
| `case_id` | **yes** | Process case / session, not necessarily a real customer |
| `activity` | **yes** | e.g. `Product Viewed`, `Added to Cart`, `Order Completed` |
| `timestamp` | **yes** | ISO 8601, `%Y-%m-%d %H:%M:%S`, `%d/%m/%Y %H:%M`, epoch seconds — normalised to UTC |
| `page_url` | no | |
| `resource` | no | |
| `attributes` | no | JSON object stored as-is; plain text stored as `{"raw": value}`; JSON non-object → `invalid_type` |

Validation policy: **quarantine, don't reject** — valid rows are
imported, bad rows are listed in the error report. A mapping
missing a required field is a 400. Zero valid rows → job `failed`.
Out-of-order timestamps per `case_id` are a warning counted in
`out_of_order_events`; those rows are still imported.
`row_number` is the 1-based data-row number (header not counted).
Validation error codes: `missing_required`, `invalid_timestamp`,
`duplicate_event_id`, `invalid_type`, `unmapped_required`.

## Endpoints

### `POST /websites/{website_id}/imports`

Multipart upload (`file` field). Validates size/type/encoding,
detects header columns, creates the job (status `uploaded`) and a
draft Dataset. → **201**

```json
{
  "id": "…", "website_id": "…", "organization_id": "…",
  "dataset_id": "…",
  "filename": "events.csv",
  "stored_path": "datasets/<website_id>/<job_id>/events.csv",
  "file_size_bytes": 1234,
  "columns": ["event_id", "case_id", "activity", "timestamp", "page_url"],
  "status": "uploaded", "progress": 0, "error_message": null,
  "mapping_id": null, "created_by": "…",
  "created_at": "…", "updated_at": "…",
  "quality_report": null
}
```

`columns` is the detected header row — the mapping UI uses it
(and can re-read it from any later `GET`, it is stored on the job).

### `GET /websites/{website_id}/imports?skip&limit`

List jobs for a website, newest first. Items are `ImportJobOut`
as above (`quality_report` is `null` in lists).

### `GET /imports/{job_id}`

Job detail, including `quality_report` when a report exists
(after mapping, or after the worker ran):

```json
{
  "id": "…", "website_id": "…", "organization_id": "…",
  "dataset_id": "…", "filename": "events.csv",
  "stored_path": "datasets/…/events.csv", "file_size_bytes": 1234,
  "columns": ["event_id", "case_id", "activity", "timestamp"],
  "status": "completed", "progress": 100, "error_message": null,
  "mapping_id": "…", "created_by": "…",
  "created_at": "…", "updated_at": "…",
  "quality_report": {
    "id": "…", "import_job_id": "…", "dataset_id": "…",
    "total_rows": 10, "valid_rows": 7, "invalid_rows": 3,
    "missing_by_field": {"case_id": 1},
    "duplicate_event_ids": 1, "out_of_order_events": 1,
    "created_at": "…"
  }
}
```

### `POST /imports/{job_id}/mapping`

Body — either `mapping` or `saved_mapping_id` is required:

```json
{
  "mapping": {"event_id": "event_id", "case_id": "case_id",
              "activity": "activity", "timestamp": "timestamp",
              "page_url": "page_url"},
  "saved_mapping_id": null,
  "save_as_name": "shop-events"
}
```

- `mapping` is `{csv_column: canonical_field}`. Every required
  canonical field must be present as a value; keys must be real
  columns; no canonical field may be mapped twice — otherwise 400.
- `saved_mapping_id` reuses a saved mapping (must belong to the
  same website, else 404). If `mapping` is also given, the saved
  mapping is updated with it.
- `save_as_name` stores the effective mapping as a reusable saved
  mapping for the website (duplicate name → 409 `conflict`).
- Only allowed from `uploaded`/`validated`, else 400. Runs the
  validation dry-run over the stored file and stores the report +
  error rows. → **200**

```json
{
  "job": { "id": "…", "status": "validated", "progress": 0, "quality_report": { … } },
  "quality_report": {
    "id": "…", "import_job_id": "…", "dataset_id": "…",
    "total_rows": 10, "valid_rows": 7, "invalid_rows": 3,
    "missing_by_field": {"case_id": 1},
    "duplicate_event_ids": 1, "out_of_order_events": 1,
    "created_at": "…"
  }
}
```

With zero valid rows the job is `failed` instead of `validated`
(still 200, with the report showing `valid_rows: 0`).

### `GET /imports/{job_id}/validation-errors?skip&limit`

Paginated quarantined rows:

```json
{
  "items": [
    { "id": "…", "import_job_id": "…", "row_number": 5,
      "field": "case_id", "code": "missing_required",
      "message": "Required field 'case_id' is missing or empty",
      "created_at": "…" }
  ],
  "total": 3, "skip": 0, "limit": 20
}
```

### `POST /imports/{job_id}/confirm`

Only from `validated`, else 400. Sets status `running` and
enqueues the job on RQ (queue `imports`). If Redis is
unreachable, the worker runs synchronously in-process instead
(same code path; see the Phase 4 decision record) — the endpoint
still returns 200. Poll `GET /imports/{job_id}` for completion.
→ **200** `ImportJobOut` (status `running`, `progress` 0; the
worker sets `completed`/`progress` 100, or `failed` with
`error_message`).

### `POST /imports/{job_id}/rerun`

Only from `completed`/`failed`, else 400. Re-runs the worker on
the same file + frozen mapping snapshot, same dataset id; the
dataset's events are replaced, so a rerun is idempotent. Same
enqueue/fallback behaviour as confirm. → **200** `ImportJobOut`.

### `GET /websites/{website_id}/datasets?skip&limit&include_archived=false`

List datasets, newest first. Archived datasets are excluded
unless `include_archived=true`.

```json
{
  "items": [
    { "id": "…", "website_id": "…", "organization_id": "…",
      "name": "events", "status": "ready",
      "source_filename": "events.csv",
      "row_count": 10, "valid_rows": 7, "invalid_rows": 3,
      "created_by": "…", "created_at": "…", "updated_at": "…" }
  ],
  "total": 1, "skip": 0, "limit": 20
}
```

### `GET /datasets/{dataset_id}`

Detail: the dataset plus its latest quality summary and a sample
of its first 20 events (by timestamp).

```json
{
  "id": "…", "website_id": "…", "organization_id": "…",
  "name": "events", "status": "ready", "source_filename": "events.csv",
  "row_count": 10, "valid_rows": 7, "invalid_rows": 3,
  "created_by": "…", "created_at": "…", "updated_at": "…",
  "quality_report": { "total_rows": 10, "valid_rows": 7, "invalid_rows": 3, "…" : "…" },
  "events_sample": [
    { "id": "…", "dataset_id": "…", "event_id": "e1", "case_id": "c1",
      "activity": "Product Viewed", "timestamp": "2026-11-01T10:00:00+00:00",
      "page_url": "/products/1", "resource": "web",
      "attributes": {"device": "mobile"}, "created_at": "…" }
  ]
}
```

(`quality_report` is `null` before any mapping; `events_sample`
is `[]` while the dataset is a draft.)

### `POST /datasets/{dataset_id}/archive` and `POST /datasets/{dataset_id}/restore`

Archive: any status except already-archived (else 400) →
status `archived`. Restore: only from `archived` (else 400) →
status `ready`. Both log an ActivityLog entry
(`dataset.archived` / `dataset.restored`). → **200** `DatasetOut`.

### `GET /datasets/{dataset_id}/events?skip&limit&case_id&activity`

Paginated normalised events, ordered by timestamp ascending.
Filters are exact matches on `case_id` / `activity`. Items are
`EventOut` as in the dataset-detail sample above.

### `GET /websites/{website_id}/field-mappings?skip&limit`

Saved reusable mappings for a website:

```json
{
  "items": [
    { "id": "…", "website_id": "…", "organization_id": "…",
      "name": "shop-events",
      "mapping": {"event_id": "event_id", "case_id": "case_id",
                  "activity": "activity", "timestamp": "timestamp"},
      "created_by": "…", "created_at": "…", "updated_at": "…" }
  ],
  "total": 1, "skip": 0, "limit": 20
}
```

### `POST /websites/{website_id}/field-mappings`

Save a mapping. The mapping must use only canonical fields and
include the required ones, else 400; a duplicate name for the
website → 409. → **201** `FieldMappingOut` (as above).

## What the API does NOT return

No journey, funnel, process-mining, risk or billing data — those
modules do not exist yet (Phases 7–10). The overview
`not_available` list no longer contains `datasets` (Phase 4 makes
datasets real); it is now
`["audits", "dark_patterns", "journeys", "billing"]`.

## Notes for the frontend agent

- The import flow is: upload → read `columns` from the 201
  response → build the mapping UI (required targets: `case_id`,
  `activity`, `timestamp`; optional: `event_id`, `page_url`,
  `resource`, `attributes`) → `POST mapping` → show
  `quality_report` + `validation-errors` → `POST confirm` →
  poll `GET /imports/{job_id}` until `completed`/`failed`.
- `ImportJobOut.quality_report` is `null` until a mapping dry-run
  or a worker run has produced a report; list endpoints never
  include it.
- `DatasetDetailOut.events_sample` is capped at 20 rows; use
  `GET /datasets/{id}/events` for the full paginated list.
- The worker can take a few seconds on large files; poll with a
  short interval and show `progress` (0 → 100).
- `POST /imports/{job_id}/confirm` returns `running`, not
  `completed` — do not treat the confirm response as the final
  state.
