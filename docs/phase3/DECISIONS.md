# Phase 3 decisions — Business Overview (2026-12-01)

Decisions actually made while implementing Phase 3 (Workflow: the
organization dashboard). No Phase 2 behaviour was changed except the
permission map (below).

## Endpoint: org-scoped, one route only

- **Chosen:** `GET /api/v1/organizations/{org_id}/overview` — the
  organization is the tenant boundary, and the route sits next to the
  other org-scoped routes (`/websites`, `/members`). A global
  `GET /api/v1/overview` was not added: it would need an org
  parameter anyway, and a second route returning the same payload
  would be a duplicate endpoint (forbidden by the project's no-slop
  rules).
- The response is a snapshot: `generated_at` (UTC) is included so a
  reader can tell how fresh the numbers are, and so two snapshots can
  be compared.

## Aggregation: service layer, GROUP BY, no new tables

- All counts are `GROUP BY` queries over real Phase 2 rows
  (`websites`, `organization_members`, `website_verifications`) in
  `app/services/overview_service.py`. The route handler contains no
  business logic.
- **No migration was needed** and none was created: the overview reads
  existing tables only. A phase that adds no tables should not ship
  an empty migration to look busy.

## Permission: `overview.read` for every role, including Viewer

- **Chosen:** a new permission `overview.read`, granted to
  Owner/Admin/Analyst/**Viewer** in `ROLE_PERMISSIONS`. The overview
  is read-only and is the first screen every member sees; a Viewer
  who cannot open the dashboard cannot use the product at all.
- Non-members still get 404 (org existence is not leaked) and
  unauthenticated callers get 401 — both enforced by the same
  `require_permission` dependency as the other org routes.

## `verified_percentage`: null when there are no websites, 0.0 otherwise

- With 0 websites there is no denominator, so the field is `null`
  — not `0`, which would falsely claim "0% of your websites are
  verified" when there are no websites to verify. With ≥1 website
  and none verified it is `0.0`. The distinction is tested.

## Future modules: `not_implemented` + `count: null`, never a fake 0

- Audits, dark patterns, datasets, journey, process mining, risk,
  recommendations and reports have no tables yet, so they cannot be
  counted. Each is returned as
  `{"status": "not_implemented", "phase": N, "label": "...", "count": null}`.
- `count: null` (not `0`) is deliberate: `0` would mean "we counted
  and found none", while `null` means "there is nothing to count
  yet". The label names the phase that will build the module, so the
  frontend can render an honest empty state instead of a KPI.

## Recent items: fixed limit of 5, not paginated

- `recent_websites` and `verification.recent_attempts` return the
  5 newest items. The overview is a snapshot, not a list endpoint;
  the full paginated lists already exist (`GET /websites`, …) and
  remain the place to browse. A `?limit=` parameter on a snapshot
  endpoint would add API surface for no business reason.
