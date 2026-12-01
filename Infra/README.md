# TrustCheckout Infra (Phase 1 skeleton)

Docker Compose topology for local development: PostgreSQL, Redis,
Backend (FastAPI) and Frontend (Vite dev server). Nothing else yet.

## Files

| Path | Purpose |
| --- | --- |
| `docker-compose.yml` | The four Phase 1 services, with healthchecks and volumes |
| `database/init/01-extensions.sql` | Runs once on first database init (pgcrypto extension only) |
| `.env.example` | All compose variables, with local-dev placeholder values |

## Usage

```bash
docker compose -f Infra/docker-compose.yml up --build
```

- Backend: http://localhost:8000/docs and http://localhost:8000/api/v1/health
- Frontend: http://localhost:5173
- PostgreSQL: localhost:5432, Redis: localhost:6379 (local-dev credentials in `.env.example`)

Stop with `docker compose -f Infra/docker-compose.yml down`.
Add `-v` to also remove the named volumes (all local data is lost).

## What is NOT here yet

Worker service (Phase 5, once the queue decision Celery vs RQ/ARQ
is made), Nginx (only when needed), object storage (storage adapter,
Phase 5), monitoring/backup (later phases), production deployment
configuration. No Kubernetes in this project at this stage.

## Verification status

This compose file was YAML-validated locally, but `docker compose up`
was NOT run against this repository in this environment, so a
successful boot is NOT claimed. See `docs/phase1-local-dev.md`.
