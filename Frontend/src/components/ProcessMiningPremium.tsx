import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Check, ChevronDown, Copy, Lock } from 'lucide-react'
import { orgApi, processMiningApi } from '@/lib/api'
import { useLang, type Lang } from '@/lib/i18n'
import { fmtDuration } from '@/lib/duration'
import type { ProcessPremiumFeature } from '@/lib/processMiningLevel'
import type {
  DarkPatternImpactResult,
  ProcessAlert,
  ProcessAlertsEvaluateResult,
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
 * Process Mining premium tab (batch 26.45). The plan's premium
 * switch gates only these NEW features — every existing mining
 * analysis stays available on every plan. While the switch is off
 * the features render an upgrade card and never call their (403)
 * endpoints; only the overview is fetched on every plan.
 */

const STRINGS: Record<Lang, Record<string, string>> = {
  vi: {
    currentPremium: 'Bước 2 — Cao cấp',
    step1Title: 'Bước 1 — Thu dữ liệu tự động',
    dataReady: 'Dữ liệu: {events} sự kiện · {cases} đơn/phiên gốc · mới nhất {latest}',
    dataEmpty: 'Dữ liệu: chưa có sự kiện',
    connectionPremiumInactive: 'Chưa kết nối — gói chưa kích hoạt Cao cấp',
    connectionPremiumInactiveDetail:
      'Kích hoạt Cao cấp trong gói để tạo khóa và kết nối website.',
    connectionNoKey: 'Chưa kết nối — chưa tạo khóa',
    connectionNoKeyDetail:
      'Tạo khóa thu dữ liệu rồi gắn/dán khóa vào website để bắt đầu kết nối.',
    connectionAwaiting: 'Đã tạo khóa — đang chờ website kết nối',
    connectionAwaitingDetail:
      'Chưa nhận dữ liệu nào bằng khóa hiện tại. Hãy gắn/dán khóa vào website rồi mở một trang để TrustCheckout xác nhận kết nối.',
    connectionConnected: 'Website đã kết nối',
    connectionConnectedDetail:
      'TrustCheckout đã nhận dữ liệu từ website; lần gần nhất lúc {time}. Chưa nhận dữ liệu mới từ thời điểm đó không có nghĩa là đã mất kết nối.',
    connectionConnectedNoTime:
      'TrustCheckout đã nhận dữ liệu từ website bằng khóa hiện tại.',
    keyConclusion: 'Kết luận quan trọng nhất',
    coreDifference: 'Khác phần thường xem dữ liệu đã nhập: Cao cấp tự thu dữ liệu mới, tự quét dark pattern trên website đã gắn mã, cảnh báo bất thường và lượng hóa tác động dark pattern.',
    extraTools: 'Công cụ bổ sung (chỉ mở khi cần)',
    nextActions: 'Việc cần làm tiếp theo',
    evidence: 'Bằng chứng',
    showDetails: 'Xem chi tiết',
    hideDetails: 'Ẩn chi tiết',
    missingData: 'Thiếu dữ liệu để kết luận phần này.',
    premiumNote:
      'Chỉ cần một thao tác: bấm Phân tích ngay, hệ thống tự kiểm tra cảnh báo, hành trình khách, mô phỏng cải tiến mặc định và tác động dark pattern từ dữ liệu đã có. Không cần cấu hình gì thêm.',
    analyzeNow: 'Phân tích ngay',
    analyzing: 'Đang phân tích…',
    analyzeAgain: 'Phân tích lại',
    analyzeHow:
      'Hệ thống dùng dữ liệu sự kiện hiện có của website (từ CSV đã nhập hoặc mã thu dữ liệu). Bạn không phải điền biểu mẫu: cảnh báo được rà soát theo ngưỡng mặc định, hành trình được tính từ phiên mua hàng, mô phỏng thử giảm 20% thời gian chờ ở chuyển đổi nghẽn nhất, và dark pattern đã xác nhận cùng phát hiện chờ xác nhận (đánh giá sơ bộ) được đối chiếu với bước khách rớt.',
    noDataTitle: 'Chưa có dữ liệu để phân tích',
    noDataBody:
      'Chỉ cần chọn một trong hai cách: nhập một file CSV sự kiện ở Quản lý dữ liệu, hoặc tạo mã thu dữ liệu và gắn vào website — một lần gắn mã là sự kiện tự chảy về và trang tự được quét dark pattern, không cần extension. Sau đó quay lại đây và bấm Phân tích ngay.',
    importCsv: 'Nhập CSV ở Quản lý dữ liệu',
    createTracking: 'Tạo mã thu dữ liệu',
    resultTitle: 'Kết luận từ dữ liệu hiện có',
    resultAlerts: 'Cảnh báo cần chú ý',
    resultAlertsNone: 'Không có cảnh báo nào vượt ngưỡng mặc định. Quy trình chưa thấy điểm nghẽn, hoàn tiền hay rớt khách bất thường theo các ngưỡng này.',
    resultAlertsSome: 'Có {count} cảnh báo đang mở. Quan trọng nhất: {title}. Bước tiếp theo: mở Tùy chọn nâng cao → Khắc phục & giao việc nếu muốn giao người xử lý.',
    resultJourney: 'Hành trình khách',
    resultJourneyBody: '{sessions} phiên mua hàng, {completed} phiên hoàn tất, tỷ lệ chuyển đổi {rate}. Bước tiếp theo: xem phiên rớt trong Tùy chọn nâng cao nếu muốn biết khách dừng ở đâu.',
    resultJourneyNone: 'Chưa tính được phiên mua hàng từ dữ liệu hiện có.',
    resultSimulation: 'Mô phỏng cải tiến mặc định',
    resultSimulationBody: 'Nếu giảm 20% thời gian chờ ở {from} → {to}, ước tính tiết kiệm {saved} trên tổng chờ hiện tại {current}. Đây là ước tính từ dữ liệu thật, không phải cam kết.',
    resultSimulationNone: 'Chưa có chuyển đổi nào để mô phỏng.',
    resultDark: 'Tác động dark pattern',
    resultDarkNone: 'Chưa có dark pattern đã xác nhận hoặc đang chờ xác nhận trùng bước rớt khách, nên chưa kết luận được tác động.',
    resultDarkSome: '{title} trùng bước {step}: {dropped}/{reached} đơn rớt sau bước này ({rate}). Đây là trùng vị trí quan sát được, không khẳng định dark pattern gây ra việc rớt khách.',
    analyzePartial: 'Một phần phân tích chưa tải được; các kết luận còn lại vẫn dựa trên dữ liệu thật. Bấm Phân tích lại để thử lại.',
    advancedTitle: 'Tùy chọn nâng cao (không bắt buộc)',
    advancedNote:
      'Chỉ mở khi cần chỉnh SLA, chi phí, người chịu trách nhiệm, giao việc khắc phục hoặc xem chi tiết từng mục. Bỏ qua phần này vẫn phân tích được đầy đủ.',
    unlocked: 'Đã kích hoạt',
    locked: 'Chưa kích hoạt',
    upgrade: 'Nâng cấp gói',
    lockedBody: 'Tính năng cao cấp chưa được kích hoạt trong gói hiện tại của tổ chức.',
    actionFailed: 'Thao tác không thành công. Vui lòng thử lại.',
    loadFailed: 'Không tải được dữ liệu tính năng cao cấp.',
    loading: 'Đang tải…',
    featTracking: 'Thu dữ liệu tự động',
    featTrackingDesc: 'Gắn đoạn mã một lần vào website: sự kiện tự chảy về và trang tự được quét dark pattern, không cần nhập CSV hay cài extension.',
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
    featDarkImpactDesc: 'Nối dark pattern đã xác nhận và phát hiện chờ xác nhận (sơ bộ) với bước rớt khách và doanh thu có thể mất (ước tính).',
    trackingTitle: 'Thu dữ liệu tự động',
    trackingNote:
      'Gắn đoạn mã vào website của chính bạn — gắn được mã đã chứng minh bạn có quyền quản trị website, không cần xác thực riêng. Một lần gắn mã, hệ thống tự thu sự kiện và tự quét dark pattern trên các trang có mã; phát hiện được đánh giá tác động sơ bộ ngay và chờ bạn xác nhận/bác bỏ ở mục Dark Pattern khi cần. Extension chỉ còn cần cho trang chưa gắn mã hoặc khi muốn quét thủ công. Hệ thống chỉ nhận dữ liệu có khóa đúng và tên miền khớp website đã khai báo. Nếu khóa bị lộ, hãy tạo khóa mới hoặc thu hồi khóa cũ.',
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
    status: 'Trạng thái',
    alertBottleneck: 'Điểm nghẽn {from} → {to} chiếm {share}% tổng thời gian chờ',
    alertSla: 'Bước {activity} chờ trung vị {median} phút, vượt SLA {sla} phút',
    alertRefund: 'Tỷ lệ hoàn tiền {rate}% số đơn hoàn tất',
    alertDropoff: '{rate}% đơn rớt giữa {from} và {to}',
    alertGeneric: 'Cảnh báo quy trình',
    journeyTitle: 'Hành trình theo nhóm & phiên rớt',
    journeyNote:
      'Phiên được tách khi không hoạt động quá 30 phút và chỉ tính sự kiện hành trình mua hàng; các bước xác nhận, đóng gói, giao hàng, hoàn tiền, hỗ trợ sau mua không tạo phiên rớt. Dòng thời gian phiên rớt là phát lại các sự kiện đã lưu theo thứ tự, không phải video hay bản ghi màn hình. Chỉ hiện nhóm có dữ liệu thuộc tính trong sự kiện.',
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
      'Phát hiện chờ xác nhận được đánh giá ngay dưới nhãn sơ bộ; bạn có thể xác nhận/bác bỏ sau để chốt kết quả. Doanh thu có thể mất là ước tính từ giá trị đơn trung bình và số đơn rớt sau bước trùng dark pattern. Đây là quan sát trùng vị trí, không khẳng định dark pattern gây ra việc rớt khách.',
    avgOrderValue: 'Giá trị đơn trung bình',
    completedWithRevenue: 'Đơn hoàn tất có dữ liệu doanh thu',
    noRevenueData: 'Chưa có dữ liệu doanh thu nên chưa ước tính được doanh thu có thể mất.',
    finding: 'Phát hiện',
    matchedStep: 'Bước trùng',
    reachedStep: 'Đơn tới bước',
    droppedAfter: 'Đơn rớt sau bước',
    dropRate: 'Tỷ lệ rớt sau bước',
    revenueAtRisk: 'Doanh thu có thể mất (ước tính)',
    noDarkItems: 'Chưa có phát hiện dark pattern nào đang được đánh giá cho website này.',
    darkSummary:
      'Đã tìm thấy {total} phát hiện: {unreviewed} chờ xác nhận · {confirmed} đã xác nhận · {dismissed} đã bác bỏ · {falsePositive} báo sai.',
    darkPendingTitle: 'Đang đánh giá sơ bộ các phát hiện chờ xác nhận',
    darkPendingBody:
      'Có {count} phát hiện chờ xác nhận đang được nối với bước rớt và ước tính doanh thu sơ bộ ngay trong bảng dưới. Đây chưa phải kết luận chắc chắn; phát hiện đã bác bỏ hoặc báo sai không được tính.',
    reviewFindings: 'Sang Phát hiện Dark Pattern để xác nhận/bác bỏ',
    darkNoFindings:
      'Chưa tìm thấy phát hiện dark pattern nào cho website này. Hãy gắn mã thu dữ liệu và mở các trang cần quét, hoặc quét thủ công bằng extension.',
    darkConfirmedMapping:
      'Đang đánh giá {evaluated} phát hiện ({unreviewed} chờ xác nhận — sơ bộ · {confirmed} đã xác nhận): {mapped} gắn được bước quy trình, {unmapped} chưa gắn được bước nên chưa tính số đơn rớt/doanh thu cho các phát hiện đó.',
    unmappedStep: 'Chưa gắn được bước',
    darkStatus: 'Trạng thái',
    darkPreliminary: 'Chờ xác nhận — đánh giá sơ bộ',
    darkConfirmed: 'Đã xác nhận',
    darkConfidence: 'Độ tin cậy {confidence}%',
    preliminaryShort: 'sơ bộ',
  },
  en: {
    currentPremium: 'Step 2 — Premium',
    step1Title: 'Step 1 — Automatic data collection',
    dataReady: 'Data: {events} events · {cases} cases · latest {latest}',
    dataEmpty: 'Data: no events yet',
    connectionPremiumInactive: 'Not connected — Premium is not activated',
    connectionPremiumInactiveDetail:
      'Activate Premium on the plan to create a key and connect the website.',
    connectionNoKey: 'Not connected — no key created yet',
    connectionNoKeyDetail:
      'Create a tracking key, then add or paste it into the website to start connecting.',
    connectionAwaiting: 'Key created — waiting for the website to connect',
    connectionAwaitingDetail:
      'No data has been received with the current key yet. Add or paste the key into the website and open a page so TrustCheckout can confirm the connection.',
    connectionConnected: 'Website connected',
    connectionConnectedDetail:
      'TrustCheckout has received data from the website, most recently at {time}. Receiving no new data since then does not mean the connection is lost.',
    connectionConnectedNoTime:
      'TrustCheckout has received data from the website with the current key.',
    keyConclusion: 'Most important conclusion',
    coreDifference: 'Unlike the standard view of imported data, Premium collects new data automatically, scans your tagged pages for dark patterns, alerts on anomalies and quantifies dark-pattern impact.',
    extraTools: 'Extra tools (open only when needed)',
    nextActions: 'Next actions',
    evidence: 'Evidence',
    showDetails: 'View details',
    hideDetails: 'Hide details',
    missingData: 'Not enough data to conclude this part.',
    premiumNote:
      'One action is enough: click Analyze now and the system checks alerts, the customer journey, a default improvement simulation and dark-pattern impact from the data already available. No extra configuration is needed.',
    analyzeNow: 'Analyze now',
    analyzing: 'Analyzing…',
    analyzeAgain: 'Analyze again',
    analyzeHow:
      'The system uses this website’s existing event data (from an imported CSV or the tracking snippet). You fill in no forms: alerts are checked against the default thresholds, the journey is computed from purchase sessions, the simulation tries cutting waiting time by 20% on the most congested transition, and confirmed plus awaiting-review dark patterns (preliminary) are matched against the drop-off step.',
    noDataTitle: 'No data to analyze yet',
    noDataBody:
      'Pick just one of two ways: import an event CSV in Data Management, or create a tracking key and add the snippet to your website — one snippet and events flow in automatically while pages are scanned for dark patterns, no extension needed. Then come back here and click Analyze now.',
    importCsv: 'Import a CSV in Data Management',
    createTracking: 'Create a tracking key',
    resultTitle: 'Conclusion from the current data',
    resultAlerts: 'Alerts needing attention',
    resultAlertsNone: 'No alert crosses the default thresholds. No unusual bottleneck, refund or drop-off signal was found under these thresholds.',
    resultAlertsSome: '{count} alert(s) are open. Most important: {title}. Next step: open Advanced options → Remediation & assignment if you want to assign an owner.',
    resultJourney: 'Customer journey',
    resultJourneyBody: '{sessions} purchase sessions, {completed} completed, conversion rate {rate}. Next step: review dropped sessions under Advanced options to see where customers stop.',
    resultJourneyNone: 'Purchase sessions cannot be computed from the current data yet.',
    resultSimulation: 'Default improvement simulation',
    resultSimulationBody: 'Cutting waiting time by 20% on {from} → {to} would save an estimated {saved} of the current {current} total wait. This is an estimate from real data, not a guarantee.',
    resultSimulationNone: 'There is no transition to simulate yet.',
    resultDark: 'Dark-pattern impact',
    resultDarkNone: 'No confirmed or awaiting-review dark pattern matches a drop-off step yet, so no impact can be concluded.',
    resultDarkSome: '{title} matches the {step} step: {dropped}/{reached} cases drop after it ({rate}). This is observed co-location; it does not claim the pattern caused the drop-off.',
    analyzePartial: 'Part of the analysis could not be loaded; the remaining conclusions still come from real data. Click Analyze again to retry.',
    advancedTitle: 'Advanced options (optional)',
    advancedNote:
      'Open this only to adjust SLA, cost, owners, assign remediation work, or view each section in detail. Skipping it still gives the full analysis.',
    unlocked: 'Activated',
    locked: 'Not activated',
    upgrade: 'Upgrade plan',
    lockedBody: 'Premium features are not activated on your organization’s current plan.',
    actionFailed: 'The action failed. Please try again.',
    loadFailed: 'Could not load the premium-feature data.',
    loading: 'Loading…',
    featTracking: 'Automatic data collection',
    featTrackingDesc: 'Add the snippet once: events flow in automatically and pages are scanned for dark patterns — no CSV import, no extension.',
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
    featDarkImpactDesc: 'Link confirmed and awaiting-review (preliminary) dark patterns to the drop-off step and revenue at risk (estimate).',
    trackingTitle: 'Automatic data collection',
    trackingNote:
      'Add the snippet to your own website — being able to add it already proves you administer the site, so no separate verification is needed. One snippet collects events and auto-scans tagged pages for dark patterns; findings are assessed preliminarily right away and wait for your confirm/dismiss review under Dark Patterns when needed. The extension is only needed for untagged pages or manual scans. Only data with the correct key and a domain matching the declared website is accepted. If the key leaks, rotate or revoke it.',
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
    status: 'Status',
    alertBottleneck: 'Bottleneck {from} → {to} holds {share}% of total waiting time',
    alertSla: 'Step {activity} median wait {median} min exceeds SLA {sla} min',
    alertRefund: 'Refund rate {rate}% of completed orders',
    alertDropoff: '{rate}% of cases drop between {from} and {to}',
    alertGeneric: 'Process alert',
    journeyTitle: 'Journey segments & dropped sessions',
    journeyNote:
      'Sessions split after 30 minutes of inactivity and only include customer-journey events; post-purchase confirmation, packing, delivery, refund and support steps do not create dropped sessions. A dropped-session timeline replays the stored events in order; it is not a video or screen recording. Only dimensions present in event attributes are shown.',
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
      'Awaiting-review findings are assessed right away under a preliminary label; you can confirm or dismiss them later to firm up the result. Revenue at risk is estimated from the average order value and cases dropping after the step matching a dark pattern. This is observed co-location; it does not claim the pattern caused the drop-off.',
    avgOrderValue: 'Average order value',
    completedWithRevenue: 'Completed cases with revenue data',
    noRevenueData: 'No revenue data yet, so revenue at risk cannot be estimated.',
    finding: 'Finding',
    matchedStep: 'Matched step',
    reachedStep: 'Cases reaching step',
    droppedAfter: 'Cases dropped after step',
    dropRate: 'Drop rate after step',
    revenueAtRisk: 'Revenue at risk (estimate)',
    noDarkItems: 'No dark-pattern findings are being evaluated for this website yet.',
    darkSummary:
      'Found {total} findings: {unreviewed} awaiting review · {confirmed} confirmed · {dismissed} dismissed · {falsePositive} false positives.',
    darkPendingTitle: 'Awaiting-review findings are being assessed preliminarily',
    darkPendingBody:
      '{count} awaiting-review finding(s) are already linked to a drop-off step with preliminary revenue estimates in the table below. This is not a certain conclusion; dismissed and false-positive findings are excluded.',
    reviewFindings: 'Confirm/dismiss in Dark Pattern Findings',
    darkNoFindings:
      'No dark-pattern findings for this website yet. Add the tracking snippet and open the pages to scan, or scan manually with the extension.',
    darkConfirmedMapping:
      'Evaluating {evaluated} finding(s) ({unreviewed} awaiting review — preliminary · {confirmed} confirmed): {mapped} map to a process step, {unmapped} do not map to a step yet, so dropped cases/revenue are not calculated for those findings.',
    unmappedStep: 'No process step matched',
    darkStatus: 'Status',
    darkPreliminary: 'Awaiting review — preliminary assessment',
    darkConfirmed: 'Confirmed',
    darkConfidence: 'Confidence {confidence}%',
    preliminaryShort: 'preliminary',
  },
}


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

const BRANCH_STEPS = [
  'Payment Failed',
  'Delivery Failed',
  'Support Requested',
  'Refund Completed',
]

const ACTIVITY_ORDER = [...DEFAULT_STEPS, ...BRANCH_STEPS]

function sortActivities(activities: string[]): string[] {
  return [...activities].sort((a, b) => {
    const ai = ACTIVITY_ORDER.indexOf(a)
    const bi = ACTIVITY_ORDER.indexOf(b)
    if (ai === -1 && bi === -1) return 0
    if (ai === -1) return 1
    if (bi === -1) return -1
    return ai - bi
  })
}

function defaultStepActivities(activities: string[]): string[] {
  if (activities.length === 0) return DEFAULT_STEPS
  const present = new Set(activities)
  const standard = DEFAULT_STEPS.filter((activity) => present.has(activity))
  const custom = activities.filter(
    (activity) => !ACTIVITY_ORDER.includes(activity),
  )
  return standard.length > 0 ? [...standard, ...custom] : activities
}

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
  const overviewQ = useQuery({
    queryKey: ['pm-premium-overview', orgId, websiteId],
    queryFn: () => processMiningApi.premiumOverview(orgId, websiteId),
  })
  const overview = overviewQ.data
  const [openSection, setOpenSection] = useState<ProcessPremiumFeature | null>(null)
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

  /* ---- alerts (evaluated behind Phân tích ngay) ---- */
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
    enabled: features?.journey_segments === true && openSection === 'journey_segments',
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
    enabled: features?.step_config === true && (openSection === 'step_config' || openSection === 'remediation'),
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
    const steps = defaultStepActivities(activities)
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
  const stepOptions = sortActivities(activities.length > 0 ? activities : DEFAULT_STEPS)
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
    enabled: features?.dark_pattern_impact === true && openSection === 'dark_pattern_impact',
  })

  /* ---- one-action analysis (batch 26.50) ----
   * One click runs every premium check with sensible defaults;
   * configuration lives in the collapsed advanced options. */
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [analyzing, setAnalyzing] = useState(false)
  const [analysis, setAnalysis] = useState<{
    alerts: ProcessAlertsEvaluateResult | null
    dark: DarkPatternImpactResult | null
    partial: boolean
  } | null>(null)
  const hasEventData = transitions.length > 0 || activities.length > 0
  const runOneActionAnalysis = async () => {
    setAnalyzing(true)
    const [alertsR, darkR] = await Promise.allSettled([
      processMiningApi.evaluateAlerts(orgId, websiteId),
      processMiningApi.darkPatternImpact(orgId, websiteId),
    ])
    setAnalysis({
      alerts: alertsR.status === 'fulfilled' ? alertsR.value : null,
      dark: darkR.status === 'fulfilled' ? darkR.value : null,
      partial: [alertsR, darkR].some((r) => r.status === 'rejected'),
    })
    if (alertsR.status === 'fulfilled') {
      void invalidateOverview()
    }
    setAnalyzing(false)
  }

  if (overviewQ.isLoading) {
    return <p className="text-sm text-muted-foreground">{s.loading}</p>
  }
  if (overviewQ.error || !overview || !features) {
    return <ErrorState message={s.loadFailed} onRetry={() => void overviewQ.refetch()} />
  }

  const lockedCard = () => (
    <div className="space-y-3">
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Lock className="h-4 w-4" aria-hidden /> {s.lockedBody}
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
  ) => {
    const open = openSection === feature
    return (
      <Card className="mb-3">
        <button
          type="button"
          className="flex w-full items-center justify-between gap-3 px-6 py-4 text-left"
          aria-expanded={open}
          onClick={() => setOpenSection(open ? null : feature)}
        >
          <span className="font-semibold">{title}</span>
          <ChevronDown
            className={`h-5 w-5 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
            aria-hidden
          />
        </button>
        {open ? (
          <CardContent className="space-y-4 border-t pt-4">
            {features[feature] ? body : lockedCard()}
          </CardContent>
        ) : null}
      </Card>
    )
  }

  const assigneeName = remResult?.assignee_id
    ? (members.find((m) => m.user_id === remResult.assignee_id)?.name ??
      members.find((m) => m.user_id === remResult.assignee_id)?.email ??
      null)
    : null


  const dataStatus = overview.data_status
  const eventCount = dataStatus?.event_count ?? (hasEventData ? transitions.length : 0)
  const connectionStatus = overview.tracking_key.connection_status
  const lastReceivedAt =
    overview.tracking_key.last_received_at ?? overview.tracking_key.last_used_at
  const connectionLabel =
    connectionStatus === 'connected'
      ? s.connectionConnected
      : connectionStatus === 'awaiting_connection'
        ? s.connectionAwaiting
        : connectionStatus === 'no_key'
          ? s.connectionNoKey
          : s.connectionPremiumInactive
  const connectionDetail =
    connectionStatus === 'connected'
      ? lastReceivedAt
        ? s.connectionConnectedDetail.replace(
            '{time}',
            fmtDate(lastReceivedAt, timeZone),
          )
        : s.connectionConnectedNoTime
      : connectionStatus === 'awaiting_connection'
        ? s.connectionAwaitingDetail
        : connectionStatus === 'no_key'
          ? s.connectionNoKeyDetail
          : s.connectionPremiumInactiveDetail
  const connectionBadgeVariant =
    connectionStatus === 'connected'
      ? 'success'
      : connectionStatus === 'awaiting_connection'
        ? 'warning'
        : 'outline'
  const openAlerts = [...(analysis?.alerts?.alerts ?? [])]
    .filter((a) => a.status === 'open')
    .sort((a, b) => {
      const rank = (sev: string) => (sev === 'high' ? 0 : sev === 'medium' ? 1 : 2)
      return rank(a.severity) - rank(b.severity)
    })
  const darkItem =
    analysis?.dark?.items.find(
      (item) => !item.is_preliminary && (item.cases_dropped_after_step ?? 0) > 0,
    ) ??
    analysis?.dark?.items.find(
      (item) => (item.cases_dropped_after_step ?? 0) > 0,
    )
  const nextActions: { title: string; evidence: string }[] = []
  if (analysis && openAlerts.length > 0) {
    nextActions.push({
      title: lang === 'vi' ? 'Xử lý cảnh báo quan trọng nhất trước' : 'Handle the most important alert first',
      evidence: `${openAlerts.length} · ${alertTitle(openAlerts[0])}`,
    })
  }
  if (analysis && darkItem) {
    nextActions.push({
      title:
        lang === 'vi'
          ? `Rà soát “${findingTitle(darkItem.title)}” ở bước ${darkItem.matched_step ? act(darkItem.matched_step) : '—'}`
          : `Review “${findingTitle(darkItem.title)}” at ${darkItem.matched_step ? act(darkItem.matched_step) : '—'}`,
      evidence:
        lang === 'vi'
          ? `${darkItem.is_preliminary ? 'Chờ xác nhận — đánh giá sơ bộ; ' : 'Đã xác nhận; '}${darkItem.cases_dropped_after_step}/${darkItem.cases_reached_step} đơn rớt sau bước (${pct(darkItem.drop_rate_after_step)}); trùng vị trí, chưa chứng minh nguyên nhân${darkItem.revenue_at_risk_estimate === null ? '; chưa có dữ liệu doanh thu để ước tính tiền có thể mất' : `; doanh thu có thể mất ước tính${darkItem.is_preliminary ? ' sơ bộ' : ''} ${fmtVnd(Math.round(darkItem.revenue_at_risk_estimate))}`}`
          : `${darkItem.is_preliminary ? 'Awaiting review — preliminary assessment; ' : 'Confirmed; '}${darkItem.cases_dropped_after_step}/${darkItem.cases_reached_step} cases drop after the step (${pct(darkItem.drop_rate_after_step)}); co-location only, not proven causation${darkItem.revenue_at_risk_estimate === null ? '; no revenue data to estimate money at risk' : `; estimated${darkItem.is_preliminary ? ' preliminary' : ''} revenue at risk ${fmtVnd(Math.round(darkItem.revenue_at_risk_estimate))}`}`,
    })
  }
  if (
    analysis?.dark &&
    analysis.dark.summary.unreviewed > 0 &&
    nextActions.length < 3
  ) {
    nextActions.push({
      title:
        lang === 'vi'
          ? 'Xác nhận/bác bỏ các dark pattern đang chờ để chốt đánh giá sơ bộ'
          : 'Confirm/dismiss pending dark patterns to firm up the preliminary assessment',
      evidence:
        lang === 'vi'
          ? `${analysis.dark.summary.unreviewed} phát hiện chờ xác nhận đang được đánh giá sơ bộ; ${analysis.dark.summary.confirmed} đã xác nhận.`
          : `${analysis.dark.summary.unreviewed} finding(s) awaiting review are being assessed preliminarily; ${analysis.dark.summary.confirmed} confirmed.`,
    })
  }
  if (analysis && nextActions.length < 3) {
    nextActions.push({
      title:
        lang === 'vi'
          ? connectionStatus === 'connected'
            ? 'Tiếp tục thu dữ liệu mới và theo dõi cảnh báo'
            : connectionStatus === 'awaiting_connection'
              ? 'Gắn khóa vào website để hoàn tất kết nối'
              : 'Kết nối website để không phải nhập CSV lặp lại'
          : connectionStatus === 'connected'
            ? 'Keep collecting new data and watch for alerts'
            : connectionStatus === 'awaiting_connection'
              ? 'Add the key to the website to finish connecting'
              : 'Connect the website instead of repeatedly importing CSV files',
      evidence:
        lang === 'vi'
          ? `${eventCount} sự kiện hiện có; ${connectionLabel.toLowerCase()}`
          : `${eventCount} existing events; ${connectionLabel.toLowerCase()}`,
    })
  }
  const keyConclusion = !analysis
    ? null
    : openAlerts.length > 0
      ? alertTitle(openAlerts[0])
      : darkItem
        ? lang === 'vi'
          ? `${darkItem.is_preliminary ? 'Dark pattern chờ xác nhận (đánh giá sơ bộ)' : 'Dark pattern đã xác nhận'} trùng bước có khách rớt: ${findingTitle(darkItem.title)}.`
          : `${darkItem.is_preliminary ? 'An awaiting-review dark pattern (preliminary assessment)' : 'A confirmed dark pattern'} coincides with a drop-off step: ${findingTitle(darkItem.title)}.`
        : analysis.alerts && analysis.dark
          ? lang === 'vi'
            ? 'Chưa thấy bất thường vượt ngưỡng hoặc dark pattern trùng bước rớt trong dữ liệu hiện có.'
            : 'No threshold-crossing anomaly or dark pattern at a drop-off step in the current data.'
          : s.missingData

  const trackingCard = (
    <Card className="mb-3">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          {s.step1Title}
          <Badge variant={connectionBadgeVariant}>{connectionLabel}</Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div
          role="status"
          className="rounded-md border bg-muted/40 px-4 py-3 text-sm"
        >
          <p className="font-semibold">{connectionLabel}</p>
          <p className="mt-1 text-muted-foreground">{connectionDetail}</p>
        </div>
        {overview.premium_enabled ? (
          <>
          <p className="text-sm text-muted-foreground">{s.trackingNote}</p>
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
              disabled={createKeyMut.isPending}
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
          </>
        ) : (
          lockedCard()
        )}
      </CardContent>
    </Card>
  )

  return (
    <>
      {trackingCard}
      <Card className="mb-3">
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            {s.currentPremium}
            <Badge variant={overview.premium_enabled ? 'success' : 'outline'}>
              {overview.premium_enabled ? s.unlocked : s.locked}
            </Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">
            {eventCount > 0
              ? s.dataReady
                  .replace('{events}', String(eventCount))
                  .replace('{cases}', String(dataStatus?.case_count ?? '—'))
                  .replace(
                    '{latest}',
                    dataStatus?.latest_event_at
                      ? fmtDate(dataStatus.latest_event_at, timeZone)
                      : '—',
                  )
              : s.dataEmpty}
          </p>
          <p className="text-sm text-muted-foreground">{s.coreDifference}</p>
          {!overview.premium_enabled ? (
            lockedCard()
          ) : !hasEventData && eventCount === 0 ? (
            <div className="flex flex-wrap gap-2">
              <Button asChild>
                <Link to="/app/data">{s.importCsv}</Link>
              </Button>
            </div>
          ) : (
            <>
              <Button
                type="button"
                disabled={analyzing}
                onClick={() => void runOneActionAnalysis()}
              >
                {analyzing ? s.analyzing : analysis ? s.analyzeAgain : s.analyzeNow}
              </Button>
              {analysis ? (
                <div className="space-y-4">
                  <div>
                    <p className="text-sm font-medium text-muted-foreground">
                      {s.keyConclusion}
                    </p>
                    <p className="text-base font-semibold">{keyConclusion}</p>
                    {analysis.partial ? (
                      <p className="mt-1 text-sm text-destructive">{s.analyzePartial}</p>
                    ) : null}
                  </div>
                  {nextActions.length > 0 ? (
                    <div>
                      <p className="mb-2 font-medium">{s.nextActions}</p>
                      <ol className="list-decimal space-y-2 pl-5">
                        {nextActions.slice(0, 3).map((action) => (
                          <li key={action.title}>
                            <span className="font-medium">{action.title}</span>
                            <span className="block text-sm text-muted-foreground">
                              {s.evidence}: {action.evidence}
                            </span>
                          </li>
                        ))}
                      </ol>
                    </div>
                  ) : null}
                </div>
              ) : null}
            </>
          )}
          <Button
            type="button"
            variant="ghost"
            className="px-0"
            aria-expanded={showAdvanced}
            onClick={() => setShowAdvanced(!showAdvanced)}
          >
            {showAdvanced ? s.hideDetails : s.showDetails}
            <ChevronDown
              className={`ml-1 h-4 w-4 transition-transform ${showAdvanced ? 'rotate-180' : ''}`}
              aria-hidden
            />
          </Button>
        </CardContent>
      </Card>

      {showAdvanced ? (
        <>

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
            <div className="space-y-2 rounded-md border p-3 text-sm">
              <p className="font-medium">
                {s.darkSummary
                  .replace('{total}', String(darkQ.data.summary.total))
                  .replace('{unreviewed}', String(darkQ.data.summary.unreviewed))
                  .replace('{confirmed}', String(darkQ.data.summary.confirmed))
                  .replace('{dismissed}', String(darkQ.data.summary.dismissed))
                  .replace(
                    '{falsePositive}',
                    String(darkQ.data.summary.false_positive),
                  )}
              </p>
              {darkQ.data.summary.evaluated > 0 ? (
                <p className="text-muted-foreground">
                  {s.darkConfirmedMapping
                    .replace('{evaluated}', String(darkQ.data.summary.evaluated))
                    .replace('{unreviewed}', String(darkQ.data.summary.unreviewed))
                    .replace('{confirmed}', String(darkQ.data.summary.confirmed))
                    .replace(
                      '{mapped}',
                      String(darkQ.data.summary.evaluated_mapped_to_step),
                    )
                    .replace(
                      '{unmapped}',
                      String(darkQ.data.summary.evaluated_unmapped_to_step),
                    )}
                </p>
              ) : null}
              {darkQ.data.summary.unreviewed > 0 ? (
                <>
                  <p className="font-medium">{s.darkPendingTitle}</p>
                  <p className="text-muted-foreground">
                    {s.darkPendingBody.replace(
                      '{count}',
                      String(darkQ.data.summary.unreviewed),
                    )}
                  </p>
                  <Button asChild variant="outline" size="sm">
                    <Link to="/app/findings">{s.reviewFindings}</Link>
                  </Button>
                </>
              ) : null}
            </div>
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
              <EmptyState
                message={
                  darkQ.data.summary.total === 0
                    ? s.darkNoFindings
                    : s.noDarkItems
                }
              />
            ) : (
              <div className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{s.finding}</TableHead>
                      <TableHead>{s.darkStatus}</TableHead>
                      <TableHead>{s.matchedStep}</TableHead>
                      <TableHead>{s.reachedStep}</TableHead>
                      <TableHead>{s.droppedAfter}</TableHead>
                      <TableHead>{s.dropRate}</TableHead>
                      <TableHead>{s.revenueAtRisk}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {darkQ.data.items.slice(0, 10).map((item) => (
                      <TableRow key={item.finding_id}>
                        <TableCell className="font-medium">
                          {findingTitle(item.title)}
                        </TableCell>
                        <TableCell>
                          <Badge variant={item.is_preliminary ? 'warning' : 'success'}>
                            {item.is_preliminary ? s.darkPreliminary : s.darkConfirmed}
                          </Badge>
                          <span className="mt-1 block text-xs text-muted-foreground">
                            {s.darkConfidence.replace(
                              '{confidence}',
                              String(item.confidence),
                            )}
                          </span>
                        </TableCell>
                        <TableCell>
                          {item.matched_step ? act(item.matched_step) : s.unmappedStep}
                        </TableCell>
                        <TableCell>{item.cases_reached_step ?? '—'}</TableCell>
                        <TableCell>{item.cases_dropped_after_step ?? '—'}</TableCell>
                        <TableCell>{pct(item.drop_rate_after_step)}</TableCell>
                        <TableCell>
                          {item.revenue_at_risk_estimate === null
                            ? '—'
                            : `${fmtVnd(Math.round(item.revenue_at_risk_estimate))}${item.is_preliminary ? ` (${s.preliminaryShort})` : ''}`}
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
      )}      <p className="mb-3 mt-5 font-medium">{s.extraTools}</p>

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
                    {journeyQ.data.segments.slice(0, 12).map((seg) => (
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
                  {journeyQ.data.dropped_sessions.slice(0, 5).map((session) => {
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
                    value={act(row.activity)}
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


        </>
      ) : null}
    </>
  )
}
