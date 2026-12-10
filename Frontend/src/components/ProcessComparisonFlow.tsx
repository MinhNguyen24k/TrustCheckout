import { useId, useMemo, useState } from 'react'
import type {
  ProcessComparisonActualStep,
  ProcessComparisonIssue,
  ProcessComparisonStandardStep,
  ProcessComparisonTransition,
} from '@/lib/types'

/**
 * Compact standard-vs-actual flowcharts for the Premium tab
 * (batch 26.61). Standard = linear flowchart in declared order.
 * Actual = directed graph from real transitions, with backward
 * and repeat/self-loop edges routed visibly. No sliders: every
 * real transition is shown.
 */

export type ComparisonFlowLabels = {
  standardTitle: string
  actualTitle: string
  noStandard: string
  noEvents: string
  notInActual: string
  unexpected: string
  darkPattern: string
  slaBreach: string
  bottleneck: string
  backward: string
  repeat: string
  nonStandard: string
  sla: string
  cost: string
  owner: string
  noOwner: string
  reached: string
  notContinue: string
  clickHint: string
  selectedStep: string
  selectedTransition: string
  transitionCount: string
  medianWait: string
  shareWait: string
  legend: string
}

const NODE_W = 228
const NODE_H = 108
const H_GAP = 144
const V_GAP = 44
const PAD = 32
const TOP_RESERVE = 68
const BOTTOM_RESERVE = 118

function truncate(text: string, max = 30) {
  return text.length > max ? `${text.slice(0, max - 1)}…` : text
}

/** Wrap a step name onto at most two short lines so it can never
 *  spill outside its node, however long the declared name is. */
function wrapTitle(text: string, maxChars = 28): string[] {
  const words = text.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return ['']
  const lines: string[] = []
  let current = ''
  for (const word of words) {
    const next = current ? `${current} ${word}` : word
    if (next.length <= maxChars || current === '') {
      current = next
    } else {
      lines.push(current)
      current = word
      if (lines.length === 2) break
    }
  }
  if (lines.length < 2 && current) lines.push(current)
  return lines.slice(0, 2).map((line, i, arr) =>
    i === arr.length - 1 && line.length > maxChars
      ? truncate(line, maxChars)
      : line,
  )
}

/** Rough rendered width of an 11px semibold SVG label, used to
 *  size the halo behind edge labels. */
function labelWidth(text: string) {
  return Math.ceil(text.length * 6.6) + 14
}

type NodeGeom = {
  step: ProcessComparisonActualStep
  x: number
  y: number
  rank: number
}

export function ProcessComparisonFlow({
  standardSteps,
  actualSteps,
  transitions,
  issues,
  hasStandard,
  hasEvents,
  act,
  ownerName,
  fmtDuration,
  fmtVnd,
  pct,
  labels,
}: {
  standardSteps: ProcessComparisonStandardStep[]
  actualSteps: ProcessComparisonActualStep[]
  transitions: ProcessComparisonTransition[]
  issues: ProcessComparisonIssue[]
  hasStandard: boolean
  hasEvents: boolean
  act: (activity: string) => string
  ownerName: (userId: string | null) => string | null
  fmtDuration: (seconds: number) => string
  fmtVnd: (value: number) => string
  pct: (value: number | null | undefined) => string
  labels: ComparisonFlowLabels
}) {
  const markerId = useId().replace(/[^a-zA-Z0-9]/g, '')
  const [selected, setSelected] = useState<
    | { kind: 'step'; activity: string }
    | { kind: 'transition'; from: string; to: string }
    | null
  >(null)

  const darkActivities = useMemo(
    () =>
      new Set(
        issues
          .filter((i) => i.type === 'dark_pattern_drop' && i.activity)
          .map((i) => i.activity as string),
      ),
    [issues],
  )
  const slaActivities = useMemo(
    () =>
      new Set(
        issues
          .filter((i) => i.type === 'sla_breach' && i.activity)
          .map((i) => i.activity as string),
      ),
    [issues],
  )
  const bottleneckKeys = useMemo(
    () =>
      new Set(
        issues
          .filter((i) => i.type === 'bottleneck' && i.from_activity && i.to_activity)
          .map((i) => `${i.from_activity}→${i.to_activity}`),
      ),
    [issues],
  )
  const actualSet = useMemo(
    () => new Set(actualSteps.map((s) => s.activity)),
    [actualSteps],
  )

  const layout = useMemo(() => {
    if (actualSteps.length === 0) return null
    // Rank: standard order when known; unexpected steps sit between
    // their known neighbours so branches/backtracks stay readable.
    const rank = new Map<string, number>()
    for (const s of actualSteps) {
      if (s.standard_order !== null) rank.set(s.activity, s.standard_order)
    }
    for (let round = 0; round < actualSteps.length; round++) {
      let changed = false
      for (const s of actualSteps) {
        if (rank.has(s.activity)) continue
        const neighbours: number[] = []
        for (const t of transitions) {
          if (t.to_activity === s.activity && rank.has(t.from_activity)) {
            neighbours.push((rank.get(t.from_activity) as number) + 0.5)
          }
          if (t.from_activity === s.activity && rank.has(t.to_activity)) {
            neighbours.push((rank.get(t.to_activity) as number) - 0.5)
          }
        }
        if (neighbours.length > 0) {
          rank.set(
            s.activity,
            neighbours.reduce((a, b) => a + b, 0) / neighbours.length,
          )
          changed = true
        }
      }
      if (!changed) break
    }
    const maxRank = Math.max(...[...rank.values()], 0)
    actualSteps.forEach((s, i) => {
      if (!rank.has(s.activity)) rank.set(s.activity, maxRank + 1 + i * 0.01)
    })
    const ranks = [...new Set([...rank.values()])].sort((a, b) => a - b)
    const column = new Map(ranks.map((r, i) => [r, i]))
    const byColumn = new Map<number, ProcessComparisonActualStep[]>()
    for (const s of actualSteps) {
      const c = column.get(rank.get(s.activity) as number) as number
      if (!byColumn.has(c)) byColumn.set(c, [])
      ;(byColumn.get(c) as ProcessComparisonActualStep[]).push(s)
    }
    const maxRows = Math.max(...[...byColumn.values()].map((l) => l.length), 1)
    const diagramH = maxRows * NODE_H + (maxRows - 1) * V_GAP
    const nodes = new Map<string, NodeGeom>()
    for (const [c, list] of byColumn) {
      const listH = list.length * NODE_H + (list.length - 1) * V_GAP
      list.forEach((step, i) => {
        nodes.set(step.activity, {
          step,
          x: PAD + c * (NODE_W + H_GAP),
          y: PAD + TOP_RESERVE + (diagramH - listH) / 2 + i * (NODE_H + V_GAP),
          rank: rank.get(step.activity) as number,
        })
      })
    }
    const width = PAD * 2 + ranks.length * NODE_W + (ranks.length - 1) * H_GAP
    const height = PAD * 2 + TOP_RESERVE + diagramH + BOTTOM_RESERVE
    return { nodes, width, height }
  }, [actualSteps, transitions])

  const selectedStep =
    selected?.kind === 'step'
      ? actualSteps.find((s) => s.activity === selected.activity)
      : undefined
  const selectedTransition =
    selected?.kind === 'transition'
      ? transitions.find(
          (t) => t.from_activity === selected.from && t.to_activity === selected.to,
        )
      : undefined

  const sortedStandard = [...standardSteps].sort((a, b) => a.sort_order - b.sort_order)

  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="min-w-0">
        <h3 className="mb-2 font-medium">{labels.standardTitle}</h3>
        {!hasStandard ? (
          <p className="rounded-md border p-3 text-sm text-muted-foreground">
            {labels.noStandard}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border bg-card p-3">
            <ol className="mx-auto w-fit min-w-64">
              {sortedStandard.map((step, i) => (
                <li key={step.activity}>
                  <div
                    className={`rounded-md border-2 p-3 text-center ${
                      hasEvents && !actualSet.has(step.activity)
                        ? 'border-amber-500/70 bg-amber-500/5'
                        : 'border-teal-700/50'
                    }`}
                    title={act(step.activity)}
                  >
                    <p className="font-medium">
                      {i + 1}. {truncate(act(step.activity), 34)}
                    </p>
                    {hasEvents && !actualSet.has(step.activity) ? (
                      <p className="mt-1 text-xs font-semibold text-amber-700 dark:text-amber-400">
                        {labels.notInActual}
                      </p>
                    ) : null}
                    <p className="mt-1 text-xs text-muted-foreground">
                      {labels.sla}:{' '}
                      {step.sla_minutes === null
                        ? '—'
                        : fmtDuration(step.sla_minutes * 60)}
                      {' · '}
                      {labels.cost}:{' '}
                      {step.cost_per_case === null
                        ? '—'
                        : fmtVnd(Math.round(step.cost_per_case))}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {labels.owner}: {ownerName(step.owner_user_id) ?? labels.noOwner}
                    </p>
                  </div>
                  {i < sortedStandard.length - 1 ? (
                    <div aria-hidden className="flex flex-col items-center">
                      <span className="h-5 w-0.5 bg-muted-foreground/60" />
                      <span className="-mt-1 text-xs leading-none text-muted-foreground">
                        ▼
                      </span>
                    </div>
                  ) : null}
                </li>
              ))}
            </ol>
          </div>
        )}
      </div>

      <div className="min-w-0">
        <h3 className="mb-2 font-medium">{labels.actualTitle}</h3>
        {!hasEvents || !layout ? (
          <p className="rounded-md border p-3 text-sm text-muted-foreground">
            {labels.noEvents}
          </p>
        ) : (
          <>
            <div className="overflow-x-auto rounded-md border bg-card p-2">
              <svg
                width={layout.width}
                height={layout.height}
                role="img"
                aria-label={labels.actualTitle}
                className="block"
              >
                <defs>
                  {[
                    ['arrow', 'var(--muted-foreground)'],
                    ['arrow-back', '#d97706'],
                    ['arrow-bottleneck', '#dc2626'],
                  ].map(([name, fill]) => (
                    <marker
                      key={name}
                      id={`${markerId}-${name}`}
                      viewBox="0 0 10 10"
                      refX="9"
                      refY="5"
                      markerWidth="7"
                      markerHeight="7"
                      orient="auto-start-reverse"
                    >
                      <path d="M 0 0 L 10 5 L 0 10 z" style={{ fill }} />
                    </marker>
                  ))}
                </defs>
                {transitions.map((t, idx) => {
                  const src = layout.nodes.get(t.from_activity)
                  const dst = layout.nodes.get(t.to_activity)
                  if (!src || !dst) return null
                  const isBottleneck = bottleneckKeys.has(
                    `${t.from_activity}→${t.to_activity}`,
                  )
                  const stroke = isBottleneck
                    ? '#dc2626'
                    : t.is_backward || t.is_repeat
                      ? '#d97706'
                      : 'var(--teal)'
                  const marker = isBottleneck
                    ? 'arrow-bottleneck'
                    : t.is_backward || t.is_repeat
                      ? 'arrow-back'
                      : 'arrow'
                  let path: string
                  let labelX: number
                  let labelY: number
                  if (t.from_activity === t.to_activity) {
                    const cx = src.x + NODE_W / 2
                    const top = src.y - 6
                    path = `M ${cx - 34} ${top} C ${cx - 38} ${top - 42}, ${cx + 38} ${top - 42}, ${cx + 34} ${top}`
                    labelX = cx
                    labelY = top - 48
                  } else if (dst.rank <= src.rank) {
                    const x1 = src.x + NODE_W / 2
                    const y1 = src.y + NODE_H
                    const x2 = dst.x + NODE_W / 2
                    const y2 = dst.y + NODE_H
                    // Separate lanes under the nodes keep backward /
                    // repeat labels clear of node text and each other.
                    const dip = layout.height - 26 - (idx % 4) * 24
                    path = `M ${x1} ${y1} C ${x1} ${dip}, ${x2} ${dip}, ${x2} ${y2 + 4}`
                    labelX = (x1 + x2) / 2
                    labelY = dip - 6
                  } else if (dst.x - (src.x + NODE_W) > H_GAP + 1) {
                    // Forward edge skipping a column: arc above the
                    // nodes instead of crossing the node between them.
                    const x1 = src.x + NODE_W
                    const y1 = src.y + NODE_H / 2
                    const x2 = dst.x
                    const y2 = dst.y + NODE_H / 2
                    const arcY = Math.min(src.y, dst.y) - 30 - (idx % 3) * 18
                    path = `M ${x1} ${y1} C ${x1 + 56} ${arcY}, ${x2 - 56} ${arcY}, ${x2} ${y2}`
                    labelX = (x1 + x2) / 2
                    labelY = arcY + 16
                  } else {
                    const x1 = src.x + NODE_W
                    const y1 = src.y + NODE_H / 2
                    const x2 = dst.x
                    const y2 = dst.y + NODE_H / 2
                    path = `M ${x1} ${y1} C ${x1 + 52} ${y1}, ${x2 - 52} ${y2}, ${x2} ${y2}`
                    labelX = (x1 + x2) / 2
                    labelY = (y1 + y2) / 2 - 14
                  }
                  const edgeLabel = `${t.count}×${
                    t.median_wait_seconds !== null
                      ? ` · ${fmtDuration(t.median_wait_seconds)}`
                      : ''
                  }${t.is_backward ? ` · ${labels.backward}` : ''}${
                    t.is_repeat ? ` · ${labels.repeat}` : ''
                  }`
                  return (
                    <g
                      key={`${t.from_activity}→${t.to_activity}`}
                      className="cursor-pointer"
                      onClick={() =>
                        setSelected({
                          kind: 'transition',
                          from: t.from_activity,
                          to: t.to_activity,
                        })
                      }
                    >
                      <path
                        d={path}
                        fill="none"
                        stroke={stroke}
                        strokeWidth={isBottleneck ? 3.5 : 2}
                        strokeDasharray={
                          t.is_backward || t.is_repeat || !t.is_standard_transition
                            ? '6 4'
                            : undefined
                        }
                        markerEnd={`url(#${markerId}-${marker})`}
                      >
                        <title>{`${act(t.from_activity)} → ${act(t.to_activity)}: ${edgeLabel}`}</title>
                      </path>
                      <rect
                        x={labelX - labelWidth(edgeLabel) / 2}
                        y={labelY - 13}
                        width={labelWidth(edgeLabel)}
                        height={18}
                        rx={5}
                        style={{
                          fill: 'var(--card)',
                          stroke: 'var(--border)',
                          strokeWidth: 1,
                        }}
                      />
                      <text
                        x={labelX}
                        y={labelY}
                        textAnchor="middle"
                        fontSize={11}
                        fontWeight={600}
                        style={{ fill: 'var(--foreground)' }}
                      >
                        {edgeLabel}
                      </text>
                    </g>
                  )
                })}
                {[...layout.nodes.values()].map((n) => {
                  const step = n.step
                  const isDark = darkActivities.has(step.activity)
                  const isSla = slaActivities.has(step.activity)
                  const badges = [
                    !step.is_standard ? labels.unexpected : null,
                    isDark ? labels.darkPattern : null,
                    isSla ? labels.slaBreach : null,
                  ].filter(Boolean) as string[]
                  const isSelected =
                    selected?.kind === 'step' && selected.activity === step.activity
                  return (
                    <g
                      key={step.activity}
                      className="cursor-pointer"
                      onClick={() =>
                        setSelected({ kind: 'step', activity: step.activity })
                      }
                    >
                      <title>{act(step.activity)}</title>
                      <rect
                        x={n.x}
                        y={n.y}
                        width={NODE_W}
                        height={NODE_H}
                        rx={8}
                        style={{
                          fill: 'var(--card)',
                          stroke: isDark
                            ? '#dc2626'
                            : !step.is_standard || isSla
                              ? '#d97706'
                              : isSelected
                                ? 'var(--teal)'
                                : 'var(--border)',
                          strokeWidth: isDark || isSelected ? 2.5 : 1.5,
                        }}
                      />
                      {wrapTitle(act(step.activity)).map((line, lineIdx, lines) => (
                        <text
                          key={lineIdx}
                          x={n.x + NODE_W / 2}
                          y={n.y + (lines.length > 1 ? 20 + lineIdx * 16 : 26)}
                          textAnchor="middle"
                          fontSize={12.5}
                          fontWeight={700}
                          style={{ fill: 'var(--foreground)' }}
                        >
                          {line}
                        </text>
                      ))}
                      <text
                        x={n.x + NODE_W / 2}
                        y={n.y + 58}
                        textAnchor="middle"
                        fontSize={11}
                        style={{ fill: 'var(--muted-foreground)' }}
                      >
                        {truncate(
                          labels.reached.replace(
                            '{count}',
                            String(step.cases_reached),
                          ),
                          34,
                        )}
                      </text>
                      <text
                        x={n.x + NODE_W / 2}
                        y={n.y + 75}
                        textAnchor="middle"
                        fontSize={11}
                        style={{ fill: 'var(--muted-foreground)' }}
                      >
                        {truncate(
                          labels.notContinue
                            .replace('{count}', String(step.cases_dropped_after))
                            .replace('{rate}', pct(step.drop_rate_after)),
                          34,
                        )}
                      </text>
                      {badges.length > 0 ? (
                        <text
                          x={n.x + NODE_W / 2}
                          y={n.y + 96}
                          textAnchor="middle"
                          fontSize={10.5}
                          fontWeight={700}
                          style={{ fill: isDark ? '#dc2626' : '#d97706' }}
                        >
                          {truncate(badges.join(' · '), 38)}
                        </text>
                      ) : null}
                    </g>
                  )
                })}
              </svg>
            </div>
            <p className="mt-2 text-xs text-muted-foreground">
              {labels.legend} {labels.clickHint}
            </p>
            {selectedStep ? (
              <div className="mt-2 rounded-md border p-3 text-sm">
                <p className="font-medium">
                  {labels.selectedStep}: {act(selectedStep.activity)}
                </p>
                <p className="text-muted-foreground">
                  {labels.reached.replace('{count}', String(selectedStep.cases_reached))}
                  {' · '}
                  {labels.notContinue
                    .replace('{count}', String(selectedStep.cases_dropped_after))
                    .replace('{rate}', pct(selectedStep.drop_rate_after))}
                  {selectedStep.median_wait_into_seconds !== null
                    ? ` · ${labels.medianWait}: ${fmtDuration(selectedStep.median_wait_into_seconds)}`
                    : ''}
                </p>
              </div>
            ) : null}
            {selectedTransition ? (
              <div className="mt-2 rounded-md border p-3 text-sm">
                <p className="font-medium">
                  {labels.selectedTransition}: {act(selectedTransition.from_activity)} →{' '}
                  {act(selectedTransition.to_activity)}
                </p>
                <p className="text-muted-foreground">
                  {labels.transitionCount}: {selectedTransition.count}
                  {selectedTransition.median_wait_seconds !== null
                    ? ` · ${labels.medianWait}: ${fmtDuration(selectedTransition.median_wait_seconds)}`
                    : ''}
                  {selectedTransition.share_of_total_wait !== null
                    ? ` · ${labels.shareWait}: ${pct(selectedTransition.share_of_total_wait)}`
                    : ''}
                  {selectedTransition.is_backward ? ` · ${labels.backward}` : ''}
                  {selectedTransition.is_repeat ? ` · ${labels.repeat}` : ''}
                  {!selectedTransition.is_standard_transition
                    ? ` · ${labels.nonStandard}`
                    : ''}
                </p>
              </div>
            ) : null}
          </>
        )}
      </div>
    </div>
  )
}
