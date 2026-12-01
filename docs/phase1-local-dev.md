# TrustCheckout — Local Development (Phase 1)

This guide covers the Phase 1 skeleton only: monorepo folders,
FastAPI health endpoints, PostgreSQL + Redis via Docker Compose.
It does **not** cover any business feature — none exists yet.

> **CI workflow not in this branch (known gap).** The file
> `.github/workflows/trustcheckout-ci.yml` was prepared in Phase 1
> but could **not** be pushed: the GitHub App installation used by
> this agent returns 403 ("Resource not accessible by integration")
> for every write under `.github/workflows/` — a GitHub App
> workflows-permission restriction, not a problem with the file
> itself (it was YAML-validated locally). Until Alan or someone
> with direct repo access adds that file (by `git push` or via
> the GitHub web UI), CI will not run for this branch. The file
> content is kept with the Phase 1 working files for that step.

> **Important — the repository root README is still OpenReplay's.**
> The root `README.md` in this repo describes OpenReplay, not
> TrustCheckout. Do not use it as the TrustCheckout guide. This
> file (`docs/phase1-local-dev.md`) is the TrustCheckout guide
> until the root README is replaced as part of the archive step
> (pending Alan's review — see `docs/decisions/phase1-coexistence.md`).

## Prerequisites

- Git
- Docker and Docker Compose (for the `docker compose` path), **or**
- Python 3.12+ and Node 20+ (for the without-Docker path)

## 1. Get the code

```bash
git clone https://github.com/MinhNguyen24k/TrustCheckout.git
cd TrustCheckout
git checkout feature/trustcheckout-foundation
```

## 2a. Run with Docker Compose (recommended)

```bash
cp Infra/.env.example Infra/.env   # optional; defaults work as-is
docker compose -f Infra/docker-compose.yml up --build
```

| Service | URL |
| --- | --- |
| Frontend (skeleton home page) | http://localhost:5173 |
| Backend API docs | http://localhost:8000/docs |
| Backend health | http://localhost:8000/api/v1/health |
| PostgreSQL | localhost:5432 (user/password/database: `trustcheckout`) |
| Redis | localhost:6379 |

The skeleton home page reports the Backend health status. If it
says "unreachable", the backend service is not up yet.

Stop with:

```bash
docker compose -f Infra/docker-compose.yml down
```

Add `-v` to also remove the named volumes (all local data is lost).

## 2b. Run without Docker

Backend:

```bash
cd Backend
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:app --reload --port 8000
```

Frontend (needs PostgreSQL/Redis only if you also run the stack;
the skeleton page itself only calls the Backend health endpoint):

```bash
cd Frontend
cp .env.example .env
npm install
npm run dev
```

MCP stub:

```bash
cd MCP
python server/main.py --version
```

## 3. Environment variables

Every variable is documented in the `.env.example` file next to
the code that uses it:

- `Backend/.env.example` — `ENVIRONMENT`, `DATABASE_URL`, `REDIS_URL`
- `Frontend/.env.example` — `VITE_API_URL`
- `Infra/.env.example` — compose ports, database credentials (local-dev placeholders only)
- `MCP/.env.example` — `TRUSTCHECKOUT_API_URL` (unused by the Phase 1 stub)

**Never commit a real `.env` file or a real secret.** The
repository `.gitignore` already ignores `*.env`.

## 4. Tests and checks

```bash
# Backend
cd Backend && pytest && ruff check app tests

# MCP stub
cd ../MCP && pytest

# Frontend
cd ../Frontend && npm run typecheck && npm run lint && npm run build
```

## 5. What Phase 1 does and does not do

**Does:** monorepo skeleton (`Backend/`, `Frontend/`, `Infra/`,
`MCP/`), FastAPI health endpoints, Docker Compose with PostgreSQL
+ Redis + healthchecks, `.env.example` files, this guide. The CI
workflow file (`.github/workflows/trustcheckout-ci.yml`) is
prepared but is **not** in this branch — see the note at the top
of this guide.

**Does not do:** authentication, organisations, websites, audits,
Dark Pattern detection, CSV import, journey / Process Mining,
risk / recommendations, billing or payment (no VNPay integration
in Phase 1 — the provider abstraction is designed in Phase 0 and
implemented in Billing Phase B), chatbot, MCP tools, or the Shadcn
Admin migration. The Frontend skeleton home page is labelled as a
skeleton and must not be mistaken for a dashboard.

## 6. Verification status (honest)

The files in this branch were syntax-checked locally (Python
`py_compile`, JSON and YAML parsing). The following were **not**
verified in this environment and are **not claimed**:

- `docker compose up` booting the full stack end-to-end
- `npm install` / `npm run build` for the Frontend
- `pip install` / `pytest` for the Backend and MCP stub
- The GitHub Actions workflow running on a real runner — and
  the workflow file itself is not in this branch yet (see the
  note at the top of this guide)

Before accepting Phase 1, run the steps in sections 2–4 above on
a clean checkout and confirm the health checks pass. That is the
Phase 1 acceptance gate in Phase 0, Section K.

## 7. Next steps after Phase 1

1. Alan reviews and merges the Phase 1 pull request.
2. Alan provides / uploads the Shadcn Admin template, or confirms
   its exact local path, so the Frontend migration (Phase 0,
   Section B.3) can run and reach parity at localhost:5173.
3. Archive step: decide how the OpenReplay reference code and the
   landing template leave `main` (tag/branch archive + ADR) — see
   `docs/decisions/phase1-coexistence.md`. Do not start this
   unilaterally; it needs Alan's explicit approval.
4. Phase 2 — Identity & Website Management (first vertical slice:
   register → verify email → create organisation → Owner
   membership → protected route).
