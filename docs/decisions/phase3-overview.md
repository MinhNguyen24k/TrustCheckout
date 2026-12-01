# Decision record — Phase 3 Business Overview

## What counts as a KPI in Phase 3

Only aggregates over rows that really exist:

- Website counts by status: `COUNT(*)` over `websites` grouped by
  `status`, scoped to one organisation.
- Member counts by role: `COUNT(*)` over `organization_members`
  grouped by `role`.
- `pages_count`: `COUNT(*)` over `website_pages` for one website.
  It is 0 until the Phase 5 audit worker populates that table;
  the UI says "no pages collected yet" instead of presenting 0 as
  a measurement.
- Recent activity: the newest 10 rows of the append-only
  `activity_logs` table, scoped to the organisation (org overview)
  or to one website (`entity_type = 'website'` and the website's
  id). The actor's email is resolved by an outer join and is null
  when the user no longer exists.

## What is deliberately NOT reported

Audits, dark patterns, journeys, datasets, scores, trends,
billing. These modules do not exist yet, so the API does not
return fields for them at all. Both overview responses instead
carry `not_available: ["audits", "dark_patterns", "journeys",
"datasets", "billing"]` — stable keys the frontend renders as an
explicit "not yet available" list. Rationale: a missing field can
be mistaken for an oversight; an explicit list is a promise about
what comes later, and it can never be read as a zero measurement.

## Scope of the overview

- Website overview is per selected website (the Phase 2 website
  selection in the org store). Organisation overview is per
  organisation. There is no cross-organisation or global overview:
  tenant isolation forbids it.
- No new tables, no migration. Phase 3 reads Phase 2 tables only.

## Permissions

Read-only for every role. `websites:read` and
`organizations:read` are already granted to Owner, Admin, Analyst
and Viewer, so no permission-map change was needed. Tenant
isolation is enforced before any data is read: a non-member gets
404 (indistinguishable from a missing resource), an
unauthenticated caller gets 401.

## Frontend presentation

- One new route, `/overview`, reusing the Phase 2 selection
  context. When no website is selected the page still shows the
  organisation overview and an empty state prompting the user to
  pick a website — it never invents a default website.
- Activity actions are translated with the `overview.activity.*`
  keys; an unknown future action falls back to the raw action
  string instead of crashing.
- No charts in Phase 3: with only counts and activity lists, a
  chart would imply a time series that does not exist yet.
