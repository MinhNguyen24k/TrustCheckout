import { useId, useRef, useState, type KeyboardEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { ArrowDown, Check, ChevronDown, Copy, Lock } from 'lucide-react'
import { orgApi, processMiningApi } from '@/lib/api'
import { useLang, type Lang } from '@/lib/i18n'
import { fmtDuration } from '@/lib/duration'
import type {
  ProcessComparisonIssue,
  ProcessRemediationResult,
  TrackingKeyCreated,
} from '@/lib/types'
import { EmptyState, ErrorState, fmtDate, fmtVnd } from '@/components/common'
import { Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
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

/**
 * Process Mining premium tab. The plan's premium switch gates
 * only these NEW features — every existing mining analysis stays
 * available on every plan. While the switch is off the tab renders
 * locked states and never calls the (403) premium endpoints; only
 * the overview is fetched on every plan. Layout (Alan, batch
 * 26.59): one compact preparation card (tracking snippet +
 * standard-process declaration) and exactly two analysis tabs
 * — Current state and Solutions (batch 26.60: horizontal tabs,
 * only the selected tab renders). Journey/dark-impact/simulation/
 * remediation logic stays behind those two sections, with no
 * separate accordion or section of its own.
 */

const STRINGS: Record<Lang, Record<string, string>> = {
  vi: {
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
    analyzing: 'Đang phân tích…',
    unlocked: 'Đã kích hoạt',
    locked: 'Chưa kích hoạt',
    upgrade: 'Nâng cấp gói',
    lockedBody: 'Tính năng cao cấp chưa được kích hoạt trong gói hiện tại của tổ chức.',
    actionFailed: 'Thao tác không thành công. Vui lòng thử lại.',
    loadFailed: 'Không tải được dữ liệu tính năng cao cấp.',
    loading: 'Đang tải…',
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
    dueInDays: 'Hạn hoàn thành (số ngày)',
    remediationInvalid: 'Hạn hoàn thành phải từ 1 đến 365 ngày.',
    remediationCreated: 'Đã tạo việc khắc phục và giao việc.',
    remediationExists: 'Việc khắc phục cho vấn đề này đã tồn tại, không tạo trùng.',
    remediationDue: 'Hạn',
    remediationAssignee: 'Người được giao',
    viewRecommendations: 'Xem trong mục Khuyến nghị',
    avgOrderValue: 'Giá trị đơn trung bình',
    prepStandardNote: 'Khai báo các bước chính theo thứ tự chuẩn, kèm SLA (thời gian chờ tối đa vào bước, phút), chi phí mỗi đơn và người chịu trách nhiệm. Nhập nhanh bằng CSV hoặc sửa trực tiếp rồi bấm Lưu. Các bước gợi ý sẵn chỉ có hiệu lực sau khi bấm Lưu.',
    csvTitle: "Nhập quy trình chuẩn bằng CSV",
    csvNote: "Tải file CSV lên để xem trước; file chưa được lưu cho tới khi bạn áp dụng vào biểu mẫu và bấm Lưu quy trình chuẩn.",
    csvHeadersLabel: "Dòng tiêu đề cột (bắt buộc cột activity, các cột còn lại không bắt buộc):",
    csvColumnsHelp: "activity = tên bước (cũng nhận step) · sla_minutes = SLA phút, lớn hơn 0 · cost_per_case = chi phí mỗi đơn (₫), không âm · owner_email = email thành viên tổ chức (để trống nếu chưa gán). Mỗi dòng là một bước theo thứ tự chuẩn.",
    csvUpload: "Chọn file CSV",
    csvPreviewTitle: "Xem trước dữ liệu CSV ({count} bước)",
    csvPreviewNote: "Kiểm tra kỹ rồi bấm Áp dụng vào biểu mẫu. Thao tác này thay toàn bộ các bước trong biểu mẫu nhưng chưa lưu lên hệ thống.",
    csvApply: "Áp dụng vào biểu mẫu",
    csvDiscard: "Bỏ bản xem trước",
    csvErrorsTitle: "File CSV chưa hợp lệ — chưa áp dụng được:",
    csvErrEmpty: "File trống hoặc không có dòng dữ liệu nào.",
    csvErrNoActivity: "Thiếu cột activity (hoặc step) trong dòng tiêu đề.",
    csvErrUnknownHeader: "Cột không nhận diện được: {column}. Chỉ dùng activity, sla_minutes, cost_per_case, owner_email.",
    csvErrDupHeader: "Cột bị trùng trong dòng tiêu đề: {column}.",
    csvErrRowActivity: "Dòng {row}: tên bước (activity) đang trống.",
    csvErrRowDuplicate: "Dòng {row}: bước “{activity}” bị trùng với dòng trước.",
    csvErrRowNumber: "Dòng {row}: giá trị {field} không hợp lệ (“{value}”).",
    csvErrRowOwner: "Dòng {row}: owner_email “{email}” không khớp email thành viên nào của tổ chức.",
    csvErrRowExtraCells: "Dòng {row}: có nhiều ô hơn số cột tiêu đề.",
    csvErrTooManyRows: "File có quá {max} bước; hãy chia nhỏ hoặc rút gọn quy trình chuẩn.",
    csvErrMembers: "Chưa tải được danh sách thành viên nên chưa kiểm tra được owner_email. Hãy thử lại sau ít phút.",
    csvApplied: "Đã áp dụng CSV vào biểu mẫu. Kiểm tra lại rồi bấm Lưu quy trình chuẩn để lưu thật.",
    csvOwnerEmail: "Email người chịu trách nhiệm",
    csvRow: "Dòng",
    activityLocalName: "Tên hiển thị: {name}",
    comparisonLoading: "Đang tải kết quả so sánh…",
    comparisonFailed: "Không tải được kết quả so sánh quy trình.",
    conclusionTitle: "Kết luận quan trọng nhất",
    conclusionTopIssue: 'Vấn đề ưu tiên cao nhất: {title}. Xem bằng chứng và nguyên nhân có thể trong danh sách vấn đề của tab này, giải pháp tương ứng ở tab Giải pháp.',
    conclusionNoIssue: "Chưa thấy khác biệt đáng kể giữa quy trình chuẩn và thực tế trong dữ liệu hiện có.",
    conclusionMissingStandard: 'Chưa khai báo quy trình chuẩn ở phần Chuẩn bị phía trên nên chưa so sánh được. Hãy khai báo hoặc nhập CSV rồi bấm Làm mới phân tích.',
    conclusionMissingEvents: 'Chưa có dữ liệu sự kiện thực tế nên chưa so sánh được. Hãy gắn mã thu dữ liệu ở phần Chuẩn bị phía trên hoặc nhập CSV sự kiện ở Quản lý dữ liệu.',
    conclusionMissingBoth: 'Chưa có quy trình chuẩn và chưa có dữ liệu sự kiện. Bổ sung cả hai ở phần Chuẩn bị phía trên trước.',
    alertCountLine: "Cảnh báo quy trình đang mở: {count}.",
    alertEvalFailed: "Chưa đánh giá được cảnh báo (có thể do quyền của tài khoản); kết quả so sánh trong tab này vẫn dùng dữ liệu thật.",
    summaryCases: "Đơn/phiên gốc",
    summaryEvents: "Sự kiện",
    summaryStandardSteps: "Bước chuẩn",
    summaryActualSteps: "Bước thực tế",
    summarySkipped: "Đơn bỏ qua bước chuẩn",
    summaryUnexpected: "Bước ngoài chuẩn",
    summaryBackwardRepeat: "Chuyển đổi ngược / lặp",
    summarySlaBreach: "Bước vượt SLA",
    summaryIssues: "Vấn đề phát hiện",
    standardFlowTitle: "Quy trình chuẩn (khai báo)",
    actualFlowTitle: "Quy trình thực tế (dữ liệu thật)",
    noStandardBody: 'Chưa khai báo quy trình chuẩn. Khai báo ở phần Chuẩn bị phía trên (nhập CSV hoặc điền biểu mẫu) rồi quay lại đây.',
    noEventsBody: 'Chưa có sự kiện thực tế. Gắn mã thu dữ liệu ở phần Chuẩn bị phía trên hoặc nhập CSV sự kiện ở Quản lý dữ liệu.',
    badgeNotInActual: "Chưa thấy trong dữ liệu thực tế",
    badgeUnexpected: "Ngoài quy trình chuẩn",
    badgeDarkIssue: "Có dark pattern trùng bước rớt",
    badgeBackward: "Đi ngược",
    badgeRepeat: "Lặp bước",
    badgeNonStandardTransition: "Ngoài chuẩn",
    badgeBottleneck: "Điểm nghẽn",
    casesReachedShort: "{count} đơn tới bước",
    droppedAfterShort: "rớt sau bước {count} ({rate})",
    medianWaitInto: "Chờ trung vị vào bước: {duration}",
    transitionsTitle: "Chuyển đổi thực tế giữa các bước",
    transitionMeta: "{count} lần · chờ trung vị {median} · chiếm {share} tổng thời gian chờ",
    issuesStateTitle: 'Khác biệt & vấn đề phát hiện',
    issuesStateNote: 'Nguyên nhân là giả thuyết dựa trên bằng chứng, chưa phải kết luận chắc chắn. Giải pháp tương ứng nằm ở tab Giải pháp.',
    noIssues: "Không có vấn đề nào được phát hiện từ dữ liệu hiện có.",
    severityCritical: "Mức độ: Rất nghiêm trọng",
    severityHigh: "Mức độ: Nghiêm trọng",
    severityMedium: "Mức độ: Trung bình",
    severityLow: "Mức độ: Nhẹ",
    severityUnknown: "Mức độ: Cần rà soát",
    priorityLine: "Ưu tiên: {label} (điểm {score})",
    priorityCritical: "Rất cao",
    priorityHigh: "Cao",
    priorityMedium: "Trung bình",
    priorityLow: "Thấp",
    evidenceTitle: "Bằng chứng",
    causesTitle: "Nguyên nhân có thể (giả thuyết)",
    actionsTitle: "Giải pháp đề xuất",
    impactTitle: "Tác động dự kiến (ước tính)",
    impactAssumption: "Kịch bản giả định cải thiện {rate} theo bằng chứng hiện có; đây là ước tính để cân nhắc, không phải cam kết kết quả.",
    impactSavedTime: "Thời gian chờ có thể tiết kiệm",
    impactCostSaved: "Chi phí có thể tiết kiệm",
    impactRecoveredCases: "Đơn có thể giữ lại",
    impactRecoveredRevenue: "Doanh thu có thể giữ lại",
    impactNoEstimate: "Chưa đủ dữ liệu (chi phí/doanh thu) để ước tính tác động bằng số.",
    issueOwner: "Người chịu trách nhiệm: {name}",
    ownerConfigured: "đã cấu hình trong quy trình chuẩn",
    findingsLine: "Phát hiện dark pattern liên quan: {total} ({preliminary} chờ xác nhận — sơ bộ · {confirmed} đã xác nhận)",
    remediationFromBottleneck: "Tạo việc khắc phục",
    remediationBottleneckNote: 'Việc khắc phục được tạo từ điểm nghẽn/cảnh báo đang mở lớn nhất hiện tại, không riêng vấn đề này; hệ thống chưa tạo được việc riêng cho từng vấn đề so sánh. Người được giao là người chịu trách nhiệm của bước liên quan nếu đã cấu hình.',
    statusOpen: "Đang mở",
    statusResolved: "Đã xử lý",
    statusDismissed: "Đã bỏ qua",
    issue_skipped_standard_step: "Đơn bỏ qua bước chuẩn “{step}”",
    issue_unexpected_step: "Bước ngoài quy trình chuẩn: “{step}”",
    issue_backward_or_repeat: "Khách đi ngược hoặc lặp bước: {from} → {to}",
    issue_sla_breach: "Bước “{step}” vượt SLA chờ",
    issue_bottleneck: "Điểm nghẽn chờ lâu: {from} → {to}",
    issue_dark_pattern_drop: "Dark pattern trùng bước khách rớt: “{step}”",
    issue_dark_pattern_unmapped: "Dark pattern chưa gắn được bước quy trình",
    issue_generic: "Vấn đề quy trình cần rà soát",
    cause_standard_unrealistic: "Quy trình chuẩn đặt kỳ vọng chưa thực tế so với cách khách/nhân viên thật sự vận hành.",
    cause_standard_complex: "Quy trình chuẩn quá nhiều bước hoặc rườm rà khiến khách/nhân viên bỏ qua.",
    cause_execution_not_followed: "Nhân viên hoặc hệ thống chưa thực hiện đúng quy trình chuẩn đã khai báo.",
    cause_customer_backtracking: "Khách quay lại bước trước để kiểm tra/sửa thông tin.",
    cause_staff_rework: "Nhân viên phải làm lại bước trước do lỗi hoặc thiếu thông tin.",
    cause_dark_pattern_trust: "Dark pattern tại bước này có thể làm khách mất niềm tin và dừng lại.",
    cause_capacity_or_handoff: "Năng lực xử lý hoặc bàn giao giữa các bước chưa đủ, gây chờ lâu.",
    cause_unclear_information: "Thông tin ở bước này chưa rõ khiến khách/nhân viên phải quay lại hoặc chờ xác nhận.",
    action_simplify_standard: "Đơn giản hóa quy trình chuẩn cho khớp thực tế vận hành.",
    action_remove_or_merge_step: "Bỏ hoặc gộp bước này với bước kề bên.",
    action_enforce_or_train: "Nhắc/đào tạo nhân viên thực hiện đúng bước và kiểm tra việc tuân thủ.",
    action_fix_navigation: "Sửa điều hướng/luồng thao tác để khách không phải quay lại bước trước.",
    action_automate_handoff: "Tự động hóa bàn giao giữa hai bước để giảm chờ.",
    action_increase_capacity: "Tăng năng lực xử lý tại bước nghẽn (nhân sự hoặc hệ thống).",
    action_remove_dark_pattern: "Gỡ hoặc sửa dark pattern tại bước này rồi đo lại tỷ lệ rớt.",
    action_clarify_information: "Làm rõ thông tin/giá/phí tại bước này trước khi khách quyết định.",
    action_review_step: "Rà soát lại bước này cùng người chịu trách nhiệm để xác nhận nguyên nhân.",
    action_map_dark_pattern_step: "Gắn phát hiện dark pattern vào đúng bước quy trình để đo tác động.",
    ev_affected_cases: "Số đơn bị ảnh hưởng",
    ev_denominator_cases: "Tổng số đơn xét",
    ev_affected_rate: "Tỷ lệ đơn bị ảnh hưởng",
    ev_event_count: "Số sự kiện",
    ev_transition_count: "Số lần chuyển đổi",
    ev_median_wait_seconds: "Chờ trung vị",
    ev_total_wait_seconds: "Tổng thời gian chờ",
    ev_share_of_total_wait: "Tỷ trọng trong tổng chờ",
    ev_sla_minutes: "SLA khai báo",
    ev_median_wait_minutes: "Chờ trung vị",
    ev_breach_cases: "Số đơn vượt SLA",
    ev_breach_rate: "Tỷ lệ vượt SLA",
    ev_cases_reached: "Đơn tới bước",
    ev_cases_dropped_after: "Đơn rớt sau bước",
    ev_drop_rate_after: "Tỷ lệ rớt sau bước",
    ev_revenue_at_risk_estimate: "Doanh thu có thể mất (ước tính)",
    ev_average_order_value: "Giá trị đơn trung bình",
    ev_finding_count: "Số phát hiện dark pattern",
    prepTitle: 'Chuẩn bị dữ liệu',
    prepNote: 'Chỉ cần hai đầu vào: kết nối website để thu dữ liệu thật và khai báo quy trình chuẩn. Phân tích nằm ở hai tab Thực trạng hiện tại và Giải pháp.',
    analysisTabsLabel: 'Phân tích quy trình',
    prepTrackingTitle: 'Kết nối website (mã thu dữ liệu)',
    prepStandardTitle: 'Quy trình chuẩn (khai báo hoặc nhập CSV)',
    editStandard: 'Sửa quy trình chuẩn',
    collapseStandard: 'Thu gọn',
    standardDeclared: 'Đã khai báo {count} bước chuẩn. Mở Sửa quy trình chuẩn để xem hoặc thay đổi.',
    standardNotDeclared: 'Chưa khai báo quy trình chuẩn đã lưu. Các bước gợi ý trong biểu mẫu chỉ có hiệu lực sau khi bấm Lưu.',
    currentTitle: 'Thực trạng hiện tại',
    currentNote: 'Đối chiếu quy trình chuẩn đã khai báo với dữ liệu sự kiện thật: khác biệt, chỉ số, dark pattern tại bước rớt, bằng chứng và nguyên nhân có thể.',
    solutionsTitle: 'Giải pháp',
    solutionsNote: 'Mỗi giải pháp ứng với một vấn đề ở tab Thực trạng hiện tại, kèm tác động dự kiến theo kịch bản, ưu tiên, người chịu trách nhiệm và cách đo lại kết quả.',
    noSolutions: 'Chưa có vấn đề nào cần giải pháp trong dữ liệu hiện có.',
    solutionsMissing: 'Chưa đề xuất được giải pháp vì chưa đủ quy trình chuẩn hoặc dữ liệu sự kiện thực tế. Bổ sung ở phần Chuẩn bị dữ liệu phía trên.',
    refreshAnalysis: 'Làm mới phân tích',
    measureTitle: 'Đo lại kết quả',
    evidenceBasis: 'Căn cứ bằng chứng: {basis}',
    noTaskNote: 'Hệ thống chưa tạo được việc riêng cho vấn đề này; người chịu trách nhiệm thực hiện giải pháp này và đo lại theo kế hoạch sau đây.',
    measure_skipped_standard_step: 'Sau khi sửa, đo lại tỷ lệ đơn bỏ qua bước này, tỷ lệ hoàn tất đơn và doanh thu trên mỗi đơn trong cùng kỳ so sánh.',
    measure_unexpected_step: 'Sau khi sửa, đo lại số và tỷ lệ đơn đi qua bước ngoài chuẩn này cùng tỷ lệ hoàn tất đơn.',
    measure_backward_or_repeat: 'Sau khi sửa, đo lại số lần đi ngược/lặp bước này và thời gian hoàn tất đơn trung vị.',
    measure_sla_breach: 'Sau khi sửa, đo lại thời gian chờ trung vị vào bước so với SLA và tỷ lệ đơn vượt SLA.',
    measure_bottleneck: 'Sau khi sửa, đo lại thời gian chờ trung vị và tỷ trọng trong tổng thời gian chờ của chuyển đổi này, cùng tỷ lệ rớt sau bước.',
    measure_dark_pattern_drop: 'Sau khi gỡ/sửa dark pattern và xác nhận hoặc bác bỏ phát hiện, đo lại tỷ lệ rớt sau bước, tỷ lệ chuyển đổi và doanh thu giữ lại.',
    measure_dark_pattern_unmapped: 'Sau khi gắn phát hiện vào đúng bước, đo lại tỷ lệ rớt sau bước đó và số phát hiện chưa gắn được bước.',
    measure_generic: 'Sau khi sửa, đo lại chỉ số bằng chứng của vấn đề này và tỷ lệ hoàn tất đơn trong cùng kỳ so sánh.',
  },
  en: {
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
    analyzing: 'Analyzing…',
    unlocked: 'Activated',
    locked: 'Not activated',
    upgrade: 'Upgrade plan',
    lockedBody: 'Premium features are not activated on your organization’s current plan.',
    actionFailed: 'The action failed. Please try again.',
    loadFailed: 'Could not load the premium-feature data.',
    loading: 'Loading…',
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
    dueInDays: 'Due in (days)',
    remediationInvalid: 'The due period must be between 1 and 365 days.',
    remediationCreated: 'Remediation task created and assigned.',
    remediationExists: 'A remediation task for this issue already exists; no duplicate was created.',
    remediationDue: 'Due',
    remediationAssignee: 'Assignee',
    viewRecommendations: 'View in Recommendations',
    avgOrderValue: 'Average order value',
    prepStandardNote: 'Declare the main steps in standard order, with SLA (maximum wait into the step, minutes), cost per case and owner. Import quickly by CSV or edit directly, then click Save. Suggested steps only take effect after you click Save.',
    csvTitle: "Import the standard process by CSV",
    csvNote: "Upload a CSV to preview it; nothing is saved until you apply it to the form and click Save standard process.",
    csvHeadersLabel: "Header row (activity is required, the rest are optional):",
    csvColumnsHelp: "activity = step name (step is also accepted) · sla_minutes = SLA in minutes, greater than 0 · cost_per_case = cost per case (₫), not negative · owner_email = organization member email (leave blank if unassigned). Each row is one step in standard order.",
    csvUpload: "Choose CSV file",
    csvPreviewTitle: "CSV preview ({count} steps)",
    csvPreviewNote: "Check it, then click Apply to form. This replaces all steps in the form but does not save anything yet.",
    csvApply: "Apply to form",
    csvDiscard: "Discard preview",
    csvErrorsTitle: "The CSV is not valid yet — it cannot be applied:",
    csvErrEmpty: "The file is empty or has no data rows.",
    csvErrNoActivity: "Missing the activity (or step) column in the header row.",
    csvErrUnknownHeader: "Unrecognized column: {column}. Use only activity, sla_minutes, cost_per_case, owner_email.",
    csvErrDupHeader: "Duplicated column in the header row: {column}.",
    csvErrRowActivity: "Row {row}: the step name (activity) is empty.",
    csvErrRowDuplicate: "Row {row}: step “{activity}” duplicates an earlier row.",
    csvErrRowNumber: "Row {row}: the {field} value is invalid (“{value}”).",
    csvErrRowOwner: "Row {row}: owner_email “{email}” does not match any organization member email.",
    csvErrRowExtraCells: "Row {row}: more cells than header columns.",
    csvErrTooManyRows: "The file has more than {max} steps; split it or shorten the standard process.",
    csvErrMembers: "The member list could not be loaded, so owner_email cannot be checked yet. Please try again shortly.",
    csvApplied: "CSV applied to the form. Check it, then click Save standard process to actually save.",
    csvOwnerEmail: "Owner email",
    csvRow: "Row",
    activityLocalName: "Display name: {name}",
    comparisonLoading: "Loading the comparison…",
    comparisonFailed: "Could not load the process comparison.",
    conclusionTitle: "Most important conclusion",
    conclusionTopIssue: 'Highest-priority issue: {title}. See the evidence and possible causes in this tab’s issue list, and the matching solution in the Solutions tab.',
    conclusionNoIssue: "No significant difference between the standard and actual process in the current data.",
    conclusionMissingStandard: 'No standard process declared in the preparation area above yet, so there is nothing to compare. Declare it or import a CSV, then click Refresh analysis.',
    conclusionMissingEvents: 'No actual event data yet, so there is nothing to compare. Add the tracking snippet in the preparation area above or import an event CSV in Data Management.',
    conclusionMissingBoth: 'No standard process and no event data yet. Add both in the preparation area above first.',
    alertCountLine: "Open process alerts: {count}.",
    alertEvalFailed: "Alerts could not be evaluated (possibly due to account permissions); the comparison in this tab still uses real data.",
    summaryCases: "Cases",
    summaryEvents: "Events",
    summaryStandardSteps: "Standard steps",
    summaryActualSteps: "Actual steps",
    summarySkipped: "Cases skipping a standard step",
    summaryUnexpected: "Steps outside the standard",
    summaryBackwardRepeat: "Backward / repeat transitions",
    summarySlaBreach: "Steps breaching SLA",
    summaryIssues: "Issues found",
    standardFlowTitle: "Standard process (declared)",
    actualFlowTitle: "Actual process (real data)",
    noStandardBody: 'No standard process declared yet. Declare it in the preparation area above (CSV import or the form), then come back here.',
    noEventsBody: 'No actual events yet. Add the tracking snippet in the preparation area above or import an event CSV in Data Management.',
    badgeNotInActual: "Not seen in actual data",
    badgeUnexpected: "Outside the standard process",
    badgeDarkIssue: "Dark pattern at a drop-off step",
    badgeBackward: "Backward",
    badgeRepeat: "Repeat",
    badgeNonStandardTransition: "Outside standard",
    badgeBottleneck: "Bottleneck",
    casesReachedShort: "{count} cases reach this step",
    droppedAfterShort: "{count} drop after ({rate})",
    medianWaitInto: "Median wait into step: {duration}",
    transitionsTitle: "Actual transitions between steps",
    transitionMeta: "{count} times · median wait {median} · {share} of total waiting time",
    issuesStateTitle: 'Differences & issues found',
    issuesStateNote: 'Causes are hypotheses based on the evidence, not certain conclusions. The matching solutions are in the Solutions tab.',
    noIssues: "No issues were found in the current data.",
    severityCritical: "Severity: Critical",
    severityHigh: "Severity: High",
    severityMedium: "Severity: Medium",
    severityLow: "Severity: Low",
    severityUnknown: "Severity: Needs review",
    priorityLine: "Priority: {label} (score {score})",
    priorityCritical: "Critical",
    priorityHigh: "High",
    priorityMedium: "Medium",
    priorityLow: "Low",
    evidenceTitle: "Evidence",
    causesTitle: "Possible causes (hypotheses)",
    actionsTitle: "Recommended actions",
    impactTitle: "Predicted impact (estimate)",
    impactAssumption: "Scenario assuming a {rate} improvement on the current evidence; this is an estimate for consideration, not a guaranteed result.",
    impactSavedTime: "Waiting time that could be saved",
    impactCostSaved: "Cost that could be saved",
    impactRecoveredCases: "Cases that could be retained",
    impactRecoveredRevenue: "Revenue that could be retained",
    impactNoEstimate: "Not enough data (cost/revenue) to estimate the impact in numbers yet.",
    issueOwner: "Owner: {name}",
    ownerConfigured: "configured in the standard process",
    findingsLine: "Related dark-pattern findings: {total} ({preliminary} awaiting review — preliminary · {confirmed} confirmed)",
    remediationFromBottleneck: "Create remediation task",
    remediationBottleneckNote: 'The task is created from the current biggest bottleneck/open alert, not from this specific issue; the system cannot create a separate task per comparison issue yet. It is assigned to the configured owner of the related step when available.',
    statusOpen: "Open",
    statusResolved: "Resolved",
    statusDismissed: "Dismissed",
    issue_skipped_standard_step: "Cases skip the standard step “{step}”",
    issue_unexpected_step: "Step outside the standard process: “{step}”",
    issue_backward_or_repeat: "Customers go backward or repeat steps: {from} → {to}",
    issue_sla_breach: "Step “{step}” breaches the waiting SLA",
    issue_bottleneck: "Long-wait bottleneck: {from} → {to}",
    issue_dark_pattern_drop: "Dark pattern at the drop-off step: “{step}”",
    issue_dark_pattern_unmapped: "Dark pattern not mapped to a process step yet",
    issue_generic: "Process issue to review",
    cause_standard_unrealistic: "The standard process sets expectations that do not match how customers/staff actually operate.",
    cause_standard_complex: "The standard process has too many or overly convoluted steps, so customers/staff skip them.",
    cause_execution_not_followed: "Staff or the system are not following the declared standard process.",
    cause_customer_backtracking: "Customers go back to an earlier step to check or fix information.",
    cause_staff_rework: "Staff must redo an earlier step because of errors or missing information.",
    cause_dark_pattern_trust: "A dark pattern at this step may erode trust and make customers stop.",
    cause_capacity_or_handoff: "Processing capacity or the handoff between steps is insufficient, causing long waits.",
    cause_unclear_information: "Information at this step is unclear, forcing customers/staff to go back or wait for confirmation.",
    action_simplify_standard: "Simplify the standard process to match real operations.",
    action_remove_or_merge_step: "Remove this step or merge it with a neighbouring step.",
    action_enforce_or_train: "Remind/train staff to perform the step and check compliance.",
    action_fix_navigation: "Fix navigation/flow so customers do not need to go back.",
    action_automate_handoff: "Automate the handoff between the two steps to cut waiting.",
    action_increase_capacity: "Increase processing capacity at the bottleneck step (staff or system).",
    action_remove_dark_pattern: "Remove or fix the dark pattern at this step, then re-measure the drop rate.",
    action_clarify_information: "Clarify information/prices/fees at this step before customers decide.",
    action_review_step: "Review this step with its owner to confirm the cause.",
    action_map_dark_pattern_step: "Map the dark-pattern finding to the correct process step to measure impact.",
    ev_affected_cases: "Affected cases",
    ev_denominator_cases: "Cases considered",
    ev_affected_rate: "Share of cases affected",
    ev_event_count: "Events",
    ev_transition_count: "Transition count",
    ev_median_wait_seconds: "Median wait",
    ev_total_wait_seconds: "Total waiting time",
    ev_share_of_total_wait: "Share of total wait",
    ev_sla_minutes: "Declared SLA",
    ev_median_wait_minutes: "Median wait",
    ev_breach_cases: "Cases breaching SLA",
    ev_breach_rate: "SLA breach rate",
    ev_cases_reached: "Cases reaching step",
    ev_cases_dropped_after: "Cases dropping after step",
    ev_drop_rate_after: "Drop rate after step",
    ev_revenue_at_risk_estimate: "Revenue at risk (estimate)",
    ev_average_order_value: "Average order value",
    ev_finding_count: "Dark-pattern findings",
    prepTitle: 'Prepare your data',
    prepNote: 'Only two inputs are needed: connect the website to collect real data, and declare the standard process. The analysis is in the Current state and Solutions tabs.',
    analysisTabsLabel: 'Process analysis',
    prepTrackingTitle: 'Connect the website (tracking snippet)',
    prepStandardTitle: 'Standard process (declare or import CSV)',
    editStandard: 'Edit standard process',
    collapseStandard: 'Collapse',
    standardDeclared: '{count} standard step(s) declared. Open Edit standard process to view or change them.',
    standardNotDeclared: 'No saved standard process declared yet. Suggested steps in the form only take effect after you click Save.',
    currentTitle: 'Current state',
    currentNote: 'The declared standard process compared with real event data: differences, metrics, dark patterns at drop-off steps, evidence and possible causes.',
    solutionsTitle: 'Solutions',
    solutionsNote: 'Each solution matches one issue in the Current state tab, with scenario-based predicted impact, priority, owner and how to measure the result.',
    noSolutions: 'No issues need a solution in the current data.',
    solutionsMissing: 'No solutions can be proposed yet because the standard process or actual event data is missing. Add them in the preparation area above.',
    refreshAnalysis: 'Refresh analysis',
    measureTitle: 'Measure the result',
    evidenceBasis: 'Evidence basis: {basis}',
    noTaskNote: 'The system cannot create a separate task for this issue yet; the owner carries out this solution and re-measures using the following plan.',
    measure_skipped_standard_step: 'After the fix, re-measure the share of cases skipping this step, the case completion rate and revenue per case over a comparable period.',
    measure_unexpected_step: 'After the fix, re-measure how many and what share of cases pass through this non-standard step, plus the case completion rate.',
    measure_backward_or_repeat: 'After the fix, re-measure the number of backward/repeat transitions here and the median case completion time.',
    measure_sla_breach: 'After the fix, re-measure the median wait into the step against the SLA and the share of cases breaching the SLA.',
    measure_bottleneck: 'After the fix, re-measure this transition’s median wait and share of total waiting time, plus the drop rate after the step.',
    measure_dark_pattern_drop: 'After removing/fixing the dark pattern and confirming or dismissing the finding, re-measure the drop rate after the step, conversion rate and retained revenue.',
    measure_dark_pattern_unmapped: 'After mapping the finding to the correct step, re-measure the drop rate after that step and the number of unmapped findings.',
    measure_generic: 'After the fix, re-measure this issue’s evidence metrics and the case completion rate over a comparable period.',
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


type CsvPreviewRow = StepRow & { ownerEmail: string; line: number }

/** Small CSV parser (batch 26.59): BOM, quoted fields with embedded
 * commas/newlines and doubled quotes, CRLF. No new dependency. */
function parseCsv(text: string): string[][] {
  const src = text.replace(/^\uFEFF/, '')
  const rows: string[][] = []
  let row: string[] = []
  let field = ''
  let inQuotes = false
  for (let i = 0; i < src.length; i++) {
    const ch = src[i]
    if (inQuotes) {
      if (ch === '"') {
        if (src[i + 1] === '"') {
          field += '"'
          i++
        } else {
          inQuotes = false
        }
      } else {
        field += ch
      }
    } else if (ch === '"' && field === '') {
      inQuotes = true
    } else if (ch === ',') {
      row.push(field)
      field = ''
    } else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && src[i + 1] === '\n') i++
      row.push(field)
      field = ''
      rows.push(row)
      row = []
    } else {
      field += ch
    }
  }
  if (field !== '' || row.length > 0) {
    row.push(field)
    rows.push(row)
  }
  return rows
}

/** Parse a CSV number; accepts a quoted decimal comma ("1,5"). */
function parseCsvNumber(raw: string): number | null {
  const cleaned = raw.trim().replace(/\s/g, '')
  const normalized = /^-?\d+,\d+$/.test(cleaned)
    ? cleaned.replace(',', '.')
    : cleaned
  if (!/^-?(\d+(\.\d+)?|\.\d+)$/.test(normalized)) return null
  return Number(normalized)
}

const CSV_MAX_ROWS = 200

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
  timeZone,
}: {
  orgId: string
  websiteId: string
  transitions: PremiumTransition[]
  activities: string[]
  act: (activity: string) => string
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
  const features = overview?.features
  const invalidateOverview = () =>
    queryClient.invalidateQueries({ queryKey: ['pm-premium-overview', orgId, websiteId] })

  /* ---- analysis tabs (batch 26.60): Current state / Solutions.
   * Only the selected tab renders; the comparison query lives
   * above both tabs, so switching never refetches or loses data. */
  const [analysisTab, setAnalysisTab] = useState<'current' | 'solutions'>(
    'current',
  )
  const analysisTabRefs = useRef<(HTMLButtonElement | null)[]>([])
  const analysisIdPrefix = useId().replace(/[^a-zA-Z0-9_-]/g, '')
  const analysisTabs = [
    { key: 'current', label: s.currentTitle },
    { key: 'solutions', label: s.solutionsTitle },
  ] as const
  const onAnalysisTabKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    let nextIndex: number | null = null
    if (event.key === 'ArrowRight') {
      nextIndex = (index + 1) % analysisTabs.length
    } else if (event.key === 'ArrowLeft') {
      nextIndex =
        (index - 1 + analysisTabs.length) % analysisTabs.length
    } else if (event.key === 'Home') {
      nextIndex = 0
    } else if (event.key === 'End') {
      nextIndex = analysisTabs.length - 1
    }
    if (nextIndex === null) return
    event.preventDefault()
    setAnalysisTab(analysisTabs[nextIndex].key)
    analysisTabRefs.current[nextIndex]?.focus()
  }
  const analysisTabBar = (
    <div
      className="mb-3 flex gap-1 overflow-x-auto border-b"
      role="tablist"
      aria-label={s.analysisTabsLabel}
    >
      {analysisTabs.map((tab, index) => (
        <button
          key={tab.key}
          ref={(el) => {
            analysisTabRefs.current[index] = el
          }}
          type="button"
          role="tab"
          id={`${analysisIdPrefix}-tab-${tab.key}`}
          aria-selected={analysisTab === tab.key}
          aria-controls={`${analysisIdPrefix}-panel-${tab.key}`}
          tabIndex={analysisTab === tab.key ? 0 : -1}
          onClick={() => setAnalysisTab(tab.key)}
          onKeyDown={(event) => onAnalysisTabKeyDown(event, index)}
          className={`whitespace-nowrap rounded-t-md border border-b-0 px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${
            analysisTab === tab.key
              ? 'bg-card text-foreground shadow-[inset_0_-2px_0_var(--teal)]'
              : 'border-transparent text-muted-foreground hover:text-foreground'
          }`}
        >
          {tab.label}
        </button>
      ))}
    </div>
  )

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

  /* ---- alerts (evaluated behind Refresh analysis) ---- */
  const statusLabel = (status: string) =>
    status === 'open'
      ? s.statusOpen
      : status === 'resolved'
        ? s.statusResolved
        : status === 'dismissed'
          ? s.statusDismissed
          : status

  /* ---- step configs ---- */
  const membersQ = useQuery({
    queryKey: ['org-members', orgId],
    queryFn: () => orgApi.members(orgId),
    enabled: overview?.premium_enabled === true,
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
  // Preparation input, not an analysis section: collapsed once a
  // standard process is saved, open while none is declared yet.
  const [standardOpenOverride, setStandardOpenOverride] = useState<
    boolean | null
  >(null)
  const standardOpen =
    standardOpenOverride ??
    !(overview?.step_configs.some((c) => c.is_standard) ?? false)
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
      void queryClient.invalidateQueries({
        queryKey: ['pm-premium-comparison', orgId, websiteId],
      })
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


  /* ---- standard-process CSV import (batch 26.59): preview first,
   * never auto-save; owner_email must match a member exactly. ---- */
  const csvInputRef = useRef<HTMLInputElement | null>(null)
  const [csvPreview, setCsvPreview] = useState<CsvPreviewRow[] | null>(null)
  const [csvErrors, setCsvErrors] = useState<string[]>([])
  const [csvApplied, setCsvApplied] = useState(false)
  const handleCsvFile = async (file: File) => {
    setCsvApplied(false)
    setCsvPreview(null)
    const errors: string[] = []
    const text = await file.text()
    const parsed = parseCsv(text).filter(
      (cells) => cells.some((c) => c.trim() !== ''),
    )
    if (parsed.length < 2) {
      setCsvErrors([s.csvErrEmpty])
      return
    }
    const aliases: Record<string, string> = {
      activity: 'activity',
      step: 'activity',
      sla_minutes: 'sla_minutes',
      sla: 'sla_minutes',
      cost_per_case: 'cost_per_case',
      cost: 'cost_per_case',
      owner_email: 'owner_email',
      owner: 'owner_email',
    }
    const header = parsed[0].map((h) => h.trim().toLowerCase())
    const columns: (string | null)[] = header.map((h) => aliases[h] ?? null)
    header.forEach((h, i) => {
      if (!columns[i]) errors.push(s.csvErrUnknownHeader.replace('{column}', h || '—'))
    })
    const seenCols = new Set<string>()
    columns.forEach((c) => {
      if (c && seenCols.has(c)) {
        errors.push(s.csvErrDupHeader.replace('{column}', c))
      }
      if (c) seenCols.add(c)
    })
    if (!columns.includes('activity')) errors.push(s.csvErrNoActivity)
    const dataRows = parsed.slice(1)
    if (dataRows.length > CSV_MAX_ROWS) {
      errors.push(s.csvErrTooManyRows.replace('{max}', String(CSV_MAX_ROWS)))
    }
    const memberByEmail = new Map(
      members.map((m) => [m.email.trim().toLowerCase(), m]),
    )
    const preview: CsvPreviewRow[] = []
    const seenActivities = new Set<string>()
    dataRows.forEach((cells, idx) => {
      const line = idx + 2
      if (cells.length > header.length) {
        errors.push(s.csvErrRowExtraCells.replace('{row}', String(line)))
        return
      }
      const get = (col: string) => {
        const i = columns.indexOf(col)
        return i === -1 ? '' : (cells[i] ?? '').trim()
      }
      const activity = get('activity')
      if (activity === '') {
        errors.push(s.csvErrRowActivity.replace('{row}', String(line)))
      } else if (seenActivities.has(activity.toLowerCase())) {
        errors.push(
          s.csvErrRowDuplicate
            .replace('{row}', String(line))
            .replace('{activity}', activity),
        )
      } else {
        seenActivities.add(activity.toLowerCase())
      }
      const slaRaw = get('sla_minutes')
      const sla = slaRaw === '' ? null : parseCsvNumber(slaRaw)
      if (slaRaw !== '' && (sla === null || !(sla > 0))) {
        errors.push(
          s.csvErrRowNumber
            .replace('{row}', String(line))
            .replace('{field}', 'sla_minutes')
            .replace('{value}', slaRaw),
        )
      }
      const costRaw = get('cost_per_case')
      const cost = costRaw === '' ? null : parseCsvNumber(costRaw)
      if (costRaw !== '' && (cost === null || !(cost >= 0))) {
        errors.push(
          s.csvErrRowNumber
            .replace('{row}', String(line))
            .replace('{field}', 'cost_per_case')
            .replace('{value}', costRaw),
        )
      }
      const ownerEmail = get('owner_email')
      let owner = ''
      if (ownerEmail !== '') {
        const member = memberByEmail.get(ownerEmail.toLowerCase())
        if (!member) {
          errors.push(
            membersQ.isError || membersQ.isLoading
              ? s.csvErrMembers
              : s.csvErrRowOwner
                  .replace('{row}', String(line))
                  .replace('{email}', ownerEmail),
          )
        } else {
          owner = member.user_id
        }
      }
      preview.push({
        activity,
        sla: sla === null ? '' : String(sla),
        cost: cost === null ? '' : String(cost),
        owner,
        isStandard: true,
        ownerEmail,
        line,
      })
    })
    if (errors.length > 0) {
      setCsvErrors([...new Set(errors)])
      return
    }
    setCsvErrors([])
    setCsvPreview(preview)
  }
  const applyCsvPreview = () => {
    if (!csvPreview) return
    setEditedRows(
      csvPreview.map(({ activity, sla, cost, owner, isStandard }) => ({
        activity,
        sla,
        cost,
        owner,
        isStandard,
      })),
    )
    setCsvPreview(null)
    setCsvApplied(true)
    setStandardOpenOverride(true)
    setStepsSaved(false)
    setStepsError(null)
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

  /* ---- standard-vs-actual comparison (batch 26.59) ----
   * The GET is read-only and loads automatically when premium is on.
   * "Làm mới phân tích" in the Current-state header additionally
   * evaluates alerts (a manage action that may fail for read-only
   * users — handled as partial, never blocking the comparison)
   * and refetches the comparison. */
  const comparisonQ = useQuery({
    queryKey: ['pm-premium-comparison', orgId, websiteId],
    queryFn: () => processMiningApi.processComparison(orgId, websiteId),
    enabled: overview?.premium_enabled === true,
  })
  const [analyzing, setAnalyzing] = useState(false)
  const [alertInfo, setAlertInfo] = useState<{
    openCount: number | null
    failed: boolean
  } | null>(null)
  const runComparisonAnalysis = async () => {
    setAnalyzing(true)
    const [alertsR] = await Promise.allSettled([
      processMiningApi.evaluateAlerts(orgId, websiteId),
    ])
    if (alertsR.status === 'fulfilled') {
      setAlertInfo({
        openCount: alertsR.value.alerts.filter((a) => a.status === 'open')
          .length,
        failed: false,
      })
      void invalidateOverview()
    } else {
      setAlertInfo({ openCount: null, failed: true })
    }
    await Promise.allSettled([comparisonQ.refetch()])
    setAnalyzing(false)
  }

  /* ---- issue/evidence localization (no raw backend codes) ---- */
  const issueTitle = (issue: ProcessComparisonIssue): string => {
    const template = s[`issue_${issue.type}`] ?? s.issue_generic
    return template
      .replace('{step}', issue.activity ? act(issue.activity) : '—')
      .replace(
        '{from}',
        issue.from_activity ? act(issue.from_activity) : '—',
      )
      .replace('{to}', issue.to_activity ? act(issue.to_activity) : '—')
  }
  const severityLabel = (severity: string) =>
    severity === 'critical'
      ? s.severityCritical
      : severity === 'high'
        ? s.severityHigh
        : severity === 'medium'
          ? s.severityMedium
          : severity === 'low'
            ? s.severityLow
            : s.severityUnknown
  const priorityLabel = (label: string) =>
    label === 'critical'
      ? s.priorityCritical
      : label === 'high'
        ? s.priorityHigh
        : label === 'medium'
          ? s.priorityMedium
          : label === 'low'
            ? s.priorityLow
            : s.severityUnknown.replace(/^[^:]+: /, '')
  const evidenceRows = (
    evidence: Record<string, number | null>,
  ): { label: string; value: string }[] => {
    const order = [
      'affected_cases',
      'denominator_cases',
      'affected_rate',
      'cases_reached',
      'cases_dropped_after',
      'drop_rate_after',
      'event_count',
      'transition_count',
      'median_wait_seconds',
      'median_wait_minutes',
      'sla_minutes',
      'breach_cases',
      'breach_rate',
      'total_wait_seconds',
      'share_of_total_wait',
      'finding_count',
      'average_order_value',
      'revenue_at_risk_estimate',
    ]
    const rateKeys = new Set([
      'affected_rate',
      'drop_rate_after',
      'breach_rate',
      'share_of_total_wait',
    ])
    const moneyKeys = new Set([
      'average_order_value',
      'revenue_at_risk_estimate',
    ])
    const rows: { label: string; value: string }[] = []
    for (const key of order) {
      const value = evidence[key]
      if (value === null || value === undefined) continue
      const label = s[`ev_${key}`]
      if (!label) continue
      const formatted = rateKeys.has(key)
        ? pct(value)
        : moneyKeys.has(key)
          ? fmtVnd(Math.round(value))
          : key === 'median_wait_seconds' || key === 'total_wait_seconds'
            ? fmtDuration(value, lang)
            : key === 'median_wait_minutes' || key === 'sla_minutes'
              ? fmtDuration(value * 60, lang)
              : String(Math.round(value))
      rows.push({ label, value: formatted })
    }
    return rows
  }
  const ownerName = (userId: string | null): string | null => {
    if (!userId) return null
    const member = members.find((m) => m.user_id === userId)
    return member ? (member.name ?? member.email) : s.ownerConfigured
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
  const lockedSection = (
    <p className="flex items-center gap-2 text-sm text-muted-foreground">
      <Lock className="h-4 w-4" aria-hidden /> {s.lockedBody}
    </p>
  )
  const assigneeName = remResult?.assignee_id
    ? (members.find((m) => m.user_id === remResult.assignee_id)?.name ??
      members.find((m) => m.user_id === remResult.assignee_id)?.email ??
      null)
    : null


  const dataStatus = overview.data_status
  const eventCount = dataStatus?.event_count ?? transitions.length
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
  const trackingBlock = (
    <div className="space-y-4">
      <h3 className="flex flex-wrap items-center gap-2 font-medium">
        {s.prepTrackingTitle}
        <Badge variant={connectionBadgeVariant}>{connectionLabel}</Badge>
      </h3>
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
        ) : null}
    </div>
  )


  const comparison = comparisonQ.data
  const actualActivities = new Set(
    comparison?.actual_steps.map((step) => step.activity) ?? [],
  )
  const darkIssueActivities = new Set(
    (comparison?.issues ?? [])
      .filter((issue) => issue.type === 'dark_pattern_drop' && issue.activity)
      .map((issue) => issue.activity as string),
  )
  const bottleneckTransitions = new Set(
    (comparison?.issues ?? [])
      .filter((issue) => issue.type === 'bottleneck')
      .map((issue) => `${issue.from_activity}→${issue.to_activity}`),
  )
  const topIssue = comparison?.issues[0] ?? null
  const conclusion = !comparison
    ? null
    : !comparison.has_standard_process && !comparison.has_event_data
      ? s.conclusionMissingBoth
      : !comparison.has_standard_process
        ? s.conclusionMissingStandard
        : !comparison.has_event_data
          ? s.conclusionMissingEvents
          : topIssue
            ? s.conclusionTopIssue.replace('{title}', issueTitle(topIssue))
            : s.conclusionNoIssue
  const summaryMetrics = comparison
    ? [
        { label: s.summaryCases, value: String(comparison.case_count) },
        { label: s.summaryEvents, value: String(comparison.event_count) },
        {
          label: s.summaryStandardSteps,
          value: String(comparison.summary.standard_step_count),
        },
        {
          label: s.summaryActualSteps,
          value: String(comparison.summary.actual_step_count),
        },
        {
          label: s.summarySkipped,
          value: `${comparison.summary.skipped_standard_cases} (${pct(comparison.summary.skipped_standard_rate)})`,
        },
        {
          label: s.summaryUnexpected,
          value: String(comparison.summary.unexpected_step_count),
        },
        {
          label: s.summaryBackwardRepeat,
          value: `${comparison.summary.backward_transition_count} / ${comparison.summary.repeat_transition_count}`,
        },
        {
          label: s.summarySlaBreach,
          value: String(comparison.summary.sla_breach_step_count),
        },
        {
          label: s.summaryIssues,
          value: String(comparison.summary.issue_count),
        },
        ...(comparison.average_order_value !== null
          ? [
              {
                label: s.avgOrderValue,
                value: fmtVnd(Math.round(comparison.average_order_value)),
              },
            ]
          : []),
      ]
    : []

  const csvBlock = (
    <div className="space-y-3 rounded-md border p-3">
      <p className="font-medium">{s.csvTitle}</p>
      <p className="text-sm text-muted-foreground">{s.csvNote}</p>
      <p className="text-sm text-muted-foreground">{s.csvHeadersLabel}</p>
      <p className="overflow-x-auto rounded bg-muted px-3 py-2 font-mono text-xs">
        activity,sla_minutes,cost_per_case,owner_email
      </p>
      <p className="text-sm text-muted-foreground">{s.csvColumnsHelp}</p>
      <input
        ref={csvInputRef}
        type="file"
        accept=".csv,text/csv"
        className="hidden"
        aria-label={s.csvUpload}
        onChange={(e) => {
          const file = e.target.files?.[0]
          e.target.value = ''
          if (file) void handleCsvFile(file)
        }}
      />
      <Button
        type="button"
        variant="outline"
        onClick={() => csvInputRef.current?.click()}
      >
        {s.csvUpload}
      </Button>
      {csvErrors.length > 0 ? (
        <div className="space-y-1 text-sm text-destructive" role="alert">
          <p className="font-medium">{s.csvErrorsTitle}</p>
          <ul className="list-disc space-y-1 pl-5">
            {csvErrors.map((error) => (
              <li key={error}>{error}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {csvPreview ? (
        <div className="space-y-3">
          <p className="font-medium">
            {s.csvPreviewTitle.replace('{count}', String(csvPreview.length))}
          </p>
          <div className="overflow-x-auto">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{s.csvRow}</TableHead>
                  <TableHead>{s.activity}</TableHead>
                  <TableHead>{s.slaMinutes}</TableHead>
                  <TableHead>{s.costPerCase}</TableHead>
                  <TableHead>{s.csvOwnerEmail}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {csvPreview.map((row) => (
                  <TableRow key={row.line}>
                    <TableCell>{row.line}</TableCell>
                    <TableCell className="font-medium">
                      {act(row.activity)}
                    </TableCell>
                    <TableCell>{row.sla || '—'}</TableCell>
                    <TableCell>
                      {row.cost ? fmtVnd(Number(row.cost)) : '—'}
                    </TableCell>
                    <TableCell>{row.ownerEmail || s.noOwner}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          <p className="text-sm text-muted-foreground">{s.csvPreviewNote}</p>
          <div className="flex flex-wrap gap-2">
            <Button type="button" onClick={applyCsvPreview}>
              {s.csvApply}
            </Button>
            <Button
              type="button"
              variant="outline"
              onClick={() => setCsvPreview(null)}
            >
              {s.csvDiscard}
            </Button>
          </div>
        </div>
      ) : null}
      {csvApplied ? <p className="text-sm">{s.csvApplied}</p> : null}
    </div>
  )

  const issueBadges = (issue: ProcessComparisonIssue) => (
    <>
      <Badge
        variant={
          issue.severity === 'critical' || issue.severity === 'high'
            ? 'destructive'
            : issue.severity === 'medium'
              ? 'warning'
              : 'outline'
        }
      >
        {severityLabel(issue.severity)}
      </Badge>
      <Badge variant="outline">
        {s.priorityLine
          .replace('{label}', priorityLabel(issue.priority_label))
          .replace(
            '{score}',
            String(
              issue.priority_score <= 1
                ? Math.round(issue.priority_score * 100)
                : Math.round(issue.priority_score),
            ),
          )}
      </Badge>
    </>
  )

  /* Section 1 card: difference, evidence, finding counts and
   * possible causes only — no actions or predicted impact here. */
  const issueStateCard = (issue: ProcessComparisonIssue) => {
    const causes = issue.possible_causes
      .map((code) => s[`cause_${code}`])
      .filter(Boolean)
    const evidence = evidenceRows(issue.evidence)
    return (
      <li key={issue.id} className="space-y-3 rounded-md border p-4">
        <div className="flex flex-wrap items-center gap-2">
          <p className="font-semibold">{issueTitle(issue)}</p>
          {issueBadges(issue)}
        </div>
        {evidence.length > 0 ? (
          <div>
            <p className="mb-1 text-sm font-medium">{s.evidenceTitle}</p>
            <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
              {evidence.map((row) => (
                <div key={row.label} className="flex justify-between gap-3">
                  <dt className="text-muted-foreground">{row.label}</dt>
                  <dd className="font-medium">{row.value}</dd>
                </div>
              ))}
            </dl>
          </div>
        ) : null}
        {issue.finding_count > 0 ? (
          <p className="text-sm text-muted-foreground">
            {s.findingsLine
              .replace('{total}', String(issue.finding_count))
              .replace(
                '{preliminary}',
                String(issue.preliminary_finding_count),
              )
              .replace('{confirmed}', String(issue.confirmed_finding_count))}
          </p>
        ) : null}
        {causes.length > 0 ? (
          <div>
            <p className="mb-1 text-sm font-medium">{s.causesTitle}</p>
            <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              {causes.map((cause) => (
                <li key={cause}>{cause}</li>
              ))}
            </ul>
          </div>
        ) : null}
      </li>
    )
  }

  /* Section 2 card: one solution per issue from section 1. The
   * remediation endpoint only creates a task from the biggest
   * bottleneck/open alert, so the button appears only on the
   * bottleneck solution; other issues get owner, priority and a
   * concrete re-measure plan instead of a dead button. */
  const solutionCard = (issue: ProcessComparisonIssue) => {
    const impact = issue.predicted_impact
    const rate = impact.scenario_reduction_rate
    const impactRows = [
      ...(impact.estimated_saved_seconds !== null
        ? [
            {
              label: s.impactSavedTime,
              value: fmtDuration(impact.estimated_saved_seconds, lang),
            },
          ]
        : []),
      ...(impact.estimated_cost_saved !== null
        ? [
            {
              label: s.impactCostSaved,
              value: fmtVnd(Math.round(impact.estimated_cost_saved)),
            },
          ]
        : []),
      ...(impact.estimated_recovered_cases !== null
        ? [
            {
              label: s.impactRecoveredCases,
              value: String(
                Math.round(impact.estimated_recovered_cases * 10) / 10,
              ),
            },
          ]
        : []),
      ...(impact.estimated_recovered_revenue !== null
        ? [
            {
              label: s.impactRecoveredRevenue,
              value: fmtVnd(Math.round(impact.estimated_recovered_revenue)),
            },
          ]
        : []),
    ]
    const actions = issue.recommended_actions
      .map((code) => s[`action_${code}`])
      .filter(Boolean)
    const basis = evidenceRows(issue.evidence)
      .slice(0, 3)
      .map((row) => `${row.label}: ${row.value}`)
      .join(' · ')
    const measure = s[`measure_${issue.type}`] ?? s.measure_generic
    const canCreateTask =
      issue.type === 'bottleneck' && features.remediation
    return (
      <li key={issue.id} className="space-y-3 rounded-md border p-4">
        <div className="flex flex-wrap items-center gap-2">
          <p className="font-semibold">{issueTitle(issue)}</p>
          {issueBadges(issue)}
        </div>
        <p className="text-sm text-muted-foreground">
          {s.issueOwner.replace(
            '{name}',
            ownerName(issue.owner_user_id) ?? s.noOwner,
          )}
        </p>
        {actions.length > 0 ? (
          <div>
            <p className="mb-1 text-sm font-medium">{s.actionsTitle}</p>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {actions.map((action) => (
                <li key={action}>{action}</li>
              ))}
            </ul>
          </div>
        ) : null}
        <div>
          <p className="mb-1 text-sm font-medium">{s.impactTitle}</p>
          {impactRows.length > 0 ? (
            <dl className="grid gap-x-4 gap-y-1 text-sm sm:grid-cols-2">
              {impactRows.map((row) => (
                <div key={row.label} className="flex justify-between gap-3">
                  <dt className="text-muted-foreground">{row.label}</dt>
                  <dd className="font-medium">{row.value}</dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className="text-sm text-muted-foreground">
              {s.impactNoEstimate}
            </p>
          )}
          <p className="mt-1 text-xs text-muted-foreground">
            {s.impactAssumption.replace(
              '{rate}',
              rate <= 1 ? pct(rate) : `${Math.round(rate)}%`,
            )}
          </p>
          {basis ? (
            <p className="mt-1 text-xs text-muted-foreground">
              {s.evidenceBasis.replace('{basis}', basis)}
            </p>
          ) : null}
        </div>
        {canCreateTask ? (
          <div className="space-y-2">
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
                variant="outline"
                disabled={remMut.isPending}
                onClick={createRemediation}
              >
                {s.remediationFromBottleneck}
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              {s.remediationBottleneckNote}
            </p>
            {remError ? (
              <p className="text-sm text-destructive">{remError}</p>
            ) : null}
            {remResult ? (
              <div className="space-y-2 text-sm">
                <p>
                  {remResult.created
                    ? s.remediationCreated
                    : s.remediationExists}
                  {` · ${s.status}: ${statusLabel(remResult.status)}`}
                  {remResult.due_date
                    ? ` · ${s.remediationDue}: ${remResult.due_date}`
                    : ''}
                  {assigneeName
                    ? ` · ${s.remediationAssignee}: ${assigneeName}`
                    : ''}
                </p>
                <Button asChild variant="outline" size="sm">
                  <Link to="/app/recommendations">
                    {s.viewRecommendations}
                  </Link>
                </Button>
              </div>
            ) : null}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">{s.noTaskNote}</p>
        )}
        <div>
          <p className="mb-1 text-sm font-medium">{s.measureTitle}</p>
          <p className="text-sm text-muted-foreground">{measure}</p>
        </div>
      </li>
    )
  }

  if (!overview.premium_enabled) {
    return (
      <>
        <Card className="mb-3">
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              {s.prepTitle}
              <Badge variant="outline">{s.locked}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            <p className="text-sm text-muted-foreground">{s.prepNote}</p>
            {trackingBlock}
            <div className="space-y-3 border-t pt-4">
              <h3 className="font-medium">{s.prepStandardTitle}</h3>
              {lockedCard()}
            </div>
          </CardContent>
        </Card>
        {analysisTabBar}
        <Card
          className="mb-3"
          role="tabpanel"
          id={`${analysisIdPrefix}-panel-${analysisTab}`}
          aria-labelledby={`${analysisIdPrefix}-tab-${analysisTab}`}
        >
          <CardHeader>
            <CardTitle className="flex flex-wrap items-center gap-2">
              {analysisTab === 'current' ? s.currentTitle : s.solutionsTitle}
              <Badge variant="outline">{s.locked}</Badge>
            </CardTitle>
          </CardHeader>
          <CardContent>{lockedSection}</CardContent>
        </Card>
      </>
    )
  }

  const declaredStandardCount = overview.step_configs.filter(
    (c) => c.is_standard,
  ).length

  return (
    <>
      <Card className="mb-3">
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2">
            {s.prepTitle}
            <Badge variant="success">{s.unlocked}</Badge>
          </CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">{s.prepNote}</p>
          {trackingBlock}
          <div className="space-y-4 border-t pt-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="font-medium">{s.prepStandardTitle}</h3>
              <Button
                type="button"
                variant="outline"
                size="sm"
                aria-expanded={standardOpen}
                onClick={() => setStandardOpenOverride(!standardOpen)}
              >
                {standardOpen ? s.collapseStandard : s.editStandard}
                <ChevronDown
                  className={`h-4 w-4 transition-transform ${standardOpen ? 'rotate-180' : ''}`}
                  aria-hidden
                />
              </Button>
            </div>
            <p className="text-sm text-muted-foreground">
              {declaredStandardCount > 0
                ? s.standardDeclared.replace(
                    '{count}',
                    String(declaredStandardCount),
                  )
                : s.standardNotDeclared}
            </p>
            {standardOpen ? (
              <>
                <p className="text-sm text-muted-foreground">
                  {s.prepStandardNote}
                </p>
                {features.step_config ? (
                  <>
                    {csvBlock}
                    <>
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
                              {row.activity && act(row.activity) !== row.activity ? (
                                <p className="text-xs text-muted-foreground">
                                  {s.activityLocalName.replace('{name}', act(row.activity))}
                                </p>
                              ) : null}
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
                    </>
                  </>
                ) : (
                  lockedCard()
                )}
              </>
            ) : null}
          </div>
        </CardContent>
      </Card>

      {analysisTabBar}

      {analysisTab === 'current' ? (
      <Card
        className="mb-3"
        role="tabpanel"
        id={`${analysisIdPrefix}-panel-current`}
        aria-labelledby={`${analysisIdPrefix}-tab-current`}
      >
        <CardHeader>
          <div className="flex flex-wrap items-center justify-between gap-3">
            <CardTitle>{s.currentTitle}</CardTitle>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={analyzing}
              onClick={() => void runComparisonAnalysis()}
            >
              {analyzing ? s.analyzing : s.refreshAnalysis}
            </Button>
          </div>
        </CardHeader>
        <CardContent className="space-y-5">
          <p className="text-sm text-muted-foreground">{s.currentNote}</p>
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
          {alertInfo ? (
          <div className="flex flex-wrap items-center gap-3">
            {alertInfo?.openCount !== null &&
            alertInfo?.openCount !== undefined ? (
              <span className="text-sm text-muted-foreground">
                {s.alertCountLine.replace(
                  '{count}',
                  String(alertInfo.openCount),
                )}
              </span>
            ) : null}
            {alertInfo?.failed ? (
              <span className="text-sm text-muted-foreground">
                {s.alertEvalFailed}
              </span>
            ) : null}
          </div>
          ) : null}
          {comparisonQ.isLoading ? (
            <p className="text-sm text-muted-foreground">
              {s.comparisonLoading}
            </p>
          ) : comparisonQ.isError || !comparison ? (
            <ErrorState
              message={s.comparisonFailed}
              onRetry={() => void comparisonQ.refetch()}
            />
          ) : (
            <>
              <div>
                <p className="text-sm font-medium text-muted-foreground">
                  {s.conclusionTitle}
                </p>
                <p className="text-base font-semibold">{conclusion}</p>
              </div>
              <dl className="grid grid-cols-2 gap-3 text-sm md:grid-cols-5">
                {summaryMetrics.map((metric) => (
                  <div key={metric.label} className="rounded-md border p-3">
                    <dt className="text-muted-foreground">{metric.label}</dt>
                    <dd className="text-lg font-semibold">{metric.value}</dd>
                  </div>
                ))}
              </dl>
              <div className="grid gap-4 lg:grid-cols-2">
                <div className="min-w-0">
                  <h3 className="mb-2 font-medium">{s.standardFlowTitle}</h3>
                  {!comparison.has_standard_process ? (
                    <EmptyState message={s.noStandardBody} />
                  ) : (
                    <ol className="space-y-1">
                      {[...comparison.standard_steps]
                        .sort((a, b) => a.sort_order - b.sort_order)
                        .map((step, i, arr) => (
                          <li key={step.activity}>
                            <div
                              className={`rounded-md border p-3 ${
                                comparison.has_event_data &&
                                !actualActivities.has(step.activity)
                                  ? 'border-amber-500/60 bg-amber-500/5'
                                  : ''
                              }`}
                            >
                              <p className="flex flex-wrap items-center gap-2 font-medium">
                                {i + 1}. {act(step.activity)}
                                {comparison.has_event_data &&
                                !actualActivities.has(step.activity) ? (
                                  <Badge variant="warning">
                                    {s.badgeNotInActual}
                                  </Badge>
                                ) : null}
                              </p>
                              <p className="mt-1 text-sm text-muted-foreground">
                                {s.slaMinutes}:{' '}
                                {step.sla_minutes === null
                                  ? '—'
                                  : fmtDuration(step.sla_minutes * 60, lang)}
                                {' · '}
                                {s.costPerCase}:{' '}
                                {step.cost_per_case === null
                                  ? '—'
                                  : fmtVnd(Math.round(step.cost_per_case))}
                                {' · '}
                                {s.owner}:{' '}
                                {ownerName(step.owner_user_id) ?? s.noOwner}
                              </p>
                            </div>
                            {i < arr.length - 1 ? (
                              <ArrowDown
                                className="mx-auto my-0.5 h-4 w-4 text-muted-foreground"
                                aria-hidden
                              />
                            ) : null}
                          </li>
                        ))}
                    </ol>
                  )}
                </div>
                <div className="min-w-0">
                  <h3 className="mb-2 font-medium">{s.actualFlowTitle}</h3>
                  {!comparison.has_event_data ? (
                    <EmptyState message={s.noEventsBody} />
                  ) : (
                    <>
                      <ol className="space-y-1">
                        {comparison.actual_steps.map((step, i, arr) => (
                          <li key={step.activity}>
                            <div
                              className={`rounded-md border p-3 ${
                                darkIssueActivities.has(step.activity)
                                  ? 'border-destructive/60 bg-destructive/5'
                                  : !step.is_standard
                                    ? 'border-amber-500/60 bg-amber-500/5'
                                    : ''
                              }`}
                            >
                              <p className="flex flex-wrap items-center gap-2 font-medium">
                                {act(step.activity)}
                                {!step.is_standard ? (
                                  <Badge variant="warning">
                                    {s.badgeUnexpected}
                                  </Badge>
                                ) : null}
                                {darkIssueActivities.has(step.activity) ? (
                                  <Badge variant="destructive">
                                    {s.badgeDarkIssue}
                                  </Badge>
                                ) : null}
                              </p>
                              <p className="mt-1 text-sm text-muted-foreground">
                                {s.casesReachedShort.replace(
                                  '{count}',
                                  String(step.cases_reached),
                                )}
                                {' · '}
                                {s.droppedAfterShort
                                  .replace(
                                    '{count}',
                                    String(step.cases_dropped_after),
                                  )
                                  .replace('{rate}', pct(step.drop_rate_after))}
                                {step.median_wait_into_seconds !== null
                                  ? ` · ${s.medianWaitInto.replace(
                                      '{duration}',
                                      fmtDuration(
                                        step.median_wait_into_seconds,
                                        lang,
                                      ),
                                    )}`
                                  : ''}
                              </p>
                            </div>
                            {i < arr.length - 1 ? (
                              <ArrowDown
                                className="mx-auto my-0.5 h-4 w-4 text-muted-foreground"
                                aria-hidden
                              />
                            ) : null}
                          </li>
                        ))}
                      </ol>
                      {comparison.transitions.length > 0 ? (
                        <div className="mt-4">
                          <h4 className="mb-2 text-sm font-medium">
                            {s.transitionsTitle}
                          </h4>
                          <ul className="space-y-2">
                            {comparison.transitions.map((tr) => {
                              const isBottleneck = bottleneckTransitions.has(
                                `${tr.from_activity}→${tr.to_activity}`,
                              )
                              return (
                                <li
                                  key={`${tr.from_activity}→${tr.to_activity}`}
                                  className={`rounded-md border p-3 text-sm ${
                                    tr.is_backward || tr.is_repeat
                                      ? 'border-amber-500/60 bg-amber-500/5'
                                      : isBottleneck
                                        ? 'border-destructive/60 bg-destructive/5'
                                        : ''
                                  }`}
                                >
                                  <p className="flex flex-wrap items-center gap-2 font-medium">
                                    {act(tr.from_activity)} →{' '}
                                    {act(tr.to_activity)}
                                    {isBottleneck ? (
                                      <Badge variant="destructive">
                                        {s.badgeBottleneck}
                                      </Badge>
                                    ) : null}
                                    {tr.is_backward ? (
                                      <Badge variant="warning">
                                        {s.badgeBackward}
                                      </Badge>
                                    ) : null}
                                    {tr.is_repeat ? (
                                      <Badge variant="warning">
                                        {s.badgeRepeat}
                                      </Badge>
                                    ) : null}
                                    {!tr.is_standard_transition &&
                                    !tr.is_backward &&
                                    !tr.is_repeat ? (
                                      <Badge variant="outline">
                                        {s.badgeNonStandardTransition}
                                      </Badge>
                                    ) : null}
                                  </p>
                                  <p className="mt-1 text-muted-foreground">
                                    {s.transitionMeta
                                      .replace('{count}', String(tr.count))
                                      .replace(
                                        '{median}',
                                        fmtDuration(
                                          tr.median_wait_seconds,
                                          lang,
                                        ),
                                      )
                                      .replace(
                                        '{share}',
                                        pct(tr.share_of_total_wait),
                                      )}
                                  </p>
                                </li>
                              )
                            })}
                          </ul>
                        </div>
                      ) : null}
                    </>
                  )}
                </div>
              </div>
              <div>
                <h3 className="font-medium">{s.issuesStateTitle}</h3>
                <p className="mb-3 mt-1 text-sm text-muted-foreground">
                  {s.issuesStateNote}
                </p>
                {comparison.issues.length === 0 ? (
                  <EmptyState message={s.noIssues} />
                ) : (
                  <ul className="space-y-3">
                    {comparison.issues.map(issueStateCard)}
                  </ul>
                )}
              </div>
            </>
          )}
        </CardContent>
      </Card>
      ) : (
      <Card
        className="mb-3"
        role="tabpanel"
        id={`${analysisIdPrefix}-panel-solutions`}
        aria-labelledby={`${analysisIdPrefix}-tab-solutions`}
      >
        <CardHeader>
          <CardTitle>{s.solutionsTitle}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">{s.solutionsNote}</p>
          {comparisonQ.isLoading ? (
            <p className="text-sm text-muted-foreground">
              {s.comparisonLoading}
            </p>
          ) : comparisonQ.isError || !comparison ? (
            <ErrorState
              message={s.comparisonFailed}
              onRetry={() => void comparisonQ.refetch()}
            />
          ) : !comparison.has_standard_process ||
            !comparison.has_event_data ? (
            <EmptyState message={s.solutionsMissing} />
          ) : comparison.issues.length === 0 ? (
            <EmptyState message={s.noSolutions} />
          ) : (
            <ul className="space-y-3">
              {comparison.issues.map(solutionCard)}
            </ul>
          )}
        </CardContent>
      </Card>
      )}
    </>
  )
}
