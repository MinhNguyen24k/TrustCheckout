import { useMemo, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiUrl, auditApi, billingApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import {
  categoryLabel,
  localiseCounts,
  severityLabel,
  statusLabel,
} from '@/lib/findingLabels'
import { useLang, type Lang } from '@/lib/i18n'
import type { AuditJob, AuditReport, BrowserScanResult, Entitlements, Finding } from '@/lib/types'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  WebsitePicker,
  fmtDate,
  statusVariant,
  useWebsites,
} from '@/components/common'
import { DarkPatternMethod } from '@/components/DarkPatternMethod'
import { Alert, Badge, Label } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'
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
    title: 'Kiểm toán website',
    desc: 'Quét trang đang mở bằng extension Chrome hoặc dán HTML, rồi xem lịch sử audit và báo cáo.',
    pickWebsite: 'Chọn website',
    listTitle: 'Lịch sử audit',
    noAudits: 'Chưa có audit nào cho website này.',
    noWebsite: 'Chưa có website nào. Đăng ký website trước.',
    status: 'Trạng thái',
    progress: 'Tiến độ',
    started: 'Bắt đầu',
    finished: 'Kết thúc',
    pages: 'Trang thu thập',
    failed: 'Trang lỗi',
    mode: 'Chế độ chạy',
    cancel: 'Hủy',
    viewReport: 'Xem báo cáo',
    reportTitle: 'Báo cáo audit',
    summary: 'Tóm tắt',
    pagesCollected: 'Trang thu thập được',
    pagesFailed: 'Trang lỗi',
    pagesAttempted: 'Trang đã thử',
    evidenceFiles: 'Tệp bằng chứng',
    evidenceBytes: 'Dung lượng bằng chứng (bytes)',
    durationMs: 'Thời gian chạy (ms)',
    detectionRuns: 'Lượt phát hiện dark pattern',
    findingsTotal: 'Tổng số phát hiện',
    url: 'URL',
    pageTitle: 'Tiêu đề',
    statusCode: 'Mã HTTP',
    loadTime: 'Thời gian tải (ms)',
    error: 'Lỗi',
    noPages: 'Audit này chưa thu thập trang nào.',
    evidenceTitle: 'Bằng chứng',
    evidenceScreenshot: 'Ảnh chụp màn hình',
    evidenceHtml: 'Bản HTML',
    evidenceOpen: 'Mở',
    evidenceDownload: 'Tải xuống',
    noEvidence: 'Audit này chưa có tệp bằng chứng nào.',
    failureReason: 'Lý do thất bại',
    cancelConfirm: 'Hủy audit này?',
    close: 'Đóng',
    scanTitle: 'Quét trang đang mở',
    scanExtDesc:
      'Cách nhanh nhất: quét bằng extension Chrome — một cú bấm trong popup là quét xong trang đang mở, không cần chạy audit đầy đủ, và mỗi lần quét kèm theo ảnh chụp màn hình trang làm bằng chứng.',
    scanExtDownload: 'Tải extension Chrome (.zip)',
    scanExtStep1:
      'Bấm nút tải extension ở trên, giải nén file zip. Mở chrome://extensions, bật Developer mode, bấm Load unpacked rồi chọn thư mục trustcheckout-extension vừa giải nén.',
    scanExtStep2:
      'Mở trang cần quét (kể cả trang cần đăng nhập, hay trang mà audit server bị chặn như Etsy, Shopee).',
    scanExtStep3: 'Bấm icon extension, chọn tổ chức với website, rồi bấm Scan this page.',
    scanExtNote:
      'Extension đọc trang trực tiếp từ trình duyệt của bạn — vì vậy trang bị chặn và trang cần đăng nhập đều quét được.',
    scanPasteTitle: 'Quét bằng cách dán HTML',
    scanScreenshot: 'Ảnh chụp trang lúc quét',
    scanScreenshotCaption: 'Phần nhìn thấy của trang lúc quét — ảnh chụp kèm theo lần quét.',
    scanUrl: 'URL trang',
    scanUrlPh: 'https://www.etsy.com/listing/...',
    scanPageTitle: 'Tiêu đề trang (không bắt buộc)',
    scanHtml: 'HTML của trang',
    scanHtmlPh: 'Dán HTML của trang vào đây…',
    scanFile: 'Hoặc tải file .html',
    scanDropHint: 'Kéo thả file .html vào đây, hoặc bấm để chọn tệp.',
    scanFileChosen: 'Đã chọn',
    scanBtn: 'Quét trang này',
    scanning: 'Đang quét…',
    scanNoHtml: 'Hãy dán HTML hoặc tải một file .html trước.',
    scanNotHtml: 'Chỉ nhận file .html.',
    scanTooBig: 'HTML vượt quá giới hạn 5 MB.',
    scanResultTitle: 'Kết quả quét',
    scanFindings: 'phát hiện',
    scanNoFindings: 'Không phát hiện dark pattern nào trên trang này — không có luật nào khớp.',
    scanViewFindings: 'Xem trong trang Phát hiện',
    scanSourceNote: 'Nguồn: Trình duyệt — lần quét này tính vào lượt quét trình duyệt trong tháng.',
    scanQuota: 'Lượt quét trình duyệt đã dùng / giới hạn trong tháng',
    scanQuotaUnlimited: 'Không giới hạn',
    scanMatchedText: 'Văn bản khớp',
    rule: 'Luật',
    category: 'Nhóm',
    severity: 'Mức độ',
    confidence: 'Độ tin cậy',
    browserListTitle: 'Lịch sử quét trình duyệt',
    noBrowserScans: 'Chưa có lần quét trình duyệt nào cho website này.',
    browserReportTitle: 'Báo cáo quét trình duyệt',
    source: 'Nguồn',
    browser: 'Trình duyệt',
    scannedAt: 'Thời gian quét',
    findingsCol: 'Phát hiện',
    noScreenshot: 'Lần quét này không có ảnh chụp màn hình — quét bằng cách dán HTML không kèm ảnh.',
    storedHtml: 'HTML đã lưu',
    storedHtmlNote:
      'Bản HTML đã gửi được lưu lại để đối chiếu — không phục vụ dưới dạng trang web.',
    rulesVersion: 'Phiên bản luật',
    byCategory: 'Theo nhóm',
    bySeverity: 'Theo mức độ',
    byStatus: 'Theo trạng thái',
  },
  en: {
    title: 'Website Audit',
    desc: 'Scan the open page with the Chrome extension or pasted HTML, then review audit history and reports.',
    pickWebsite: 'Choose a website',
    listTitle: 'Audit history',
    noAudits: 'No audits for this website yet.',
    noWebsite: 'No websites yet. Register a website first.',
    status: 'Status',
    progress: 'Progress',
    started: 'Started',
    finished: 'Finished',
    pages: 'Pages collected',
    failed: 'Pages failed',
    mode: 'Execution mode',
    cancel: 'Cancel',
    viewReport: 'View report',
    reportTitle: 'Audit report',
    summary: 'Summary',
    pagesCollected: 'Pages collected',
    pagesFailed: 'Pages failed',
    pagesAttempted: 'Pages attempted',
    evidenceFiles: 'Evidence files',
    evidenceBytes: 'Evidence size (bytes)',
    durationMs: 'Duration (ms)',
    detectionRuns: 'Dark-pattern detection runs',
    findingsTotal: 'Total findings',
    url: 'URL',
    pageTitle: 'Title',
    statusCode: 'HTTP status',
    loadTime: 'Load time (ms)',
    error: 'Error',
    noPages: 'This audit has not collected any pages yet.',
    evidenceTitle: 'Evidence',
    evidenceScreenshot: 'Screenshot',
    evidenceHtml: 'HTML snapshot',
    evidenceOpen: 'Open',
    evidenceDownload: 'Download',
    noEvidence: 'This audit has no evidence files yet.',
    failureReason: 'Failure reason',
    cancelConfirm: 'Cancel this audit?',
    close: 'Close',
    scanTitle: 'Scan open page',
    scanExtDesc:
      'Fastest way: scan with the Chrome extension — one click in the popup scans the open page, no full audit needed, and each scan attaches a screenshot of the page as evidence.',
    scanExtDownload: 'Download Chrome extension (.zip)',
    scanExtStep1:
      'Click the download button above and unzip the file. Open chrome://extensions, turn on Developer mode, click Load unpacked and select the unzipped trustcheckout-extension folder.',
    scanExtStep2:
      'Open the page to scan (including pages that need login, or pages where the server audit is blocked, like Etsy or Shopee).',
    scanExtStep3: 'Click the extension icon, pick the organization and website, then click Scan this page.',
    scanExtNote:
      'The extension reads the page straight from your own browser — that is why blocked sites and logged-in pages are scannable.',
    scanPasteTitle: 'Scan by pasting HTML',
    scanScreenshot: 'Screenshot of the page when scanned',
    scanScreenshotCaption: 'The visible part of the page as scanned — captured with the scan.',
    scanUrl: 'Page URL',
    scanUrlPh: 'https://www.etsy.com/listing/...',
    scanPageTitle: 'Page title (optional)',
    scanHtml: 'Page HTML',
    scanHtmlPh: 'Paste the page HTML here…',
    scanFile: 'Or upload an .html file',
    scanDropHint: 'Drag an .html file here, or click to choose one.',
    scanFileChosen: 'Selected',
    scanBtn: 'Scan this page',
    scanning: 'Scanning…',
    scanNoHtml: 'Paste HTML or upload an .html file first.',
    scanNotHtml: 'Only .html files are accepted.',
    scanTooBig: 'HTML exceeds the 5 MB limit.',
    scanResultTitle: 'Scan result',
    scanFindings: 'findings',
    scanNoFindings: 'No dark pattern found on this page — no rule matched.',
    scanViewFindings: 'View in Findings',
    scanSourceNote: 'Source: Browser — this scan counts toward the monthly browser-scan limit.',
    scanQuota: 'Browser scans used / limit this month',
    scanQuotaUnlimited: 'Unlimited',
    scanMatchedText: 'Matched text',
    rule: 'Rule',
    category: 'Category',
    severity: 'Severity',
    confidence: 'Confidence',
    browserListTitle: 'Browser scan history',
    noBrowserScans: 'No browser scans for this website yet.',
    browserReportTitle: 'Browser scan report',
    source: 'Source',
    browser: 'Browser',
    scannedAt: 'Scanned at',
    findingsCol: 'Findings',
    noScreenshot: 'This scan has no screenshot — paste-HTML scans carry none.',
    storedHtml: 'Stored HTML',
    storedHtmlNote:
      'The submitted HTML is stored for reference — it is never served as a web page.',
    rulesVersion: 'Rules version',
    byCategory: 'By category',
    bySeverity: 'By severity',
    byStatus: 'By status',
  },
}

type LooseJob = AuditJob & {
  config?: Record<string, unknown>
  pages_collected?: number
  pages_failed?: number
  start_url?: string
}

function countsOf(v: unknown): Record<string, number> | null {
  if (typeof v !== 'object' || v === null) return null
  const out: Record<string, number> = {}
  for (const [k, val] of Object.entries(v as Record<string, unknown>)) {
    if (typeof val === 'number') out[k] = val
  }
  return Object.keys(out).length > 0 ? out : null
}

/** Counts of one run's real findings, grouped by one field —
 * the fallback when the server did not send its own grouped
 * counts. Never invents numbers: an empty list groups to {}. */
function groupCounts(
  items: Finding[],
  key: 'category' | 'severity' | 'status',
): Record<string, number> {
  const out: Record<string, number> = {}
  for (const f of items) out[f[key]] = (out[f[key]] ?? 0) + 1
  return out
}

function formatSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

export function AuditsPage() {
  const { t, lang } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const qc = useQueryClient()
  const { data: websites } = useWebsites()

  const [selected, setSelected] = useState<string | null>(null)
  const websiteId = selected ?? websites?.[0]?.id ?? null

  const [cancelError, setCancelError] = useState<string | null>(null)
  const [reportJobId, setReportJobId] = useState<string | null>(null)
  const [browserReportRunId, setBrowserReportRunId] = useState<string | null>(null)

  // Browser-scan quota hook (batch #23): the backend is adding
  // browser_scans_* fields to entitlements. Until they land the
  // fields are absent and the quota line below stays hidden —
  // never invent a quota number here.
  type EntitlementsWithBrowserScan = Entitlements & {
    browser_scans_used_this_month?: number | null
    browser_scans_limit?: number | null
  }
  const { data: entitlements } = useQuery({
    queryKey: ['billing-entitlements', org?.id],
    queryFn: () => billingApi.entitlements(org!.id),
    enabled: !!org,
  })
  const browserScanQuota = entitlements as EntitlementsWithBrowserScan | null | undefined
  const browserScansUsed = browserScanQuota?.browser_scans_used_this_month
  const browserScansLimit = browserScanQuota?.browser_scans_limit
  const showScanQuota =
    typeof browserScansUsed === 'number' &&
    (typeof browserScansLimit === 'number' || browserScansLimit === null)

  const {
    data: browserScansData,
    isLoading: browserScansLoading,
    error: browserScansError,
    refetch: refetchBrowserScans,
  } = useQuery({
    queryKey: ['browser-scans', org?.id, websiteId],
    queryFn: () => auditApi.browserScans(org!.id, websiteId!),
    enabled: !!org && !!websiteId,
  })
  const browserScans = useMemo(
    () => browserScansData?.items ?? [],
    [browserScansData],
  )

  const {
    data: browserReport,
    isLoading: browserReportLoading,
    error: browserReportError,
  } = useQuery({
    queryKey: ['browser-scan-report', org?.id, websiteId, browserReportRunId],
    queryFn: () => auditApi.browserScanReport(org!.id, websiteId!, browserReportRunId!),
    enabled: !!org && !!websiteId && !!browserReportRunId,
  })

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['audits', org?.id, websiteId],
    queryFn: () => auditApi.list(org!.id, websiteId!),
    enabled: !!org && !!websiteId,
  })

  const jobs = useMemo(() => data?.items ?? [], [data])
  const anyActive = jobs.some((j) => j.status === 'queued' || j.status === 'running')

  // Auto-refresh while a job is queued/running.
  const { data: liveData } = useQuery({
    queryKey: ['audits-live', org?.id, websiteId],
    queryFn: () => auditApi.list(org!.id, websiteId!),
    enabled: !!org && !!websiteId && anyActive,
    refetchInterval: 3000,
  })
  const shownJobs = liveData?.items ?? jobs

  const { data: report, isLoading: reportLoading, error: reportError } = useQuery({
    queryKey: ['audit-report', org?.id, websiteId, reportJobId],
    queryFn: () => auditApi.report(org!.id, websiteId!, reportJobId!),
    enabled: !!org && !!websiteId && !!reportJobId,
    refetchInterval: reportJobId
      ? (q) => {
          const job = (q.state.data as AuditReport | undefined)?.job
          return job && (job.status === 'queued' || job.status === 'running') ? 3000 : false
        }
      : false,
  })

  const cancelMut = useMutation({
    mutationFn: (auditId: string) => auditApi.cancel(org!.id, websiteId!, auditId),
    onSuccess: () => {
      setCancelError(null)
      void qc.invalidateQueries({ queryKey: ['audits', org!.id, websiteId] })
      void qc.invalidateQueries({ queryKey: ['audits-live', org!.id, websiteId] })
    },
    onError: (e) => setCancelError(e instanceof Error ? e.message : t.error),
  })

  // Browser scan (batch #13): HTML pasted here or uploaded as a
  // file, scanned by the same rule engine — no crawl, no quota.
  const [scanUrl, setScanUrl] = useState('')
  const [scanTitle, setScanTitle] = useState('')
  const [scanHtml, setScanHtml] = useState('')
  const [scanFileName, setScanFileName] = useState<string | null>(null)
  const [scanError, setScanError] = useState<string | null>(null)
  const [scanResult, setScanResult] = useState<BrowserScanResult | null>(null)
  const [scanDragging, setScanDragging] = useState(false)
  const scanFileRef = useRef<HTMLInputElement | null>(null)

  const scanMut = useMutation({
    mutationFn: (body: { url: string; html: string; title?: string }) =>
      auditApi.browserScan(org!.id, websiteId!, body),
    onSuccess: (res) => {
      setScanError(null)
      setScanResult(res)
      void qc.invalidateQueries({ queryKey: ['findings', org!.id] })
      void qc.invalidateQueries({ queryKey: ['browser-scans', org!.id, websiteId] })
    },
    onError: (e) => setScanError(e instanceof Error ? e.message : t.error),
  })

  async function selectScanFile(next: File | null) {
    if (!next) return
    if (!next.name.toLowerCase().endsWith('.html')) {
      setScanError(s.scanNotHtml)
      return
    }
    if (next.size > 5 * 1024 * 1024) {
      setScanError(s.scanTooBig)
      return
    }
    setScanError(null)
    setScanFileName(next.name)
    setScanHtml(await next.text())
  }

  function handleScan() {
    if (!scanUrl.trim() || !scanHtml.trim()) {
      setScanError(s.scanNoHtml)
      return
    }
    setScanError(null)
    setScanResult(null)
    scanMut.mutate({
      url: scanUrl.trim(),
      html: scanHtml,
      title: scanTitle.trim() || undefined,
    })
  }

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

  const selectedWebsite = websites?.find((w) => w.id === websiteId)
  const reportPages = report?.pages ?? []
  const reportEvidences = report?.evidences ?? []
  const pageUrlById = new Map(reportPages.map((p) => [p.id, p.url]))
  const summary = (report?.summary ?? {}) as Record<string, unknown>
  const findings = summary.findings as Record<string, unknown> | undefined
  const findingsTotal =
    findings && typeof findings.total === 'number' ? findings.total : null

  // Browser-scan report (batch #23): counts come only from this
  // run's real findings — the server's grouped maps when present,
  // otherwise grouped here from the findings array. A scan with
  // no findings shows the empty state, never invented numbers.
  const browserFindings = browserReport?.findings ?? []
  const browserByCategory =
    countsOf(browserReport?.findings_by_category) ??
    (browserFindings.length > 0 ? groupCounts(browserFindings, 'category') : null)
  const browserBySeverity =
    countsOf(browserReport?.findings_by_severity) ??
    (browserFindings.length > 0 ? groupCounts(browserFindings, 'severity') : null)
  const browserByStatus =
    countsOf(browserReport?.findings_by_status) ??
    (browserFindings.length > 0 ? groupCounts(browserFindings, 'status') : null)
  const browserScreenshotUrl =
    browserReport?.screenshot_url ?? browserReport?.run.screenshot_url ?? null

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <DarkPatternMethod />

      <div className="mb-6 flex flex-wrap items-center gap-3">
        <span className="text-sm font-medium">{s.pickWebsite}:</span>
        <WebsitePicker value={selected} onChange={setSelected} />
      </div>

      {!websiteId ? (
        <EmptyState message={s.noWebsite} />
      ) : (
        <>
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.scanTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {showScanQuota ? (
                <p className="text-sm text-muted-foreground">
                  {s.scanQuota}: {browserScansUsed} /{' '}
                  {browserScansLimit === null ? s.scanQuotaUnlimited : browserScansLimit}
                </p>
              ) : null}
              <p className="text-sm text-muted-foreground">{s.scanExtDesc}</p>
              <Button asChild>
                <a href="/trustcheckout-extension.zip" download>
                  {s.scanExtDownload}
                </a>
              </Button>
              <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
                <li>{s.scanExtStep1}</li>
                <li>{s.scanExtStep2}</li>
                <li>{s.scanExtStep3}</li>
              </ol>
              <p className="text-sm text-muted-foreground">{s.scanExtNote}</p>
              <div className="space-y-4 border-t pt-4">
                <h3 className="font-medium">{s.scanPasteTitle}</h3>
                <div className="space-y-4">
                  <div className="grid gap-4 md:grid-cols-2">
                    <div className="space-y-1.5">
                      <Label htmlFor="scan-url">{s.scanUrl}</Label>
                      <Input
                        id="scan-url"
                        type="url"
                        value={scanUrl}
                        onChange={(e) => setScanUrl(e.target.value)}
                        placeholder={s.scanUrlPh}
                      />
                    </div>
                    <div className="space-y-1.5">
                      <Label htmlFor="scan-title">{s.scanPageTitle}</Label>
                      <Input
                        id="scan-title"
                        value={scanTitle}
                        onChange={(e) => setScanTitle(e.target.value)}
                      />
                    </div>
                  </div>
                  <div className="space-y-1.5">
                    <Label htmlFor="scan-html">{s.scanHtml}</Label>
                    <Textarea
                      id="scan-html"
                      value={scanHtml}
                      onChange={(e) => {
                        setScanHtml(e.target.value)
                        setScanFileName(null)
                      }}
                      placeholder={s.scanHtmlPh}
                      rows={6}
                      className="font-mono text-xs"
                    />
                  </div>
                  <div className="space-y-1.5">
                    <Label>{s.scanFile}</Label>
                    <div
                      onDragOver={(e) => {
                        e.preventDefault()
                        e.dataTransfer.dropEffect = 'copy'
                        setScanDragging(true)
                      }}
                      onDragLeave={(e) => {
                        if (e.currentTarget.contains(e.relatedTarget as Node)) return
                        setScanDragging(false)
                      }}
                      onDrop={(e) => {
                        e.preventDefault()
                        setScanDragging(false)
                        void selectScanFile(e.dataTransfer.files?.[0] ?? null)
                      }}
                      onClick={() => scanFileRef.current?.click()}
                      className={`cursor-pointer rounded-md border border-dashed p-4 text-center text-sm text-muted-foreground ${
                        scanDragging ? 'border-primary bg-primary/5' : ''
                      }`}
                    >
                      {scanFileName ? `${s.scanFileChosen}: ${scanFileName}` : s.scanDropHint}
                      <input
                        ref={scanFileRef}
                        type="file"
                        accept=".html"
                        className="hidden"
                        onChange={(e) => {
                          void selectScanFile(e.target.files?.[0] ?? null)
                          e.target.value = ''
                        }}
                      />
                    </div>
                  </div>
                  {scanError ? <Alert>{scanError}</Alert> : null}
                  <Button onClick={handleScan} disabled={scanMut.isPending}>
                    {scanMut.isPending ? s.scanning : s.scanBtn}
                  </Button>
                </div>
              </div>
              {scanResult ? (
                <div className="space-y-4 border-t pt-4">
                  <h3 className="font-medium">
                    {s.scanResultTitle} — {scanResult.run.findings_created} {s.scanFindings}
                  </h3>
                  <p className="text-sm text-muted-foreground">{s.scanSourceNote}</p>
                  {scanResult.run.screenshot_url ? (
                    <div>
                      <p className="text-sm font-medium">{s.scanScreenshot}</p>
                      <a
                        href={apiUrl(scanResult.run.screenshot_url)}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-1 block"
                      >
                        <img
                          src={apiUrl(scanResult.run.screenshot_url)}
                          alt={s.scanScreenshot}
                          className="max-h-48 w-auto rounded-md border"
                        />
                      </a>
                      <p className="mt-1 text-xs text-muted-foreground">{s.scanScreenshotCaption}</p>
                    </div>
                  ) : null}
                  {scanResult.run.findings_created > 0 ? (
                    <div className="grid gap-4 text-sm md:grid-cols-3">
                      <CountsBlock
                        title={s.byCategory}
                        counts={localiseCounts(
                          countsOf(
                            scanResult.findings.reduce<Record<string, number>>((acc, f) => {
                              acc[f.category] = (acc[f.category] ?? 0) + 1
                              return acc
                            }, {}),
                          ),
                          categoryLabel,
                          lang,
                        )}
                      />
                      <CountsBlock
                        title={s.bySeverity}
                        counts={localiseCounts(
                          countsOf(
                            scanResult.findings.reduce<Record<string, number>>((acc, f) => {
                              acc[f.severity] = (acc[f.severity] ?? 0) + 1
                              return acc
                            }, {}),
                          ),
                          severityLabel,
                          lang,
                        )}
                      />
                    </div>
                  ) : (
                    <EmptyState message={s.scanNoFindings} />
                  )}
                  {scanResult.findings.length > 0 ? (
                    <div className="overflow-x-auto">
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>{s.rule}</TableHead>
                            <TableHead>{s.category}</TableHead>
                            <TableHead>{s.severity}</TableHead>
                            <TableHead>{s.confidence}</TableHead>
                            <TableHead>{s.scanMatchedText}</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {scanResult.findings.map((f) => (
                            <TableRow key={f.id}>
                              <TableCell>
                                <span className="font-medium">{f.title ?? f.rule_id}</span>
                                <span className="block font-mono text-xs text-muted-foreground">
                                  {f.rule_id}
                                </span>
                              </TableCell>
                              <TableCell>{categoryLabel(f.category, lang)}</TableCell>
                              <TableCell>
                                <Badge variant={statusVariant(f.severity)}>{severityLabel(f.severity, lang)}</Badge>
                              </TableCell>
                              <TableCell>{f.confidence}%</TableCell>
                              <TableCell className="max-w-xs truncate font-mono text-xs">
                                {f.matched_text ?? '—'}
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    </div>
                  ) : null}
                  <Link to="/app/findings" className="inline-block text-sm text-primary hover:underline">
                    {s.scanViewFindings} →
                  </Link>
                </div>
              ) : null}
            </CardContent>
          </Card>

          {cancelError ? <Alert className="mb-4">{cancelError}</Alert> : null}

          <Card className="mb-6">
            <CardHeader>
              <CardTitle>
                {s.browserListTitle}
                {selectedWebsite ? ` — ${selectedWebsite.name}` : ''} (
                {browserScansData?.total ?? browserScans.length})
              </CardTitle>
            </CardHeader>
            <CardContent>
              {browserScansLoading ? (
                <p className="text-sm text-muted-foreground">{t.loading}</p>
              ) : browserScansError || !browserScansData ? (
                <ErrorState
                  message={
                    browserScansError instanceof Error ? browserScansError.message : t.error
                  }
                  onRetry={() => void refetchBrowserScans()}
                />
              ) : browserScans.length === 0 ? (
                <EmptyState message={s.noBrowserScans} />
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.url}</TableHead>
                        <TableHead>{s.scannedAt}</TableHead>
                        <TableHead>{s.pages}</TableHead>
                        <TableHead>{s.findingsCol}</TableHead>
                        <TableHead>{t.actions}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {browserScans.map((run) => (
                        <TableRow key={run.id}>
                          <TableCell className="max-w-xs truncate text-xs">
                            {run.url ? (
                              <a
                                href={run.url}
                                target="_blank"
                                rel="noreferrer"
                                className="hover:underline"
                              >
                                {run.url}
                              </a>
                            ) : (
                              '—'
                            )}
                          </TableCell>
                          <TableCell>
                            {fmtDate(run.started_at ?? run.created_at, timeZone)}
                          </TableCell>
                          <TableCell>{run.pages_scanned}</TableCell>
                          <TableCell>{run.findings_created}</TableCell>
                          <TableCell>
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => {
                                setReportJobId(null)
                                setBrowserReportRunId(run.id)
                              }}
                            >
                              {s.viewReport}
                            </Button>
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>

          {browserReportRunId ? (
            <Card className="mb-6">
              <CardHeader>
                <CardTitle className="flex flex-wrap items-center gap-2">
                  {s.browserReportTitle}
                  <Badge>{s.browser}</Badge>
                </CardTitle>
              </CardHeader>
              <CardContent>
                {browserReportLoading ? (
                  <p className="text-sm text-muted-foreground">{t.loading}</p>
                ) : browserReportError || !browserReport ? (
                  <ErrorState
                    message={
                      browserReportError instanceof Error
                        ? browserReportError.message
                        : t.error
                    }
                    onRetry={() =>
                      void qc.invalidateQueries({
                        queryKey: ['browser-scan-report', org?.id, websiteId, browserReportRunId],
                      })
                    }
                  />
                ) : (
                  <div className="space-y-6">
                    <div className="flex flex-wrap items-center gap-3 text-sm">
                      <Badge variant={statusVariant(browserReport.run.status)}>
                        {browserReport.run.status}
                      </Badge>
                      <span>
                        {s.source}: {s.browser}
                      </span>
                      <span>
                        {s.scannedAt}:{' '}
                        {fmtDate(
                          browserReport.run.started_at ?? browserReport.run.created_at,
                          timeZone,
                        )}
                      </span>
                      <span>
                        {s.finished}: {fmtDate(browserReport.run.finished_at, timeZone)}
                      </span>
                      <span>
                        {s.rulesVersion}: {browserReport.run.rules_version}
                      </span>
                    </div>
                    {browserReport.url ? (
                      <p className="truncate text-sm">
                        <span className="text-muted-foreground">{s.url}: </span>
                        <a
                          href={browserReport.url}
                          target="_blank"
                          rel="noreferrer"
                          className="hover:underline"
                        >
                          {browserReport.url}
                        </a>
                      </p>
                    ) : null}
                    <div>
                      <h3 className="mb-2 font-medium">{s.summary}</h3>
                      <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
                        <SummaryRow label={s.pages} value={browserReport.pages_scanned} />
                        <SummaryRow label={s.findingsTotal} value={browserReport.findings_created} />
                      </dl>
                      {browserFindings.length === 0 ? (
                        <div className="mt-3">
                          <EmptyState message={s.scanNoFindings} />
                        </div>
                      ) : (
                        <div className="mt-3 grid gap-4 text-sm md:grid-cols-3">
                          <CountsBlock
                            title={s.byCategory}
                            counts={localiseCounts(browserByCategory, categoryLabel, lang)}
                          />
                          <CountsBlock
                            title={s.bySeverity}
                            counts={localiseCounts(browserBySeverity, severityLabel, lang)}
                          />
                          <CountsBlock
                            title={s.byStatus}
                            counts={localiseCounts(browserByStatus, statusLabel, lang)}
                          />
                        </div>
                      )}
                    </div>
                    <div>
                      <h3 className="mb-2 font-medium">{s.scanScreenshot}</h3>
                      {browserScreenshotUrl ? (
                        <div>
                          <a
                            href={apiUrl(browserScreenshotUrl)}
                            target="_blank"
                            rel="noreferrer"
                            className="mt-1 block"
                          >
                            <img
                              src={apiUrl(browserScreenshotUrl)}
                              alt={s.scanScreenshot}
                              className="max-h-64 w-auto rounded-md border"
                            />
                          </a>
                          <p className="mt-1 text-xs text-muted-foreground">
                            {s.scanScreenshotCaption}
                          </p>
                        </div>
                      ) : (
                        <EmptyState message={s.noScreenshot} />
                      )}
                    </div>
                    {browserReport.html_path ? (
                      <div>
                        <h3 className="mb-2 font-medium">{s.storedHtml}</h3>
                        <p className="font-mono text-xs text-muted-foreground">
                          {browserReport.html_path}
                        </p>
                        <p className="mt-1 text-xs text-muted-foreground">
                          {s.storedHtmlNote}
                        </p>
                      </div>
                    ) : null}
                    {browserFindings.length > 0 ? (
                      <div>
                        <h3 className="mb-2 font-medium">
                          {s.findingsCol} ({browserFindings.length})
                        </h3>
                        <div className="overflow-x-auto">
                          <Table>
                            <TableHeader>
                              <TableRow>
                                <TableHead>{s.rule}</TableHead>
                                <TableHead>{s.category}</TableHead>
                                <TableHead>{s.severity}</TableHead>
                                <TableHead>{s.confidence}</TableHead>
                                <TableHead>{s.scanMatchedText}</TableHead>
                              </TableRow>
                            </TableHeader>
                            <TableBody>
                              {browserFindings.map((f) => (
                                <TableRow key={f.id}>
                                  <TableCell>
                                    <span className="font-medium">{f.title ?? f.rule_id}</span>
                                    <span className="block font-mono text-xs text-muted-foreground">
                                      {f.rule_id}
                                    </span>
                                  </TableCell>
                                  <TableCell>{categoryLabel(f.category, lang)}</TableCell>
                                  <TableCell>
                                    <Badge variant={statusVariant(f.severity)}>
                                      {severityLabel(f.severity, lang)}
                                    </Badge>
                                  </TableCell>
                                  <TableCell>{f.confidence}%</TableCell>
                                  <TableCell className="max-w-xs truncate font-mono text-xs">
                                    {f.matched_text ?? '—'}
                                  </TableCell>
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
                        </div>
                        <Link
                          to="/app/findings"
                          className="mt-3 inline-block text-sm text-primary hover:underline"
                        >
                          {s.scanViewFindings} →
                        </Link>
                      </div>
                    ) : null}
                    <Button variant="outline" onClick={() => setBrowserReportRunId(null)}>
                      {s.close}
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          ) : null}

          <Card className="mb-6">
            <CardHeader>
              <CardTitle>
                {s.listTitle}
                {selectedWebsite ? ` — ${selectedWebsite.name}` : ''} ({data?.total ?? shownJobs.length})
              </CardTitle>
            </CardHeader>
            <CardContent>
              {shownJobs.length === 0 ? (
                <EmptyState message={s.noAudits} />
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>ID</TableHead>
                        <TableHead>{s.status}</TableHead>
                        <TableHead>{s.progress}</TableHead>
                        <TableHead>{s.pages}</TableHead>
                        <TableHead>{s.started}</TableHead>
                        <TableHead>{s.finished}</TableHead>
                        <TableHead>{t.actions}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {shownJobs.map((j) => {
                        const lj = j as LooseJob
                        const active = j.status === 'queued' || j.status === 'running'
                        return (
                          <TableRow key={j.id}>
                            <TableCell className="font-mono text-xs">{j.id.slice(0, 8)}…</TableCell>
                            <TableCell>
                              <Badge variant={statusVariant(j.status)}>{j.status}</Badge>
                              {j.status === 'failed' && j.failure_reason ? (
                                <p
                                  className="mt-1 max-w-xs truncate text-xs text-destructive"
                                  title={j.failure_reason}
                                >
                                  {s.failureReason}: {j.failure_reason}
                                </p>
                              ) : null}
                            </TableCell>
                            <TableCell>{j.progress}%</TableCell>
                            <TableCell>
                              {lj.pages_collected ?? '—'}
                              {typeof lj.pages_failed === 'number' && lj.pages_failed > 0
                                ? ` (${lj.pages_failed} ${s.failed.toLowerCase()})`
                                : ''}
                            </TableCell>
                            <TableCell>{fmtDate(j.started_at, timeZone)}</TableCell>
                            <TableCell>{fmtDate(j.finished_at, timeZone)}</TableCell>
                            <TableCell>
                              <div className="flex gap-2">
                                <Button
                                  size="sm"
                                  variant="outline"
                                  onClick={() => {
                                    setBrowserReportRunId(null)
                                    setReportJobId(j.id)
                                  }}
                                >
                                  {s.viewReport}
                                </Button>
                                {active ? (
                                  <Button
                                    size="sm"
                                    variant="destructive"
                                    disabled={cancelMut.isPending}
                                    onClick={() => cancelMut.mutate(j.id)}
                                  >
                                    {s.cancel}
                                  </Button>
                                ) : null}
                              </div>
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>

          {reportJobId ? (
            <Card>
              <CardHeader>
                <CardTitle>{s.reportTitle}</CardTitle>
              </CardHeader>
              <CardContent>
                {reportLoading ? (
                  <p className="text-sm text-muted-foreground">{t.loading}</p>
                ) : reportError || !report ? (
                  <ErrorState
                    message={reportError instanceof Error ? reportError.message : t.error}
                    onRetry={() =>
                      void qc.invalidateQueries({
                        queryKey: ['audit-report', org?.id, websiteId, reportJobId],
                      })
                    }
                  />
                ) : (
                  <div className="space-y-6">
                    <div className="flex flex-wrap items-center gap-3 text-sm">
                      <Badge variant={statusVariant(report.job.status)}>{report.job.status}</Badge>
                      <span>
                        {s.mode}: {(report.job as LooseJob).execution_mode ?? '—'}
                      </span>
                      <span>
                        {s.started}: {fmtDate(report.job.started_at, timeZone)}
                      </span>
                      <span>
                        {s.finished}: {fmtDate(report.job.finished_at, timeZone)}
                      </span>
                    </div>
                    {report.job.failure_reason ? (
                      <Alert>
                        {s.failureReason}: {report.job.failure_reason}
                      </Alert>
                    ) : null}
                    <div>
                      <h3 className="mb-2 font-medium">{s.summary}</h3>
                      <dl className="grid gap-2 text-sm sm:grid-cols-2 lg:grid-cols-3">
                        <SummaryRow label={s.pagesCollected} value={summary.pages_collected} />
                        <SummaryRow label={s.pagesFailed} value={summary.pages_failed} />
                        <SummaryRow label={s.pagesAttempted} value={summary.pages_attempted} />
                        <SummaryRow label={s.evidenceFiles} value={summary.evidence_files} />
                        <SummaryRow label={s.evidenceBytes} value={summary.evidence_bytes} />
                        <SummaryRow label={s.durationMs} value={summary.duration_ms} />
                        <SummaryRow label={s.detectionRuns} value={summary.detection_runs} />
                        <SummaryRow label={s.findingsTotal} value={findingsTotal} />
                      </dl>
                      {findings ? (
                        <div className="mt-3 grid gap-4 text-sm md:grid-cols-3">
                          <CountsBlock
                            title={s.byCategory}
                            counts={localiseCounts(countsOf(findings.by_category), categoryLabel, lang)}
                          />
                          <CountsBlock
                            title={s.bySeverity}
                            counts={localiseCounts(countsOf(findings.by_severity), severityLabel, lang)}
                          />
                          <CountsBlock
                            title={s.byStatus}
                            counts={localiseCounts(countsOf(findings.by_status), statusLabel, lang)}
                          />
                        </div>
                      ) : null}
                    </div>
                    <div>
                      <h3 className="mb-2 font-medium">
                        {s.pages} ({reportPages.length})
                      </h3>
                      {reportPages.length === 0 ? (
                        <EmptyState message={s.noPages} />
                      ) : (
                        <div className="overflow-x-auto">
                          <Table>
                            <TableHeader>
                              <TableRow>
                                <TableHead>{s.url}</TableHead>
                                <TableHead>{s.pageTitle}</TableHead>
                                <TableHead>{s.statusCode}</TableHead>
                                <TableHead>{s.loadTime}</TableHead>
                                <TableHead>{s.error}</TableHead>
                              </TableRow>
                            </TableHeader>
                            <TableBody>
                              {reportPages.map((p) => (
                                <TableRow key={p.id}>
                                  <TableCell className="max-w-xs truncate text-xs">
                                    <a href={p.url} target="_blank" rel="noreferrer" className="hover:underline">
                                      {p.url}
                                    </a>
                                  </TableCell>
                                  <TableCell>{p.title ?? '—'}</TableCell>
                                  <TableCell>{p.status_code ?? '—'}</TableCell>
                                  <TableCell>{p.load_time_ms ?? '—'}</TableCell>
                                  <TableCell className="max-w-xs truncate text-xs text-destructive">
                                    {p.error ?? '—'}
                                  </TableCell>
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
                        </div>
                      )}
                    </div>
                    <div>
                      <h3 className="mb-2 font-medium">
                        {s.evidenceTitle} ({reportEvidences.length})
                      </h3>
                      {reportEvidences.length === 0 ? (
                        <EmptyState message={s.noEvidence} />
                      ) : (
                        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                          {reportEvidences.map((ev) => {
                            const url = auditApi.evidenceFileUrl(
                              org.id,
                              websiteId!,
                              report.job.id,
                              ev.id,
                            )
                            const isShot = ev.kind === 'screenshot'
                            const pageUrl = ev.audit_page_id
                              ? pageUrlById.get(ev.audit_page_id)
                              : undefined
                            const filename = ev.stored_filename.split('/').pop() ?? ev.stored_filename
                            return (
                              <div key={ev.id} className="overflow-hidden rounded-md border">
                                {isShot ? (
                                  <a href={url} target="_blank" rel="noreferrer" title={ev.stored_filename}>
                                    <img
                                      src={url}
                                      alt={ev.stored_filename}
                                      loading="lazy"
                                      className="aspect-video w-full object-cover object-top"
                                    />
                                  </a>
                                ) : null}
                                <div className="space-y-1 p-3 text-sm">
                                  <div className="flex items-center gap-2">
                                    <Badge variant={isShot ? 'default' : 'secondary'}>
                                      {isShot ? s.evidenceScreenshot : s.evidenceHtml}
                                    </Badge>
                                    <span className="font-medium">{formatSize(ev.size_bytes)}</span>
                                  </div>
                                  <p
                                    className="truncate font-mono text-xs text-muted-foreground"
                                    title={ev.stored_filename}
                                  >
                                    {filename}
                                  </p>
                                  {pageUrl ? (
                                    <p
                                      className="truncate text-xs text-muted-foreground"
                                      title={pageUrl}
                                    >
                                      {pageUrl}
                                    </p>
                                  ) : null}
                                  <div className="flex gap-3 pt-1">
                                    <a
                                      href={url}
                                      target="_blank"
                                      rel="noreferrer"
                                      className="text-primary hover:underline"
                                    >
                                      {s.evidenceOpen}
                                    </a>
                                    <a
                                      href={url}
                                      download={filename}
                                      className="text-primary hover:underline"
                                    >
                                      {s.evidenceDownload}
                                    </a>
                                  </div>
                                </div>
                              </div>
                            )
                          })}
                        </div>
                      )}
                    </div>
                    <Button variant="outline" onClick={() => setReportJobId(null)}>
                      {s.close}
                    </Button>
                  </div>
                )}
              </CardContent>
            </Card>
          ) : null}
        </>
      )}
    </>
  )
}

function SummaryRow({ label, value }: { label: string; value: unknown }) {
  return (
    <div className="flex items-center justify-between gap-2 rounded-md border px-3 py-2">
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{typeof value === 'number' ? String(value) : '—'}</dd>
    </div>
  )
}

function CountsBlock({ title, counts }: { title: string; counts: Record<string, number> | null }) {
  if (!counts) return null
  return (
    <div className="rounded-md border p-3">
      <p className="mb-1 font-medium">{title}</p>
      <ul className="space-y-1 text-muted-foreground">
        {Object.entries(counts).map(([k, v]) => (
          <li key={k} className="flex justify-between gap-2">
            <span>{k}</span>
            <span className="font-medium text-foreground">{v}</span>
          </li>
        ))}
      </ul>
    </div>
  )
}
