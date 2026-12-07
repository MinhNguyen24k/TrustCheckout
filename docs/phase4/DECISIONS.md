# Phase 4 decisions — Data Management (2026-12-01)

Decisions actually made while implementing Phase 4 (Workflow 5: CSV
event import). No Phase 2/3 behaviour was changed except the
permission map (below) and the overview's `datasets` module, which is
now a real count.

## Canonical schema: the master prompt's, not a new one

- **Chosen:** `event_id`, `case_id`, `activity`, `timestamp`
  (required), `page_url`, `resource`, `attributes` (optional) — exactly
  the canonical schema in the master prompt (Workflow 5). The task
  brief also mentioned `user_id`/`session_id`, `event_type` and
  product/order fields; those are **aliases**, not extra canonical
  fields: `session_id`/`user_id` map to `case_id` (a case is a process
  case / session, not necessarily a real customer), `event_type` maps
  to `activity`, and any product/order columns the source file has are
  kept as unmapped columns inside `attributes` (see below). No new
  canonical field was invented.
- **Unmapped columns become `attributes`:** dropping a source column
  silently would lose data the analyst may need later (Workflow 7/8
  read `attributes`). Every unmapped, non-empty column value is stored
  in the event's `attributes` JSON object. A mapped `attributes`
  column must be a JSON object; otherwise it is a validation error.

## Three-step flow: upload → preview → confirm

- **Chosen:** the import is not a single upload-and-commit. Upload
  stores the file and detects columns; preview validates every row
  against the caller's mapping and returns the DataQualityReport
  without committing anything; confirm commits the valid rows as a
  Dataset. This is Workflow 5 steps 2–16 in order, and it is the only
  shape that lets a user *review validation results before confirming*
  (step 13) — a one-shot upload could not.
- **Statuses:** `queued` (uploaded, awaiting mapping) → `previewed`
  (validation done, awaiting confirm) → `processing` (transient,
  inside confirm) → `completed` (all rows valid) /
  `partially_completed` (some rows invalid, valid rows committed) /
  `failed` (zero valid rows, or a commit failure). The four statuses
  the master prompt requires (Queued/Processing/Completed/Failed/
  Partially Completed) are all present; `queued` and `previewed` are
  the two pre-confirm states the workflow needs.

## Validation is a pure module, not route code

- **Chosen:** `app/services/import_validation.py` has no database
  access and no I/O — it takes CSV bytes, a mapping, and the set of
  `event_id`s that already exist for the website, and returns a
  `ValidationResult`. It is unit-tested directly (9 tests) without
  HTTP or a database. The service layer (`data_service.py`) only does
  storage and persistence.
- **Error codes (stable, documented in the module):**
  `missing_required`, `invalid_timestamp`, `invalid_url`,
  `invalid_attributes`, `duplicate_event_id`, `value_too_long`,
  `out_of_order`. A row can carry several errors; `invalid_rows`
  counts rows with ≥1 error, `duplicate_rows` counts rows flagged
  duplicate, and `error_breakdown` counts *every* error.
- **Out-of-order:** within one `case_id`, a timestamp earlier than a
  previous row's timestamp in file order is an error (Workflow 5 step
  10). Only otherwise-valid rows take part in the ordering check, so
  one bad row cannot make later rows look out of order. This was
  caught by a unit test while implementing.
- **Stored errors are capped:** only the first 1,000 row errors are
  stored as `ImportError` rows (`MAX_STORED_ERRORS`); the breakdown
  still counts every error, so a 100,000-row file with 50,000 bad rows
  does not create 50,000 rows in the database.

## Idempotency: `event_id` is unique per website, not per dataset

- **Chosen:** a unique index on `(website_id, event_id)`. Re-uploading
  the same file flags the already-imported rows as duplicates and
  imports only rows that were never committed — demonstrated by test:
  re-importing the fixture imports exactly the one row (`e-010`) that
  failed the first import on ordering alone and was therefore never
  stored. The same `event_id` *can* be imported for a different
  website.
- **Duplicates are checked twice:** in `validate_rows` (against the
  set of existing ids) and by the database unique index at commit
  (defence in depth; an `IntegrityError` marks the job `failed`).

## Storage: local files, safe names, no new dependency

- **Chosen:** uploaded files are stored under `STORAGE_PATH`
  (default `storage/uploads`) as `{import_job_id}.csv`. The
  user-supplied file name is never used as a path (path traversal)
  and is only recorded as metadata. Files are kept after import as
  evidence (reproducibility, master prompt §3.2); deleting a dataset
  does not delete the source file or rewrite the import job.
- **Chosen: stdlib `csv`, not Pandas.** Row-wise validation, header
  detection and timestamp parsing need nothing Pandas offers, and the
  project rule forbids unnecessary dependencies. Pandas/PM4Py arrive
  with Phase 8 (process mining), where they are actually needed.
- **New dependency: `python-multipart`** — required by FastAPI for
  `multipart/form-data` uploads. It was missing from the venv and was
  added to `pyproject.toml`.

## One-directional job ↔ dataset link (fixed during implementation)

- **First attempt:** `Dataset.import_job_id` *and*
  `ImportJob.dataset_id` — two foreign keys recording the same fact.
  The Alembic migration for the second one failed on SQLite
  (`NotImplementedError: No support for ALTER of constraints in SQLite
  dialect`), and the model pair confused SQLAlchemy's mapper
  (`back_populates` on two separate associations is not two sides of
  one relationship).
- **Chosen:** only `ImportJob.dataset_id` exists. A dataset's
  originating job is found by querying `ImportJob` where
  `dataset_id = …` (one query for a list, in `data_service`).
  The migration now runs forward and back on SQLite and the mapper
  initializes cleanly.

## Permissions: Analyst imports, only Owner/Admin delete

- **Chosen:** new permissions `import.create`, `import.read`,
  `dataset.read`, `dataset.delete`. Owner/Admin hold all four;
  Analyst holds the first three (an Analyst may import data but may
  not destroy a dataset other people analyse); Viewer holds
  `import.read` + `dataset.read` only.

## Overview: `datasets` is a real count now

- The overview's `datasets` module changed from `not_implemented`
  (`count: null`) to `available` with the real dataset count
  (`ModuleStatus.status` is now `Literal["not_implemented",
  "available"]`). The Phase 3 overview test was updated accordingly.

## Not implemented in Phase 4 (labelled, not faked)

- **Async import processing:** confirm runs synchronously. The
  `processing` status exists so a Phase 5 worker can take over large
  files without changing the API or the lifecycle.
- **Object storage (S3-compatible):** local storage adapter only, as
  Phase 0 §5.3 allows. The `STORAGE_PATH` setting is the seam a
  future adapter plugs into.
- **Event updates / dataset editing:** datasets are immutable once
  created — a corrected file is a new import (duplicates are rejected,
  corrected rows import normally). No edit endpoint was added.
- **Journey / process mining reads:** Phase 7/8 read these events;
  Phase 4 only stores and serves them.
