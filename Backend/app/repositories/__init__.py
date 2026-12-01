"""Repository layer package (Phase 1 skeleton).

Repositories own database access. Services call repositories; route
handlers never query the database directly. Tenant scoping
(``organization_id``) is enforced here, in every query, from Phase 2
onwards — never in the frontend.
"""
