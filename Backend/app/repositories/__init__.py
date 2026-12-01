"""Repository layer package (Phase 2).

Repositories own database access. Services call repositories; route
handlers never query the database directly. Tenant scoping
(``organization_id``) is enforced in repositories and services, in
every query, from Phase 2 onwards — never in the frontend.
"""
