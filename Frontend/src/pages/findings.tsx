import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiUrl, auditApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import {
  categoryLabel,
  maximLabels,
  severityLabel,
  statusLabel,
} from '@/lib/findingLabels'
import { useLang, type Lang } from '@/lib/i18n'
import type { Finding } from '@/lib/types'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  fmtDate,
  statusVariant,
} from '@/components/common'
import { DarkPatternMethod } from '@/components/DarkPatternMethod'
import { Alert, Badge, Label } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Textarea } from '@/components/ui/input'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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
    title: 'Phát hiện Dark Pattern',
    desc: 'Danh sách phát hiện từ các lượt quét, kèm quy trình xem xét của con người.',
    all: 'Tất cả',
    category: 'Nhóm',
    severity: 'Mức độ',
    status: 'Trạng thái',
    rule: 'Quy tắc',
    page: 'Trang',
    confidence: 'Độ tin cậy',
    createdAt: 'Ngày tạo',
    noFindings: 'Chưa có phát hiện nào. Khi một audit hoàn tất, hoặc khi bạn quét một trang đang mở, và có quy tắc khớp, phát hiện sẽ xuất hiện tại đây.',
    source: 'Nguồn',
    sourceBrowser: 'Trình duyệt',
    sourceAudit: 'Kiểm toán',
    sourceTracking: 'Tự quét từ mã thu dữ liệu',
    detailTitle: 'Chi tiết phát hiện',
    maxims: 'Nguyên tắc IMT bị vi phạm',
    matchedText: 'Văn bản khớp',
    screenshot: 'Ảnh chụp trang lúc quét',
    screenshotCaption: 'Phần nhìn thấy của trang lúc quét — ảnh chụp kèm theo lần quét.',
    selector: 'Selector',
    techDetails: 'Chi tiết kỹ thuật',
    evidenceFile: 'Tệp bằng chứng',
    explanation: 'Giải thích',
    evidencePage: 'Trang chứa bằng chứng',
    reviewTitle: 'Xem xét phát hiện',
    reviewNote: 'Ghi chú xem xét (không bắt buộc)',
    reviewNotePh: 'Lý do xác nhận / bác bỏ…',
    confirmBtn: 'Xác nhận',
    dismissBtn: 'Bác bỏ',
    falsePositiveBtn: 'Báo sai (False positive)',
    reviewed: 'Đã xem xét',
    reviewedAt: 'Thời điểm xem xét',
    reviewNoteLabel: 'Ghi chú',
    close: 'Đóng',
    reviewedOk: 'Đã lưu kết quả xem xét.',
  },
  en: {
    title: 'Dark Pattern Detection',
    desc: 'Findings from detection runs, with a human review workflow.',
    all: 'All',
    category: 'Category',
    severity: 'Severity',
    status: 'Status',
    rule: 'Rule',
    page: 'Page',
    confidence: 'Confidence',
    createdAt: 'Created',
    noFindings: 'No findings yet. When an audit finishes, or when you scan an open page, and a rule matches, findings will appear here.',
    source: 'Source',
    sourceBrowser: 'Browser',
    sourceAudit: 'Audit',
    sourceTracking: 'Auto-scan from snippet',
    detailTitle: 'Finding detail',
    maxims: 'Violated IMT maxims',
    matchedText: 'Matched text',
    screenshot: 'Screenshot of the page when scanned',
    screenshotCaption: 'The visible part of the page as scanned — captured with the scan.',
    selector: 'Selector',
    techDetails: 'Technical details',
    evidenceFile: 'Evidence file',
    explanation: 'Explanation',
    evidencePage: 'Evidence page',
    reviewTitle: 'Review finding',
    reviewNote: 'Review note (optional)',
    reviewNotePh: 'Reason for confirming / rejecting…',
    confirmBtn: 'Confirm',
    dismissBtn: 'Dismiss',
    falsePositiveBtn: 'False positive',
    reviewed: 'Reviewed',
    reviewedAt: 'Reviewed at',
    reviewNoteLabel: 'Note',
    close: 'Close',
    reviewedOk: 'Review saved.',
  },
}

// Mathur 2019's 7 types first, then the 2 deprecated categories so
// old findings stay filterable (they render with a "(cũ)"/"(legacy)"
// suffix via categoryLabel).
const CATEGORIES = [
  'sneaking',
  'urgency',
  'scarcity',
  'misdirection',
  'social_proof',
  'forced_action',
  'obstruction',
  'hidden_costs',
  'preselection',
]
const SEVERITIES = ['low', 'medium', 'high']
const STATUSES = ['unreviewed', 'confirmed', 'dismissed', 'false_positive']

type LooseFinding = Finding & {
  title?: string
  rule_name?: string
  evidence_filename?: string | null
}

export function FindingsPage() {
  const { t, lang } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const qc = useQueryClient()

  const [category, setCategory] = useState('')
  const [severity, setSeverity] = useState('')
  const [status, setStatus] = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [reviewError, setReviewError] = useState<string | null>(null)
  const [reviewOk, setReviewOk] = useState(false)

  const params: Record<string, string> = { lang }
  if (category) params.category = category
  if (severity) params.severity = severity
  if (status) params.status = status

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['findings', org?.id, category, severity, status, lang],
    queryFn: () => auditApi.orgFindings(org!.id, params),
    enabled: !!org,
  })

  const { data: detail } = useQuery({
    queryKey: ['finding', org?.id, selectedId, lang],
    queryFn: () => auditApi.getFinding(org!.id, selectedId!, lang),
    enabled: !!org && !!selectedId,
  })

  const reviewMut = useMutation({
    mutationFn: ({ id, reviewStatus }: { id: string; reviewStatus: string }) =>
      auditApi.reviewFinding(org!.id, id, {
        status: reviewStatus,
        note: note.trim() || undefined,
      }),
    onSuccess: () => {
      setReviewError(null)
      setReviewOk(true)
      setNote('')
      void qc.invalidateQueries({ queryKey: ['findings', org!.id] })
      void qc.invalidateQueries({ queryKey: ['finding', org!.id, selectedId] })
    },
    onError: (e) => setReviewError(e instanceof Error ? e.message : t.error),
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
  if (error || !data) {
    return (
      <ErrorState
        message={error instanceof Error ? error.message : t.error}
        onRetry={() => void refetch()}
      />
    )
  }

  // Never read .items/.total off the raw query result: a wrong-shaped
  // cached payload must render an empty list, not crash the page.
  const findings = data?.items ?? []
  const shown: LooseFinding | undefined = detail
    ? (detail as LooseFinding)
    : (findings.find((f) => f.id === selectedId) as LooseFinding | undefined)
  const isUnreviewed = shown?.status === 'unreviewed'

  function closeDialog() {
    setSelectedId(null)
    setNote('')
    setReviewError(null)
    setReviewOk(false)
  }

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <DarkPatternMethod />

      <Card className="mb-6">
        <CardContent className="grid gap-4 pt-6 md:grid-cols-3">
          <div className="space-y-1.5">
            <Label>{s.category}</Label>
            <Select value={category || 'all'} onValueChange={(v) => setCategory(v === 'all' ? '' : v)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{s.all}</SelectItem>
                {CATEGORIES.map((c) => (
                  <SelectItem key={c} value={c}>
                    {categoryLabel(c, lang)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label>{s.severity}</Label>
            <Select value={severity || 'all'} onValueChange={(v) => setSeverity(v === 'all' ? '' : v)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{s.all}</SelectItem>
                {SEVERITIES.map((sev) => (
                  <SelectItem key={sev} value={sev}>
                    {severityLabel(sev, lang)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label>{s.status}</Label>
            <Select value={status || 'all'} onValueChange={(v) => setStatus(v === 'all' ? '' : v)}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{s.all}</SelectItem>
                {STATUSES.map((st) => (
                  <SelectItem key={st} value={st}>
                    {statusLabel(st, lang)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>
            {s.title} ({data?.total ?? findings.length})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {findings.length === 0 ? (
            <EmptyState message={s.noFindings} />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.rule}</TableHead>
                    <TableHead>{s.source}</TableHead>
                    <TableHead>{s.category}</TableHead>
                    <TableHead>{s.severity}</TableHead>
                    <TableHead>{s.confidence}</TableHead>
                    <TableHead>{s.status}</TableHead>
                    <TableHead>{s.page}</TableHead>
                    <TableHead>{s.createdAt}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {findings.map((f) => {
                    const lf = f as LooseFinding
                    return (
                      <TableRow
                        key={f.id}
                        className="cursor-pointer hover:bg-muted/50"
                        onClick={() => setSelectedId(f.id)}
                      >
                        <TableCell>
                          <span className="font-medium">{lf.title ?? f.rule_id}</span>
                          <span className="block font-mono text-xs text-muted-foreground">
                            {f.rule_id}
                          </span>
                        </TableCell>
                        <TableCell>
                          <Badge variant={f.source === 'browser' ? 'default' : 'secondary'}>
                            {f.source === 'browser' ? s.sourceBrowser : f.source === 'tracking' ? s.sourceTracking : s.sourceAudit}
                          </Badge>
                        </TableCell>
                        <TableCell>{categoryLabel(f.category, lang)}</TableCell>
                        <TableCell>
                          <Badge variant={statusVariant(f.severity)}>{severityLabel(f.severity, lang)}</Badge>
                        </TableCell>
                        <TableCell>{f.confidence}%</TableCell>
                        <TableCell>
                          <Badge variant={statusVariant(f.status)}>{statusLabel(f.status, lang)}</Badge>
                        </TableCell>
                        <TableCell className="max-w-xs truncate text-xs">{f.page_url}</TableCell>
                        <TableCell>{fmtDate(f.created_at, timeZone)}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            </div>
          )}
        </CardContent>
      </Card>

      <Dialog open={selectedId !== null} onOpenChange={(open) => { if (!open) closeDialog() }}>
        <DialogContent className="max-w-xl">
          <DialogHeader>
            <DialogTitle>{s.detailTitle}</DialogTitle>
            <DialogDescription>
              {shown?.title ?? shown?.rule_id ?? ''}
            </DialogDescription>
          </DialogHeader>
          {shown ? (
            <div className="space-y-4 text-sm">
              <dl className="grid gap-2">
                <DetailRow label={s.rule} value={`${shown.rule_id}${shown.rule_name ? ` — ${shown.rule_name}` : ''}`} />
                <DetailRow
                  label={s.source}
                  value={
                    <Badge variant={shown.source === 'browser' ? 'default' : 'secondary'}>
                      {shown.source === 'browser' ? s.sourceBrowser : shown.source === 'tracking' ? s.sourceTracking : s.sourceAudit}
                    </Badge>
                  }
                />
                <DetailRow label={s.category} value={categoryLabel(shown.category, lang)} />
                <DetailRow label={s.severity} value={severityLabel(shown.severity, lang)} />
                {shown.maxims && shown.maxims.length > 0 ? (
                  <DetailRow
                    label={s.maxims}
                    value={maximLabels(shown.maxims, lang).join(', ')}
                  />
                ) : null}
                <DetailRow label={s.confidence} value={`${shown.confidence}%`} />
                <DetailRow
                  label={s.status}
                  value={
                    <Badge variant={statusVariant(shown.status)}>{statusLabel(shown.status, lang)}</Badge>
                  }
                />
                <DetailRow
                  label={s.evidencePage}
                  value={
                    <a href={shown.page_url} target="_blank" rel="noreferrer" className="break-all hover:underline">
                      {shown.page_url}
                    </a>
                  }
                />
              </dl>
              {shown.explanation ? (
                <div>
                  <p className="font-medium">{s.explanation}</p>
                  <p className="mt-1 text-muted-foreground">{shown.explanation}</p>
                </div>
              ) : null}
              {shown.matched_text ? (
                <div>
                  <p className="font-medium">{s.matchedText}</p>
                  <blockquote className="mt-1 rounded-md border bg-muted px-3 py-2 font-mono text-xs">
                    {shown.matched_text}
                  </blockquote>
                </div>
              ) : null}
              {shown.screenshot_url ? (
                <div>
                  <p className="font-medium">{s.screenshot}</p>
                  <a
                    href={apiUrl(shown.screenshot_url)}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-1 block"
                  >
                    <img
                      src={apiUrl(shown.screenshot_url)}
                      alt={s.screenshot}
                      className="max-h-48 w-auto rounded-md border"
                    />
                  </a>
                  <p className="mt-1 text-xs text-muted-foreground">{s.screenshotCaption}</p>
                </div>
              ) : null}
              {shown.selector || shown.evidence_filename ? (
                <details className="rounded-md border px-3 py-2">
                  <summary className="cursor-pointer font-medium">{s.techDetails}</summary>
                  <div className="mt-2 space-y-2">
                    {shown.selector ? (
                      <div>
                        <p className="text-muted-foreground">{s.selector}</p>
                        <code className="mt-1 block break-all rounded-md border bg-muted px-3 py-2 text-xs">
                          {shown.selector}
                        </code>
                      </div>
                    ) : null}
                    {shown.evidence_filename ? (
                      <p className="text-muted-foreground">
                        {s.evidenceFile}:{' '}
                        <span className="text-foreground">{shown.evidence_filename}</span>
                      </p>
                    ) : null}
                  </div>
                </details>
              ) : null}
              {shown.status !== 'unreviewed' ? (
                <div className="rounded-md border p-3">
                  <p className="font-medium">{s.reviewed}</p>
                  <p className="mt-1 text-muted-foreground">
                    {s.reviewedAt}: {fmtDate(shown.reviewed_at, timeZone)}
                  </p>
                  {shown.review_note ? (
                    <p className="mt-1">
                      {s.reviewNoteLabel}: {shown.review_note}
                    </p>
                  ) : null}
                </div>
              ) : null}

              {isUnreviewed ? (
                <div className="space-y-3 border-t pt-4">
                  <p className="font-medium">{s.reviewTitle}</p>
                  <div className="space-y-1.5">
                    <Label htmlFor="finding-note">{s.reviewNote}</Label>
                    <Textarea
                      id="finding-note"
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      placeholder={s.reviewNotePh}
                    />
                  </div>
                  {reviewError ? <Alert>{reviewError}</Alert> : null}
                  {reviewOk ? <Alert tone="success">{s.reviewedOk}</Alert> : null}
                  <div className="flex flex-wrap gap-2">
                    <Button
                      disabled={reviewMut.isPending}
                      onClick={() => reviewMut.mutate({ id: shown.id, reviewStatus: 'confirmed' })}
                    >
                      {s.confirmBtn}
                    </Button>
                    <Button
                      variant="outline"
                      disabled={reviewMut.isPending}
                      onClick={() => reviewMut.mutate({ id: shown.id, reviewStatus: 'dismissed' })}
                    >
                      {s.dismissBtn}
                    </Button>
                    <Button
                      variant="outline"
                      disabled={reviewMut.isPending}
                      onClick={() => reviewMut.mutate({ id: shown.id, reviewStatus: 'false_positive' })}
                    >
                      {s.falsePositiveBtn}
                    </Button>
                  </div>
                </div>
              ) : null}
              <Button variant="outline" onClick={closeDialog}>
                {s.close}
              </Button>
            </div>
          ) : (
            <p className="text-sm text-muted-foreground">{t.loading}</p>
          )}
        </DialogContent>
      </Dialog>
    </>
  )
}

function DetailRow({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="flex flex-wrap gap-2">
      <dt className="w-32 shrink-0 text-muted-foreground">{label}</dt>
      <dd className="min-w-0 flex-1">{value}</dd>
    </div>
  )
}
