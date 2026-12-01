# API Contract — Phase 3: Business Overview

Base: `/api/v1`. Auth: HttpOnly cookies (`tc_access`) or
`Authorization: Bearer <access_token>`, as in Phase 2. Error
format: `{"error": {"code", "message"}}` (see Phase 2 contract).

## Endpoints

### `GET /websites/{website_id}/overview`

Website-scoped overview. Caller must be a member of the website's
organisation (else 404); any role may read.

```json
{
  "website": { "id": "…", "organization_id": "…", "name": "…",
    "url": "https://…", "domain": "…", "business_category": null,
    "description": null, "status": "verified",
    "verified_at": "2026-12-01T…Z", "created_at": "…", "updated_at": "…" },
  "verification": { "method": "meta_tag", "status": "verified",
    "attempts": 1, "last_error": null,
    "verified_at": "2026-12-01T…Z", "expires_at": "…" },
  "pages_count": 0,
  "recent_activity": [
    { "id": "…", "action": "website.verified",
      "entity_type": "website", "entity_id": "…",
      "user_id": "…", "actor_email": "owner@example.com",
      "created_at": "…" }
  ],
  "not_available": ["audits", "dark_patterns", "journeys", "datasets", "billing"]
}
```

- `verification` is `null` when verification has never been
  started. The token is never included.
- `pages_count` is the real `website_pages` row count (0 until
  Phase 5).
- `recent_activity`: newest 10 ActivityLog rows about this website.

### `GET /organizations/{org_id}/overview`

Organisation-scoped overview. Caller must be a member (else 404);
any role may read.

```json
{
  "organization_id": "…",
  "organization_name": "Acme Corp",
  "websites": { "total": 2, "pending_verification": 1, "verified": 1,
    "verification_failed": 0, "suspended": 0, "archived": 0 },
  "members_total": 2,
  "members_by_role": { "owner": 1, "admin": 0, "analyst": 0, "viewer": 1 },
  "recent_activity": [ { "id": "…", "action": "website.created", … } ],
  "not_available": ["audits", "dark_patterns", "journeys", "datasets", "billing"]
}
```

## What the API does NOT return

No audit, dark-pattern, journey, dataset, score, trend or billing
fields. The `not_available` list names those future modules so
clients can render "not yet available" instead of guessing.
