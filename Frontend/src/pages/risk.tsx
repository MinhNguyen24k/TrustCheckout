import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { riskApi } from '@/lib/api'
import { ApiError } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang, type Lang } from '@/lib/i18n'
import { categoryLabel, maximLabels } from '@/lib/findingLabels'
import type { RiskAssessment } from '@/lib/types'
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
import { Alert, Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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
    title: 'Đánh giá rủi ro',
    desc: 'Điểm rủi ro minh bạch (TRS) từ dữ liệu thật: phát hiện mẫu gây hiểu lầm, hành trình khách hàng và khai phá quy trình.',
    formula: 'TRS = 0.30·S + 0.25·V + 0.25·U + 0.20·E',
    formulaNote:
      'TRS là thang điểm riêng của TrustCheckout, tính từ dữ liệu thật trên website của bạn — mức nghiêm trọng (S), mức hiển thị (V), quyền kiểm soát của người dùng (U) và độ tin cậy bằng chứng (E). Phiên bản TRS-1.1 được ghi lại cùng mỗi lần tính điểm nên điểm luôn tái tạo được; thành phần nào chưa có dữ liệu thì trọng số được chia lại cho các thành phần còn lại.',
    compute: 'Tính điểm rủi ro',
    computing: 'Đang tính…',
    latest: 'Đánh giá mới nhất',
    noAssessment:
      'Chưa có đánh giá rủi ro nào cho website này. Nhấn “Tính điểm rủi ro” để tạo đánh giá đầu tiên.',
    insufficient:
      'Chưa đủ dữ liệu — chưa có dữ liệu đầu vào nên không thể tính điểm. Chưa có điểm không có nghĩa là website an toàn.',
    score: 'Điểm TRS',
    band: 'Mức rủi ro',
    components: 'Các thành phần',
    weightsUsed: 'Trọng số đã dùng (chuẩn hoá)',
    inputs: 'Dữ liệu đầu vào đã lưu',
    history: 'Lịch sử đánh giá',
    computedAt: 'Tính lúc',
    computedBy: 'Tính bởi',
    status: 'Trạng thái',
    noInput: 'Không có dữ liệu',
    severity: 'Mức nghiêm trọng (S)',
    visibility: 'Mức hiển thị (V)',
    userControl: 'Quyền kiểm soát của người dùng (U)',
    evidenceConfidence: 'Độ tin cậy bằng chứng (E)',
    plainTitle: 'Giải thích đơn giản',
    plainOverall:
      'Điểm rủi ro là {score} trên 100 — mức {band}. Điểm này chỉ phản ánh những gì đã đo được: điểm thấp không có nghĩa là website hoàn toàn sạch.',
    plainNoData: 'Chưa đủ dữ liệu để tính điểm. Còn thiếu: {missing}.',
    plainMissingAll: 'chưa có dữ liệu đầu vào nào',
    plainMissingAudit: 'chưa có lượt quét nào hoàn thành',
    plainMissingJourney: 'chưa có dữ liệu hành trình khách hàng',
    plainMissingMining: 'chưa có dữ liệu khai phá quy trình',
    plainSNone:
      'Không tìm thấy mẫu gây hiểu lầm nào trong {pages} trang đã quét (Mức nghiêm trọng, S).',
    plainSFound:
      'Tìm thấy {count} mẫu cần xem xét trong {pages} trang đã quét (Mức nghiêm trọng, S).',
    plainSBreakdown: 'Trong đó: {parts}.',
    plainVNone: 'Không có trang nào chứa mẫu gây hiểu lầm (Mức hiển thị, V).',
    plainVFound:
      'Các mẫu này xuất hiện trên {pages} trong {total} trang đã quét, thuộc {cats} nhóm khác nhau (Mức hiển thị, V).',
    plainUJourney: 'chỉ {pct}% lượt truy cập đi hết tới bước đặt hàng',
    plainUMining: '{non} trong {total} trường hợp đi lệch khỏi quy trình chuẩn',
    plainENone:
      'Không đánh giá được độ tin cậy của bằng chứng vì chưa có mẫu nào để đối chiếu (Độ tin cậy bằng chứng, E).',
    plainEFound:
      'Độ tin cậy trung bình của các bằng chứng là {value} trên 100 (Độ tin cậy bằng chứng, E).',
    plainImt:
      'Nguyên tắc giao tiếp (IMT) bị vi phạm nhiều nhất: {maxims} — nhóm chiếm ưu thế là {category}.',
    plainDriver:
      'Yếu tố ảnh hưởng nhiều nhất tới điểm là {name} (đóng góp {points} điểm).',
    plainDriverZero:
      'Điểm bằng 0 vì trong dữ liệu đã đo chưa thấy tín hiệu rủi ro nào.',
    plainNextLabel: 'Nên làm tiếp theo:',
    plainNextAbandon:
      'Xem lại bước “{step}” trước tiên — đây là bước nhiều khách không tiếp tục nhất.',
    plainNextSlowest:
      'Chuyển đổi chậm nhất là “{from} → {to}” (trung vị {dur}) — nên xem lại bước này.',
    plainNextNone: 'Chưa có gợi ý cụ thể nào từ dữ liệu hiện tại.',
    plainNameSeverity: 'mức nghiêm trọng',
    plainNameVisibility: 'mức hiển thị',
    plainNameUserControl: 'quyền kiểm soát của người dùng',
    plainNameEvidence: 'độ tin cậy bằng chứng',
    bandLow: 'thấp',
    bandMedium: 'trung bình',
    bandHigh: 'cao',
    bandCritical: 'rất cao',
    durMinute: 'phút',
    durSecond: 'giây',
    secFindings: 'Phát hiện mẫu gây hiểu lầm',
    secJourney: 'Hành trình khách hàng',
    secMining: 'Khai phá quy trình',
    premiumTitle: 'Đánh giá bổ sung Cao cấp',
    premiumNote: 'Phần này chỉ dành cho tổ chức có Cao cấp, lấy từ so sánh quy trình chuẩn với thực tế. Nó không được tính vào điểm TRS ở trên, để điểm vẫn so sánh được giữa mọi gói.',
    premiumMissing: 'Cao cấp đang bật nhưng chưa đủ quy trình chuẩn hoặc dữ liệu sự kiện để đánh giá bổ sung.',
    premiumIssues: 'Vấn đề lệch quy trình',
    premiumSla: 'Bước vượt SLA',
    premiumSkipped: 'Đơn bỏ qua bước chuẩn',
    premiumUnexpected: 'Bước ngoài chuẩn',
    premiumBackwardRepeat: 'Chuyển đổi ngược / lặp',
    premiumTop: 'Vấn đề ưu tiên nhất',
    premiumTopScore: 'điểm ưu tiên {score} trên 100',
    secFormula: 'Công thức',
    rawJson: 'Dữ liệu gốc dạng JSON đã lưu',
    totalFindings: 'Tổng số phát hiện',
    countedFindings: 'Phát hiện được tính',
    confirmed: 'Đã xác nhận',
    unreviewed: 'Chưa xem xét',
    dismissed: 'Đã loại bỏ',
    falsePositive: 'Dương tính giả',
    pagesScanned: 'Trang đã quét',
    pagesWithFindings: 'Trang có phát hiện',
    distinctCategories: 'Nhóm khác nhau',
    completedRuns: 'Lượt phát hiện đã xong',
    bySeverity: 'Theo mức nghiêm trọng',
    byCategory: 'Theo nhóm',
    totalEvents: 'Tổng số sự kiện',
    totalCases: 'Tổng số trường hợp',
    totalSessions: 'Tổng số phiên',
    completedSessions: 'Phiên hoàn thành',
    overallConversion: 'Tỉ lệ chuyển đổi tổng thể',
    topAbandonment: 'Bước khách không tiếp tục nhiều nhất',
    totalTraces: 'Tổng số chuỗi hành trình',
    overallFitness: 'Độ phù hợp tổng thể',
    conformingCases: 'Trường hợp phù hợp',
    nonConformingCases: 'Trường hợp không phù hợp',
    slowestTransition: 'Chuyển đổi chậm nhất',
    sevHigh: 'mức cao',
    sevMedium: 'mức trung bình',
    sevLow: 'mức thấp',
    colComponent: 'Thành phần',
    colValue: 'Giá trị',
    colBaseWeight: 'Trọng số gốc',
    colMeaning: 'Ý nghĩa và đánh giá',
    statusComputed: 'Đã tính',
    statusInsufficient: 'Chưa đủ dữ liệu',
    formulaFull:
      'TRS = 0,30×S + 0,25×V + 0,25×U + 0,20×E (trọng số được chia lại cho các thành phần có dữ liệu; phần nhóm của V chia số nhóm khác nhau cho 7 nhóm)',
    explainTitle: 'Ý nghĩa các chỉ số',
    explainTrs:
      'TRS {value}/100 — mức {level}. Điểm tổng hợp rủi ro mất niềm tin: càng cao càng nhiều tín hiệu gây hiểu lầm và ma sát trong hành trình mua hàng.',
    explainS:
      'S {value}/100 — mức {level}. Mức nghiêm trọng của các mẫu gây hiểu lầm tìm thấy; càng cao, mẫu càng nặng.',
    explainV:
      'V {value}/100 — mức {level}. Mức độ lan rộng của mẫu gây hiểu lầm trên các trang và nhóm; càng cao, mẫu càng xuất hiện nhiều nơi.',
    explainU:
      'U {value}/100 — mức {level}. Mức khách bị cản trở hoặc đi lệch quy trình mua hàng; càng cao, quyền kiểm soát của khách càng bị giảm.',
    explainE:
      'E {value}/100 — độ tin cậy {level}. Mức chắc chắn của bằng chứng phát hiện; càng cao, kết quả càng đáng tin (đây là độ tin cậy, không phải rủi ro).',
    explainConversion:
      'Tỷ lệ chuyển đổi {value} — mức {level}. Tỷ lệ phiên đi hết tới bước đặt hàng; càng cao càng tốt, thấp nghĩa là nhiều khách không tiếp tục giữa chừng.',
    explainFitness:
      'Độ phù hợp quy trình {value} — mức {level}. Tỷ lệ hành trình đi đúng quy trình chuẩn (1 là hoàn toàn đúng); càng cao càng tốt.',
    levelLow: 'thấp',
    levelMedium: 'trung bình',
    levelHigh: 'cao',
    levelVeryHigh: 'rất cao',
    noValue: 'chưa có dữ liệu',
  },
  en: {
    title: 'Risk Assessment',
    desc: 'Transparency Risk Score (TRS) from real data: dark-pattern findings, customer journey and process mining.',
    formula: 'TRS = 0.30·S + 0.25·V + 0.25·U + 0.20·E',
    formulaNote:
      'TRS is TrustCheckout\u2019s own scoring scale, computed from real data on your website \u2014 severity (S), visibility (V), user control (U) and evidence confidence (E). Version TRS-1.1 is recorded with every assessment, so a score can always be reproduced; any component without data has its weight shared among the remaining components.',
    compute: 'Compute risk score',
    computing: 'Computing…',
    latest: 'Latest assessment',
    noAssessment:
      'No risk assessment has been computed for this website yet. Click “Compute risk score” to create the first one.',
    insufficient:
      'Insufficient data — no usable input yet, so no score could be computed. Having no score does not mean the website is safe.',
    score: 'TRS score',
    band: 'Risk band',
    components: 'Components',
    weightsUsed: 'Weights used (renormalised)',
    inputs: 'Input snapshot',
    history: 'Assessment history',
    computedAt: 'Computed at',
    computedBy: 'Computed by',
    status: 'Status',
    noInput: 'No data',
    severity: 'Severity (S)',
    visibility: 'Visibility (V)',
    userControl: 'User control (U)',
    evidenceConfidence: 'Evidence confidence (E)',
    plainTitle: 'In plain language',
    plainOverall:
      'The risk score is {score} out of 100 — {band} risk. This score only reflects what was measured: a low score does not prove the website is clean.',
    plainNoData: 'Not enough data to compute a score yet. Missing: {missing}.',
    plainMissingAll: 'no input data at all',
    plainMissingAudit: 'no completed audit/detection run yet',
    plainMissingJourney: 'no customer journey data yet',
    plainMissingMining: 'no process-mining data yet',
    plainSNone:
      'No misleading pattern was found in {pages} scanned pages (Severity, S).',
    plainSFound:
      'Found {count} patterns to review across {pages} scanned pages (Severity, S).',
    plainSBreakdown: 'Of those: {parts}.',
    plainVNone: 'No page contains a misleading pattern (Visibility, V).',
    plainVFound:
      'These patterns appear on {pages} of {total} scanned pages, across {cats} different groups (Visibility, V).',
    plainUJourney: 'only {pct}% of sessions reach the order step',
    plainUMining: '{non} of {total} cases deviate from the standard funnel',
    plainENone:
      'Evidence confidence could not be assessed because there were no findings to judge it against (Evidence confidence, E).',
    plainEFound:
      'The average confidence of the evidence is {value} out of 100 (Evidence confidence, E).',
    plainImt:
      'Most violated communication principle (IMT): {maxims} — dominant category: {category}.',
    plainDriver:
      'The biggest driver of the score is {name} (contributing {points} points).',
    plainDriverZero:
      'The score is 0 because no risk signals were found in the measured data.',
    plainNextLabel: 'What to do next:',
    plainNextAbandon:
      'Review the “{step}” step first — it is where most people drop off.',
    plainNextSlowest:
      'The slowest transition is “{from} → {to}” (median {dur}) — worth reviewing.',
    plainNextNone: 'No specific next step follows from the current data.',
    plainNameSeverity: 'severity',
    plainNameVisibility: 'visibility',
    plainNameUserControl: 'user control',
    plainNameEvidence: 'evidence confidence',
    bandLow: 'low',
    bandMedium: 'medium',
    bandHigh: 'high',
    bandCritical: 'very high',
    durMinute: 'min',
    durSecond: 's',
    secFindings: 'Dark-pattern findings',
    secJourney: 'Customer journey',
    secMining: 'Process mining',
    premiumTitle: 'Premium supplementary assessment',
    premiumNote: 'Premium organizations only, from the standard-vs-actual process comparison. It is not included in the TRS score above, so scores stay comparable across plans.',
    premiumMissing: 'Premium is active but the standard process or event data is not ready for the supplementary assessment.',
    premiumIssues: 'Process-deviation issues',
    premiumSla: 'Steps breaching SLA',
    premiumSkipped: 'Cases skipping a standard step',
    premiumUnexpected: 'Steps outside the standard',
    premiumBackwardRepeat: 'Backward / repeat transitions',
    premiumTop: 'Highest-priority issue',
    premiumTopScore: 'priority score {score} of 100',
    secFormula: 'Formula',
    rawJson: 'Raw JSON (snapshot)',
    totalFindings: 'Total findings',
    countedFindings: 'Counted findings',
    confirmed: 'Confirmed',
    unreviewed: 'Unreviewed',
    dismissed: 'Dismissed',
    falsePositive: 'False positives',
    pagesScanned: 'Pages scanned',
    pagesWithFindings: 'Pages with findings',
    distinctCategories: 'Distinct categories',
    completedRuns: 'Completed detection runs',
    bySeverity: 'By severity',
    byCategory: 'By category',
    totalEvents: 'Total events',
    totalCases: 'Total cases',
    totalSessions: 'Total sessions',
    completedSessions: 'Completed sessions',
    overallConversion: 'Overall conversion',
    topAbandonment: 'Top abandonment step',
    totalTraces: 'Total traces',
    overallFitness: 'Overall fitness',
    conformingCases: 'Conforming cases',
    nonConformingCases: 'Non-conforming cases',
    slowestTransition: 'Slowest transition',
    sevHigh: 'high',
    sevMedium: 'medium',
    sevLow: 'low',
    colComponent: 'Component',
    colValue: 'Value',
    colBaseWeight: 'Base weight',
    colMeaning: 'Meaning and assessment',
    statusComputed: 'Computed',
    statusInsufficient: 'Insufficient data',
    formulaFull:
      'TRS = 0.30×S + 0.25×V + 0.25×U + 0.20×E (weights are shared among components that have data; the category term of V divides distinct groups by 7)',
    explainTitle: 'What the numbers mean',
    explainTrs:
      'TRS {value}/100 — {level} level. Overall trust-risk score: the higher it is, the more misleading signals and friction in the buying journey.',
    explainS:
      'S {value}/100 — {level} level. How severe the misleading patterns found are; higher means more serious patterns.',
    explainV:
      'V {value}/100 — {level} level. How widespread the patterns are across pages and groups; higher means they appear in more places.',
    explainU:
      'U {value}/100 — {level} level. How much customers are hindered or deviate from the buying process; higher means less customer control.',
    explainE:
      'E {value}/100 — {level} confidence. How certain the detection evidence is; higher means more trustworthy results (this is confidence, not risk).',
    explainConversion:
      'Conversion rate {value} — {level} level. Share of sessions reaching the order step; higher is better, low means many customers drop off.',
    explainFitness:
      'Process fitness {value} — {level} level. Share of journeys following the standard process (1 is perfect); higher is better.',
    levelLow: 'low',
    levelMedium: 'medium',
    levelHigh: 'high',
    levelVeryHigh: 'very high',
    noValue: 'no data yet',
  },
}

const COMPONENT_LABELS: Record<string, string> = {
  severity: 'severity',
  visibility: 'visibility',
  user_control: 'userControl',
  evidence_confidence: 'evidenceConfidence',
}

const BASE_WEIGHTS: Record<string, number> = {
  severity: 0.3,
  visibility: 0.25,
  user_control: 0.25,
  evidence_confidence: 0.2,
}

function bandVariant(band: string | null): 'success' | 'warning' | 'destructive' | 'secondary' {
  if (band === 'low') return 'success'
  if (band === 'medium') return 'warning'
  if (band === 'high' || band === 'critical') return 'destructive'
  return 'secondary'
}

/** The backend nests weights_used inside components; the shared type
 *  declares it top-level. Read both shapes defensively. */
function weightsUsed(a: RiskAssessment): Record<string, number> {
  const nested = (a.components as unknown as Record<string, unknown> | null)?.weights_used
  if (nested && typeof nested === 'object') {
    return nested as Record<string, number>
  }
  return a.weights_used ?? {}
}

function num(value: unknown): string {
  return typeof value === 'number' ? String(value) : '—'
}

/* ---------- formatted snapshot + plain-language explanation ---------- */
/* Batch #9 (2026-12-06): the input snapshot used to render as raw JSON.
 * It now renders as tables/cards (same pattern as reports.tsx batch #4)
 * with the raw JSON kept as a collapsed <details>. The plain-language
 * section is deterministic: every sentence is built from the
 * assessment's real data only — no invented numbers, no LLM. */

function asRecord(v: unknown): Record<string, unknown> {
  return typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : {}
}

function asNum(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function asStr(v: unknown): string | null {
  return typeof v === 'string' && v.length > 0 ? v : null
}

/** One decimal, trailing ".0" trimmed: 16.9792 -> "17", 54.3333 -> "54.3". */
function fmt1(v: number): string {
  const rounded = Math.round(v * 10) / 10
  return Number.isInteger(rounded) ? String(rounded) : String(rounded)
}

/** A number as written in the snapshot: integers plain, others to 4 decimals. */
function fmtNum(v: number): string {
  return Number.isInteger(v) ? String(v) : String(parseFloat(v.toFixed(4)))
}

function cell(v: unknown): string {
  if (v === null || v === undefined) return '—'
  if (typeof v === 'number') return fmtNum(v)
  if (typeof v === 'string') return v.length > 0 ? v : '—'
  return '—'
}

/** A fraction (0.2) as a percentage ("20%"). */
function fmtPct(v: unknown): string {
  const n = asNum(v)
  return n === null ? '—' : `${fmt1(n * 100)}%`
}

function fmtDuration(seconds: number, minute: string, second: string): string {
  if (seconds >= 60) return `${fmt1(seconds / 60)} ${minute}`
  return `${fmt1(seconds)} ${second}`
}

/** "{key}: {value} · ..." for a by_severity / by_category map; null when empty.
 *  `label` localises the keys (e.g. category machine values). */
function fmtMap(v: unknown, label?: (k: string) => string): string | null {
  const entries = Object.entries(asRecord(v)).filter(
    ([, val]) => typeof val === 'number',
  )
  if (entries.length === 0) return null
  return entries.map(([k, val]) => `${label ? label(k) : k}: ${val}`).join(' · ')
}

function fill(template: string, vars: Record<string, string | number>): string {
  let out = template
  for (const [k, v] of Object.entries(vars)) {
    out = out.split(`{${k}}`).join(String(v))
  }
  return out
}


/** Localised band / status / journey-step labels (batch 26.30): the
 *  API returns machine values (high, computed, Added to Cart); the UI
 *  must not mix them into the other language. */
function bandLabel(band: string | null, s: Record<string, string>): string {
  if (band === 'low') return s.bandLow
  if (band === 'medium') return s.bandMedium
  if (band === 'high') return s.bandHigh
  if (band === 'critical') return s.bandCritical
  return band ?? '—'
}

function statusLabel(status: string | null | undefined, s: Record<string, string>): string {
  if (status === 'computed') return s.statusComputed
  if (status === 'insufficient_data') return s.statusInsufficient
  return status ?? '—'
}

const ACTIVITY_LABELS_VI: Record<string, string> = {
  'Product Viewed': 'Xem sản phẩm',
  'Added to Cart': 'Thêm vào giỏ hàng',
  'Checkout Started': 'Bắt đầu thanh toán',
  'Payment Initiated': 'Khởi tạo thanh toán',
  'Order Completed': 'Hoàn tất đơn hàng',
  'Payment Failed': 'Thanh toán thất bại',
  page_view: 'Xem sản phẩm',
  add_to_cart: 'Thêm vào giỏ hàng',
  begin_checkout: 'Bắt đầu thanh toán',
  add_payment_info: 'Nhập thông tin thanh toán',
  purchase: 'Hoàn tất đơn hàng',
}

function activityLabel(activity: string, lang: Lang): string {
  if (lang === 'vi') return ACTIVITY_LABELS_VI[activity] ?? activity
  return activity
}

/** Level word for a 0-100 component value. */
function levelWord(value: number, s: Record<string, string>): string {
  if (value < 25) return s.levelLow
  if (value < 50) return s.levelMedium
  if (value < 75) return s.levelHigh
  return s.levelVeryHigh
}

/** Meaning + assessment lines for the key numbers, from real data only. */
function explainLines(
  a: RiskAssessment,
  s: Record<string, string>,
): string[] {
  const inputs = asRecord(a.inputs)
  const journey = asRecord(inputs.journey)
  const mining = asRecord(inputs.process_mining)
  const comps = (a.components ?? {}) as unknown as Record<string, unknown>
  const lines: string[] = []
  if (a.score !== null) {
    lines.push(fill(s.explainTrs, { value: fmt1(a.score), level: bandLabel(a.band, s) }))
  }
  const compLines: [string, string][] = [
    ['severity', s.explainS],
    ['visibility', s.explainV],
    ['user_control', s.explainU],
    ['evidence_confidence', s.explainE],
  ]
  for (const [key, template] of compLines) {
    const v = asNum(comps[key])
    if (v !== null) lines.push(fill(template, { value: fmt1(v), level: levelWord(v, s) }))
  }
  const conv = asNum(journey.overall_conversion)
  if (conv !== null && (asNum(journey.total_sessions) ?? 0) > 0) {
    lines.push(
      fill(s.explainConversion, {
        value: `${fmt1(conv * 100)}%`,
        level: levelWord(conv * 100, s),
      }),
    )
  }
  const fitness = asNum(mining.overall_fitness)
  if (fitness !== null && (asNum(mining.total_cases) ?? 0) > 0) {
    lines.push(
      fill(s.explainFitness, {
        value: fmtNum(fitness),
        level: levelWord(fitness * 100, s),
      }),
    )
  }
  return lines
}

function SnapshotKv({ rows }: { rows: [string, string][] }) {
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableBody>
          {rows.map(([k, v]) => (
            <TableRow key={k}>
              <TableCell className="w-48 font-medium">{k}</TableCell>
              <TableCell className="break-words">{v}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function SnapshotDetail({
  inputs,
  s,
  lang,
}: {
  inputs: Record<string, unknown>
  s: Record<string, string>
  lang: Lang
}) {
  const findings = asRecord(inputs.findings)
  const journey = asRecord(inputs.journey)
  const mining = asRecord(inputs.process_mining)
  const formula = asStr(inputs.formula)
  const slowest = asRecord(mining.slowest_transition)
  const slowFrom = asStr(slowest.from_activity)
  const slowTo = asStr(slowest.to_activity)
  const slowMed = asNum(slowest.median_seconds)
  const slowestText =
    slowFrom !== null && slowTo !== null
      ? `${activityLabel(slowFrom, lang)} → ${activityLabel(slowTo, lang)} (${slowMed !== null ? fmtDuration(slowMed, s.durMinute, s.durSecond) : '—'})`
      : '—'
  const sevLabels: Record<string, string> = {
    high: s.sevHigh,
    medium: s.sevMedium,
    low: s.sevLow,
  }
  const bySeverity = fmtMap(findings.by_severity, (k) => sevLabels[k] ?? k)
  const byCategory = fmtMap(findings.by_category, (k) => categoryLabel(k, lang))
  const findingRows: [string, string][] = [
    [s.totalFindings, cell(findings.total_findings)],
    [s.countedFindings, cell(findings.counted_findings)],
    [s.confirmed, cell(findings.confirmed)],
    [s.unreviewed, cell(findings.unreviewed)],
    [s.dismissed, cell(findings.dismissed)],
    [s.falsePositive, cell(findings.false_positive)],
    [s.pagesScanned, cell(findings.pages_scanned)],
    [s.pagesWithFindings, cell(findings.pages_with_findings)],
    [s.distinctCategories, cell(findings.distinct_categories)],
    [s.completedRuns, cell(findings.completed_detection_runs)],
  ]
  if (bySeverity !== null) findingRows.push([s.bySeverity, bySeverity])
  if (byCategory !== null) findingRows.push([s.byCategory, byCategory])

  return (
    <div className="space-y-4">
      <div>
        <h4 className="mb-2 text-sm font-semibold">{s.secFindings}</h4>
        {Object.keys(findings).length === 0 ? (
          <p className="text-sm text-muted-foreground">{s.noInput}</p>
        ) : (
          <SnapshotKv rows={findingRows} />
        )}
      </div>
      <div>
        <h4 className="mb-2 text-sm font-semibold">{s.secJourney}</h4>
        {Object.keys(journey).length === 0 ? (
          <p className="text-sm text-muted-foreground">{s.noInput}</p>
        ) : (
          <SnapshotKv
            rows={[
              [s.totalEvents, cell(journey.total_events)],
              [s.totalCases, cell(journey.total_cases)],
              [s.totalSessions, cell(journey.total_sessions)],
              [s.completedSessions, cell(journey.completed_sessions)],
              [s.overallConversion, fmtPct(journey.overall_conversion)],
              [s.topAbandonment, asStr(journey.top_abandonment_step) !== null ? activityLabel(asStr(journey.top_abandonment_step) as string, lang) : '—'],
            ]}
          />
        )}
      </div>
      <div>
        <h4 className="mb-2 text-sm font-semibold">{s.secMining}</h4>
        {Object.keys(mining).length === 0 ? (
          <p className="text-sm text-muted-foreground">{s.noInput}</p>
        ) : (
          <SnapshotKv
            rows={[
              [s.totalCases, cell(mining.total_cases)],
              [s.totalTraces, cell(mining.total_traces)],
              [s.overallFitness, cell(mining.overall_fitness)],
              [s.conformingCases, cell(mining.conforming_cases)],
              [s.nonConformingCases, cell(mining.non_conforming_cases)],
              [s.slowestTransition, slowestText],
            ]}
          />
        )}
      </div>
      <div>
        <h4 className="mb-2 text-sm font-semibold">{s.secFormula}</h4>
        {formula === null ? (
          <p className="text-sm text-muted-foreground">{s.noInput}</p>
        ) : (
          <p className="font-mono text-sm">{s.formulaFull}</p>
        )}
      </div>
      <details className="rounded-md border p-3">
        <summary className="cursor-pointer text-sm font-medium">{s.rawJson}</summary>
        <pre className="mt-3 max-h-64 overflow-auto rounded-md bg-muted p-3 text-xs">
          {JSON.stringify(inputs, null, 2)}
        </pre>
      </details>
    </div>
  )
}

type PlainExplanation = {
  intro: string
  bullets: string[]
  next: string[]
}

/** Deterministic plain-language explanation of one assessment, built
 *  only from its real data. Component sentences appear only for
 *  components that have data; next steps only from the snapshot's
 *  top abandonment step / slowest transition — never invented. */
function plainExplanation(
  a: RiskAssessment,
  s: Record<string, string>,
  lang: Lang,
): PlainExplanation {
  const inputs = asRecord(a.inputs)
  const findings = asRecord(inputs.findings)
  const journey = asRecord(inputs.journey)
  const mining = asRecord(inputs.process_mining)
  const comps = (a.components ?? {}) as unknown as Record<string, unknown>

  if (a.score === null) {
    if (Object.keys(inputs).length === 0) {
      return {
        intro: fill(s.plainNoData, { missing: s.plainMissingAll }),
        bullets: [],
        next: [],
      }
    }
    const missing: string[] = []
    if ((asNum(findings.completed_detection_runs) ?? 0) === 0) {
      missing.push(s.plainMissingAudit)
    }
    if ((asNum(journey.total_sessions) ?? 0) === 0) {
      missing.push(s.plainMissingJourney)
    }
    if ((asNum(mining.total_cases) ?? 0) === 0) {
      missing.push(s.plainMissingMining)
    }
    return {
      intro: fill(s.plainNoData, {
        missing: missing.length > 0 ? missing.join(', ') : s.plainMissingAll,
      }),
      bullets: [],
      next: [],
    }
  }

  const bandWord =
    a.band === 'low'
      ? s.bandLow
      : a.band === 'medium'
        ? s.bandMedium
        : a.band === 'high'
          ? s.bandHigh
          : a.band === 'critical'
            ? s.bandCritical
            : (a.band ?? '—')
  const intro = fill(s.plainOverall, { score: fmt1(a.score), band: bandWord })

  const bullets: string[] = []
  // S — Severity, from the findings snapshot.
  if (asNum(comps.severity) !== null) {
    const counted = asNum(findings.counted_findings) ?? 0
    const pages = asNum(findings.pages_scanned) ?? 0
    if (counted === 0) {
      bullets.push(fill(s.plainSNone, { pages }))
    } else {
      let line = fill(s.plainSFound, { count: counted, pages })
      const sevBy = asRecord(findings.by_severity)
      const sevParts: string[] = []
      for (const [key, label] of [
        ['high', s.sevHigh],
        ['medium', s.sevMedium],
        ['low', s.sevLow],
      ] as const) {
        const n = asNum(sevBy[key]) ?? 0
        if (n > 0) sevParts.push(`${n} ${label}`)
      }
      if (sevParts.length > 0) {
        line += ` ${fill(s.plainSBreakdown, { parts: sevParts.join(', ') })}`
      }
      bullets.push(line)
    }
  }
  // IMT (batch #25): the most-violated communication principle and
  // the dominant category, from the backend's IMT profile
  // (a.imt, or inputs.findings.imt on older rows). Only renders
  // when the profile exists and names at least one maxim.
  const imt = asRecord(a.imt ?? (findings as Record<string, unknown>).imt)
  const mostViolated = Array.isArray(imt.most_violated)
    ? (imt.most_violated as unknown[]).filter((m): m is string => typeof m === 'string')
    : []
  const dominantCategory = typeof imt.dominant_category === 'string' ? imt.dominant_category : null
  if (mostViolated.length > 0 && dominantCategory) {
    bullets.push(
      fill(s.plainImt, {
        maxims: maximLabels(mostViolated, lang).join(', '),
        category: categoryLabel(dominantCategory, lang),
      }),
    )
  }
  // V — Visibility, from the findings snapshot.
  if (asNum(comps.visibility) !== null) {
    const withFindings = asNum(findings.pages_with_findings) ?? 0
    if (withFindings === 0) {
      bullets.push(s.plainVNone)
    } else {
      bullets.push(
        fill(s.plainVFound, {
          pages: withFindings,
          total: asNum(findings.pages_scanned) ?? 0,
          cats: asNum(findings.distinct_categories) ?? 0,
        }),
      )
    }
  }
  // U — User control, from the journey + process-mining snapshots.
  if (asNum(comps.user_control) !== null) {
    const parts: string[] = []
    const conv = asNum(journey.overall_conversion)
    if ((asNum(journey.total_sessions) ?? 0) > 0 && conv !== null) {
      parts.push(fill(s.plainUJourney, { pct: fmt1(conv * 100) }))
    }
    const totalCases = asNum(mining.total_cases)
    const conforming = asNum(mining.conforming_cases)
    if (totalCases !== null && totalCases > 0 && conforming !== null) {
      parts.push(
        fill(s.plainUMining, { non: totalCases - conforming, total: totalCases }),
      )
    }
    if (parts.length > 0) {
      bullets.push(`${parts.join('; ')} (${s.plainNameUserControl}, U).`)
    }
  }
  // E — Evidence confidence. Null exactly when there were no counted
  // findings to judge confidence against (see risk_service).
  const ev = asNum(comps.evidence_confidence)
  if (ev !== null) {
    bullets.push(fill(s.plainEFound, { value: fmt1(ev) }))
  } else if ((asNum(findings.counted_findings) ?? 0) === 0) {
    bullets.push(s.plainENone)
  }
  // What drives the score most: value x renormalised weight, the same
  // weights the components table shows. Score 0 means every present
  // component is 0, so no driver exists.
  if (a.score === 0) {
    bullets.push(s.plainDriverZero)
  } else {
    const weights = weightsUsed(a)
    const totalW = Object.values(weights).reduce(
      (sum, w) => sum + (asNum(w) ?? 0),
      0,
    )
    if (totalW > 0) {
      const names: Record<string, string> = {
        severity: s.plainNameSeverity,
        visibility: s.plainNameVisibility,
        user_control: s.plainNameUserControl,
        evidence_confidence: s.plainNameEvidence,
      }
      const contrib: [string, number][] = []
      for (const key of ['severity', 'visibility', 'user_control', 'evidence_confidence']) {
        const v = asNum(comps[key])
        const w = asNum(weights[key])
        if (v !== null && w !== null && w > 0) {
          contrib.push([key, (v * w) / totalW])
        }
      }
      contrib.sort((x, y) => y[1] - x[1])
      const top = contrib[0]
      if (top) {
        bullets.push(fill(s.plainDriver, { name: names[top[0]], points: fmt1(top[1]) }))
      }
    }
  }

  // Next steps, only from data actually in the snapshot.
  const next: string[] = []
  const topStep = asStr(journey.top_abandonment_step)
  if (topStep !== null && (asNum(journey.total_sessions) ?? 0) > 0) {
    next.push(fill(s.plainNextAbandon, { step: activityLabel(topStep, lang) }))
  }
  const slowest = asRecord(mining.slowest_transition)
  const slowFrom = asStr(slowest.from_activity)
  const slowTo = asStr(slowest.to_activity)
  const slowMed = asNum(slowest.median_seconds)
  if (slowFrom !== null && slowTo !== null && slowMed !== null) {
    next.push(
      fill(s.plainNextSlowest, {
        from: activityLabel(slowFrom, lang),
        to: activityLabel(slowTo, lang),
        dur: fmtDuration(slowMed, s.durMinute, s.durSecond),
      }),
    )
  }
  if (next.length === 0) {
    next.push(s.plainNextNone)
  }
  return { intro, bullets, next }
}

export function RiskPage() {
  const { lang, t } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const queryClient = useQueryClient()
  const [selected, setSelected] = useState<string | null>(null)
  const [computeError, setComputeError] = useState<string | null>(null)
  const { data: websites } = useWebsites()
  const websiteId = selected ?? websites?.[0]?.id ?? null

  const latestQuery = useQuery({
    queryKey: ['risk', 'latest', org?.id, websiteId],
    queryFn: () => riskApi.latest(org!.id, websiteId!),
    enabled: !!org && !!websiteId,
    retry: false,
  })
  const historyQuery = useQuery({
    queryKey: ['risk', 'list', org?.id, websiteId],
    queryFn: () => riskApi.list(org!.id, websiteId!),
    enabled: !!org && !!websiteId,
  })

  const compute = useMutation({
    mutationFn: () => riskApi.compute(org!.id, websiteId!),
    onSuccess: () => {
      setComputeError(null)
      void queryClient.invalidateQueries({ queryKey: ['risk'] })
    },
    onError: (err) => {
      setComputeError(err instanceof Error ? err.message : t.error)
    },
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

  const latest = latestQuery.data
  const latestMissing =
    latestQuery.error instanceof ApiError && latestQuery.error.status === 404
  const history = historyQuery.data?.items ?? []

  return (
    <>
      <PageHeader
        title={s.title}
        description={s.desc}
        actions={
          <Button
            onClick={() => void compute.mutate()}
            disabled={!websiteId || compute.isPending}
          >
            {compute.isPending ? s.computing : s.compute}
          </Button>
        }
      />

      <div className="mb-4">
        <WebsitePicker value={selected} onChange={setSelected} />
      </div>

      <Alert tone="info" className="mb-4">
        <p className="font-mono font-medium">{s.formula}</p>
        <p className="mt-1">{s.formulaNote}</p>
      </Alert>

      {computeError ? (
        <Alert className="mb-4">
          {t.error}: {computeError}
        </Alert>
      ) : null}
      {compute.isSuccess ? (
        <Alert tone="success" className="mb-4">
          {s.computedAt}: {fmtDate(compute.data.computed_at, timeZone)}
        </Alert>
      ) : null}

      {latestQuery.isLoading ? (
        <LoadingState />
      ) : latestQuery.error && !latestMissing ? (
        <ErrorState
          message={latestQuery.error.message}
          onRetry={() => void latestQuery.refetch()}
        />
      ) : latestMissing || !latest ? (
        <EmptyState message={s.noAssessment} />
      ) : (
        <AssessmentCard assessment={latest} s={s} lang={lang} />
      )}

      <Card className="mt-6">
        <CardHeader>
          <CardTitle>{s.history}</CardTitle>
        </CardHeader>
        <CardContent>
          {historyQuery.isLoading ? (
            <LoadingState />
          ) : historyQuery.error ? (
            <ErrorState
              message={historyQuery.error.message}
              onRetry={() => void historyQuery.refetch()}
            />
          ) : history.length === 0 ? (
            <EmptyState message={t.noData} />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{s.score}</TableHead>
                  <TableHead>{s.band}</TableHead>
                  <TableHead>{s.status}</TableHead>
                  <TableHead>{s.computedAt}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {history.map((a) => (
                  <TableRow key={a.id}>
                    <TableCell className="font-medium">
                      {a.score === null ? '—' : String(a.score)}
                    </TableCell>
                    <TableCell>
                      {a.band ? (
                        <Badge variant={bandVariant(a.band)}>{bandLabel(a.band, s)}</Badge>
                      ) : (
                        '—'
                      )}
                    </TableCell>
                    <TableCell>
                      <Badge variant={statusVariant(a.status ?? 'unknown')}>
                        {statusLabel(a.status, s)}
                      </Badge>
                    </TableCell>
                    <TableCell>{fmtDate(a.computed_at, timeZone)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>
    </>
  )
}

function premiumSupplementary(a: RiskAssessment): Record<string, unknown> | null {
  const direct = asRecord(a.premium_supplementary)
  if (Object.keys(direct).length > 0) return direct
  const inputs = asRecord(a.inputs)
  const nested = asRecord(inputs.premium_supplementary)
  return Object.keys(nested).length > 0 ? nested : null
}

function premiumTopLabel(a: RiskAssessment, s: Record<string, string>, lang: Lang): string {
  const top = asRecord(premiumSupplementary(a)?.top_issue)
  if (Object.keys(top).length === 0) return '—'
  const activity = asStr(top.activity)
  const from = asStr(top.from_activity)
  const to = asStr(top.to_activity)
  const step = activity
    ? activityLabel(activity, lang)
    : from && to
      ? `${activityLabel(from, lang)} → ${activityLabel(to, lang)}`
      : '—'
  const score = asNum(top.priority_score)
  return score === null ? step : `${step} (${fill(s.premiumTopScore, { score })})`
}


function AssessmentCard({
  assessment: a,
  s,
  lang,
}: {
  assessment: RiskAssessment
  s: Record<string, string>
  lang: Lang
}) {
  const weights = weightsUsed(a)
  const timeZone = useOrgTimezone()
  const components = (a.components ?? {}) as unknown as Record<string, unknown>
  const inputs = (a.inputs ?? {}) as Record<string, unknown>
  const expl = plainExplanation(a, s, lang)
  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-3">
          {s.latest}
          <Badge variant={statusVariant(a.status ?? 'unknown')}>
            {statusLabel(a.status, s)}
          </Badge>
          <span className="text-sm font-normal text-muted-foreground">
            {a.formula_version}
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-6">
        {a.score === null ? (
          <Alert tone="info">{s.insufficient}</Alert>
        ) : (
          <div className="flex flex-wrap items-end gap-6">
            <div>
              <div className="text-sm text-muted-foreground">{s.score}</div>
              <div className="text-4xl font-bold">{a.score}</div>
            </div>
            <div>
              <div className="text-sm text-muted-foreground">{s.band}</div>
              <Badge variant={bandVariant(a.band)} className="mt-1 text-sm">
                {bandLabel(a.band, s)}
              </Badge>
            </div>
          </div>
        )}

        <div>
          <h3 className="mb-2 font-medium">{s.plainTitle}</h3>
          <p className="text-sm">{expl.intro}</p>
          {expl.bullets.length > 0 ? (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
              {expl.bullets.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          ) : null}
          {a.score !== null ? (
            <>
              <p className="mt-3 text-sm font-medium">{s.plainNextLabel}</p>
              <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
                {expl.next.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
            </>
          ) : null}
        </div>

        {explainLines(a, s).length > 0 ? (
          <div>
            <h3 className="mb-2 font-medium">{s.explainTitle}</h3>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {explainLines(a, s).map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </div>
        ) : null}

        <div>
          <h3 className="mb-2 font-medium">{s.components}</h3>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>{s.colComponent}</TableHead>
                <TableHead>{s.colValue}</TableHead>
                <TableHead>{s.colBaseWeight}</TableHead>
                <TableHead>{s.weightsUsed}</TableHead>
                <TableHead>{s.colMeaning}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {Object.keys(COMPONENT_LABELS).map((key) => (
                <TableRow key={key}>
                  <TableCell>{s[COMPONENT_LABELS[key]] ?? key}</TableCell>
                  <TableCell>{num(components[key])}</TableCell>
                  <TableCell>{BASE_WEIGHTS[key]}</TableCell>
                  <TableCell>
                    {weights[key] !== undefined ? String(weights[key]) : '—'}
                  </TableCell>
                  <TableCell>
                    {asNum(components[key]) !== null
                      ? levelWord(asNum(components[key]) as number, s)
                      : s.noValue}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>

        <div className="grid gap-2 text-sm md:grid-cols-2">
          <div>
            <span className="text-muted-foreground">{s.computedAt}: </span>
            {fmtDate(a.computed_at, timeZone)}
          </div>
          <div>
            <span className="text-muted-foreground">{s.computedBy}: </span>
            {a.computed_by_name
              ? a.computed_by_email
                ? `${a.computed_by_name} (${a.computed_by_email})`
                : a.computed_by_name
              : (a.computed_by_email ?? '—')}
          </div>
        </div>

        {premiumSupplementary(a) ? (
          <div className="rounded-md border p-4">
            <h3 className="mb-1 font-medium">{s.premiumTitle}</h3>
            <p className="mb-3 text-sm text-muted-foreground">{s.premiumNote}</p>
            {asStr(premiumSupplementary(a)?.status) !== 'ready' ? (
              <p className="text-sm">{s.premiumMissing}</p>
            ) : (
              <div className="grid gap-2 text-sm md:grid-cols-2">
                <div>{s.premiumIssues}: <strong>{cell(premiumSupplementary(a)?.issue_count)}</strong></div>
                <div>{s.premiumSla}: <strong>{cell(premiumSupplementary(a)?.sla_breach_step_count)}</strong></div>
                <div>{s.premiumSkipped}: <strong>{cell(premiumSupplementary(a)?.skipped_standard_cases)}</strong></div>
                <div>{s.premiumUnexpected}: <strong>{cell(premiumSupplementary(a)?.unexpected_step_count)}</strong></div>
                <div>{s.premiumBackwardRepeat}: <strong>{cell(premiumSupplementary(a)?.backward_transition_count)} / {cell(premiumSupplementary(a)?.repeat_transition_count)}</strong></div>
                <div>{s.premiumTop}: <strong>{premiumTopLabel(a, s, lang)}</strong></div>
              </div>
            )}
          </div>
        ) : null}

        <div>
          <h3 className="mb-2 font-medium">{s.inputs}</h3>
          {Object.keys(inputs).length === 0 ? (
            <p className="text-sm text-muted-foreground">{s.noInput}</p>
          ) : (
            <SnapshotDetail inputs={inputs} s={s} lang={lang} />
          )}
        </div>
      </CardContent>
    </Card>
  )
}
