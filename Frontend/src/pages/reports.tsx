import { useState, type ReactNode } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { reportApi, toApiError } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import {
  categoryLabel,
  severityLabel,
  statusLabel,
} from '@/lib/findingLabels'
import { useLang, type Lang } from '@/lib/i18n'
import type { Report } from '@/lib/types'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  fmtDate,
  statusVariant,
  useWebsites,
} from '@/components/common'
import { Alert, Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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

const STRINGS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    title: 'Báo cáo',
    desc: 'Báo cáo là bản lưu từ dữ liệu thật — nội dung không thay đổi khi dữ liệu sau đó thay đổi.',
    audience: 'Loại báo cáo',
    management: 'Báo cáo quản lý',
    staff: 'Báo cáo nhân viên',
    verdict: 'Kết luận',
    problems: 'Vấn đề cần giải quyết',
    steps: 'Cách giải quyết từng bước',
    statusGenerated: 'Đã tạo',
    reportType: 'Loại báo cáo',
    website: 'Website',
    orgWide: 'Toàn tổ chức (không chọn website)',
    generate: 'Tạo báo cáo',
    generating: 'Đang tạo…',
    list: 'Báo cáo đã tạo',
    noReports: 'Chưa có báo cáo nào. Chọn website (hoặc toàn tổ chức) và tạo báo cáo tổng hợp đầu tiên.',
    detail: 'Nội dung báo cáo đã lưu',
    status: 'Trạng thái',
    exportJson: 'Xuất JSON',
    exportCsv: 'Xuất CSV',
    exportPdf: 'Xuất PDF',
    summary: 'Chỉ số chính',
    generatedAt: 'Tạo lúc',
    generatedBy: 'Tạo bởi',
    orgLabel: 'Tổ chức',
    periodStart: 'Từ ngày',
    periodEnd: 'Đến ngày',
    methodology: 'Phương pháp và hạn chế',
    limitations: 'Hạn chế',
    orgWideDetail: 'Toàn tổ chức',
    needsWebsiteNote:
      'Không có dữ liệu — báo cáo toàn tổ chức; phần này cần chọn website.',
    rawJson: 'JSON gốc (bản lưu)',
    showingFirst:
      'Hiển thị {n} dòng đầu trong tổng số {total} — xem đủ trong bản xuất JSON/CSV.',
    yes: 'Có',
    no: 'Không',
    secAudit: 'Kiểm toán website',
    secFindings: 'Phát hiện Dark Pattern',
    secJourney: 'Hành trình khách hàng',
    secMining: 'Khai phá quy trình',
    secRisk: 'Đánh giá rủi ro',
    secRecs: 'Khuyến nghị',
    secRiskTrend: 'Xu hướng rủi ro',
    secExecutive: 'Tóm tắt điều hành',
    unifiedLabel: 'Báo cáo tổng hợp',
    secNarrative: 'Kết luận cốt lõi',
    secMeaning: 'Nhận định',
    secIssues: 'Vấn đề',
    secCauses: 'Nguyên nhân / bằng chứng',
    secActions: 'Việc cần làm trước',
    secProgress: 'Tiến triển so với báo cáo trước',
    aiLabel: 'Diễn giải bởi AI từ dữ liệu trong báo cáo',
    ruleLabel: 'Diễn giải tự động từ dữ liệu trong báo cáo',
    colAction: 'Việc cần làm',
    noPrevious: 'Chưa có báo cáo tổng hợp trước đó để so sánh.',
    noIssues: 'Không có vấn đề nào được ghi nhận từ dữ liệu hiện có.',
    noCauses: 'Chưa xác định được nguyên nhân cụ thể từ dữ liệu hiện có.',
    colWhere: 'Ở đâu',
    colEvidence: 'Bằng chứng',
    colIssue: 'Vấn đề',
    colExpectedImpact: 'Kết quả kỳ vọng',
    colPrevious: 'Trước đó',
    colCurrent: 'Hiện tại',
    colChange: 'Thay đổi',
    colMetric: 'Chỉ số',
    totalJobs: 'Tổng số job',
    pagesCollected: 'Trang đã quét',
    pagesFailed: 'Trang lỗi',
    evidenceFiles: 'Tệp bằng chứng',
    totalFindings: 'Tổng phát hiện',
    totalSessions: 'Tổng phiên',
    totalEvents: 'Tổng sự kiện',
    totalCases: 'Tổng trường hợp',
    completedSessions: 'Phiên hoàn thành',
    topAbandonment: 'Bước khách không tiếp tục nhiều nhất',
    totalTraces: 'Tổng chuỗi hành trình',
    totalTransitions: 'Tổng chuyển đổi',
    fitness: 'Độ phù hợp',
    conforming: 'Trường hợp đúng luồng chuẩn',
    nonConforming: 'Trường hợp lệch luồng chuẩn',
    slowest: 'Chuyển đổi chậm nhất',
    topImprovements: '5 điểm cải thiện hàng đầu',
    impLongestWait: 'Chờ lâu nhất',
    impMostRepeats: 'Lặp lại nhiều nhất',
    impMostSkipped: 'Bỏ qua nhiều nhất',
    impTopDeviation: 'Lệch phổ biến nhất',
    impTopVariant: 'Biến thể không phù hợp phổ biến nhất',
    impCases: 'trường hợp',
    impTimes: 'lần',
    latestScore: 'Điểm mới nhất',
    latestBand: 'Mức mới nhất',
    totalRecs: 'Tổng khuyến nghị',
    openRecs: 'Đang mở',
    firstScore: 'Điểm đầu tiên',
    trendDelta: 'Thay đổi',
    colStatus: 'Trạng thái',
    colStartUrl: 'URL bắt đầu',
    colPages: 'Trang',
    colFailed: 'Lỗi',
    colMode: 'Chế độ',
    colCreated: 'Tạo lúc',
    colRule: 'Quy tắc',
    colCategory: 'Nhóm',
    colSeverity: 'Mức độ',
    colConfidence: 'Độ tin cậy',
    colPageUrl: 'URL trang',
    colStep: 'Bước',
    colActivity: 'Hoạt động',
    colSessions: 'Phiên',
    colConvPrev: 'Chuyển đổi từ bước trước',
    colOverallConv: 'Chuyển đổi tổng thể',
    colDropOff: 'Không tiếp tục',
    colFrom: 'Từ',
    colTo: 'Đến',
    colCount: 'Số lần',
    colSequence: 'Chuỗi hoạt động',
    colTraces: 'Số chuỗi',
    colPercentage: 'Tỷ lệ',
    colTitle: 'Tiêu đề',
    colSource: 'Nguồn',
    colPriority: 'Ưu tiên',
    colBps: 'Điểm BPS',
    colScore: 'Điểm',
    colBand: 'Mức',
    colFormula: 'Công thức',
    colComputedAt: 'Tính lúc',
    colMedian: 'Trung vị (giây)',
    colMean: 'Trung bình (giây)',
    colMin: 'Nhỏ nhất (giây)',
    colMax: 'Lớn nhất (giây)',
  },
  en: {
    title: 'Reports',
    desc: 'Reports are stored snapshots from real data — the content never changes when later data changes.',
    audience: 'Report type',
    management: 'Management report',
    staff: 'Staff report',
    verdict: 'Verdict',
    problems: 'Problems to solve',
    steps: 'Step-by-step fixes',
    statusGenerated: 'Generated',
    reportType: 'Report type',
    website: 'Website',
    orgWide: 'Org-wide (no website)',
    generate: 'Generate report',
    generating: 'Generating…',
    list: 'Generated reports',
    noReports: 'No reports yet. Pick a website (or org-wide) and generate the first unified report.',
    detail: 'Stored report content',
    status: 'Status',
    exportJson: 'Export JSON',
    exportCsv: 'Export CSV',
    exportPdf: 'Export PDF',
    summary: 'Key metrics',
    generatedAt: 'Generated at',
    generatedBy: 'Generated by',
    orgLabel: 'Organization',
    periodStart: 'Period start',
    periodEnd: 'Period end',
    methodology: 'Methodology and limitations',
    limitations: 'Limitations',
    orgWideDetail: 'Org-wide',
    needsWebsiteNote:
      'No data — this report is org-wide; this section needs a website.',
    rawJson: 'Raw JSON (snapshot)',
    showingFirst:
      'Showing first {n} of {total} rows — see the JSON/CSV export for the full table.',
    yes: 'Yes',
    no: 'No',
    secAudit: 'Website Audit',
    secFindings: 'Dark Pattern Findings',
    secJourney: 'Customer Journey',
    secMining: 'Process Mining',
    secRisk: 'Risk Assessment',
    secRecs: 'Recommendations',
    secRiskTrend: 'Risk Trend',
    secExecutive: 'Executive summary',
    unifiedLabel: 'Unified Report',
    secNarrative: 'Core conclusion',
    secMeaning: 'Assessment',
    secIssues: 'Issues',
    secCauses: 'Causes / evidence',
    secActions: 'Do first',
    secProgress: 'Progress vs previous report',
    aiLabel: 'AI interpretation grounded in this report’s data',
    ruleLabel: 'Automatic interpretation from this report’s data',
    colAction: 'Action',
    noPrevious: 'No previous unified report to compare with.',
    noIssues: 'No issues found in the current data.',
    noCauses: 'No specific cause could be identified from the current data.',
    colWhere: 'Where',
    colEvidence: 'Evidence',
    colIssue: 'Issue',
    colExpectedImpact: 'Expected impact',
    colPrevious: 'Previous',
    colCurrent: 'Current',
    colChange: 'Change',
    colMetric: 'Metric',
    totalJobs: 'Total jobs',
    pagesCollected: 'Pages collected',
    pagesFailed: 'Pages failed',
    evidenceFiles: 'Evidence files',
    totalFindings: 'Total findings',
    totalSessions: 'Total sessions',
    totalEvents: 'Total events',
    totalCases: 'Total cases',
    completedSessions: 'Completed sessions',
    topAbandonment: 'Top abandonment step',
    totalTraces: 'Total traces',
    totalTransitions: 'Total transitions',
    fitness: 'Overall fitness',
    conforming: 'Conforming cases',
    nonConforming: 'Non-conforming cases',
    slowest: 'Slowest transition',
    topImprovements: 'Top 5 improvement points',
    impLongestWait: 'Longest wait',
    impMostRepeats: 'Most repeats',
    impMostSkipped: 'Most skipped',
    impTopDeviation: 'Most common deviation',
    impTopVariant: 'Most common non-conforming variant',
    impCases: 'cases',
    impTimes: 'times',
    latestScore: 'Latest score',
    latestBand: 'Latest band',
    totalRecs: 'Total recommendations',
    openRecs: 'Open',
    firstScore: 'First score',
    trendDelta: 'Change',
    colStatus: 'Status',
    colStartUrl: 'Start URL',
    colPages: 'Pages',
    colFailed: 'Failed',
    colMode: 'Mode',
    colCreated: 'Created',
    colRule: 'Rule',
    colCategory: 'Category',
    colSeverity: 'Severity',
    colConfidence: 'Confidence',
    colPageUrl: 'Page URL',
    colStep: 'Step',
    colActivity: 'Activity',
    colSessions: 'Sessions',
    colConvPrev: 'Conv. from prev.',
    colOverallConv: 'Overall conv.',
    colDropOff: 'Drop-off',
    colFrom: 'From',
    colTo: 'To',
    colCount: 'Count',
    colSequence: 'Activity sequence',
    colTraces: 'Traces',
    colPercentage: 'Percentage',
    colTitle: 'Title',
    colSource: 'Source',
    colPriority: 'Priority',
    colBps: 'BPS score',
    colScore: 'Score',
    colBand: 'Band',
    colFormula: 'Formula',
    colComputedAt: 'Computed at',
    colMedian: 'Median (s)',
    colMean: 'Mean (s)',
    colMin: 'Min (s)',
    colMax: 'Max (s)',
  },
}

/** Backend returns extra fields (label/title/summary/scope) the
 *  shared Report type does not declare. */
type ReportWire = Report & {
  label?: string | null
  title?: string | null
  summary?: Record<string, unknown> | null
  scope?: Record<string, unknown> | null
}

/* ---------- formatted snapshot detail ---------- */
/* Mirrors Backend/app/services/pdf_export.py: the same sections, the
 * same fields, the same "no data" behaviour — rendered as tables and
 * cards instead of raw JSON. Only real snapshot values are shown;
 * a missing value renders as "—", never as an invented number. */

const MAX_ROWS = 100

function asRecord(v: unknown): Record<string, unknown> {
  return typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : {}
}

function asArr(v: unknown): unknown[] {
  return Array.isArray(v) ? v : []
}

function num(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function str(v: unknown): string | null {
  return typeof v === 'string' ? v : null
}

/** Humanize a snake_case snapshot key for display. */
function humanKey(k: string): string {
  return k.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())
}

function fmtNum(v: number): string {
  return Number.isInteger(v) ? String(v) : String(parseFloat(v.toFixed(1)))
}

function fmtVal(v: unknown, yes: string, no: string): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'boolean') return v ? yes : no
  if (typeof v === 'number') return fmtNum(v)
  if (typeof v === 'string') return v
  if (Array.isArray(v)) return v.map((x) => fmtVal(x, yes, no)).join(', ')
  if (typeof v === 'object') {
    return Object.entries(v as Record<string, unknown>)
      .map(([k, val]) => `${humanKey(k)}: ${fmtVal(val, yes, no)}`)
      .join(' · ')
  }
  return '—'
}

/** Backend percentages are fractions (0.2 = 20%). */
function fmtPct(v: unknown): string {
  const n = num(v)
  return n === null ? '—' : `${(n * 100).toFixed(1)}%`
}

function fmtScore(v: unknown): string {
  const n = num(v)
  return n === null ? '—' : String(parseFloat(n.toFixed(1)))
}

const SUMMARY_LABELS: Record<Lang, Record<string, string>> = {
  vi: {
    trs_score: 'Điểm rủi ro TRS',
    trs_band: 'Mức rủi ro',
    total_findings: 'Phát hiện ghi nhận',
    confirmed_findings: 'Phát hiện đã xác nhận',
    total_sessions: 'Tổng phiên',
    overall_conversion: 'Tỉ lệ hoàn tất đơn',
    top_abandonment_step: 'Bước khách không tiếp tục nhiều nhất',
    overall_fitness: 'Độ phù hợp quy trình',
    total_recommendations: 'Tổng khuyến nghị',
    open_recommendations: 'Khuyến nghị đang mở',
  },
  en: {
    trs_score: 'TRS risk score',
    trs_band: 'Risk band',
    total_findings: 'Recorded findings',
    confirmed_findings: 'Confirmed findings',
    total_sessions: 'Total sessions',
    overall_conversion: 'Order completion rate',
    top_abandonment_step: 'Largest drop-off step',
    overall_fitness: 'Process fitness',
    total_recommendations: 'Total recommendations',
    open_recommendations: 'Open recommendations',
  },
}

const ACTIVITY_LABELS_VI: Record<string, string> = {
  'Product Viewed': 'Xem sản phẩm',
  'Added to Cart': 'Thêm vào giỏ hàng',
  'Checkout Started': 'Bắt đầu thanh toán',
  'Payment Initiated': 'Khởi tạo thanh toán',
  'Order Completed': 'Hoàn tất đơn hàng',
  'Payment Failed': 'Thanh toán thất bại',
}

function activityLabel(v: unknown, lang: Lang): string {
  const text = str(v)
  if (!text) return '—'
  return lang === 'vi' ? (ACTIVITY_LABELS_VI[text] ?? text) : text
}

function evidenceLabel(v: unknown, lang: Lang): string {
  const text = str(v)
  if (!text) return '—'
  if (text.startsWith('TRS:')) {
    const component = text.slice(4)
    const labels: Record<string, string> =
      lang === 'vi'
        ? {
            severity: 'Mức nghiêm trọng',
            visibility: 'Mức hiển thị',
            user_control: 'Quyền kiểm soát của người dùng',
            evidence_confidence: 'Độ tin cậy bằng chứng',
          }
        : {
            severity: 'Severity',
            visibility: 'Visibility',
            user_control: 'User control',
            evidence_confidence: 'Evidence confidence',
          }
    return `TRS — ${labels[component] ?? component}`
  }
  if (text.includes(' -> ')) {
    const [left, right] = text.split(' -> ')
    return `${activityLabel(left, lang)} → ${activityLabel(right, lang)}`
  }
  return activityLabel(text, lang)
}

const ENUM_LABELS: Record<Lang, Record<string, string>> = {
  vi: {
    generated: 'Đã tạo', computed: 'Đã tính', draft: 'Bản nháp', pending_review: 'Chờ duyệt',
    approved: 'Đã duyệt', rejected: 'Đã từ chối', in_progress: 'Đang thực hiện', completed: 'Đã hoàn thành',
    cancelled: 'Đã hủy', queued: 'Đang chờ', running: 'Đang chạy', failed: 'Thất bại', partial: 'Một phần',
    succeeded: 'Thành công', finding: 'Phát hiện dark pattern', journey: 'Hành trình khách hàng',
    bottleneck: 'Điểm nghẽn quy trình', risk: 'Rủi ro', low: 'Thấp', medium: 'Trung bình', high: 'Cao',
    critical: 'Rất cao', unscored: 'Chưa chấm điểm', browser: 'Trình duyệt', http: 'HTTP',
    playwright: 'Trình duyệt tự động', manual: 'Thủ công', missing_step: 'Thiếu bước',
    extra_step: 'Thừa bước', wrong_order: 'Sai thứ tự', repeated_step: 'Lặp bước',
    good: 'Tốt', watch: 'Cần chú ý', bad: 'Chưa tốt', no_data: 'Chưa đủ dữ liệu', none: 'Không',
    management: 'Báo cáo quản lý', staff: 'Báo cáo nhân viên',
    audit: 'Kiểm toán website', dark_pattern_findings: 'Phát hiện dark pattern',
    customer_journey: 'Hành trình khách hàng', process_mining: 'Khai phá quy trình',
    risk_assessment: 'Đánh giá rủi ro', management_summary: 'Tóm tắt quản lý',
    improvement_progress: 'Tiến triển cải thiện', unified: 'Báo cáo tổng hợp',
    'Scarcity message: only a few items left': 'Thông điệp khan hiếm: chỉ còn vài sản phẩm',
  },
  en: {
    generated: 'Generated', computed: 'Computed', draft: 'Draft', pending_review: 'Pending review',
    approved: 'Approved', rejected: 'Rejected', in_progress: 'In progress', completed: 'Completed',
    cancelled: 'Cancelled', queued: 'Queued', running: 'Running', failed: 'Failed', partial: 'Partial',
    succeeded: 'Succeeded', finding: 'Dark-pattern finding', journey: 'Customer journey',
    bottleneck: 'Process bottleneck', risk: 'Risk', low: 'Low', medium: 'Medium', high: 'High',
    critical: 'Very high', unscored: 'Unscored', browser: 'Browser', http: 'HTTP',
    playwright: 'Automated browser', manual: 'Manual', missing_step: 'Missing step',
    extra_step: 'Extra step', wrong_order: 'Wrong order', repeated_step: 'Repeated step',
    good: 'Good', watch: 'Watch', bad: 'Needs work', no_data: 'Not enough data', none: 'None',
    management: 'Management report', staff: 'Staff report',
    audit: 'Website audit', dark_pattern_findings: 'Dark-pattern findings',
    customer_journey: 'Customer journey', process_mining: 'Process mining',
    risk_assessment: 'Risk assessment', management_summary: 'Management summary',
    improvement_progress: 'Improvement progress', unified: 'Unified report',
  },
}

function enumLabel(v: unknown, lang: Lang): string {
  const text = str(v)
  if (!text) return '—'
  return ENUM_LABELS[lang][text] ?? text
}

function countsLabel(v: unknown, lang: Lang): string {
  const entries = Object.entries(asRecord(v)).filter(([, n]) => typeof n === 'number')
  return entries.length ? entries.map(([k, n]) => `${enumLabel(k, lang)}: ${n}`).join(' · ') : '—'
}

function AssessmentBlock({ assessment, s, lang }: { assessment: unknown; s: Record<string, string>; lang: Lang }) {
  const a = asRecord(assessment)
  const text = asRecord(a[lang])
  if (!str(text.conclusion)) return null
  const problems = asArr(text.problems).map(String)
  const steps = asArr(text.steps).map(String)
  return (
    <div className="rounded-md border bg-muted/40 p-3 text-sm">
      <p><span className="font-semibold">{s.verdict}: {enumLabel(a.verdict, lang)}</span>
        {str(a.severity) && a.severity !== 'none' ? ` — ${s.colSeverity}: ${enumLabel(a.severity, lang)}` : ''}. {str(text.conclusion)}</p>
      {problems.length > 0 ? <p className="mt-1"><span className="font-medium">{s.problems}:</span> {problems.join('; ')}</p> : null}
      {steps.length > 0 ? (
        <ol className="mt-1 list-decimal space-y-1 pl-5">
          {steps.map((step, i) => <li key={i}>{step}</li>)}
        </ol>
      ) : null}
    </div>
  )
}

function summaryValue(key: string, value: unknown, lang: Lang, yes: string, no: string): string {
  if (key === 'trs_score') return fmtScore(value)
  if (key === 'trs_band') {
    const band = str(value)
    const labels: Record<string, string> =
      lang === 'vi'
        ? { low: 'Thấp', medium: 'Trung bình', high: 'Cao', critical: 'Rất cao' }
        : { low: 'Low', medium: 'Medium', high: 'High', critical: 'Very high' }
    return band ? (labels[band] ?? band) : '—'
  }
  if (key === 'overall_conversion' || key === 'overall_fitness') return fmtPct(value)
  if (key === 'top_abandonment_step') return activityLabel(value, lang)
  return fmtVal(value, yes, no)
}

function capNote(s: Record<string, string>, total: number): string {
  return s.showingFirst
    .replace('{n}', String(MAX_ROWS))
    .replace('{total}', String(total))
}

function DetailSection({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) {
  return (
    <div>
      <h4 className="mb-2 text-sm font-semibold">{title}</h4>
      {children}
    </div>
  )
}

function KvTable({
  rows,
  yes,
  no,
}: {
  rows: [string, unknown][]
  yes: string
  no: string
}) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableBody>
          {rows.map(([k, v]) => (
            <TableRow key={k}>
              <TableCell className="w-48 font-medium">{k}</TableCell>
              <TableCell className="break-words">{fmtVal(v, yes, no)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function CapNote({ s, total }: { s: Record<string, string>; total: number }) {
  if (total <= MAX_ROWS) return null
  return <p className="mt-2 text-xs text-muted-foreground">{capNote(s, total)}</p>
}

type DetailStrings = Record<string, string>

type SectionProps = {
  s: DetailStrings
  noData: string
}

type RecordSectionProps = SectionProps & {
  section: Record<string, unknown>
}

type NullableSectionProps = SectionProps & {
  section: Record<string, unknown> | null
}

function AuditSection({ section: audit, s, noData }: RecordSectionProps) {
  const { lang } = useLang()
  const jobs = asArr(audit.jobs)
  if (jobs.length === 0) {
    return <p className="text-sm text-muted-foreground">{noData}</p>
  }
  const shown = jobs.slice(0, MAX_ROWS)
  return (
    <div className="space-y-3">
      <KvTable
        rows={[
          [s.totalJobs, audit.total_jobs],
          [s.pagesCollected, audit.pages_collected],
          [s.pagesFailed, audit.pages_failed],
          [s.evidenceFiles, audit.evidence_files],
        ]}
        yes={s.yes}
        no={s.no}
      />
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{s.colStatus}</TableHead>
              <TableHead>{s.colStartUrl}</TableHead>
              <TableHead>{s.colPages}</TableHead>
              <TableHead>{s.colFailed}</TableHead>
              <TableHead>{s.colMode}</TableHead>
              <TableHead>{s.colCreated}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((j) => {
              const job = asRecord(j)
              return (
                <TableRow key={str(job.id) ?? String(job.start_url)}>
                  <TableCell>{enumLabel(job.status, lang)}</TableCell>
                  <TableCell className="break-all">{fmtVal(job.start_url, s.yes, s.no)}</TableCell>
                  <TableCell>{fmtVal(job.pages_collected, s.yes, s.no)}</TableCell>
                  <TableCell>{fmtVal(job.pages_failed, s.yes, s.no)}</TableCell>
                  <TableCell>{enumLabel(job.execution_mode, lang)}</TableCell>
                  <TableCell>{fmtVal(str(job.created_at)?.slice(0, 16).replace('T', ' ') ?? null, s.yes, s.no)}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
      <CapNote s={s} total={jobs.length} />
    </div>
  )
}

function FindingsSection({ section: findings, s, noData }: RecordSectionProps) {
  const { lang } = useLang()
  const rows = asArr(findings.findings)
  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">{noData}</p>
  }
  const shown = rows.slice(0, MAX_ROWS)
  // Snapshot values stay frozen English; only the displayed labels
  // are localised (batch #17).
  const counts = (v: unknown, label: (val: string, l: Lang) => string) => {
    const out: Record<string, number> = {}
    for (const [k, val] of Object.entries(asRecord(v))) {
      if (typeof val === 'number') out[label(k, lang)] = val
    }
    return out
  }
  const enumCell = (v: unknown, label: (val: string, l: Lang) => string) =>
    v === null || v === undefined || v === '' ? '—' : label(String(v), lang)
  return (
    <div className="space-y-3">
      <KvTable
        rows={[
          [s.totalFindings, findings.total],
          [s.colCategory, counts(findings.by_category, categoryLabel)],
          [s.colSeverity, counts(findings.by_severity, severityLabel)],
          [s.colStatus, counts(findings.by_status, statusLabel)],
        ]}
        yes={s.yes}
        no={s.no}
      />
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{s.colRule}</TableHead>
              <TableHead>{s.colCategory}</TableHead>
              <TableHead>{s.colSeverity}</TableHead>
              <TableHead>{s.colStatus}</TableHead>
              <TableHead>{s.colConfidence}</TableHead>
              <TableHead>{s.colPageUrl}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((f) => {
              const row = asRecord(f)
              return (
                <TableRow key={str(row.id) ?? String(row.rule_id)}>
                  <TableCell className="font-medium">{fmtVal(row.rule_id, s.yes, s.no)}</TableCell>
                  <TableCell>{enumCell(row.category, categoryLabel)}</TableCell>
                  <TableCell>{enumCell(row.severity, severityLabel)}</TableCell>
                  <TableCell>{enumCell(row.status, statusLabel)}</TableCell>
                  <TableCell>{fmtVal(row.confidence, s.yes, s.no)}</TableCell>
                  <TableCell className="break-all">{fmtVal(row.page_url, s.yes, s.no)}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
      <CapNote s={s} total={rows.length} />
    </div>
  )
}

function JourneySection({ section: journey, s, noData }: NullableSectionProps) {
  const { lang } = useLang()
  if (!journey) {
    return <p className="text-sm text-muted-foreground">{s.needsWebsiteNote}</p>
  }
  const totals = asRecord(journey.totals)
  const abandonment = asRecord(journey.abandonment)
  const steps = asArr(journey.funnel)
  return (
    <div className="space-y-3">
      <KvTable
        rows={[
          [s.totalSessions, totals.total_sessions],
          [s.totalEvents, totals.total_events],
          [s.totalCases, totals.total_cases],
          [s.completedSessions, totals.completed_sessions],
          [s.topAbandonment, activityLabel(abandonment.top_abandonment_step, lang)],
        ]}
        yes={s.yes}
        no={s.no}
      />
      {steps.length === 0 ? (
        <p className="text-sm text-muted-foreground">{noData}</p>
      ) : (
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{s.colStep}</TableHead>
                <TableHead>{s.colActivity}</TableHead>
                <TableHead>{s.colSessions}</TableHead>
                <TableHead>{s.colConvPrev}</TableHead>
                <TableHead>{s.colOverallConv}</TableHead>
                <TableHead>{s.colDropOff}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {steps.map((st, i) => {
                const step = asRecord(st)
                return (
                  <TableRow key={`${step.activity}-${i}`}>
                    <TableCell>{fmtVal(step.step ?? i + 1, s.yes, s.no)}</TableCell>
                    <TableCell className="font-medium">{activityLabel(step.activity, lang)}</TableCell>
                    <TableCell>{fmtVal(step.sessions_reached, s.yes, s.no)}</TableCell>
                    <TableCell>{fmtPct(step.conversion_from_previous)}</TableCell>
                    <TableCell>{fmtPct(step.overall_conversion)}</TableCell>
                    <TableCell>{fmtVal(step.dropoff_sessions, s.yes, s.no)}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  )
}

function MiningSection({ section: mining, s, noData }: NullableSectionProps) {
  const { lang } = useLang()
  if (!mining) {
    return <p className="text-sm text-muted-foreground">{s.needsWebsiteNote}</p>
  }
  const totals = asRecord(mining.totals)
  const conformance = asRecord(mining.conformance)
  const bottlenecks = asRecord(mining.bottlenecks)
  const slowest = asRecord(bottlenecks.slowest_transition)
  const slowestText =
    Object.keys(slowest).length > 0
      ? `${activityLabel(slowest.from_activity, lang)} → ${activityLabel(slowest.to_activity, lang)} (${fmtVal(slowest.median_seconds, s.yes, s.no)} s)`
      : '—'
  const edges = asArr(asRecord(mining.dfg).edges)
  const variants = asArr(mining.variants)
  const transitions = asArr(bottlenecks.transitions)

  // Top-5 improvement points (batch #7, item I): one per problem
  // type, each with the numbers as evidence, computed from the
  // stored snapshot only — no new data, no new engine. Items without
  // evidence are left out. Snapshots created before batch #7 lack
  // skipped_steps / repeat_summary, so those items simply don't
  // appear for them.
  const numOf = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : 0)
  const improvements: { label: string; evidence: string }[] = []
  const slowestTr = transitions
    .map((t) => asRecord(t))
    .filter((tr) => typeof tr.median_seconds === 'number')
    .sort((a, b) => numOf(b.median_seconds) - numOf(a.median_seconds))[0]
  if (slowestTr) {
    improvements.push({
      label: s.impLongestWait,
      evidence: `${activityLabel(slowestTr.from_activity, lang)} → ${activityLabel(slowestTr.to_activity, lang)} — ${fmtVal(slowestTr.median_seconds, s.yes, s.no)} s (${fmtVal(slowestTr.count, s.yes, s.no)} ${s.impTimes})`,
    })
  }
  const mostRepeated = asArr(conformance.repeat_summary)
    .map((r) => asRecord(r))
    .filter((r) => numOf(r.extra_occurrences) > 0)
    .sort((a, b) => numOf(b.extra_occurrences) - numOf(a.extra_occurrences))[0]
  if (mostRepeated) {
    improvements.push({
      label: s.impMostRepeats,
      evidence: `${activityLabel(mostRepeated.activity, lang)} — ${fmtVal(mostRepeated.extra_occurrences, s.yes, s.no)} ${s.impTimes} (${fmtVal(mostRepeated.traces_with_repeat, s.yes, s.no)} ${s.impCases})`,
    })
  }
  const mostSkipped = asArr(conformance.skipped_steps)
    .map((x) => asRecord(x))
    .filter((x) => numOf(x.cases) > 0)
    .sort((a, b) => numOf(b.cases) - numOf(a.cases))[0]
  if (mostSkipped) {
    const share = numOf(mostSkipped.share)
    improvements.push({
      label: s.impMostSkipped,
      evidence: `${activityLabel(mostSkipped.activity, lang)} — ${fmtVal(mostSkipped.cases, s.yes, s.no)} ${s.impCases} (${(share * 100).toFixed(1)}%)`,
    })
  }
  const devCounts = new Map<string, number>()
  for (const c of asArr(conformance.cases)) {
    for (const d of asArr(asRecord(c).deviations)) {
      const dtype = asRecord(d).type
      if (typeof dtype === 'string' && dtype) {
        devCounts.set(dtype, (devCounts.get(dtype) ?? 0) + 1)
      }
    }
  }
  const topDev = [...devCounts.entries()].sort((a, b) => b[1] - a[1])[0]
  if (topDev) {
    improvements.push({
      label: s.impTopDeviation,
      evidence: `${enumLabel(topDev[0], lang)} — ${topDev[1]} ${s.impTimes}`,
    })
  }
  const refSteps = asArr(asRecord(conformance.reference_model).steps).map((x) => String(x))
  const topVariant = variants
    .map((v) => asRecord(v))
    .filter((v) => {
      const acts = asArr(v.activities).map((a) => String(a))
      return refSteps.length > 0 && acts.join('|') !== refSteps.join('|')
    })
    .sort((a, b) => numOf(b.trace_count) - numOf(a.trace_count))[0]
  if (topVariant) {
    improvements.push({
      label: s.impTopVariant,
      evidence: `${asArr(topVariant.activities).map((a) => activityLabel(a, lang)).join(' → ')} — ${fmtVal(topVariant.trace_count, s.yes, s.no)} ${s.impCases}`,
    })
  }

  return (
    <div className="space-y-4">
      <KvTable
        rows={[
          [s.totalTraces, totals.total_traces],
          [s.totalEvents, totals.total_events],
          [s.totalTransitions, totals.total_transitions],
          [s.fitness, fmtPct(conformance.overall_fitness)],
          [s.conforming, conformance.conforming_cases],
          [s.nonConforming, conformance.non_conforming_cases],
          [s.slowest, slowestText],
        ]}
        yes={s.yes}
        no={s.no}
      />
      {improvements.length > 0 ? (
        <div>
          <h3 className="mb-2 font-medium">{s.topImprovements}</h3>
          <ol className="list-decimal space-y-1 pl-5 text-sm">
            {improvements.map((item, i) => (
              <li key={i}>
                <span className="font-medium">{item.label}:</span> {item.evidence}
              </li>
            ))}
          </ol>
        </div>
      ) : null}
      {edges.length === 0 && variants.length === 0 ? (
        <p className="text-sm text-muted-foreground">{noData}</p>
      ) : (
        <>
          {edges.length > 0 ? (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.colFrom}</TableHead>
                    <TableHead>{s.colTo}</TableHead>
                    <TableHead>{s.colCount}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {edges.slice(0, MAX_ROWS).map((e, i) => {
                    const edge = asRecord(e)
                    return (
                      <TableRow key={i}>
                        <TableCell>{activityLabel(edge.from_activity, lang)}</TableCell>
                        <TableCell>{activityLabel(edge.to_activity, lang)}</TableCell>
                        <TableCell>{fmtVal(edge.count, s.yes, s.no)}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
              <CapNote s={s} total={edges.length} />
            </div>
          ) : null}
          {variants.length > 0 ? (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.colSequence}</TableHead>
                    <TableHead>{s.colTraces}</TableHead>
                    <TableHead>{s.colPercentage}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {variants.slice(0, MAX_ROWS).map((v, i) => {
                    const variant = asRecord(v)
                    const activities = asArr(variant.activities)
                      .map((a) => activityLabel(a, lang))
                      .join(' → ')
                    return (
                      <TableRow key={i}>
                        <TableCell>{activities}</TableCell>
                        <TableCell>{fmtVal(variant.trace_count, s.yes, s.no)}</TableCell>
                        <TableCell>{fmtPct(variant.percentage)}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
              <CapNote s={s} total={variants.length} />
            </div>
          ) : null}
          {transitions.length > 0 ? (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.colFrom}</TableHead>
                    <TableHead>{s.colTo}</TableHead>
                    <TableHead>{s.colCount}</TableHead>
                    <TableHead>{s.colMedian}</TableHead>
                    <TableHead>{s.colMean}</TableHead>
                    <TableHead>{s.colMin}</TableHead>
                    <TableHead>{s.colMax}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {transitions.slice(0, MAX_ROWS).map((t, i) => {
                    const tr = asRecord(t)
                    return (
                      <TableRow key={i}>
                        <TableCell>{activityLabel(tr.from_activity, lang)}</TableCell>
                        <TableCell>{activityLabel(tr.to_activity, lang)}</TableCell>
                        <TableCell>{fmtVal(tr.count, s.yes, s.no)}</TableCell>
                        <TableCell>{fmtVal(tr.median_seconds, s.yes, s.no)}</TableCell>
                        <TableCell>{fmtVal(tr.mean_seconds, s.yes, s.no)}</TableCell>
                        <TableCell>{fmtVal(tr.min_seconds, s.yes, s.no)}</TableCell>
                        <TableCell>{fmtVal(tr.max_seconds, s.yes, s.no)}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
              <CapNote s={s} total={transitions.length} />
            </div>
          ) : null}
        </>
      )}
    </div>
  )
}

function RiskSection({ section: risk, s, noData }: RecordSectionProps) {
  const { lang } = useLang()
  const latest = asRecord(risk.latest)
  const assessments = asArr(risk.assessments)
  if (Object.keys(latest).length === 0 && assessments.length === 0) {
    return <p className="text-sm text-muted-foreground">{noData}</p>
  }
  const components = asRecord(latest.components)
  return (
    <div className="space-y-3">
      {Object.keys(latest).length > 0 ? (
        <KvTable
          rows={[
            [s.latestScore, fmtScore(latest.score)],
            [s.latestBand, enumLabel(latest.band, lang)],
            [s.colFormula, latest.formula_version],
            [lang === 'vi' ? 'S — Mức nghiêm trọng' : 'S — Severity', fmtScore(components.severity)],
            [lang === 'vi' ? 'V — Mức hiển thị' : 'V — Visibility', fmtScore(components.visibility)],
            [lang === 'vi' ? 'U — Quyền kiểm soát của người dùng' : 'U — User control', fmtScore(components.user_control)],
            [lang === 'vi' ? 'E — Độ tin cậy bằng chứng' : 'E — Evidence confidence', fmtScore(components.evidence_confidence)],
            [s.colComputedAt, str(latest.computed_at)?.slice(0, 19) ?? null],
          ]}
          yes={s.yes}
          no={s.no}
        />
      ) : null}
      {assessments.length > 0 ? (
        <div className="overflow-x-auto">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{s.colScore}</TableHead>
                <TableHead>{s.colBand}</TableHead>
                <TableHead>{s.colStatus}</TableHead>
                <TableHead>{s.colFormula}</TableHead>
                <TableHead>{s.colComputedAt}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {assessments.slice(0, MAX_ROWS).map((a) => {
                const row = asRecord(a)
                return (
                  <TableRow key={str(row.id) ?? String(row.computed_at)}>
                    <TableCell>{fmtScore(row.score)}</TableCell>
                    <TableCell>{enumLabel(row.band, lang)}</TableCell>
                    <TableCell>{enumLabel(row.status, lang)}</TableCell>
                    <TableCell>{fmtVal(row.formula_version, s.yes, s.no)}</TableCell>
                    <TableCell>{fmtVal(str(row.computed_at)?.slice(0, 19) ?? null, s.yes, s.no)}</TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
          <CapNote s={s} total={assessments.length} />
        </div>
      ) : null}
    </div>
  )
}

function RecommendationsSection({ section: recs, s, noData }: RecordSectionProps) {
  const { lang } = useLang()
  const items = asArr(recs.items)
  if (items.length === 0) {
    return <p className="text-sm text-muted-foreground">{noData}</p>
  }
  const shown = items.slice(0, MAX_ROWS)
  return (
    <div className="space-y-3">
      <KvTable
        rows={[
          [s.totalRecs, recs.total],
          [s.openRecs, recs.open],
          [s.colStatus, countsLabel(recs.by_status, lang)],
          [s.colPriority, countsLabel(recs.by_priority, lang)],
        ]}
        yes={s.yes}
        no={s.no}
      />
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{s.colTitle}</TableHead>
              <TableHead>{s.colSource}</TableHead>
              <TableHead>{s.colStatus}</TableHead>
              <TableHead>{s.colPriority}</TableHead>
              <TableHead>{s.colBps}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((r) => {
              const row = asRecord(r)
              return (
                <TableRow key={str(row.id) ?? String(row.title)}>
                  <TableCell className="font-medium">{enumLabel(row.title, lang)}</TableCell>
                  <TableCell>{enumLabel(row.source_type, lang)}</TableCell>
                  <TableCell>{enumLabel(row.status, lang)}</TableCell>
                  <TableCell>{enumLabel(row.priority, lang)}</TableCell>
                  <TableCell>{fmtScore(row.bps_score)}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
      <CapNote s={s} total={items.length} />
    </div>
  )
}

function RiskTrendSection({ section: trend, s, noData }: RecordSectionProps) {
  const { lang } = useLang()
  const rows = asArr(trend.assessments)
  if (rows.length === 0) {
    return <p className="text-sm text-muted-foreground">{noData}</p>
  }
  const shown = rows.slice(0, MAX_ROWS)
  return (
    <div className="space-y-3">
      <KvTable
        rows={[
          [s.firstScore, fmtScore(trend.first_score)],
          [s.latestScore, fmtScore(trend.latest_score)],
          [s.trendDelta, fmtScore(trend.delta)],
        ]}
        yes={s.yes}
        no={s.no}
      />
      <div className="overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>{s.colScore}</TableHead>
              <TableHead>{s.colBand}</TableHead>
              <TableHead>{s.colComputedAt}</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((a, i) => {
              const row = asRecord(a)
              return (
                <TableRow key={str(row.assessment_id) ?? i}>
                  <TableCell>{fmtScore(row.score)}</TableCell>
                  <TableCell>{enumLabel(row.band, lang)}</TableCell>
                  <TableCell>{fmtVal(str(row.computed_at)?.slice(0, 19) ?? null, s.yes, s.no)}</TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </div>
      <CapNote s={s} total={rows.length} />
    </div>
  )
}

/** Batch 26.12: the unified report's narrative — meaning, issues,
 *  causes and AI-prioritised actions, written at generation time.
 *  The AI badge shows only when the snapshot says this language
 *  was written by Gemini (ai_generated). */
function NarrativeSection({
  section: narrative,
  s,
  lang,
  management = false,
}: {
  section: Record<string, unknown>
  s: DetailStrings
  lang: Lang
  management?: boolean
}) {
  const aiGenerated = asRecord(narrative.ai_generated)
  const isAi = aiGenerated[lang] === true
  const meaning = asRecord(narrative.meaning)
  const meaningText = str(meaning[lang])?.replaceAll('%%', '%')
  const issues = asArr(asRecord(narrative.issues)[lang])
  const causes = asArr(asRecord(narrative.causes)[lang])
  const actions = asArr(narrative.actions)
  return (
    <div className="space-y-4">
      <Badge variant="outline">{isAi ? s.aiLabel : s.ruleLabel}</Badge>
      {meaningText ? (
        <div>
          <h4 className="mb-2 text-sm font-semibold">{s.secMeaning}</h4>
          <div className="space-y-3">
            {meaningText
            .split('\n\n')
            .filter((para) => !para.startsWith('Ưu tiên làm trước') && !para.startsWith('Do first'))
            .map((para, i) => (
              <p key={i} className="whitespace-pre-line text-sm leading-relaxed">
                {para}
              </p>
            ))}
          </div>
        </div>
      ) : null}
      {actions.length > 0 ? (
        <div>
          <h4 className="mb-2 text-sm font-semibold">{s.secActions}</h4>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{s.colTitle}</TableHead>
                  <TableHead>{s.colAction}</TableHead>
                  <TableHead>{s.colExpectedImpact}</TableHead>
                  <TableHead>{s.colBps}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {actions.slice(0, MAX_ROWS).map((item, i) => {
                  const row = asRecord(item)
                  const title = asRecord(row.title)
                  const action = asRecord(row.action)
                  const impact = asRecord(row.expected_impact)
                  const impactText = str(impact[lang])
                    ?.split(' Overall conversion rises above ')[0]
                    .split(' Tỉ lệ chuyển đổi chung tăng lên trên ')[0]
                  return (
                    <TableRow key={str(row.recommendation_id) ?? i}>
                      <TableCell className="font-medium">
                        {fmtVal(title[lang], s.yes, s.no)}
                      </TableCell>
                      <TableCell>{fmtVal(action[lang], s.yes, s.no)}</TableCell>
                      <TableCell>{impactText ?? '—'}</TableCell>
                      <TableCell>{fmtScore(row.bps_score)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
            <CapNote s={s} total={actions.length} />
          </div>
        </div>
      ) : null}
      <div>
        <h4 className="mb-2 text-sm font-semibold">{s.secIssues}</h4>
        {issues.length === 0 ? (
          <p className="text-sm text-muted-foreground">{s.noIssues}</p>
        ) : (
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{s.colSeverity}</TableHead>
                  <TableHead>{s.colWhere}</TableHead>
                  <TableHead>{s.colIssue}</TableHead>
                  {management ? null : <TableHead>{s.colEvidence}</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {issues.slice(0, MAX_ROWS).map((item, i) => {
                  const row = asRecord(item)
                  const severity =
                    typeof row.severity === 'string' ? row.severity : ''
                  return (
                    <TableRow key={i}>
                      <TableCell>
                        {severity ? severityLabel(severity, lang) : '—'}
                      </TableCell>
                      <TableCell>{fmtVal(row.where, s.yes, s.no)}</TableCell>
                      <TableCell>{fmtVal(row.text, s.yes, s.no)}</TableCell>
                      {management ? null : <TableCell>{evidenceLabel(row.evidence, lang)}</TableCell>}
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
            <CapNote s={s} total={issues.length} />
          </div>
        )}
      </div>
      {management ? null : (
      <div>
        <h4 className="mb-2 text-sm font-semibold">{s.secCauses}</h4>
        {causes.length === 0 ? (
          <p className="text-sm text-muted-foreground">{s.noCauses}</p>
        ) : (
          <ul className="list-disc space-y-2 pl-5 text-sm">
            {causes.slice(0, MAX_ROWS).map((item, i) => {
              const row = asRecord(item)
              return (
                <li key={i}>
                  <span className="font-medium">
                    {evidenceLabel(row.evidence, lang)}:
                  </span>{' '}
                  {fmtVal(row.text, s.yes, s.no)}
                </li>
              )
            })}
          </ul>
        )}
        <CapNote s={s} total={causes.length} />
      </div>
      )}
    </div>
  )
}

/** Batch 26.12: the unified report's progress — key numbers vs
 *  the most recent previous unified report for the same scope.
 *  A first report honestly says there is no previous report. */
function ProgressSection({
  section: progress,
  s,
  noData,
  lang,
}: RecordSectionProps & { lang: Lang }) {
  const metrics = asRecord(progress.metrics)
  const entries = Object.entries(metrics)
  if (!str(progress.previous_report_id)) {
    return <p className="text-sm text-muted-foreground">{s.noPrevious}</p>
  }
  if (entries.length === 0) {
    return <p className="text-sm text-muted-foreground">{noData}</p>
  }
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{s.colMetric}</TableHead>
            <TableHead>{s.colPrevious}</TableHead>
            <TableHead>{s.colCurrent}</TableHead>
            <TableHead>{s.colChange}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {entries.map(([key, value]) => {
            const m = asRecord(value)
            return (
              <TableRow key={key}>
                <TableCell className="font-medium">
                  {SUMMARY_LABELS[lang][key] ?? humanKey(key)}
                </TableCell>
                <TableCell>{summaryValue(key, m.previous, lang, s.yes, s.no)}</TableCell>
                <TableCell>{summaryValue(key, m.current, lang, s.yes, s.no)}</TableCell>
                <TableCell>{summaryValue(key, m.delta, lang, s.yes, s.no)}</TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}

/** Formatted, read-only rendering of one stored report snapshot. */
function ReportDetail({
  detail,
  orgId,
  s,
  noData,
  lang,
}: {
  detail: ReportWire
  orgId: string
  s: Record<string, string>
  noData: string
  lang: Lang
}) {
  const content = asRecord(detail.content)
  const timeZone = useOrgTimezone()
  const sections = asRecord(content.sections)
  const summary = asRecord(detail.summary)
  const website = asRecord(content.website)
  const org = asRecord(content.organization)
  const period = asRecord(content.period)
  const limitations = asArr(content.limitations)
  const type = str(content.report_type) ?? detail.report_type
  // Batch #18: plain-language executive summary, first section of a
  // Management Summary. Reports created before this batch have no
  // `executive_summary` key — asRecord gives {} and str gives null,
  // so nothing renders and nothing breaks.
  const execSection = asRecord(sections.executive_summary)
  const execText = (lang === 'vi' ? str(execSection.text_vi) : str(execSection.text_en))?.replaceAll('%%', '%')
  const generatedBy = detail.generated_by_name
    ? detail.generated_by_email
      ? `${detail.generated_by_name} (${detail.generated_by_email})`
      : detail.generated_by_name
    : (detail.generated_by_email ?? detail.generated_by_id)
  const storedAudience = str(content.audience) ?? detail.audience ?? 'staff'
  const [audience, setAudience] = useState<string>(storedAudience)
  const management = type === 'unified' && audience === 'management'
  const assessments = asRecord(content.section_assessments)
  const websiteText =
    Object.keys(website).length > 0
      ? `${fmtVal(website.name, s.yes, s.no)} — ${fmtVal(website.url, s.yes, s.no)}`
      : s.orgWideDetail

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">
        <Button asChild size="sm">
          <a
            href={reportApi.exportUrl(orgId, detail.id, 'json')}
            target="_blank"
            rel="noreferrer"
          >
            {s.exportJson}
          </a>
        </Button>
        <Button asChild size="sm" variant="outline">
          <a
            href={reportApi.exportUrl(orgId, detail.id, 'csv', audience)}
            target="_blank"
            rel="noreferrer"
          >
            {s.exportCsv}
          </a>
        </Button>
        <Button asChild size="sm" variant="outline">
          <a
            href={reportApi.exportUrl(orgId, detail.id, 'pdf', audience)}
            target="_blank"
            rel="noreferrer"
          >
            {s.exportPdf}
          </a>
        </Button>
        {type === 'unified' ? (
          <>
            <Button size="sm" variant={management ? 'default' : 'outline'} onClick={() => setAudience('management')}>{s.management}</Button>
            <Button size="sm" variant={!management ? 'default' : 'outline'} onClick={() => setAudience('staff')}>{s.staff}</Button>
          </>
        ) : null}
      </div>

      <KvTable
        rows={[
          [s.reportType, type === 'unified' ? enumLabel(audience, lang) : enumLabel(type, lang)],
          [s.orgLabel, org.name],
          [s.website, websiteText],
          [s.periodStart, str(period.start)?.slice(0, 16).replace('T', ' ') ?? null],
          [s.periodEnd, str(period.end)?.slice(0, 16).replace('T', ' ') ?? null],
          [s.generatedAt, fmtDate(detail.generated_at, timeZone)],
          [s.generatedBy, generatedBy],
        ]}
        yes={s.yes}
        no={s.no}
      />
      {type === 'management_summary' && execText ? (
        <DetailSection title={s.secExecutive}>
          <div className="space-y-3">
            {execText.split('\n\n').map((para, i) => (
              <p key={i} className="whitespace-pre-line text-sm leading-relaxed">
                {para}
              </p>
            ))}
          </div>
        </DetailSection>
      ) : null}

      {type === 'unified' ? (
        <DetailSection title={s.secNarrative}>
          <NarrativeSection
            section={asRecord(sections.narrative)}
            s={s}
            lang={lang}
            management={management}
          />
        </DetailSection>
      ) : null}
      {Object.keys(summary).length > 0 ? (
        <DetailSection title={s.summary}>
          <KvTable
            rows={Object.entries(summary).map(
              ([k, v]): [string, unknown] => [
                SUMMARY_LABELS[lang][k] ?? humanKey(k),
                summaryValue(k, v, lang, s.yes, s.no),
              ],
            )}
            yes={s.yes}
            no={s.no}
          />
        </DetailSection>
      ) : null}

      {type === 'unified' ? (
        <DetailSection title={s.secProgress}>
          <ProgressSection
            section={asRecord(sections.progress)}
            s={s}
            noData={noData}
            lang={lang}
          />
        </DetailSection>
      ) : null}

      {management ? (
        <div className="space-y-3">
          {(['audit','findings','journey','process_mining','risk','recommendations'] as const).map((name) => (
            <AssessmentBlock key={name} assessment={assessments[name]} s={s} lang={lang} />
          ))}
        </div>
      ) : null}
      {!management && (type === 'audit' || type === 'management_summary' || type === 'unified') ? (
        <DetailSection title={s.secAudit}>
          <AuditSection
            section={asRecord(sections.audit)}
            s={s}
            noData={noData}
          />
          <AssessmentBlock assessment={assessments.audit} s={s} lang={lang} />
        </DetailSection>
      ) : null}
      {!management && (type === 'dark_pattern_findings' ||
      type === 'management_summary' ||
      type === 'improvement_progress' ||
      type === 'unified') ? (
        <DetailSection title={s.secFindings}>
          <FindingsSection
            section={asRecord(sections.findings)}
            s={s}
            noData={noData}
          />
          <AssessmentBlock assessment={assessments.findings} s={s} lang={lang} />
        </DetailSection>
      ) : null}
      {!management && (type === 'customer_journey' || type === 'management_summary' || type === 'unified') ? (
        <DetailSection title={s.secJourney}>
          <JourneySection
            section={sections.journey ? asRecord(sections.journey) : null}
            s={s}
            noData={noData}
          />
          <AssessmentBlock assessment={assessments.journey} s={s} lang={lang} />
        </DetailSection>
      ) : null}
      {!management && (type === 'process_mining' || type === 'management_summary' || type === 'unified') ? (
        <DetailSection title={s.secMining}>
          <MiningSection
            section={sections.process_mining ? asRecord(sections.process_mining) : null}
            s={s}
            noData={noData}
          />
          <AssessmentBlock assessment={assessments.process_mining} s={s} lang={lang} />
        </DetailSection>
      ) : null}
      {!management && (type === 'risk_assessment' || type === 'management_summary' || type === 'unified') ? (
        <DetailSection title={s.secRisk}>
          <RiskSection
            section={asRecord(sections.risk)}
            s={s}
            noData={noData}
          />
          <AssessmentBlock assessment={assessments.risk} s={s} lang={lang} />
        </DetailSection>
      ) : null}
      {!management && (type === 'management_summary' || type === 'improvement_progress' || type === 'unified') ? (
        <DetailSection title={s.secRecs}>
          <RecommendationsSection
            section={asRecord(sections.recommendations)}
            s={s}
            noData={noData}
          />
          <AssessmentBlock assessment={assessments.recommendations} s={s} lang={lang} />
        </DetailSection>
      ) : null}
      {type === 'improvement_progress' ? (
        <DetailSection title={s.secRiskTrend}>
          <RiskTrendSection
            section={asRecord(sections.risk_trend)}
            s={s}
            noData={noData}
          />
        </DetailSection>
      ) : null}

      <DetailSection title={s.methodology}>
        {type === 'unified' || type === 'management_summary' ? (
          <div className="space-y-2 text-sm text-muted-foreground">
            <p>
              {lang === 'vi'
                ? 'Báo cáo tổng hợp dữ liệu kiểm toán, phát hiện dark pattern, hành trình khách hàng, khai phá quy trình, rủi ro và khuyến nghị trong cùng một bản lưu. Phần kết luận chỉ dùng số liệu trong bản lưu; khi Gemini viết, mọi con số và mã quy tắc đều được kiểm tra với bằng chứng, không đạt thì dùng bản diễn giải tự động.'
                : 'This report aggregates audit, dark-pattern findings, customer journey, process mining, risk and recommendations in one stored snapshot. The conclusion uses only snapshot data; when Gemini writes it, every number and rule ID is checked against the evidence, otherwise the automatic interpretation is used.'}
            </p>
            <ul className="list-disc space-y-1 pl-5">
              {(lang === 'vi'
                ? [
                    'Mỗi phần bằng chứng có giới hạn riêng; số liệu chỉ phản ánh dữ liệu đã ghi nhận tại thời điểm tạo báo cáo.',
                    'Diễn giải có thể bỏ sót ngữ cảnh ngoài dữ liệu; cần đối chiếu với bảng bằng chứng chi tiết.',
                    'Tiến triển so với báo cáo trước có thể thay đổi vì dữ liệu mới, không chỉ vì khuyến nghị đã thực hiện.',
                  ]
                : [
                    'Each evidence section has its own limits; values reflect only data recorded when the report was generated.',
                    'Interpretation can miss context outside the data; check it against the detailed evidence tables.',
                    'Progress versus the previous report can move because of new data, not only completed recommendations.',
                  ]
              ).map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
          </div>
        ) : (
          <div className="space-y-2 text-sm text-muted-foreground">
            {content.methodology ? <p>{fmtVal(content.methodology, s.yes, s.no)}</p> : null}
            {limitations.length > 0 ? (
              <ul className="list-disc space-y-1 pl-5">
                {limitations.map((item, i) => (
                  <li key={i}>{fmtVal(item, s.yes, s.no)}</li>
                ))}
              </ul>
            ) : null}
          </div>
        )}
      </DetailSection>

      {management ? null : (
      <details className="rounded-md border p-3">
        <summary className="cursor-pointer text-sm font-medium">{s.rawJson}</summary>
        <div className="mt-3 space-y-3">
          {detail.summary ? (
            <div>
              <h4 className="mb-1 text-sm font-medium">{s.summary}</h4>
              <pre className="max-h-48 overflow-auto rounded-md bg-muted p-3 text-xs">
                {JSON.stringify(detail.summary, null, 2)}
              </pre>
            </div>
          ) : null}
          <pre className="max-h-96 overflow-auto rounded-md bg-muted p-3 text-xs">
            {JSON.stringify(detail.content ?? {}, null, 2)}
          </pre>
        </div>
      </details>
      )}
    </div>
  )
}

export function ReportsPage() {
  const { lang, t } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const queryClient = useQueryClient()
  const [websiteId, setWebsiteId] = useState<string>('org-wide')
  const [audience, setAudience] = useState<string>('management')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const { data: websites } = useWebsites()

  const listQuery = useQuery({
    queryKey: ['reports', org?.id],
    queryFn: () => reportApi.list(org!.id),
    enabled: !!org,
  })

  const detailQuery = useQuery({
    queryKey: ['report', org?.id, selectedId],
    queryFn: () => reportApi.get(org!.id, selectedId!),
    enabled: !!org && !!selectedId,
  })

  const generate = useMutation({
    mutationFn: () => {
      const website = websiteId === 'org-wide' ? undefined : websiteId
      // Batch 26.12: there is only one report type now — the form
      // always creates a unified report.
      return reportApi.create(org!.id, {
        report_type: 'unified',
        website_id: website,
        audience,
      })
    },
    onSuccess: (report) => {
      setFormError(null)
      setSelectedId(report.id)
      void queryClient.invalidateQueries({ queryKey: ['reports'] })
    },
    onError: (err) => setFormError(toApiError(err).message),
  })

  if (orgsLoading) return <LoadingState />
  if (!org) {
    return (
      <>
        <PageHeader title={s.title} description={s.desc} />
        <EmptyState message={t.noOrganization} />
      </>
    )
  }

  const reports = (listQuery.data?.items ?? []) as ReportWire[]
  const detail = (detailQuery.data ?? null) as ReportWire | null

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <Card className="mb-6">
        <CardContent className="flex flex-wrap items-end gap-4 pt-6">
          <div className="w-80 max-w-full space-y-1">
            <label className="text-sm font-medium">{s.website}</label>
            <Select value={websiteId} onValueChange={setWebsiteId}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="org-wide">{s.orgWide}</SelectItem>
                {(websites ?? []).map((w) => (
                  <SelectItem key={w.id} value={w.id}>
                    {w.name} — {w.url}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="w-64 max-w-full space-y-1">
            <label className="text-sm font-medium">{s.audience}</label>
            <Select value={audience} onValueChange={setAudience}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                <SelectItem value="management">{s.management}</SelectItem>
                <SelectItem value="staff">{s.staff}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <Button
            onClick={() => void generate.mutate()}
            disabled={generate.isPending}
          >
            {generate.isPending ? s.generating : s.generate}
          </Button>
        </CardContent>
      </Card>

      {formError ? (
        <Alert className="mb-4">
          {t.error}: {formError}
        </Alert>
      ) : null}

      <div className="grid gap-6 xl:grid-cols-[minmax(360px,5fr)_minmax(0,7fr)]">
        <Card>
          <CardHeader>
            <CardTitle>{s.list}</CardTitle>
          </CardHeader>
          <CardContent>
            {listQuery.isLoading ? (
              <LoadingState />
            ) : listQuery.error ? (
              <ErrorState
                message={listQuery.error.message}
                onRetry={() => void listQuery.refetch()}
              />
            ) : reports.length === 0 ? (
              <EmptyState message={s.noReports} />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.reportType}</TableHead>
                    <TableHead>{s.generatedAt}</TableHead>
                    <TableHead>{s.status}</TableHead>
                    <TableHead>{t.actions}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {reports.map((r) => (
                    <TableRow
                      key={r.id}
                      className={selectedId === r.id ? 'bg-muted/50' : undefined}
                    >
                      <TableCell>
                        <div className="font-medium">
                          {r.report_type === 'unified' ? enumLabel(r.audience ?? 'staff', lang) : enumLabel(r.report_type, lang)}
                        </div>
                        <div className="text-xs text-muted-foreground">
                          {(r.title ?? '').replace('Unified Report', s.unifiedLabel).replace('Management Summary', enumLabel('management_summary', lang))}
                        </div>
                      </TableCell>
                      <TableCell>{fmtDate(r.generated_at, timeZone)}</TableCell>
                      <TableCell>
                        <Badge variant={statusVariant(r.status)}>{enumLabel(r.status, lang)}</Badge>
                      </TableCell>
                      <TableCell>
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setSelectedId(r.id)}
                        >
                          {t.viewDetails}
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{s.detail}</CardTitle>
          </CardHeader>
          <CardContent>
            {!selectedId ? (
              <EmptyState message={t.noData} />
            ) : detailQuery.isLoading ? (
              <LoadingState />
            ) : detailQuery.error ? (
              <ErrorState
                message={detailQuery.error.message}
                onRetry={() => void detailQuery.refetch()}
              />
            ) : detail ? (
              <ReportDetail detail={detail} orgId={org.id} s={s} noData={t.noData} lang={lang} />
            ) : null}
          </CardContent>
        </Card>
      </div>
    </>
  )
}
