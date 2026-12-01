# TrustCheckout Backend (Phase 2 — identity & website management)

FastAPI modular monolith. Phase 2 implements authentication (JWT +
HttpOnly cookies), organizations with RBAC and tenant isolation,
website CRUD and ownership verification, on top of the Phase 1
skeleton (health endpoints, Docker Compose, PostgreSQL + Redis).

## What exists in Phase 2

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI app; mounts health, auth, organization and website routers; `GET /` metadata |
| `app/api/v1/health.py` | `GET /health` and `GET /api/v1/health` |
| `app/api/v1/auth.py` | Register / login / refresh / logout / me / verify-email / resend-verification |
| `app/api/v1/organizations.py` | Organization CRUD + member list / role update / removal |
| `app/api/v1/websites.py` | Website CRUD, archive/restore, verification start/check/get |
| `app/api/v1/overview.py` | Business Overview (Phase 3): `GET /websites/{id}/overview`, `GET /organizations/{id}/overview` — real counts + recent activity only, no future-module metrics |
| `app/api/v1/deps.py` | `get_db`, `get_current_user` (cookie or Bearer), org membership/role deps, auth cookies |
| `app/core/config.py` | Settings incl. `JWT_SECRET` (dev-only default), token expiries, `FRONTEND_URL` |
| `app/core/database.py` | SQLAlchemy 2 engine/session, `get_db`, `Base`, `TimestampMixin` |
| `app/core/exceptions.py` | `AppError` + the contract error format `{"error": {"code", "message"}}` |
| `app/models/` | `User`, `EmailVerificationToken`, `Session`, `Organization`, `OrganizationMember`, `ActivityLog`, `Website`, `WebsiteVerification`, `WebsitePage` |
| `app/security/` | bcrypt passwords, JWT/opaque tokens, roles/permissions, SSRF guard |
| `app/schemas/`, `app/repositories/`, `app/services/` | Layered structure, now populated (API -> Service -> Repository -> DB) |
| `app/engines/`, `app/analytics/`, `app/process_mining/`, `app/workers/`, `app/integrations/` | Reserved for Phases 4–12; still empty except docstrings |
| `tests/` | `test_health.py` + Phase 2 `test_auth.py`, `test_tenant_isolation.py`, `test_rbac.py`, `test_websites.py` (SQLite in-memory) |
| `migrations/` | Real Alembic env + `versions/0001_phase2_identity_websites.py` (run `alembic upgrade head`) |
| `alembic.ini` | Alembic config (URL comes from `DATABASE_URL` via `migrations/env.py`) |

See `API_CONTRACT_PHASE2.md` (repo root of this working copy) for
the authoritative endpoints, and `docs/decisions/phase2-auth.md`
for the auth decisions (HS256 + cookies, bcrypt, dev-only
verification links, meta-tag verification, last-Owner guard,
global domain-duplicate rule).

## What does NOT exist yet (do not assume it does)

Website audits / Playwright (Phase 5), Dark Pattern detection
(Phase 6), CSV import (Phase 4), Process Mining (Phase 8), risk /
recommendation engines (Phases 9–10), billing and payment (Billing
Phases A–C, VNPay Sandbox in Phase B only), chatbot (Chatbot
Phases D–E), MCP tools (Phase 12), rate limiting, SMTP email
sending, and an add/invite-member endpoint.

## Run locally (without Docker)

```bash
cd Backend
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

Then open http://localhost:8000/docs and http://localhost:8000/api/v1/health.

## Run with Docker Compose

See `Infra/docker-compose.yml` and `docs/phase1-local-dev.md`. The
backend service is built from `Backend/Dockerfile` and exposes port 8000.

## Tests / lint

```bash
pytest
ruff check app tests
```

## Notes

- Python 3.12+. Dependencies are declared in `pyproject.toml`.
- This `Backend/` folder (capital B) is the new TrustCheckout backend.
  The lowercase `backend/` folder already in the repo is OpenReplay's
  Go backend — reference only, do not modify it. The two coexist in
  Phase 1; the archive step that resolves this is pending Alan's
  review (see `docs/decisions/phase1-coexistence.md`).
