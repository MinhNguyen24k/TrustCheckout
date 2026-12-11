# Phase 7 decisions — Customer Journey Analytics (2026-12-01)

Decisions actually made while implementing Phase 7 (Workflow 6:
Customer Journey Analytics). No Phase 1–6 behaviour was changed
except the permission map (below), the overview's `customer_journey`
module (now a real count of sessions), and the app version
(`0.5.0` → `0.7.0`).

## No new table, no migration, no cache

- **Chosen: compute on demand from the stored events.** Every
  journey request re-reads the `events` rows in scope and
  sessionizes + funnels them in Python. There is no `funnel`,
  `journey` or `session` table and no Alembic migration in this
  phase (head stays at `0005_phase6`).
- **Why:** a funnel is a pure function of (dataset, date range,
  session timeout). Caching it would add a second source of truth
  that can go stale when a dataset is deleted or re-imported, and
  the datasets in scope for this project (Phase 4 caps imports at
  100,000 rows) are small enough to recompute per request. The
  response carries `computed_at` and the full scope, so any number
  can be reproduced by re-running the same request.
- **When to revisit:** if a dataset grows past the point where a
  full scan is slow, the seam is `journey_service.compute_journey`
  — add a computed-funnel table keyed by
  (website_id, dataset_id, start, end, timeout_minutes) there, and
  invalidate it on dataset delete. Do not add the table before the
  slowness is measured.

## Sessionization: per case, 30-minute inactivity timeout

- **Chosen:** group by `case_id`, order by (timestamp, event_id),
  start a new session when the gap since the previous event in the
  same case *exceeds* the timeout. Default 30 minutes
  (`JOURNEY_SESSION_TIMEOUT_MINUTES`, overridable per request
  `session_timeout_minutes`, 1–1440). A gap of exactly the timeout
  stays in the same session.
- **Why 30 minutes:** it is the conventional web-analytics session
  timeout (the same value Google Analytics used by default), so a
  reader of the report does not need a new convention explained.
  It is a default, not a law — the per-request override exists
  precisely because a checkout flow with long deliberation (e.g.
  B2B quotes) may need a longer window, and the tests pin both the
  default and a 180-minute override.
- **Sessions never span cases.** `case_id` is the grouping key from
  the import; two cases with interleaved timestamps are two
  journeys, even if they belong to the same person (the import
  never promises that `case_id` is a person — see the master
  prompt, Workflow 5).
- **Sessions are computed within the requested scope.** The date
  filter applies to *events*, not to sessions: a session that
  straddles the `start`/`end` boundary is truncated to the events
  inside the range, and its funnel position is computed from those
  events only. This is documented on the endpoint because the
  alternative (include whole sessions that touch the range) would
  silently count events outside the range the caller asked for.

## Ordered funnel, not per-activity counts

- **Chosen:** a session counts for a funnel step only if it reached
  every previous step earlier in the same session (first occurrence
  of each step, in timestamp order). Duplicate events for one step
  count once per session.
- **Why ordered:** the funnel answers "how far did visitors get
  *through the checkout*", and a visitor who reaches Order
  Completed without ever Adding to Cart did not travel through the
  checkout — they took another path (direct order link, phone
  order recorded as an event, a data error). Counting them in the
  middle steps would inflate the funnel and hide exactly the
  anomaly a funnel is meant to surface.
- **The skipped-step sessions are not hidden:** `activity_counts`
  is unordered (sessions containing each activity at least once,
  plus the raw event count), so a jump straight to Order Completed
  shows up there, and the difference between `activity_counts`
  and the funnel is itself a signal. The funnel response states
  the rule in `funnel_definition.note` so the two numbers are
  never mistaken for each other.
- **Ties:** two events with the same timestamp are ordered by
  `event_id`, so the computation is deterministic on every
  database, not only on PostgreSQL.

## Rates and medians: null, never 0, when there is no denominator

- A conversion or drop-off rate whose denominator is 0 is `null`,
  not 0 — an empty scope has no conversion rate, and 0% would
  claim a measurement that was never made. The same applies to
  every median (no qualifying session → `null`) and to
  `top_abandonment_step` (no drop-off → `null`).
- Medians are `statistics.median` over seconds between the *first*
  occurrences of the two steps, over the sessions that reached both
  steps in order. `median_checkout_duration_seconds` is Checkout
  Started → Order Completed over completed sessions only.
- **Batch 26.77:** `median_session_duration_seconds` covers only
  sessions with at least two events, with `measured_sessions` and
  `single_event_sessions` exposing the basis. A single-event
  session has no measurable duration, and 30-minute splitting
  isolates post-purchase events hours or days apart, so the old
  all-session median read 0 seconds live. Funnel counts,
  conversion, checkout median and time-between-steps are unchanged;
  stored report snapshots keep their original values.
- `top_abandonment_step` is the earliest step on a tie, so the
  answer is deterministic (the 10-case fixture has a 2-session
  drop-off at every step, and the answer is "Added to Cart").

## Permissions and scope

- **New permission `journey.read`, granted to every role**
  (Owner / Admin / Analyst / Viewer). Journey analytics is
  read-only — there is nothing to write — so a Viewer may read it,
  like the overview and the dataset event lists.
- Scope is enforced the same way as Phase 4: the website must
  belong to the org, and a `dataset_id` must belong to that org
  *and* that website, otherwise 404. A dataset from another org
  is 404, never 403, so its existence is not leaked.
- The dataset-scoped endpoints (`/datasets/{id}/journey/*`) are
  the same computation with the dataset fixed; they exist so a
  client that already has a dataset does not have to look up its
  website first.

## What Phase 7 does not do

- **No journey visualization data beyond sessions + funnel.**
  The sessions endpoint returns each session's activity sequence,
  duration and funnel position — enough for a frontend funnel
  chart and a session list. A Sankey / path explorer is a
  frontend concern and is not in this phase.
- **No process mining.** Variants, directly-follows graphs and
  bottlenecks are Phase 8; they read the same events, and the
  sessionization here is deliberately *not* shared with Phase 8
  yet — Phase 8 may need different grouping (by case, no timeout
  split), and sharing a function now would couple the two
  definitions.
- **No risk input yet.** Phase 9 will consume the funnel metrics
  (notably the drop-off rates); it should call
  `journey_service.compute_journey` rather than duplicating the
  funnel logic.

## Journey overall-conversion fallback (2026-12-05)

The "Tỷ lệ chuyển đổi tổng thể" summary card showed "—" on real
data: the frontend read top-level `overall_conversion`, but the
backend carries it only per funnel step. `normalizeFunnel` now
falls back to the last step's `overall_conversion` (demo fixture:
funnel [10,7,5,3,2] → 20%).
