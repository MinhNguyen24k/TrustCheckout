# TrustCheckout Backend (Phase 1 skeleton)

FastAPI modular monolith. **Skeleton only** — the only implemented
behaviour is the health endpoints. There is no authentication, no
business logic, no database access and no background jobs yet.

## What exists in Phase 1

| Path | Purpose |
| --- | --- |
| `app/main.py` | FastAPI app factory; mounts the health router; `GET /` metadata |
| `app/api/v1/health.py` | `GET /health` and `GET /api/v1/health` |
| `app/core/config.py` | Settings from environment variables (`pydantic-settings`) |
| `app/models/`, `app/schemas/`, `app/repositories/`, `app/services/` | Layered-structure packages, empty except docstrings |
| `app/engines/`, `app/analytics/`, `app/process_mining/`, `app/workers/`, `app/integrations/`, `app/security/` | Reserved for Phases 5–12; empty except docstrings |
| `tests/test_health.py` | The only backend tests in Phase 1 |
| `migrations/` | Placeholder — first Alembic migration lands in Phase 2 with the first models |

## What does NOT exist yet (do not assume it does)

Authentication / RBAC / tenant isolation (Phase 2), website / audit /
finding models (Phases 2, 5, 6), CSV import (Phase 4), Process Mining
(Phase 8), risk / recommendation engines (Phases 9–10), billing and
payment (Billing Phases A–C, VNPay Sandbox in Phase B only), chatbot
(Chatbot Phases D–E), MCP tools (Phase 12).

## Run locally (without Docker)

```bash
cd Backend
cp .env.example .env
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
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
