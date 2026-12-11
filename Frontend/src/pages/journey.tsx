import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { dataApi, journeyApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang, type Lang } from '@/lib/i18n'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  WebsitePicker,
  fmtDate,
  useWebsites,
} from '@/components/common'
import { Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Label } from '@/components/ui/misc'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table'

const STRINGS: Record<Lang, Record<string, string>> = {
  vi: {
    title: 'Hành trình khách hàng',
    desc: 'Funnel 5 bước từ dữ liệu sự kiện thật, kèm thời gian giữa các bước và phiên.',
    pickWebsite: 'Chọn website',
    dataset: 'Dataset (không bắt buộc)',
    allDatasets: 'Tất cả dataset của website',
    funnelTitle: 'Funnel mua hàng',
    totalSessions: 'Tổng số phiên',
    completedSessions: 'Phiên hoàn tất',
    overallConversion: 'Tỷ lệ chuyển đổi tổng thể',
    step: 'Bước',
    sessionsReached: 'Phiên tới bước',
    conversionPrev: 'Chuyển đổi từ bước trước',
    overall: 'Chuyển đổi tổng thể',
    dropOff: 'Không tiếp tục',
    medianTimes: 'Thời gian trung vị giữa các bước',
    medianSession: 'Thời gian phiên trung vị',
    medianCheckout: 'Thời gian checkout trung vị',
    medianSessionBasis: 'Tính trên {n} phiên có từ 2 sự kiện; phiên một sự kiện không có thời lượng đo được nên không tính.',
    medianSessionNone: 'Chưa có phiên nào có từ 2 sự kiện để đo thời lượng.',
    topAbandonment: 'Bước khách không tiếp tục nhiều nhất',
    noAbandonment: 'Chưa xác định được bước khách không tiếp tục nhiều nhất (chưa có dữ liệu).',
    sessionsTitle: 'Phiên',
    caseId: 'Case ID',
    start: 'Bắt đầu',
    end: 'Kết thúc',
    duration: 'Thời lượng (giây)',
    events: 'Sự kiện',
    activities: 'Hoạt động',
    stepsReached: 'Bước funnel đã tới',
    completed: 'Hoàn tất',
    yes: 'Có',
    no: 'Không',
    noData: 'Chưa có dữ liệu sự kiện cho website này. Nhập một tệp CSV ở trang Quản lý dữ liệu trước.',
    noSessions: 'Chưa có phiên nào.',
    seconds: 'giây',
    prev: 'Trước',
    next: 'Sau',
    pageOf: 'Trang',
    noWebsite: 'Chưa có website nào. Đăng ký website trước.',
  },
  en: {
    title: 'Customer Journey',
    desc: '5-step funnel from real event data, with times between steps and sessions.',
    pickWebsite: 'Choose a website',
    dataset: 'Dataset (optional)',
    allDatasets: 'All datasets of this website',
    funnelTitle: 'Purchase funnel',
    totalSessions: 'Total sessions',
    completedSessions: 'Completed sessions',
    overallConversion: 'Overall conversion',
    step: 'Step',
    sessionsReached: 'Sessions reached',
    conversionPrev: 'Conversion from previous step',
    overall: 'Overall conversion',
    dropOff: 'Drop-off',
    medianTimes: 'Median time between steps',
    medianSession: 'Median session duration',
    medianCheckout: 'Median checkout duration',
    medianSessionBasis: 'Based on {n} sessions with at least 2 events; single-event sessions have no measurable duration and are left out.',
    medianSessionNone: 'No session with at least 2 events yet, so there is no duration to measure.',
    topAbandonment: 'Top abandonment step',
    noAbandonment: 'No abandonment step identified (no data yet).',
    sessionsTitle: 'Sessions',
    caseId: 'Case ID',
    start: 'Start',
    end: 'End',
    duration: 'Duration (s)',
    events: 'Events',
    activities: 'Activities',
    stepsReached: 'Funnel steps reached',
    completed: 'Completed',
    yes: 'Yes',
    no: 'No',
    noData: 'No event data for this website yet. Import a CSV file on the Data Management page first.',
    noSessions: 'No sessions yet.',
    seconds: 's',
    prev: 'Previous',
    next: 'Next',
    pageOf: 'Page',
    noWebsite: 'No websites yet. Register a website first.',
  },
}

type NormStep = {
  activity: string
  sessions_reached: number
  convPrev: number | null
  overall: number | null
  dropCount: number | null
  dropRate: number | null
}

type NormMedian = {
  from: string
  to: string
  median: number | null
  sessions: number
}

type NormFunnel = {
  totalSessions: number
  completedSessions: number | null
  overallConversion: number | null
  steps: NormStep[]
  medians: NormMedian[]
  medianSession: number | null
  measuredSessions: number | null
  medianCheckout: number | null
  topAbandonment: string | null
  computedAt?: string
}

type NormSession = {
  case_id: string
  start: string
  end: string
  duration_seconds: number | null
  event_count: number
  activities: string[]
  steps_reached: number | null
  completed: boolean
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function str(v: unknown): string | undefined {
  return typeof v === 'string' ? v : undefined
}

function asRecord(v: unknown): Record<string, unknown> {
  return typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : {}
}

/** Normalize the funnel response: the backend returns
 * { totals, funnel, time_between_steps, abandonment, durations }, while
 * the shared frontend type describes a flatter shape. Accept both. */
function normalizeFunnel(raw: unknown): NormFunnel {
  const r = asRecord(raw)
  const totals = asRecord(r.totals)
  const rawSteps = Array.isArray(r.funnel) ? r.funnel : Array.isArray(r.steps) ? r.steps : []
  const steps: NormStep[] = rawSteps.map((st) => {
    const s = asRecord(st)
    return {
      activity: str(s.activity) ?? '—',
      sessions_reached: num(s.sessions_reached) ?? 0,
      convPrev: num(s.conversion_from_previous),
      overall: num(s.overall_conversion),
      dropCount: num(s.dropoff_sessions) ?? num(s.drop_off_count),
      dropRate: num(s.dropoff_rate) ?? num(s.drop_off_rate),
    }
  })
  const rawMedians = Array.isArray(r.time_between_steps) ? r.time_between_steps : []
  const medians: NormMedian[] = rawMedians.map((m) => {
    const mm = asRecord(m)
    return {
      from: str(mm.from_activity) ?? '—',
      to: str(mm.to_activity) ?? '—',
      median: num(mm.median_seconds),
      sessions: num(mm.sessions) ?? 0,
    }
  })
  // Flat-shape fallback: median_step_seconds[i] between step i and i+1.
  if (medians.length === 0 && Array.isArray(r.median_step_seconds) && steps.length > 1) {
    r.median_step_seconds.forEach((v, i) => {
      if (i < steps.length - 1) {
        medians.push({
          from: steps[i].activity,
          to: steps[i + 1].activity,
          median: num(v),
          sessions: 0,
        })
      }
    })
  }
  const durations = asRecord(r.durations)
  const abandonment = asRecord(r.abandonment)
  return {
    totalSessions: num(totals.total_sessions) ?? num(r.total_sessions) ?? 0,
    completedSessions: num(totals.completed_sessions),
    // The backend carries overall_conversion only per funnel step, not
    // at the top level, so fall back to the last step's value (the
    // overall conversion of the whole funnel). Without this the
    // summary card showed "—" even when the funnel had data.
    overallConversion:
      num(r.overall_conversion) ??
      (steps.length > 0 ? steps[steps.length - 1].overall : null),
    steps,
    medians,
    medianSession:
      num(durations.median_session_duration_seconds) ?? num(r.median_session_seconds),
    measuredSessions: num(durations.measured_sessions),
    medianCheckout:
      num(durations.median_checkout_duration_seconds) ?? num(r.median_checkout_seconds),
    topAbandonment:
      str(abandonment.top_abandonment_step) ?? str(r.top_abandonment_step) ?? null,
    computedAt: str(r.computed_at),
  }
}

function normalizeSession(raw: unknown): NormSession {
  const r = asRecord(raw)
  const steps = r.funnel_steps_reached
  return {
    case_id: str(r.case_id) ?? '—',
    start: str(r.started_at) ?? str(r.start) ?? '',
    end: str(r.ended_at) ?? str(r.end) ?? '',
    duration_seconds: num(r.duration_seconds),
    event_count: num(r.event_count) ?? 0,
    activities: Array.isArray(r.activities) ? (r.activities as string[]) : [],
    steps_reached:
      typeof steps === 'number' ? steps : Array.isArray(steps) ? steps.length : null,
    completed: r.completed === true,
  }
}

function pct(v: number | null): string {
  return v === null ? '—' : `${(v * 100).toFixed(1)}%`
}

function secs(v: number | null): string {
  return v === null ? '—' : `${Math.round(v * 10) / 10}`
}

export function JourneyPage() {
  const { t, lang } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const { data: websites } = useWebsites()

  const [selected, setSelected] = useState<string | null>(null)
  const websiteId = selected ?? websites?.[0]?.id ?? null
  const [datasetId, setDatasetId] = useState<string>('')
  const [sessionsPage, setSessionsPage] = useState(1)

  const funnelParams = useMemo(() => {
    const p: Record<string, string> = {}
    if (datasetId) p.dataset_id = datasetId
    return p
  }, [datasetId])

  const { data: funnelRaw, isLoading, error, refetch } = useQuery({
    queryKey: ['funnel', org?.id, websiteId, funnelParams],
    queryFn: () => journeyApi.funnel(org!.id, websiteId!, funnelParams),
    enabled: !!org && !!websiteId,
  })

  const { data: datasetsData } = useQuery({
    queryKey: ['datasets', org?.id],
    queryFn: () => dataApi.listDatasets(org!.id),
    enabled: !!org,
  })

  const sessionsParams = useMemo(() => {
    const p: Record<string, string> = { page: String(sessionsPage), page_size: '20' }
    if (datasetId) p.dataset_id = datasetId
    return p
  }, [sessionsPage, datasetId])

  const { data: sessionsData, isLoading: sessionsLoading } = useQuery({
    queryKey: ['sessions', org?.id, websiteId, sessionsParams],
    queryFn: () => journeyApi.sessions(org!.id, websiteId!, sessionsParams),
    enabled: !!org && !!websiteId,
  })

  if (orgsLoading || isLoading) return <LoadingState />
  if (!org) {
    return (
      <>
        <PageHeader title={s.title} />
        <EmptyState message={t.noOrganization} />
      </>
    )
  }
  if (error || !funnelRaw) {
    return (
      <ErrorState
        message={error instanceof Error ? error.message : t.error}
        onRetry={() => void refetch()}
      />
    )
  }

  const funnel = normalizeFunnel(funnelRaw)
  const hasData = funnel.totalSessions > 0
  const websiteDatasets = (datasetsData?.items ?? []).filter((d) => d.website_id === websiteId)
  const sessions: NormSession[] = (sessionsData?.items ?? []).map(normalizeSession)

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <div className="mb-6 flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{s.pickWebsite}:</span>
          <WebsitePicker value={selected} onChange={(id) => { setSelected(id); setDatasetId(''); setSessionsPage(1) }} />
        </div>
        <div className="flex items-center gap-2">
          <Label>{s.dataset}:</Label>
          <Select value={datasetId || 'all'} onValueChange={(v) => { setDatasetId(v === 'all' ? '' : v); setSessionsPage(1) }}>
            <SelectTrigger className="w-72">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{s.allDatasets}</SelectItem>
              {websiteDatasets.map((d) => (
                <SelectItem key={d.id} value={d.id}>
                  {d.name ?? d.id.slice(0, 8)} ({d.total_events})
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {!websiteId ? (
        <EmptyState message={s.noWebsite} />
      ) : !hasData ? (
        <EmptyState message={s.noData} />
      ) : (
        <>
          <div className="mb-6 grid gap-4 md:grid-cols-3">
            <StatCard label={s.totalSessions} value={String(funnel.totalSessions)} />
            <StatCard
              label={s.completedSessions}
              value={funnel.completedSessions === null ? '—' : String(funnel.completedSessions)}
            />
            <StatCard label={s.overallConversion} value={pct(funnel.overallConversion)} />
          </div>

          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.funnelTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {funnel.steps.map((step, i) => {
                const width =
                  funnel.totalSessions > 0
                    ? Math.max(0, Math.min(100, (step.sessions_reached / funnel.totalSessions) * 100))
                    : 0
                return (
                  <div key={`${step.activity}-${i}`}>
                    <div className="mb-1 flex flex-wrap items-baseline justify-between gap-2 text-sm">
                      <span className="font-medium">
                        {i + 1}. {step.activity}
                      </span>
                      <span className="text-muted-foreground">
                        {step.sessions_reached} {s.sessionsReached.toLowerCase()} · {pct(step.overall)}
                      </span>
                    </div>
                    <div className="h-6 w-full overflow-hidden rounded-md bg-muted">
                      <div
                        className="flex h-full items-center bg-primary px-2 text-xs font-medium text-primary-foreground"
                        style={{ width: `${width}%` }}
                      >
                        {width >= 12 ? `${width.toFixed(1)}%` : ''}
                      </div>
                    </div>
                    <p className="mt-1 text-xs text-muted-foreground">
                      {s.conversionPrev}: {pct(step.convPrev)} · {s.dropOff}:{' '}
                      {step.dropCount === null ? '—' : step.dropCount}
                      {step.dropRate !== null ? ` (${pct(step.dropRate)})` : ''}
                    </p>
                  </div>
                )
              })}
              <p className="text-xs text-muted-foreground">
                {s.topAbandonment}: {funnel.topAbandonment ?? s.noAbandonment}
                {funnel.computedAt ? ` · ${fmtDate(funnel.computedAt, timeZone)}` : ''}
              </p>
            </CardContent>
          </Card>

          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.medianTimes}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3 text-sm">
              <div className="grid gap-2 sm:grid-cols-2">
                <div className="rounded-md border px-3 py-2">
                  <div className="flex justify-between gap-2">
                    <span className="text-muted-foreground">{s.medianSession}</span>
                    <span className="font-medium">
                      {secs(funnel.medianSession)} {funnel.medianSession === null ? '' : s.seconds}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-muted-foreground">
                    {funnel.medianSession === null
                      ? s.medianSessionNone
                      : funnel.measuredSessions !== null
                        ? s.medianSessionBasis.replace('{n}', String(funnel.measuredSessions))
                        : ''}
                  </p>
                </div>
                <div className="flex justify-between gap-2 rounded-md border px-3 py-2">
                  <span className="text-muted-foreground">{s.medianCheckout}</span>
                  <span className="font-medium">
                    {secs(funnel.medianCheckout)} {funnel.medianCheckout === null ? '' : s.seconds}
                  </span>
                </div>
              </div>
              {funnel.medians.length === 0 ? (
                <EmptyState message={s.noData} />
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.step}</TableHead>
                        <TableHead>{s.medianTimes}</TableHead>
                        <TableHead>{s.totalSessions}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {funnel.medians.map((m, i) => (
                        <TableRow key={`${m.from}-${m.to}-${i}`}>
                          <TableCell>
                            {m.from} → {m.to}
                          </TableCell>
                          <TableCell>
                            {secs(m.median)} {m.median === null ? '' : s.seconds}
                          </TableCell>
                          <TableCell>{m.sessions}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>
                {s.sessionsTitle} ({sessionsData?.total ?? sessions.length})
              </CardTitle>
            </CardHeader>
            <CardContent>
              {sessionsLoading ? (
                <p className="text-sm text-muted-foreground">{t.loading}</p>
              ) : sessions.length === 0 ? (
                <EmptyState message={s.noSessions} />
              ) : (
                <>
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{s.caseId}</TableHead>
                          <TableHead>{s.start}</TableHead>
                          <TableHead>{s.end}</TableHead>
                          <TableHead>{s.duration}</TableHead>
                          <TableHead>{s.events}</TableHead>
                          <TableHead>{s.stepsReached}</TableHead>
                          <TableHead>{s.completed}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {sessions.map((sess) => (
                          <TableRow key={sess.case_id}>
                            <TableCell className="font-mono text-xs">{sess.case_id}</TableCell>
                            <TableCell>{fmtDate(sess.start, timeZone)}</TableCell>
                            <TableCell>{fmtDate(sess.end, timeZone)}</TableCell>
                            <TableCell>
                              {sess.duration_seconds === null ? '—' : secs(sess.duration_seconds)}
                            </TableCell>
                            <TableCell>{sess.event_count}</TableCell>
                            <TableCell>{sess.steps_reached === null ? '—' : sess.steps_reached}</TableCell>
                            <TableCell>
                              <Badge variant={sess.completed ? 'success' : 'secondary'}>
                                {sess.completed ? s.yes : s.no}
                              </Badge>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                  <div className="mt-4 flex items-center gap-3 text-sm">
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={sessionsPage <= 1}
                      onClick={() => setSessionsPage((p) => Math.max(1, p - 1))}
                    >
                      {s.prev}
                    </Button>
                    <span>
                      {s.pageOf} {sessionsData?.page ?? sessionsPage} / {sessionsData?.pages ?? 1}
                    </span>
                    <Button
                      size="sm"
                      variant="outline"
                      disabled={!sessionsData || sessionsPage >= sessionsData.pages}
                      onClick={() => setSessionsPage((p) => p + 1)}
                    >
                      {s.next}
                    </Button>
                  </div>
                </>
              )}
            </CardContent>
          </Card>
        </>
      )}
    </>
  )
}

function StatCard({ label, value }: { label: string; value: string }) {
  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="text-sm font-medium text-muted-foreground">{label}</CardTitle>
      </CardHeader>
      <CardContent>
        <div className="text-2xl font-bold">{value}</div>
      </CardContent>
    </Card>
  )
}
