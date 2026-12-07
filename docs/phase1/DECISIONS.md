# Decisions made in Phase 1

Recorded here so Phase 2+ does not silently re-decide them. Anything
marked **Open** is a decision Phase 0 deferred; it is not decided here.

## Decided

| # | Decision | Why | Alternatives considered |
| --- | --- | --- | --- |
| 1 | **Modular Monolith** (one FastAPI app, layered API → Service → Domain → Repository → DB) | Phase 0 §B. One deployable, one database, module boundaries enforced by folder structure. A graduate project with one developer does not need the operational cost of microservices. | Microservices — rejected: no scaling need demonstrated, would multiply deployment, testing and auth complexity. |
| 2 | **Async SQLAlchemy 2** (`postgresql+psycopg_async`, `async_sessionmaker`) | Playwright/audit and analytics work is I/O-bound; async keeps the API responsive while jobs run in workers. | Sync SQLAlchemy — simpler, but would block the event loop during long queries. |
| 3 | **Alembic** for migrations, wired to `Base.metadata`, URL from Settings | Every schema change is a reviewable, reversible migration; no `create_all()` in application code. | `create_all()` on startup — rejected: no history, no rollback, unsafe in production. |
| 4 | **Health split: `/health` = liveness (always 200), `/api/v1/health` = readiness (200 ok / 503 degraded)** | Load balancers need a cheap liveness probe; operators need a readiness probe that actually checks DB + Redis. A failed dependency must never crash the endpoint. | Single endpoint returning 503 — rejected: a down Redis would make the container look dead and trigger restarts. |
| 5 | **Error envelope** `{"error": {"code", "message", "details"}}` for all errors | Phase 0 §E requires consistent error responses; the frontend can rely on one shape from Phase 2 on. | FastAPI defaults — rejected: inconsistent shapes across validation / HTTP / unhandled errors. |
| 6 | **CORS from env; `*` forbidden in prod, `SECRET_KEY` required in prod** | Phase 0 §G. Enforced in `Settings` validation so a misconfigured production deploy fails at startup, not silently in production. | Permissive CORS in dev only — that is what dev defaults do, explicitly. |
| 7 | **No Kubernetes, no Kafka, no Elasticsearch, no deep learning** | Phase 0 §F "not needed yet". Docker Compose is the deployment target for the whole project unless a justified need appears. | — |
| 8 | **Structured JSON logging (stdlib only)** | Logs must be greppable by a log aggregator later; no extra dependency for Phase 1. | structlog — deferred; can be adopted in a later phase without changing call sites much. |

## Open (deferred, per Phase 0 §L)

- **Celery vs RQ** for background jobs — decide in Phase 5 when the
  audit worker's retry/scheduling needs are known. Phase 1 has no worker.
- **Auth: JWT in a secure HttpOnly cookie** is the Phase 0 recommendation
  for Phase 2; Google OAuth login is a Phase 2 requirement (the prototype
  already demonstrated email+Google demo login). Clerk is the named
  alternative — decide in Phase 2 before writing auth code.
- **Object storage**: local storage adapter first, S3-compatible later.
- **Process-graph renderer**: React Flow vs SVG — decide in Phase 8.
- **LLM provider for the chatbot** — decide in Phase D; the detection
  engine stays rule-based first (Phase 6).
- **VNPay Sandbox first** for billing (Phase B); MoMo / ZaloPay / SePay
  are later providers behind the same provider abstraction. No billing
  code exists in Phase 1.

## Sample values (not market data)

Plan limits in the prototype (Free 1 website / 1 audit, Starter 3 / 4,
Growth 10 / unlimited, Enterprise unlimited) are **sample limits from
the prototype's own catalog**, not surveyed market prices or quotas.
They are not repeated as facts anywhere in this backend.
