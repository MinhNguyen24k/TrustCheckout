/** One shared key for a DFG edge, used both by the wait/skip maps
 *  built in process-mining.tsx and by every lookup in DfgDiagram.tsx.
 *  Batch #8 (2026-12-06): the page built its map with an ASCII
 *  "->" while the diagram looked keys up with a Unicode "→", so
 *  every wait lookup missed and wait mode showed "—" on every
 *  edge. Both sides must go through this function so they cannot
 *  drift apart again. Kept in lib (not exported from the component
 *  file) so oxlint's react/only-export-components stays quiet. */
export function edgeKey(from: string, to: string) {
  return `${from}→${to}`
}

export type DfgFrequencyActivity = {
  activity: string
  traces: number
}

export type DfgFrequencyEdge = {
  from_activity: string
  to_activity: string
  count: number
}

export type DfgFrequencyFilterResult<A, E> = {
  /** Activities kept, in frequency order (most traces first). */
  keptActivities: A[]
  /** Edges kept, in frequency order (highest count first). */
  keptEdges: E[]
  totalActivities: number
  totalEdges: number
}

/** Pure frequency filter for the DFG diagram (batch #23, Task 1).
 *  Both sliders filter ALL activities/edges by frequency — no
 *  funnel exemption. `activityPct`/`pathPct` are the share of the
 *  frequency-sorted list that is kept: 0% keeps only the top 1,
 *  100% keeps everything. Ties break alphabetically so the result
 *  is deterministic. Edges are only eligible when both endpoints
 *  survived the activity filter, so a dropped activity never
 *  leaves a dangling edge.
 *
 *  The funnel backbone stays readable because funnel steps/edges
 *  are the most frequent items in real data, so the top-K by
 *  frequency is the backbone first; DfgDiagram additionally lays
 *  surviving funnel steps out in funnel order (layer = funnel
 *  index). Pure and dependency-free so it can be unit-tested
 *  without React. */
export function filterDfgByFrequency<
  A extends DfgFrequencyActivity,
  E extends DfgFrequencyEdge,
>(
  activities: A[],
  edges: E[],
  activityPct: number,
  pathPct: number,
): DfgFrequencyFilterResult<A, E> {
  const clampPct = (p: number) => Math.min(100, Math.max(0, p))
  const sortedActivities = [...activities].sort(
    (a, b) => b.traces - a.traces || a.activity.localeCompare(b.activity),
  )
  const keepActivities = Math.min(
    sortedActivities.length,
    Math.max(1, Math.ceil((clampPct(activityPct) / 100) * sortedActivities.length)),
  )
  const keptActivities = sortedActivities.slice(0, keepActivities)
  const keptNames = new Set(keptActivities.map((a) => a.activity))

  const eligibleEdges = edges.filter(
    (e) => keptNames.has(e.from_activity) && keptNames.has(e.to_activity),
  )
  const sortedEdges = [...eligibleEdges].sort(
    (a, b) =>
      b.count - a.count ||
      a.from_activity.localeCompare(b.from_activity) ||
      a.to_activity.localeCompare(b.to_activity),
  )
  const keepEdges = Math.min(
    sortedEdges.length,
    Math.max(1, Math.ceil((clampPct(pathPct) / 100) * sortedEdges.length)),
  )
  const keptEdges = sortedEdges.length === 0 ? [] : sortedEdges.slice(0, keepEdges)

  return {
    keptActivities,
    keptEdges,
    totalActivities: activities.length,
    totalEdges: edges.length,
  }
}
