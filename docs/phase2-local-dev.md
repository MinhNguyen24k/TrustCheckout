# TrustCheckout — Local Development (Phase 2)

Backend section. (Frontend section: appended by the Frontend
subagent — if it is missing, see `docs/phase2-frontend-notes.md`
or ask the parent agent to merge it.)

Phase 2 adds identity & website management to the Phase 1 skeleton:
JWT + HttpOnly-cookie auth, organizations with RBAC and tenant
isolation, website CRUD and ownership verification. See
`API_CONTRACT_PHASE2.md` for the authoritative endpoint list and
`docs/decisions/phase2-auth.md` for the decisions behind them.

## 1. What Phase 2 adds (Backend)

| Area | Files |
| --- | --- |
| Settings | `Backend/app/core/config.py` — `JWT_SECRET` (dev-only default), `JWT_ALGORITHM`, token expiries, `FRONTEND_URL`, `SMTP_CONFIGURED` |
| Database | `Backend/app/core/database.py` — SQLAlchemy 2 engine/session, `get_db` |
| Models | `Backend/app/models/` — `User`, `EmailVerificationToken`, `Session`, `Organization`, `OrganizationMember`, `ActivityLog`, `Website`, `WebsiteVerification`, `WebsitePage` |
| Security | `Backend/app/security/` — bcrypt passwords, JWT access + opaque refresh/email tokens, roles/permissions, SSRF guard |
| API | `Backend/app/api/v1/` — `auth.py`, `organizations.py`, `websites.py`, `deps.py` (cookie-or-Bearer auth, org membership/role deps) |
| Migrations | `Backend/migrations/` — real Alembic env + `versions/0001_phase2_identity_websites.py` |
| Tests | `Backend/tests/` — `test_auth.py`, `test_tenant_isolation.py`, `test_rbac.py`, `test_websites.py` (+ SQLite in-memory `conftest.py`) |
| Deps | `Backend/pyproject.toml` — adds `bcrypt`, `PyJWT`, `email-validator` |

## 2. Run locally

```bash
cd Backend
cp .env.example .env        # then set a real JWT_SECRET for anything beyond local dev
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head        # creates the Phase 2 tables in PostgreSQL
uvicorn app.main:app --reload --port 8000
```

With Docker Compose, the backend service is built from
`Backend/Dockerfile` as in Phase 1; `Infra/.env.example` now also
lists `JWT_SECRET` / `FRONTEND_URL` (dev-only placeholders).

Try it (no SMTP needed — dev-only verification links):

```bash
# Register — response includes a dev-only verification_url
curl -s -X POST localhost:8000/api/v1/auth/register \
  -H 'Content-Type: application/json' \
  -d '{"email":"a@example.com","password":"Password123","full_name":"A"}'
# Open the verification_url in a browser (or curl it), then log in:
curl -s -c cookies.txt -X POST localhost:8000/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email":"a@example.com","password":"Password123"}'
curl -s -b cookies.txt localhost:8000/api/v1/auth/me
```

## 3. Tests and checks

```bash
cd Backend && pytest && ruff check app tests
```

Tests use FastAPI `TestClient` + in-memory SQLite (StaticPool) with
`get_db` overridden — no PostgreSQL or network needed. The
verification-fetch test fakes the HTTP fetch with `monkeypatch`;
no real site is fetched in tests.

## 4. What Phase 2 does NOT do

No audit jobs / Playwright (Phase 5), no Dark Pattern detection
(Phase 6), no CSV import (Phase 4), no billing/payment, no chatbot,
no MCP tools, no rate limiting (the `rate_limited` error code is
reserved only), no SMTP email sending (dev-only verification links
instead — see `docs/decisions/phase2-auth.md`), no add/invite-member
endpoint (members are managed via role update/remove only; tests
insert memberships directly). The website URL cannot be changed
after creation in Phase 2.

## 5. Verification status (honest)

Verified in the environment where Phase 2 was written:

- `python3 -m py_compile` on every new/changed `.py` file: pass.
- `pytest`: NOT run — `pytest`, `fastapi` and the other
  dependencies were not installed in that environment and the task
  forbade installing packages. Run `pytest` on a machine with the
  dependencies installed before treating the tests as green.
- `alembic upgrade head` against a live PostgreSQL: NOT run (no
  Docker in that environment). Run it before treating the schema
  as applied; the migration file itself is written and reviewed.
- `docker compose up` end-to-end: NOT verified here.
- `pip install -e ".[dev]"`: NOT run here.

## 6. Frontend section (Phase 2, appended by parent on reconciliation)

Full Frontend notes: `docs/phase2-frontend-notes.md`.

- TanStack Router routes: `/login`, `/register`, `/verify-email`, `/` (dashboard, protected), `/organizations`, `/websites` (protected). Real API data only on the dashboard; empty states where there is no data yet.
- i18n: i18next + react-i18next, `Frontend/src/locales/vi.json` + `en.json` (198 keys each, verified identical sets), default Vietnamese, header switcher persisted as `trustcheckout-lang`, no reload.
- Theme: light/dark toggle in the header, Tailwind `dark:` variant with CSS variables, persisted as `trustcheckout-theme`, default system preference, FOUC-avoidance script in `Frontend/index.html`.
- No AI slop: no lorem ipsum, no gradient hero, no fake KPIs/charts/data.
- NOT verified here: `npm install`, `npm run typecheck`, `npm run build`, `npm run lint` — no `node_modules` in this environment and installs were forbidden. Run them on a machine with npm access before treating the Frontend as green; also eyeball light/dark contrast and the auth/verification flows end-to-end against a running Backend.
