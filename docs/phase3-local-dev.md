# Phase 3 — Business Overview: local development

Phase 3 adds a **Business Overview** on top of Phase 2 (identity &
website management). It is read-only and reports only data that
really exists in the database.

## What Phase 3 adds

### Backend (`Backend/`, version 0.3.0)

- `GET /api/v1/websites/{website_id}/overview` — the selected
  website, its verification record (without the token), how many
  pages have been collected for it (`pages_count`, 0 until the
  Phase 5 audit worker populates `website_pages`), and its recent
  ActivityLog rows.
- `GET /api/v1/organizations/{org_id}/overview` — website counts
  by status, member counts by role, and the organisation's recent
  ActivityLog rows.
- Both responses carry `not_available: ["audits", "dark_patterns",
  "journeys", "datasets", "billing"]` — the future modules, listed
  so the frontend can say "not yet available" instead of inventing
  numbers. No audit, dark-pattern, journey, score or trend field
  exists in either response.
- Tenant isolation + RBAC on both endpoints: non-members get 404,
  unauthenticated callers get 401, and every role (including
  Viewer) may read.
- New code: `app/schemas/overview.py`,
  `app/repositories/overview.py`, `app/services/overview_service.py`,
  `app/api/v1/overview.py`, `tests/test_overview.py` (6 tests).
  No database migration — Phase 3 reads Phase 2 tables only.

### Frontend (`Frontend/`)

- New route `/overview` (protected, nav link "Tổng quan" /
  "Overview"): website-scoped overview for the currently selected
  website (from the Phase 2 website selection), organisation
  counts, recent activity, and an honest "not yet available"
  section for future modules. Loading / empty / error states
  throughout; no fake KPIs or charts.
- i18n: `overview.*` keys added to `src/locales/vi.json` and
  `src/locales/en.json` (233 keys each, identical sets, no empty
  keys). Vietnamese default; header switcher unchanged.
- Theme: all new components use the existing token utilities
  (`bg-background`, `text-foreground`, `border-border`, …) and work
  in light/dark/system modes.

## What Phase 3 does NOT add

Website audits / Playwright (Phase 5), Dark Pattern detection
(Phase 6), customer journeys (Phase 7), CSV import (Phase 4),
Process Mining (Phase 8), risk / recommendation engines
(Phases 9-10), billing (Billing Phases A-C), chatbot (Phases D-E),
MCP tools (Phase 12). The overview page says so explicitly instead
of showing zeros for these.

## Run it

```bash
# Backend tests (from Backend/)
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
pytest            # 38 tests, incl. 6 new overview tests
ruff check app tests   # 11 pre-existing Phase 2 style findings remain; none in Phase 3 files

# Frontend (from Frontend/)
npm install
npm run typecheck
npm run build
npm run dev       # http://localhost:5173 — open /overview after signing in
```

With Docker Compose, see `docs/phase1-local-dev.md` (unchanged
by Phase 3): `docker compose -f Infra/docker-compose.yml up
--build`, then http://localhost:5173 and
http://localhost:8000/api/v1/health.

## Verification status

- Verified in this working copy: `pytest` 38 passed; `npm run
  typecheck` and `npm run build` (see the PR body for the exact
  results at push time).
- NOT verified here: `docker compose up` end-to-end (no Docker in
  this environment), `alembic upgrade head` against live
  PostgreSQL (no migration in Phase 3, so nothing to apply), live
  auth/overview flows against a running backend, or a browser
  eyeball of the overview page in both themes. Run the acceptance
  check on a machine with Docker before relying on it.
- The GitHub Actions workflow file is still not in the repo (the
  GitHub App cannot write `.github/workflows/` — 403); it must be
  added manually. Until then CI does not run on the PR.
