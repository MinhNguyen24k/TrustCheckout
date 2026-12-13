import { useMemo, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, recommendationApi, orgApi, toApiError } from '@/lib/api'
import { useAuth, useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang, type Lang } from '@/lib/i18n'
import { categoryLabel } from '@/lib/findingLabels'
import type { Recommendation, RecommendationStatus } from '@/lib/types'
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
import { Card, CardContent } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/misc'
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
    title: 'Khuyến nghị',
    desc: 'Khuyến nghị cải thiện được tạo từ phát hiện đã xác nhận, phễu hành trình và điểm nghẽn — chấm điểm bằng BPS. Tổ chức có Cao cấp còn được thêm tối đa 5 khuyến nghị từ vấn đề Thực trạng hiện tại ưu tiên nhất.',
    formula: 'BPS = 0.40·I + 0.30·R + 0.20·F + 0.10·C',
    formulaNote:
      'BPS là thang điểm ưu tiên riêng của TrustCheckout: tác động kinh doanh (I), rủi ro (R), tần suất (F) và tính khả thi (C) — tất cả tính từ dữ liệu thật trên website của bạn. Phiên bản BPS-1.0 được ghi lại cùng mỗi khuyến nghị nên thứ tự ưu tiên luôn tái tạo được; thành phần nào chưa có dữ liệu thì trọng số được chia lại cho các thành phần còn lại.',
    generate: 'Tạo khuyến nghị',
    generating: 'Đang tạo…',
    generated: 'Đã tạo mới',
    skipped: 'đã bỏ qua (đã có khuyến nghị đang mở cho cùng nguồn)',
    deleteRec: 'Xóa',
    deleting: 'Đang xóa…',
    deleteConfirm:
      'Xóa khuyến nghị “{title}” ({status})? Lịch sử trạng thái của khuyến nghị này cũng bị xóa và không thể hoàn tác.',
    deleteDraftNote:
      'Sau khi xóa bản nháp này, bấm “Tạo khuyến nghị” sẽ tạo lại nó từ dữ liệu hiện tại.',
    deletedOk: 'Đã xóa khuyến nghị “{title}”.',
    cleanupOld: 'Xóa khuyến nghị cũ ({count})',
    cleanupConfirm:
      'Xóa {count} khuyến nghị cũ của website này ({cancelled} đã hủy, {rejected} đã từ chối)? Bản nháp, khuyến nghị chờ duyệt, đã duyệt, đang thực hiện và đã hoàn thành vẫn được giữ. Việc dọn này không tự tạo khuyến nghị mới, vì các bản nháp đang mở vẫn còn. Không thể hoàn tác.',
    cleanupOk:
      'Đã xóa {count} khuyến nghị cũ ({cancelled} đã hủy, {rejected} đã từ chối). Các bản nháp đang mở vẫn được giữ.',
    deleteProtected:
      'Khuyến nghị này đang chờ duyệt, đã duyệt, đang thực hiện hoặc đã hoàn thành nên không xóa trực tiếp được. Hãy hủy hoặc từ chối qua vòng đời trước; khuyến nghị đã hoàn thành được giữ làm bằng chứng.',
    deleteForbidden:
      'Chỉ Chủ tổ chức hoặc Quản trị viên của tổ chức mới được xóa khuyến nghị.',
    deleteNotFound: 'Không tìm thấy khuyến nghị này nữa. Hãy tải lại trang.',
    bps: 'Điểm BPS',
    priority: 'Ưu tiên',
    status: 'Trạng thái',
    source: 'Nguồn',
    action: 'Hành động đề xuất',
    problem: 'Vấn đề',
    expected: 'Kết quả kỳ vọng',
    evidence: 'Bằng chứng',
    components: 'Thành phần BPS',
    history: 'Lịch sử trạng thái',
    assignee: 'Người phụ trách',
    dueDate: 'Hạn hoàn thành',
    unassigned: 'Chưa giao',
    membersLoading: 'Đang tải danh sách thành viên…',
    membersError: 'Không tải được danh sách thành viên. Hãy đóng và mở lại chi tiết.',
    saveAssignment: 'Lưu giao việc',
    details: 'Chi tiết khuyến nghị',
    noRecs: 'Chưa có khuyến nghị nào cho website này. Nhấn “Tạo khuyến nghị” để tạo từ dữ liệu thật.',
    moveTo: 'Chuyển sang',
    note: 'Ghi chú (tùy chọn)',
    terminal: 'Khuyến nghị đã ở trạng thái cuối, không thể chỉnh sửa.',
    approvalNote:
      'Phê duyệt / từ chối là quyết định quản lý — chỉ chủ sở hữu / quản trị viên được thực hiện.',
    colTitle: 'Tiêu đề',
    bpsMeaningTitle: 'Ý nghĩa điểm BPS',
    bpsMeaning:
      'Điểm BPS từ 0 đến 100 cho biết nên sửa việc nào trước: dưới 25 ưu tiên thấp, 25–dưới 50 trung bình, 50–dưới 75 cao, từ 75 rất cao. Điểm cao nghĩa là tác động và rủi ro lớn, xuất hiện thường xuyên và tương đối dễ sửa — không phải cam kết doanh thu sẽ tăng tương ứng.',
    srcFinding: 'Phát hiện dark pattern',
    srcJourney: 'Hành trình khách hàng',
    srcBottleneck: 'Điểm nghẽn quy trình',
    srcPremium: 'Cao cấp',
    premiumIncluded: 'Đã gồm {count} khuyến nghị Cao cấp từ {issues} vấn đề Thực trạng hiện tại.',
    premiumMissingStandard: 'Cao cấp chưa khai báo quy trình chuẩn nên chưa tạo khuyến nghị Cao cấp.',
    premiumMissingData: 'Cao cấp chưa có dữ liệu sự kiện nên chưa tạo khuyến nghị Cao cấp.',
    premiumNone: 'Không có vấn đề Cao cấp nào đạt ngưỡng ưu tiên trung bình để tạo khuyến nghị.',
    plainOverallPremium: 'Khuyến nghị Cao cấp này xử lý một vấn đề lệch quy trình chuẩn. Mức ưu tiên {priority} — điểm BPS {score} trên 100.',
    plainPremiumNumbers: 'Vấn đề ảnh hưởng {affected} trong {total} đơn; điểm ưu tiên Cao cấp {score} trên 100.',
    plainNextPremium: 'Sửa theo hành động đề xuất rồi chạy lại tab Thực trạng hiện tại để đo lại.',
    evPremiumPriority: 'Điểm ưu tiên Cao cấp',
    evPremiumAffected: 'Đơn bị ảnh hưởng',
    evPremiumCases: 'Tổng số đơn',
    evPremiumScenario: 'Kịch bản giả định',
    evPremiumPreliminary: 'Phát hiện sơ bộ / đã xác nhận',
    stDraft: 'Bản nháp',
    stPendingReview: 'Chờ duyệt',
    stApproved: 'Đã duyệt',
    stRejected: 'Đã từ chối',
    stInProgress: 'Đang thực hiện',
    stCompleted: 'Đã hoàn thành',
    stCancelled: 'Đã hủy',
    histFrom: 'Từ trạng thái',
    histTo: 'Sang trạng thái',
    histNote: 'Ghi chú',
    histDate: 'Ngày',
    roleOwner: 'Chủ sở hữu',
    roleAdmin: 'Quản trị viên',
    roleAnalyst: 'Chuyên viên phân tích',
    roleViewer: 'Người xem',
    editNote:
      'Nội dung chỉ sửa được khi còn ở trạng thái bản nháp; giao việc và hạn hoàn thành sửa được cho tới khi kết thúc.',
    plainTitle: 'Giải thích đơn giản',
    plainOverallJourney:
      'Khuyến nghị này đề nghị giảm số phiên không tiếp tục ở bước “{step}” (từ “{from}”). Mức ưu tiên {priority} — điểm BPS {score} trên 100.',
    plainOverallBottleneck:
      'Khuyến nghị này đề nghị tìm hiểu vì sao khách chờ lâu ở chuyển đổi “{from} → {to}”. Mức ưu tiên {priority} — điểm BPS {score} trên 100.',
    plainOverallFinding:
      'Khuyến nghị này đề nghị sửa mẫu “{rule}” đã được phát hiện. Mức ưu tiên {priority} — điểm BPS {score} trên 100.',
    plainOverallUnknown:
      'Khuyến nghị này có mức ưu tiên {priority} — điểm BPS {score} trên 100.',
    plainNoScore: 'Khuyến nghị này chưa tính được điểm BPS vì thiếu dữ liệu đầu vào.',
    plainNoEvidence: 'Khuyến nghị này không có bằng chứng nào được ghi lại.',
    plainJourneyNumbers:
      '{dropoff} trong {before} phiên không tiếp tục ở bước này ({pct}% số phiên tới được bước trước).',
    plainJourneyConversion: 'Tổng cộng chỉ {pct}% phiên đi hết tới bước đặt hàng.',
    plainBottleneckNumbers:
      'Chuyển đổi này xuất hiện trong {traces} trong {total} trường hợp; thời gian chờ trung vị là {dur} (trung bình {mean}).',
    plainFindingNumbers:
      '{same} trong {total} phát hiện được tính cùng theo một quy tắc; mức nghiêm trọng {severity}, độ tin cậy {confidence} trên 100.',
    plainDriver:
      'Yếu tố ảnh hưởng nhiều nhất tới điểm là {name} (đóng góp {points} điểm).',
    plainDriverZero: 'Điểm bằng 0 vì mọi thành phần đều bằng 0.',
    plainNextLabel: 'Nên làm tiếp theo:',
    plainNextJourney:
      'Xem lại bước “{from} → {step}” trước tiên, sửa chỗ vướng nhất rồi đo lại phễu.',
    plainNextBottleneck:
      'Xem lại chuyển đổi “{from} → {to}” trước tiên, rút ngắn hoặc bỏ bước chờ rồi chạy lại khai phá quy trình.',
    plainNextFinding:
      'Sửa mẫu này trên trang rồi quét lại để kiểm tra nó đã hết chưa.',
    plainNextNone: 'Chưa có gợi ý cụ thể nào từ dữ liệu hiện tại.',
    plainFeasibilityNote:
      'Lưu ý: khả thi là giá trị cố định do mô hình BPS-1.0 tự đặt, không phải chi phí đo được.',
    plainNameImpact: 'tác động',
    plainNameRisk: 'rủi ro (điểm TRS)',
    plainNameFrequency: 'tần suất',
    plainNameFeasibility: 'khả thi',
    priorityLow: 'thấp',
    priorityMedium: 'trung bình',
    priorityHigh: 'cao',
    priorityCritical: 'rất cao',
    sevHigh: 'cao',
    sevMedium: 'trung bình',
    sevLow: 'thấp',
    durMinute: 'phút',
    durSecond: 'giây',
    rawJson: 'Dữ liệu gốc (JSON)',
    colComponent: 'Thành phần',
    colValue: 'Giá trị',
    colWeight: 'Trọng số',
    colContribution: 'Đóng góp',
    colTotal: 'Tổng (điểm BPS)',
    compImpact: 'Tác động (I)',
    compRisk: 'Rủi ro (R)',
    compFrequency: 'Tần suất (F)',
    compFeasibility: 'Khả thi (C)',
    evStep: 'Bước phễu',
    evFrom: 'Từ bước',
    evTo: 'Tới bước',
    evReachedBefore: 'Phiên tới bước trước',
    evReached: 'Phiên tới bước này',
    evDropoff: 'Phiên không tiếp tục',
    evDropoffRate: 'Tỷ lệ không tiếp tục',
    evTotalSessions: 'Tổng số phiên',
    evOverallConversion: 'Tỉ lệ chuyển đổi tổng thể',
    evDataset: 'Bộ dữ liệu',
    evRiskAssessment: 'Đánh giá rủi ro',
    evTrs: 'Điểm TRS',
    evMedianWait: 'Thời gian chờ trung vị',
    evMeanWait: 'Thời gian chờ trung bình',
    evTransitionCount: 'Số lượt chuyển đổi',
    evTotalTransitions: 'Tổng số lượt chuyển đổi',
    evTracesWith: 'Trường hợp có chuyển đổi này',
    evTotalTraces: 'Tổng số trường hợp',
    evFitness: 'Độ phù hợp tổng thể',
    evTotalCases: 'Tổng số trường hợp',
    evNonConforming: 'Trường hợp không phù hợp',
    evCategory: 'Nhóm',
    evSeverity: 'Mức nghiêm trọng',
    evRule: 'Quy tắc',
    evPage: 'Trang',
    evMatched: 'Đoạn text khớp',
    evConfidence: 'Độ tin cậy',
    evSameRule: 'Phát hiện cùng quy tắc',
    evTotalCounted: 'Tổng phát hiện được tính',
    evDetectionRun: 'Lượt phát hiện',
    evAuditJob: 'Lượt kiểm toán',
  },
  en: {
    title: 'Recommendations',
    desc: 'Improvement recommendations generated from confirmed findings, funnel drop-offs and bottlenecks — scored with BPS. Premium organizations also get up to 5 recommendations from the highest-priority current-state issues.',
    formula: 'BPS = 0.40·I + 0.30·R + 0.20·F + 0.10·C',
    formulaNote:
      'BPS is TrustCheckout\u2019s own priority scale: business impact (I), risk (R), frequency (F) and feasibility (C) \u2014 all computed from real data on your website. Version BPS-1.0 is recorded with every recommendation, so the priority order can always be reproduced; any component without data has its weight shared among the remaining components.',
    generate: 'Generate recommendations',
    generating: 'Generating…',
    generated: 'newly created',
    skipped: 'skipped (an open recommendation already exists for the same source)',
    deleteRec: 'Delete',
    deleting: 'Deleting…',
    deleteConfirm:
      'Delete the recommendation “{title}” ({status})? Its status history is deleted with it and this cannot be undone.',
    deleteDraftNote:
      'After deleting this draft, “Generate recommendations” will create it again from the current data.',
    deletedOk: 'Deleted the recommendation “{title}”.',
    cleanupOld: 'Delete old recommendations ({count})',
    cleanupConfirm:
      'Delete {count} old recommendations of this website ({cancelled} cancelled, {rejected} rejected)? Drafts and pending-review, approved, in-progress and completed recommendations stay. This cleanup does not create new recommendations, because the open drafts remain. This cannot be undone.',
    cleanupOk:
      'Deleted {count} old recommendations ({cancelled} cancelled, {rejected} rejected). The open drafts remain.',
    deleteProtected:
      'This recommendation is pending review, approved, in progress or completed, so it cannot be deleted directly. Cancel or reject it through the lifecycle first; completed work is kept as proof.',
    deleteForbidden:
      'Only the organization owner or an organization admin may delete recommendations.',
    deleteNotFound: 'This recommendation no longer exists. Please reload the page.',
    bps: 'BPS score',
    priority: 'Priority',
    status: 'Status',
    source: 'Source',
    action: 'Suggested action',
    problem: 'Problem',
    expected: 'Expected outcome',
    evidence: 'Evidence',
    components: 'BPS components',
    history: 'Status history',
    assignee: 'Assignee',
    dueDate: 'Due date',
    unassigned: 'Unassigned',
    membersLoading: 'Loading members…',
    membersError: 'Could not load the member list. Close and reopen the details.',
    saveAssignment: 'Save assignment',
    details: 'Recommendation details',
    noRecs: 'No recommendations for this website yet. Click “Generate recommendations” to build them from real data.',
    moveTo: 'Move to',
    note: 'Note (optional)',
    terminal: 'This recommendation is in a terminal state and cannot be edited.',
    approvalNote:
      'Approving / rejecting is a management decision — only the owner / an admin may do it.',
    colTitle: 'Title',
    bpsMeaningTitle: 'What the BPS score means',
    bpsMeaning:
      'The BPS score runs from 0 to 100 and says what to fix first: below 25 low priority, 25 to below 50 medium, 50 to below 75 high, 75 and above critical. A high score means large impact and risk, frequent occurrence and relatively easy fixing — it is not a promise that revenue will rise by the same amount.',
    srcFinding: 'Dark-pattern finding',
    srcJourney: 'Customer journey',
    srcBottleneck: 'Process bottleneck',
    srcPremium: 'Premium',
    premiumIncluded: 'Included {count} Premium recommendations from {issues} current-state issues.',
    premiumMissingStandard: 'Premium has no declared standard process yet, so no Premium recommendations were created.',
    premiumMissingData: 'Premium has no event data yet, so no Premium recommendations were created.',
    premiumNone: 'No Premium issue reached the medium-priority threshold for a recommendation.',
    plainOverallPremium: 'This Premium recommendation addresses a standard-process deviation. Priority {priority} — BPS {score} of 100.',
    plainPremiumNumbers: 'The issue affects {affected} of {total} cases; Premium priority score {score} of 100.',
    plainNextPremium: 'Apply the suggested action, then re-run the current-state tab to re-measure.',
    evPremiumPriority: 'Premium priority score',
    evPremiumAffected: 'Affected cases',
    evPremiumCases: 'Total cases',
    evPremiumScenario: 'Assumed scenario',
    evPremiumPreliminary: 'Preliminary / confirmed findings',
    stDraft: 'Draft',
    stPendingReview: 'Pending review',
    stApproved: 'Approved',
    stRejected: 'Rejected',
    stInProgress: 'In progress',
    stCompleted: 'Completed',
    stCancelled: 'Cancelled',
    histFrom: 'From',
    histTo: 'To',
    histNote: 'Note',
    histDate: 'Date',
    roleOwner: 'Owner',
    roleAdmin: 'Admin',
    roleAnalyst: 'Analyst',
    roleViewer: 'Viewer',
    editNote:
      'Content can only be edited while in Draft; assignee and due date can be changed until the recommendation is terminal.',
    plainTitle: 'In plain language',
    plainOverallJourney:
      'This recommendation asks to reduce drop-offs at the “{step}” step (from “{from}”). Priority {priority} — BPS score {score} out of 100.',
    plainOverallBottleneck:
      'This recommendation asks to find out why customers wait so long on the “{from} → {to}” transition. Priority {priority} — BPS score {score} out of 100.',
    plainOverallFinding:
      'This recommendation asks to fix the detected “{rule}” pattern. Priority {priority} — BPS score {score} out of 100.',
    plainOverallUnknown:
      'This recommendation has priority {priority} — BPS score {score} out of 100.',
    plainNoScore: 'No BPS score could be computed for this recommendation yet — its input data is missing.',
    plainNoEvidence: 'No evidence was recorded for this recommendation.',
    plainJourneyNumbers:
      '{dropoff} of {before} sessions dropped off at this step ({pct}% of the sessions that reached the previous step).',
    plainJourneyConversion: 'Only {pct}% of sessions complete the whole checkout.',
    plainBottleneckNumbers:
      'This transition appears in {traces} of {total} cases; the median wait is {dur} (mean {mean}).',
    plainFindingNumbers:
      '{same} of {total} counted findings follow the same rule; severity {severity}, confidence {confidence} out of 100.',
    plainDriver:
      'The biggest driver of the score is {name} (contributing {points} points).',
    plainDriverZero: 'The score is 0 because every component is 0.',
    plainNextLabel: 'What to do next:',
    plainNextJourney:
      'Review the “{from} → {step}” step first, fix the biggest friction, then re-measure the funnel.',
    plainNextBottleneck:
      'Review the “{from} → {to}” transition first, shorten or remove the wait, then re-run process mining.',
    plainNextFinding:
      'Fix this pattern on the page, then re-audit to check it is gone.',
    plainNextNone: 'No specific next step follows from the current data.',
    plainFeasibilityNote:
      'Note: feasibility is a fixed value set by the BPS-1.0 model, not a measured cost.',
    plainNameImpact: 'impact',
    plainNameRisk: 'risk (TRS score)',
    plainNameFrequency: 'frequency',
    plainNameFeasibility: 'feasibility',
    priorityLow: 'low',
    priorityMedium: 'medium',
    priorityHigh: 'high',
    priorityCritical: 'critical',
    sevHigh: 'high',
    sevMedium: 'medium',
    sevLow: 'low',
    durMinute: 'min',
    durSecond: 's',
    rawJson: 'Raw JSON',
    colComponent: 'Component',
    colValue: 'Value',
    colWeight: 'Weight',
    colContribution: 'Contribution',
    colTotal: 'Total (BPS score)',
    compImpact: 'Impact (I)',
    compRisk: 'Risk (R)',
    compFrequency: 'Frequency (F)',
    compFeasibility: 'Feasibility (C)',
    evStep: 'Funnel step',
    evFrom: 'From step',
    evTo: 'To step',
    evReachedBefore: 'Sessions that reached the previous step',
    evReached: 'Sessions that reached this step',
    evDropoff: 'Sessions dropped off',
    evDropoffRate: 'Drop-off rate',
    evTotalSessions: 'Total sessions',
    evOverallConversion: 'Overall conversion',
    evDataset: 'Bộ dữ liệu',
    evRiskAssessment: 'Risk assessment',
    evTrs: 'TRS score',
    evMedianWait: 'Median wait',
    evMeanWait: 'Mean wait',
    evTransitionCount: 'Transitions',
    evTotalTransitions: 'Total transitions',
    evTracesWith: 'Cases with this transition',
    evTotalTraces: 'Total cases',
    evFitness: 'Overall fitness',
    evTotalCases: 'Total cases',
    evNonConforming: 'Non-conforming cases',
    evCategory: 'Category',
    evSeverity: 'Severity',
    evRule: 'Rule',
    evPage: 'Page',
    evMatched: 'Matched text',
    evConfidence: 'Confidence',
    evSameRule: 'Findings sharing the rule',
    evTotalCounted: 'Total counted findings',
    evDetectionRun: 'Detection run',
    evAuditJob: 'Audit job',
  },
}

/** The backend lifecycle. A status with no outgoing transitions is terminal. */
const VALID_TRANSITIONS: Record<RecommendationStatus, RecommendationStatus[]> = {
  draft: ['pending_review', 'cancelled'],
  pending_review: ['draft', 'approved', 'rejected', 'cancelled'],
  approved: ['in_progress', 'cancelled'],
  in_progress: ['completed', 'cancelled'],
  completed: [],
  rejected: [],
  cancelled: [],
}

const TERMINAL: RecommendationStatus[] = ['completed', 'rejected', 'cancelled']

/** Wire shape returned by the backend. The shared Recommendation type
 *  names the text fields `problem` / `action`; the API actually
 *  returns `problem_description` / `suggested_action`. */
type RecWire = Recommendation & {
  problem_description?: string | null
  suggested_action?: string | null
  source_key?: string | null
  components?: Record<string, unknown> | null
}

function asWire(r: Recommendation): RecWire {
  return r as unknown as RecWire
}

function priorityVariant(
  p: string | null,
): 'success' | 'warning' | 'destructive' | 'secondary' {
  if (p === 'critical' || p === 'high') return 'destructive'
  if (p === 'medium') return 'warning'
  if (p === 'low') return 'success'
  return 'secondary'
}

const ACTIVITY_LABELS_VI: Record<string, string> = {
  'Product Viewed': 'Xem sản phẩm',
  'Added to Cart': 'Thêm vào giỏ hàng',
  'Checkout Started': 'Bắt đầu thanh toán',
  'Payment Initiated': 'Khởi tạo thanh toán',
  'Order Completed': 'Hoàn tất đơn hàng',
  'Payment Failed': 'Thanh toán thất bại',
}

function activityLabel(name: string | null, lang: Lang): string {
  if (!name) return '—'
  return lang === 'vi' ? (ACTIVITY_LABELS_VI[name] ?? name) : name
}

function priorityLabel(p: string | null, s: Record<string, string>): string {
  if (p === 'low') return s.priorityLow
  if (p === 'medium') return s.priorityMedium
  if (p === 'high') return s.priorityHigh
  if (p === 'critical') return s.priorityCritical
  return p ?? '—'
}

function statusLabel(st: string, s: Record<string, string>): string {
  const map: Record<string, string> = {
    draft: s.stDraft,
    pending_review: s.stPendingReview,
    approved: s.stApproved,
    rejected: s.stRejected,
    in_progress: s.stInProgress,
    completed: s.stCompleted,
    cancelled: s.stCancelled,
  }
  return map[st] ?? st
}

function sourceLabel(src: string, s: Record<string, string>): string {
  if (src === 'finding') return s.srcFinding
  if (src === 'journey') return s.srcJourney
  if (src === 'bottleneck') return s.srcBottleneck
  if (src === 'premium_issue') return s.srcPremium
  return src
}

function roleLabel(role: string, s: Record<string, string>): string {
  const map: Record<string, string> = {
    owner: s.roleOwner,
    admin: s.roleAdmin,
    analyst: s.roleAnalyst,
    viewer: s.roleViewer,
  }
  return map[role] ?? role
}

/* ---------- formatted components + evidence + plain-language explanation ---------- */
/* Batch #10 (2026-12-06): "Thành phần BPS" and "Bằng chứng" used to render
 * as raw JSON. They now render as tables (same pattern as the Risk page
 * batch #9) with the raw JSON kept as a collapsed <details>. The
 * plain-language section is deterministic: every sentence is built from
 * the recommendation's real data only — no invented numbers, no LLM. */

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

/** A number as stored: integers plain, others to 4 decimals. */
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

function fill(template: string, vars: Record<string, string | number>): string {
  let out = template
  for (const [k, v] of Object.entries(vars)) {
    out = out.split(`{${k}}`).join(String(v))
  }
  return out
}

/** The backend nests weights_used inside components; read it defensively. */
function weightsUsed(c: Record<string, unknown>): Record<string, number> {
  const nested = asRecord(c.weights_used)
  const out: Record<string, number> = {}
  for (const [k, v] of Object.entries(nested)) {
    const n = asNum(v)
    if (n !== null) out[k] = n
  }
  return out
}

const COMPONENT_KEYS = ['impact', 'risk', 'frequency', 'feasibility'] as const
const COMPONENT_LABELS: Record<string, string> = {
  impact: 'compImpact',
  risk: 'compRisk',
  frequency: 'compFrequency',
  feasibility: 'compFeasibility',
}

/** BPS components as a table. The weight shown is the renormalised
 *  weight (stored weight / sum of stored weights), so that
 *  value × weight = contribution per row and the total row equals the
 *  displayed BPS score — exactly like the backend's compute_bps. The
 *  total is summed from the unrounded contributions, so rounding the
 *  per-row values to 1 decimal can never move it by 0.1. */
function ComponentsTable({
  components,
  bpsScore,
  s,
}: {
  components: Record<string, unknown>
  bpsScore: number | null
  s: Record<string, string>
}) {
  const weights = weightsUsed(components)
  const totalW = Object.values(weights).reduce((sum, w) => sum + w, 0)
  const rows = COMPONENT_KEYS.map((key) => {
    const value = asNum(components[key])
    const w = weights[key]
    const renorm = totalW > 0 && w !== undefined ? w / totalW : null
    const contrib = value !== null && renorm !== null ? value * renorm : null
    return { key, value, weight: renorm, contrib }
  })
  const total = rows.reduce((sum, r) => sum + (r.contrib ?? 0), 0)
  return (
    <div>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>{s.colComponent}</TableHead>
            <TableHead>{s.colValue}</TableHead>
            <TableHead>{s.colWeight}</TableHead>
            <TableHead>{s.colContribution}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.key}>
              <TableCell>{s[COMPONENT_LABELS[r.key]] ?? r.key}</TableCell>
              <TableCell>{r.value === null ? '—' : fmtNum(r.value)}</TableCell>
              <TableCell>{r.weight === null ? '—' : fmtNum(r.weight)}</TableCell>
              <TableCell>{r.contrib === null ? '—' : fmt1(r.contrib)}</TableCell>
            </TableRow>
          ))}
          <TableRow>
            <TableCell className="font-medium">{s.colTotal}</TableCell>
            <TableCell colSpan={2} />
            <TableCell className="font-medium">
              {bpsScore === null ? '—' : fmt1(total)}
            </TableCell>
          </TableRow>
        </TableBody>
      </Table>
      <details className="mt-2 rounded-md border p-3">
        <summary className="cursor-pointer text-sm font-medium">{s.rawJson}</summary>
        <pre className="mt-3 max-h-64 overflow-auto rounded-md bg-muted p-3 text-xs">
          {JSON.stringify(components, null, 2)}
        </pre>
      </details>
    </div>
  )
}

function EvidenceKv({ rows }: { rows: [string, string][] }) {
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

/** Evidence as a readable field list. The shape depends on the source
 *  (see _finding_candidate / _journey_candidates /
 *  _bottleneck_candidate in recommendation_service.py); the source
 *  type decides the layout, with a key-presence fallback and a generic
 *  scalar key/value list for unknown shapes. */
function EvidenceDetail({
  evidence,
  sourceType,
  s,
  lang,
}: {
  evidence: Record<string, unknown>
  sourceType: string
  s: Record<string, string>
  lang: Lang
}) {
  if (Object.keys(evidence).length === 0) {
    return <p className="text-sm text-muted-foreground">—</p>
  }
  const kind =
    sourceType === 'premium_issue' || 'premium_issue' in evidence
      ? 'premium'
      : sourceType === 'journey' || 'funnel_step' in evidence
      ? 'journey'
      : sourceType === 'bottleneck' || 'median_seconds' in evidence
        ? 'bottleneck'
        : sourceType === 'finding' || 'rule_id' in evidence
          ? 'finding'
          : 'generic'

  let rows: [string, string][] = []
  if (kind === 'premium') {
    const issue = asRecord(evidence.premium_issue)
    const issueEvidence = asRecord(issue.evidence)
    rows = [
      [s.evPremiumPriority, cell(evidence.premium_priority_score)],
      [s.evPremiumAffected, cell(issueEvidence.affected_cases)],
      [s.evPremiumCases, cell(evidence.case_count)],
      [
        s.evPremiumPreliminary,
        `${cell(issue.preliminary_finding_count)} / ${cell(issue.confirmed_finding_count)}`,
      ],
      [s.evPremiumScenario, fmtPct(evidence.scenario_reduction_rate)],
      [s.evTrs, cell(evidence.trs_score)],
    ]
  } else if (kind === 'journey') {
    rows = [
      [s.evStep, activityLabel(asStr(evidence.funnel_step), lang)],
      [s.evFrom, activityLabel(asStr(evidence.from_activity), lang)],
      [s.evReachedBefore, cell(evidence.sessions_reached_before)],
      [s.evReached, cell(evidence.sessions_reached)],
      [s.evDropoff, cell(evidence.dropoff_sessions)],
      [s.evDropoffRate, fmtPct(evidence.dropoff_rate)],
      [s.evTotalSessions, cell(evidence.total_sessions)],
      [s.evOverallConversion, fmtPct(evidence.overall_conversion)],
      [s.evDataset, cell(evidence.dataset_id)],
      [s.evRiskAssessment, cell(evidence.risk_assessment_id)],
      [s.evTrs, cell(evidence.trs_score)],
    ]
  } else if (kind === 'bottleneck') {
    const median = asNum(evidence.median_seconds)
    const mean = asNum(evidence.mean_seconds)
    rows = [
      [s.evFrom, activityLabel(asStr(evidence.from_activity), lang)],
      [s.evTo, activityLabel(asStr(evidence.to_activity), lang)],
      [
        s.evMedianWait,
        median === null ? '—' : fmtDuration(median, s.durMinute, s.durSecond),
      ],
      [
        s.evMeanWait,
        mean === null ? '—' : fmtDuration(mean, s.durMinute, s.durSecond),
      ],
      [s.evTransitionCount, cell(evidence.count)],
      [s.evTotalTransitions, cell(evidence.total_transitions)],
      [s.evTracesWith, cell(evidence.traces_with_transition)],
      [s.evTotalTraces, cell(evidence.total_traces)],
      [s.evFitness, fmtPct(evidence.overall_fitness)],
      [s.evTotalCases, cell(evidence.total_cases)],
      [s.evNonConforming, cell(evidence.non_conforming_cases)],
      [s.evRiskAssessment, cell(evidence.risk_assessment_id)],
      [s.evTrs, cell(evidence.trs_score)],
    ]
  } else if (kind === 'finding') {
    const cat = asStr(evidence.category)
    const sev = asStr(evidence.severity)
    const sevWord =
      sev === 'high' ? s.sevHigh : sev === 'medium' ? s.sevMedium : sev === 'low' ? s.sevLow : '—'
    const ruleId = asStr(evidence.rule_id)
    const ruleName = asStr(evidence.rule_name)
    const rule =
      ruleId !== null && ruleName !== null && ruleName !== ruleId
        ? `${ruleId} — ${ruleName}`
        : (ruleId ?? ruleName ?? '—')
    rows = [
      [s.evCategory, cat === null ? '—' : categoryLabel(cat, lang)],
      [s.evSeverity, sevWord],
      [s.evRule, rule],
      [s.evPage, cell(evidence.page_url)],
      [s.evMatched, cell(evidence.matched_text)],
      [s.evConfidence, cell(evidence.confidence)],
      [s.evSameRule, cell(evidence.same_rule_counted_findings)],
      [s.evTotalCounted, cell(evidence.total_counted_findings)],
      [s.evDetectionRun, cell(evidence.detection_run_id)],
      [s.evAuditJob, cell(evidence.audit_job_id)],
      [s.evRiskAssessment, cell(evidence.risk_assessment_id)],
      [s.evTrs, cell(evidence.trs_score)],
    ]
  } else {
    rows = Object.entries(evidence)
      .filter(
        ([, v]) =>
          typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean',
      )
      .map(([k, v]) => [k, cell(v)] as [string, string])
  }

  return (
    <div>
      {rows.length > 0 ? (
        <EvidenceKv rows={rows} />
      ) : (
        <p className="text-sm text-muted-foreground">—</p>
      )}
      <details className="mt-2 rounded-md border p-3">
        <summary className="cursor-pointer text-sm font-medium">{s.rawJson}</summary>
        <pre className="mt-3 max-h-64 overflow-auto rounded-md bg-muted p-3 text-xs">
          {JSON.stringify(evidence, null, 2)}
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

/** Deterministic plain-language explanation of one recommendation,
 *  built only from its real data (components, evidence, score,
 *  priority, source type). The next step names the step/transition
 *  to look at first and says to re-measure afterwards — it never
 *  invents a specific cause. */
function plainExplanation(
  rec: Recommendation,
  wire: RecWire,
  s: Record<string, string>,
  lang: Lang,
): PlainExplanation {
  const ev = asRecord(wire.evidence)
  const comps = asRecord(wire.components)
  const emptyEv = Object.keys(ev).length === 0
  const priorityWord =
    rec.priority === 'low'
      ? s.priorityLow
      : rec.priority === 'medium'
        ? s.priorityMedium
        : rec.priority === 'high'
          ? s.priorityHigh
          : rec.priority === 'critical'
            ? s.priorityCritical
            : (rec.priority ?? '—')
  const score = rec.bps_score === null ? null : fmt1(rec.bps_score)

  let intro: string
  if (score === null) {
    intro = s.plainNoScore
  } else if (rec.source_type === 'premium_issue') {
    intro = fill(s.plainOverallPremium, { priority: priorityWord, score })
  } else if (rec.source_type === 'journey' || 'funnel_step' in ev) {
    intro = fill(s.plainOverallJourney, {
      step: activityLabel(asStr(ev.funnel_step), lang),
      from: activityLabel(asStr(ev.from_activity), lang),
      priority: priorityWord,
      score,
    })
  } else if (rec.source_type === 'bottleneck' || 'median_seconds' in ev) {
    intro = fill(s.plainOverallBottleneck, {
      from: activityLabel(asStr(ev.from_activity), lang),
      to: activityLabel(asStr(ev.to_activity), lang),
      priority: priorityWord,
      score,
    })
  } else if (rec.source_type === 'finding' || 'rule_id' in ev) {
    intro = fill(s.plainOverallFinding, {
      rule: asStr(ev.rule_name) ?? asStr(ev.rule_id) ?? '—',
      priority: priorityWord,
      score,
    })
  } else {
    intro = fill(s.plainOverallUnknown, { priority: priorityWord, score })
  }

  const bullets: string[] = []
  if (emptyEv) {
    bullets.push(s.plainNoEvidence)
  } else if (rec.source_type === 'premium_issue') {
    const issue = asRecord(ev.premium_issue)
    const issueEvidence = asRecord(issue.evidence)
    bullets.push(
      fill(s.plainPremiumNumbers, {
        affected: asNum(issueEvidence.affected_cases) ?? '—',
        total: asNum(ev.case_count) ?? '—',
        score: asNum(ev.premium_priority_score) ?? '—',
      }),
    )
  } else if (rec.source_type === 'journey' || 'funnel_step' in ev) {
    const dropoff = asNum(ev.dropoff_sessions)
    const before = asNum(ev.sessions_reached_before)
    const rate = asNum(ev.dropoff_rate)
    if (dropoff !== null && before !== null && rate !== null) {
      bullets.push(
        fill(s.plainJourneyNumbers, { dropoff, before, pct: fmt1(rate * 100) }),
      )
    }
    const conv = asNum(ev.overall_conversion)
    if (conv !== null) {
      bullets.push(fill(s.plainJourneyConversion, { pct: fmt1(conv * 100) }))
    }
  } else if (rec.source_type === 'bottleneck' || 'median_seconds' in ev) {
    const median = asNum(ev.median_seconds)
    const mean = asNum(ev.mean_seconds)
    if (median !== null) {
      bullets.push(
        fill(s.plainBottleneckNumbers, {
          traces: asNum(ev.traces_with_transition) ?? '—',
          total: asNum(ev.total_traces) ?? '—',
          dur: fmtDuration(median, s.durMinute, s.durSecond),
          mean:
            mean === null ? '—' : fmtDuration(mean, s.durMinute, s.durSecond),
        }),
      )
    }
  } else if (rec.source_type === 'finding' || 'rule_id' in ev) {
    const same = asNum(ev.same_rule_counted_findings)
    const total = asNum(ev.total_counted_findings)
    const sev = asStr(ev.severity)
    const sevWord =
      sev === 'high' ? s.sevHigh : sev === 'medium' ? s.sevMedium : sev === 'low' ? s.sevLow : '—'
    const conf = asNum(ev.confidence)
    if (same !== null && total !== null) {
      bullets.push(
        fill(s.plainFindingNumbers, {
          same,
          total,
          severity: sevWord,
          confidence: conf === null ? '—' : fmtNum(conf),
        }),
      )
    }
  }

  // What drives the score most: value x renormalised weight, the same
  // weights the components table shows. Score 0 means every present
  // component is 0, so no driver exists.
  if (rec.bps_score !== null) {
    if (rec.bps_score === 0) {
      bullets.push(s.plainDriverZero)
    } else {
      const weights = weightsUsed(comps)
      const totalW = Object.values(weights).reduce((sum, w) => sum + w, 0)
      if (totalW > 0) {
        const names: Record<string, string> = {
          impact: s.plainNameImpact,
          risk: s.plainNameRisk,
          frequency: s.plainNameFrequency,
          feasibility: s.plainNameFeasibility,
        }
        const contrib: [string, number][] = []
        for (const key of COMPONENT_KEYS) {
          const v = asNum(comps[key])
          const w = weights[key]
          if (v !== null && w !== undefined && w > 0) {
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
    // Feasibility is a fixed proposed value of the BPS-1.0 model,
    // not a measured cost — say so plainly when it is present.
    if (asNum(comps.feasibility) !== null) {
      bullets.push(s.plainFeasibilityNote)
    }
  }

  // Next step, only from data actually in the evidence.
  const next: string[] = []
  if (rec.source_type === 'premium_issue') {
    next.push(s.plainNextPremium)
  } else if (rec.source_type === 'journey' || 'funnel_step' in ev) {
    const step = asStr(ev.funnel_step)
    const from = asStr(ev.from_activity)
    if (step !== null && from !== null) {
      next.push(fill(s.plainNextJourney, { from: activityLabel(from, lang), step: activityLabel(step, lang) }))
    }
  } else if (rec.source_type === 'bottleneck' || 'median_seconds' in ev) {
    const from = asStr(ev.from_activity)
    const to = asStr(ev.to_activity)
    if (from !== null && to !== null) {
      next.push(fill(s.plainNextBottleneck, { from: activityLabel(from, lang), to: activityLabel(to, lang) }))
    }
  } else if (rec.source_type === 'finding' || 'rule_id' in ev) {
    next.push(s.plainNextFinding)
  }
  if (next.length === 0) {
    next.push(s.plainNextNone)
  }
  return { intro, bullets, next }
}

/** Batch 26.76, mirroring DELETABLE_STATUSES in the backend model:
 * a Draft can be regenerated, Cancelled / Rejected are old clutter.
 * Pending review / Approved / In progress must go through the
 * lifecycle first and Completed work is kept as proof, so those rows
 * never show a delete button. */
const DELETABLE_STATUSES = new Set(['draft', 'cancelled', 'rejected'])

/** Success notices are stored as data, not finished sentences, so
 * switching VI/EN re-renders a notice that is already on screen. */
type Notice =
  | { kind: 'generated'; created: number; skipped: number; premiumStatus?: string; premiumCreated?: number; premiumIssues?: number }
  | { kind: 'deleted'; title: string }
  | { kind: 'cleanup'; count: number; cancelled: number; rejected: number }

function noticeText(notice: Notice, s: Record<string, string>): string {
  if (notice.kind === 'generated') {
    let text = `${notice.created} ${s.generated} · ${notice.skipped} ${s.skipped}`
    if (notice.premiumStatus === 'included' && (notice.premiumCreated ?? 0) > 0) {
      text += ` ${fill(s.premiumIncluded, { count: notice.premiumCreated ?? 0, issues: notice.premiumIssues ?? 0 })}`
    } else if (notice.premiumStatus === 'included') {
      text += ` ${s.premiumNone}`
    } else if (notice.premiumStatus === 'missing_standard') {
      text += ` ${s.premiumMissingStandard}`
    } else if (notice.premiumStatus === 'missing_data') {
      text += ` ${s.premiumMissingData}`
    }
    return text
  }
  if (notice.kind === 'deleted') return fill(s.deletedOk, { title: notice.title })
  return fill(s.cleanupOk, {
    count: notice.count,
    cancelled: notice.cancelled,
    rejected: notice.rejected,
  })
}

/** The backend answers in English; the delete failures a user can
 * actually hit are re-worded in the interface language at render
 * time instead of showing a raw status code. */
function localizeRecError(message: string, s: Record<string, string>): string {
  if (message.includes('cannot be deleted')) return s.deleteProtected
  if (message.includes('may not perform this action')) return s.deleteForbidden
  if (message === 'Recommendation not found') return s.deleteNotFound
  return message
}

export function RecommendationsPage() {
  const { lang, t } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const { user } = useAuth()
  const timeZone = useOrgTimezone()
  const queryClient = useQueryClient()
  const [selected, setSelected] = useState<string | null>(null)
  const [detailId, setDetailId] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [notice, setNotice] = useState<Notice | null>(null)
  const { data: websites } = useWebsites()
  const websiteId = selected ?? websites?.[0]?.id ?? null

  const listQuery = useQuery({
    queryKey: ['recommendations', org?.id, websiteId, lang],
    queryFn: () => recommendationApi.list(org!.id, websiteId!, lang),
    enabled: !!org && !!websiteId,
  })

  const generate = useMutation({
    mutationFn: () => recommendationApi.generate(org!.id, websiteId!, lang),
    onSuccess: (res) => {
      const created = Array.isArray(res.created) ? res.created.length : 0
      const skipped = Array.isArray(res.skipped) ? res.skipped.length : 0
      const premium = asRecord(asRecord(res.inputs).premium)
      setNotice({
        kind: 'generated',
        created,
        skipped,
        premiumStatus: asStr(premium.status) ?? undefined,
        premiumCreated: asNum(premium.created) ?? undefined,
        premiumIssues: asNum(premium.issue_count) ?? undefined,
      })
      setActionError(null)
      void queryClient.invalidateQueries({ queryKey: ['recommendations'] })
    },
    onError: (err) => setActionError(toApiError(err).message),
  })

  // Batch 26.76: deleting is Owner/Admin only (recommendation.delete
  // in the backend). The role comes from the same member list the
  // detail dialog already loads.
  const membersQuery = useQuery({
    queryKey: ['members', org?.id],
    queryFn: () => orgApi.members(org!.id),
    enabled: !!org,
  })
  const myRole = (membersQuery.data?.items ?? []).find((m) => m.user_id === user?.id)?.role
  const canDelete = myRole === 'owner' || myRole === 'admin'

  // Exact old-row counts from the API totals, not from the page on
  // screen (the list is paginated), so the cleanup button and its
  // confirmation never understate what will be removed.
  const oldCountQuery = useQuery({
    queryKey: ['recommendations', 'old-count', org?.id, websiteId],
    queryFn: async () => {
      const [cancelled, rejected] = await Promise.all([
        recommendationApi.list(org!.id, websiteId!, lang, {
          status: 'cancelled',
          page_size: '1',
        }),
        recommendationApi.list(org!.id, websiteId!, lang, {
          status: 'rejected',
          page_size: '1',
        }),
      ])
      return { cancelled: cancelled.total, rejected: rejected.total }
    },
    enabled: !!org && !!websiteId && canDelete,
  })
  const oldCancelled = oldCountQuery.data?.cancelled ?? 0
  const oldRejected = oldCountQuery.data?.rejected ?? 0
  const oldCount = oldCancelled + oldRejected

  const deleteOne = useMutation({
    mutationFn: (rec: Recommendation) => recommendationApi.remove(org!.id, websiteId!, rec.id),
    onSuccess: (_res, rec) => {
      setNotice({ kind: 'deleted', title: rec.title })
      setActionError(null)
      if (detailId === rec.id) setDetailId(null)
      void queryClient.invalidateQueries({ queryKey: ['recommendations'] })
    },
    onError: (err) => setActionError(toApiError(err).message),
  })

  const cleanupOld = useMutation({
    mutationFn: () => recommendationApi.cleanupOld(org!.id, websiteId!),
    onSuccess: (res) => {
      setNotice({
        kind: 'cleanup',
        count: res.deleted,
        cancelled: res.cancelled,
        rejected: res.rejected,
      })
      setActionError(null)
      void queryClient.invalidateQueries({ queryKey: ['recommendations'] })
    },
    onError: (err) => setActionError(toApiError(err).message),
  })

  const confirmDelete = (rec: Recommendation) => {
    const question =
      fill(s.deleteConfirm, { title: rec.title, status: statusLabel(rec.status, s) }) +
      (rec.status === 'draft' ? ` ${s.deleteDraftNote}` : '')
    if (window.confirm(question)) void deleteOne.mutate(rec)
  }

  const confirmCleanup = () => {
    const question = fill(s.cleanupConfirm, {
      count: oldCount,
      cancelled: oldCancelled,
      rejected: oldRejected,
    })
    if (window.confirm(question)) void cleanupOld.mutate()
  }

  const sorted = useMemo(() => {
    const items = [...(listQuery.data?.items ?? [])]
    items.sort((a, b) => (b.bps_score ?? -1) - (a.bps_score ?? -1))
    return items
  }, [listQuery.data])

  const detail = detailId
    ? (sorted.find((r) => r.id === detailId) ?? null)
    : null

  if (orgsLoading) return <LoadingState />
  if (!org) {
    return (
      <>
        <PageHeader title={s.title} description={s.desc} />
        <EmptyState message={t.noOrganization} />
      </>
    )
  }

  return (
    <>
      <PageHeader
        title={s.title}
        description={s.desc}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            {canDelete && oldCount > 0 ? (
              <Button
                variant="outline"
                className="border-destructive/50 text-destructive hover:bg-destructive/10 hover:text-destructive"
                onClick={confirmCleanup}
                disabled={!websiteId || cleanupOld.isPending}
              >
                {cleanupOld.isPending
                  ? s.deleting
                  : fill(s.cleanupOld, { count: oldCount })}
              </Button>
            ) : null}
            <Button
              onClick={() => void generate.mutate()}
              disabled={!websiteId || generate.isPending}
            >
              {generate.isPending ? s.generating : s.generate}
            </Button>
          </div>
        }
      />

      <div className="mb-4">
        <WebsitePicker value={selected} onChange={setSelected} />
      </div>

      <Alert tone="info" className="mb-4">
        <p className="font-mono font-medium">{s.formula}</p>
        <p className="mt-1">{s.formulaNote}</p>
        <p className="mt-1">
          <span className="font-medium">{s.bpsMeaningTitle}: </span>
          {s.bpsMeaning}
        </p>
        <p className="mt-1">{s.approvalNote}</p>
      </Alert>

      {actionError ? (
        <Alert className="mb-4">
          {t.error}: {localizeRecError(actionError, s)}
        </Alert>
      ) : null}
      {notice ? (
        <Alert tone="success" className="mb-4">
          {noticeText(notice, s)}
        </Alert>
      ) : null}

      {listQuery.isLoading ? (
        <LoadingState />
      ) : listQuery.error ? (
        <ErrorState
          message={listQuery.error.message}
          onRetry={() => void listQuery.refetch()}
        />
      ) : sorted.length === 0 ? (
        <EmptyState message={s.noRecs} />
      ) : (
        <Card>
          <CardContent className="pt-6">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{s.bps}</TableHead>
                  <TableHead>{s.priority}</TableHead>
                  <TableHead>{s.colTitle}</TableHead>
                  <TableHead>{s.source}</TableHead>
                  <TableHead>{s.status}</TableHead>
                  <TableHead>{s.dueDate}</TableHead>
                  <TableHead>{t.actions}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {sorted.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell className="font-medium">
                      {r.bps_score === null ? '—' : r.bps_score}
                    </TableCell>
                    <TableCell>
                      <Badge variant={priorityVariant(r.priority)}>
                        {priorityLabel(r.priority, s)}
                      </Badge>
                    </TableCell>
                    <TableCell className="max-w-xs">{r.title}</TableCell>
                    <TableCell>
                        {r.source_type === 'premium_issue' ? (
                          <Badge>{s.srcPremium}</Badge>
                        ) : (
                          sourceLabel(r.source_type, s)
                        )}
                      </TableCell>
                    <TableCell>
                      <Badge variant={statusVariant(r.status)}>{statusLabel(r.status, s)}</Badge>
                    </TableCell>
                    <TableCell>{r.due_date ? fmtDate(r.due_date, timeZone) : '—'}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-2">
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => setDetailId(r.id)}
                        >
                          {t.viewDetails}
                        </Button>
                        {canDelete && DELETABLE_STATUSES.has(r.status) ? (
                          <Button
                            variant="outline"
                            size="sm"
                            className="border-destructive/50 text-destructive hover:bg-destructive/10 hover:text-destructive"
                            onClick={() => confirmDelete(r)}
                            disabled={deleteOne.isPending}
                          >
                            {deleteOne.isPending && deleteOne.variables?.id === r.id
                              ? s.deleting
                              : s.deleteRec}
                          </Button>
                        ) : null}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}

      {detail && org && websiteId ? (
        <RecommendationDialog
          rec={detail}
          orgId={org.id}
          websiteId={websiteId}
          s={s}
          t={t}
          lang={lang}
          onClose={() => setDetailId(null)}
          onChanged={(msg) => {
            setActionError(msg)
            void queryClient.invalidateQueries({
              queryKey: ['recommendations'],
            })
          }}
        />
      ) : null}
    </>
  )
}

function RecommendationDialog({
  rec,
  orgId,
  websiteId,
  s,
  t,
  lang,
  onClose,
  onChanged,
}: {
  rec: Recommendation
  orgId: string
  websiteId: string
  s: Record<string, string>
  t: { error: string; save: string; cancel: string }
  lang: Lang
  onClose: () => void
  onChanged: (error: string | null) => void
}) {
  const wire = asWire(rec)
  const timeZone = useOrgTimezone()
  const [note, setNote] = useState('')
  const [localError, setLocalError] = useState<string | null>(null)
  const [assigneeId, setAssigneeId] = useState(rec.assignee_id ?? '')
  const [dueDate, setDueDate] = useState(rec.due_date ? rec.due_date.slice(0, 10) : '')
  const isTerminal = TERMINAL.includes(rec.status)
  const transitions = VALID_TRANSITIONS[rec.status] ?? []

  const membersQuery = useQuery({
    queryKey: ['members', orgId],
    queryFn: () => orgApi.members(orgId),
  })

  const historyQuery = useQuery({
    queryKey: ['recommendation-history', orgId, websiteId, rec.id],
    queryFn: () => recommendationApi.history(orgId, websiteId, rec.id),
  })

  const changeStatus = useMutation({
    mutationFn: (to: RecommendationStatus) =>
      // NOTE: the shared recommendationApi.changeStatus sends
      // { to_status } but the backend ChangeStatusRequest requires
      // { status } — that call would fail with 422. Use the shared
      // axios instance with the correct field name instead.
      api
        .patch<Recommendation>(
          `/organizations/${orgId}/websites/${websiteId}/recommendations/${rec.id}/status`,
          { status: to, note: note || undefined },
        )
        .then((res) => res.data),
    onSuccess: () => {
      setLocalError(null)
      onChanged(null)
    },
    onError: (err) => setLocalError(toApiError(err).message),
  })

  const updateAssignment = useMutation({
    mutationFn: () =>
      recommendationApi.update(orgId, websiteId, rec.id, {
        assignee_id: assigneeId || null,
        due_date: dueDate || null,
      }),
    onSuccess: () => {
      setLocalError(null)
      onChanged(null)
    },
    onError: (err) => setLocalError(toApiError(err).message),
  })

  const components = (wire.components ?? {}) as Record<string, unknown>
  const evidence = (wire.evidence ?? {}) as Record<string, unknown>
  const expl = plainExplanation(rec, wire, s, lang)

  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>{s.details}</DialogTitle>
          <DialogDescription>
            {rec.formula_version} · {fmtDate(rec.created_at, timeZone)}
          </DialogDescription>
        </DialogHeader>

        <div className="max-h-[60vh] space-y-4 overflow-auto pr-1">
          {localError ? (
            <Alert>
              {t.error}: {localError}
            </Alert>
          ) : null}

          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={priorityVariant(rec.priority)}>
              {priorityLabel(rec.priority, s)}
            </Badge>
            <Badge variant={statusVariant(rec.status)}>{statusLabel(rec.status, s)}</Badge>
            <span className="text-sm text-muted-foreground">
              {s.bps}: {rec.bps_score === null ? '—' : rec.bps_score}
            </span>
            <span className="text-sm text-muted-foreground">
              {s.source}: {sourceLabel(rec.source_type, s)}
              {wire.source_key ? ` (${wire.source_key})` : ''}
            </span>
          </div>

          <div>
            <h3 className="font-medium">{rec.title}</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              <span className="font-medium text-foreground">{s.problem}: </span>
              {wire.problem_description ?? rec.problem ?? '—'}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              <span className="font-medium text-foreground">{s.action}: </span>
              {wire.suggested_action ?? rec.action ?? '—'}
            </p>
            <p className="mt-1 text-sm text-muted-foreground">
              <span className="font-medium text-foreground">{s.expected}: </span>
              {rec.expected_outcome ?? '—'}
            </p>
          </div>

          <div>
            <h4 className="mb-1 text-sm font-medium">{s.plainTitle}</h4>
            <p className="text-sm">{expl.intro}</p>
            {expl.bullets.length > 0 ? (
              <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
                {expl.bullets.map((line, i) => (
                  <li key={i}>{line}</li>
                ))}
              </ul>
            ) : null}
            <p className="mt-3 text-sm font-medium">{s.plainNextLabel}</p>
            <ul className="mt-1 list-disc space-y-1 pl-5 text-sm">
              {expl.next.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </div>

          <div>
            <h4 className="mb-1 text-sm font-medium">{s.components}</h4>
            <ComponentsTable components={components} bpsScore={rec.bps_score} s={s} />
          </div>

          <div>
            <h4 className="mb-1 text-sm font-medium">{s.evidence}</h4>
            <EvidenceDetail
              evidence={evidence}
              sourceType={rec.source_type}
              s={s}
              lang={lang}
            />
          </div>

          {!isTerminal ? (
            <>
              <div className="space-y-3 rounded-md border p-3">
                <p className="text-sm text-muted-foreground">{s.editNote}</p>
                <div className="grid gap-3 md:grid-cols-2">
                  <div className="space-y-1">
                    <Label>{s.assignee}</Label>
                    {/* Native select (batch 26.41): the Radix dropdown
                        inside this scrollable dialog did not show the
                        member list for Alan — only "Chưa giao". */}
                    <select
                      className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
                      value={assigneeId}
                      onChange={(e) => setAssigneeId(e.target.value)}
                      disabled={membersQuery.isLoading}
                    >
                      <option value="">{s.unassigned}</option>
                      {(membersQuery.data?.items ?? []).map((m) => (
                        <option key={m.user_id} value={m.user_id}>
                          {m.name ? `${m.name} (${m.email})` : m.email} — {roleLabel(m.role, s)}
                        </option>
                      ))}
                      {assigneeId &&
                      !(membersQuery.data?.items ?? []).some((m) => m.user_id === assigneeId) ? (
                        <option value={assigneeId}>{assigneeId}</option>
                      ) : null}
                    </select>
                    {membersQuery.isLoading ? (
                      <p className="text-xs text-muted-foreground">{s.membersLoading}</p>
                    ) : membersQuery.isError ? (
                      <p className="text-xs text-destructive">{s.membersError}</p>
                    ) : null}
                  </div>
                  <div className="space-y-1">
                    <Label>{s.dueDate}</Label>
                    <Input
                      type="date"
                      value={dueDate}
                      onChange={(e) => setDueDate(e.target.value)}
                    />
                  </div>
                </div>
                <Button
                  size="sm"
                  disabled={updateAssignment.isPending}
                  onClick={() => void updateAssignment.mutate()}
                >
                  {s.saveAssignment}
                </Button>
              </div>

              <div className="space-y-2 rounded-md border p-3">
                <Label>{s.moveTo}</Label>
                <Input
                  placeholder={s.note}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
                <div className="flex flex-wrap gap-2">
                  {transitions.length === 0 ? (
                    <p className="text-sm text-muted-foreground">{s.terminal}</p>
                  ) : (
                    transitions.map((to) => (
                      <Button
                        key={to}
                        size="sm"
                        variant={to === 'rejected' || to === 'cancelled' ? 'destructive' : 'outline'}
                        disabled={changeStatus.isPending}
                        onClick={() => void changeStatus.mutate(to)}
                      >
                        {statusLabel(to, s)}
                      </Button>
                    ))
                  )}
                </div>
              </div>
            </>
          ) : (
            <Alert tone="info">{s.terminal}</Alert>
          )}

          <div>
            <h4 className="mb-1 text-sm font-medium">{s.history}</h4>
            {historyQuery.isLoading ? (
              <LoadingState />
            ) : historyQuery.error ? (
              <Alert>
                {t.error}: {historyQuery.error.message}
              </Alert>
            ) : (historyQuery.data?.items ?? []).length === 0 ? (
              <EmptyState message="—" />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.histFrom}</TableHead>
                    <TableHead>{s.histTo}</TableHead>
                    <TableHead>{s.histNote}</TableHead>
                    <TableHead>{s.histDate}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(historyQuery.data?.items ?? []).map((h, i) => {
                    const row = h as Record<string, unknown>
                    return (
                      <TableRow key={String(row.id ?? i)}>
                        <TableCell>{statusLabel(String(row.from_status ?? '—'), s)}</TableCell>
                        <TableCell>{statusLabel(String(row.to_status ?? '—'), s)}</TableCell>
                        <TableCell>{String(row.note ?? '—')}</TableCell>
                        <TableCell>{fmtDate(String(row.created_at ?? ''), timeZone)}</TableCell>
                      </TableRow>
                    )
                  })}
                </TableBody>
              </Table>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}
