# Phase 4 — Frontend notes (Data Management)

Working dir: `~/workspace/trustcheckout-phase4/` (copy of the Phase 3
state, main HEAD `25c97dbb` after PR #3 merged). This document covers
the **Frontend half only**. Backend is owned by the Backend subagent
(`docs/phase4-local-dev.md` Backend section). Frontend owns
`Frontend/` plus this file; nothing else was touched.

## What was built

- **Routes** (TanStack Router, code-based, in
  `Frontend/src/routes/router.tsx`, all protected, `requireAuth`):
  `/websites/$websiteId/data` (Data Management page),
  `/websites/$websiteId/data/import/$jobId` (import wizard),
  `/datasets/$datasetId` (dataset detail). Entry points: a
  "Quản lý dữ liệu" button on the website detail card
  (`WebsiteList`) and on the website overview card
  (`OverviewPage`).
- **Data Management page** (`src/features/data/DataManagementPage.tsx`):
  upload card (file picker, `.csv` only, 10 MB client-side limit
  with a clear error before any request; real API error message on
  failure) + the website's datasets + its import jobs. Both lists
  are real API data with empty states, loading and error states,
  and prev/next pagination (`skip`/`limit`, 20 per page).
  Upload success navigates to the wizard for the new job.
- **Import wizard** (`src/features/data/ImportWizardPage.tsx`):
  step 2 mapping — a table of the detected CSV columns, each with
  a dropdown of the 7 canonical fields (`event_id`, `case_id`,
  `activity`, `timestamp`, `page_url`, `resource`, `attributes`);
  columns are auto-guessed from header names (exact match plus
  common aliases such as `session_id` → `case_id`,
  `event_name` → `activity`, `time` → `timestamp`) and editable.
  Client-side validation: `case_id`, `activity`, `timestamp` must
  each be mapped exactly once (missing-required and duplicate
  errors shown). A saved mapping can be loaded from a dropdown
  (applied by column name); the current mapping can be saved under
  a name via React Hook Form + Zod. Step 3 validation report —
  quality summary counts (`QualitySummary.tsx`, shared with the
  dataset page) plus the validation-errors table, paginated.
  Step 4 confirm — `POST .../confirm`, then the progress card
  polls `GET /imports/{job_id}` every 2 s while the status is
  `running`/`validating` and stops on `completed`/`failed`. On
  completion it links to the resulting dataset when the job
  carries a `dataset_id` (see "Contract assumptions" below);
  on failure it shows the real `error_message` with a rerun button
  and a way back to the mapping step. The visible step follows
  the job status from the API, so a reload mid-import lands on
  the right step.
- **Dataset detail** (`src/features/data/DatasetDetailPage.tsx`):
  quality summary + sample events from the detail endpoint,
  events table (paginated, server-side filters by `case_id` /
  `activity` with apply/clear), archive/restore buttons with
  `window.confirm` (same pattern as the website archive buttons).
- **Shared pieces** — `src/features/data/StatusBadges.tsx`
  (import-job and dataset status badges, theme-aware),
  `src/features/data/Pagination.tsx` (prev/next + "1–20 / 57"
  page info), `src/features/data/QualitySummary.tsx`.
- **Overview update** — `OverviewPage` no longer lists datasets
  under "not yet available": the `datasets` entry was removed
  from the label map and the rendered list filters it out
  defensively (in case an older backend still returns it), and
  the website card links to Data Management. The
  `overview.notAvailable.datasets` locale key was removed from
  both locale files. The `NotAvailableModule` type still includes
  `"datasets"` because the backend enum may still send it.
- **API layer** — `Frontend/src/lib/api.ts`: typed functions for
  every Phase 4 endpoint in the task contract (upload as
  multipart `FormData`, field `file`, overriding the instance's
  JSON Content-Type for that request only; all other calls go
  through the existing axios instance with HttpOnly-cookie auth).
  No `fetch()` in any component.
- **Types** — `Frontend/src/types/index.ts`: `ImportJob`,
  `ImportQuality`, `ValidationError`, `FieldMapping`, `Dataset`,
  `DatasetDetail`, `DatasetEvent`, `ImportJobStatus`,
  `DatasetStatus`, `CanonicalField`, plus
  `REQUIRED_CANONICAL_FIELDS` / `ALL_CANONICAL_FIELDS`. Optional
  fields are tolerant where the contract does not pin the shape
  (see "Contract assumptions").

## i18n

Every new user-facing string goes through i18next under a `data`
top-level key, in both `src/locales/vi.json` and `en.json`, plus
`overview.goToData` and `websites.goToData`. Counts (flattened):
**370 keys each, was 233** — 136 new `data.*` keys, 2 new `goToData`
keys, 1 removed (`overview.notAvailable.datasets`). Parity check:
identical flattened key sets, no empty strings. Default language
is still Vietnamese. Real Vietnamese/English copy; no lorem
ipsum, no placeholder text.

## Theme

All new components use the existing CSS-variable tokens
(`bg-card`, `text-muted-foreground`, `border-border`,
`bg-primary`, `bg-muted/50`, …) from `src/index.css`; no
hardcoded white/black backgrounds or text colours, so the pages
work in light and dark. The progress bar uses `bg-muted` /
`bg-primary`. Reused UI kit components only (Button, Card,
Input, Label, Field, Alert); no new design system.

## Verification (this machine)

- `npm install` (node_modules was absent): 255 packages, clean.
- `npm run typecheck` (`tsc --noEmit`): **pass, no errors**.
- `npm run build` (`tsc -b && vite build`): **pass**;
  `dist/assets/index-*.js` 676.52 kB (gzip 204.31 kB). The
  ">500 kB chunk" warning is pre-existing (recharts in the Phase 1
  skeleton), not from this change.
- `npm run lint`: **cannot run** — the repo ships the `lint`
  script but no `eslint.config.js` (ESLint 9 requires one);
  pre-existing, unrelated to Phase 4.
- `vite preview` smoke check: the SPA shell serves HTTP 200 on
  `/websites/<id>/data`.

## Contract — verified against the real backend

The task contract was checked against the backend being built in
parallel in this same working copy (`Backend/app/schemas/data.py`,
`Backend/app/api/v1/imports.py`, `Backend/app/api/v1/datasets.py`,
`Backend/app/models/data.py`, `Backend/app/services/import_service.py`).
All routes match the contract paths. Four mismatches in the task
contract were found and the frontend was adapted to the real
backend (not the other way round):

1. **Job lifecycle has a `validated` status** the task contract
   did not list. Flow: `uploaded` → (mapping dry-run)
   `validating` → `validated` → (confirm) `running` →
   `completed` / `failed`. Confirm requires `validated`
   (422 otherwise); rerun requires `completed`/`failed`. The
   frontend's `ImportJobStatus` includes `validated`, the badge
   has a `data.jobStatus.validated` label, and the wizard shows
   the validation step whenever the job carries a quality report.
2. **Quality report field is `quality_report`, not `quality`** —
   on the job (`ImportJobOut.quality_report`), on the mapping
   response and on dataset detail (`DatasetDetailOut.quality_report`).
   The frontend reads `quality_report` everywhere.
3. **Mapping returns `{job, quality_report}`, not the job
   directly** (`MappingResponse`). `submitMapping` returns that
   shape; the wizard invalidates the job query afterwards and
   the refetched job carries the report.
4. **Dataset detail sample events are `events_sample`** (first
   20 by timestamp), not `sample_events`. The frontend reads
   `events_sample`.
5. **`ValidationError.field` is `str | None`** (null for
   row-level errors) and **`Dataset.source_filename` is
   `str | None`** — both rendered as "—" when null.
6. **Datasets list excludes archived by default**
   (`include_archived=false`). The management page passes
   `include_archived=true` so archived datasets stay visible
   (with their badge) and restorable from the detail page.

Confirmed matching, no adaptation needed: canonical fields
(`event_id`, `case_id`, `activity`, `timestamp`, `page_url`,
`resource`, `attributes`; required `case_id`, `activity`,
`timestamp`); `event_id` is generated as
`row-{dataset_id}-{row_number}` when unmapped; upload validates
`.csv` only, 10 MB max; `columns` is stored on the job and
returned by upload + job detail; `dataset_id` is present (null)
on the job; events list accepts `case_id`/`activity` filters;
field-mappings list is paginated `{items, total, skip, limit}`.

## What could NOT be verified

- **No end-to-end check against a running backend.** The Phase 4
  backend code exists in this copy but was not run here, so
  `docker compose up`, live upload/mapping/confirm flows and a
  browser eyeball of the pages were not possible. Typecheck/build
  only prove the code compiles, and the contract check above only
  proves the shapes line up on paper. The first run against the
  real backend should exercise: upload a real CSV, mapping
  submit → `validated`, validation errors, confirm →
  `completed` → dataset link, and archive/restore.
- **No live browser check** (subagent has no live browser):
  rendering, the file picker, polling behaviour and dark-mode
  appearance are unverified in a real browser.
- The backend is still being written by the parallel agent; if
  its schemas change after this frontend was built, the notes
  above name exactly which fields to re-check
  (`quality_report`, `events_sample`, `validated`, mapping
  response shape).
