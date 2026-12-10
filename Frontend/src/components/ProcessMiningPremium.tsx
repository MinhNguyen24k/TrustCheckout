import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Check, Copy, Lock } from 'lucide-react'
import { orgApi, processMiningApi } from '@/lib/api'
import { useLang, type Lang } from '@/lib/i18n'
import { fmtDuration } from '@/lib/duration'
import {
  PROCESS_PREMIUM_FEATURE_LEVELS,
  processMiningLevelLabel,
  type ProcessPremiumFeature,
} from '@/lib/processMiningLevel'
import type {
  ProcessAlert,
  ProcessRemediationResult,
  ProcessSimulationResult,
  TrackingKeyCreated,
} from '@/lib/types'
import { EmptyState, ErrorState, fmtDate, fmtVnd } from '@/components/common'
import { Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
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

/**
 * Process Mining premium tab (batch 26.44). The plan level gates
 * only these NEW features — every existing mining analysis stays
 * available on every plan. Locked features render an upgrade card
 * and never call their (403) endpoints; only the overview is
 * fetched at every level.
 */

const STRINGS: Record<Lang, Record<string, string>> = {
  vi: {
    currentLevel: 'Mức tính năng cao cấp hiện tại',
    levelNote:
      'Mọi phân tích Khai phá quy trình hiện có (tổng quan, sơ đồ, điểm nghẽn, nhân sự, tuân thủ, so sánh trước/sau) dùng được ở mọi gói. Mức này chỉ mở thêm các tính năng cao cấp mới bên dưới.',
    unlocked: 'Đã mở',
    locked: 'Chưa mở',
    requiredLevel: 'Cần mức',
    upgrade: 'Nâng cấp gói',
    lockedBody: 'Tính năng này chưa mở trong gói hiện tại của tổ chức.',
    actionFailed: 'Thao tác không thành công. Vui lòng thử lại.',
    loadFailed: 'Không tải được dữ liệu tính năng cao cấp.',
    loading: 'Đang tải…',
    featTracking: 'Thu dữ liệu tự động',
    featTrackingDesc: 'Gắn đoạn mã theo dõi vào website để sự kiện tự chảy về, không cần nhập CSV thủ công.',
    featAlerts: 'Cảnh báo quy trình',
    featAlertsDesc: 'Cảnh báo khi điểm nghẽn, vi phạm SLA, hoàn tiền hoặc rớt khách vượt ngưỡng.',
    featJourney: 'Hành trình theo nhóm & phiên rớt',
    featJourneyDesc: 'Chuyển đổi theo thiết bị/nguồn/khu vực/sản phẩm và xem lại dòng sự kiện của phiên rớt.',
    featStepConfig: 'Quy trình chuẩn, SLA, chi phí & người chịu trách nhiệm',
    featStepConfigDesc: 'Khai báo bước chuẩn, thời gian SLA, chi phí mỗi đơn và người chịu trách nhiệm từng bước.',
    featSimulation: 'Mô phỏng cải tiến',
    featSimulationDesc: 'Ước tính thời gian và chi phí tiết kiệm nếu giảm chờ hoặc bỏ bước lặp.',
    featRemediation: 'Khắc phục & giao việc',
    featRemediationDesc: 'Tạo việc khắc phục từ cảnh báo/điểm nghẽn và giao cho người chịu trách nhiệm.',
    featDarkImpact: 'Tác động dark pattern',
    featDarkImpactDesc: 'Nối dark pattern đã xác nhận với bước rớt khách và doanh thu có thể mất (ước tính).',
    trackingTitle: 'Thu dữ liệu tự động',
    websiteVerified: 'Website đã xác nhận',
    websiteNotVerified: 'Website chưa xác nhận',
    verifyFirst:
      'Hãy xác nhận quyền sở hữu website trước khi tạo khóa thu dữ liệu: vào trang Website và hoàn tất xác nhận, rồi quay lại đây.',
    goWebsites: 'Đi tới trang Website',
    keyPrefix: 'Khóa hiện tại',
    noKey: 'Chưa có khóa thu dữ liệu.',
    lastUsed: 'Khóa dùng lần cuối',
    lastEvent: 'Sự kiện nhận lần cuối',
    never: 'Chưa có',
    createKey: 'Tạo khóa thu dữ liệu',
    rotateKey: 'Tạo khóa mới (thay khóa cũ)',
    rotateConfirm: 'Tạo khóa mới sẽ làm khóa cũ ngừng hoạt động ngay. Tiếp tục?',
    revokeKey: 'Thu hồi khóa',
    revokeConfirm: 'Thu hồi khóa sẽ ngừng thu dữ liệu từ website ngay. Tiếp tục?',
    revoked: 'Đã thu hồi khóa thu dữ liệu.',
    keyOnceWarning:
      'Khóa đầy đủ chỉ hiện một lần duy nhất tại đây. Hãy sao chép và lưu ở nơi an toàn; đoạn mã bên dưới đã chứa khóa.',
    trackingKeyLabel: 'Khóa thu dữ liệu',
    snippetLabel: 'Đoạn mã gắn vào website',
    endpointLabel: 'Điểm nhận sự kiện',
    copy: 'Sao chép',
    copied: 'Đã sao chép',
    copyFailed: 'Không sao chép tự động được — hãy chọn và sao chép thủ công.',
    alertsTitle: 'Cảnh báo quy trình',
    evaluateAlerts: 'Kiểm tra cảnh báo',
    evaluatedNew: 'Đã kiểm tra: tạo thêm {count} cảnh báo mới.',
    noAlerts: 'Chưa có cảnh báo nào. Bấm “Kiểm tra cảnh báo” để rà soát dữ liệu hiện tại.',
    severity: 'Mức độ',
    status: 'Trạng thái',
    createdAt: 'Tạo lúc',
    sevHigh: 'Cao',
    sevMedium: 'Trung bình',
    sevLow: 'Thấp',
    statusOpen: 'Đang mở',
    statusResolved: 'Đã xử lý',
    statusDismissed: 'Đã bỏ qua',
    thresholdsNote:
      'Ngưỡng cảnh báo: một chuyển đổi chiếm từ {share}% tổng thời gian chờ, tỷ lệ hoàn tiền từ {refund}% số đơn hoàn tất, hoặc từ {drop}% đơn rớt giữa hai bước liên tiếp; vi phạm SLA theo cấu hình quy trình chuẩn.',
    alertBottleneck: 'Điểm nghẽn {from} → {to} chiếm {share}% tổng thời gian chờ',
    alertSla: 'Bước {activity} chờ trung vị {median} phút, vượt SLA {sla} phút',
    alertRefund: 'Tỷ lệ hoàn tiền {rate}% số đơn hoàn tất',
    alertDropoff: '{rate}% đơn rớt giữa {from} và {to}',
    alertGeneric: 'Cảnh báo quy trình',
    journeyTitle: 'Hành trình theo nhóm & phiên rớt',
    journeyNote:
      'Phiên được tách khi không hoạt động quá 30 phút. Dòng thời gian phiên rớt là phát lại các sự kiện đã lưu theo thứ tự, không phải video hay bản ghi màn hình. Chỉ hiện nhóm có dữ liệu thuộc tính trong sự kiện.',
    totalSessions: 'Tổng số phiên',
    completedSessions: 'Phiên hoàn tất',
    conversionRate: 'Tỷ lệ chuyển đổi',
    dimension: 'Nhóm theo',
    segmentValue: 'Giá trị',
    sessions: 'Phiên',
    completed: 'Hoàn tất',
    dimDevice: 'Thiết bị',
    dimSource: 'Nguồn',
    dimRegion: 'Khu vực',
    dimProduct: 'Sản phẩm',
    unknownValue: 'Không rõ',
    noSegments: 'Chưa có thuộc tính thiết bị/nguồn/khu vực/sản phẩm trong sự kiện nên chưa chia nhóm được.',
    droppedTitle: 'Phiên rớt gần đây',
    noDropped: 'Không có phiên rớt nào.',
    lastActivity: 'Bước cuối',
    endedAt: 'Kết thúc',
    funnelReached: 'Bước phễu đã tới',
    viewTimeline: 'Xem dòng sự kiện',
    hideTimeline: 'Ẩn dòng sự kiện',
    pageUrl: 'Trang',
    stepConfigTitle: 'Quy trình chuẩn, SLA, chi phí & người chịu trách nhiệm',
    stepConfigNote:
      'Khai báo các bước chính theo thứ tự chuẩn. SLA là thời gian chờ tối đa vào bước (phút); chi phí mỗi đơn dùng cho mô phỏng và ước tính. Để trống nếu chưa khai báo.',
    activity: 'Hoạt động',
    slaMinutes: 'SLA (phút)',
    costPerCase: 'Chi phí/đơn (₫)',
    owner: 'Người chịu trách nhiệm',
    noOwner: 'Chưa gán',
    isStandard: 'Bước chuẩn',
    addStep: 'Thêm bước',
    removeStep: 'Xóa bước',
    saveSteps: 'Lưu quy trình chuẩn',
    stepsSaved: 'Đã lưu quy trình chuẩn.',
    stepsInvalid:
      'Kiểm tra lại: hoạt động không được trống hoặc trùng nhau, SLA phải lớn hơn 0, chi phí không được âm.',
    simulationTitle: 'Mô phỏng cải tiến',
    simulationNote:
      'Kết quả là ước tính từ dữ liệu chờ hiện tại, không phải cam kết tiết kiệm thực tế.',
    transition: 'Chuyển đổi (từ điểm nghẽn)',
    noTransitions: 'Chưa có dữ liệu điểm nghẽn; hãy chọn bước đầu và bước cuối thủ công.',
    fromStep: 'Từ bước',
    toStep: 'Đến bước',
    waitReduction: 'Giảm thời gian chờ (%)',
    removeRepeats: 'Bỏ các lần lặp bước',
    runSimulation: 'Chạy mô phỏng',
    simInvalid: 'Tỷ lệ giảm chờ phải từ 0 đến 100 và hai bước phải khác nhau.',
    simTransitionCount: 'Số lần chuyển đổi',
    simCurrentWait: 'Tổng chờ hiện tại',
    simSaved: 'Ước tính tiết kiệm thời gian',
    simNewWait: 'Tổng chờ ước tính sau cải tiến',
    simRepeatSaved: 'Ước tính tiết kiệm nhờ bỏ lặp',
    simCostSaved: 'Ước tính tiết kiệm chi phí',
    simNoCost: 'Chưa cấu hình chi phí mỗi đơn cho bước này nên chưa ước tính được chi phí tiết kiệm.',
    remediationTitle: 'Khắc phục & giao việc',
    remediationNote:
      'Tạo việc khắc phục từ cảnh báo đang mở hoặc điểm nghẽn lớn nhất, giao cho người chịu trách nhiệm của bước liên quan (nếu đã cấu hình).',
    dueInDays: 'Hạn hoàn thành (số ngày)',
    createRemediation: 'Tạo việc khắc phục',
    remediationInvalid: 'Hạn hoàn thành phải từ 1 đến 365 ngày.',
    remediationCreated: 'Đã tạo việc khắc phục và giao việc.',
    remediationExists: 'Việc khắc phục cho vấn đề này đã tồn tại, không tạo trùng.',
    remediationDue: 'Hạn',
    remediationAssignee: 'Người được giao',
    viewRecommendations: 'Xem trong mục Khuyến nghị',
    darkTitle: 'Tác động dark pattern lên bước rớt',
    darkNote:
      'Doanh thu có thể mất là ước tính từ giá trị đơn trung bình và số đơn rớt sau bước trùng dark pattern. Đây là quan sát trùng vị trí, không khẳng định dark pattern gây ra việc rớt khách.',
    avgOrderValue: 'Giá trị đơn trung bình',
    completedWithRevenue: 'Đơn hoàn tất có dữ liệu doanh thu',
    noRevenueData: 'Chưa có dữ liệu doanh thu nên chưa ước tính được doanh thu có thể mất.',
    finding: 'Phát hiện',
    matchedStep: 'Bước trùng',
    reachedStep: 'Đơn tới bước',
    droppedAfter: 'Đơn rớt sau bước',
    dropRate: 'Tỷ lệ rớt sau bước',
    revenueAtRisk: 'Doanh thu có thể mất (ước tính)',
    noDarkItems: 'Chưa có phát hiện dark pattern đã xác nhận nào cho website này.',
  },
  en: {
    currentLevel: 'Current premium-feature level',
    levelNote:
      'Every existing Process Mining analysis (overview, diagram, bottlenecks, staff, conformance, before/after comparison) is available on every plan. This level only unlocks the new premium features below.',
    unlocked: 'Unlocked',
    locked: 'Locked',
    requiredLevel: 'Requires level',
    upgrade: 'Upgrade plan',
    lockedBody: 'This feature is not included in your organization’s current plan.',
    actionFailed: 'The action failed. Please try again.',
    loadFailed: 'Could not load the premium-feature data.',
    loading: 'Loading…',
    featTracking: 'Automatic data collection',
    featTrackingDesc: 'Add the tracking snippet to your website so events flow in automatically, no manual CSV import.',
    featAlerts: 'Process alerts',
    featAlertsDesc: 'Alerts when bottlenecks, SLA breaches, refunds or drop-off cross the thresholds.',
    featJourney: 'Journey segments & dropped sessions',
    featJourneyDesc: 'Conversion by device/source/region/product and event-timeline replay of dropped sessions.',
    featStepConfig: 'Standard process, SLA, cost & owner',
    featStepConfigDesc: 'Declare standard steps, SLA minutes, cost per case and the owner of each step.',
    featSimulation: 'Improvement simulation',
    featSimulationDesc: 'Estimate time and cost saved by cutting waiting or removing repeated steps.',
    featRemediation: 'Remediation & assignment',
    featRemediationDesc: 'Create a remediation task from an alert/bottleneck and assign it to the responsible person.',
    featDarkImpact: 'Dark-pattern impact',
    featDarkImpactDesc: 'Link confirmed dark patterns to the drop-off step and revenue at risk (estimate).',
    trackingTitle: 'Automatic data collection',
    websiteVerified: 'Website verified',
    websiteNotVerified: 'Website not verified',
    verifyFirst:
      'Verify website ownership before creating a tracking key: finish verification on the Websites page, then come back here.',
    goWebsites: 'Go to Websites page',
    keyPrefix: 'Current key',
    noKey: 'No tracking key yet.',
    lastUsed: 'Key last used',
    lastEvent: 'Last event received',
    never: 'None yet',
    createKey: 'Create tracking key',
    rotateKey: 'Create a new key (replaces the old one)',
    rotateConfirm: 'Creating a new key immediately disables the old one. Continue?',
    revokeKey: 'Revoke key',
    revokeConfirm: 'Revoking the key immediately stops data collection from the website. Continue?',
    revoked: 'The tracking key has been revoked.',
    keyOnceWarning:
      'The full key is shown only once, here. Copy it and store it safely; the snippet below already contains the key.',
    trackingKeyLabel: 'Tracking key',
    snippetLabel: 'Snippet to add to your website',
    endpointLabel: 'Event endpoint',
    copy: 'Copy',
    copied: 'Copied',
    copyFailed: 'Automatic copy failed — please select and copy manually.',
    alertsTitle: 'Process alerts',
    evaluateAlerts: 'Check for alerts',
    evaluatedNew: 'Checked: {count} new alert(s) created.',
    noAlerts: 'No alerts yet. Click “Check for alerts” to scan the current data.',
    severity: 'Severity',
    status: 'Status',
    createdAt: 'Created',
    sevHigh: 'High',
    sevMedium: 'Medium',
    sevLow: 'Low',
    statusOpen: 'Open',
    statusResolved: 'Resolved',
    statusDismissed: 'Dismissed',
    thresholdsNote:
      'Alert thresholds: one transition holding at least {share}% of total waiting time, a refund rate of at least {refund}% of completed orders, or at least {drop}% of cases dropping between consecutive steps; SLA breaches follow the standard-process config.',
    alertBottleneck: 'Bottleneck {from} → {to} holds {share}% of total waiting time',
    alertSla: 'Step {activity} median wait {median} min exceeds SLA {sla} min',
    alertRefund: 'Refund rate {rate}% of completed orders',
    alertDropoff: '{rate}% of cases drop between {from} and {to}',
    alertGeneric: 'Process alert',
    journeyTitle: 'Journey segments & dropped sessions',
    journeyNote:
      'Sessions split after 30 minutes of inactivity. A dropped-session timeline replays the stored events in order; it is not a video or screen recording. Only dimensions present in event attributes are shown.',
    totalSessions: 'Total sessions',
    completedSessions: 'Completed sessions',
    conversionRate: 'Conversion rate',
    dimension: 'Grouped by',
    segmentValue: 'Value',
    sessions: 'Sessions',
    completed: 'Completed',
    dimDevice: 'Device',
    dimSource: 'Source',
    dimRegion: 'Region',
    dimProduct: 'Product',
    unknownValue: 'Unknown',
    noSegments: 'No device/source/region/product attributes in the events yet, so segments cannot be built.',
    droppedTitle: 'Recent dropped sessions',
    noDropped: 'No dropped sessions.',
    lastActivity: 'Last step',
    endedAt: 'Ended',
    funnelReached: 'Funnel steps reached',
    viewTimeline: 'View event timeline',
    hideTimeline: 'Hide event timeline',
    pageUrl: 'Page',
    stepConfigTitle: 'Standard process, SLA, cost & owner',
    stepConfigNote:
      'Declare the main steps in standard order. SLA is the maximum wait into the step (minutes); cost per case feeds simulation and estimates. Leave blank when not configured.',
    activity: 'Activity',
    slaMinutes: 'SLA (minutes)',
    costPerCase: 'Cost/case (₫)',
    owner: 'Owner',
    noOwner: 'Unassigned',
    isStandard: 'Standard step',
    addStep: 'Add step',
    removeStep: 'Remove step',
    saveSteps: 'Save standard process',
    stepsSaved: 'Standard process saved.',
    stepsInvalid:
      'Please check: activities must be non-empty and unique, SLA must be greater than 0, cost cannot be negative.',
    simulationTitle: 'Improvement simulation',
    simulationNote:
      'Results are estimates from current waiting data, not a guaranteed saving.',
    transition: 'Transition (from bottlenecks)',
    noTransitions: 'No bottleneck data yet; pick the from/to steps manually.',
    fromStep: 'From step',
    toStep: 'To step',
    waitReduction: 'Waiting-time reduction (%)',
    removeRepeats: 'Remove repeated steps',
    runSimulation: 'Run simulation',
    simInvalid: 'The reduction must be between 0 and 100 and the two steps must differ.',
    simTransitionCount: 'Transition count',
    simCurrentWait: 'Current total wait',
    simSaved: 'Estimated time saved',
    simNewWait: 'Estimated total wait after improvement',
    simRepeatSaved: 'Estimated saving from removing repeats',
    simCostSaved: 'Estimated cost saved',
    simNoCost: 'Cost per case is not configured for this step, so the cost saving cannot be estimated yet.',
    remediationTitle: 'Remediation & assignment',
    remediationNote:
      'Create a remediation task from an open alert or the biggest bottleneck, assigned to the configured step owner when available.',
    dueInDays: 'Due in (days)',
    createRemediation: 'Create remediation task',
    remediationInvalid: 'The due period must be between 1 and 365 days.',
    remediationCreated: 'Remediation task created and assigned.',
    remediationExists: 'A remediation task for this issue already exists; no duplicate was created.',
    remediationDue: 'Due',
    remediationAssignee: 'Assignee',
    viewRecommendations: 'View in Recommendations',
    darkTitle: 'Dark-pattern impact on the drop-off step',
    darkNote:
      'Revenue at risk is estimated from the average order value and cases dropping after the step matching a dark pattern. This is observed co-location; it does not claim the pattern caused the drop-off.',
    avgOrderValue: 'Average order value',
    completedWithRevenue: 'Completed cases with revenue data',
    noRevenueData: 'No revenue data yet, so revenue at risk cannot be estimated.',
    finding: 'Finding',
    matchedStep: 'Matched step',
    reachedStep: 'Cases reaching step',
    droppedAfter: 'Cases dropped after step',
    dropRate: 'Drop rate after step',
    revenueAtRisk: 'Revenue at risk (estimate)',
    noDarkItems: 'No confirmed dark-pattern findings for this website yet.',
  },
}

const FEATURE_ORDER: ProcessPremiumFeature[] = [
  'tracking',
  'alerts',
  'journey_segments',
  'step_config',
  'simulation',
  'remediation',
  'dark_pattern_impact',
]

const DEFAULT_STEPS = [
  'Product Viewed',
  'Added to Cart',
  'Checkout Started',
  'Payment Initiated',
  'Order Completed',
  'Order Confirmed',
  'Order Packed',
  'Order Shipped',
  'Order Delivered',
]

type StepRow = {
  activity: string
  sla: string
  cost: string
  owner: string
  isStandard: boolean
}

export interface PremiumTransition {
  from_activity: string
  to_activity: string
  count: number
}

export function ProcessMiningPremium({
  orgId,
  websiteId,
  transitions,
  activities,
  act,
  findingTitle,
  timeZone,
}: {
  orgId: string
  websiteId: string
  transitions: PremiumTransition[]
  activities: string[]
  act: (activity: string) => string
  findingTitle: (title: string) => string
  timeZone?: string | null
}) {
  const { lang } = useLang()
  const s = STRINGS[lang]
  const queryClient = useQueryClient()
  const pct = (v: number | null | undefined) =>
    v === null || v === undefined ? '—' : `${(v * 100).toFixed(1)}%`
  const featureName: Record<ProcessPremiumFeature, string> = {
    tracking: s.featTracking,
    alerts: s.featAlerts,
    journey_segments: s.featJourney,
    step_config: s.featStepConfig,
    simulation: s.featSimulation,
    remediation: s.featRemediation,
    dark_pattern_impact: s.featDarkImpact,
  }
  const featureDesc: Record<ProcessPremiumFeature, string> = {
    tracking: s.featTrackingDesc,
    alerts: s.featAlertsDesc,
    journey_segments: s.featJourneyDesc,
    step_config: s.featStepConfigDesc,
    simulation: s.featSimulationDesc,
    remediation: s.featRemediationDesc,
    dark_pattern_impact: s.featDarkImpactDesc,
  }

  const overviewQ = useQuery({
    queryKey: ['pm-premium-overview', orgId, websiteId],
    queryFn: () => processMiningApi.premiumOverview(orgId, websiteId),
  })
  const overview = overviewQ.data
  const features = overview?.features
  const invalidateOverview = () =>
    queryClient.invalidateQueries({ queryKey: ['pm-premium-overview', orgId, websiteId] })

  /* ---- tracking key ---- */
  const [createdKey, setCreatedKey] = useState<TrackingKeyCreated | null>(null)
  const [copiedWhat, setCopiedWhat] = useState<string | null>(null)
  const [copyFailed, setCopyFailed] = useState(false)
  const [revokedMsg, setRevokedMsg] = useState(false)
  const createKeyMut = useMutation({
    mutationFn: () => processMiningApi.createTrackingKey(orgId, websiteId),
    onSuccess: (data) => {
      setCreatedKey(data)
      setRevokedMsg(false)
      void invalidateOverview()
    },
  })
  const revokeKeyMut = useMutation({
    mutationFn: () => processMiningApi.revokeTrackingKey(orgId, websiteId),
    onSuccess: () => {
      setCreatedKey(null)
      setRevokedMsg(true)
      void invalidateOverview()
    },
  })
  const copyText = async (what: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text)
      setCopiedWhat(what)
      setCopyFailed(false)
    } catch {
      setCopiedWhat(null)
      setCopyFailed(true)
    }
  }

  /* ---- alerts ---- */
  const alertsQ = useQuery({
    queryKey: ['pm-premium-alerts', orgId, websiteId],
    queryFn: () => processMiningApi.listAlerts(orgId, websiteId),
    enabled: features?.alerts === true,
  })
  const [evaluatedCount, setEvaluatedCount] = useState<number | null>(null)
  const evaluateMut = useMutation({
    mutationFn: () => processMiningApi.evaluateAlerts(orgId, websiteId),
    onSuccess: (data) => {
      setEvaluatedCount(data.created.length)
      queryClient.setQueryData(['pm-premium-alerts', orgId, websiteId], {
        alerts: data.alerts,
        thresholds: data.thresholds,
      })
      void invalidateOverview()
    },
  })
  const alertTitle = (a: ProcessAlert): string => {
    const d = a.detail ?? {}
    const numOf = (k: string) => (typeof d[k] === 'number' ? (d[k] as number) : null)
    const strOf = (k: string) => (typeof d[k] === 'string' ? (d[k] as string) : '')
    if (a.type === 'bottleneck_share' && numOf('share_of_total_wait') !== null) {
      return s.alertBottleneck
        .replace('{from}', act(strOf('from_activity')))
        .replace('{to}', act(strOf('to_activity')))
        .replace('{share}', String(Math.round((numOf('share_of_total_wait') ?? 0) * 100)))
    }
    if (a.type === 'sla_breach' && numOf('median_wait_minutes') !== null) {
      return s.alertSla
        .replace('{activity}', act(strOf('activity')))
        .replace('{median}', (numOf('median_wait_minutes') ?? 0).toFixed(1))
        .replace('{sla}', String(numOf('sla_minutes') ?? '—'))
    }
    if (a.type === 'refund_rate' && numOf('refund_rate') !== null) {
      return s.alertRefund.replace(
        '{rate}',
        String(Math.round((numOf('refund_rate') ?? 0) * 100)),
      )
    }
    if (a.type === 'step_dropoff' && numOf('drop_rate') !== null) {
      return s.alertDropoff
        .replace('{rate}', String(Math.round((numOf('drop_rate') ?? 0) * 100)))
        .replace('{from}', act(strOf('from_activity')))
        .replace('{to}', act(strOf('to_activity')))
    }
    return lang === 'en' ? a.title : s.alertGeneric
  }
  const severityLabel = (sev: string) =>
    sev === 'high' ? s.sevHigh : sev === 'low' ? s.sevLow : s.sevMedium
  const statusLabel = (status: string) =>
    status === 'open'
      ? s.statusOpen
      : status === 'resolved'
        ? s.statusResolved
        : status === 'dismissed'
          ? s.statusDismissed
          : status

  /* ---- journey segments ---- */
  const journeyQ = useQuery({
    queryKey: ['pm-premium-journey', orgId, websiteId],
    queryFn: () => processMiningApi.journeySegments(orgId, websiteId),
    enabled: features?.journey_segments === true,
  })
  const [openSession, setOpenSession] = useState<string | null>(null)
  const dimensionLabel = (dim: string) =>
    dim === 'device'
      ? s.dimDevice
      : dim === 'source'
        ? s.dimSource
        : dim === 'region'
          ? s.dimRegion
          : dim === 'product'
            ? s.dimProduct
            : dim

  /* ---- step configs ---- */
  const membersQ = useQuery({
    queryKey: ['org-members', orgId],
    queryFn: () => orgApi.members(orgId),
    enabled: features?.step_config === true,
  })
  const members = membersQ.data?.items ?? []
  const initialRows: StepRow[] = (() => {
    const configs = overview?.step_configs ?? []
    if (configs.length > 0) {
      return [...configs]
        .sort((a, b) => a.sort_order - b.sort_order)
        .map((c) => ({
          activity: c.activity,
          sla: c.sla_minutes === null ? '' : String(c.sla_minutes),
          cost: c.cost_per_case === null ? '' : String(c.cost_per_case),
          owner: c.owner_user_id ?? '',
          isStandard: c.is_standard,
        }))
    }
    const steps = activities.length > 0 ? activities : DEFAULT_STEPS
    return steps.map((activity) => ({
      activity,
      sla: '',
      cost: '',
      owner: '',
      isStandard: true,
    }))
  })()
  const [editedRows, setEditedRows] = useState<StepRow[] | null>(null)
  const rows = editedRows ?? initialRows
  const [stepsError, setStepsError] = useState<string | null>(null)
  const [stepsSaved, setStepsSaved] = useState(false)
  const saveStepsMut = useMutation({
    mutationFn: (payload: Parameters<typeof processMiningApi.updateStepConfigs>[2]) =>
      processMiningApi.updateStepConfigs(orgId, websiteId, payload),
    onSuccess: (data) => {
      setStepsSaved(true)
      setStepsError(null)
      setEditedRows(
        [...data.step_configs]
          .sort((a, b) => a.sort_order - b.sort_order)
          .map((c) => ({
            activity: c.activity,
            sla: c.sla_minutes === null ? '' : String(c.sla_minutes),
            cost: c.cost_per_case === null ? '' : String(c.cost_per_case),
            owner: c.owner_user_id ?? '',
            isStandard: c.is_standard,
          })),
      )
      void invalidateOverview()
    },
    onError: () => setStepsError(s.actionFailed),
  })
  const saveSteps = () => {
    const names = rows.map((r) => r.activity.trim())
    const invalid =
      names.some((n) => n === '') ||
      new Set(names).size !== names.length ||
      rows.some((r) => r.sla.trim() !== '' && !(Number(r.sla) > 0)) ||
      rows.some((r) => r.cost.trim() !== '' && !(Number(r.cost) >= 0))
    if (invalid) {
      setStepsError(s.stepsInvalid)
      setStepsSaved(false)
      return
    }
    setStepsSaved(false)
    saveStepsMut.mutate(
      rows.map((r, i) => ({
        activity: r.activity.trim(),
        sla_minutes: r.sla.trim() === '' ? null : Number(r.sla),
        cost_per_case: r.cost.trim() === '' ? null : Number(r.cost),
        owner_user_id: r.owner === '' ? null : r.owner,
        sort_order: i,
        is_standard: r.isStandard,
      })),
    )
  }

  /* ---- simulation ---- */
  const stepOptions = activities.length > 0 ? activities : DEFAULT_STEPS
  const [simTransition, setSimTransition] = useState<string>('')
  const [simFrom, setSimFrom] = useState<string>(stepOptions[0] ?? '')
  const [simTo, setSimTo] = useState<string>(stepOptions[1] ?? '')
  const [simPercent, setSimPercent] = useState<string>('20')
  const [simRemoveRepeats, setSimRemoveRepeats] = useState(false)
  const [simError, setSimError] = useState<string | null>(null)
  const [simResult, setSimResult] = useState<ProcessSimulationResult | null>(null)
  const simMut = useMutation({
    mutationFn: (body: Parameters<typeof processMiningApi.simulation>[2]) =>
      processMiningApi.simulation(orgId, websiteId, body),
    onSuccess: (data) => {
      setSimResult(data)
      setSimError(null)
    },
    onError: () => setSimError(s.actionFailed),
  })
  const runSimulation = () => {
    const picked =
      transitions.length > 0
        ? transitions[Number(simTransition || '0')]
        : undefined
    const from = picked ? picked.from_activity : simFrom
    const to = picked ? picked.to_activity : simTo
    const percent = Number(simPercent)
    if (!from || !to || from === to || !(percent >= 0 && percent <= 100)) {
      setSimError(s.simInvalid)
      return
    }
    setSimError(null)
    simMut.mutate({
      from_activity: from,
      to_activity: to,
      wait_reduction_percent: percent,
      remove_repeats: simRemoveRepeats,
    })
  }

  /* ---- remediation ---- */
  const [dueDays, setDueDays] = useState<string>('7')
  const [remError, setRemError] = useState<string | null>(null)
  const [remResult, setRemResult] = useState<ProcessRemediationResult | null>(null)
  const remMut = useMutation({
    mutationFn: (days: number) => processMiningApi.remediation(orgId, websiteId, days),
    onSuccess: (data) => {
      setRemResult(data)
      setRemError(null)
    },
    onError: () => setRemError(s.actionFailed),
  })
  const createRemediation = () => {
    const days = Number(dueDays)
    if (!Number.isInteger(days) || days < 1 || days > 365) {
      setRemError(s.remediationInvalid)
      return
    }
    setRemError(null)
    remMut.mutate(days)
  }

  /* ---- dark-pattern impact ---- */
  const darkQ = useQuery({
    queryKey: ['pm-premium-dark-impact', orgId, websiteId],
    queryFn: () => processMiningApi.darkPatternImpact(orgId, websiteId),
    enabled: features?.dark_pattern_impact === true,
  })

  if (overviewQ.isLoading) {
    return <p className="text-sm text-muted-foreground">{s.loading}</p>
  }
  if (overviewQ.error || !overview || !features) {
    return <ErrorState message={s.loadFailed} onRetry={() => void overviewQ.refetch()} />
  }

  const lockedCard = (feature: ProcessPremiumFeature) => (
    <div className="space-y-3">
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Lock className="h-4 w-4" aria-hidden /> {s.lockedBody}
      </p>
      <p className="text-sm">
        {s.requiredLevel} {PROCESS_PREMIUM_FEATURE_LEVELS[feature]}:{' '}
        {processMiningLevelLabel(PROCESS_PREMIUM_FEATURE_LEVELS[feature], lang)}
      </p>
      <Button asChild>
        <Link to="/app/billing">{s.upgrade}</Link>
      </Button>
    </div>
  )
  const section = (
    feature: ProcessPremiumFeature,
    title: string,
    body: React.ReactNode,
  ) => (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {title}
          {features[feature] ? (
            <Badge variant="success">{s.unlocked}</Badge>
          ) : (
            <Badge variant="outline">
              {s.locked} · {s.requiredLevel} {PROCESS_PREMIUM_FEATURE_LEVELS[feature]}
            </Badge>
          )}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {features[feature] ? body : lockedCard(feature)}
      </CardContent>
    </Card>
  )

  const thresholds = alertsQ.data?.thresholds ?? {}
  const thresholdPct = (key: string, fallback: number) =>
    typeof thresholds[key] === 'number'
      ? Math.round((thresholds[key] as number) * 100)
      : fallback
  const alerts = alertsQ.data?.alerts ?? overview.recent_alerts
  const assigneeName = remResult?.assignee_id
    ? (members.find((m) => m.user_id === remResult.assignee_id)?.name ??
      members.find((m) => m.user_id === remResult.assignee_id)?.email ??
      null)
    : null

  return (
    <>
      <Card className="mb-6">
        <CardHeader>
          <CardTitle>
            {s.currentLevel}: {overview.level} —{' '}
            {processMiningLevelLabel(overview.level, lang)}
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">{s.levelNote}</p>
          <ul className="grid gap-3 md:grid-cols-2">
            {FEATURE_ORDER.map((feature) => (
              <li key={feature} className="rounded-md border p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{featureName[feature]}</span>
                  {features[feature] ? (
                    <Badge variant="success">{s.unlocked}</Badge>
                  ) : (
                    <Badge variant="outline">
                      {s.locked} · {s.requiredLevel}{' '}
                      {PROCESS_PREMIUM_FEATURE_LEVELS[feature]}
                    </Badge>
                  )}
                </div>
                <p className="mt-1 text-sm text-muted-foreground">{featureDesc[feature]}</p>
                {!features[feature] ? (
                  <Button asChild variant="outline" size="sm" className="mt-2">
                    <Link to="/app/billing">{s.upgrade}</Link>
                  </Button>
                ) : null}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {section(
        'tracking',
        s.trackingTitle,
        <>
          <p className="flex flex-wrap items-center gap-2 text-sm">
            <Badge variant={overview.website_verified ? 'success' : 'warning'}>
              {overview.website_verified ? s.websiteVerified : s.websiteNotVerified}
            </Badge>
          </p>
          {!overview.website_verified ? (
            <div className="space-y-2">
              <p className="text-sm text-muted-foreground">{s.verifyFirst}</p>
              <Button asChild variant="outline">
                <Link to="/app/websites">{s.goWebsites}</Link>
              </Button>
            </div>
          ) : null}
          <dl className="grid gap-2 text-sm md:grid-cols-3">
            <div>
              <dt className="text-muted-foreground">{s.keyPrefix}</dt>
              <dd className="font-mono">
                {overview.tracking_key.key_prefix
                  ? `${overview.tracking_key.key_prefix}…`
                  : s.noKey}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{s.lastUsed}</dt>
              <dd>
                {overview.tracking_key.last_used_at
                  ? fmtDate(overview.tracking_key.last_used_at, timeZone)
                  : s.never}
              </dd>
            </div>
            <div>
              <dt className="text-muted-foreground">{s.lastEvent}</dt>
              <dd>
                {overview.tracking_key.last_event_at
                  ? fmtDate(overview.tracking_key.last_event_at, timeZone)
                  : s.never}
              </dd>
            </div>
          </dl>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              disabled={!overview.website_verified || createKeyMut.isPending}
              onClick={() => {
                if (
                  overview.tracking_key.key_prefix &&
                  !window.confirm(s.rotateConfirm)
                ) {
                  return
                }
                createKeyMut.mutate()
              }}
            >
              {overview.tracking_key.key_prefix ? s.rotateKey : s.createKey}
            </Button>
            {overview.tracking_key.key_prefix ? (
              <Button
                type="button"
                variant="destructive"
                disabled={revokeKeyMut.isPending}
                onClick={() => {
                  if (window.confirm(s.revokeConfirm)) revokeKeyMut.mutate()
                }}
              >
                {s.revokeKey}
              </Button>
            ) : null}
          </div>
          {createKeyMut.isError || revokeKeyMut.isError ? (
            <p className="text-sm text-destructive">{s.actionFailed}</p>
          ) : null}
          {revokedMsg ? <p className="text-sm">{s.revoked}</p> : null}
          {createdKey ? (
            <div className="space-y-3 rounded-md border p-3">
              <p className="text-sm font-medium">{s.keyOnceWarning}</p>
              <div className="space-y-1">
                <Label htmlFor="pm-tracking-key">{s.trackingKeyLabel}</Label>
                <div className="flex flex-wrap gap-2">
                  <Input
                    id="pm-tracking-key"
                    readOnly
                    value={createdKey.tracking_key}
                    className="min-w-64 flex-1 font-mono"
                    onFocus={(e) => e.target.select()}
                  />
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => void copyText('key', createdKey.tracking_key)}
                  >
                    {copiedWhat === 'key' ? <Check aria-hidden /> : <Copy aria-hidden />}
                    {copiedWhat === 'key' ? s.copied : s.copy}
                  </Button>
                </div>
              </div>
              <div className="space-y-1">
                <Label htmlFor="pm-tracking-snippet">{s.snippetLabel}</Label>
                <textarea
                  id="pm-tracking-snippet"
                  readOnly
                  rows={6}
                  value={createdKey.snippet}
                  className="w-full rounded-md border border-input bg-background px-3 py-2 font-mono text-xs"
                  onFocus={(e) => e.target.select()}
                />
                <Button
                  type="button"
                  variant="outline"
                  onClick={() => void copyText('snippet', createdKey.snippet)}
                >
                  {copiedWhat === 'snippet' ? <Check aria-hidden /> : <Copy aria-hidden />}
                  {copiedWhat === 'snippet' ? s.copied : s.copy}
                </Button>
              </div>
              <p className="text-sm">
                <span className="text-muted-foreground">{s.endpointLabel}: </span>
                <span className="font-mono text-xs">{createdKey.endpoint}</span>
              </p>
              {copyFailed ? (
                <p className="text-sm text-destructive">{s.copyFailed}</p>
              ) : null}
            </div>
          ) : null}
        </>,
      )}

      {section(
        'alerts',
        s.alertsTitle,
        <>
          <p className="text-sm text-muted-foreground">
            {s.thresholdsNote
              .replace('{share}', String(thresholdPct('bottleneck_share_min', 30)))
              .replace('{refund}', String(thresholdPct('refund_rate_min', 10)))
              .replace('{drop}', String(thresholdPct('step_dropoff_rate_min', 50)))}
          </p>
          <Button
            type="button"
            disabled={evaluateMut.isPending}
            onClick={() => evaluateMut.mutate()}
          >
            {s.evaluateAlerts}
          </Button>
          {evaluateMut.isError ? (
            <p className="text-sm text-destructive">{s.actionFailed}</p>
          ) : null}
          {evaluatedCount !== null ? (
            <p className="text-sm">
              {s.evaluatedNew.replace('{count}', String(evaluatedCount))}
            </p>
          ) : null}
          {alertsQ.isError ? (
            <ErrorState message={s.loadFailed} onRetry={() => void alertsQ.refetch()} />
          ) : alerts.length === 0 ? (
            <EmptyState message={s.noAlerts} />
          ) : (
            <div className="overflow-x-auto">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.alertsTitle}</TableHead>
                    <TableHead>{s.severity}</TableHead>
                    <TableHead>{s.status}</TableHead>
                    <TableHead>{s.createdAt}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {alerts.map((a) => (
                    <TableRow key={a.id}>
                      <TableCell className="font-medium">{alertTitle(a)}</TableCell>
                      <TableCell>
                        <Badge
                          variant={
                            a.severity === 'high'
                              ? 'destructive'
                              : a.severity === 'medium'
                                ? 'warning'
                                : 'outline'
                          }
                        >
                          {severityLabel(a.severity)}
                        </Badge>
                      </TableCell>
                      <TableCell>{statusLabel(a.status)}</TableCell>
                      <TableCell>
                        {a.created_at ? fmtDate(a.created_at, timeZone) : '—'}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </>,
      )}

      {section(
        'journey_segments',
        s.journeyTitle,
        journeyQ.isLoading ? (
          <p className="text-sm text-muted-foreground">{s.loading}</p>
        ) : journeyQ.isError || !journeyQ.data ? (
          <ErrorState message={s.loadFailed} onRetry={() => void journeyQ.refetch()} />
        ) : (
          <>
            <p className="text-sm text-muted-foreground">{s.journeyNote}</p>
            <dl className="grid gap-2 text-sm md:grid-cols-3">
              <div>
                <dt className="text-muted-foreground">{s.totalSessions}</dt>
                <dd className="text-lg font-semibold">{journeyQ.data.total_sessions}</dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{s.completedSessions}</dt>
                <dd className="text-lg font-semibold">
                  {journeyQ.data.completed_sessions}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{s.conversionRate}</dt>
                <dd className="text-lg font-semibold">
                  {pct(journeyQ.data.conversion_rate)}
                </dd>
              </div>
            </dl>
            {journeyQ.data.segments.length === 0 ? (
              <EmptyState message={s.noSegments} />
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{s.dimension}</TableHead>
                      <TableHead>{s.segmentValue}</TableHead>
                      <TableHead>{s.sessions}</TableHead>
                      <TableHead>{s.completed}</TableHead>
                      <TableHead>{s.conversionRate}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {journeyQ.data.segments.map((seg) => (
                      <TableRow key={`${seg.dimension}-${seg.value}`}>
                        <TableCell>{dimensionLabel(seg.dimension)}</TableCell>
                        <TableCell className="font-medium">
                          {seg.value === 'unknown' ? s.unknownValue : seg.value}
                        </TableCell>
                        <TableCell>{seg.sessions}</TableCell>
                        <TableCell>{seg.completed_sessions}</TableCell>
                        <TableCell>{pct(seg.conversion_rate)}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            <div>
              <h3 className="mb-2 font-medium">{s.droppedTitle}</h3>
              {journeyQ.data.dropped_sessions.length === 0 ? (
                <p className="text-sm text-muted-foreground">{s.noDropped}</p>
              ) : (
                <ul className="space-y-2">
                  {journeyQ.data.dropped_sessions.map((session) => {
                    const key = `${session.case_id}-${session.session_index}`
                    const open = openSession === key
                    return (
                      <li key={key} className="rounded-md border p-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <p className="text-sm">
                            <span className="font-mono text-xs">{session.case_id}</span>
                            {' · '}
                            {s.lastActivity}:{' '}
                            {session.last_activity ? act(session.last_activity) : '—'}
                            {' · '}
                            {s.funnelReached}: {session.funnel_steps_reached}
                            {' · '}
                            {s.endedAt}: {fmtDate(session.ended_at, timeZone)}
                          </p>
                          <Button
                            type="button"
                            variant="outline"
                            size="sm"
                            aria-expanded={open}
                            onClick={() => setOpenSession(open ? null : key)}
                          >
                            {open ? s.hideTimeline : s.viewTimeline}
                          </Button>
                        </div>
                        {open ? (
                          <ol className="mt-3 list-decimal space-y-1 pl-5 text-sm">
                            {session.timeline.map((event) => (
                              <li key={event.event_id}>
                                <span className="font-medium">{act(event.activity)}</span>
                                {' · '}
                                {fmtDate(event.timestamp, timeZone)}
                                {event.page_url ? (
                                  <>
                                    {' · '}
                                    <span className="text-muted-foreground">
                                      {s.pageUrl}: {event.page_url}
                                    </span>
                                  </>
                                ) : null}
                              </li>
                            ))}
                          </ol>
                        ) : null}
                      </li>
                    )
                  })}
                </ul>
              )}
            </div>
          </>
        ),
      )}

      {section(
        'step_config',
        s.stepConfigTitle,
        <>
          <p className="text-sm text-muted-foreground">{s.stepConfigNote}</p>
          <div className="space-y-2">
            {rows.map((row, i) => (
              <div
                key={i}
                className="grid items-end gap-2 md:grid-cols-[2fr_1fr_1fr_1.5fr_auto_auto]"
              >
                <div className="space-y-1">
                  <Label htmlFor={`pm-step-activity-${i}`}>{s.activity}</Label>
                  <Input
                    id={`pm-step-activity-${i}`}
                    value={row.activity}
                    onChange={(e) =>
                      setEditedRows(
                        rows.map((r, j) =>
                          j === i ? { ...r, activity: e.target.value } : r,
                        ),
                      )
                    }
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor={`pm-step-sla-${i}`}>{s.slaMinutes}</Label>
                  <Input
                    id={`pm-step-sla-${i}`}
                    type="number"
                    min="0"
                    step="any"
                    value={row.sla}
                    onChange={(e) =>
                      setEditedRows(
                        rows.map((r, j) => (j === i ? { ...r, sla: e.target.value } : r)),
                      )
                    }
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor={`pm-step-cost-${i}`}>{s.costPerCase}</Label>
                  <Input
                    id={`pm-step-cost-${i}`}
                    type="number"
                    min="0"
                    step="any"
                    value={row.cost}
                    onChange={(e) =>
                      setEditedRows(
                        rows.map((r, j) =>
                          j === i ? { ...r, cost: e.target.value } : r,
                        ),
                      )
                    }
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor={`pm-step-owner-${i}`}>{s.owner}</Label>
                  <select
                    id={`pm-step-owner-${i}`}
                    className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm"
                    value={row.owner}
                    onChange={(e) =>
                      setEditedRows(
                        rows.map((r, j) =>
                          j === i ? { ...r, owner: e.target.value } : r,
                        ),
                      )
                    }
                  >
                    <option value="">{s.noOwner}</option>
                    {members.map((m) => (
                      <option key={m.user_id} value={m.user_id}>
                        {m.name ? `${m.name} (${m.email})` : m.email}
                      </option>
                    ))}
                  </select>
                </div>
                <label className="flex items-center gap-2 pb-2 text-sm">
                  <input
                    type="checkbox"
                    checked={row.isStandard}
                    onChange={(e) =>
                      setEditedRows(
                        rows.map((r, j) =>
                          j === i ? { ...r, isStandard: e.target.checked } : r,
                        ),
                      )
                    }
                  />
                  {s.isStandard}
                </label>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  className="mb-0.5"
                  onClick={() => setEditedRows(rows.filter((_, j) => j !== i))}
                >
                  {s.removeStep}
                </Button>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              variant="outline"
              onClick={() =>
                setEditedRows([
                  ...rows,
                  { activity: '', sla: '', cost: '', owner: '', isStandard: true },
                ])
              }
            >
              {s.addStep}
            </Button>
            <Button
              type="button"
              disabled={saveStepsMut.isPending}
              onClick={saveSteps}
            >
              {s.saveSteps}
            </Button>
          </div>
          {stepsError ? <p className="text-sm text-destructive">{stepsError}</p> : null}
          {stepsSaved ? <p className="text-sm">{s.stepsSaved}</p> : null}
        </>,
      )}

      {section(
        'simulation',
        s.simulationTitle,
        <>
          <p className="text-sm text-muted-foreground">{s.simulationNote}</p>
          <div className="grid items-end gap-3 md:grid-cols-2">
            {transitions.length > 0 ? (
              <div className="space-y-1">
                <Label>{s.transition}</Label>
                <Select
                  value={simTransition || '0'}
                  onValueChange={setSimTransition}
                >
                  <SelectTrigger>
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    {transitions.map((tr, i) => (
                      <SelectItem key={i} value={String(i)}>
                        {act(tr.from_activity)} → {act(tr.to_activity)} ({tr.count})
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            ) : (
              <>
                <p className="text-sm text-muted-foreground md:col-span-2">
                  {s.noTransitions}
                </p>
                <div className="space-y-1">
                  <Label>{s.fromStep}</Label>
                  <Select value={simFrom} onValueChange={setSimFrom}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {stepOptions.map((a) => (
                        <SelectItem key={a} value={a}>
                          {act(a)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="space-y-1">
                  <Label>{s.toStep}</Label>
                  <Select value={simTo} onValueChange={setSimTo}>
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {stepOptions.map((a) => (
                        <SelectItem key={a} value={a}>
                          {act(a)}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
              </>
            )}
            <div className="space-y-1">
              <Label htmlFor="pm-sim-percent">{s.waitReduction}</Label>
              <Input
                id="pm-sim-percent"
                type="number"
                min="0"
                max="100"
                step="any"
                value={simPercent}
                onChange={(e) => setSimPercent(e.target.value)}
              />
            </div>
            <label className="flex items-center gap-2 pb-2 text-sm">
              <input
                type="checkbox"
                checked={simRemoveRepeats}
                onChange={(e) => setSimRemoveRepeats(e.target.checked)}
              />
              {s.removeRepeats}
            </label>
          </div>
          <Button type="button" disabled={simMut.isPending} onClick={runSimulation}>
            {s.runSimulation}
          </Button>
          {simError ? <p className="text-sm text-destructive">{simError}</p> : null}
          {simResult ? (
            <dl className="grid gap-2 text-sm md:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">{s.transition}</dt>
                <dd className="font-medium">
                  {act(simResult.from_activity)} → {act(simResult.to_activity)} ·{' '}
                  {s.simTransitionCount}: {simResult.transition_count}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{s.simCurrentWait}</dt>
                <dd className="font-medium">
                  {fmtDuration(simResult.current_total_wait_seconds, lang)}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{s.simSaved}</dt>
                <dd className="font-medium">
                  {fmtDuration(simResult.estimated_saved_seconds, lang)}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{s.simNewWait}</dt>
                <dd className="font-medium">
                  {fmtDuration(simResult.estimated_new_total_wait_seconds, lang)}
                </dd>
              </div>
              {simResult.estimated_repeat_saved_seconds > 0 ? (
                <div>
                  <dt className="text-muted-foreground">{s.simRepeatSaved}</dt>
                  <dd className="font-medium">
                    {fmtDuration(simResult.estimated_repeat_saved_seconds, lang)}
                  </dd>
                </div>
              ) : null}
              <div>
                <dt className="text-muted-foreground">{s.simCostSaved}</dt>
                <dd className="font-medium">
                  {simResult.estimated_cost_saved === null
                    ? s.simNoCost
                    : fmtVnd(Math.round(simResult.estimated_cost_saved))}
                </dd>
              </div>
            </dl>
          ) : null}
        </>,
      )}

      {section(
        'remediation',
        s.remediationTitle,
        <>
          <p className="text-sm text-muted-foreground">{s.remediationNote}</p>
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-1">
              <Label htmlFor="pm-remediation-days">{s.dueInDays}</Label>
              <Input
                id="pm-remediation-days"
                type="number"
                min="1"
                max="365"
                step="1"
                className="w-36"
                value={dueDays}
                onChange={(e) => setDueDays(e.target.value)}
              />
            </div>
            <Button
              type="button"
              disabled={remMut.isPending}
              onClick={createRemediation}
            >
              {s.createRemediation}
            </Button>
          </div>
          {remError ? <p className="text-sm text-destructive">{remError}</p> : null}
          {remResult ? (
            <div className="space-y-2 text-sm">
              <p className="font-medium">
                {remResult.created ? s.remediationCreated : s.remediationExists}
              </p>
              {lang === 'en' ? <p>{remResult.title}</p> : null}
              <p>
                {s.status}: {statusLabel(remResult.status)}
                {remResult.due_date
                  ? ` · ${s.remediationDue}: ${remResult.due_date}`
                  : ''}
                {assigneeName ? ` · ${s.remediationAssignee}: ${assigneeName}` : ''}
              </p>
              <Button asChild variant="outline">
                <Link to="/app/recommendations">{s.viewRecommendations}</Link>
              </Button>
            </div>
          ) : null}
        </>,
      )}

      {section(
        'dark_pattern_impact',
        s.darkTitle,
        darkQ.isLoading ? (
          <p className="text-sm text-muted-foreground">{s.loading}</p>
        ) : darkQ.isError || !darkQ.data ? (
          <ErrorState message={s.loadFailed} onRetry={() => void darkQ.refetch()} />
        ) : (
          <>
            <p className="text-sm text-muted-foreground">{s.darkNote}</p>
            <dl className="grid gap-2 text-sm md:grid-cols-2">
              <div>
                <dt className="text-muted-foreground">{s.avgOrderValue}</dt>
                <dd className="font-medium">
                  {darkQ.data.average_order_value === null
                    ? s.noRevenueData
                    : fmtVnd(Math.round(darkQ.data.average_order_value))}
                </dd>
              </div>
              <div>
                <dt className="text-muted-foreground">{s.completedWithRevenue}</dt>
                <dd className="font-medium">
                  {darkQ.data.completed_cases_with_revenue}
                </dd>
              </div>
            </dl>
            {darkQ.data.items.length === 0 ? (
              <EmptyState message={s.noDarkItems} />
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{s.finding}</TableHead>
                      <TableHead>{s.matchedStep}</TableHead>
                      <TableHead>{s.reachedStep}</TableHead>
                      <TableHead>{s.droppedAfter}</TableHead>
                      <TableHead>{s.dropRate}</TableHead>
                      <TableHead>{s.revenueAtRisk}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {darkQ.data.items.map((item) => (
                      <TableRow key={item.finding_id}>
                        <TableCell className="font-medium">
                          {findingTitle(item.title)}
                        </TableCell>
                        <TableCell>
                          {item.matched_step ? act(item.matched_step) : '—'}
                        </TableCell>
                        <TableCell>{item.cases_reached_step}</TableCell>
                        <TableCell>{item.cases_dropped_after_step}</TableCell>
                        <TableCell>{pct(item.drop_rate_after_step)}</TableCell>
                        <TableCell>
                          {item.revenue_at_risk_estimate === null
                            ? '—'
                            : fmtVnd(Math.round(item.revenue_at_risk_estimate))}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            {darkQ.data.average_order_value === null &&
            darkQ.data.items.length > 0 ? (
              <p className="text-sm text-muted-foreground">{s.noRevenueData}</p>
            ) : null}
          </>
        ),
      )}
    </>
  )
}
