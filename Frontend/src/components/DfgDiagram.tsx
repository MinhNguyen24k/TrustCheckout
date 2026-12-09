import { useMemo, useState } from 'react'
import { edgeKey, filterDfgByFrequency } from '@/lib/dfg'

/** The drawable DFG diagram (batch #7, item A+D). Pure SVG from the
 *  DFG JSON the backend already returns — no new dependency, no
 *  auto-layout library: the funnel has only 5–6 steps, so nodes are
 *  layered by funnel order and centred per layer.
 *
 *  Batch #23, Task 1: both sliders filter ALL activities/edges by
 *  frequency (lib/dfg: filterDfgByFrequency) — activityPct/pathPct
 *  are the share of the frequency-sorted list kept, 0% keeps only
 *  the top 1, 100% keeps everything. There is no funnel exemption
 *  any more: the old code only filtered non-funnel activities and
 *  forced keep-at-least-1, so with the demo data (5 funnel steps +
 *  Payment Failed) dragging the slider changed nothing. The funnel
 *  backbone stays readable because funnel steps/edges are the most
 *  frequent items, so the top-K by frequency is the backbone first,
 *  and surviving funnel steps are still laid out in funnel order
 *  (layer = funnel index). The path slider defaults to 100%: with
 *  backbone edges no longer exempt, the old 20% default would hide
 *  most of the backbone in the default view. */

export type DfgDiagramActivity = {
  activity: string
  events: number
  traces: number
  start_traces: number
  end_traces: number
}

export type DfgDiagramEdge = {
  from_activity: string
  to_activity: string
  count: number
}

export type DfgWaitStats = {
  count: number
  median_seconds: number
  mean_seconds: number
  min_seconds: number
  max_seconds: number
}

export type DfgDiagramLabels = {
  modeFrequency: string
  modeWait: string
  activitySlider: string
  pathSlider: string
  showAll: string
  sliderNote: string
  /** Template with {shownActivities}/{totalActivities} and
   *  {shownEdges}/{totalEdges} placeholders, e.g. "Showing X/Y
   *  activities, A/B paths". */
  visibleCount: string
  clickHint: string
  selectedNode: string
  selectedEdge: string
  events: string
  traces: string
  count: string
  medianWait: string
  meanWait: string
  minWait: string
  maxWait: string
  skippedShare: string
  startTraces: string
  endTraces: string
  noDiagram: string
  diagramTitle: string
  duration: (seconds: number | null) => string
}

const NODE_W = 176
const H_GAP = 96
const V_GAP = 18
const PAD = 28

function truncate(text: string, max = 24) {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

/** Fill the {shownActivities}/{totalActivities}/{shownEdges}/
 *  {totalEdges} placeholders of the visibleCount label. */
function formatVisibleCount(
  template: string,
  shownActivities: number,
  totalActivities: number,
  shownEdges: number,
  totalEdges: number,
) {
  return template
    .replace('{shownActivities}', String(shownActivities))
    .replace('{totalActivities}', String(totalActivities))
    .replace('{shownEdges}', String(shownEdges))
    .replace('{totalEdges}', String(totalEdges))
}

/** Interpolate slate → red by waiting time (0 = fastest, 1 = slowest). */
function waitColor(t: number) {
  const r = Math.round(148 + (220 - 148) * t)
  const g = Math.round(163 + (38 - 163) * t)
  const b = Math.round(184 + (38 - 184) * t)
  return `rgb(${r}, ${g}, ${b})`
}

type NodeGeom = {
  activity: string
  layer: number
  x: number
  y: number
  w: number
  h: number
  events: number
  traces: number
  start_traces: number
  end_traces: number
}

type EdgeGeom = {
  from: string
  to: string
  count: number
  path: string
  labelX: number
  labelY: number
  selfLoop: boolean
  backward: boolean
}

export function DfgDiagram({
  activities,
  edges,
  funnelSteps,
  waitByEdge,
  skippedShareByActivity,
  highlightPath = null,
  labels,
}: {
  activities: DfgDiagramActivity[]
  edges: DfgDiagramEdge[]
  funnelSteps: string[]
  waitByEdge: Record<string, DfgWaitStats>
  skippedShareByActivity: Record<string, number>
  highlightPath?: string[] | null
  labels: DfgDiagramLabels
}) {
  const [mode, setMode] = useState<'frequency' | 'wait'>('frequency')
  const [activityPct, setActivityPct] = useState(70)
  // 100%: with no backbone exemption any more, a lower default
  // would hide most of the backbone in the default view.
  const [pathPct, setPathPct] = useState(100)
  const [selected, setSelected] = useState<
    | { kind: 'node'; activity: string }
    | { kind: 'edge'; from: string; to: string }
    | null
  >(null)

  const funnelIndex = useMemo(() => {
    const map = new Map<string, number>()
    funnelSteps.forEach((step, i) => map.set(step, i))
    return map
  }, [funnelSteps])

  const layout = useMemo(() => {
    if (activities.length === 0) return null
    const maxEvents = Math.max(...activities.map((a) => a.events), 1)
    const maxCount = Math.max(...edges.map((e) => e.count), 1)
    const maxMedian = Math.max(
      ...Object.values(waitByEdge).map((w) => w.median_seconds),
      1,
    )

    // --- filtering: BOTH sliders filter ALL activities/edges by
    // frequency (batch #23, Task 1). The funnel backbone survives
    // because it is the most frequent part of the data, and the
    // layering below still orders surviving funnel steps by funnel
    // index. See lib/dfg: filterDfgByFrequency.
    const filtered = filterDfgByFrequency(activities, edges, activityPct, pathPct)
    const keptActivities = new Set(filtered.keptActivities.map((a) => a.activity))
    const keptEdges = filtered.keptEdges
    const visibleActivities = activities.filter((a) => keptActivities.has(a.activity))

    // --- layers: canonical index, otherwise one past the latest predecessor ---
    const layer = new Map<string, number>()
    for (const a of visibleActivities) {
      if (funnelIndex.has(a.activity)) layer.set(a.activity, funnelIndex.get(a.activity)!)
    }
    for (let round = 0; round < visibleActivities.length; round++) {
      let changed = false
      for (const a of visibleActivities) {
        if (layer.has(a.activity)) continue
        const preds = keptEdges.filter((e) => e.to_activity === a.activity)
        if (preds.length === 0) {
          // A start activity with no incoming edge belongs in layer 0.
          layer.set(a.activity, 0)
          changed = true
          continue
        }
        const known = preds
          .map((e) => layer.get(e.from_activity))
          .filter((v): v is number => v !== undefined)
        if (known.length > 0) {
          layer.set(a.activity, Math.max(...known) + 1)
          changed = true
        }
      }
      if (!changed) break
    }
    const maxLayer = Math.max(...[...layer.values()], 0)
    for (const a of visibleActivities) {
      if (!layer.has(a.activity)) layer.set(a.activity, maxLayer + 1)
    }
    const layerCount = Math.max(...[...layer.values()], 0) + 1

    // --- geometry ---
    const byLayer = new Map<number, DfgDiagramActivity[]>()
    for (const a of visibleActivities) {
      const l = layer.get(a.activity) ?? 0
      if (!byLayer.has(l)) byLayer.set(l, [])
      byLayer.get(l)!.push(a)
    }
    for (const list of byLayer.values()) {
      list.sort((a, b) => b.traces - a.traces || a.activity.localeCompare(b.activity))
    }
    const nodeHeight = (a: DfgDiagramActivity) =>
      48 + Math.round(16 * (a.events / maxEvents))
    const layerHeights = new Map<number, number>()
    for (const [l, list] of byLayer) {
      layerHeights.set(
        l,
        list.reduce((sum, a) => sum + nodeHeight(a), 0) + V_GAP * (list.length - 1),
      )
    }
    const diagramH = Math.max(...[...layerHeights.values()], 0)
    const nodes = new Map<string, NodeGeom>()
    for (const [l, list] of byLayer) {
      const x = PAD + l * (NODE_W + H_GAP)
      let y = PAD + 18 + (diagramH - (layerHeights.get(l) ?? 0)) / 2
      for (const a of list) {
        const h = nodeHeight(a)
        nodes.set(a.activity, {
          activity: a.activity,
          layer: l,
          x,
          y,
          w: NODE_W,
          h,
          events: a.events,
          traces: a.traces,
          start_traces: a.start_traces,
          end_traces: a.end_traces,
        })
        y += h + V_GAP
      }
    }
    const width = PAD * 2 + layerCount * NODE_W + (layerCount - 1) * H_GAP
    const height = PAD * 2 + 18 + diagramH + 56

    const edgeGeoms: EdgeGeom[] = keptEdges.map((e) => {
      const src = nodes.get(e.from_activity)
      const dst = nodes.get(e.to_activity)
      if (!src || !dst) return null
      if (e.from_activity === e.to_activity) {
        // Self-loop: a small arc above the node.
        const cx = src.x + src.w / 2
        const top = src.y - 14
        return {
          from: e.from_activity,
          to: e.to_activity,
          count: e.count,
          path: `M ${cx - 26} ${top} C ${cx - 26} ${top - 18}, ${cx + 26} ${top - 18}, ${cx + 26} ${top}`,
          labelX: cx,
          labelY: top - 22,
          selfLoop: true,
          backward: false,
        }
      }
      const x1 = src.x + src.w
      const y1 = src.y + src.h / 2
      const x2 = dst.x
      const y2 = dst.y + dst.h / 2
      if (dst.layer <= src.layer) {
        // Backward edge: route below the diagram.
        const dip = height - 14
        return {
          from: e.from_activity,
          to: e.to_activity,
          count: e.count,
          path: `M ${x1} ${y1} C ${x1 + 34} ${dip}, ${x2 - 34} ${dip}, ${x2} ${y2}`,
          labelX: (x1 + x2) / 2,
          labelY: dip - 6,
          selfLoop: false,
          backward: true,
        }
      }
      const c1x = x1 + 52
      const c2x = x2 - 52
      return {
        from: e.from_activity,
        to: e.to_activity,
        count: e.count,
        path: `M ${x1} ${y1} C ${c1x} ${y1}, ${c2x} ${y2}, ${x2} ${y2}`,
        labelX: (x1 + x2) / 2,
        labelY: (y1 + y2) / 2 - 6,
        selfLoop: false,
        backward: false,
      }
    }).filter((e): e is EdgeGeom => e !== null)

    return {
      nodes,
      edgeGeoms,
      width,
      height,
      maxCount,
      maxMedian,
      shownActivities: visibleActivities.length,
      totalActivities: filtered.totalActivities,
      shownEdges: keptEdges.length,
      totalEdges: filtered.totalEdges,
    }
  }, [activities, edges, funnelIndex, waitByEdge, activityPct, pathPct])

  const highlightSet = useMemo(() => {
    if (!highlightPath || highlightPath.length === 0) return null
    const edgeSet = new Set<string>()
    for (let i = 0; i < highlightPath.length - 1; i++) {
      edgeSet.add(edgeKey(highlightPath[i], highlightPath[i + 1]))
    }
    return { nodes: new Set(highlightPath), edges: edgeSet }
  }, [highlightPath])

  if (!layout || layout.nodes.size === 0) {
    return <p className="text-sm text-muted-foreground">{labels.noDiagram}</p>
  }

  const selectedNode = selected?.kind === 'node' ? layout.nodes.get(selected.activity) : undefined
  const selectedEdge =
    selected?.kind === 'edge'
      ? layout.edgeGeoms.find(
          (e) => e.from === selected.from && e.to === selected.to,
        )
      : undefined
  const selectedEdgeWait = selectedEdge
    ? waitByEdge[edgeKey(selectedEdge.from, selectedEdge.to)]
    : undefined

  const edgeStroke = (e: EdgeGeom) => {
    if (highlightSet) {
      return highlightSet.edges.has(edgeKey(e.from, e.to)) ? '#d97706' : 'var(--muted-foreground)'
    }
    if (mode === 'wait') {
      const wait = waitByEdge[edgeKey(e.from, e.to)]
      const t = wait ? wait.median_seconds / layout.maxMedian : 0
      return waitColor(t)
    }
    return 'var(--teal)'
  }
  const edgeOpacity = (e: EdgeGeom) => {
    if (highlightSet && !highlightSet.edges.has(edgeKey(e.from, e.to))) return 0.25
    if (mode === 'wait') return 0.9
    return 0.35 + 0.65 * (e.count / layout.maxCount)
  }
  const edgeWidth = (e: EdgeGeom) => {
    const base = 1 + 4 * (e.count / layout.maxCount)
    if (highlightSet?.edges.has(edgeKey(e.from, e.to))) return base + 1.5
    return base
  }
  const edgeLabel = (e: EdgeGeom) => {
    if (mode === 'wait') {
      const wait = waitByEdge[edgeKey(e.from, e.to)]
      return wait ? labels.duration(wait.median_seconds) : '—'
    }
    return String(e.count)
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-4">
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setMode('frequency')}
            className={
              mode === 'frequency'
                ? 'rounded-md bg-teal px-3 py-1.5 text-sm font-medium text-white'
                : 'rounded-md border px-3 py-1.5 text-sm font-medium'
            }
          >
            {labels.modeFrequency}
          </button>
          <button
            type="button"
            onClick={() => setMode('wait')}
            className={
              mode === 'wait'
                ? 'rounded-md bg-teal px-3 py-1.5 text-sm font-medium text-white'
                : 'rounded-md border px-3 py-1.5 text-sm font-medium'
            }
          >
            {labels.modeWait}
          </button>
        </div>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">{labels.activitySlider}</span>
          <input
            type="range"
            min={0}
            max={100}
            value={activityPct}
            onChange={(e) => setActivityPct(Number(e.target.value))}
            className="w-32 accent-teal-700"
            aria-label={labels.activitySlider}
          />
          <span className="w-10 font-medium">{activityPct}%</span>
        </label>
        <label className="flex items-center gap-2 text-sm">
          <span className="text-muted-foreground">{labels.pathSlider}</span>
          <input
            type="range"
            min={0}
            max={100}
            value={pathPct}
            onChange={(e) => setPathPct(Number(e.target.value))}
            className="w-32 accent-teal-700"
            aria-label={labels.pathSlider}
          />
          <span className="w-10 font-medium">{pathPct}%</span>
        </label>
        <button
          type="button"
          onClick={() => {
            setActivityPct(100)
            setPathPct(100)
          }}
          className="rounded-md border px-3 py-1.5 text-sm font-medium"
        >
          {labels.showAll}
        </button>
      </div>
      <p className="text-xs text-muted-foreground">
        {labels.sliderNote} {labels.clickHint}
      </p>
      <p className="text-xs font-medium" aria-live="polite">
        {formatVisibleCount(
          labels.visibleCount,
          layout.shownActivities,
          layout.totalActivities,
          layout.shownEdges,
          layout.totalEdges,
        )}
      </p>

      <div className="overflow-x-auto rounded-md border bg-card p-2">
        <svg
          width={layout.width}
          height={layout.height}
          role="img"
          aria-label={labels.diagramTitle}
          className="block"
        >
          <defs>
            <marker
              id="dfg-arrow"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" style={{ fill: 'var(--muted-foreground)' }} />
            </marker>
            <marker
              id="dfg-arrow-highlight"
              viewBox="0 0 10 10"
              refX="9"
              refY="5"
              markerWidth="7"
              markerHeight="7"
              orient="auto-start-reverse"
            >
              <path d="M 0 0 L 10 5 L 0 10 z" fill="#d97706" />
            </marker>
          </defs>
          {layout.edgeGeoms.map((e) => {
            const isHighlighted = highlightSet?.edges.has(edgeKey(e.from, e.to)) ?? false
            const dimmed = highlightSet !== null && !isHighlighted
            return (
              <g key={`${e.from}→${e.to}`} opacity={dimmed ? 0.25 : 1}>
                <path
                  d={e.path}
                  fill="none"
                  stroke={edgeStroke(e)}
                  strokeWidth={edgeWidth(e)}
                  strokeOpacity={edgeOpacity(e)}
                  markerEnd={
                    e.selfLoop
                      ? undefined
                      : `url(#${isHighlighted ? 'dfg-arrow-highlight' : 'dfg-arrow'})`
                  }
                  onClick={() => setSelected({ kind: 'edge', from: e.from, to: e.to })}
                  className="cursor-pointer"
                >
                  <title>{`${e.from} → ${e.to}: ${e.count}`}</title>
                </path>
                <text
                  x={e.labelX}
                  y={e.labelY}
                  textAnchor="middle"
                  fontSize={11}
                  fontWeight={600}
                  style={{
                    fill: 'var(--foreground)',
                    paintOrder: 'stroke',
                    stroke: 'var(--card)',
                    strokeWidth: 3,
                  }}
                >
                  {edgeLabel(e)}
                </text>
              </g>
            )
          })}
          {[...layout.nodes.values()].map((n) => {
            const skip = skippedShareByActivity[n.activity]
            const isHighlighted = highlightSet?.nodes.has(n.activity) ?? false
            const dimmed = highlightSet !== null && !isHighlighted
            const isSelected = selected?.kind === 'node' && selected.activity === n.activity
            return (
              <g
                key={n.activity}
                opacity={dimmed ? 0.35 : 1}
                onClick={() => setSelected({ kind: 'node', activity: n.activity })}
                className="cursor-pointer"
              >
                <title>{n.activity}</title>
                <rect
                  x={n.x}
                  y={n.y}
                  width={n.w}
                  height={n.h}
                  rx={8}
                  style={{
                    fill: 'var(--card)',
                    stroke: isSelected || isHighlighted ? '#d97706' : 'var(--border)',
                    strokeWidth: isSelected || isHighlighted ? 2.5 : 1.5,
                  }}
                />
                <text
                  x={n.x + n.w / 2}
                  y={n.y + 20}
                  textAnchor="middle"
                  fontSize={12}
                  fontWeight={700}
                  style={{ fill: 'var(--foreground)' }}
                >
                  {truncate(n.activity)}
                </text>
                <text
                  x={n.x + n.w / 2}
                  y={n.y + 36}
                  textAnchor="middle"
                  fontSize={11}
                  style={{ fill: 'var(--muted-foreground)' }}
                >
                  {n.traces} {labels.traces.toLowerCase()} · {n.events} {labels.events.toLowerCase()}
                </text>
                {skip !== undefined && skip > 0 ? (
                  <text
                    x={n.x + n.w / 2}
                    y={n.y + 50}
                    textAnchor="middle"
                    fontSize={11}
                    fontWeight={600}
                    style={{ fill: '#dc2626' }}
                  >
                    {labels.skippedShare}: {(skip * 100).toFixed(0)}%
                  </text>
                ) : null}
              </g>
            )
          })}
        </svg>
      </div>

      {selectedNode ? (
        <div className="rounded-md border p-3 text-sm">
          <p className="mb-1 font-medium">
            {labels.selectedNode}: {selectedNode.activity}
          </p>
          <p className="text-muted-foreground">
            {labels.events}: {selectedNode.events} · {labels.traces}: {selectedNode.traces} ·{' '}
            {labels.startTraces}: {selectedNode.start_traces} · {labels.endTraces}:{' '}
            {selectedNode.end_traces}
            {(() => {
              const skip = skippedShareByActivity[selectedNode.activity]
              return skip !== undefined && skip > 0
                ? ` · ${labels.skippedShare}: ${(skip * 100).toFixed(1)}%`
                : ''
            })()}
          </p>
        </div>
      ) : null}
      {selectedEdge ? (
        <div className="rounded-md border p-3 text-sm">
          <p className="mb-1 font-medium">
            {labels.selectedEdge}: {selectedEdge.from} → {selectedEdge.to}
          </p>
          <p className="text-muted-foreground">
            {labels.count}: {selectedEdge.count}
            {selectedEdgeWait
              ? ` · ${labels.medianWait}: ${labels.duration(selectedEdgeWait.median_seconds)} · ${labels.meanWait}: ${labels.duration(selectedEdgeWait.mean_seconds)} · ${labels.minWait}: ${labels.duration(selectedEdgeWait.min_seconds)} · ${labels.maxWait}: ${labels.duration(selectedEdgeWait.max_seconds)}`
              : ''}
          </p>
        </div>
      ) : null}
    </div>
  )
}
