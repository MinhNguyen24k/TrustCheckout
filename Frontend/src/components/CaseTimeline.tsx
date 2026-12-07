import { fmtDate } from '@/components/common'

/** Per-case drill-down timeline (batch #7, item B): one case's
 *  steps in time order, with the wait since the previous step and
 *  the deviation flags attached to the step they belong to.
 *  Steps the case never did (missing_step) have no event, so they
 *  are listed separately above the timeline. */

export type TimelineEvent = {
  event_id: string
  case_id: string
  activity: string
  timestamp: string
  page_url?: string | null
}

export type TimelineDeviation = {
  type: string
  activity: string
  detail: string
}

export type CaseTimelineLabels = {
  caseId: string
  fitness: string
  step: string
  activity: string
  waitSincePrevious: string
  deviations: string
  missingSteps: string
  noEvents: string
  close: string
}

function fmtWait(seconds: number) {
  if (seconds < 60) return `${Math.round(seconds)}s`
  const m = Math.floor(seconds / 60)
  const s = Math.round(seconds % 60)
  return `${m}m ${s}s`
}

export function CaseTimeline({
  caseId,
  fitness,
  events,
  deviations,
  funnelSteps,
  labels,
  onClose,
  timeZone,
}: {
  caseId: string
  fitness: number
  events: TimelineEvent[]
  deviations: TimelineDeviation[]
  funnelSteps: string[]
  labels: CaseTimelineLabels
  onClose: () => void
  /** Org IANA timezone for the event timestamps (batch #14). */
  timeZone?: string
}) {
  const ordered = [...events].sort(
    (a, b) => Date.parse(a.timestamp) - Date.parse(b.timestamp) || a.event_id.localeCompare(b.event_id),
  )
  const missing = deviations.filter((d) => d.type === 'missing_step')
  const seenCount = new Map<string, number>()
  // Deviation flags attached to the event they belong to: the first
  // occurrence of an out-of-order or unexpected step, and the 2nd+
  // occurrence of a repeated step.
  const flagsFor = (event: TimelineEvent, occurrence: number): TimelineDeviation[] => {
    const flags: TimelineDeviation[] = []
    for (const d of deviations) {
      if (d.activity !== event.activity) continue
      if (d.type === 'repeated_activity' && occurrence > 1) flags.push(d)
      if (d.type === 'out_of_order' && occurrence === 1) flags.push(d)
      if (d.type === 'unexpected_activity') flags.push(d)
    }
    return flags
  }

  return (
    <div className="rounded-md border p-4">
      <div className="mb-3 flex items-start justify-between gap-4">
        <div>
          <p className="font-medium">
            {labels.caseId}: <span className="font-mono text-sm">{caseId}</span>
          </p>
          <p className="text-sm text-muted-foreground">
            {labels.fitness}: {fitness.toFixed(4)}
          </p>
        </div>
        <button
          type="button"
          onClick={onClose}
          className="rounded-md border px-3 py-1.5 text-sm font-medium"
        >
          {labels.close}
        </button>
      </div>

      {missing.length > 0 ? (
        <div className="mb-3 rounded-md border border-red-200 bg-red-50 p-3 text-sm dark:border-red-900 dark:bg-red-950/40">
          <p className="mb-1 font-medium">{labels.missingSteps}</p>
          <ul className="list-disc pl-5 text-muted-foreground">
            {missing.map((d, i) => (
              <li key={i}>
                {d.activity}
                {d.detail ? ` — ${d.detail}` : ''}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {ordered.length === 0 ? (
        <p className="text-sm text-muted-foreground">{labels.noEvents}</p>
      ) : (
        <ol className="relative space-y-3 border-l-2 border-border pl-5">
          {ordered.map((event, i) => {
            const occurrence = (seenCount.get(event.activity) ?? 0) + 1
            seenCount.set(event.activity, occurrence)
            const wait =
              i > 0
                ? (Date.parse(event.timestamp) - Date.parse(ordered[i - 1].timestamp)) / 1000
                : null
            const flags = flagsFor(event, occurrence)
            const isCanonical = funnelSteps.includes(event.activity)
            return (
              <li key={event.event_id} className="relative">
                <span
                  className="absolute -left-[27px] top-1.5 h-3 w-3 rounded-full border-2 border-background"
                  style={{ background: isCanonical ? 'var(--teal)' : '#d97706' }}
                />
                <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
                  <span className="text-xs font-medium text-muted-foreground">
                    {labels.step} {i + 1}
                  </span>
                  <span className="font-medium">{event.activity}</span>
                  <span className="text-xs text-muted-foreground">{fmtDate(event.timestamp, timeZone)}</span>
                  {wait !== null ? (
                    <span className="text-xs text-muted-foreground">
                      {labels.waitSincePrevious}: {fmtWait(wait)}
                    </span>
                  ) : null}
                </div>
                {event.page_url ? (
                  <p className="truncate text-xs text-muted-foreground">{event.page_url}</p>
                ) : null}
                {flags.length > 0 ? (
                  <ul className="mt-1 space-y-0.5 text-xs">
                    {flags.map((d, j) => (
                      <li key={j} className="font-medium text-amber-700 dark:text-amber-400">
                        {d.type} — {d.activity}
                        {d.detail ? `: ${d.detail}` : ''}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </li>
            )
          })}
        </ol>
      )}
      {deviations.length > 0 && missing.length < deviations.length ? (
        <p className="mt-3 text-xs text-muted-foreground">
          {labels.deviations}: {deviations.length}
        </p>
      ) : null}
    </div>
  )
}
