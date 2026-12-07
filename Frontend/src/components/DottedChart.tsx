import { useMemo } from 'react'

/** Dotted chart (batch #7, item E): one row per case, one dot per
 *  event. A red × marks a repeated occurrence (the 2nd+ time the
 *  same activity appears in the same case). Dots are coloured by
 *  activity; the x axis is seconds since the first event in scope. */

export type DottedEvent = {
  case_id: string
  activity: string
  timestamp: string
}

export type DottedChartLabels = {
  repeat: string
  noData: string
  capped: string
}

const PALETTE = [
  '#0e7c66',
  '#2563eb',
  '#d97706',
  '#7c3aed',
  '#db2777',
  '#0891b2',
  '#65a30d',
  '#e11d48',
  '#475569',
  '#b45309',
]

const ROW_H = 24
const LABEL_W = 110
const CHART_W = 860

function fmtSeconds(seconds: number) {
  if (seconds < 60) return `${Math.round(seconds)}s`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m}m ${s}s`
}

export function DottedChart({
  events,
  labels,
  capped,
}: {
  events: DottedEvent[]
  labels: DottedChartLabels
  capped: boolean
}) {
  const model = useMemo(() => {
    if (events.length === 0) return null
    const parsed = events
      .map((e) => ({ ...e, t: Date.parse(e.timestamp) }))
      .filter((e) => Number.isFinite(e.t))
      .sort((a, b) => a.t - b.t || a.case_id.localeCompare(b.case_id))
    if (parsed.length === 0) return null
    const t0 = parsed[0].t
    const maxT = Math.max(...parsed.map((e) => e.t))
    const span = Math.max(maxT - t0, 1000)
    const caseIds = [...new Set(parsed.map((e) => e.case_id))].sort((a, b) => {
      const firstA = parsed.find((e) => e.case_id === a)!.t
      const firstB = parsed.find((e) => e.case_id === b)!.t
      return firstA - firstB || a.localeCompare(b)
    })
    const rowOf = new Map(caseIds.map((c, i) => [c, i]))
    const activities = [...new Set(parsed.map((e) => e.activity))].sort()
    const colorOf = new Map(activities.map((a, i) => [a, PALETTE[i % PALETTE.length]]))
    const seen = new Map<string, number>()
    const dots = parsed.map((e) => {
      const key = `${e.case_id}::${e.activity}`
      const n = (seen.get(key) ?? 0) + 1
      seen.set(key, n)
      return {
        ...e,
        seconds: (e.t - t0) / 1000,
        repeat: n > 1,
        color: colorOf.get(e.activity) ?? '#475569',
      }
    })
    return {
      dots,
      caseIds,
      rowOf,
      activities,
      colorOf,
      spanSeconds: span / 1000,
      height: caseIds.length * ROW_H + 34,
    }
  }, [events])

  if (!model) {
    return <p className="text-sm text-muted-foreground">{labels.noData}</p>
  }

  const x = (seconds: number) => LABEL_W + (seconds / model.spanSeconds) * (CHART_W - LABEL_W - 16)
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((f) => f * model.spanSeconds)

  return (
    <div className="space-y-3">
      <div className="overflow-x-auto rounded-md border bg-card p-2">
        <svg width={CHART_W} height={model.height} role="img" aria-label="Dotted chart" className="block">
          {ticks.map((t) => (
            <g key={t}>
              <line
                x1={x(t)}
                y1={8}
                x2={x(t)}
                y2={model.height - 26}
                style={{ stroke: 'var(--border)', strokeWidth: 1 }}
              />
              <text
                x={x(t)}
                y={model.height - 8}
                textAnchor="middle"
                fontSize={10}
                style={{ fill: 'var(--muted-foreground)' }}
              >
                {fmtSeconds(t)}
              </text>
            </g>
          ))}
          {model.caseIds.map((caseId, i) => (
            <text
              key={caseId}
              x={LABEL_W - 8}
              y={i * ROW_H + 8 + 12}
              textAnchor="end"
              fontSize={11}
              style={{ fill: 'var(--muted-foreground)' }}
              className="font-mono"
            >
              {caseId.length > 14 ? `${caseId.slice(0, 13)}…` : caseId}
            </text>
          ))}
          {model.dots.map((d, i) => {
            const cy = (model.rowOf.get(d.case_id) ?? 0) * ROW_H + 20
            if (d.repeat) {
              return (
                <text
                  key={i}
                  x={x(d.seconds)}
                  y={cy + 4}
                  textAnchor="middle"
                  fontSize={13}
                  fontWeight={700}
                  fill="#dc2626"
                >
                  ×<title>{`${d.case_id} · ${d.activity} · ${labels.repeat}`}</title>
                </text>
              )
            }
            return (
              <circle key={i} cx={x(d.seconds)} cy={cy} r={4.5} fill={d.color}>
                <title>{`${d.case_id} · ${d.activity} · ${fmtSeconds(d.seconds)}`}</title>
              </circle>
            )
          })}
        </svg>
      </div>
      <div className="flex flex-wrap items-center gap-3 text-xs text-muted-foreground">
        {model.activities.map((a) => (
          <span key={a} className="flex items-center gap-1">
            <span
              className="inline-block h-3 w-3 rounded-full"
              style={{ background: model.colorOf.get(a) }}
            />
            {a}
          </span>
        ))}
        <span className="font-bold text-red-600">× {labels.repeat}</span>
      </div>
      {capped ? <p className="text-xs text-muted-foreground">{labels.capped}</p> : null}
    </div>
  )
}
