# Migrations (Phase 2)

Alembic is now real: `migrations/env.py` reads `DATABASE_URL` from the
application settings, `migrations/versions/0001_phase2_identity_websites.py`
creates all Phase 2 tables (users, email_verification_tokens,
sessions, organizations, organization_members, activity_logs,
websites, website_verifications, website_pages) and its `downgrade()`
drops them again.

Run from `Backend/`:

```bash
alembic upgrade head    # apply
alembic downgrade -1    # roll back one revision
```

The migration has NOT been run against a live PostgreSQL in the
environment where Phase 2 was written (no Docker there) — see
`docs/phase2-local-dev.md`. Do not claim the schema is applied until
`alembic upgrade head` has actually succeeded on a real database.
