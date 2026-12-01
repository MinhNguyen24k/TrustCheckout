-- TrustCheckout database init (Phase 1 skeleton).
-- Runs once, on first initialisation of the PostgreSQL volume.
-- Phase 1 creates NO business tables. The first tables (identity /
-- organisations) are created by the first Alembic migration in
-- Phase 2, not by this script. This file only enables the pgcrypto
-- extension, which later migrations use for UUID generation.
CREATE EXTENSION IF NOT EXISTS pgcrypto;
