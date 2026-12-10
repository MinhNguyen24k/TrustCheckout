import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { billingApi, dataApi, processMiningApi } from '@/lib/api'
import { Lock, Sparkles } from 'lucide-react'
import type { EventRow } from '@/lib/types'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang, type Lang } from '@/lib/i18n'
import { fmtDuration as fmtDurationLang } from '@/lib/duration'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  WebsitePicker,
  fmtDate,
  useWebsites,
} from '@/components/common'
import { DfgDiagram } from '@/components/DfgDiagram'
import { edgeKey } from '@/lib/dfg'
import type { DfgDiagramActivity, DfgDiagramEdge, DfgWaitStats } from '@/components/DfgDiagram'
import { DottedChart } from '@/components/DottedChart'
import type { DottedEvent } from '@/components/DottedChart'
import { CaseTimeline } from '@/components/CaseTimeline'
import { ProcessMiningPremium } from '@/components/ProcessMiningPremium'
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
    title: 'Khai phá quy trình',
    tabOverview: 'Tổng quan', tabDiagram: 'Sơ đồ quy trình', tabBottlenecks: 'Điểm nghẽn & lặp lại', tabPeople: 'Nhân sự & bàn giao', tabConformance: 'Tuân thủ & đơn hàng', tabCompare: 'So sánh trước/sau', tabPremium: 'Cao cấp', tabPremiumLocked: 'Cao cấp (chưa kích hoạt)',
    desc: 'Vòng đời đơn từ xem sản phẩm tới giao hàng, hoàn tiền và hỗ trợ: điểm nghẽn, lặp lại, nhân sự và độ phù hợp quy trình chuẩn.',
    pickWebsite: 'Chọn website',
    dataset: 'Bộ dữ liệu (không bắt buộc)',
    allDatasets: 'Tất cả bộ dữ liệu của website',
    totalEvents: 'Tổng số sự kiện',
    totalCases: 'Tổng số đơn/hồ sơ',
    totalTraces: 'Tổng số chuỗi sự kiện',
    totalTransitions: 'Tổng số chuyển đổi',
    noData: 'Chưa có dữ liệu sự kiện cho website này. Nhập một tệp CSV ở trang Quản lý dữ liệu trước.',
    noFitness: 'Chưa tính được độ phù hợp — chưa có đơn nào để so sánh với mô hình chuẩn.',
    dfgTitle: 'Sơ đồ quy trình thực tế',
    edgesTitle: 'Chuyển đổi giữa các bước',
    from: 'Từ',
    to: 'Đến',
    count: 'Số lần',
    nodesTitle: 'Hoạt động',
    activity: 'Hoạt động',
    events: 'Sự kiện',
    traces: 'Chuỗi',
    startTraces: 'Chuỗi bắt đầu',
    endTraces: 'Chuỗi kết thúc',
    startActivities: 'Hoạt động bắt đầu',
    endActivities: 'Hoạt động kết thúc',
    variantsTitle: 'Biến thể quy trình',
    sequence: 'Chuỗi hoạt động',
    traceCount: 'Số chuỗi',
    percentage: 'Tỷ lệ',
    bottlenecksTitle: 'Nút thắt (thời gian chờ)',
    transition: 'Chuyển đổi',
    median: 'Trung vị',
    mean: 'Trung bình',
    min: 'Nhỏ nhất',
    max: 'Lớn nhất',
    slowest: 'Chuyển đổi chậm nhất',
    noBottlenecks: 'Chưa có chuyển đổi nào để đo thời gian chờ.',
    conformanceTitle: 'Độ phù hợp quy trình chuẩn',
    overallFitness: 'Độ phù hợp tổng thể',
    conformingCases: 'Đơn phù hợp',
    nonConformingCases: 'Đơn không phù hợp',
    referenceModel: 'Mô hình chuẩn',
    casesTitle: 'Đơn/hồ sơ',
    caseId: 'Mã đơn/hồ sơ',
    fitness: 'Độ phù hợp',
    conforming: 'Phù hợp',
    deviations: 'Độ lệch',
    yes: 'Có',
    no: 'Không',
    noDeviations: 'Không có độ lệch.',
    noCases: 'Chưa có đơn nào.',
    computedAt: 'Tính lúc',
    noWebsite: 'Chưa có website nào. Đăng ký website trước.',
    diagramTitle: 'Sơ đồ quy trình',
    modeFrequency: 'Tần suất',
    modeWait: 'Thời gian chờ',
    activitySlider: 'Hoạt động',
    pathSlider: 'Đường đi',
    showAll: 'Hiện tất cả',
    sliderNote:
      'Thanh trượt lọc mọi hoạt động và đường đi theo tần suất: 0% chỉ giữ lại hạng đầu, 100% hiện tất cả. Các bước phễu vẫn xếp theo thứ tự phễu nên trục chính luôn dễ đọc.',
    visibleCount:
      'Đang hiện {shownActivities}/{totalActivities} hoạt động, {shownEdges}/{totalEdges} đường đi',
    clickHint: 'Bấm vào một bước hoặc đường nối để xem chi tiết.',
    selectedNode: 'Bước đã chọn',
    selectedEdge: 'Đường nối đã chọn',
    medianWait: 'Chờ trung vị',
    meanWait: 'Chờ trung bình',
    minWait: 'Chờ nhỏ nhất',
    maxWait: 'Chờ lớn nhất',
    skippedShare: 'Tỉ lệ bỏ qua',
    skippedTitle: 'Bỏ qua từng bước chuẩn',
    skippedCases: 'Số đơn bỏ qua',
    noDiagram: 'Chưa có đủ dữ liệu để vẽ sơ đồ.',
    caseTimesTitle: 'Thời gian xử lý đơn',
    avgCaseTime: 'Thời gian TB / đơn',
    medianCaseTime: 'Trung vị thời gian đơn',
    avgCompletedTime: 'TB đơn đi hết quy trình',
    completedCasesLabel: 'Đơn đi hết quy trình',
    noCaseTimes: 'Chưa có đơn nào để đo thời gian.',
    repeatsTitle: 'Lặp lại theo hoạt động',
    tracesWithRepeat: 'Đơn có lặp',
    extraOccurrences: 'Lần lặp thêm',
    totalOccurrences: 'Tổng lần xuất hiện',
    noRepeats: 'Không có hoạt động nào lặp lại trong một đơn.',
    dottedTitle: 'Biểu đồ chấm — sự kiện theo thời gian',
    dottedRepeat: 'lặp lại',
    dottedNoData: 'Chưa có sự kiện để vẽ.',
    dottedCapped: 'Chỉ hiển thị 2000 sự kiện đầu tiên của mỗi bộ dữ liệu.',
    minCount: 'Số lần tối thiểu',
    sortBy: 'Xếp theo',
    sortMedian: 'Chờ trung vị',
    sortMean: 'Chờ trung bình',
    sortTotal: 'Tổng thời gian chờ',
    reworkCases: 'Đơn có làm lại',
    repeatExtras: 'Lần lặp thêm',
    clickCaseHint: 'Bấm vào một đơn để xem dòng thời gian chi tiết và tô sáng đường đi của nó trên sơ đồ.',
    caseTimelineTitle: 'Dòng thời gian của đơn',
    missingSteps: 'Các bước đơn này không làm',
    noCaseEvents: 'Không tìm thấy sự kiện nào của đơn này.',
    close: 'Đóng',
    waitSincePrevious: 'Chờ từ bước trước',
    step: 'Bước',
    compareTitle: 'So sánh trước / sau (hai bộ dữ liệu)',
    compareDesc: 'Chọn hai bộ dữ liệu cùng website để so sánh các chỉ số chính.',
    compareA: 'Bộ dữ liệu A (trước)',
    compareB: 'Bộ dữ liệu B (sau)',
    compareRun: 'So sánh',
    compareNeedTwo:
      'Cần ít nhất 2 bộ dữ liệu của website này để so sánh. Nhập thêm một tệp CSV ở trang Quản lý dữ liệu.',
    compareMetric: 'Chỉ số',
    compareResult: 'Kết quả',
    compareBetter: 'Tốt hơn',
    compareWorse: 'Kém hơn',
    compareTie: 'Bằng nhau',
    compareNoData: 'Chưa đủ dữ liệu để so sánh.',
    mConversion: 'Tỉ lệ chuyển đổi tổng thể',
    mFitness: 'Độ phù hợp',
    mAvgCase: 'Thời gian TB / đơn',
    mAvgCompleted: 'TB đơn đi hết quy trình',
    mSlowest: 'Chờ trung vị lớn nhất',
    mVariants: 'Số biến thể',
    variantsNote: 'Ít biến thể hơn nghĩa là quy trình chuẩn hoá hơn.',
    insightsTitle: 'Kết luận và khuyến nghị',
    verdictGood: 'Tốt', verdictWatch: 'Cần chú ý', verdictPoor: 'Chưa tốt', verdictNoData: 'Chưa đủ dữ liệu',
    resourcesTitle: 'Nhân sự và bàn giao', noResourceData: 'Chưa có cột người thực hiện trong dữ liệu nên chưa phân tích được tải nhân sự.',
    resource: 'Người thực hiện', role: 'Vai trò', workload: 'Tỉ trọng việc', overloaded: 'Quá tải',
    handoversTitle: 'Bàn giao nhiều nhất', anomaliesTitle: 'Đơn bất thường', noAnomalies: 'Không có đơn bất thường nổi bật.',
    darkLinksTitle: 'Dark pattern đã xác nhận trùng bước quy trình',
    darkLinksNote: 'Chỉ là trùng vị trí quan sát được, không khẳng định dark pattern gây ra rớt khách hay chờ lâu.',
    noDarkLinks: 'Chưa có phát hiện dark pattern đã xác nhận cho website này.',
    matchedStep: 'Bước trùng', overlapBottleneck: 'Trùng điểm nghẽn', overlapDropOff: 'Trùng bước rớt nhiều', overlapNone: 'Không trùng điểm nóng',
    classification: 'Loại lặp', classByDesign: 'Theo thiết kế', classWaiting: 'Chờ / hỏi lại', classRework: 'Làm lại',
    totalWaitCol: 'Tổng chờ', shareWait: 'Tỉ trọng chờ',
    recReduceWait: 'Bước 1: kiểm tra nguyên nhân chờ giữa hai bước này. Bước 2: tự động hóa hoặc thêm người ở bước đích. Bước 3: nhập dữ liệu kỳ sau và so sánh trước/sau.',
    recReduceRework: 'Bước 1: xem các đơn lặp bước. Bước 2: chuẩn hóa hướng dẫn và kiểm tra lỗi ở lần làm đầu. Bước 3: đo lại số lần làm lại.',
    recRebalance: 'Bước 1: chuyển một phần việc sang người khác. Bước 2: xếp người dự phòng. Bước 3: theo dõi tỉ trọng việc kỳ sau.',
    recAnomalies: 'Bước 1: mở từng đơn bất thường. Bước 2: ghi nguyên nhân chờ/lặp. Bước 3: sửa nguyên nhân lặp lại nhiều nhất.',
    recDark: 'Bước 1: kiểm tra nội dung dark pattern ở bước trùng. Bước 2: sửa hoặc chứng minh nội dung đúng. Bước 3: quét lại và đo lại bước đó.',
    mTotalWait: 'Tổng thời gian chờ', mRework: 'Lần làm lại',
    devMissing: 'Thiếu bước', devUnexpected: 'Bước ngoài quy trình chuẩn', devRepeated: 'Lặp bước', devOutOfOrder: 'Sai thứ tự',
    reasonLong: 'Thời gian dài bất thường', reasonRepeated: 'Có bước lặp', reasonDeviations: 'Nhiều độ lệch',
    priorityHigh: 'Ưu tiên cao', priorityMedium: 'Ưu tiên trung bình',
  },
  en: {
    title: 'Process Mining',
    tabOverview: 'Overview', tabDiagram: 'Process diagram', tabBottlenecks: 'Bottlenecks & repeats', tabPeople: 'Staff & handovers', tabConformance: 'Conformance & cases', tabCompare: 'Before/after comparison', tabPremium: 'Premium', tabPremiumLocked: 'Premium (not activated)',
    desc: 'Order lifecycle from product view to delivery, refunds and support: bottlenecks, repeats, staff and conformance.',
    pickWebsite: 'Choose a website',
    dataset: 'Dataset (optional)',
    allDatasets: 'All datasets of this website',
    totalEvents: 'Total events',
    totalCases: 'Total cases',
    totalTraces: 'Total traces',
    totalTransitions: 'Total transitions',
    noData: 'No event data for this website yet. Import a CSV file on the Data Management page first.',
    noFitness: 'Fitness could not be computed — no cases to compare against the reference model yet.',
    dfgTitle: 'Actual process diagram',
    edgesTitle: 'Edges (from → to)',
    from: 'From',
    to: 'To',
    count: 'Count',
    nodesTitle: 'Activities (nodes)',
    activity: 'Activity',
    events: 'Events',
    traces: 'Traces',
    startTraces: 'Start traces',
    endTraces: 'End traces',
    startActivities: 'Start activities',
    endActivities: 'End activities',
    variantsTitle: 'Process variants',
    sequence: 'Activity sequence',
    traceCount: 'Trace count',
    percentage: 'Percentage',
    bottlenecksTitle: 'Bottlenecks (waiting time)',
    transition: 'Transition',
    median: 'Median',
    mean: 'Mean',
    min: 'Min',
    max: 'Max',
    slowest: 'Slowest transition',
    noBottlenecks: 'No transitions to measure waiting time for yet.',
    conformanceTitle: 'Conformance',
    overallFitness: 'Overall fitness',
    conformingCases: 'Conforming cases',
    nonConformingCases: 'Non-conforming cases',
    referenceModel: 'Reference model',
    casesTitle: 'Cases',
    caseId: 'Case ID',
    fitness: 'Fitness',
    conforming: 'Conforming',
    deviations: 'Deviations',
    yes: 'Yes',
    no: 'No',
    noDeviations: 'No deviations.',
    noCases: 'No cases yet.',
    computedAt: 'Computed at',
    noWebsite: 'No websites yet. Register a website first.',
    diagramTitle: 'Process diagram (DFG)',
    modeFrequency: 'Frequency',
    modeWait: 'Waiting time',
    activitySlider: 'Activities',
    pathSlider: 'Paths',
    showAll: 'Show all',
    sliderNote:
      'The sliders filter all activities and paths by frequency: 0% keeps only the top one, 100% shows everything. Funnel steps stay in funnel order, so the backbone remains readable.',
    visibleCount:
      'Showing {shownActivities}/{totalActivities} activities, {shownEdges}/{totalEdges} paths',
    clickHint: 'Click a node or edge for details.',
    selectedNode: 'Selected node',
    selectedEdge: 'Selected edge',
    medianWait: 'Median wait',
    meanWait: 'Mean wait',
    minWait: 'Min wait',
    maxWait: 'Max wait',
    skippedShare: 'Skipped by',
    skippedTitle: 'Skipped per funnel step',
    skippedCases: 'Cases skipping',
    noDiagram: 'Not enough data to draw the diagram yet.',
    caseTimesTitle: 'Case durations',
    avgCaseTime: 'Avg time / case',
    medianCaseTime: 'Median case time',
    avgCompletedTime: 'Avg completed-case time',
    completedCasesLabel: 'Completed cases',
    noCaseTimes: 'No cases to measure time for yet.',
    repeatsTitle: 'Repeats per activity',
    tracesWithRepeat: 'Cases repeating',
    extraOccurrences: 'Extra occurrences',
    totalOccurrences: 'Total occurrences',
    noRepeats: 'No activity repeats within any case.',
    dottedTitle: 'Dotted chart — events over time',
    dottedRepeat: 'repeat',
    dottedNoData: 'No events to draw yet.',
    dottedCapped: 'Showing only the first 2000 events of each dataset.',
    minCount: 'Min. occurrences',
    sortBy: 'Sort by',
    sortMedian: 'Median wait',
    sortMean: 'Mean wait',
    sortTotal: 'Total wait',
    reworkCases: 'Cases with rework',
    repeatExtras: 'Extra repeats',
    clickCaseHint: 'Click a case to see its detailed timeline and highlight its path on the diagram.',
    caseTimelineTitle: 'Case timeline',
    missingSteps: 'Steps this case never did',
    noCaseEvents: 'No events found for this case.',
    close: 'Close',
    waitSincePrevious: 'Wait since previous step',
    step: 'Step',
    compareTitle: 'Before / after comparison (two datasets)',
    compareDesc: 'Pick two datasets of this website to compare the headline metrics.',
    compareA: 'Dataset A (before)',
    compareB: 'Dataset B (after)',
    compareRun: 'Compare',
    compareNeedTwo:
      'At least 2 datasets of this website are needed to compare. Import another CSV on the Data Management page.',
    compareMetric: 'Metric',
    compareResult: 'Result',
    compareBetter: 'Better',
    compareWorse: 'Worse',
    compareTie: 'Tie',
    compareNoData: 'Not enough data to compare.',
    mConversion: 'Overall conversion',
    mFitness: 'Fitness',
    mAvgCase: 'Avg case time',
    mAvgCompleted: 'Avg completed-case time',
    mSlowest: 'Slowest median wait',
    mVariants: 'Variant count',
    variantsNote: 'Fewer variants means a more standardised process.',
    insightsTitle: 'Conclusion and recommendations',
    verdictGood: 'Good', verdictWatch: 'Needs attention', verdictPoor: 'Poor', verdictNoData: 'Not enough data',
    resourcesTitle: 'Staff workload and handovers', noResourceData: 'No resource column in the data, so staff workload cannot be analysed yet.',
    resource: 'Resource', role: 'Role', workload: 'Workload share', overloaded: 'Overloaded',
    handoversTitle: 'Top handovers', anomaliesTitle: 'Anomalous cases', noAnomalies: 'No standout anomalous cases.',
    darkLinksTitle: 'Confirmed dark patterns on process steps',
    darkLinksNote: 'Observed co-location only; this does not claim the pattern caused drop-off or waiting.',
    noDarkLinks: 'No confirmed dark-pattern findings for this website yet.',
    matchedStep: 'Matched step', overlapBottleneck: 'Overlaps bottleneck', overlapDropOff: 'Overlaps high drop-off step', overlapNone: 'No hot-spot overlap',
    classification: 'Repeat type', classByDesign: 'By design', classWaiting: 'Waiting / follow-up', classRework: 'Rework',
    totalWaitCol: 'Total wait', shareWait: 'Wait share',
    recReduceWait: 'Step 1: inspect why cases wait between these steps. Step 2: automate or add staff at the target step. Step 3: import the next period and compare before/after.',
    recReduceRework: 'Step 1: review cases repeating steps. Step 2: standardise guidance and first-time checks. Step 3: measure rework again.',
    recRebalance: 'Step 1: move part of the work to others. Step 2: assign a backup. Step 3: watch the workload share next period.',
    recAnomalies: 'Step 1: open each anomalous case. Step 2: record wait/repeat causes. Step 3: fix the most repeated cause.',
    recDark: 'Step 1: review the dark-pattern content on the overlapping step. Step 2: fix it or prove it accurate. Step 3: rescan and remeasure that step.',
    mTotalWait: 'Total waiting time', mRework: 'Rework repeats',
    devMissing: 'Missing step', devUnexpected: 'Outside reference process', devRepeated: 'Repeated step', devOutOfOrder: 'Out of order',
    reasonLong: 'Unusually long duration', reasonRepeated: 'Repeated steps', reasonDeviations: 'Many deviations',
    priorityHigh: 'High priority', priorityMedium: 'Medium priority',
  },
}

type Totals = {
  total_events: number
  total_cases: number
  total_traces: number
  total_transitions: number
}

type DfgActivity = {
  activity: string
  events: number
  traces: number
  start_traces: number
  end_traces: number
}

type DfgEdge = { from_activity: string; to_activity: string; count: number }

type Variant = { activities: string[]; trace_count: number; percentage: number | null }

type Bottleneck = {
  from_activity: string
  to_activity: string
  count: number
  median_seconds: number
  mean_seconds: number
  min_seconds: number
  max_seconds: number
  total_seconds: number
  share_of_total_wait: number | null
}

type Deviation = { type: string; activity: string; detail: string }

/** The canonical 5-step checkout funnel, in order. 'Payment Failed'
 *  is a branch off it (Payment Initiated → Payment Failed), not a
 *  funnel step. */
const FUNNEL_STEPS = [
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

const ACTIVITY_VI: Record<string, string> = {
  'Product Viewed': 'Xem sản phẩm',
  'Added to Cart': 'Thêm vào giỏ hàng',
  'Checkout Started': 'Bắt đầu thanh toán',
  'Payment Initiated': 'Khởi tạo thanh toán',
  'Payment Failed': 'Thanh toán thất bại',
  'Order Completed': 'Hoàn tất đơn hàng',
  'Order Confirmed': 'Xác nhận đơn',
  'Order Packed': 'Đóng gói',
  'Order Shipped': 'Đang giao hàng',
  'Order Delivered': 'Giao thành công',
  'Delivery Failed': 'Giao thất bại',
  'Refund Completed': 'Hoàn tiền',
  'Support Requested': 'Yêu cầu hỗ trợ',
}

const ROLE_LABELS: Record<Lang, Record<string, string>> = {
  vi: {
    warehouse: 'Kho', sales: 'Kinh doanh', delivery: 'Giao hàng', support: 'Hỗ trợ',
    operations: 'Vận hành', finance: 'Tài chính', marketing: 'Tiếp thị', admin: 'Quản trị',
    'chăm sóc khách hàng': 'Hỗ trợ',
  },
  en: {
    kho: 'Warehouse', 'kinh doanh': 'Sales', 'giao hàng': 'Delivery', 'hỗ trợ': 'Support',
    'vận hành': 'Operations', 'tài chính': 'Finance', 'tiếp thị': 'Marketing', 'quản trị': 'Admin',
  },
}

const FINDING_TITLE_VI: Record<string, string> = {
  'Scarcity message: only a few items left': 'Thông điệp khan hiếm: chỉ còn vài sản phẩm',
  'Urgency countdown timer': 'Đồng hồ đếm ngược gây gấp gáp',
  'Limited-availability wording': 'Cách diễn đạt số lượng có hạn',
  'A paid add-on is pre-checked': 'Tiện ích trả phí được chọn sẵn',
  'Marketing consent is pre-checked': 'Đồng ý nhận tiếp thị được chọn sẵn',
  'An offer ends today, or only hours are left': 'Ưu đãi kết thúc hôm nay, hoặc chỉ còn vài giờ',
}

type ConformanceCase = {
  case_id: string
  trace_key: string
  activities: string[]
  fitness: number
  conforming: boolean
  deviations: Deviation[]
}

type SkippedStep = { activity: string; cases: number; share: number | null }

type RepeatRow = {
  activity: string
  traces_with_repeat: number
  extra_occurrences: number
  total_occurrences: number
  classification: string
}

type CaseTimeBin = { from_seconds: number; to_seconds: number; count: number }

type CaseTimes = {
  total_cases: number
  completed_cases: number
  avg_seconds: number | null
  median_seconds: number | null
  avg_completed_seconds: number | null
  median_completed_seconds: number | null
  min_seconds: number | null
  max_seconds: number | null
  bins: CaseTimeBin[]
}

type CompareMetric = {
  key: string
  a_value: number | null
  b_value: number | null
  delta: number | null
  better: string | null
  higher_is_better: boolean
  a_label: string | null
  b_label: string | null
}

type CompareSide = {
  dataset_id: string
  dataset_name: string | null
  totals: Totals
  overall_fitness: number | null
  overall_conversion: number | null
  avg_case_seconds: number | null
  avg_completed_seconds: number | null
  slowest_transition: Bottleneck | null
  variant_count: number
  dfg: { activities: DfgDiagramActivity[]; edges: DfgDiagramEdge[] }
  variants: Variant[]
  bottlenecks: { transitions: Bottleneck[]; slowest_transition: Bottleneck | null }
  conformance: { skipped_steps: SkippedStep[]; repeat_summary: RepeatRow[] }
  case_times: CaseTimes
}

/** Fetch every event of the given datasets (paginated, capped at
 *  2000 per dataset), optionally filtered to one case. Used by the
 *  dotted chart and the case drill-down timeline. */
const EVENTS_CAP_PER_DATASET = 2000

async function fetchAllEvents(
  orgId: string,
  datasetIds: string[],
  caseId?: string,
): Promise<{ events: EventRow[]; capped: boolean }> {
  let capped = false
  const perDataset = await Promise.all(
    datasetIds.map(async (datasetId) => {
      const out: EventRow[] = []
      let page = 1
      for (;;) {
        const res = await dataApi.listEvents(orgId, datasetId, {
          page: String(page),
          page_size: '100',
          ...(caseId ? { case_id: caseId } : {}),
        })
        out.push(...(res.items ?? []))
        const total = res.total ?? 0
        if (out.length >= total || (res.items ?? []).length === 0) break
        page += 1
        if (page > EVENTS_CAP_PER_DATASET / 100) {
          capped = true
          break
        }
      }
      return out
    }),
  )
  return { events: perDataset.flat(), capped }
}

/** Build the DFG diagram's wait + skip maps for a mining section
 *  (main page or one side of a comparison). */
function diagramMaps(
  transitions: Bottleneck[],
  skippedSteps: SkippedStep[],
): { waitByEdge: Record<string, DfgWaitStats>; skippedShareByActivity: Record<string, number> } {
  const waitByEdge: Record<string, DfgWaitStats> = {}
  for (const tr of transitions) {
    // One shared key — see edgeKey in @/lib/dfg. Batch #8
    // (2026-12-06): this used to build "${from} -> ${to}" while
    // the diagram looked keys up as "${from}→${to}", so every
    // wait lookup missed and wait mode showed "—" on every edge.
    waitByEdge[edgeKey(tr.from_activity, tr.to_activity)] = {
      count: tr.count,
      median_seconds: tr.median_seconds,
      mean_seconds: tr.mean_seconds,
      min_seconds: tr.min_seconds,
      max_seconds: tr.max_seconds,
    }
  }
  const skippedShareByActivity: Record<string, number> = {}
  for (const s of skippedSteps) {
    if (s.share !== null) skippedShareByActivity[s.activity] = s.share
  }
  return { waitByEdge, skippedShareByActivity }
}

/** Parse one side of the compare response into the same shapes the
 *  main page uses, so the diagrams and tables can be reused. */
function parseCompareSide(raw: unknown): CompareSide | null {
  const rec = asRecord(raw)
  if (Object.keys(rec).length === 0) return null
  const dfg = asRecord(rec.dfg)
  const bn = asRecord(rec.bottlenecks)
  const conf = asRecord(rec.conformance)
  const ct = asRecord(rec.case_times)
  const slowest = asRecord(bn.slowest_transition)
  const parseTransition = (x: Record<string, unknown>): Bottleneck => ({
    from_activity: str(x.from_activity),
    to_activity: str(x.to_activity),
    count: num(x.count),
    median_seconds: num(x.median_seconds),
    mean_seconds: num(x.mean_seconds),
    min_seconds: num(x.min_seconds),
    max_seconds: num(x.max_seconds),
    total_seconds: num(x.total_seconds),
    share_of_total_wait: numOrNull(x.share_of_total_wait),
  })
  return {
    dataset_id: str(rec.dataset_id),
    dataset_name: typeof rec.dataset_name === 'string' ? (rec.dataset_name as string) : null,
    totals: totalsOf(raw) ?? {
      total_events: 0,
      total_cases: 0,
      total_traces: 0,
      total_transitions: 0,
    },
    overall_fitness: numOrNull(rec.overall_fitness),
    overall_conversion: numOrNull(rec.overall_conversion),
    avg_case_seconds: numOrNull(rec.avg_case_seconds),
    avg_completed_seconds: numOrNull(rec.avg_completed_seconds),
    slowest_transition: Object.keys(slowest).length > 0 ? parseTransition(slowest) : null,
    variant_count: num(rec.variant_count),
    dfg: {
      activities: Array.isArray(dfg.activities)
        ? (dfg.activities as Record<string, unknown>[]).map((a) => ({
            activity: str(a.activity),
            events: num(a.events),
            traces: num(a.traces),
            start_traces: num(a.start_traces),
            end_traces: num(a.end_traces),
          }))
        : [],
      edges: Array.isArray(dfg.edges)
        ? (dfg.edges as Record<string, unknown>[]).map((e) => ({
            from_activity: str(e.from_activity),
            to_activity: str(e.to_activity),
            count: num(e.count),
          }))
        : [],
    },
    variants: Array.isArray(rec.variants)
      ? ((rec.variants as unknown[]) as Record<string, unknown>[]).map((v) => ({
          activities: Array.isArray(v.activities) ? (v.activities as string[]) : [],
          trace_count: num(v.trace_count),
          percentage: numOrNull(v.percentage),
        }))
      : [],
    bottlenecks: {
      transitions: Array.isArray(bn.transitions)
        ? (bn.transitions as Record<string, unknown>[]).map(parseTransition)
        : [],
      slowest_transition: Object.keys(slowest).length > 0 ? parseTransition(slowest) : null,
    },
    conformance: {
      skipped_steps: Array.isArray(conf.skipped_steps)
        ? (conf.skipped_steps as Record<string, unknown>[]).map((s) => ({
            activity: str(s.activity),
            cases: num(s.cases),
            share: numOrNull(s.share),
          }))
        : [],
      repeat_summary: Array.isArray(conf.repeat_summary)
        ? (conf.repeat_summary as Record<string, unknown>[]).map((r) => ({
            activity: str(r.activity),
            traces_with_repeat: num(r.traces_with_repeat),
            extra_occurrences: num(r.extra_occurrences),
            total_occurrences: num(r.total_occurrences),
            classification: str(r.classification, 'rework'),
          }))
        : [],
    },
    case_times: {
      total_cases: num(ct.total_cases),
      completed_cases: num(ct.completed_cases),
      avg_seconds: numOrNull(ct.avg_seconds),
      median_seconds: numOrNull(ct.median_seconds),
      avg_completed_seconds: numOrNull(ct.avg_completed_seconds),
      median_completed_seconds: numOrNull(ct.median_completed_seconds),
      min_seconds: numOrNull(ct.min_seconds),
      max_seconds: numOrNull(ct.max_seconds),
      bins: Array.isArray(ct.bins)
        ? ((ct.bins as unknown[]) as Record<string, unknown>[]).map((b) => ({
            from_seconds: num(b.from_seconds),
            to_seconds: num(b.to_seconds),
            count: num(b.count),
          }))
        : [],
    },
  }
}

function asRecord(v: unknown): Record<string, unknown> {
  return typeof v === 'object' && v !== null ? (v as Record<string, unknown>) : {}
}

function num(v: unknown, fallback = 0): number {
  return typeof v === 'number' && Number.isFinite(v) ? v : fallback
}

function numOrNull(v: unknown): number | null {
  return typeof v === 'number' && Number.isFinite(v) ? v : null
}

function str(v: unknown, fallback = '—'): string {
  return typeof v === 'string' ? v : fallback
}

function totalsOf(raw: unknown): Totals | null {
  const t = asRecord(asRecord(raw).totals)
  if (Object.keys(t).length === 0) return null
  return {
    total_events: num(t.total_events),
    total_cases: num(t.total_cases),
    total_traces: num(t.total_traces),
    total_transitions: num(t.total_transitions),
  }
}

export function ProcessMiningPage() {
  const { t, lang } = useLang()
  const s = STRINGS[lang]
  const act = (activity: string) => (lang === 'vi' ? (ACTIVITY_VI[activity] ?? activity) : activity)
  const fmtDuration = (seconds: number | null) => fmtDurationLang(seconds, lang)
  const roleLabel = (role: string) => ROLE_LABELS[lang][role.trim().toLowerCase()] ?? role
  const findingTitle = (title: string) =>
    lang === 'vi' ? (FINDING_TITLE_VI[title] ?? title) : title
  const fmtFitness = (v: number) => `${(v * 100).toFixed(1)}%`
  const { org, orgsLoading } = useOrg()
  // Batch 26.45: every existing mining analysis is available on
  // every plan; the plan's premium switch only gates the NEW
  // premium features in the Premium tab (see ProcessMiningPremium).
  // The tab itself sparkles to draw the eye and shows a lock while
  // premium is not activated.
  const timeZone = useOrgTimezone()
  const { data: websites } = useWebsites()

  const [selected, setSelected] = useState<string | null>(null)
  const websiteId = selected ?? websites?.[0]?.id ?? null
  const [datasetId, setDatasetId] = useState<string>('')
  const [tab, setTab] = useState<'overview' | 'diagram' | 'bottlenecks' | 'people' | 'conformance' | 'compare' | 'premium'>('overview')

  // Bottleneck filters (F) — client-side only; the backend already
  // returns count + median/mean for every transition.
  const [bnMinCount, setBnMinCount] = useState(1)
  const [bnSort, setBnSort] = useState<'median' | 'mean' | 'total'>('total')

  // Case drill-down (B): the case whose timeline is open. Its path
  // is highlighted on the DFG diagram.
  const [drillCase, setDrillCase] = useState<ConformanceCase | null>(null)

  // Before/after comparison (C): the pair is only fetched after the
  // user picks both datasets and clicks Compare.
  const [compareA, setCompareA] = useState<string>('')
  const [compareB, setCompareB] = useState<string>('')
  const [comparePair, setComparePair] = useState<{ a: string; b: string } | null>(null)

  const params = useMemo(() => {
    const p: Record<string, string> = {}
    if (datasetId) p.dataset_id = datasetId
    return p
  }, [datasetId])

  const dfgQ = useQuery({
    queryKey: ['pm-dfg', org?.id, websiteId, params],
    queryFn: () => processMiningApi.dfg(org!.id, websiteId!, params),
    enabled: !!org && !!websiteId,
  })
  const variantsQ = useQuery({
    queryKey: ['pm-variants', org?.id, websiteId, params],
    queryFn: () => processMiningApi.variants(org!.id, websiteId!, params),
    enabled: !!org && !!websiteId,
  })
  const bottlenecksQ = useQuery({
    queryKey: ['pm-bottlenecks', org?.id, websiteId, params],
    queryFn: () => processMiningApi.bottlenecks(org!.id, websiteId!, params),
    enabled: !!org && !!websiteId,
  })
  const conformanceQ = useQuery({
    queryKey: ['pm-conformance', org?.id, websiteId, params],
    queryFn: () => processMiningApi.conformance(org!.id, websiteId!, params),
    enabled: !!org && !!websiteId,
  })
  const insightsQ = useQuery({
    queryKey: ['pm-insights', org?.id, websiteId, params],
    queryFn: () => processMiningApi.insights(org!.id, websiteId!, params),
    enabled: !!org && !!websiteId,
  })
  const caseTimesQ = useQuery({
    queryKey: ['pm-case-times', org?.id, websiteId, params],
    queryFn: () => processMiningApi.caseTimes(org!.id, websiteId!, params),
    enabled: !!org && !!websiteId,
  })

  const entitlementsQ = useQuery({
    queryKey: ['billing-entitlements', org?.id],
    queryFn: () => billingApi.entitlements(org!.id),
    enabled: !!org,
  })
  const premiumEnabled =
    entitlementsQ.data?.process_mining_premium_enabled ?? false

  const { data: datasetsData } = useQuery({
    queryKey: ['datasets', org?.id],
    queryFn: () => dataApi.listDatasets(org!.id),
    enabled: !!org,
  })

  // Dataset ids in the current scope: the selected dataset, or all
  // of the website's datasets. Used by the dotted chart (E) and the
  // case drill-down (B), which read raw events.
  const dottedScopeIds = useMemo(() => {
    if (!org || !websiteId) return []
    if (datasetId) return [datasetId]
    return (datasetsData?.items ?? [])
      .filter((d) => d.website_id === websiteId)
      .map((d) => d.id)
  }, [org, websiteId, datasetId, datasetsData])
  const dottedEnabled =
    !!org && !!websiteId && (totalsOf(dfgQ.data)?.total_events ?? 0) > 0
  const dottedQ = useQuery({
    queryKey: ['pm-dotted-events', org?.id, websiteId, dottedScopeIds],
    queryFn: () => fetchAllEvents(org!.id, dottedScopeIds),
    enabled: dottedEnabled,
  })
  const drillQ = useQuery({
    queryKey: ['pm-case-events', org?.id, websiteId, drillCase?.case_id, dottedScopeIds],
    queryFn: () => fetchAllEvents(org!.id, dottedScopeIds, drillCase!.case_id),
    enabled: !!org && !!websiteId && drillCase !== null && dottedScopeIds.length > 0,
  })
  const compareQ = useQuery({
    queryKey: ['pm-compare', org?.id, websiteId, comparePair],
    queryFn: () =>
      processMiningApi.compare(org!.id, websiteId!, comparePair!.a, comparePair!.b),
    enabled: !!org && !!websiteId && comparePair !== null,
  })

  const loading = orgsLoading || dfgQ.isLoading || variantsQ.isLoading || bottlenecksQ.isLoading || conformanceQ.isLoading || caseTimesQ.isLoading
  const firstError = dfgQ.error ?? variantsQ.error ?? bottlenecksQ.error ?? conformanceQ.error ?? caseTimesQ.error
  const refetchAll = () => {
    void dfgQ.refetch()
    void variantsQ.refetch()
    void bottlenecksQ.refetch()
    void conformanceQ.refetch()
    void caseTimesQ.refetch()
    void insightsQ.refetch()
  }

  if (loading) return <LoadingState />
  if (!org) {
    return (
      <>
        <PageHeader title={s.title} />
        <EmptyState message={t.noOrganization} />
      </>
    )
  }
  if (firstError) {
    return (
      <ErrorState
        message={firstError instanceof Error ? firstError.message : t.error}
        onRetry={refetchAll}
      />
    )
  }

  const totals = totalsOf(dfgQ.data) ?? totalsOf(variantsQ.data) ?? totalsOf(bottlenecksQ.data) ?? totalsOf(conformanceQ.data)
  const hasData = (totals?.total_events ?? 0) > 0
  const websiteDatasets = (datasetsData?.items ?? []).filter((d) => d.website_id === websiteId)

  const dfg = asRecord(asRecord(dfgQ.data).dfg)
  const activities: DfgActivity[] = Array.isArray(dfg.activities)
    ? (dfg.activities as Record<string, unknown>[]).map((a) => ({
        activity: str(a.activity),
        events: num(a.events),
        traces: num(a.traces),
        start_traces: num(a.start_traces),
        end_traces: num(a.end_traces),
      }))
    : []
  const edges: DfgEdge[] = Array.isArray(dfg.edges)
    ? (dfg.edges as Record<string, unknown>[]).map((e) => ({
        from_activity: str(e.from_activity),
        to_activity: str(e.to_activity),
        count: num(e.count),
      }))
    : []
  const startActivities: { activity: string; traces: number }[] = Array.isArray(dfg.start_activities)
    ? (dfg.start_activities as Record<string, unknown>[]).map((a) => ({
        activity: str(a.activity),
        traces: num(a.traces),
      }))
    : []
  const endActivities: { activity: string; traces: number }[] = Array.isArray(dfg.end_activities)
    ? (dfg.end_activities as Record<string, unknown>[]).map((a) => ({
        activity: str(a.activity),
        traces: num(a.traces),
      }))
    : []

  const variants: Variant[] = Array.isArray(asRecord(variantsQ.data).variants)
    ? ((asRecord(variantsQ.data).variants as unknown[]) as Record<string, unknown>[]).map((v) => ({
        activities: Array.isArray(v.activities) ? (v.activities as string[]) : [],
        trace_count: num(v.trace_count),
        percentage: numOrNull(v.percentage),
      }))
    : []

  const bn = asRecord(asRecord(bottlenecksQ.data).bottlenecks)
  const transitions: Bottleneck[] = Array.isArray(bn.transitions)
    ? (bn.transitions as Record<string, unknown>[]).map((b) => ({
        from_activity: str(b.from_activity),
        to_activity: str(b.to_activity),
        count: num(b.count),
        median_seconds: num(b.median_seconds),
        mean_seconds: num(b.mean_seconds),
        min_seconds: num(b.min_seconds),
        max_seconds: num(b.max_seconds),
        total_seconds: num(b.total_seconds),
        share_of_total_wait: numOrNull(b.share_of_total_wait),
      }))
    : []
  const slowest = asRecord(bn.slowest_transition)
  const slowestTransition: Bottleneck | null =
    Object.keys(slowest).length > 0
      ? {
          from_activity: str(slowest.from_activity),
          to_activity: str(slowest.to_activity),
          count: num(slowest.count),
          median_seconds: num(slowest.median_seconds),
          mean_seconds: num(slowest.mean_seconds),
          min_seconds: num(slowest.min_seconds),
          max_seconds: num(slowest.max_seconds),
          total_seconds: num(slowest.total_seconds),
          share_of_total_wait: numOrNull(slowest.share_of_total_wait),
        }
      : null

  const conf = asRecord(asRecord(conformanceQ.data).conformance)
  const overallFitness = numOrNull(conf.overall_fitness)
  const refModel = asRecord(conf.reference_model)
  const confCases: ConformanceCase[] = Array.isArray(conf.cases)
    ? (conf.cases as Record<string, unknown>[]).map((c) => ({
        case_id: str(c.case_id),
        trace_key: str(c.trace_key, ''),
        activities: Array.isArray(c.activities) ? (c.activities as string[]) : [],
        fitness: num(c.fitness),
        conforming: c.conforming === true,
        deviations: Array.isArray(c.deviations)
          ? (c.deviations as Record<string, unknown>[]).map((d) => ({
              type: str(d.type),
              activity: str(d.activity),
              detail: str(d.detail, ''),
            }))
          : [],
      }))
    : []
  const skippedSteps: SkippedStep[] = Array.isArray(conf.skipped_steps)
    ? (conf.skipped_steps as Record<string, unknown>[]).map((s) => ({
        activity: str(s.activity),
        cases: num(s.cases),
        share: numOrNull(s.share),
      }))
    : []
  const repeatSummary: RepeatRow[] = Array.isArray(conf.repeat_summary)
    ? (conf.repeat_summary as Record<string, unknown>[]).map((r) => ({
        activity: str(r.activity),
        traces_with_repeat: num(r.traces_with_repeat),
        extra_occurrences: num(r.extra_occurrences),
        total_occurrences: num(r.total_occurrences),
        classification: str(r.classification, 'rework'),
      }))
    : []
  const caseTimesRaw = asRecord(caseTimesQ.data).case_times
  const caseTimes: CaseTimes | null = caseTimesRaw
    ? {
        total_cases: num(asRecord(caseTimesRaw).total_cases),
        completed_cases: num(asRecord(caseTimesRaw).completed_cases),
        avg_seconds: numOrNull(asRecord(caseTimesRaw).avg_seconds),
        median_seconds: numOrNull(asRecord(caseTimesRaw).median_seconds),
        avg_completed_seconds: numOrNull(asRecord(caseTimesRaw).avg_completed_seconds),
        median_completed_seconds: numOrNull(asRecord(caseTimesRaw).median_completed_seconds),
        min_seconds: numOrNull(asRecord(caseTimesRaw).min_seconds),
        max_seconds: numOrNull(asRecord(caseTimesRaw).max_seconds),
        bins: Array.isArray(asRecord(caseTimesRaw).bins)
          ? ((asRecord(caseTimesRaw).bins as unknown[]) as Record<string, unknown>[]).map((b) => ({
              from_seconds: num(b.from_seconds),
              to_seconds: num(b.to_seconds),
              count: num(b.count),
            }))
          : [],
      }
    : null

  // DFG diagram inputs (A+D): wait stats per edge + skip share per
  // funnel step, derived from the mining data already fetched.
  // Plain computation (not a hook): the parsed data it reads is only
  // available after the early returns above.
  const { waitByEdge, skippedShareByActivity } = diagramMaps(
    transitions.map((tr) => ({ ...tr, from_activity: act(tr.from_activity), to_activity: act(tr.to_activity) })),
    skippedSteps.map((row) => ({ ...row, activity: act(row.activity) })),
  )
  const displayActivities = activities.map((a) => ({ ...a, activity: act(a.activity) }))
  const displayEdges = edges.map((e) => ({ ...e, from_activity: act(e.from_activity), to_activity: act(e.to_activity) }))

  // Bottleneck filters (F): keep only pairs occurring often enough,
  // sorted by the chosen wait metric.
  const filteredTransitions = (() => {
    const list = transitions.filter((tr) => tr.count >= bnMinCount)
    const totalOf = (tr: Bottleneck) => tr.mean_seconds * tr.count
    return [...list].sort((a, b) => {
      if (bnSort === 'mean') return b.mean_seconds - a.mean_seconds
      if (bnSort === 'total') return totalOf(b) - totalOf(a)
      return b.median_seconds - a.median_seconds
    })
  })()

  // KPI chips (F): cases with rework + extra repeat occurrences.
  const reworkCases = confCases.filter((c) =>
    c.deviations.some((d) => d.type === 'repeated_activity'),
  ).length
  const repeatExtras = repeatSummary.reduce((s, r) => s + r.extra_occurrences, 0)

  // Dotted chart (E) data.
  const dottedEvents: DottedEvent[] = (dottedQ.data?.events ?? []).map((e) => ({
    case_id: e.case_id,
    activity: e.activity,
    timestamp: e.timestamp,
  }))
  const dottedCapped = dottedQ.data?.capped ?? false

  // Case drill-down (B) events for the selected case.
  const drillEvents: EventRow[] = drillQ.data?.events ?? []

  // Before/after comparison (C).
  const compareData = asRecord(compareQ.data)
  const compareSideA = parseCompareSide(compareData.dataset_a)
  const compareSideB = parseCompareSide(compareData.dataset_b)
  const compareMetrics: CompareMetric[] = Array.isArray(compareData.metrics)
    ? (compareData.metrics as Record<string, unknown>[]).map((m) => ({
        key: str(m.key),
        a_value: numOrNull(m.a_value),
        b_value: numOrNull(m.b_value),
        delta: numOrNull(m.delta),
        better: typeof m.better === 'string' ? (m.better as string) : null,
        higher_is_better: m.higher_is_better === true,
        a_label: typeof m.a_label === 'string' ? (m.a_label as string) : null,
        b_label: typeof m.b_label === 'string' ? (m.b_label as string) : null,
      }))
    : []
  const compareLabels: Record<string, string> = {
    overall_conversion: s.mConversion,
    overall_fitness: s.mFitness,
    avg_case_seconds: s.mAvgCase,
    avg_completed_seconds: s.mAvgCompleted,
    slowest_median_seconds: s.mSlowest,
    variant_count: s.mVariants,
    total_wait_seconds: s.mTotalWait,
    rework_repeats: s.mRework,
  }

  const insights = asRecord(asRecord(insightsQ.data).insights)
  const verdict = str(insights.verdict, 'no_data')
  const recommendations = (Array.isArray(insights.recommendations)
    ? (insights.recommendations as Record<string, unknown>[])
    : []
  ).map((r) => ({
    code: str(r.code, ''),
    priority: str(r.priority, ''),
    params: asRecord(r.params),
  }))
  const recText: Record<string, string> = {
    reduce_biggest_wait: s.recReduceWait,
    reduce_rework: s.recReduceRework,
    rebalance_workload: s.recRebalance,
    review_anomalous_cases: s.recAnomalies,
    review_dark_pattern_overlap: s.recDark,
  }
  const resourcesRec = asRecord(insights.resources)
  const resourceRows = (Array.isArray(resourcesRec.resources)
    ? (resourcesRec.resources as Record<string, unknown>[])
    : []
  ).map((r) => ({
    resource: str(r.resource),
    roles: Array.isArray(r.roles) ? (r.roles as string[]) : [],
    events: num(r.events),
    cases: num(r.cases),
    workload_share: num(r.workload_share),
    top_activity: str(r.top_activity),
    overloaded: r.overloaded === true,
  }))
  const handoverRows = (Array.isArray(resourcesRec.handovers)
    ? (resourcesRec.handovers as Record<string, unknown>[])
    : []
  ).map((h) => ({
    from_resource: str(h.from_resource),
    to_resource: str(h.to_resource),
    count: num(h.count),
    cases: num(h.cases),
  }))
  const anomalyRows = (Array.isArray(insights.anomalies)
    ? (insights.anomalies as Record<string, unknown>[])
    : []
  ).map((a) => ({
    case_id: str(a.case_id),
    duration_seconds: num(a.duration_seconds),
    event_count: num(a.event_count),
    deviation_count: num(a.deviation_count),
    reasons: Array.isArray(a.reasons) ? (a.reasons as string[]) : [],
  }))
  const darkLinks = (Array.isArray(insights.dark_pattern_links)
    ? (insights.dark_pattern_links as Record<string, unknown>[])
    : []
  ).map((l) => ({
    finding_id: str(l.finding_id),
    title: str(l.title),
    page_url: str(l.page_url),
    matched_step: typeof l.matched_step === 'string' ? l.matched_step : null,
    overlap: typeof l.overlap === 'string' ? l.overlap : null,
  }))
  const reasonText: Record<string, string> = {
    long_duration: s.reasonLong,
    repeated_steps: s.reasonRepeated,
    many_deviations: s.reasonDeviations,
  }
  const deviationText: Record<string, string> = {
    missing_step: s.devMissing,
    unexpected_activity: s.devUnexpected,
    repeated_activity: s.devRepeated,
    out_of_order: s.devOutOfOrder,
  }
  const classText: Record<string, string> = {
    by_design: s.classByDesign,
    waiting_follow_up: s.classWaiting,
    rework: s.classRework,
  }

  // Shared labels for every DfgDiagram on this page.
  const dfgLabels = {
    title: s.diagramTitle,
    modeFrequency: s.modeFrequency,
    modeWait: s.modeWait,
    activitySlider: s.activitySlider,
    pathSlider: s.pathSlider,
    showAll: s.showAll,
    sliderNote: s.sliderNote,
    visibleCount: s.visibleCount,
    clickHint: s.clickHint,
    selectedNode: s.selectedNode,
    selectedEdge: s.selectedEdge,
    count: s.count,
    traces: s.traces,
    events: s.events,
    startTraces: s.startTraces,
    endTraces: s.endTraces,
    medianWait: s.medianWait,
    meanWait: s.meanWait,
    minWait: s.minWait,
    maxWait: s.maxWait,
    skippedShare: s.skippedShare,
    noDiagram: s.noDiagram,
    diagramTitle: s.dfgTitle,
    duration: fmtDuration,
  }

  // Compare metric formatting: conversion is a fraction (show %),
  // fitness is 0–1 (4 decimals), times are seconds, variant count is
  // an integer. Deltas use the same unit, with a sign.
  const fmtMetricValue = (m: CompareMetric, v: number | null): string => {
    if (v === null) return '—'
    if (m.key === 'overall_conversion') return `${(v * 100).toFixed(1)}%`
    if (m.key === 'overall_fitness') return fmtFitness(v)
    if (m.key === 'avg_case_seconds' || m.key === 'avg_completed_seconds' || m.key === 'slowest_median_seconds' || m.key === 'total_wait_seconds')
      return fmtDuration(v)
    if (m.key === 'variant_count' || m.key === 'rework_repeats') return String(Math.round(v))
    return String(v)
  }
  const fmtMetricDelta = (m: CompareMetric): string => {
    if (m.delta === null) return ''
    const sign = m.delta > 0 ? '+' : ''
    if (m.key === 'overall_conversion') return `Δ ${sign}${(m.delta * 100).toFixed(1)}%`
    if (m.key === 'overall_fitness') return `Δ ${sign}${(m.delta * 100).toFixed(1)}%`
    if (m.key === 'avg_case_seconds' || m.key === 'avg_completed_seconds' || m.key === 'slowest_median_seconds' || m.key === 'total_wait_seconds')
      return `Δ ${sign}${fmtDuration(Math.abs(m.delta))}`
    if (m.key === 'variant_count' || m.key === 'rework_repeats') return `Δ ${sign}${Math.round(m.delta)}`
    return `Δ ${sign}${m.delta}`
  }

  const computedAt =
    (typeof asRecord(dfgQ.data).computed_at === 'string'
      ? (asRecord(dfgQ.data).computed_at as string)
      : undefined) ?? undefined

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <div className="mb-6 flex flex-wrap items-center gap-4">
        <div className="flex items-center gap-2">
          <span className="text-sm font-medium">{s.pickWebsite}:</span>
          <WebsitePicker value={selected} onChange={(id) => { setSelected(id); setDatasetId('') }} />
        </div>
        <div className="flex items-center gap-2">
          <Label>{s.dataset}:</Label>
          <Select value={datasetId || 'all'} onValueChange={(v) => setDatasetId(v === 'all' ? '' : v)}>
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
      ) : (
        <>
          <div className="mb-6 flex gap-1 overflow-x-auto border-b" role="tablist" aria-label={s.title}>
            {([
              ['overview', s.tabOverview],
              ['diagram', s.tabDiagram],
              ['bottlenecks', s.tabBottlenecks],
              ['people', s.tabPeople],
              ['conformance', s.tabConformance],
              ['compare', s.tabCompare],
              ['premium', s.tabPremium],
            ] as const).map(([key, label]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={tab === key}
                aria-label={
                  key === 'premium' && !premiumEnabled
                    ? s.tabPremiumLocked
                    : undefined
                }
                onClick={() => setTab(key)}
                className={`whitespace-nowrap rounded-t-md border border-b-0 px-4 py-2 text-sm font-medium transition-colors ${
                  key === 'premium'
                    ? 'tc-premium-tab'
                    : ''
                } ${
                  tab === key
                    ? 'bg-card text-foreground shadow-[inset_0_-2px_0_var(--teal)]'
                    : 'border-transparent text-muted-foreground hover:text-foreground'
                }`}
              >
                {key === 'premium' ? (
                  <span className="inline-flex items-center gap-1.5">
                    <Sparkles
                      className="tc-premium-sparkle h-4 w-4"
                      aria-hidden
                    />
                    {label}
                    {!premiumEnabled ? (
                      <Lock className="h-3.5 w-3.5" aria-hidden />
                    ) : null}
                  </span>
                ) : (
                  label
                )}
              </button>
            ))}
          </div>
          {tab === 'premium' ? (
            <ProcessMiningPremium
              key={websiteId}
              orgId={org.id}
              websiteId={websiteId}
              transitions={transitions}
              activities={activities.map((a) => a.activity)}
              act={act}
              findingTitle={findingTitle}
              timeZone={timeZone}
            />
          ) : !hasData ? (
            <EmptyState message={s.noData} />
          ) : (
          <>
          {tab === 'overview' && (
          <>
          <div className="mb-6 grid gap-4 md:grid-cols-4">
            <StatCard label={s.totalEvents} value={String(totals?.total_events ?? 0)} />
            <StatCard label={s.totalCases} value={String(totals?.total_cases ?? 0)} />
            <StatCard label={s.totalTraces} value={String(totals?.total_traces ?? 0)} />
            <StatCard label={s.totalTransitions} value={String(totals?.total_transitions ?? 0)} />
          </div>
          {computedAt ? (
            <p className="mb-6 text-xs text-muted-foreground">
              {s.computedAt}: {fmtDate(computedAt, timeZone)}
            </p>
          ) : null}


          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.insightsTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <Badge variant={verdict === 'good' ? 'success' : verdict === 'poor' ? 'destructive' : 'outline'}>
                {verdict === 'good' ? s.verdictGood : verdict === 'poor' ? s.verdictPoor : verdict === 'watch' ? s.verdictWatch : s.verdictNoData}
              </Badge>
              {recommendations.length > 0 ? (
                <ol className="list-decimal space-y-2 pl-5 text-sm">
                  {recommendations.map((r, i) => (
                    <li key={i}>
                      <span className="font-medium">
                        {r.priority === 'high' ? s.priorityHigh : s.priorityMedium}
                        {typeof r.params.from_activity === 'string'
                          ? `: ${act(r.params.from_activity)} → ${act(String(r.params.to_activity ?? ''))}`
                          : typeof r.params.resource === 'string'
                            ? `: ${r.params.resource}`
                            : typeof r.params.step === 'string'
                              ? `: ${act(r.params.step)}`
                              : ''}
                      </span>{' '}
                      {recText[r.code] ?? r.code}
                    </li>
                  ))}
                </ol>
              ) : null}
              <div>
                <h3 className="mb-2 font-medium">{s.darkLinksTitle}</h3>
                <p className="mb-2 text-xs text-muted-foreground">{s.darkLinksNote}</p>
                {darkLinks.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{s.noDarkLinks}</p>
                ) : (
                  <ul className="space-y-1 text-sm">
                    {darkLinks.map((l) => (
                      <li key={l.finding_id}>
                        {findingTitle(l.title)} — {s.matchedStep}: {l.matched_step ? act(l.matched_step) : '—'} ·{' '}
                        {l.overlap === 'bottleneck' ? s.overlapBottleneck : l.overlap === 'drop_off' ? s.overlapDropOff : s.overlapNone}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </CardContent>
          </Card>
          </>
          )}
          {tab === 'people' && (
          <Card className="mb-6">
            <CardHeader><CardTitle>{s.resourcesTitle}</CardTitle></CardHeader>
            <CardContent className="space-y-4">
              <div>
                {resourceRows.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{s.noResourceData}</p>
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader><TableRow>
                        <TableHead>{s.resource}</TableHead><TableHead>{s.role}</TableHead>
                        <TableHead>{s.events}</TableHead><TableHead>{s.workload}</TableHead>
                        <TableHead>{s.activity}</TableHead><TableHead>{s.overloaded}</TableHead>
                      </TableRow></TableHeader>
                      <TableBody>
                        {resourceRows.map((r) => (
                          <TableRow key={r.resource}>
                            <TableCell className="font-medium">{r.resource}</TableCell>
                            <TableCell>{r.roles.map(roleLabel).join(', ') || '—'}</TableCell>
                            <TableCell>{r.events}</TableCell>
                            <TableCell>{(r.workload_share * 100).toFixed(1)}%</TableCell>
                            <TableCell>{act(r.top_activity)}</TableCell>
                            <TableCell>{r.overloaded ? <Badge variant="destructive">{s.overloaded}</Badge> : '—'}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                    {handoverRows.length > 0 ? (
                      <p className="mt-2 text-sm text-muted-foreground">
                        {s.handoversTitle}: {handoverRows.slice(0, 5).map((h) => `${h.from_resource} → ${h.to_resource} (${h.count})`).join(' · ')}
                      </p>
                    ) : null}
                  </div>
                )}
              </div>
            </CardContent>
          </Card>
          )}
          {tab === 'conformance' && (
          <Card className="mb-6">
            <CardHeader><CardTitle>{s.anomaliesTitle}</CardTitle></CardHeader>
            <CardContent>
              <div>
                {anomalyRows.length === 0 ? (
                  <p className="text-sm text-muted-foreground">{s.noAnomalies}</p>
                ) : (
                  <ul className="space-y-1 text-sm">
                    {anomalyRows.map((a) => (
                      <li key={a.case_id}>
                        <span className="font-mono text-xs">{a.case_id}</span> · {fmtDuration(a.duration_seconds)} ·{' '}
                        {a.reasons.map((r) => reasonText[r] ?? r).join(', ')}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </CardContent>
          </Card>
          )}
          {tab === 'diagram' && (
          <>
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.dfgTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-6">
              <div>
                <DfgDiagram
                  activities={displayActivities}
                  edges={displayEdges}
                  funnelSteps={FUNNEL_STEPS.map(act)}
                  waitByEdge={waitByEdge}
                  skippedShareByActivity={skippedShareByActivity}
                  highlightPath={drillCase?.activities.map(act) ?? null}
                  labels={dfgLabels}
                />
              </div>
              <div>
                <h3 className="mb-2 font-medium">{s.skippedTitle}</h3>
                {skippedSteps.length === 0 ? (
                  <EmptyState message={s.noData} />
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{s.activity}</TableHead>
                          <TableHead>{s.skippedCases}</TableHead>
                          <TableHead>{s.skippedShare}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {skippedSteps.map((row) => (
                          <TableRow key={row.activity}>
                            <TableCell className="font-medium">{act(row.activity)}</TableCell>
                            <TableCell>{row.cases}</TableCell>
                            <TableCell>
                              {row.share === null ? '—' : `${(row.share * 100).toFixed(1)}%`}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>
              <div>
                <h3 className="mb-2 font-medium">{s.nodesTitle}</h3>
                {activities.length === 0 ? (
                  <EmptyState message={s.noData} />
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{s.activity}</TableHead>
                          <TableHead>{s.events}</TableHead>
                          <TableHead>{s.traces}</TableHead>
                          <TableHead>{s.startTraces}</TableHead>
                          <TableHead>{s.endTraces}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {activities.map((a) => (
                          <TableRow key={a.activity}>
                            <TableCell className="font-medium">{act(a.activity)}</TableCell>
                            <TableCell>{a.events}</TableCell>
                            <TableCell>{a.traces}</TableCell>
                            <TableCell>{a.start_traces}</TableCell>
                            <TableCell>{a.end_traces}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>
              <div>
                <h3 className="mb-2 font-medium">
                  {s.edgesTitle} ({edges.length})
                </h3>
                {edges.length === 0 ? (
                  <EmptyState message={s.noData} />
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{s.from}</TableHead>
                          <TableHead>{s.to}</TableHead>
                          <TableHead>{s.count}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {edges.map((e, i) => (
                          <TableRow key={`${e.from_activity}-${e.to_activity}-${i}`}>
                            <TableCell>{act(e.from_activity)}</TableCell>
                            <TableCell>{act(e.to_activity)}</TableCell>
                            <TableCell>{e.count}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>
              <div className="grid gap-4 text-sm md:grid-cols-2">
                <div className="rounded-md border p-3">
                  <p className="mb-1 font-medium">{s.startActivities}</p>
                  <ul className="space-y-1 text-muted-foreground">
                    {startActivities.map((a) => (
                      <li key={a.activity} className="flex justify-between gap-2">
                        <span>{act(a.activity)}</span>
                        <span className="font-medium text-foreground">{a.traces}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <div className="rounded-md border p-3">
                  <p className="mb-1 font-medium">{s.endActivities}</p>
                  <ul className="space-y-1 text-muted-foreground">
                    {endActivities.map((a) => (
                      <li key={a.activity} className="flex justify-between gap-2">
                        <span>{act(a.activity)}</span>
                        <span className="font-medium text-foreground">{a.traces}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </CardContent>
          </Card>

          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.variantsTitle}</CardTitle>
            </CardHeader>
            <CardContent>
              {variants.length === 0 ? (
                <EmptyState message={s.noData} />
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.sequence}</TableHead>
                        <TableHead>{s.traceCount}</TableHead>
                        <TableHead>{s.percentage}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {variants.map((v, i) => (
                        <TableRow key={i}>
                          <TableCell>{v.activities.map(act).join(' → ')}</TableCell>
                          <TableCell>{v.trace_count}</TableCell>
                          <TableCell>
                            {v.percentage === null
                              ? '—'
                              : // The backend sends percentage as a
                                // fraction (0.2), not a percent (20).
                                `${(v.percentage * 100).toFixed(1)}%`}
                          </TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>

          </>
          )}
          {tab === 'bottlenecks' && (
          <>
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.bottlenecksTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {slowestTransition ? (
                <p className="text-sm">
                  {s.slowest}:{' '}
                  <span className="font-medium">
                    {act(slowestTransition.from_activity)} → {act(slowestTransition.to_activity)}
                  </span>{' '}
                  ({s.median}: {fmtDuration(slowestTransition.median_seconds)})
                </p>
              ) : null}
              <div className="flex flex-wrap gap-2">
                <Badge variant="outline">
                  {s.reworkCases}: {reworkCases}
                </Badge>
                <Badge variant="outline">
                  {s.repeatExtras}: {repeatExtras}
                </Badge>
                <Badge variant="outline">
                  {s.sortTotal}:{' '}
                  {fmtDuration(transitions.reduce((sum, tr) => sum + tr.mean_seconds * tr.count, 0))}
                </Badge>
              </div>
              <div className="flex flex-wrap items-center gap-4">
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">{s.minCount}:</span>
                  <Select value={String(bnMinCount)} onValueChange={(v) => setBnMinCount(Number(v))}>
                    <SelectTrigger className="w-24">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      {[1, 2, 3, 5, 10].map((n) => (
                        <SelectItem key={n} value={String(n)}>
                          {n}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-medium">{s.sortBy}:</span>
                  <Select value={bnSort} onValueChange={(v) => setBnSort(v as 'median' | 'mean' | 'total')}>
                    <SelectTrigger className="w-48">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="median">{s.sortMedian}</SelectItem>
                      <SelectItem value="mean">{s.sortMean}</SelectItem>
                      <SelectItem value="total">{s.sortTotal}</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
              </div>
              {transitions.length === 0 ? (
                <EmptyState message={s.noBottlenecks} />
              ) : filteredTransitions.length === 0 ? (
                <EmptyState message={s.noBottlenecks} />
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.transition}</TableHead>
                        <TableHead>{s.count}</TableHead>
                        <TableHead>{s.median}</TableHead>
                        <TableHead>{s.mean}</TableHead>
                        <TableHead>{s.min}</TableHead>
                        <TableHead>{s.max}</TableHead>
                        <TableHead>{s.totalWaitCol}</TableHead>
                        <TableHead>{s.shareWait}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {filteredTransitions.map((b, i) => (
                        <TableRow key={`${b.from_activity}-${b.to_activity}-${i}`}>
                          <TableCell>
                            {act(b.from_activity)} → {act(b.to_activity)}
                          </TableCell>
                          <TableCell>{b.count}</TableCell>
                          <TableCell>{fmtDuration(b.median_seconds)}</TableCell>
                          <TableCell>{fmtDuration(b.mean_seconds)}</TableCell>
                          <TableCell>{fmtDuration(b.min_seconds)}</TableCell>
                          <TableCell>{fmtDuration(b.max_seconds)}</TableCell>
                          <TableCell>{fmtDuration(b.total_seconds)}</TableCell>
                          <TableCell>{b.share_of_total_wait === null ? '—' : `${(b.share_of_total_wait * 100).toFixed(1)}%`}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>

          </>
          )}
          {tab === 'conformance' && (
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.conformanceTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {overallFitness === null ? (
                <EmptyState message={s.noFitness} />
              ) : (
                <>
                  <div className="grid gap-4 md:grid-cols-3">
                    <StatCard label={s.overallFitness} value={fmtFitness(overallFitness)} />
                    <StatCard label={s.conformingCases} value={String(num(conf.conforming_cases))} />
                    <StatCard label={s.nonConformingCases} value={String(num(conf.non_conforming_cases))} />
                  </div>
                  <p className="text-sm text-muted-foreground">
                    {s.referenceModel}:{' '}
                    {Array.isArray(refModel.steps)
                      ? (refModel.steps as string[]).map(act).join(' → ')
                      : ''}
                  </p>
                </>
              )}
              <div>
                <h3 className="mb-2 font-medium">
                  {s.casesTitle} ({confCases.length})
                </h3>
                <p className="mb-2 text-sm text-muted-foreground">{s.clickCaseHint}</p>
                {confCases.length === 0 ? (
                  <EmptyState message={s.noCases} />
                ) : (
                  <div className="overflow-x-auto">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{s.caseId}</TableHead>
                          <TableHead>{s.sequence}</TableHead>
                          <TableHead>{s.fitness}</TableHead>
                          <TableHead>{s.conforming}</TableHead>
                          <TableHead>{s.deviations}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {confCases.map((c) => (
                          <TableRow
                            key={c.case_id}
                            className={
                              drillCase?.case_id === c.case_id ? 'cursor-pointer bg-muted' : 'cursor-pointer'
                            }
                            onClick={() =>
                              setDrillCase(drillCase?.case_id === c.case_id ? null : c)
                            }
                          >
                            <TableCell className="font-mono text-xs">{c.case_id}</TableCell>
                            <TableCell className="max-w-md">{c.activities.map(act).join(' → ')}</TableCell>
                            <TableCell>{fmtFitness(c.fitness)}</TableCell>
                            <TableCell>
                              <Badge variant={c.conforming ? 'success' : 'destructive'}>
                                {c.conforming ? s.yes : s.no}
                              </Badge>
                            </TableCell>
                            <TableCell className="max-w-md text-xs">
                              {c.deviations.length === 0 ? (
                                s.noDeviations
                              ) : (
                                <ul className="space-y-1">
                                  {c.deviations.map((d, i) => (
                                    <li key={i}>
                                      <span className="font-medium">{deviationText[d.type] ?? d.type}</span>
                                      {d.activity ? ` — ${act(d.activity)}` : ''}
                                    </li>
                                  ))}
                                </ul>
                              )}
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
              </div>
              {drillCase ? (
                drillQ.isLoading ? (
                  <LoadingState />
                ) : (
                  <CaseTimeline
                    caseId={drillCase.case_id}
                    fitness={drillCase.fitness}
                    events={drillEvents}
                    deviations={drillCase.deviations}
                    funnelSteps={[...FUNNEL_STEPS]}
                    timeZone={timeZone}
                    labels={{
                      caseId: s.caseId,
                      fitness: s.fitness,
                      step: s.step,
                      activity: s.activity,
                      waitSincePrevious: s.waitSincePrevious,
                      deviations: s.deviations,
                      missingSteps: s.missingSteps,
                      noEvents: s.noCaseEvents,
                      close: s.close,
                      activityLabel: act,
                      deviationLabel: (type: string) => deviationText[type] ?? type,
                      duration: fmtDuration,
                    }}
                    onClose={() => setDrillCase(null)}
                  />
                )
              ) : null}
            </CardContent>
          </Card>

          )}
          {tab === 'bottlenecks' && (
          <>
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.caseTimesTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {!caseTimes || caseTimes.total_cases === 0 ? (
                <EmptyState message={s.noCaseTimes} />
              ) : (
                <>
                  <div className="grid gap-4 md:grid-cols-4">
                    <StatCard label={s.avgCaseTime} value={fmtDuration(caseTimes.avg_seconds)} />
                    <StatCard label={s.medianCaseTime} value={fmtDuration(caseTimes.median_seconds)} />
                    <StatCard
                      label={s.avgCompletedTime}
                      value={fmtDuration(caseTimes.avg_completed_seconds)}
                    />
                    <StatCard
                      label={s.completedCasesLabel}
                      value={`${caseTimes.completed_cases} / ${caseTimes.total_cases}`}
                    />
                  </div>
                  {caseTimes.bins.length > 0 ? (
                    <div
                      className="flex items-end gap-1"
                      style={{ height: 120 }}
                      role="img"
                      aria-label={s.caseTimesTitle}
                    >
                      {caseTimes.bins.map((b, i) => {
                        const maxCount = Math.max(...caseTimes.bins.map((x) => x.count), 1)
                        return (
                          <div
                            key={i}
                            className="flex flex-1 flex-col items-center gap-1"
                            title={`${fmtDuration(b.from_seconds)} – ${fmtDuration(b.to_seconds)}: ${b.count}`}
                          >
                            <span className="text-xs font-medium">{b.count}</span>
                            <div
                              className="w-full rounded-t-sm"
                              style={{
                                height: `${Math.max((b.count / maxCount) * 90, b.count > 0 ? 6 : 0)}px`,
                                background: 'var(--teal)',
                              }}
                            />
                            <span className="text-[10px] text-muted-foreground">
                              {fmtDuration(b.from_seconds)}
                            </span>
                          </div>
                        )
                      })}
                    </div>
                  ) : null}
                </>
              )}
            </CardContent>
          </Card>

          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.repeatsTitle}</CardTitle>
            </CardHeader>
            <CardContent>
              {repeatSummary.length === 0 ? (
                <EmptyState message={s.noRepeats} />
              ) : (
                <div className="overflow-x-auto">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.activity}</TableHead>
                        <TableHead>{s.tracesWithRepeat}</TableHead>
                        <TableHead>{s.extraOccurrences}</TableHead>
                        <TableHead>{s.totalOccurrences}</TableHead>
                        <TableHead>{s.classification}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {repeatSummary.map((r) => (
                        <TableRow key={r.activity}>
                          <TableCell className="font-medium">{act(r.activity)}</TableCell>
                          <TableCell>{r.traces_with_repeat}</TableCell>
                          <TableCell>{r.extra_occurrences}</TableCell>
                          <TableCell>{r.total_occurrences}</TableCell>
                          <TableCell>{classText[r.classification] ?? r.classification}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              )}
            </CardContent>
          </Card>

          </>
          )}
          {tab === 'diagram' && (
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.dottedTitle}</CardTitle>
            </CardHeader>
            <CardContent>
              {dottedQ.isLoading ? (
                <LoadingState />
              ) : dottedEvents.length === 0 ? (
                <EmptyState message={s.dottedNoData} />
              ) : (
                <DottedChart
                  events={dottedEvents}
                  capped={dottedCapped}
                  labels={{
                    repeat: s.dottedRepeat,
                    noData: s.dottedNoData,
                    capped: s.dottedCapped,
                    activityLabel: act,
                    duration: fmtDuration,
                  }}
                />
              )}
            </CardContent>
          </Card>

          )}
          {tab === 'compare' && (
          <Card className="mb-6">
            <CardHeader>
              <CardTitle>{s.compareTitle}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <p className="text-sm text-muted-foreground">{s.compareDesc}</p>
              {websiteDatasets.length < 2 ? (
                <EmptyState message={s.compareNeedTwo} />
              ) : (
                <>
                  <div className="flex flex-wrap items-end gap-4">
                    <div className="flex flex-col gap-1">
                      <Label>{s.compareA}</Label>
                      <Select value={compareA || undefined} onValueChange={setCompareA}>
                        <SelectTrigger className="w-72">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {websiteDatasets.map((d) => (
                            <SelectItem key={d.id} value={d.id} disabled={d.id === compareB}>
                              {d.name ?? d.id.slice(0, 8)} ({d.total_events})
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <div className="flex flex-col gap-1">
                      <Label>{s.compareB}</Label>
                      <Select value={compareB || undefined} onValueChange={setCompareB}>
                        <SelectTrigger className="w-72">
                          <SelectValue />
                        </SelectTrigger>
                        <SelectContent>
                          {websiteDatasets.map((d) => (
                            <SelectItem key={d.id} value={d.id} disabled={d.id === compareA}>
                              {d.name ?? d.id.slice(0, 8)} ({d.total_events})
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                    </div>
                    <Button
                      onClick={() => setComparePair({ a: compareA, b: compareB })}
                      disabled={!compareA || !compareB || compareA === compareB}
                    >
                      {s.compareRun}
                    </Button>
                  </div>
                  {compareQ.isLoading ? (
                    <LoadingState />
                  ) : compareQ.error ? (
                    <ErrorState
                      message={
                        compareQ.error instanceof Error ? compareQ.error.message : t.error
                      }
                      onRetry={() => void compareQ.refetch()}
                    />
                  ) : compareSideA && compareSideB ? (
                    <>
                      {compareMetrics.length === 0 ? (
                        <EmptyState message={s.compareNoData} />
                      ) : (
                        <div className="overflow-x-auto">
                          <Table>
                            <TableHeader>
                              <TableRow>
                                <TableHead>{s.compareMetric}</TableHead>
                                <TableHead>{compareSideA.dataset_name ?? 'A'}</TableHead>
                                <TableHead>{compareSideB.dataset_name ?? 'B'}</TableHead>
                                <TableHead>{s.compareResult}</TableHead>
                              </TableRow>
                            </TableHeader>
                            <TableBody>
                              {compareMetrics.map((m) => (
                                <TableRow key={m.key}>
                                  <TableCell className="font-medium">
                                    {compareLabels[m.key] ?? m.key}
                                    {m.key === 'variant_count' ? (
                                      <span className="block text-xs font-normal text-muted-foreground">
                                        {s.variantsNote}
                                      </span>
                                    ) : null}
                                  </TableCell>
                                  <TableCell>
                                    {fmtMetricValue(m, m.a_value)}
                                    {m.a_label ? (
                                      <span className="block text-xs text-muted-foreground">
                                        {m.a_label}
                                      </span>
                                    ) : null}
                                  </TableCell>
                                  <TableCell>
                                    {fmtMetricValue(m, m.b_value)}
                                    {m.b_label ? (
                                      <span className="block text-xs text-muted-foreground">
                                        {m.b_label}
                                      </span>
                                    ) : null}
                                  </TableCell>
                                  <TableCell>
                                    {m.better === 'tie' ? (
                                      <Badge variant="outline">{s.compareTie}</Badge>
                                    ) : m.better === 'a' ? (
                                      <Badge variant="success">
                                        {(compareSideA.dataset_name ?? 'A') + ' ' + s.compareBetter}
                                      </Badge>
                                    ) : m.better === 'b' ? (
                                      <Badge variant="success">
                                        {(compareSideB.dataset_name ?? 'B') + ' ' + s.compareBetter}
                                      </Badge>
                                    ) : (
                                      '—'
                                    )}
                                    {m.delta !== null ? (
                                      <span className="block text-xs text-muted-foreground">
                                        {fmtMetricDelta(m)}
                                      </span>
                                    ) : null}
                                  </TableCell>
                                </TableRow>
                              ))}
                            </TableBody>
                          </Table>
                        </div>
                      )}
                      <div className="grid gap-4 lg:grid-cols-2">
                        {[compareSideA, compareSideB].map((side) => {
                          const maps = diagramMaps(
                            side.bottlenecks.transitions.map((tr) => ({ ...tr, from_activity: act(tr.from_activity), to_activity: act(tr.to_activity) })),
                            side.conformance.skipped_steps.map((row) => ({ ...row, activity: act(row.activity) })),
                          )
                          return (
                            <div key={side.dataset_id} className="rounded-md border p-3">
                              <p className="mb-2 font-medium">
                                {side.dataset_name ?? side.dataset_id.slice(0, 8)}
                              </p>
                              <DfgDiagram
                                activities={side.dfg.activities.map((a) => ({ ...a, activity: act(a.activity) }))}
                                edges={side.dfg.edges.map((e) => ({ ...e, from_activity: act(e.from_activity), to_activity: act(e.to_activity) }))}
                                funnelSteps={FUNNEL_STEPS.map(act)}
                                waitByEdge={maps.waitByEdge}
                                skippedShareByActivity={maps.skippedShareByActivity}
                                labels={dfgLabels}
                              />
                            </div>
                          )
                        })}
                      </div>
                    </>
                  ) : null}
                </>
              )}
            </CardContent>
          </Card>
          )}
          </>
          )}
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
