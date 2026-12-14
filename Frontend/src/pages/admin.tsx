import { Fragment, useState, type ReactNode } from 'react'
import { ChevronDown, ChevronRight } from 'lucide-react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { adminApi, api, toApiError } from '@/lib/api'
import { useAuth } from '@/lib/auth'
import { useLang } from '@/lib/i18n'
import { processMiningPremiumLabel } from '@/lib/processMiningLevel'
import { categoryLabel, severityLabel } from '@/lib/findingLabels'
import type {
  AdminActionLogEntry,
  AdminCustomerDetail,
  AdminOrgActivity,
  AdminOrganization,
  AdminPlan,
  AdminSubscription,
  AdminUser,
} from '@/lib/types'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  fmtDate,
  fmtVnd,
  statusVariant,
} from '@/components/common'
import { Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { DateField } from '@/components/DateField'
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

const STRINGS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    title: 'Quản trị nền tảng',
    desc: 'Quản lý toàn bộ nền tảng TrustCheckout: người dùng, tổ chức, gói, thanh toán và sức khỏe hệ thống. Chỉ quản trị nền tảng mới thấy trang này.',
    notAdmin:
      'Trang này chỉ dành cho quản trị nền tảng. Quyền trong tổ chức (Owner/Admin) không phải là quyền quản trị nền tảng.',
    tabOverview: 'Tổng quan',
    tabUsers: 'Người dùng',
    tabOrgs: 'Tổ chức',
    tabBilling: 'Gói & thanh toán',
    tabPlans: 'Gói dịch vụ',
    tabHealth: 'Sức khỏe & nhật ký',
    users: 'Người dùng',
    verifiedUsers: 'Đã xác minh email',
    platformAdmins: 'Quản trị nền tảng',
    organizations: 'Tổ chức',
    websites: 'Website',
    completedDarkPatternScans: 'Lượt quét dark pattern đã hoàn thành',
    findings: 'Phát hiện',
    activeSubsByPlan: 'Gói đang hoạt động theo gói',
    ordersByStatus: 'Đơn thanh toán theo trạng thái',
    name: 'Tên',
    email: 'Email',
    provider: 'Đăng nhập bằng',
    verified: 'Đã xác minh',
    admin: 'Quản trị nền tảng',
    active: 'Đang hoạt động',
    createdAt: 'Ngày tạo',
    organizationsOfUser: 'Tổ chức của người dùng',
    role: 'Vai trò',
    plan: 'Gói',
    subscription: 'Gói đăng ký',
    noUsers: 'Chưa có người dùng nào.',
    noOrgs: 'Chưa có tổ chức nào.',
    slug: 'Slug',
    members: 'Thành viên',
    websitesCount: 'Website',
    subscriptionStatus: 'Trạng thái gói',
    endAt: 'Hết hạn',
    memberList: 'Thành viên',
    expandOrg: 'Xem chi tiết tổ chức',
    collapseOrg: 'Thu gọn chi tiết tổ chức',
    websiteList: 'Website',
    usage: 'Mức sử dụng',
    websitesUsed: 'Website đã dùng',
    browserScansThisMonth: 'Quét trình duyệt tháng này',
    noSubs:
      'Chưa có gói đăng ký trả phí nào — các tổ chức chưa mua gói đang dùng gói Free mặc định.',
    noOrders: 'Chưa có đơn thanh toán nào trong hệ thống.',
    orgsOnFree:
      'tổ chức chưa từng đăng ký gói trả phí, đang dùng gói Free mặc định.',
    createdBy: 'Người tạo',
    organizationsCreated: 'Tổ chức đã tạo',
    unknownCreator: 'Tổ chức cũ',
    creatorAccountDeleted: 'đã xóa tài khoản',
    expandUser: 'Xem tổ chức người dùng đã tạo',
    collapseUser: 'Thu gọn tổ chức người dùng đã tạo',
    deleteOrg: 'Xóa tổ chức',
    deleteOrgConfirm:
      'Xóa tổ chức “{name}”? Mọi dữ liệu trong tổ chức — website, kiểm toán, phát hiện, dữ liệu, báo cáo — sẽ bị xóa vĩnh viễn, không thể hoàn tác. Tổ chức còn lịch sử thanh toán đã trả thì không xóa được.',
    orgDeleted: 'Đã xóa tổ chức.',
    deleteOrgPaidOrders:
      'Không thể xóa tổ chức “{name}” vì tổ chức đã có đơn thanh toán đã trả. Lịch sử thanh toán phải được giữ lại. Nếu cần xóa người dùng là Chủ tổ chức duy nhất, hãy cấp thêm một Chủ tổ chức ở phần Thành viên bên dưới trước.',
    deleteOrgActivePaidSub:
      'Không thể xóa tổ chức “{name}” vì tổ chức đang có gói trả phí còn hiệu lực. Lịch sử thanh toán phải được giữ lại. Nếu cần xóa người dùng là Chủ tổ chức duy nhất, hãy cấp thêm một Chủ tổ chức ở phần Thành viên bên dưới trước.',
    grantOwner: 'Cấp quyền Chủ tổ chức',
    transferCreator: 'Chuyển quyền người tạo',
    transferCreatorConfirm:
      'Chuyển quyền người tạo của tổ chức "{org}" cho {email}? Tổ chức sẽ được gom dưới người này và người này thành Chủ tổ chức.',
    transferCreatorSaved: 'Đã chuyển quyền người tạo cho {email}.',
    grantOwnerNote:
      'Cấp vai trò Chủ tổ chức cho một tài khoản đã có trên TrustCheckout bằng email. Nếu người đó chưa là thành viên, hệ thống sẽ thêm họ vào tổ chức với vai trò Chủ tổ chức; nếu đã là thành viên, vai trò của họ sẽ được nâng lên Chủ tổ chức.',
    grantOwnerEmail: 'Email người nhận quyền Chủ tổ chức',
    grantOwnerConfirm:
      'Cấp quyền Chủ tổ chức của “{org}” cho {email}? Đây là quyền cao nhất trong tổ chức.',
    grantOwnerSaved: 'Đã cấp quyền Chủ tổ chức cho {email}.',
    grantOwnerAlready: '{email} đã là Chủ tổ chức.',
    grantOwnerUserNotFound:
      'Chưa có tài khoản TrustCheckout với email này. Người đó cần đăng ký trước.',
    roleOwner: 'Chủ tổ chức',
    roleAdmin: 'Quản trị viên',
    roleViewer: 'Người xem',
    roleAnalyst: 'Nhà phân tích',
    errGeneric: 'Đã xảy ra lỗi. Vui lòng thử lại.',
    errValidation: 'Dữ liệu gửi lên chưa hợp lệ. Vui lòng kiểm tra lại các trường.',
    errTimeout: 'Yêu cầu quá thời gian chờ — máy chủ không phản hồi trong 15 giây.',
    errEmailExists: 'Đã có tài khoản với email này.',
    errUserNotFound: 'Không tìm thấy người dùng.',
    errOrgNotFound: 'Không tìm thấy tổ chức.',
    errPlanNotFound: 'Không tìm thấy gói dịch vụ.',
    errSubNotFound: 'Không tìm thấy gói đăng ký.',
    errPlanCodeExists: 'Đã có gói với mã “{code}”.',
    errDeletePlanSeeded:
      'Không thể xóa gói {name}: gói mặc định (Free / Starter / Growth / Enterprise) không xóa được.',
    errDeletePlanSubs:
      'Không thể xóa gói {name} vì đã có gói đăng ký dùng gói này. Lịch sử thanh toán phải được giữ lại.',
    errDeletePlanOrders:
      'Không thể xóa gói {name} vì đã có đơn thanh toán dùng gói này. Lịch sử thanh toán phải được giữ lại.',
    errFreePlanNoSub:
      'Gói Free không cần gói đăng ký — đây là gói mặc định.',
    errUnknownBillingPeriod: 'Kỳ thanh toán không hợp lệ: {value}.',
    errEndAtFuture: 'Ngày hết hạn phải ở tương lai.',
    errOnlyActiveSubEdit: 'Chỉ sửa được gói đăng ký đang hoạt động.',
    errOnlyActiveSubCancel: 'Chỉ hủy được gói đăng ký đang hoạt động.',
    errUnknownPlan: 'Không tìm thấy gói: {code}.',
    errOrgLimit:
      'Đã đạt giới hạn tổ chức của gói {plan} ({used}/{limit}). Hãy nâng gói để tạo thêm tổ chức.',
    all: 'Tất cả',
    order: 'Đơn hàng',
    amount: 'Số tiền',
    txnRef: 'Mã giao dịch',
    paidAt: 'Đã thanh toán lúc',
    editPlan: 'Sửa gói',
    price: 'Giá/tháng (VND)',
    maxOrgs: 'Số tổ chức tối đa (để trống = không giới hạn)',
    description: 'Mô tả',
    savePlan: 'Lưu gói',
    saving: 'Đang lưu…',
    planNote:
      'Sửa gói chỉ đổi định nghĩa của gói (giá/giới hạn cho lượt mua mới). Các gói đăng ký đang có giữ nguyên trạng thái và thời hạn.',
    planSaved: 'Đã lưu gói.',
    health: 'Sức khỏe hệ thống',
    api: 'API',
    database: 'Cơ sở dữ liệu',
    redis: 'Redis / hàng đợi kiểm toán',
    alembicHead: 'Migration hiện tại',
    checkedAt: 'Thời điểm kiểm tra',
    healthOk: 'Bình thường',
    healthRunning: 'Đang hoạt động',
    healthDegraded: 'Suy giảm',
    healthDown: 'Mất kết nối',
    healthDisabled: 'Không bật trong môi trường này',
    healthUnknown: 'Không rõ',
    technicalDetail: 'Chi tiết kỹ thuật',
    activityLog: 'Nhật ký thao tác quản trị',
    actor: 'Người thực hiện',
    action: 'Hành động',
    entity: 'Đối tượng',
    noActivity: 'Chưa có thao tác quản trị nào được ghi.',
    // Admin action log labels + change detail (batch 26.75).
    logUnknownActor: 'Không rõ người thực hiện',
    logExpandDetail: 'Xem chi tiết thay đổi',
    logCollapseDetail: 'Thu gọn chi tiết thay đổi',
    logActionUnknown: 'Thao tác quản trị khác',
    logPlanCreated: 'Đã tạo gói dịch vụ',
    logPlanUpdated: 'Đã sửa gói dịch vụ',
    logPlanDeleted: 'Đã xóa gói dịch vụ',
    logPlanHidden: 'Đã ẩn gói dịch vụ',
    logPlanUnhidden: 'Đã hiện lại gói dịch vụ',
    logSubscriptionAssigned: 'Đã gán gói đăng ký',
    logSubscriptionUpdated: 'Đã sửa gói đăng ký',
    logSubscriptionCancelled: 'Đã hủy gói đăng ký',
    logUserCreated: 'Đã tạo người dùng',
    logUserUpdated: 'Đã sửa người dùng',
    logUserDeleted: 'Đã xóa người dùng',
    logUserLocked: 'Đã khóa người dùng',
    logUserUnlocked: 'Đã mở khóa người dùng',
    logPlatformAdminGranted: 'Đã cấp quyền quản trị nền tảng',
    logPlatformAdminRevoked: 'Đã thu hồi quyền quản trị nền tảng',
    logOrganizationDeleted: 'Đã xóa tổ chức',
    logOrganizationOwnerGranted: 'Đã cấp quyền Chủ tổ chức',
    logOrganizationCreatorTransferred: 'Đã chuyển quyền người tạo tổ chức',
    logResult: 'Kết quả',
    logNoChanges: 'Không có trường nào thay đổi trong lần lưu này.',
    logEmptyValue: '(trống)',
    logUnlimited: 'Không giới hạn',
    logYes: 'Có',
    logNo: 'Không',
    logNotMember: 'Chưa là thành viên',
    logRecipient: 'Người nhận quyền',
    logSource: 'Nguồn',
    logAdminAssignedSource: 'Quản trị viên gán trực tiếp, không qua đơn thanh toán',
    logPreviousSubscription: 'Gói trước đó',
    logSuperseded: 'Gói trả phí đang hoạt động trước đó đã chuyển thành đã thay thế',
    logUnknownPlan: 'Không rõ gói',
    logPriceMonthly: 'Giá hàng tháng',
    logPriceYearly: 'Giá hàng năm',
    logBrowserScans: 'Lượt quét trình duyệt/tháng',
    logMaxOrganizations: 'Số tổ chức tối đa',
    logFeatured: 'Nhãn đáng giá nhất',
    logFeatures: 'Tính năng',
    logEffectUserCreated:
      'Tài khoản được tạo đã xác minh, đang hoạt động và chưa thuộc tổ chức nào tại thời điểm tạo.',
    logEffectUserDeleted:
      'Tài khoản và tư cách thành viên đã bị xóa; nhật ký giữ lại tên và email tại thời điểm xóa.',
    logEffectUserLocked: 'Tài khoản không đăng nhập được nữa; dữ liệu vẫn được giữ lại.',
    logEffectUserUnlocked: 'Tài khoản có thể đăng nhập lại.',
    logEffectAdminGranted: 'Tài khoản có quyền quản trị toàn bộ nền tảng.',
    logEffectAdminRevoked:
      'Tài khoản không còn quyền quản trị nền tảng; vai trò trong từng tổ chức không đổi.',
    logEffectOrgDeleted:
      'Tổ chức và dữ liệu của tổ chức đã bị xóa vĩnh viễn; dòng nhật ký này vẫn được giữ lại.',
    logEffectPlanCreated: 'Gói mới đã xuất hiện trong danh sách gói dịch vụ.',
    logEffectPlanDeleted:
      'Định nghĩa gói đã bị xóa; hệ thống chỉ cho xóa gói tự tạo chưa từng có gói đăng ký hay đơn hàng.',
    logEffectPlanHidden:
      'Gói không còn được mua hoặc gán mới; gói đăng ký hiện có vẫn dùng đến hết hạn và lịch sử thanh toán được giữ lại.',
    logEffectPlanUnhidden: 'Gói xuất hiện lại và có thể được mua hoặc gán mới.',
    logEffectSubCancelled:
      'Gói trả phí dừng ngay và tổ chức trở về Free; lịch sử gói vẫn được giữ lại.',
    logEffectEmailReset:
      'Email mới phải được xác minh lại trước khi đăng nhập bằng email và mật khẩu.',
    prev: 'Trước',
    next: 'Sau',
    pageOf: 'Trang',
    selectPlan: 'Chọn gói để sửa',
    detail: 'Chi tiết',
    noData: 'Chưa có dữ liệu.',
    status: 'Trạng thái',
    actions: 'Thao tác',
    addUser: 'Thêm người dùng',
    password: 'Mật khẩu',
    createUser: 'Tạo người dùng',
    creating: 'Đang tạo…',
    cancel: 'Hủy',
    lock: 'Khóa',
    unlock: 'Mở khóa',
    grantAdmin: 'Cấp quyền quản trị',
    revokeAdmin: 'Thu hồi quyền quản trị',
    deleteUser: 'Xóa người dùng',
    deleteConfirm:
      'Xóa người dùng này? Tài khoản và tư cách thành viên của họ sẽ bị xóa, không thể hoàn tác.',
    editUser: 'Sửa người dùng',
    saveUser: 'Lưu người dùng',
    userCreated: 'Đã tạo người dùng.',
    userSaved: 'Đã lưu người dùng.',
    userDeleted: 'Đã xóa người dùng.',
    emailResetNote:
      'Đổi email sẽ đặt lại trạng thái xác minh — người dùng phải xác minh địa chỉ mới trước khi đăng nhập lại.',
    selfAction: 'Không thể tự thay đổi tài khoản của mình.',
    deleteSoleOwner:
      'Không thể xóa người dùng này vì họ là Chủ tổ chức duy nhất của {names}. Hãy mở từng tổ chức trong tab Tổ chức và cấp thêm một Chủ tổ chức ở phần Thành viên trước.',
    deleteSelf: 'Không thể tự xóa tài khoản của mình.',
    deleteLastPlatformAdmin: 'Không thể xóa quản trị viên nền tảng cuối cùng.',
    lockSelf: 'Không thể tự khóa tài khoản của mình.',
    changeOwnPlatformAdmin: 'Không thể tự thay đổi quyền quản trị nền tảng của mình.',
    revokeLastPlatformAdmin:
      'Không thể thu hồi quyền của quản trị viên nền tảng cuối cùng.',
    you: 'Bạn',
    priceYearly: 'Giá/năm (VND)',
    newUserNote:
      'Tài khoản được tạo đã xác minh và đang hoạt động, chưa thuộc tổ chức nào — người dùng tự tạo tổ chức khi đăng nhập lần đầu.',
    addPlan: 'Thêm gói',
    planCode: 'Mã gói (chữ thường, số, - / _; không đổi được sau khi tạo)',
    planName: 'Tên gói',
    features: 'Tính năng (mỗi dòng một tính năng)',
    maxBrowserScans: 'Số lần quét trình duyệt/tháng (để trống = không giới hạn)',
    processMiningPremium: 'Tính năng cao cấp Khai phá quy trình',
    premiumActivated: 'Đã kích hoạt',
    premiumNotActivated: 'Chưa kích hoạt',
    deletePlan: 'Xóa gói',
    deletePlanConfirm:
      'Xóa gói “{name}”? Chỉ xóa được gói do quản trị tạo và chưa từng có gói đăng ký hay đơn thanh toán nào.',
    planCreated: 'Đã tạo gói.',
    planDeleted: 'Đã xóa gói.',
    // Hide / unhide a plan (batch 26.68).
    hidePlan: 'Ẩn gói',
    unhidePlan: 'Hiện lại gói',
    hidePlanConfirm:
      'Ẩn gói “{name}”? Gói sẽ biến mất khỏi trang giá và không thể mua hay gán mới, nhưng gói đăng ký hiện có vẫn dùng đến hết hạn và lịch sử thanh toán được giữ lại.',
    unhidePlanConfirm:
      'Hiện lại gói “{name}”? Gói sẽ xuất hiện lại trên trang giá và có thể mua hay gán mới.',
    planHidden: 'Đã ẩn gói {name}.',
    planUnhidden: 'Đã hiện lại gói {name}.',
    hiddenBadge: 'Đã ẩn',
    errHideFreePlan: 'Không thể ẩn gói Free: đây là gói mặc định.',
    errPlanHiddenPurchase: 'Gói {name} đã ẩn nên không thể mua nữa.',
    errPlanHiddenAssign: 'Gói {name} đã ẩn nên không thể gán mới.',
    seededPlanNote:
      'Gói mặc định (Free / Starter / Growth / Enterprise) không xóa được.',
    featuredPlan: 'Đáng giá nhất',
    setFeatured: 'Chọn đáng giá nhất',
    featuredSuggestion:
      'Đề xuất đáng giá nhất: {name} — tỷ lệ lượt quét/tháng trên giá tháng tốt nhất trong các gói trả phí (gói không giới hạn lượt quét xếp trên gói giới hạn, so theo giá).',
    useSuggestion: 'Dùng đề xuất này',
    featuredSaved: 'Đã chọn gói đáng giá nhất.',
    assignPlan: 'Gán gói',
    assignPlanNote:
      'Gán gói cho tổ chức mà không cần thanh toán. Gói đăng ký đang hoạt động (nếu có) sẽ chuyển thành đã thay thế. Gói Free là mặc định, không cần gán.',
    planAssigned: 'Đã gán gói.',
    planAssignedToOrg: 'Đã gán gói {plan} cho tổ chức “{name}”.',
    assignExistingOrgNote:
      'Gán gói trực tiếp cho tổ chức đã có — dùng khi tổ chức gặp lỗi mua gói. Không cần thanh toán; gói đang hoạt động (nếu có) sẽ chuyển thành đã thay thế.',
    createOrgWithPlan: 'Tạo tổ chức & gán gói',
    createOrgWithPlanNote:
      'Tạo một tổ chức mới cho người dùng này và gán gói trả phí ngay trong một lần — không cần thanh toán. Người dùng trở thành Owner của tổ chức mới.',
    organizationName: 'Tên tổ chức',
    orgNameDefault: 'Tổ chức của {name}',
    orgWithPlanCreated: 'Đã tạo tổ chức “{name}” và gán gói {plan}.',
    editSubscription: 'Sửa gói đăng ký',
    newEndAt: 'Ngày hết hạn mới',
    billingPeriod: 'Kỳ thanh toán',
    monthly: 'Hàng tháng',
    yearly: 'Hàng năm',
    cancelSubscription: 'Hủy gói đăng ký',
    cancelSubConfirm:
      'Hủy gói đăng ký này ngay? Tổ chức sẽ trở về gói Free. Lịch sử gói vẫn được giữ lại.',
    subUpdated: 'Đã cập nhật gói đăng ký.',
    subCancelled: 'Đã hủy gói đăng ký.',
    saveSubscription: 'Lưu gói đăng ký',
    currentSubscription: 'Gói đăng ký hiện tại',
    noSubscription: 'Chưa có gói đăng ký trả phí — đang dùng gói Free mặc định.',
    customerDetail: 'Chi tiết khách hàng',
    showCustomerDetail: 'Xem chi tiết khách hàng',
    hideCustomerDetail: 'Ẩn chi tiết khách hàng',
    customerActivity: 'Hoạt động & kết quả',
    latestAudits: 'Kiểm toán gần nhất',
    latestFindings: 'Phát hiện gần nhất',
    latestTrs: 'TRS mới nhất',
    latestRecommendations: 'Đề xuất gần nhất',
    latestReports: 'Báo cáo gần nhất',
    journeySessions: 'Phiên hành trình',
    pmTraces: 'Luồng (trace) process mining',
    riskAssessments: 'Đánh giá rủi ro',
    auditsCount: 'Kiểm toán',
    findingsTotal: 'Tổng phát hiện',
    noTrs: 'Chưa có đánh giá TRS.',
    code: 'Mã',
  },
  en: {
    title: 'Platform admin',
    desc: 'Manage the whole TrustCheckout platform: users, organizations, plans, payments and system health. Only platform admins see this page.',
    notAdmin:
      'This page is for platform admins only. An organization role (Owner/Admin) is not a platform admin role.',
    tabOverview: 'Overview',
    tabUsers: 'Users',
    tabOrgs: 'Organizations',
    tabBilling: 'Plans & payments',
    tabPlans: 'Plans',
    tabHealth: 'Health & log',
    users: 'Users',
    verifiedUsers: 'Email verified',
    platformAdmins: 'Platform admins',
    organizations: 'Organizations',
    websites: 'Websites',
    completedDarkPatternScans: 'Completed dark-pattern scans',
    findings: 'Findings',
    activeSubsByPlan: 'Active subscriptions by plan',
    ordersByStatus: 'Payment orders by status',
    name: 'Name',
    email: 'Email',
    provider: 'Signed in with',
    verified: 'Verified',
    admin: 'Platform admin',
    active: 'Active',
    createdAt: 'Created',
    organizationsOfUser: "User's organizations",
    role: 'Role',
    plan: 'Plan',
    subscription: 'Subscription',
    noUsers: 'No users yet.',
    noOrgs: 'No organizations yet.',
    slug: 'Slug',
    members: 'Members',
    websitesCount: 'Websites',
    subscriptionStatus: 'Subscription status',
    endAt: 'Ends',
    memberList: 'Members',
    expandOrg: 'Expand organization details',
    collapseOrg: 'Collapse organization details',
    websiteList: 'Websites',
    usage: 'Usage',
    websitesUsed: 'Websites used',
    browserScansThisMonth: 'Browser scans this month',
    noSubs:
      'No paid subscriptions yet — organizations that have not bought a plan use the default Free plan.',
    noOrders: 'No payment orders in the system yet.',
    orgsOnFree:
      'organizations never had a paid subscription (currently on implicit Free).',
    createdBy: 'Created by',
    organizationsCreated: 'Organizations created',
    unknownCreator: 'Legacy organizations',
    creatorAccountDeleted: 'account deleted',
    expandUser: 'Expand organizations created by user',
    collapseUser: 'Collapse organizations created by user',
    deleteOrg: 'Delete organization',
    deleteOrgConfirm:
      'Delete organization "{name}"? Everything inside it — websites, audits, findings, datasets, reports — will be permanently deleted and cannot be undone. Organizations with paid billing history cannot be deleted.',
    orgDeleted: 'Organization deleted.',
    deleteOrgPaidOrders:
      'Cannot delete organization "{name}" because it has paid payment orders. Billing history must be preserved. To delete a sole-Owner user, grant another Owner in the Members section below first.',
    deleteOrgActivePaidSub:
      'Cannot delete organization "{name}" because it has an active paid subscription. Billing history must be preserved. To delete a sole-Owner user, grant another Owner in the Members section below first.',
    grantOwner: 'Grant Owner',
    transferCreator: 'Transfer creator',
    transferCreatorConfirm:
      'Transfer the recorded creator of "{org}" to {email}? The organization will be grouped under this person and they become an Owner.',
    transferCreatorSaved: 'Transferred creator to {email}.',
    grantOwnerNote:
      'Grant the Owner role to an existing TrustCheckout account by email. If the person is not a member yet, they are added to the organization as Owner; if they already are a member, their role is promoted to Owner.',
    grantOwnerEmail: 'Email of the new Owner',
    grantOwnerConfirm:
      'Grant Owner of "{org}" to {email}? This is the highest role in the organization.',
    grantOwnerSaved: 'Granted Owner to {email}.',
    grantOwnerAlready: '{email} is already an Owner.',
    grantOwnerUserNotFound:
      'No TrustCheckout account exists for this email. The person must register first.',
    roleOwner: 'Owner',
    roleAdmin: 'Administrator',
    roleViewer: 'Viewer',
    roleAnalyst: 'Analyst',
    errGeneric: 'Something went wrong. Please try again.',
    errValidation: 'The submitted data is not valid. Please check the fields.',
    errTimeout: 'Request timed out — the server did not respond within 15 seconds.',
    errEmailExists: 'An account with this email already exists.',
    errUserNotFound: 'User not found.',
    errOrgNotFound: 'Organization not found.',
    errPlanNotFound: 'Plan not found.',
    errSubNotFound: 'Subscription not found.',
    errPlanCodeExists: 'A plan with code "{code}" already exists.',
    errDeletePlanSeeded:
      'Cannot delete the {name} plan: seeded plans (Free / Starter / Growth / Enterprise) cannot be deleted.',
    errDeletePlanSubs:
      'Cannot delete the {name} plan because it has subscriptions. Billing history must be preserved.',
    errDeletePlanOrders:
      'Cannot delete the {name} plan because it has payment orders. Billing history must be preserved.',
    errFreePlanNoSub: 'The Free plan needs no subscription — it is the default plan.',
    errUnknownBillingPeriod: 'Unknown billing period: {value}.',
    errEndAtFuture: 'The end date must be in the future.',
    errOnlyActiveSubEdit: 'Only an active subscription can be edited.',
    errOnlyActiveSubCancel: 'Only an active subscription can be cancelled.',
    errUnknownPlan: 'Unknown plan: {code}.',
    errOrgLimit:
      'Organization limit reached for the {plan} plan ({used}/{limit}). Upgrade the plan to create more organizations.',
    all: 'All',
    order: 'Order',
    amount: 'Amount',
    txnRef: 'Transaction ref',
    paidAt: 'Paid at',
    editPlan: 'Edit plan',
    price: 'Price/month (VND)',
    maxOrgs: 'Max organizations (blank = unlimited)',
    description: 'Description',
    savePlan: 'Save plan',
    saving: 'Saving…',
    planNote:
      'Editing a plan only changes the plan definition (price/limits for new purchases). Existing subscriptions keep their status and period.',
    planSaved: 'Plan saved.',
    health: 'System health',
    api: 'API',
    database: 'Database',
    redis: 'Redis / audit queue',
    alembicHead: 'Current migration',
    checkedAt: 'Checked at',
    healthOk: 'Normal',
    healthRunning: 'Running',
    healthDegraded: 'Degraded',
    healthDown: 'Disconnected',
    healthDisabled: 'Not enabled in this environment',
    healthUnknown: 'Unknown',
    technicalDetail: 'Technical detail',
    activityLog: 'Admin action log',
    actor: 'Actor',
    action: 'Action',
    entity: 'Entity',
    noActivity: 'No admin actions recorded yet.',
    // Admin action log labels + change detail (batch 26.75).
    logUnknownActor: 'Unknown actor',
    logExpandDetail: 'Show change details',
    logCollapseDetail: 'Hide change details',
    logActionUnknown: 'Other admin action',
    logPlanCreated: 'Created a plan',
    logPlanUpdated: 'Updated a plan',
    logPlanDeleted: 'Deleted a plan',
    logPlanHidden: 'Hid a plan',
    logPlanUnhidden: 'Unhid a plan',
    logSubscriptionAssigned: 'Assigned a subscription',
    logSubscriptionUpdated: 'Updated a subscription',
    logSubscriptionCancelled: 'Cancelled a subscription',
    logUserCreated: 'Created a user',
    logUserUpdated: 'Updated a user',
    logUserDeleted: 'Deleted a user',
    logUserLocked: 'Locked a user',
    logUserUnlocked: 'Unlocked a user',
    logPlatformAdminGranted: 'Granted platform admin',
    logPlatformAdminRevoked: 'Revoked platform admin',
    logOrganizationDeleted: 'Deleted an organization',
    logOrganizationOwnerGranted: 'Granted organization Owner',
    logOrganizationCreatorTransferred: 'Transferred organization creator',
    logResult: 'Result',
    logNoChanges: 'No fields changed in this save.',
    logEmptyValue: '(empty)',
    logUnlimited: 'Unlimited',
    logYes: 'Yes',
    logNo: 'No',
    logNotMember: 'Not a member yet',
    logRecipient: 'Recipient',
    logSource: 'Source',
    logAdminAssignedSource: 'Assigned directly by an admin, with no payment order',
    logPreviousSubscription: 'Previous subscription',
    logSuperseded: 'The previously active paid subscription was superseded',
    logUnknownPlan: 'Unknown plan',
    logPriceMonthly: 'Monthly price',
    logPriceYearly: 'Yearly price',
    logBrowserScans: 'Browser scans/month',
    logMaxOrganizations: 'Max organizations',
    logFeatured: 'Best-value badge',
    logFeatures: 'Features',
    logEffectUserCreated:
      'The account was created verified and active, belonging to no organization at the time.',
    logEffectUserDeleted:
      'The account and its memberships were removed; the log keeps the name and email from the time of deletion.',
    logEffectUserLocked: 'The account can no longer sign in; its data is kept.',
    logEffectUserUnlocked: 'The account can sign in again.',
    logEffectAdminGranted: 'The account can administer the whole platform.',
    logEffectAdminRevoked:
      'The account no longer has platform-admin access; its role inside each organization is unchanged.',
    logEffectOrgDeleted:
      'The organization and its data were permanently deleted; this log entry is kept.',
    logEffectPlanCreated: 'The new plan appeared in the plan list.',
    logEffectPlanDeleted:
      'The plan definition was removed; only admin-created plans with no subscriptions or orders can be deleted.',
    logEffectPlanHidden:
      'The plan can no longer be bought or newly assigned; existing subscriptions run to their end date and billing history is kept.',
    logEffectPlanUnhidden: 'The plan is visible again and can be bought or newly assigned.',
    logEffectSubCancelled:
      'The paid subscription stopped immediately and the organization returned to Free; its history is kept.',
    logEffectEmailReset:
      'The new email must be verified again before signing in with email and password.',
    prev: 'Previous',
    next: 'Next',
    pageOf: 'Page',
    selectPlan: 'Pick a plan to edit',
    detail: 'Details',
    noData: 'No data yet.',
    status: 'Status',
    actions: 'Actions',
    addUser: 'Add user',
    password: 'Password',
    createUser: 'Create user',
    creating: 'Creating…',
    cancel: 'Cancel',
    lock: 'Lock',
    unlock: 'Unlock',
    grantAdmin: 'Grant admin',
    revokeAdmin: 'Revoke admin',
    deleteUser: 'Delete user',
    deleteConfirm:
      'Delete this user? Their account and memberships will be removed and cannot be undone.',
    editUser: 'Edit user',
    saveUser: 'Save user',
    userCreated: 'User created.',
    userSaved: 'User saved.',
    userDeleted: 'User deleted.',
    emailResetNote:
      'Changing the email resets verification — the user must verify the new address before signing in again.',
    selfAction: 'You cannot change your own account.',
    deleteSoleOwner:
      'Cannot delete this user because they are the sole Owner of {names}. Open each organization in the Organizations tab and grant another Owner in the Members section first.',
    deleteSelf: 'You cannot delete your own account.',
    deleteLastPlatformAdmin: 'Cannot delete the last platform admin.',
    lockSelf: 'You cannot lock your own account.',
    changeOwnPlatformAdmin: 'You cannot change your own platform-admin flag.',
    revokeLastPlatformAdmin: 'Cannot revoke the last platform admin.',
    you: 'You',
    priceYearly: 'Price/year (VND)',
    newUserNote:
      'The account is created verified and active, belonging to no organization yet — the user creates their org at first login.',
    addPlan: 'Add plan',
    planCode: 'Plan code (lowercase, digits, - / _; cannot change later)',
    planName: 'Plan name',
    features: 'Features (one per line)',
    maxBrowserScans: 'Browser scans/month (blank = unlimited)',
    processMiningPremium: 'Process Mining premium features',
    premiumActivated: 'Activated',
    premiumNotActivated: 'Not activated',
    deletePlan: 'Delete plan',
    deletePlanConfirm:
      'Delete plan "{name}"? Only admin-created plans with no subscriptions or payment orders can be deleted.',
    planCreated: 'Plan created.',
    planDeleted: 'Plan deleted.',
    // Hide / unhide a plan (batch 26.68).
    hidePlan: 'Hide plan',
    unhidePlan: 'Unhide plan',
    hidePlanConfirm:
      'Hide plan "{name}"? It will disappear from the pricing page and cannot be bought or assigned again, but existing subscriptions keep working until they end and payment history is preserved.',
    unhidePlanConfirm:
      'Unhide plan "{name}"? It will appear on the pricing page again and can be bought or assigned again.',
    planHidden: 'Hidden plan {name}.',
    planUnhidden: 'Unhidden plan {name}.',
    hiddenBadge: 'Hidden',
    errHideFreePlan: 'Cannot hide the Free plan: it is the default plan.',
    errPlanHiddenPurchase: 'The {name} plan is hidden and can no longer be bought.',
    errPlanHiddenAssign: 'The {name} plan is hidden and cannot be assigned.',
    seededPlanNote:
      'Built-in plans (Free / Starter / Growth / Enterprise) cannot be deleted.',
    featuredPlan: 'Best value',
    setFeatured: 'Set best value',
    featuredSuggestion:
      'Suggested best value: {name} — best browser scans/month per monthly price among paid plans (unlimited-scan plans rank above limited ones, compared by price).',
    useSuggestion: 'Use this suggestion',
    featuredSaved: 'Best-value plan updated.',
    assignPlan: 'Assign plan',
    assignPlanNote:
      'Assign a plan to the organization without payment. An active subscription (if any) becomes superseded. Free is the default — no need to assign it.',
    planAssigned: 'Plan assigned.',
    planAssignedToOrg: 'Assigned plan {plan} to organization "{name}".',
    assignExistingOrgNote:
      'Assign a plan directly to an existing organization — for when buying a plan failed. No payment needed; an active subscription (if any) becomes superseded.',
    createOrgWithPlan: 'Create organization & assign plan',
    createOrgWithPlanNote:
      'Create a new organization for this user and assign a paid plan in one step — no payment needed. The user becomes the Owner of the new organization.',
    organizationName: 'Organization name',
    orgNameDefault: 'Organization of {name}',
    orgWithPlanCreated:
      'Created organization "{name}" and assigned plan {plan}.',
    editSubscription: 'Edit subscription',
    newEndAt: 'New end date',
    billingPeriod: 'Billing period',
    monthly: 'Monthly',
    yearly: 'Yearly',
    cancelSubscription: 'Cancel subscription',
    cancelSubConfirm:
      'Cancel this subscription now? The organization goes back to the Free plan. Subscription history is kept.',
    subUpdated: 'Subscription updated.',
    subCancelled: 'Subscription cancelled.',
    saveSubscription: 'Save subscription',
    currentSubscription: 'Current subscription',
    noSubscription: 'No paid subscription — using the default Free plan.',
    customerDetail: 'Customer detail',
    showCustomerDetail: 'Show customer detail',
    hideCustomerDetail: 'Hide customer detail',
    customerActivity: 'Activity & results',
    latestAudits: 'Latest audits',
    latestFindings: 'Latest findings',
    latestTrs: 'Latest TRS',
    latestRecommendations: 'Latest recommendations',
    latestReports: 'Latest reports',
    journeySessions: 'Journey sessions',
    pmTraces: 'Process-mining traces',
    riskAssessments: 'Risk assessments',
    auditsCount: 'Audits',
    findingsTotal: 'Total findings',
    noTrs: 'No TRS assessment yet.',
    code: 'Code',
  },
}

type Tab = 'overview' | 'users' | 'orgs' | 'billing' | 'plans' | 'health'

function StatCard({ label, value }: { label: string; value: number }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle className="min-h-10 text-sm leading-5 font-medium text-muted-foreground">
          {label}
        </CardTitle>
      </CardHeader>
      <CardContent>
        <div className="text-2xl font-bold">{value}</div>
      </CardContent>
    </Card>
  )
}

/** Batch 26.73: backend health codes never reach the screen raw.
 * `running` is only for the API line ("Đang hoạt động"); every other
 * ok line reads "Bình thường". */
function healthStatusLabel(
  status: string,
  s: Record<string, string>,
  running = false,
): string {
  if (status === 'ok') return running ? s.healthRunning : s.healthOk
  if (status === 'degraded') return s.healthDegraded
  if (status === 'down') return s.healthDown
  if (status === 'disabled') return s.healthDisabled
  return s.healthUnknown
}

function healthStatusVariant(
  status: string,
): 'success' | 'warning' | 'destructive' | 'secondary' {
  if (status === 'ok') return 'success'
  if (status === 'degraded') return 'warning'
  if (status === 'down') return 'destructive'
  return 'secondary'
}

function Pager({
  page,
  pages,
  onPage,
  s,
}: {
  page: number
  pages: number
  onPage: (p: number) => void
  s: Record<string, string>
}) {
  return (
    <div className="mt-4 flex items-center gap-2">
      <Button
        variant="outline"
        size="sm"
        disabled={page <= 1}
        onClick={() => onPage(page - 1)}
      >
        {s.prev}
      </Button>
      <span className="text-sm text-muted-foreground">
        {s.pageOf} {page} / {pages}
      </span>
      <Button
        variant="outline"
        size="sm"
        disabled={page >= pages}
        onClick={() => onPage(page + 1)}
      >
        {s.next}
      </Button>
    </div>
  )
}

function CustomerActivity({
  activity,
  s,
  lang,
}: {
  activity: AdminOrgActivity
  s: Record<string, string>
  lang: 'vi' | 'en'
}) {
  return (
    <div className="space-y-3 text-sm">
      <p className="text-muted-foreground">
        {s.websites}: {activity.websites.count}
        {' · '}
        {s.auditsCount}: {activity.audits.count}
        {' · '}
        {s.findingsTotal}: {activity.findings.total}
        {' · '}
        {s.journeySessions}: {activity.journey.sessions}
        {' · '}
        {s.pmTraces}: {activity.process_mining.traces}
        {' · '}
        {s.riskAssessments}: {activity.risk_assessments.count}
      </p>
      <p>
        {s.latestTrs}:{' '}
        {activity.latest_trs ? (
          <>
            <span className="font-semibold">
              {activity.latest_trs.score ?? '—'}
            </span>
            {activity.latest_trs.band ? ` (${riskBandLabel(activity.latest_trs.band, lang)})` : ''}
            {' · '}
            {fmtDate(activity.latest_trs.computed_at)}
          </>
        ) : (
          <span className="text-muted-foreground">{s.noTrs}</span>
        )}
      </p>
      {activity.audits.latest.length > 0 ? (
        <div>
          <h4 className="mb-1 font-semibold">{s.latestAudits}</h4>
          <ul className="space-y-1 text-muted-foreground">
            {activity.audits.latest.map((a) => (
              <li key={a.id}>
                <Badge variant={statusVariant(a.status)}>{adminStatusLabel(a.status, lang)}</Badge>{' '}
                <span className="break-all">{a.start_url}</span>
                {' · '}
                {fmtDate(a.created_at)}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {activity.findings.latest.length > 0 ? (
        <div>
          <h4 className="mb-1 font-semibold">{s.latestFindings}</h4>
          <ul className="space-y-1 text-muted-foreground">
            {activity.findings.latest.map((f) => (
              <li key={f.id}>
                <Badge variant={statusVariant(f.severity)}>{severityLabel(f.severity, lang)}</Badge>{' '}
                {categoryLabel(f.category, lang)} — {f.title}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {activity.recommendations.latest.length > 0 ? (
        <div>
          <h4 className="mb-1 font-semibold">{s.latestRecommendations}</h4>
          <ul className="space-y-1 text-muted-foreground">
            {activity.recommendations.latest.map((r) => (
              <li key={r.id}>
                {r.title}
                {r.bps_score !== null && r.bps_score !== undefined
                  ? ` (BPS ${r.bps_score})`
                  : ''}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {activity.reports.latest.length > 0 ? (
        <div>
          <h4 className="mb-1 font-semibold">{s.latestReports}</h4>
          <ul className="space-y-1 text-muted-foreground">
            {activity.reports.latest.map((r) => (
              <li key={r.id}>
                {r.title} ({reportTypeLabel(r.report_type, lang)}) · {fmtDate(r.generated_at)}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  )
}


/** Localize a stored raw admin error at render time (batch
 *  26.66). Error state keeps the backend's raw English detail (or
 *  a `local:<field>` code for client-side validation), and this
 *  maps it through the CURRENT interface language — so switching
 *  language re-translates an error that is already on screen.
 *  Known business errors map to VI/EN copy; anything unknown
 *  falls back to a generic localized message instead of leaking
 *  the raw backend detail. Safe details (organization / plan
 *  names, codes) are preserved from the matched message. */
function localizeAdminError(
  message: string,
  strings: Record<string, string>,
): string {
  if (message.startsWith('local:')) {
    const field = message.slice('local:'.length)
    if (field === 'planCode') return strings.planCode
    if (field === 'planName') return `${strings.planName}: >= 1`
    const label = strings[field]
    return label ? `${label}: >= 0` : strings.errGeneric
  }
  const soleOwner = message.match(
    /^Cannot delete this user: they are the sole Owner of (.+)\. Add another Owner first\.$/,
  )
  if (soleOwner) return strings.deleteSoleOwner.replace('{names}', soleOwner[1])
  const paidOrders = message.match(
    /^Cannot delete organization (.+): it has paid payment orders\. Billing history must be preserved\.$/,
  )
  if (paidOrders) {
    return strings.deleteOrgPaidOrders.replace('{name}', paidOrders[1])
  }
  const activePaidSub = message.match(
    /^Cannot delete organization (.+): it has an active paid subscription\. Billing history must be preserved\.$/,
  )
  if (activePaidSub) {
    return strings.deleteOrgActivePaidSub.replace('{name}', activePaidSub[1])
  }
  const planCodeExists = message.match(/^A plan with code '(.+)' already exists$/)
  if (planCodeExists) {
    return strings.errPlanCodeExists.replace('{code}', planCodeExists[1])
  }
  const deletePlanSeeded = message.match(
    /^Cannot delete the (.+) plan: seeded plans \(Free \/ Starter \/ Growth \/ Enterprise\) cannot be deleted\.$/,
  )
  if (deletePlanSeeded) {
    return strings.errDeletePlanSeeded.replace('{name}', deletePlanSeeded[1])
  }
  const deletePlanSubs = message.match(
    /^Cannot delete the (.+) plan: it has subscriptions\. Billing history must be preserved\.$/,
  )
  if (deletePlanSubs) {
    return strings.errDeletePlanSubs.replace('{name}', deletePlanSubs[1])
  }
  const deletePlanOrders = message.match(
    /^Cannot delete the (.+) plan: it has payment orders\. Billing history must be preserved\.$/,
  )
  if (deletePlanOrders) {
    return strings.errDeletePlanOrders.replace('{name}', deletePlanOrders[1])
  }
  const unknownPeriod = message.match(/^Unknown billing period: (.+)$/)
  if (unknownPeriod) {
    return strings.errUnknownBillingPeriod.replace('{value}', unknownPeriod[1])
  }
  const unknownPlan = message.match(/^Unknown plan: (.+)$/)
  if (unknownPlan) {
    return strings.errUnknownPlan.replace('{code}', unknownPlan[1])
  }
  const hiddenPurchase = message.match(
    /^The (.+) plan is hidden and no longer available for purchase$/,
  )
  if (hiddenPurchase) {
    return strings.errPlanHiddenPurchase.replace('{name}', hiddenPurchase[1])
  }
  const hiddenAssign = message.match(/^The (.+) plan is hidden and cannot be assigned$/)
  if (hiddenAssign) {
    return strings.errPlanHiddenAssign.replace('{name}', hiddenAssign[1])
  }
  const orgLimit = message.match(
    /^Organization limit reached for the (.+) plan \((\d+)\/(\d+)\)\. Upgrade the plan to create more organizations\.$/,
  )
  if (orgLimit) {
    return strings.errOrgLimit
      .replace('{plan}', orgLimit[1])
      .replace('{used}', orgLimit[2])
      .replace('{limit}', orgLimit[3])
  }
  if (message.startsWith('No TrustCheckout account exists for this email')) {
    return strings.grantOwnerUserNotFound
  }
  const known: Record<string, string> = {
    'You cannot delete your own account': strings.deleteSelf,
    'Cannot delete the last platform admin': strings.deleteLastPlatformAdmin,
    'You cannot lock your own account': strings.lockSelf,
    'You cannot change your own platform-admin flag':
      strings.changeOwnPlatformAdmin,
    'Cannot revoke the last platform admin': strings.revokeLastPlatformAdmin,
    'An account with this email already exists': strings.errEmailExists,
    'User not found': strings.errUserNotFound,
    'Organization not found': strings.errOrgNotFound,
    'Plan not found': strings.errPlanNotFound,
    'Subscription not found': strings.errSubNotFound,
    'The Free plan needs no subscription — it is the default plan':
      strings.errFreePlanNoSub,
    'Cannot hide the Free plan: it is the default plan': strings.errHideFreePlan,
    'end_at must be in the future': strings.errEndAtFuture,
    'Only an active subscription can be edited': strings.errOnlyActiveSubEdit,
    'Only an active subscription can be cancelled':
      strings.errOnlyActiveSubCancel,
    'Request validation failed': strings.errValidation,
    'Request timed out — the server did not respond within 15 seconds':
      strings.errTimeout,
  }
  return known[message] ?? strings.errGeneric
}

/** Saved-action notices are stored as `notice:<key>\n<params…>`
 *  and localized at render time, like errors, so they also follow
 *  a language switch after they appear. */
function localizeAdminNotice(
  notice: string,
  strings: Record<string, string>,
): string {
  if (!notice.startsWith('notice:')) return notice
  const [key, ...params] = notice.slice('notice:'.length).split('\n')
  switch (key) {
    case 'planCreated':
      return `${strings.planCreated} ${params[0]} (${params[1]})`
    case 'planDeleted':
      return `${strings.planDeleted} ${params[0]}`
    case 'planHidden':
      return strings.planHidden.replace('{name}', params[0])
    case 'planUnhidden':
      return strings.planUnhidden.replace('{name}', params[0])
    case 'featuredSaved':
      return strings.featuredSaved
    case 'subUpdated':
      return strings.subUpdated
    case 'subCancelled':
      return strings.subCancelled
    case 'planAssignedToOrg':
      return strings.planAssignedToOrg
        .replace('{name}', params[0])
        .replace('{plan}', params[1])
    case 'orgDeleted':
      return `${strings.orgDeleted} ${params[0]}`
    case 'ownerGranted':
      return strings.grantOwnerSaved.replace('{email}', params[0])
    case 'ownerAlready':
      return strings.grantOwnerAlready.replace('{email}', params[0])
    case 'creatorTransferred':
      return strings.transferCreatorSaved.replace('{email}', params[0])
    case 'userDeleted':
      return `${strings.userDeleted} ${params[0]}`
    case 'orgWithPlanCreated':
      return strings.orgWithPlanCreated
        .replace('{name}', params[0])
        .replace('{plan}', params[1])
    default:
      return notice
  }
}

function memberRoleLabel(
  role: string,
  strings: Record<string, string>,
): string {
  if (role === 'owner') return strings.roleOwner
  if (role === 'admin') return strings.roleAdmin
  if (role === 'viewer') return strings.roleViewer
  if (role === 'analyst') return strings.roleAnalyst
  return role
}

/** Batch 26.95: stored status / provider / report-type codes are
 *  internal values; every Admin tab shows localized labels instead
 *  of raw codes such as enterprise, pending, active or
 *  pending_verification. Unknown values get a generic localized
 *  label, never the raw code. */
const ADMIN_STATUS_LABELS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    active: 'Đang hoạt động',
    pending: 'Chờ thanh toán',
    paid: 'Đã thanh toán',
    failed: 'Thất bại',
    superseded: 'Đã bị thay thế',
    expired: 'Đã hết hạn',
    cancelled: 'Đã hủy',
    queued: 'Đang chờ chạy',
    running: 'Đang chạy',
    completed: 'Đã hoàn thành',
    partially_completed: 'Hoàn thành một phần',
    pending_verification: 'Chờ xác minh',
    verified: 'Đã xác minh',
    verification_failed: 'Xác minh thất bại',
    suspended: 'Đã tạm ngưng',
    archived: 'Đã lưu trữ',
  },
  en: {
    active: 'Active',
    pending: 'Awaiting payment',
    paid: 'Paid',
    failed: 'Failed',
    superseded: 'Superseded',
    expired: 'Expired',
    cancelled: 'Cancelled',
    queued: 'Queued',
    running: 'Running',
    completed: 'Completed',
    partially_completed: 'Partially completed',
    pending_verification: 'Pending verification',
    verified: 'Verified',
    verification_failed: 'Verification failed',
    suspended: 'Suspended',
    archived: 'Archived',
  },
}

function adminStatusLabel(
  status: string | null | undefined,
  lang: 'vi' | 'en',
): string {
  if (!status) return '—'
  return (
    ADMIN_STATUS_LABELS[lang][status] ??
    (lang === 'vi' ? 'Chưa rõ trạng thái' : 'Unknown status')
  )
}

function providerLabel(provider: string, lang: 'vi' | 'en'): string {
  if (provider === 'google') return 'Google'
  if (provider === 'email')
    return lang === 'vi' ? 'Email và mật khẩu' : 'Email and password'
  return lang === 'vi' ? 'Cách khác' : 'Other'
}

const REPORT_TYPE_LABELS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    audit: 'Báo cáo kiểm toán',
    dark_pattern_findings: 'Báo cáo phát hiện dark pattern',
    customer_journey: 'Báo cáo hành trình khách hàng',
    process_mining: 'Báo cáo khai phá quy trình',
    risk_assessment: 'Báo cáo đánh giá rủi ro',
    management_summary: 'Báo cáo tổng hợp quản lý',
    improvement_progress: 'Báo cáo tiến triển cải thiện',
    unified: 'Báo cáo tổng hợp',
  },
  en: {
    audit: 'Website audit report',
    dark_pattern_findings: 'Dark-pattern findings report',
    customer_journey: 'Customer journey report',
    process_mining: 'Process mining report',
    risk_assessment: 'Risk assessment report',
    management_summary: 'Management summary',
    improvement_progress: 'Improvement progress report',
    unified: 'Unified report',
  },
}

function reportTypeLabel(type: string, lang: 'vi' | 'en'): string {
  return REPORT_TYPE_LABELS[lang][type] ?? (lang === 'vi' ? 'Báo cáo' : 'Report')
}

const RISK_BAND_LABELS: Record<'vi' | 'en', Record<string, string>> = {
  vi: { low: 'thấp', medium: 'trung bình', high: 'cao', critical: 'nghiêm trọng' },
  en: { low: 'low', medium: 'medium', high: 'high', critical: 'critical' },
}

function riskBandLabel(band: string, lang: 'vi' | 'en'): string {
  return RISK_BAND_LABELS[lang][band] ?? band
}

/** Batch 26.75: the admin action log speaks human language. Every
 * backend action code (admin_service.ACTIONS) maps to a localized
 * label, and the stored `detail` JSON is rendered through a strict
 * whitelist per action — never as raw JSON, so a future detail field
 * cannot leak an internal name or a secret onto the screen. */
const LOG_ACTION_KEYS: Record<string, string> = {
  'admin.plan_created': 'logPlanCreated',
  'admin.plan_updated': 'logPlanUpdated',
  'admin.plan_deleted': 'logPlanDeleted',
  'admin.plan_hidden': 'logPlanHidden',
  'admin.plan_unhidden': 'logPlanUnhidden',
  'admin.subscription_assigned': 'logSubscriptionAssigned',
  'admin.subscription_updated': 'logSubscriptionUpdated',
  'admin.subscription_cancelled': 'logSubscriptionCancelled',
  'admin.user_created': 'logUserCreated',
  'admin.user_updated': 'logUserUpdated',
  'admin.user_deleted': 'logUserDeleted',
  'admin.user_locked': 'logUserLocked',
  'admin.user_unlocked': 'logUserUnlocked',
  'admin.platform_admin_granted': 'logPlatformAdminGranted',
  'admin.platform_admin_revoked': 'logPlatformAdminRevoked',
  'admin.organization_deleted': 'logOrganizationDeleted',
  'admin.organization_owner_granted': 'logOrganizationOwnerGranted',
  'admin.organization_creator_transferred': 'logOrganizationCreatorTransferred',
}

function logActionLabel(action: string, s: Record<string, string>): string {
  const key = LOG_ACTION_KEYS[action]
  return key ? s[key] : s.logActionUnknown
}

function logEntityTypeLabel(type: string, s: Record<string, string>): string {
  if (type === 'user') return s.users
  if (type === 'organization') return s.organizations
  if (type === 'plan') return s.plan
  if (type === 'subscription') return s.subscription
  return s.entity
}

function logRecord(value: unknown): Record<string, unknown> | null {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : null
}

function logText(value: unknown): string | null {
  return typeof value === 'string' && value.trim() ? value : null
}

/** Plan code -> current plan name when the plan still exists (the
 * admin plan list includes hidden plans); a deleted plan keeps its
 * code, and the backend's "unknown" never reaches the screen raw. */
function logPlanLabel(
  code: string | null,
  planNames: Map<string, string>,
  s: Record<string, string>,
): string {
  if (!code || code === 'unknown') return s.logUnknownPlan
  const known: Record<string, string> = {
    free: 'Free',
    starter: 'Starter',
    growth: 'Growth',
    enterprise: 'Enterprise',
  }
  return planNames.get(code) ?? known[code] ?? code
}

function logValue(
  field: string,
  value: unknown,
  s: Record<string, string>,
  planNames: Map<string, string>,
): ReactNode {
  if (field === 'features') {
    const items = Array.isArray(value)
      ? value.filter((v): v is string => typeof v === 'string' && !!v.trim())
      : []
    if (!items.length) return s.logEmptyValue
    return (
      <ul className="list-disc space-y-0.5 pl-4">
        {items.map((item, i) => (
          <li key={i} className="break-words">
            {item}
          </li>
        ))}
      </ul>
    )
  }
  if (value === null || value === undefined) {
    return field === 'max_browser_scans_per_month' ||
      field === 'max_organizations'
      ? s.logUnlimited
      : s.logEmptyValue
  }
  if (typeof value === 'boolean') {
    if (field === 'process_mining_premium_enabled')
      return value ? s.premiumActivated : s.premiumNotActivated
    return value ? s.logYes : s.logNo
  }
  if (typeof value === 'number') {
    return field === 'price_monthly_vnd' || field === 'price_yearly_vnd'
      ? fmtVnd(value)
      : String(value)
  }
  if (typeof value === 'string') {
    if (!value.trim()) return s.logEmptyValue
    if (field === 'billing_period')
      return value === 'yearly' ? s.yearly : value === 'monthly' ? s.monthly : value
    if (field === 'end_at') return fmtDate(value)
    if (field === 'plan_code') return logPlanLabel(value, planNames, s)
    return <span className="break-words">{value}</span>
  }
  return s.logEmptyValue
}

type LogDetailLine = { label: string; value: ReactNode }

/** Whitelisted `changes` fields per edited entity, in reading order —
 * mirrors update_user / update_plan / update_subscription exactly. */
function logChangeLines(
  context: 'user' | 'plan' | 'subscription',
  changes: Record<string, unknown> | null,
  s: Record<string, string>,
  planNames: Map<string, string>,
): LogDetailLine[] {
  const fields: [string, string][] =
    context === 'user'
      ? [
          ['name', s.name],
          ['email', s.email],
        ]
      : context === 'plan'
        ? [
            ['name', s.planName],
            ['price_monthly_vnd', s.logPriceMonthly],
            ['price_yearly_vnd', s.logPriceYearly],
            ['max_browser_scans_per_month', s.logBrowserScans],
            ['max_organizations', s.logMaxOrganizations],
            ['process_mining_premium_enabled', s.processMiningPremium],
            ['is_featured', s.logFeatured],
            ['description', s.description],
            ['features', s.logFeatures],
          ]
        : [
            ['plan_code', s.plan],
            ['billing_period', s.billingPeriod],
            ['end_at', s.endAt],
          ]
  const lines: LogDetailLine[] = []
  for (const [field, label] of fields) {
    const change = logRecord(changes?.[field])
    if (!change || !('from' in change) || !('to' in change)) continue
    lines.push({
      label,
      value: (
        <span className="inline-flex flex-wrap items-start gap-x-2 gap-y-1">
          <span className="min-w-0 text-muted-foreground">
            {logValue(field, change.from, s, planNames)}
          </span>
          <span aria-hidden="true">→</span>
          <span className="min-w-0 font-medium">
            {logValue(field, change.to, s, planNames)}
          </span>
        </span>
      ),
    })
  }
  return lines
}

/** Human detail lines for one log entry, from the stored detail JSON
 * plus the known effect of the action. Unknown future actions get no
 * lines (and no expand control) rather than a raw JSON dump. */
function logDetailLines(
  entry: AdminActionLogEntry,
  s: Record<string, string>,
  planNames: Map<string, string>,
): LogDetailLine[] {
  const detail = entry.detail ?? {}
  const result = (text: string): LogDetailLine[] => [
    { label: s.logResult, value: text },
  ]
  switch (entry.action) {
    case 'admin.user_created':
      return result(s.logEffectUserCreated)
    case 'admin.user_deleted':
      return result(s.logEffectUserDeleted)
    case 'admin.user_locked':
      return result(s.logEffectUserLocked)
    case 'admin.user_unlocked':
      return result(s.logEffectUserUnlocked)
    case 'admin.platform_admin_granted':
      return result(s.logEffectAdminGranted)
    case 'admin.platform_admin_revoked':
      return result(s.logEffectAdminRevoked)
    case 'admin.organization_deleted':
      return result(s.logEffectOrgDeleted)
    case 'admin.plan_created':
      return result(s.logEffectPlanCreated)
    case 'admin.plan_deleted':
      return result(s.logEffectPlanDeleted)
    case 'admin.plan_hidden':
      return result(s.logEffectPlanHidden)
    case 'admin.plan_unhidden':
      return result(s.logEffectPlanUnhidden)
    case 'admin.subscription_cancelled':
      return result(s.logEffectSubCancelled)
    case 'admin.user_updated': {
      const changes = logRecord(detail.changes)
      const lines = logChangeLines('user', changes, s, planNames)
      if (!lines.length) return result(s.logNoChanges)
      if (changes && 'email' in changes)
        lines.push({ label: s.logResult, value: s.logEffectEmailReset })
      return lines
    }
    case 'admin.plan_updated': {
      const lines = logChangeLines('plan', logRecord(detail.changes), s, planNames)
      return lines.length ? lines : result(s.logNoChanges)
    }
    case 'admin.subscription_updated': {
      const lines = logChangeLines(
        'subscription',
        logRecord(detail.changes),
        s,
        planNames,
      )
      return lines.length ? lines : result(s.logNoChanges)
    }
    case 'admin.subscription_assigned': {
      const lines: LogDetailLine[] = [
        {
          label: s.plan,
          value: logPlanLabel(logText(detail.plan_code), planNames, s),
        },
      ]
      if (logText(detail.billing_period))
        lines.push({
          label: s.billingPeriod,
          value: logValue('billing_period', detail.billing_period, s, planNames),
        })
      if (logText(detail.end_at))
        lines.push({ label: s.endAt, value: fmtDate(logText(detail.end_at)) })
      lines.push({ label: s.logSource, value: s.logAdminAssignedSource })
      const superseded = logText(detail.superseded_subscription_id)
      if (superseded)
        lines.push({
          label: s.logPreviousSubscription,
          value: (
            <>
              {s.logSuperseded}{' '}
              <span className="text-xs text-muted-foreground">
                ({superseded.slice(0, 8)})
              </span>
            </>
          ),
        })
      return lines
    }
    case 'admin.organization_owner_granted': {
      const lines: LogDetailLine[] = []
      const email = logText(detail.email)
      if (email)
        lines.push({
          label: s.logRecipient,
          value: <span className="break-all">{email}</span>,
        })
      const previous = logText(detail.previous_role)
      lines.push({
        label: s.role,
        value: (
          <span className="inline-flex flex-wrap items-start gap-x-2 gap-y-1">
            <span className="text-muted-foreground">
              {previous ? memberRoleLabel(previous, s) : s.logNotMember}
            </span>
            <span aria-hidden="true">→</span>
            <span className="font-medium">{s.roleOwner}</span>
          </span>
        ),
      })
      return lines
    }
    default:
      return []
  }
}

export function AdminPage() {
  const { lang } = useLang()
  const s = STRINGS[lang]
  const { user } = useAuth()
  const queryClient = useQueryClient()
  const isAdmin = !!user?.is_platform_admin
  const [tab, setTab] = useState<Tab>('overview')

  // List state.
  const [usersPage, setUsersPage] = useState(1)
  const [orgsPage, setOrgsPage] = useState(1)
  const [subsPage, setSubsPage] = useState(1)
  const [ordersPage, setOrdersPage] = useState(1)
  const [activityPage, setActivityPage] = useState(1)
  const [expandedLogId, setExpandedLogId] = useState<string | null>(null)
  const [subPlan, setSubPlan] = useState('all')
  const [orderStatus, setOrderStatus] = useState('all')
  const [selectedUserId, setSelectedUserId] = useState<string | null>(null)
  const [selectedOrgId, setSelectedOrgId] = useState<string | null>(null)

  // Plan edit form state.
  const [editPlanId, setEditPlanId] = useState<string>('')
  const [planName, setPlanName] = useState('')
  const [price, setPrice] = useState('')
  const [priceYearly, setPriceYearly] = useState('')
  const [maxOrgs, setMaxOrgs] = useState('')
  const [maxBrowserScans, setMaxBrowserScans] = useState('')
  const [pmPremium, setPmPremium] = useState(false)
  const [planDesc, setPlanDesc] = useState('')
  const [planFeatures, setPlanFeatures] = useState('')
  const [formError, setFormError] = useState<string | null>(null)
  const [formSaved, setFormSaved] = useState(false)

  // Plan create form state (batch #23).
  const [showAddPlan, setShowAddPlan] = useState(false)
  const [newPlanCode, setNewPlanCode] = useState('')
  const [newPlanName, setNewPlanName] = useState('')
  const [newPlanPrice, setNewPlanPrice] = useState('')
  const [newPlanPriceYearly, setNewPlanPriceYearly] = useState('')
  const [newPlanOrgs, setNewPlanOrgs] = useState('')
  const [newPlanBrowserScans, setNewPlanBrowserScans] = useState('')
  const [newPlanPmPremium, setNewPlanPmPremium] = useState(false)
  const [newPlanDesc, setNewPlanDesc] = useState('')
  const [newPlanFeatures, setNewPlanFeatures] = useState('')
  const [createPlanError, setCreatePlanError] = useState<string | null>(null)
  const [createPlanSaved, setCreatePlanSaved] = useState(false)
  const [planActionError, setPlanActionError] = useState<string | null>(null)
  const [planActionSaved, setPlanActionSaved] = useState<string | null>(null)

  // Subscription management state (batch #23).
  const [editSubId, setEditSubId] = useState<string | null>(null)
  const [editSubPlan, setEditSubPlan] = useState('')
  const [editSubEndAt, setEditSubEndAt] = useState('')
  const [editSubEndValid, setEditSubEndValid] = useState(true)
  const [editSubPeriod, setEditSubPeriod] = useState('monthly')
  const [expandedSubOrgId, setExpandedSubOrgId] = useState<string | null>(null)
  const [expandedCreatorId, setExpandedCreatorId] = useState<string | null>(null)
  const [expandedSubCreatorId, setExpandedSubCreatorId] = useState<string | null>(null)
  const [subEditError, setSubEditError] = useState<string | null>(null)
  const [subEditSaved, setSubEditSaved] = useState<string | null>(null)
  const [assignPlanCode, setAssignPlanCode] = useState('')
  const [assignPeriod, setAssignPeriod] = useState('monthly')
  const [assignError, setAssignError] = useState<string | null>(null)
  const [assignSaved, setAssignSaved] = useState(false)

  // Customer detail state (batch #23, read-only).
  const [showCustomerDetail, setShowCustomerDetail] = useState(false)

  // User management state (2026-12-05, two-tier RBAC).
  const [showAddUser, setShowAddUser] = useState(false)
  const [newName, setNewName] = useState('')
  const [newEmail, setNewEmail] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [addError, setAddError] = useState<string | null>(null)
  const [addSaved, setAddSaved] = useState(false)
  const [editName, setEditName] = useState('')
  const [editEmail, setEditEmail] = useState('')
  const [editUserId, setEditUserId] = useState<string | null>(null)
  const [editError, setEditError] = useState<string | null>(null)
  const [editSaved, setEditSaved] = useState(false)
  const [userActionError, setUserActionError] = useState<string | null>(null)
  const [userActionSaved, setUserActionSaved] = useState<string | null>(null)
  const [orgActionError, setOrgActionError] = useState<string | null>(null)
  const [orgActionSaved, setOrgActionSaved] = useState<string | null>(null)
  // Grant organization Owner by email (batch 26.66).
  const [ownerEmail, setOwnerEmail] = useState('')
  const [ownerGrantError, setOwnerGrantError] = useState<string | null>(null)
  const [ownerGrantSaved, setOwnerGrantSaved] = useState<string | null>(null)

  // Create organization + assign plan in one step (admin, users tab).
  const [newOrgName, setNewOrgName] = useState('')
  const [newOrgPlanCode, setNewOrgPlanCode] = useState('')
  const [newOrgPeriod, setNewOrgPeriod] = useState('monthly')
  const [orgWithPlanUserId, setOrgWithPlanUserId] = useState<string | null>(
    null,
  )
  const [orgWithPlanError, setOrgWithPlanError] = useState<string | null>(null)
  // Assign plan to an existing organization from user detail (batch 26.20).
  const [userOrgPlan, setUserOrgPlan] = useState<Record<string, string>>({})
  const [userOrgPeriod, setUserOrgPeriod] = useState<Record<string, string>>({})
  const [userOrgAssignError, setUserOrgAssignError] = useState<string | null>(null)
  const [userOrgAssignSaved, setUserOrgAssignSaved] = useState<string | null>(null)
  const [orgWithPlanSaved, setOrgWithPlanSaved] = useState<string | null>(null)

  const overviewQuery = useQuery({
    queryKey: ['admin-overview'],
    queryFn: () => adminApi.overview(),
    enabled: isAdmin,
  })
  const usersQuery = useQuery({
    queryKey: ['admin-users', usersPage],
    queryFn: () =>
      adminApi.users({ page: String(usersPage), page_size: '20' }),
    enabled: isAdmin && tab === 'users',
  })
  const userDetailQuery = useQuery({
    queryKey: ['admin-user', selectedUserId],
    queryFn: () => adminApi.user(selectedUserId!),
    enabled: isAdmin && selectedUserId !== null,
  })
  const orgsQuery = useQuery({
    queryKey: ['admin-orgs', orgsPage],
    queryFn: () =>
      adminApi.organizations({ page: String(orgsPage), page_size: '100' }),
    enabled: isAdmin && (tab === 'orgs' || tab === 'billing'),
  })
  const orgDetailQuery = useQuery({
    queryKey: ['admin-org', selectedOrgId],
    queryFn: () => adminApi.organization(selectedOrgId!),
    enabled: isAdmin && selectedOrgId !== null,
  })
  const subOrgDetailQuery = useQuery({
    queryKey: ['admin-org', expandedSubOrgId],
    queryFn: () => adminApi.organization(expandedSubOrgId!),
    enabled: isAdmin && expandedSubOrgId !== null,
  })
  const subsQuery = useQuery({
    queryKey: ['admin-subs', subsPage, subPlan],
    queryFn: () =>
      adminApi.subscriptions({
        page: String(subsPage),
        page_size: '100',
        ...(subPlan !== 'all' ? { plan_code: subPlan } : {}),
        // Batch 26.27: only active subscriptions are shown.
        status: 'active',
      }),
    enabled: isAdmin && tab === 'billing',
  })
  const ordersQuery = useQuery({
    queryKey: ['admin-orders', ordersPage, orderStatus],
    queryFn: () =>
      adminApi.paymentOrders({
        page: String(ordersPage),
        page_size: '20',
        ...(orderStatus !== 'all' ? { status: orderStatus } : {}),
      }),
    enabled: isAdmin && tab === 'billing',
  })
  const plansQuery = useQuery({
    queryKey: ['admin-plans'],
    queryFn: () => adminApi.plans(),
    enabled:
      isAdmin &&
      (tab === 'plans' ||
        tab === 'billing' ||
        tab === 'orgs' ||
        tab === 'users' ||
        tab === 'health'),
  })
  const customerDetailQuery = useQuery({
    queryKey: ['admin-customer-detail', selectedUserId],
    queryFn: () => adminApi.customerDetail(selectedUserId!),
    enabled: isAdmin && selectedUserId !== null && showCustomerDetail,
  })
  const healthQuery = useQuery({
    queryKey: ['admin-health'],
    queryFn: () => adminApi.health(),
    enabled: isAdmin && tab === 'health',
  })
  const activityQuery = useQuery({
    queryKey: ['admin-activity', activityPage],
    queryFn: () =>
      adminApi.activity({ page: String(activityPage), page_size: '20' }),
    enabled: isAdmin && tab === 'health',
  })
  // Batch 26.75: plan code -> current name for the action log
  // (the admin plan list includes hidden plans).
  const logPlanNames = new Map(
    (plansQuery.data ?? []).map((pl) => [pl.code, pl.name]),
  )

  // Batch 26.24: group organizations / subscriptions by creator user.
  const orgGroups = (() => {
    const map = new Map<string, { key: string; name: string; email: string; orgs: AdminOrganization[] }>()
    for (const o of orgsQuery.data?.items ?? []) {
      const key = o.created_by?.id ?? (o.created_by?.email ? `deleted:${o.created_by.email}` : 'unknown')
      if (!map.has(key)) map.set(key, { key, name: o.created_by ? `${o.created_by.name}${o.created_by.account_deleted ? ` (${s.creatorAccountDeleted})` : ''}` : s.unknownCreator, email: o.created_by?.email ?? '', orgs: [] })
      map.get(key)!.orgs.push(o)
    }
    return [...map.values()]
  })()
  const orgCreator = new Map((orgsQuery.data?.items ?? []).map((o) => [o.id, o.created_by ?? null]))
  const subGroups = (() => {
    const map = new Map<string, { key: string; name: string; email: string; subs: NonNullable<typeof subsQuery.data>['items'] }>()
    for (const sub of subsQuery.data?.items ?? []) {
      // Batch 26.27: hide cancelled/superseded/expired subscriptions;
      // creators left with no active subscription get no group.
      if (sub.status !== 'active') continue
      if (sub.end_at && new Date(sub.end_at).getTime() <= subsQuery.dataUpdatedAt) continue
      const creator = orgCreator.get(sub.organization_id)
      const key = creator?.id ?? (creator?.email ? `deleted:${creator.email}` : 'unknown')
      if (!map.has(key)) map.set(key, { key, name: creator ? `${creator.name}${creator.account_deleted ? ` (${s.creatorAccountDeleted})` : ''}` : s.unknownCreator, email: creator?.email ?? '', subs: [] })
      map.get(key)!.subs.push(sub)
    }
    return [...map.values()]
  })()

  const updatePlan = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      adminApi.updatePlan(editPlanId, body),
    onSuccess: () => {
      setFormError(null)
      setFormSaved(true)
      void queryClient.invalidateQueries({ queryKey: ['admin-plans'] })
    },
    onError: (err) => setFormError(toApiError(err).message),
  })

  const invalidatePlans = () => {
    void queryClient.invalidateQueries({ queryKey: ['admin-plans'] })
  }

  const invalidateSubs = () => {
    void queryClient.invalidateQueries({ queryKey: ['admin-subs'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-orgs'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-org'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-user'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-overview'] })
  }

  const createPlanMut = useMutation({
    mutationFn: (body: Record<string, unknown>) => adminApi.createPlan(body),
    onSuccess: (created) => {
      setCreatePlanError(null)
      setCreatePlanSaved(true)
      setPlanActionError(null)
      setPlanActionSaved(`notice:planCreated\n${created.name}\n${created.code}`)
      setShowAddPlan(false)
      setNewPlanCode('')
      setNewPlanName('')
      setNewPlanPrice('')
      setNewPlanPriceYearly('')
      setNewPlanOrgs('')
      setNewPlanBrowserScans('')
      setNewPlanDesc('')
      setNewPlanFeatures('')
      invalidatePlans()
    },
    onError: (err) => {
      setCreatePlanError(toApiError(err).message)
      setCreatePlanSaved(false)
    },
  })

  const deletePlanMut = useMutation({
    mutationFn: (planId: string) => adminApi.deletePlan(planId),
    onSuccess: (deleted) => {
      setPlanActionError(null)
      setPlanActionSaved(`notice:planDeleted\n${deleted.name}`)
      if (editPlanId === deleted.id) setEditPlanId('')
      invalidatePlans()
    },
    onError: (err) => {
      setPlanActionError(toApiError(err).message)
      setPlanActionSaved(null)
    },
  })

  const setFeaturedMut = useMutation({
    mutationFn: (planId: string) =>
      adminApi.updatePlan(planId, { is_featured: true }),
    onSuccess: () => {
      setPlanActionError(null)
      setPlanActionSaved('notice:featuredSaved')
      invalidatePlans()
    },
    onError: (err) => {
      setPlanActionError(toApiError(err).message)
      setPlanActionSaved(null)
    },
  })

  // Hide / unhide a plan (batch 26.68): the button asks for
  // confirmation first (window.confirm, like the delete button);
  // the backend logs the action in the admin action log.
  const hidePlanMut = useMutation({
    mutationFn: (plan: AdminPlan) => adminApi.hidePlan(plan.id),
    onSuccess: (plan) => {
      setPlanActionError(null)
      setPlanActionSaved(`notice:planHidden\\n${plan.name}`)
      invalidatePlans()
    },
    onError: (err) => {
      setPlanActionError(toApiError(err).message)
      setPlanActionSaved(null)
    },
  })

  const unhidePlanMut = useMutation({
    mutationFn: (plan: AdminPlan) => adminApi.unhidePlan(plan.id),
    onSuccess: (plan) => {
      setPlanActionError(null)
      setPlanActionSaved(`notice:planUnhidden\\n${plan.name}`)
      invalidatePlans()
    },
    onError: (err) => {
      setPlanActionError(toApiError(err).message)
      setPlanActionSaved(null)
    },
  })

  // Suggested best-value plan (batch 26.29): best browser
  // scans/month per monthly price among paid plans; unlimited-scan
  // plans rank above limited ones, compared by price.
  const suggestedFeatured = (() => {
    // Batch 26.68: a hidden plan is never suggested as best value —
    // customers cannot see or buy it.
    const paid = (plansQuery.data ?? []).filter(
      (pl) => pl.price_monthly_vnd > 0 && !pl.is_hidden,
    )
    if (!paid.length) return null
    const unlimited = paid.filter((pl) => pl.max_browser_scans_per_month === null)
    if (unlimited.length)
      return [...unlimited].sort((a, b) => a.price_monthly_vnd - b.price_monthly_vnd)[0]
    return [...paid].sort(
      (a, b) =>
        (b.max_browser_scans_per_month ?? 0) / b.price_monthly_vnd -
        (a.max_browser_scans_per_month ?? 0) / a.price_monthly_vnd,
    )[0]
  })()

  const assignSubMut = useMutation({
    mutationFn: ({ orgId, planCode, period }: { orgId: string; planCode: string; period: string }) =>
      adminApi.assignSubscription(orgId, {
        plan_code: planCode,
        billing_period: period,
      }),
    onSuccess: () => {
      setAssignError(null)
      setAssignSaved(true)
      setAssignPlanCode('')
      invalidateSubs()
    },
    onError: (err) => {
      setAssignError(toApiError(err).message)
      setAssignSaved(false)
    },
  })

  const userOrgAssignMut = useMutation({
    mutationFn: ({ orgId, orgName, planCode, period }: { orgId: string; orgName: string; planCode: string; period: string }) =>
      adminApi.assignSubscription(orgId, {
        plan_code: planCode,
        billing_period: period,
      }).then(() => ({ orgId, orgName, planCode })),
    onSuccess: ({ orgId, orgName, planCode }) => {
      setUserOrgAssignError(null)
      const plan = (plansQuery.data ?? []).find((pl) => pl.code === planCode)
      setUserOrgAssignSaved(
        `notice:planAssignedToOrg\n${orgName}\n${plan ? plan.name : logPlanLabel(planCode, logPlanNames, s)}`,
      )
      setUserOrgPlan((prev) => ({ ...prev, [orgId]: '' }))
      invalidateSubs()
    },
    onError: (err) => {
      setUserOrgAssignError(toApiError(err).message)
      setUserOrgAssignSaved(null)
    },
  })

  const updateSubMut = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      adminApi.updateSubscription(editSubId!, body),
    onSuccess: () => {
      setEditSubEndValid(true)
                                  setSubEditError(null)
      setSubEditSaved('notice:subUpdated')
      setEditSubId(null)
      invalidateSubs()
    },
    onError: (err) => {
      setSubEditError(toApiError(err).message)
      setSubEditSaved(null)
    },
  })

  const cancelSubMut = useMutation({
    mutationFn: (subId: string) => adminApi.cancelSubscription(subId),
    onSuccess: () => {
      setSubEditError(null)
      setSubEditSaved('notice:subCancelled')
      if (editSubId !== null) setEditSubId(null)
      invalidateSubs()
    },
    onError: (err) => {
      setSubEditError(toApiError(err).message)
      setSubEditSaved(null)
    },
  })

  // Prefill the user edit form when a different user is selected.
  // Adjusting state during render (React's documented pattern for
  // "props changed" sync) — not an effect, so no cascading render.
  // A refetch of the same user (same id) leaves in-progress edits
  // alone.
  if (userDetailQuery.data && editUserId !== userDetailQuery.data.id) {
    setEditUserId(userDetailQuery.data.id)
    setEditName(userDetailQuery.data.name)
    setEditEmail(userDetailQuery.data.email)
    setEditError(null)
    setEditSaved(false)
  }

  // Prefill the create-organization form when a different user is
  // selected (same render-time sync pattern as the edit form above).
  if (userDetailQuery.data && orgWithPlanUserId !== userDetailQuery.data.id) {
    setOrgWithPlanUserId(userDetailQuery.data.id)
    setNewOrgName(
      s.orgNameDefault.replace('{name}', userDetailQuery.data.name),
    )
    setNewOrgPlanCode('')
    setNewOrgPeriod('monthly')
    setOrgWithPlanError(null)
    setOrgWithPlanSaved(null)
    setUserOrgAssignError(null)
    setUserOrgAssignSaved(null)
  }

  const invalidateUsers = () => {
    void queryClient.invalidateQueries({ queryKey: ['admin-users'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-user'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-overview'] })
  }

  const invalidateOrgs = () => {
    void queryClient.invalidateQueries({ queryKey: ['admin-orgs'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-org'] })
    void queryClient.invalidateQueries({ queryKey: ['admin-overview'] })
  }

  const deleteOrgMut = useMutation({
    mutationFn: (orgId: string) => adminApi.deleteOrganization(orgId),
    onSuccess: (deleted) => {
      setOrgActionError(null)
      setOrgActionSaved(`notice:orgDeleted\n${deleted.name}`)
      if (selectedOrgId === deleted.id) setSelectedOrgId(null)
      invalidateOrgs()
    },
    onError: (err) => {
      setOrgActionError(toApiError(err).message)
      setOrgActionSaved(null)
    },
  })

  const grantOwnerMut = useMutation({
    mutationFn: ({ orgId, email }: { orgId: string; email: string }) =>
      adminApi.grantOrganizationOwner(orgId, email),
    onSuccess: (granted) => {
      setOwnerGrantError(null)
      setOwnerGrantSaved(
        `notice:${granted.changed ? 'ownerGranted' : 'ownerAlready'}\n${granted.email}`,
      )
      setOwnerEmail('')
      invalidateOrgs()
      void queryClient.invalidateQueries({ queryKey: ['admin-activity'] })
    },
    onError: (err) => {
      setOwnerGrantError(toApiError(err).message)
      setOwnerGrantSaved(null)
    },
  })

  const transferCreatorMut = useMutation({
    mutationFn: ({ orgId, email }: { orgId: string; email: string }) =>
      adminApi.transferOrganizationCreator(orgId, email),
    onSuccess: (transferred) => {
      setOwnerGrantError(null)
      setOwnerGrantSaved(`notice:creatorTransferred\n${transferred.email}`)
      setOwnerEmail('')
      invalidateOrgs()
      void queryClient.invalidateQueries({ queryKey: ['admin-activity'] })
    },
    onError: (err) => {
      setOwnerGrantError(toApiError(err).message)
      setOwnerGrantSaved(null)
    },
  })

  const createUserMut = useMutation({
    mutationFn: () =>
      adminApi.createUser({
        name: newName.trim(),
        email: newEmail.trim(),
        password: newPassword,
      }),
    onSuccess: () => {
      setAddError(null)
      setAddSaved(true)
      setNewName('')
      setNewEmail('')
      setNewPassword('')
      invalidateUsers()
    },
    onError: (err) => {
      setAddError(toApiError(err).message)
      setAddSaved(false)
    },
  })

  const updateUserMut = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      adminApi.updateUser(selectedUserId!, body),
    onSuccess: () => {
      setEditError(null)
      setEditSaved(true)
      setUserActionSaved(null)
      invalidateUsers()
    },
    onError: (err) => {
      setEditError(toApiError(err).message)
      setEditSaved(false)
    },
  })

  const deleteUserMut = useMutation({
    mutationFn: (userId: string) => adminApi.deleteUser(userId),
    onSuccess: (deleted) => {
      setUserActionError(null)
      setUserActionSaved(`notice:userDeleted\n${deleted.email}`)
      if (selectedUserId === deleted.id) setSelectedUserId(null)
      invalidateUsers()
    },
    onError: (err) => {
      setUserActionError(toApiError(err).message)
      setUserActionSaved(null)
    },
  })

  const lockUserMut = useMutation({
    mutationFn: ({ userId, isActive }: { userId: string; isActive: boolean }) =>
      adminApi.setUserLocked(userId, isActive),
    onSuccess: () => {
      setUserActionError(null)
      setUserActionSaved(null)
      invalidateUsers()
    },
    onError: (err) => {
      setUserActionError(toApiError(err).message)
      setUserActionSaved(null)
    },
  })

  const grantAdminMut = useMutation({
    mutationFn: ({
      userId,
      isPlatformAdmin,
    }: {
      userId: string
      isPlatformAdmin: boolean
    }) => adminApi.setUserPlatformAdmin(userId, isPlatformAdmin),
    onSuccess: () => {
      setUserActionError(null)
      setUserActionSaved(null)
      invalidateUsers()
    },
    onError: (err) => {
      setUserActionError(toApiError(err).message)
      setUserActionSaved(null)
    },
  })

  // Create organization + assign plan in one call. The backend
  // endpoint is new (POST /admin/users/{user_id}/organizations-with-plan)
  // and not yet in adminApi, so this calls the shared axios instance
  // directly — same base URL, cookies and 401-refresh interceptor as
  // every other admin call; errors still go through toApiError.
  const createOrgWithPlanMut = useMutation({
    mutationFn: (body: {
      name: string
      plan_code: string
      billing_period: string
    }) =>
      api
        .post<{
          organization: AdminOrganization
          subscription: AdminSubscription
        }>(
          `/admin/users/${selectedUserId}/organizations-with-plan`,
          body,
        )
        .then((res) => res.data),
    onSuccess: (created) => {
      setOrgWithPlanError(null)
      const plan = (plansQuery.data ?? []).find(
        (p) => p.code === newOrgPlanCode,
      )
      setOrgWithPlanSaved(
        `notice:orgWithPlanCreated\n${created.organization.name}\n${plan ? plan.name : logPlanLabel(newOrgPlanCode, logPlanNames, s)}`,
      )
      setNewOrgPlanCode('')
      invalidateUsers()
      invalidateOrgs()
      invalidateSubs()
    },
    onError: (err) => {
      setOrgWithPlanError(toApiError(err).message)
      setOrgWithPlanSaved(null)
    },
  })

  if (!isAdmin) {
    return (
      <div className="space-y-4">
        <PageHeader title={s.title} description={s.desc} />
        <ErrorState message={s.notAdmin} />
      </div>
    )
  }

  const parseFeatures = (text: string) =>
    text
      .split('\n')
      .map((line) => line.trim())
      .filter((line) => line.length > 0)

  const pickPlan = (plan: AdminPlan) => {
    setEditPlanId(plan.id)
    setPlanName(plan.name)
    setPrice(String(plan.price_monthly_vnd))
    setPriceYearly(String(plan.price_yearly_vnd))
    setMaxOrgs(
      plan.max_organizations === null ? '' : String(plan.max_organizations),
    )
    setMaxBrowserScans(
      plan.max_browser_scans_per_month === null
        ? ''
        : String(plan.max_browser_scans_per_month),
    )
    setPmPremium(plan.process_mining_premium_enabled ?? false)
    setPlanDesc(plan.description)
    setPlanFeatures((plan.features ?? []).join('\n'))
    setFormError(null)
    setFormSaved(false)
  }

  const savePlan = () => {
    setFormError(null)
    setFormSaved(false)
    const body: Record<string, unknown> = {}
    const priceNum = Number(price)
    const priceYearlyNum = Number(priceYearly)
    if (!Number.isInteger(priceNum) || priceNum < 0) {
      setFormError('local:price')
      return
    }
    if (!Number.isInteger(priceYearlyNum) || priceYearlyNum < 0) {
      setFormError('local:priceYearly')
      return
    }
    if (planName.trim()) body.name = planName.trim()
    body.price_monthly_vnd = priceNum
    body.price_yearly_vnd = priceYearlyNum
    body.max_organizations =
      maxOrgs.trim() === '' ? null : Number(maxOrgs)
    if (
      body.max_organizations !== null &&
      (!Number.isInteger(body.max_organizations) ||
        (body.max_organizations as number) < 0)
    ) {
      setFormError('local:maxOrgs')
      return
    }
    body.max_browser_scans_per_month =
      maxBrowserScans.trim() === '' ? null : Number(maxBrowserScans)
    if (
      body.max_browser_scans_per_month !== null &&
      (!Number.isInteger(body.max_browser_scans_per_month) ||
        (body.max_browser_scans_per_month as number) < 0)
    ) {
      setFormError('local:maxBrowserScans')
      return
    }
    body.process_mining_premium_enabled = pmPremium
    if (planDesc.trim()) body.description = planDesc.trim()
    body.features = parseFeatures(planFeatures)
    updatePlan.mutate(body)
  }

  const createPlan = () => {
    setCreatePlanError(null)
    setCreatePlanSaved(false)
    if (!/^[a-z0-9][a-z0-9_-]*$/.test(newPlanCode.trim())) {
      setCreatePlanError('local:planCode')
      return
    }
    if (!newPlanName.trim()) {
      setCreatePlanError('local:planName')
      return
    }
    const priceNum = Number(newPlanPrice)
    const priceYearlyNum = Number(newPlanPriceYearly)
    if (!Number.isInteger(priceNum) || priceNum < 0) {
      setCreatePlanError('local:price')
      return
    }
    if (!Number.isInteger(priceYearlyNum) || priceYearlyNum < 0) {
      setCreatePlanError('local:priceYearly')
      return
    }
    const orgs = newPlanOrgs.trim() === '' ? null : Number(newPlanOrgs)
    if (orgs !== null && (!Number.isInteger(orgs) || orgs < 0)) {
      setCreatePlanError('local:maxOrgs')
      return
    }
    const scans =
      newPlanBrowserScans.trim() === '' ? null : Number(newPlanBrowserScans)
    if (scans !== null && (!Number.isInteger(scans) || scans < 0)) {
      setCreatePlanError('local:maxBrowserScans')
      return
    }
    createPlanMut.mutate({
      code: newPlanCode.trim(),
      name: newPlanName.trim(),
      price_monthly_vnd: priceNum,
      price_yearly_vnd: priceYearlyNum,
      max_organizations: orgs,
      max_browser_scans_per_month: scans,
      process_mining_premium_enabled: newPlanPmPremium,
      description: newPlanDesc.trim() || newPlanName.trim(),
      features: parseFeatures(newPlanFeatures),
    })
  }

  const tabs: { key: Tab; label: string }[] = [
    { key: 'overview', label: s.tabOverview },
    { key: 'users', label: s.tabUsers },
    { key: 'orgs', label: s.tabOrgs },
    { key: 'billing', label: s.tabBilling },
    { key: 'plans', label: s.tabPlans },
    { key: 'health', label: s.tabHealth },
  ]

  return (
    <div className="space-y-4">
      <PageHeader title={s.title} description={s.desc} />
      <div className="flex flex-wrap gap-2">
        {tabs.map((t) => (
          <Button
            key={t.key}
            variant={tab === t.key ? 'default' : 'outline'}
            size="sm"
            onClick={() => setTab(t.key)}
          >
            {t.label}
          </Button>
        ))}
      </div>

      {tab === 'overview' &&
        (overviewQuery.isLoading ? (
          <LoadingState />
        ) : overviewQuery.isError ? (
          <ErrorState message={localizeAdminError(toApiError(overviewQuery.error).message, s)} />
        ) : overviewQuery.data ? (
          <div className="space-y-4">
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
              <StatCard label={s.users} value={overviewQuery.data.users} />
              <StatCard
                label={s.verifiedUsers}
                value={overviewQuery.data.verified_users}
              />
              <StatCard
                label={s.platformAdmins}
                value={overviewQuery.data.platform_admins}
              />
              <StatCard
                label={s.organizations}
                value={overviewQuery.data.organizations}
              />
              <StatCard
                label={s.websites}
                value={overviewQuery.data.websites}
              />
              <StatCard
                label={s.completedDarkPatternScans}
                value={overviewQuery.data.completed_dark_pattern_scans}
              />
              <StatCard
                label={s.findings}
                value={overviewQuery.data.findings}
              />
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              <Card>
                <CardHeader>
                  <CardTitle>{s.activeSubsByPlan}</CardTitle>
                </CardHeader>
                <CardContent>
                  {Object.keys(overviewQuery.data.active_subscriptions_by_plan)
                    .length === 0 ? (
                    <EmptyState message={s.noSubs} />
                  ) : (
                    <ul className="space-y-1 text-sm">
                      {Object.entries(
                        overviewQuery.data.active_subscriptions_by_plan,
                      ).map(([code, count]) => (
                        <li key={code} className="flex justify-between">
                          <span>{logPlanLabel(code, logPlanNames, s)}</span>
                          <span className="font-semibold">{count}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>{s.ordersByStatus}</CardTitle>
                </CardHeader>
                <CardContent>
                  {Object.keys(overviewQuery.data.payment_orders_by_status)
                    .length === 0 ? (
                    <EmptyState message={s.noOrders} />
                  ) : (
                    <ul className="space-y-1 text-sm">
                      {Object.entries(
                        overviewQuery.data.payment_orders_by_status,
                      ).map(([status, count]) => (
                        <li key={status} className="flex justify-between">
                          <Badge variant={statusVariant(status)}>
                            {adminStatusLabel(status, lang)}
                          </Badge>
                          <span className="font-semibold">{count}</span>
                        </li>
                      ))}
                    </ul>
                  )}
                </CardContent>
              </Card>
            </div>
          </div>
        ) : null)}

      {tab === 'users' &&
        (usersQuery.isLoading ? (
          <LoadingState />
        ) : usersQuery.isError ? (
          <ErrorState message={localizeAdminError(toApiError(usersQuery.error).message, s)} />
        ) : usersQuery.data ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                onClick={() => {
                  setShowAddUser((v) => !v)
                  setAddError(null)
                  setAddSaved(false)
                }}
              >
                {s.addUser}
              </Button>
              {userActionError ? (
                <p className="text-sm text-destructive">{localizeAdminError(userActionError, s)}</p>
              ) : null}
              {userActionSaved ? (
                <p className="text-sm text-green-700 dark:text-green-400">
                  {localizeAdminNotice(userActionSaved, s)}
                </p>
              ) : null}
            </div>
            {showAddUser ? (
              <Card>
                <CardHeader>
                  <CardTitle>{s.addUser}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-sm text-muted-foreground">{s.newUserNote}</p>
                  <div className="grid gap-3 sm:grid-cols-3">
                    <div className="space-y-1">
                      <Label htmlFor="new-user-name">{s.name}</Label>
                      <Input
                        id="new-user-name"
                        value={newName}
                        onChange={(e) => setNewName(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-user-email">{s.email}</Label>
                      <Input
                        id="new-user-email"
                        type="email"
                        value={newEmail}
                        onChange={(e) => setNewEmail(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-user-password">{s.password}</Label>
                      <Input
                        id="new-user-password"
                        type="password"
                        value={newPassword}
                        onChange={(e) => setNewPassword(e.target.value)}
                      />
                    </div>
                  </div>
                  {addError ? (
                    <p className="text-sm text-destructive">{localizeAdminError(addError, s)}</p>
                  ) : null}
                  {addSaved ? (
                    <p className="text-sm text-green-700 dark:text-green-400">
                      {s.userCreated}
                    </p>
                  ) : null}
                  <div className="flex gap-2">
                    <Button
                      onClick={() => createUserMut.mutate()}
                      disabled={
                        createUserMut.isPending ||
                        !newName.trim() ||
                        !newEmail.trim() ||
                        newPassword.length < 8
                      }
                    >
                      {createUserMut.isPending ? s.creating : s.createUser}
                    </Button>
                    <Button variant="outline" onClick={() => setShowAddUser(false)}>
                      {s.cancel}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ) : null}
            <Card>
              <CardContent className="pt-6">
                {usersQuery.data.items.length === 0 ? (
                  <EmptyState message={s.noUsers} />
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.name}</TableHead>
                        <TableHead>{s.email}</TableHead>
                        <TableHead>{s.provider}</TableHead>
                        <TableHead>{s.verified}</TableHead>
                        <TableHead>{s.admin}</TableHead>
                        <TableHead>{s.active}</TableHead>
                        <TableHead>{s.createdAt}</TableHead>
                        <TableHead>{s.actions}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {usersQuery.data.items.map((u: AdminUser) => {
                        const isSelf = user?.id === u.id
                        return (
                          <TableRow
                            key={u.id}
                            className="cursor-pointer"
                            onClick={() => setSelectedUserId(u.id)}
                          >
                            <TableCell className="font-medium">
                              {u.name}{' '}
                              {isSelf ? (
                                <Badge variant="success">{s.you}</Badge>
                              ) : null}
                            </TableCell>
                            <TableCell>{u.email}</TableCell>
                            <TableCell>{providerLabel(u.provider, lang)}</TableCell>
                            <TableCell>{u.email_verified ? '✓' : '—'}</TableCell>
                            <TableCell>
                              {u.is_platform_admin ? (
                                <Badge variant="success">{s.admin}</Badge>
                              ) : (
                                '—'
                              )}
                            </TableCell>
                            <TableCell>{u.is_active ? '✓' : '—'}</TableCell>
                            <TableCell>{fmtDate(u.created_at)}</TableCell>
                            <TableCell onClick={(e) => e.stopPropagation()}>
                              <div className="flex flex-nowrap gap-1">
                                <Button
                                  variant="outline"
                                  size="sm"
                                  className="w-20 shrink-0 whitespace-nowrap"
                                  disabled={isSelf}
                                  title={isSelf ? s.selfAction : undefined}
                                  onClick={() =>
                                    lockUserMut.mutate({
                                      userId: u.id,
                                      isActive: !u.is_active,
                                    })
                                  }
                                >
                                  {u.is_active ? s.lock : s.unlock}
                                </Button>
                                <Button
                                  variant="outline"
                                  size="sm"
                                  className="w-48 shrink-0 whitespace-nowrap"
                                  disabled={isSelf}
                                  title={isSelf ? s.selfAction : undefined}
                                  onClick={() =>
                                    grantAdminMut.mutate({
                                      userId: u.id,
                                      isPlatformAdmin: !u.is_platform_admin,
                                    })
                                  }
                                >
                                  {u.is_platform_admin
                                    ? s.revokeAdmin
                                    : s.grantAdmin}
                                </Button>
                                <Button
                                  variant="destructive"
                                  size="sm"
                                  className="w-32 shrink-0 whitespace-nowrap"
                                  disabled={isSelf}
                                  title={isSelf ? s.selfAction : undefined}
                                  onClick={() => {
                                    if (window.confirm(s.deleteConfirm)) {
                                      deleteUserMut.mutate(u.id)
                                    }
                                  }}
                                >
                                  {s.deleteUser}
                                </Button>
                              </div>
                            </TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                )}
                <Pager
                  page={usersQuery.data.page}
                  pages={usersQuery.data.pages}
                  onPage={setUsersPage}
                  s={s}
                />
              </CardContent>
            </Card>
            {selectedUserId && userDetailQuery.data ? (
              <Card>
                <CardHeader>
                  <CardTitle>
                    {userDetailQuery.data.name} — {userDetailQuery.data.email}
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-4">
                  <div>
                    <h3 className="mb-2 text-sm font-semibold">{s.editUser}</h3>
                    <p className="mb-2 text-sm text-muted-foreground">
                      {s.emailResetNote}
                    </p>
                    <div className="grid gap-3 sm:grid-cols-2">
                      <div className="space-y-1">
                        <Label htmlFor="edit-user-name">{s.name}</Label>
                        <Input
                          id="edit-user-name"
                          value={editName}
                          onChange={(e) => setEditName(e.target.value)}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="edit-user-email">{s.email}</Label>
                        <Input
                          id="edit-user-email"
                          type="email"
                          value={editEmail}
                          onChange={(e) => setEditEmail(e.target.value)}
                        />
                      </div>
                    </div>
                    {editError ? (
                      <p className="mt-2 text-sm text-destructive">{localizeAdminError(editError, s)}</p>
                    ) : null}
                    {editSaved ? (
                      <p className="mt-2 text-sm text-green-700 dark:text-green-400">
                        {s.userSaved}
                      </p>
                    ) : null}
                    <Button
                      className="mt-3"
                      onClick={() => {
                        const body: Record<string, unknown> = {}
                        if (editName.trim() !== userDetailQuery.data!.name) {
                          body.name = editName.trim()
                        }
                        if (editEmail.trim() !== userDetailQuery.data!.email) {
                          body.email = editEmail.trim()
                        }
                        if (Object.keys(body).length > 0) {
                          updateUserMut.mutate(body)
                        }
                      }}
                      disabled={updateUserMut.isPending}
                    >
                      {updateUserMut.isPending ? s.saving : s.saveUser}
                    </Button>
                  </div>
                  <div
                    className={
                      (userDetailQuery.data.organizations ?? []).length > 0
                        ? 'rounded-lg border-2 border-primary bg-primary/5 p-4'
                        : 'rounded-lg border border-border p-4'
                    }
                  >
                  <h3 className="mb-2 text-sm font-semibold">
                    {s.organizationsOfUser}
                  </h3>
                  <p className="mb-2 text-sm text-muted-foreground">
                    {s.assignExistingOrgNote}
                  </p>
                  {(userDetailQuery.data.organizations ?? []).length === 0 ? (
                    <EmptyState message={s.noOrgs} />
                  ) : (
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{s.organizations}</TableHead>
                          <TableHead>{s.role}</TableHead>
                          <TableHead>{s.plan}</TableHead>
                          <TableHead>{s.subscriptionStatus}</TableHead>
                          <TableHead>{s.assignPlan}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {(userDetailQuery.data.organizations ?? []).map((o) => (
                          <TableRow key={o.organization_id}>
                            <TableCell>{o.organization_name}</TableCell>
                            <TableCell>{memberRoleLabel(o.role, s)}</TableCell>
                            <TableCell>{logPlanLabel(o.plan_code, logPlanNames, s)}</TableCell>
                            <TableCell>
                              {o.subscription_status ? (
                                <Badge
                                  variant={statusVariant(o.subscription_status)}
                                >
                                  {adminStatusLabel(o.subscription_status, lang)}
                                </Badge>
                              ) : (
                                '—'
                              )}
                            </TableCell>
                            <TableCell>
                              <div className="flex flex-wrap items-center gap-2">
                                <Select
                                  value={userOrgPlan[o.organization_id] ?? ''}
                                  onValueChange={(v) =>
                                    setUserOrgPlan((prev) => ({
                                      ...prev,
                                      [o.organization_id]: v,
                                    }))
                                  }
                                >
                                  <SelectTrigger className="w-40">
                                    <SelectValue placeholder={s.plan} />
                                  </SelectTrigger>
                                  <SelectContent>
                                    {(plansQuery.data ?? [])
                                      .filter((pl) => pl.code !== 'free' && !pl.is_hidden)
                                      .map((pl) => (
                                        <SelectItem key={pl.code} value={pl.code}>
                                          {pl.name}
                                        </SelectItem>
                                      ))}
                                  </SelectContent>
                                </Select>
                                <Select
                                  value={userOrgPeriod[o.organization_id] ?? 'monthly'}
                                  onValueChange={(v) =>
                                    setUserOrgPeriod((prev) => ({
                                      ...prev,
                                      [o.organization_id]: v,
                                    }))
                                  }
                                >
                                  <SelectTrigger className="w-32">
                                    <SelectValue placeholder={s.billingPeriod} />
                                  </SelectTrigger>
                                  <SelectContent>
                                    <SelectItem value="monthly">{s.monthly}</SelectItem>
                                    <SelectItem value="yearly">{s.yearly}</SelectItem>
                                  </SelectContent>
                                </Select>
                                <Button
                                  size="sm"
                                  disabled={
                                    userOrgAssignMut.isPending ||
                                    !userOrgPlan[o.organization_id]
                                  }
                                  onClick={() =>
                                    userOrgAssignMut.mutate({
                                      orgId: o.organization_id,
                                      orgName: o.organization_name,
                                      planCode: userOrgPlan[o.organization_id],
                                      period:
                                        userOrgPeriod[o.organization_id] ?? 'monthly',
                                    })
                                  }
                                >
                                  {userOrgAssignMut.isPending
                                    ? s.saving
                                    : s.assignPlan}
                                </Button>
                              </div>
                            </TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  )}
                  {userOrgAssignError ? (
                    <p className="mt-2 text-sm text-destructive">
                      {localizeAdminError(userOrgAssignError, s)}
                    </p>
                  ) : null}
                  {userOrgAssignSaved ? (
                    <p className="mt-2 text-sm text-green-700 dark:text-green-400">
                      {localizeAdminNotice(userOrgAssignSaved, s)}
                    </p>
                  ) : null}
                  </div>
                  <div
                    className={
                      (userDetailQuery.data.organizations ?? []).length === 0
                        ? 'rounded-lg border-2 border-primary bg-primary/5 p-4'
                        : 'rounded-lg border border-border p-4'
                    }
                  >
                    <h3 className="mb-2 text-sm font-semibold">
                      {s.createOrgWithPlan}
                    </h3>
                    <p className="mb-2 text-sm text-muted-foreground">
                      {s.createOrgWithPlanNote}
                    </p>
                    <div className="flex flex-wrap items-end gap-2">
                      <div className="space-y-1">
                        <Label htmlFor="new-org-name">
                          {s.organizationName}
                        </Label>
                        <Input
                          id="new-org-name"
                          value={newOrgName}
                          onChange={(e) => setNewOrgName(e.target.value)}
                        />
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="new-org-plan">{s.plan}</Label>
                        <Select
                          value={newOrgPlanCode}
                          onValueChange={setNewOrgPlanCode}
                        >
                          <SelectTrigger id="new-org-plan" className="w-44">
                            <SelectValue placeholder={s.plan} />
                          </SelectTrigger>
                          <SelectContent>
                            {(plansQuery.data ?? [])
                              .filter((p) => p.code !== 'free' && !p.is_hidden)
                              .map((p) => (
                                <SelectItem key={p.code} value={p.code}>
                                  {p.name}
                                </SelectItem>
                              ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="new-org-period">
                          {s.billingPeriod}
                        </Label>
                        <Select
                          value={newOrgPeriod}
                          onValueChange={setNewOrgPeriod}
                        >
                          <SelectTrigger id="new-org-period" className="w-36">
                            <SelectValue placeholder={s.billingPeriod} />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="monthly">{s.monthly}</SelectItem>
                            <SelectItem value="yearly">{s.yearly}</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                      <Button
                        size="sm"
                        disabled={
                          createOrgWithPlanMut.isPending ||
                          !newOrgName.trim() ||
                          !newOrgPlanCode
                        }
                        onClick={() =>
                          createOrgWithPlanMut.mutate({
                            name: newOrgName.trim(),
                            plan_code: newOrgPlanCode,
                            billing_period: newOrgPeriod,
                          })
                        }
                      >
                        {createOrgWithPlanMut.isPending
                          ? s.creating
                          : s.createOrgWithPlan}
                      </Button>
                    </div>
                    {orgWithPlanError ? (
                      <p className="mt-2 text-sm text-destructive">
                        {localizeAdminError(orgWithPlanError, s)}
                      </p>
                    ) : null}
                    {orgWithPlanSaved ? (
                      <p className="mt-2 text-sm text-green-700 dark:text-green-400">
                        {localizeAdminNotice(orgWithPlanSaved, s)}
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <div className="mb-2 flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold">
                        {s.customerDetail}
                      </h3>
                      <Button
                        variant="outline"
                        size="sm"
                        onClick={() => setShowCustomerDetail((v) => !v)}
                      >
                        {showCustomerDetail
                          ? s.hideCustomerDetail
                          : s.showCustomerDetail}
                      </Button>
                    </div>
                    {showCustomerDetail ? (
                      customerDetailQuery.isLoading ? (
                        <LoadingState />
                      ) : customerDetailQuery.isError ? (
                        <ErrorState
                          message={localizeAdminError(toApiError(customerDetailQuery.error).message, s)}
                        />
                      ) : customerDetailQuery.data ? (
                        <div className="space-y-4">
                          {(customerDetailQuery.data.organizations ?? [])
                            .length === 0 ? (
                            <EmptyState message={s.noOrgs} />
                          ) : (
                            (
                              customerDetailQuery.data as AdminCustomerDetail
                            ).organizations.map((o) => (
                              <div
                                key={o.organization_id}
                                className="space-y-2 rounded-md border p-3"
                              >
                                <h4 className="font-semibold">
                                  {o.organization_name} —{' '}
                                  {logPlanLabel(o.plan_code, logPlanNames, s)}
                                  {o.subscription_status
                                    ? ` (${adminStatusLabel(o.subscription_status, lang)})`
                                    : ''}
                                </h4>
                                <CustomerActivity
                                  activity={o.activity}
                                  s={s}
                                  lang={lang}
                                />
                              </div>
                            ))
                          )}
                        </div>
                      ) : null
                    ) : null}
                  </div>
                </CardContent>
              </Card>
            ) : null}
          </div>
        ) : null)}

      {tab === 'orgs' &&
        (orgsQuery.isLoading ? (
          <LoadingState />
        ) : orgsQuery.isError ? (
          <ErrorState message={localizeAdminError(toApiError(orgsQuery.error).message, s)} />
        ) : orgsQuery.data ? (
          <div className="space-y-4">
            <Card>
              <CardContent className="pt-6">
                {orgActionError ? (
                  <p className="mb-2 text-sm text-destructive">{localizeAdminError(orgActionError, s)}</p>
                ) : null}
                {orgActionSaved ? (
                  <p className="mb-2 text-sm text-green-700 dark:text-green-400">
                    {localizeAdminNotice(orgActionSaved, s)}
                  </p>
                ) : null}
                {orgsQuery.data.items.length === 0 ? (
                  <EmptyState message={s.noOrgs} />
                ) : (
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.createdBy}</TableHead>
                        <TableHead>{s.organizationsCreated}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {orgGroups.map((g) => (
                        <Fragment key={g.key}>
                        <TableRow className="cursor-pointer" onClick={() => setExpandedCreatorId(expandedCreatorId === g.key ? null : g.key)}>
                          <TableCell className="font-medium">
                            <span className="flex items-center gap-1">
                              <Button variant="ghost" size="sm" aria-label={expandedCreatorId === g.key ? s.collapseUser : s.expandUser} aria-expanded={expandedCreatorId === g.key} onClick={(e) => { e.stopPropagation(); setExpandedCreatorId(expandedCreatorId === g.key ? null : g.key) }}>
                                {expandedCreatorId === g.key ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                              </Button>
                              <span>{g.name}{g.email ? <span className="block text-xs font-normal text-muted-foreground">{g.email}</span> : null}</span>
                            </span>
                          </TableCell>
                          <TableCell>{g.orgs.length}</TableCell>
                        </TableRow>
                        {expandedCreatorId === g.key ? (
                          <TableRow>
                            <TableCell colSpan={2} className="bg-muted/20">
                              <Table>
                                <TableHeader>
                                  <TableRow>
                                    <TableHead>{s.organizations}</TableHead>
                                    <TableHead>{s.members}</TableHead>
                                    <TableHead>{s.websitesCount}</TableHead>
                                    <TableHead>{s.plan}</TableHead>
                                    <TableHead>{s.subscriptionStatus}</TableHead>
                                    <TableHead>{s.billingPeriod}</TableHead>
                                    <TableHead>{s.endAt}</TableHead>
                                    <TableHead>{s.createdAt}</TableHead>
                                    <TableHead>{s.actions}</TableHead>
                                  </TableRow>
                                </TableHeader>
                                <TableBody>
                      {g.orgs.map((o: AdminOrganization) => (
                        <Fragment key={o.id}>
                        <TableRow
                          className="cursor-pointer"
                          onClick={() => {
                            setSelectedOrgId(
                              selectedOrgId === o.id ? null : o.id,
                            )
                            setOwnerEmail('')
                            setOwnerGrantError(null)
                            setOwnerGrantSaved(null)
                          }}
                        >
                          <TableCell className="font-medium">
                            <span className="flex items-center gap-1">
                              <Button
                                variant="ghost"
                                size="sm"
                                aria-label={
                                  selectedOrgId === o.id
                                    ? s.collapseOrg
                                    : s.expandOrg
                                }
                                aria-expanded={selectedOrgId === o.id}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  setSelectedOrgId(
                                    selectedOrgId === o.id ? null : o.id,
                                  )
                                  setOwnerEmail('')
                                  setOwnerGrantError(null)
                                  setOwnerGrantSaved(null)
                                }}
                              >
                                {selectedOrgId === o.id ? (
                                  <ChevronDown className="h-4 w-4" />
                                ) : (
                                  <ChevronRight className="h-4 w-4" />
                                )}
                              </Button>
                              {o.name}
                            </span>
                          </TableCell>
                          <TableCell>{o.members}</TableCell>
                          <TableCell>{o.websites}</TableCell>
                          <TableCell>{logPlanLabel(o.plan_code, logPlanNames, s)}</TableCell>
                          <TableCell>
                            {o.subscription_status ? (
                              <Badge
                                variant={statusVariant(o.subscription_status)}
                              >
                                {adminStatusLabel(o.subscription_status, lang)}
                              </Badge>
                            ) : (
                              '—'
                            )}
                          </TableCell>
                          <TableCell>
                            {o.subscription_billing_period
                              ? o.subscription_billing_period === 'yearly'
                                ? s.yearly
                                : s.monthly
                              : '—'}
                          </TableCell>
                          <TableCell>
                            {fmtDate(o.subscription_end_at)}
                          </TableCell>
                          <TableCell>{fmtDate(o.created_at)}</TableCell>
                          <TableCell>
                            <Button
                              variant="destructive"
                              size="sm"
                              className="w-36 shrink-0 whitespace-nowrap"
                              onClick={(e) => {
                                e.stopPropagation()
                                if (
                                  window.confirm(
                                    s.deleteOrgConfirm.replace('{name}', o.name),
                                  )
                                ) {
                                  deleteOrgMut.mutate(o.id)
                                }
                              }}
                            >
                              {s.deleteOrg}
                            </Button>
                          </TableCell>
                        </TableRow>
                        {selectedOrgId === o.id ? (
                          <TableRow>
                            <TableCell colSpan={10} className="bg-muted/30">
                              {orgDetailQuery.isLoading ? (
                                <LoadingState />
                              ) : orgDetailQuery.isError ? (
                                <ErrorState
                                  message={localizeAdminError(toApiError(orgDetailQuery.error).message, s)}
                                />
                              ) : orgDetailQuery.data ? (
                                <div className="space-y-4 py-2">
                  <p className="text-sm text-muted-foreground">
                    {s.createdBy}:{' '}
                    {orgDetailQuery.data.created_by
                      ? `${orgDetailQuery.data.created_by.name} (${orgDetailQuery.data.created_by.email})${orgDetailQuery.data.created_by.account_deleted ? ` — ${s.creatorAccountDeleted}` : ''}`
                      : '—'}
                  </p>
                  <div>
                    <h3 className="mb-2 text-sm font-semibold">{s.usage}</h3>
                    <p className="text-sm text-muted-foreground">
                      {s.websitesUsed}:{' '}
                      {orgDetailQuery.data.entitlements?.websites_used ?? '—'}/
                      {orgDetailQuery.data.entitlements?.websites_limit ?? '—'}
                      {' · '}
                      {s.browserScansThisMonth}:{' '}
                      {orgDetailQuery.data.entitlements
                        ?.browser_scans_used_this_month ?? '—'}
                      /
                      {orgDetailQuery.data.entitlements?.browser_scans_limit ??
                        '—'}
                    </p>
                  </div>
                  <div>
                    <h3 className="mb-2 text-sm font-semibold">
                      {s.currentSubscription}
                    </h3>
                    {orgDetailQuery.data.subscription_status ? (
                      <p className="text-sm text-muted-foreground">
                        {logPlanLabel(orgDetailQuery.data.plan_code, logPlanNames, s)} ·{' '}
                        <Badge
                          variant={statusVariant(
                            orgDetailQuery.data.subscription_status,
                          )}
                        >
                          {adminStatusLabel(orgDetailQuery.data.subscription_status, lang)}
                        </Badge>{' '}
                        {orgDetailQuery.data.subscription_billing_period
                          ? orgDetailQuery.data.subscription_billing_period ===
                            'yearly'
                            ? s.yearly
                            : s.monthly
                          : '—'}
                        {' · '}
                        {s.endAt}: {fmtDate(orgDetailQuery.data.subscription_end_at)}
                      </p>
                    ) : (
                      <p className="text-sm text-muted-foreground">
                        {s.noSubscription}
                      </p>
                    )}
                    {orgDetailQuery.data.subscription_id &&
                    orgDetailQuery.data.subscription_status === 'active' ? (
                      <Button
                        variant="destructive"
                        size="sm"
                        className="mt-2"
                        onClick={() => {
                          if (window.confirm(s.cancelSubConfirm)) {
                            cancelSubMut.mutate(
                              orgDetailQuery.data.subscription_id!,
                            )
                          }
                        }}
                      >
                        {s.cancelSubscription}
                      </Button>
                    ) : null}
                    <p className="mt-3 text-sm text-muted-foreground">
                      {s.assignPlanNote}
                    </p>
                    <div className="mt-2 flex flex-wrap items-end gap-2">
                      <div className="space-y-1">
                        <Label htmlFor="assign-plan">{s.plan}</Label>
                        <Select
                          value={assignPlanCode}
                          onValueChange={setAssignPlanCode}
                        >
                          <SelectTrigger id="assign-plan" className="w-44">
                            <SelectValue placeholder={s.plan} />
                          </SelectTrigger>
                          <SelectContent>
                            {(plansQuery.data ?? [])
                              .filter((p) => p.code !== 'free' && !p.is_hidden)
                              .map((p) => (
                                <SelectItem key={p.code} value={p.code}>
                                  {p.name}
                                </SelectItem>
                              ))}
                          </SelectContent>
                        </Select>
                      </div>
                      <div className="space-y-1">
                        <Label htmlFor="assign-period">{s.billingPeriod}</Label>
                        <Select value={assignPeriod} onValueChange={setAssignPeriod}>
                          <SelectTrigger id="assign-period" className="w-36">
                            <SelectValue placeholder={s.billingPeriod} />
                          </SelectTrigger>
                          <SelectContent>
                            <SelectItem value="monthly">{s.monthly}</SelectItem>
                            <SelectItem value="yearly">{s.yearly}</SelectItem>
                          </SelectContent>
                        </Select>
                      </div>
                      <Button
                        size="sm"
                        disabled={!assignPlanCode || assignSubMut.isPending}
                        onClick={() =>
                          assignSubMut.mutate({
                            orgId: orgDetailQuery.data.id,
                            planCode: assignPlanCode,
                            period: assignPeriod,
                          })
                        }
                      >
                        {assignSubMut.isPending ? s.saving : s.assignPlan}
                      </Button>
                    </div>
                    {assignError ? (
                      <p className="mt-2 text-sm text-destructive">{localizeAdminError(assignError, s)}</p>
                    ) : null}
                    {assignSaved ? (
                      <p className="mt-2 text-sm text-green-700 dark:text-green-400">
                        {s.planAssigned}
                      </p>
                    ) : null}
                    {subEditError ? (
                      <p className="mt-2 text-sm text-destructive">{localizeAdminError(subEditError, s)}</p>
                    ) : null}
                    {subEditSaved ? (
                      <p className="mt-2 text-sm text-green-700 dark:text-green-400">
                        {localizeAdminNotice(subEditSaved, s)}
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <h3 className="mb-2 text-sm font-semibold">
                      {s.memberList}
                    </h3>
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>{s.name}</TableHead>
                          <TableHead>{s.email}</TableHead>
                          <TableHead>{s.role}</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {(orgDetailQuery.data.member_list ?? []).map((m) => (
                          <TableRow key={m.user_id}>
                            <TableCell>{m.name}</TableCell>
                            <TableCell>{m.email}</TableCell>
                            <TableCell>{memberRoleLabel(m.role, s)}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                    <p className="mt-3 text-sm text-muted-foreground">
                      {s.grantOwnerNote}
                    </p>
                    <div className="mt-2 flex flex-wrap items-end gap-2">
                      <div className="space-y-1">
                        <Label htmlFor="grant-owner-email">
                          {s.grantOwnerEmail}
                        </Label>
                        <Input
                          id="grant-owner-email"
                          type="email"
                          className="w-72 max-w-full"
                          value={ownerEmail}
                          onChange={(e) => setOwnerEmail(e.target.value)}
                          placeholder="user@example.com"
                        />
                      </div>
                      <Button
                        size="sm"
                        disabled={!ownerEmail.trim() || grantOwnerMut.isPending}
                        onClick={() => {
                          const email = ownerEmail.trim()
                          if (
                            window.confirm(
                              s.grantOwnerConfirm
                                .replace('{org}', orgDetailQuery.data.name)
                                .replace('{email}', email),
                            )
                          ) {
                            grantOwnerMut.mutate({
                              orgId: orgDetailQuery.data.id,
                              email,
                            })
                          }
                        }}
                      >
                        {grantOwnerMut.isPending ? s.saving : s.grantOwner}
                      </Button>
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={!ownerEmail.trim() || transferCreatorMut.isPending}
                        onClick={() => {
                          const email = ownerEmail.trim()
                          if (
                            window.confirm(
                              s.transferCreatorConfirm
                                .replace('{org}', orgDetailQuery.data.name)
                                .replace('{email}', email),
                            )
                          ) {
                            transferCreatorMut.mutate({
                              orgId: orgDetailQuery.data.id,
                              email,
                            })
                          }
                        }}
                      >
                        {transferCreatorMut.isPending ? s.saving : s.transferCreator}
                      </Button>
                    </div>
                    {ownerGrantError ? (
                      <p className="mt-2 text-sm text-destructive">
                        {localizeAdminError(ownerGrantError, s)}
                      </p>
                    ) : null}
                    {ownerGrantSaved ? (
                      <p className="mt-2 text-sm text-green-700 dark:text-green-400">
                        {localizeAdminNotice(ownerGrantSaved, s)}
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <h3 className="mb-2 text-sm font-semibold">
                      {s.websiteList}
                    </h3>
                    {(orgDetailQuery.data.website_list ?? []).length === 0 ? (
                      <EmptyState message={s.noData} />
                    ) : (
                      <Table>
                        <TableHeader>
                          <TableRow>
                            <TableHead>{s.name}</TableHead>
                            <TableHead>URL</TableHead>
                            <TableHead>{s.status}</TableHead>
                          </TableRow>
                        </TableHeader>
                        <TableBody>
                          {(orgDetailQuery.data.website_list ?? []).map((w) => (
                            <TableRow key={w.id}>
                              <TableCell>{w.name}</TableCell>
                              <TableCell className="break-all">{w.url}</TableCell>
                              <TableCell>
                                <Badge variant={statusVariant(w.status)}>
                                  {adminStatusLabel(w.status, lang)}
                                </Badge>
                              </TableCell>
                            </TableRow>
                          ))}
                        </TableBody>
                      </Table>
                    )}
                  </div>
                </div>
                              ) : null}
                            </TableCell>
                          </TableRow>
                        ) : null}
                        </Fragment>
                      ))}
                                </TableBody>
                              </Table>
                            </TableCell>
                          </TableRow>
                        ) : null}
                        </Fragment>
                      ))}
                    </TableBody>
                  </Table>
                )}
                <Pager
                  page={orgsQuery.data.page}
                  pages={orgsQuery.data.pages}
                  onPage={setOrgsPage}
                  s={s}
                />
              </CardContent>
            </Card>
          </div>
        ) : null)}

      {tab === 'billing' && (
        <div className="space-y-4">
          <Card>
            <CardHeader>
              <CardTitle>{s.subscription}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {overviewQuery.data ? (
                <p className="text-sm text-muted-foreground">
                  {overviewQuery.data.organizations_on_free} {s.orgsOnFree}
                </p>
              ) : null}
              <div className="flex flex-wrap gap-2">
                <Select
                  value={subPlan}
                  onValueChange={(v) => {
                    setSubPlan(v)
                    setSubsPage(1)
                  }}
                >
                  <SelectTrigger className="w-44">
                    <SelectValue placeholder={s.plan} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">{s.all}</SelectItem>
                    {(plansQuery.data ?? []).map((p) => (
                      <SelectItem key={p.code} value={p.code}>
                        {p.name}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {subsQuery.isLoading ? (
                <LoadingState />
              ) : subsQuery.isError ? (
                <ErrorState message={localizeAdminError(toApiError(subsQuery.error).message, s)} />
              ) : subGroups.length === 0 ? (
                <EmptyState message={s.noSubs} />
              ) : (
                <>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.createdBy}</TableHead>
                        <TableHead>{s.subscription}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {subGroups.map((g) => (
                        <Fragment key={g.key}>
                        <TableRow className="cursor-pointer" onClick={() => setExpandedSubCreatorId(expandedSubCreatorId === g.key ? null : g.key)}>
                          <TableCell className="font-medium">
                            <span className="flex items-center gap-1">
                              <Button variant="ghost" size="sm" aria-label={expandedSubCreatorId === g.key ? s.collapseUser : s.expandUser} aria-expanded={expandedSubCreatorId === g.key} onClick={(e) => { e.stopPropagation(); setExpandedSubCreatorId(expandedSubCreatorId === g.key ? null : g.key) }}>
                                {expandedSubCreatorId === g.key ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
                              </Button>
                              <span>{g.name}{g.email ? <span className="block text-xs font-normal text-muted-foreground">{g.email}</span> : null}</span>
                            </span>
                          </TableCell>
                          <TableCell>{g.subs.length}</TableCell>
                        </TableRow>
                        {expandedSubCreatorId === g.key ? (
                          <TableRow>
                            <TableCell colSpan={2} className="bg-muted/20">
                              <Table>
                                <TableHeader>
                                  <TableRow>
                                    <TableHead>{s.organizations}</TableHead>
                                    <TableHead>{s.plan}</TableHead>
                                    <TableHead>{s.billingPeriod}</TableHead>
                                    <TableHead>{s.status}</TableHead>
                                    <TableHead>{s.createdAt}</TableHead>
                                    <TableHead>{s.endAt}</TableHead>
                                    <TableHead>{s.actions}</TableHead>
                                  </TableRow>
                                </TableHeader>
                                <TableBody>
                      {g.subs.map((sub) => (
                        <Fragment key={sub.id}>
                        <TableRow
                          className="cursor-pointer"
                          onClick={() =>
                            setExpandedSubOrgId(
                              expandedSubOrgId === sub.organization_id
                                ? null
                                : sub.organization_id,
                            )
                          }
                        >
                          <TableCell className="font-medium">
                            <span className="flex items-center gap-1">
                              <Button
                                variant="ghost"
                                size="sm"
                                aria-label={
                                  expandedSubOrgId === sub.organization_id
                                    ? s.collapseOrg
                                    : s.expandOrg
                                }
                                aria-expanded={
                                  expandedSubOrgId === sub.organization_id
                                }
                                onClick={(e) => {
                                  e.stopPropagation()
                                  setExpandedSubOrgId(
                                    expandedSubOrgId === sub.organization_id
                                      ? null
                                      : sub.organization_id,
                                  )
                                }}
                              >
                                {expandedSubOrgId === sub.organization_id ? (
                                  <ChevronDown className="h-4 w-4" />
                                ) : (
                                  <ChevronRight className="h-4 w-4" />
                                )}
                              </Button>
                              {sub.organization_name}
                            </span>
                          </TableCell>
                          <TableCell>{sub.plan.name}</TableCell>
                          <TableCell>
                            {sub.billing_period === 'yearly' ? s.yearly : s.monthly}
                          </TableCell>
                          <TableCell>
                            <Badge variant={statusVariant(sub.status)}>
                              {adminStatusLabel(sub.status, lang)}
                            </Badge>
                          </TableCell>
                          <TableCell>{fmtDate(sub.created_at)}</TableCell>
                          <TableCell>{fmtDate(sub.end_at)}</TableCell>
                          <TableCell>
                            <div className="flex flex-nowrap gap-1">
                              <Button
                                variant="outline"
                                size="sm"
                                className="w-40 shrink-0 whitespace-nowrap"
                                disabled={sub.status !== 'active'}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  setEditSubId(sub.id)
                                  setEditSubPlan(sub.plan.code)
                                  setEditSubPeriod(sub.billing_period)
                                  setEditSubEndAt(
                                    sub.end_at ? sub.end_at.slice(0, 16) : '',
                                  )
                                  setSubEditError(null)
                                  setSubEditSaved(null)
                                }}
                              >
                                {s.editSubscription}
                              </Button>
                              <Button
                                variant="destructive"
                                size="sm"
                                className="w-40 shrink-0 whitespace-nowrap"
                                disabled={sub.status !== 'active'}
                                onClick={(e) => {
                                  e.stopPropagation()
                                  if (window.confirm(s.cancelSubConfirm)) {
                                    cancelSubMut.mutate(sub.id)
                                  }
                                }}
                              >
                                {s.cancelSubscription}
                              </Button>
                            </div>
                          </TableCell>
                        </TableRow>
                        {expandedSubOrgId === sub.organization_id ? (
                          <TableRow>
                            <TableCell colSpan={7} className="bg-muted/30">
                              {subOrgDetailQuery.isLoading ? (
                                <LoadingState />
                              ) : subOrgDetailQuery.isError ? (
                                <ErrorState
                                  message={localizeAdminError(toApiError(subOrgDetailQuery.error).message, s)}
                                />
                              ) : subOrgDetailQuery.data ? (
                                <div className="space-y-4 py-2">
                                  <p className="text-sm text-muted-foreground">
                                    {s.createdBy}:{' '}
                                    {subOrgDetailQuery.data.created_by
                                      ? `${subOrgDetailQuery.data.created_by.name} (${subOrgDetailQuery.data.created_by.email})${subOrgDetailQuery.data.created_by.account_deleted ? ` — ${s.creatorAccountDeleted}` : ''}`
                                      : '—'}
                                  </p>
                                  <div>
                                    <h3 className="mb-2 text-sm font-semibold">{s.usage}</h3>
                                    <p className="text-sm text-muted-foreground">
                                      {s.websitesUsed}:{' '}
                                      {subOrgDetailQuery.data.entitlements?.websites_used ?? '—'}/
                                      {subOrgDetailQuery.data.entitlements?.websites_limit ?? '—'}
                                      {' · '}
                                      {s.browserScansThisMonth}:{' '}
                                      {subOrgDetailQuery.data.entitlements?.browser_scans_used_this_month ?? '—'}/
                                      {subOrgDetailQuery.data.entitlements?.browser_scans_limit ?? '—'}
                                    </p>
                                  </div>
                                  <div>
                                    <h3 className="mb-2 text-sm font-semibold">{s.memberList}</h3>
                                    <Table>
                                      <TableHeader>
                                        <TableRow>
                                          <TableHead>{s.name}</TableHead>
                                          <TableHead>{s.email}</TableHead>
                                          <TableHead>{s.role}</TableHead>
                                        </TableRow>
                                      </TableHeader>
                                      <TableBody>
                                        {(subOrgDetailQuery.data.member_list ?? []).map((m) => (
                                          <TableRow key={m.user_id}>
                                            <TableCell>{m.name}</TableCell>
                                            <TableCell>{m.email}</TableCell>
                                            <TableCell>{memberRoleLabel(m.role, s)}</TableCell>
                                          </TableRow>
                                        ))}
                                      </TableBody>
                                    </Table>
                                  </div>
                                  <div>
                                    <h3 className="mb-2 text-sm font-semibold">{s.websiteList}</h3>
                                    {(subOrgDetailQuery.data.website_list ?? []).length === 0 ? (
                                      <EmptyState message={s.noData} />
                                    ) : (
                                      <Table>
                                        <TableHeader>
                                          <TableRow>
                                            <TableHead>{s.name}</TableHead>
                                            <TableHead>URL</TableHead>
                                            <TableHead>{s.status}</TableHead>
                                          </TableRow>
                                        </TableHeader>
                                        <TableBody>
                                          {(subOrgDetailQuery.data.website_list ?? []).map((w) => (
                                            <TableRow key={w.id}>
                                              <TableCell>{w.name}</TableCell>
                                              <TableCell className="break-all">{w.url}</TableCell>
                                              <TableCell>
                                                <Badge variant={statusVariant(w.status)}>{adminStatusLabel(w.status, lang)}</Badge>
                                              </TableCell>
                                            </TableRow>
                                          ))}
                                        </TableBody>
                                      </Table>
                                    )}
                                  </div>
                                </div>
                              ) : null}
                            </TableCell>
                          </TableRow>
                        ) : null}
                        </Fragment>
                      ))}
                                </TableBody>
                              </Table>
                            </TableCell>
                          </TableRow>
                        ) : null}
                        </Fragment>
                      ))}
                    </TableBody>
                  </Table>
                  {subEditError ? (
                    <p className="mt-2 text-sm text-destructive">{localizeAdminError(subEditError, s)}</p>
                  ) : null}
                  {subEditSaved ? (
                    <p className="mt-2 text-sm text-green-700 dark:text-green-400">
                      {localizeAdminNotice(subEditSaved, s)}
                    </p>
                  ) : null}
                  {editSubId ? (
                    <Card className="mt-4">
                      <CardHeader>
                        <CardTitle>{s.editSubscription}</CardTitle>
                      </CardHeader>
                      <CardContent className="space-y-3">
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div className="space-y-1">
                            <Label htmlFor="edit-sub-plan">{s.plan}</Label>
                            <Select
                              value={editSubPlan}
                              onValueChange={setEditSubPlan}
                            >
                              <SelectTrigger id="edit-sub-plan">
                                <SelectValue placeholder={s.plan} />
                              </SelectTrigger>
                              <SelectContent>
                                {(plansQuery.data ?? [])
                                .filter(
                                  (p) => !p.is_hidden || p.code === editSubPlan,
                                )
                                .map((p) => (
                                  <SelectItem key={p.code} value={p.code}>
                                    {p.name}
                                  </SelectItem>
                                ))}
                              </SelectContent>
                            </Select>
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor="edit-sub-period">{s.billingPeriod}</Label>
                            <Select
                              value={editSubPeriod}
                              onValueChange={setEditSubPeriod}
                            >
                              <SelectTrigger id="edit-sub-period">
                                <SelectValue placeholder={s.billingPeriod} />
                              </SelectTrigger>
                              <SelectContent>
                                <SelectItem value="monthly">{s.monthly}</SelectItem>
                                <SelectItem value="yearly">{s.yearly}</SelectItem>
                              </SelectContent>
                            </Select>
                          </div>
                          <div className="space-y-1">
                            <Label htmlFor="edit-sub-end">{s.newEndAt}</Label>
                            <DateField
                              id="edit-sub-end"
                              value={editSubEndAt}
                              onChange={setEditSubEndAt}
                              onValidityChange={setEditSubEndValid}
                              lang={lang}
                              withTime
                            />
                          </div>
                        </div>
                        <div className="flex gap-2">
                          <Button
                            onClick={() => {
                              const body: Record<string, unknown> = {}
                              if (editSubPlan) body.plan_code = editSubPlan
                              body.billing_period = editSubPeriod
                              if (editSubEndAt.trim()) {
                                body.end_at = new Date(
                                  editSubEndAt,
                                ).toISOString()
                              }
                              updateSubMut.mutate(body)
                            }}
                            disabled={updateSubMut.isPending || !editSubEndValid}
                          >
                            {updateSubMut.isPending
                              ? s.saving
                              : s.saveSubscription}
                          </Button>
                          <Button
                            variant="outline"
                            onClick={() => setEditSubId(null)}
                          >
                            {s.cancel}
                          </Button>
                        </div>
                      </CardContent>
                    </Card>
                  ) : null}
                  {subsQuery.data ? (
                    <Pager
                      page={subsQuery.data.page}
                      pages={subsQuery.data.pages}
                      onPage={setSubsPage}
                      s={s}
                    />
                  ) : null}
                </>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle>{s.order}</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="flex flex-wrap gap-2">
                <Select
                  value={orderStatus}
                  onValueChange={(v) => {
                    setOrderStatus(v)
                    setOrdersPage(1)
                  }}
                >
                  <SelectTrigger className="w-44">
                    <SelectValue placeholder={s.status} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="all">{s.all}</SelectItem>
                    {['pending', 'paid', 'failed'].map((st) => (
                      <SelectItem key={st} value={st}>
                        {adminStatusLabel(st, lang)}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              {ordersQuery.isLoading ? (
                <LoadingState />
              ) : ordersQuery.isError ? (
                <ErrorState message={localizeAdminError(toApiError(ordersQuery.error).message, s)} />
              ) : ordersQuery.data?.items.length === 0 ? (
                <EmptyState message={s.noOrders} />
              ) : (
                <>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>{s.txnRef}</TableHead>
                        <TableHead>{s.organizations}</TableHead>
                        <TableHead>{s.plan}</TableHead>
                        <TableHead>{s.amount}</TableHead>
                        <TableHead>{s.status}</TableHead>
                        <TableHead>{s.paidAt}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {(ordersQuery.data?.items ?? []).map((o) => (
                        <TableRow key={o.id}>
                          <TableCell className="font-mono text-xs">
                            {o.txn_ref}
                          </TableCell>
                          <TableCell>{o.organization_name}</TableCell>
                          <TableCell>{logPlanLabel(o.plan_code, logPlanNames, s)}</TableCell>
                          <TableCell>{fmtVnd(o.amount_vnd)}</TableCell>
                          <TableCell>
                            <Badge variant={statusVariant(o.status)}>
                              {adminStatusLabel(o.status, lang)}
                            </Badge>
                          </TableCell>
                          <TableCell>{fmtDate(o.paid_at)}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                  {ordersQuery.data ? (
                    <Pager
                      page={ordersQuery.data.page}
                      pages={ordersQuery.data.pages}
                      onPage={setOrdersPage}
                      s={s}
                    />
                  ) : null}
                </>
              )}
            </CardContent>
          </Card>
        </div>
      )}

      {tab === 'plans' &&
        (plansQuery.isLoading ? (
          <LoadingState />
        ) : plansQuery.isError ? (
          <ErrorState message={localizeAdminError(toApiError(plansQuery.error).message, s)} />
        ) : plansQuery.data ? (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                onClick={() => {
                  setShowAddPlan((v) => !v)
                  setCreatePlanError(null)
                  setCreatePlanSaved(false)
                }}
              >
                {s.addPlan}
              </Button>
              {planActionError ? (
                <p className="text-sm text-destructive">{localizeAdminError(planActionError, s)}</p>
              ) : null}
              {planActionSaved ? (
                <p className="text-sm text-green-700 dark:text-green-400">
                  {localizeAdminNotice(planActionSaved, s)}
                </p>
              ) : null}
            </div>
            {showAddPlan ? (
              <Card>
                <CardHeader>
                  <CardTitle>{s.addPlan}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-code">{s.planCode}</Label>
                      <Input
                        id="new-plan-code"
                        value={newPlanCode}
                        onChange={(e) => setNewPlanCode(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-name">{s.planName}</Label>
                      <Input
                        id="new-plan-name"
                        value={newPlanName}
                        onChange={(e) => setNewPlanName(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-price">{s.price}</Label>
                      <Input
                        id="new-plan-price"
                        inputMode="numeric"
                        value={newPlanPrice}
                        onChange={(e) => setNewPlanPrice(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-price-yearly">
                        {s.priceYearly}
                      </Label>
                      <Input
                        id="new-plan-price-yearly"
                        inputMode="numeric"
                        value={newPlanPriceYearly}
                        onChange={(e) => setNewPlanPriceYearly(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-orgs">{s.maxOrgs}</Label>
                      <Input
                        id="new-plan-orgs"
                        inputMode="numeric"
                        value={newPlanOrgs}
                        onChange={(e) => setNewPlanOrgs(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-scans">{s.maxBrowserScans}</Label>
                      <Input
                        id="new-plan-scans"
                        inputMode="numeric"
                        value={newPlanBrowserScans}
                        onChange={(e) => setNewPlanBrowserScans(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-pm-premium">{s.processMiningPremium}</Label>
                      <label className="flex items-center gap-2 rounded-md border border-input bg-background px-3 py-2 text-sm">
                        <input
                          id="new-plan-pm-premium"
                          type="checkbox"
                          role="switch"
                          aria-checked={newPlanPmPremium}
                          className="h-4 w-4 accent-primary"
                          checked={newPlanPmPremium}
                          onChange={(e) => setNewPlanPmPremium(e.target.checked)}
                        />
                        {newPlanPmPremium ? s.premiumActivated : s.premiumNotActivated}
                      </label>
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-desc">{s.description}</Label>
                      <Input
                        id="new-plan-desc"
                        value={newPlanDesc}
                        onChange={(e) => setNewPlanDesc(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="new-plan-features">{s.features}</Label>
                      <textarea
                        id="new-plan-features"
                        rows={4}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                        value={newPlanFeatures}
                        onChange={(e) => setNewPlanFeatures(e.target.value)}
                      />
                    </div>
                  </div>
                  {createPlanError ? (
                    <p className="text-sm text-destructive">{localizeAdminError(createPlanError, s)}</p>
                  ) : null}
                  {createPlanSaved ? (
                    <p className="text-sm text-green-700 dark:text-green-400">
                      {s.planCreated}
                    </p>
                  ) : null}
                  <div className="flex gap-2">
                    <Button
                      onClick={createPlan}
                      disabled={
                        createPlanMut.isPending ||
                        !newPlanCode.trim() ||
                        !newPlanName.trim() ||
                        !newPlanPrice.trim() ||
                        !newPlanPriceYearly.trim()
                      }
                    >
                      {createPlanMut.isPending ? s.creating : s.addPlan}
                    </Button>
                    <Button variant="outline" onClick={() => setShowAddPlan(false)}>
                      {s.cancel}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ) : null}
            {suggestedFeatured ? (
              <Card>
                <CardContent className="flex flex-wrap items-center gap-3 pt-6">
                  <p className="text-sm">
                    {s.featuredSuggestion.replace('{name}', suggestedFeatured.name)}
                  </p>
                  <Button
                    size="sm"
                    disabled={
                      suggestedFeatured.is_featured || setFeaturedMut.isPending
                    }
                    onClick={() => setFeaturedMut.mutate(suggestedFeatured.id)}
                  >
                    {s.useSuggestion}
                  </Button>
                </CardContent>
              </Card>
            ) : null}
            <Card>
              <CardContent className="pt-6">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{s.plan}</TableHead>
                      <TableHead>{s.price}</TableHead>
                      <TableHead>{s.priceYearly}</TableHead>
                      <TableHead>{s.maxBrowserScans}</TableHead>
                      <TableHead>{s.maxOrgs}</TableHead>
                      <TableHead>{s.processMiningPremium}</TableHead>
                      <TableHead>{s.actions}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {plansQuery.data.map((p) => (
                      <TableRow key={p.id}>
                        <TableCell className="font-medium">
                          {p.name}
                          {p.is_featured ? (
                            <span className="ml-2 rounded-md bg-primary/10 px-2 py-0.5 text-[11px] font-bold text-primary">
                              {s.featuredPlan}
                            </span>
                          ) : null}
                          {p.is_hidden ? (
                            <span className="ml-2 rounded-md bg-muted px-2 py-0.5 text-[11px] font-bold text-muted-foreground">
                              {s.hiddenBadge}
                            </span>
                          ) : null}
                        </TableCell>
                        <TableCell>{fmtVnd(p.price_monthly_vnd)}</TableCell>
                        <TableCell>{fmtVnd(p.price_yearly_vnd)}</TableCell>
                        <TableCell>
                          {p.max_browser_scans_per_month === null
                            ? '—'
                            : p.max_browser_scans_per_month}
                        </TableCell>
                        <TableCell>
                          {p.max_organizations === null
                            ? '—'
                            : p.max_organizations}
                        </TableCell>
                        <TableCell>
                          {processMiningPremiumLabel(p.process_mining_premium_enabled, lang)}
                        </TableCell>
                        <TableCell>
                          <div className="flex flex-nowrap gap-1">
                            <Button
                              variant="outline"
                              size="sm"
                              className="w-24 shrink-0 whitespace-nowrap"
                              onClick={() => pickPlan(p)}
                            >
                              {s.editPlan}
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              className="w-36 shrink-0 whitespace-nowrap"
                              disabled={p.is_featured || setFeaturedMut.isPending}
                              onClick={() => setFeaturedMut.mutate(p.id)}
                            >
                              {s.setFeatured}
                            </Button>
                            <Button
                              variant="outline"
                              size="sm"
                              className="w-28 shrink-0 whitespace-nowrap"
                              disabled={
                                p.code === 'free' ||
                                hidePlanMut.isPending ||
                                unhidePlanMut.isPending
                              }
                              title={p.code === 'free' ? s.errHideFreePlan : undefined}
                              onClick={() => {
                                if (p.is_hidden) {
                                  if (
                                    window.confirm(
                                      s.unhidePlanConfirm.replace('{name}', p.name),
                                    )
                                  ) {
                                    unhidePlanMut.mutate(p)
                                  }
                                } else if (
                                  window.confirm(
                                    s.hidePlanConfirm.replace('{name}', p.name),
                                  )
                                ) {
                                  hidePlanMut.mutate(p)
                                }
                              }}
                            >
                              {p.is_hidden ? s.unhidePlan : s.hidePlan}
                            </Button>
                            <Button
                              variant="destructive"
                              size="sm"
                              className="w-28 shrink-0 whitespace-nowrap"
                              disabled={p.is_sample}
                              title={p.is_sample ? s.seededPlanNote : undefined}
                              onClick={() => {
                                if (
                                  window.confirm(
                                    s.deletePlanConfirm.replace('{name}', p.name),
                                  )
                                ) {
                                  deletePlanMut.mutate(p.id)
                                }
                              }}
                            >
                              {s.deletePlan}
                            </Button>
                          </div>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
            {editPlanId ? (
              <Card>
                <CardHeader>
                  <CardTitle>{s.editPlan}</CardTitle>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-sm text-muted-foreground">{s.planNote}</p>
                  <div className="grid gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label htmlFor="plan-name">{s.planName}</Label>
                      <Input
                        id="plan-name"
                        value={planName}
                        onChange={(e) => setPlanName(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="plan-price">{s.price}</Label>
                      <Input
                        id="plan-price"
                        inputMode="numeric"
                        value={price}
                        onChange={(e) => setPrice(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="plan-price-yearly">{s.priceYearly}</Label>
                      <Input
                        id="plan-price-yearly"
                        inputMode="numeric"
                        value={priceYearly}
                        onChange={(e) => setPriceYearly(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="plan-scans">{s.maxBrowserScans}</Label>
                      <Input
                        id="plan-scans"
                        inputMode="numeric"
                        value={maxBrowserScans}
                        onChange={(e) => setMaxBrowserScans(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="plan-orgs">{s.maxOrgs}</Label>
                      <Input
                        id="plan-orgs"
                        inputMode="numeric"
                        value={maxOrgs}
                        onChange={(e) => setMaxOrgs(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="plan-pm-premium">{s.processMiningPremium}</Label>
                      <label className="flex items-center gap-2 rounded-md border border-input bg-background px-3 py-2 text-sm">
                        <input
                          id="plan-pm-premium"
                          type="checkbox"
                          role="switch"
                          aria-checked={pmPremium}
                          className="h-4 w-4 accent-primary"
                          checked={pmPremium}
                          onChange={(e) => setPmPremium(e.target.checked)}
                        />
                        {pmPremium ? s.premiumActivated : s.premiumNotActivated}
                      </label>
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor="plan-desc">{s.description}</Label>
                      <Input
                        id="plan-desc"
                        value={planDesc}
                        onChange={(e) => setPlanDesc(e.target.value)}
                      />
                    </div>
                    <div className="space-y-1 sm:col-span-2">
                      <Label htmlFor="plan-features">{s.features}</Label>
                      <textarea
                        id="plan-features"
                        rows={4}
                        className="w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                        value={planFeatures}
                        onChange={(e) => setPlanFeatures(e.target.value)}
                      />
                    </div>
                  </div>
                  {formError ? (
                    <p className="text-sm text-destructive">{localizeAdminError(formError, s)}</p>
                  ) : null}
                  {formSaved ? (
                    <p className="text-sm text-green-700 dark:text-green-400">
                      {s.planSaved}
                    </p>
                  ) : null}
                  <Button
                    onClick={savePlan}
                    disabled={updatePlan.isPending}
                  >
                    {updatePlan.isPending ? s.saving : s.savePlan}
                  </Button>
                </CardContent>
              </Card>
            ) : (
              <EmptyState message={s.selectPlan} />
            )}
          </div>
        ) : null)}

      {tab === 'health' && (
        <div className="space-y-4">
          {healthQuery.isLoading ? (
            <LoadingState />
          ) : healthQuery.isError ? (
            <ErrorState message={localizeAdminError(toApiError(healthQuery.error).message, s)} />
          ) : healthQuery.data ? (
            <Card>
              <CardHeader>
                <CardTitle>{s.health}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2 text-sm">
                {/* Batch 26.73: operational facts only — no product
                    counts (those live on the Overview tab), no raw
                    backend status codes, and a raw connection error
                    is only a small secondary line when a configured
                    dependency is actually down. */}
                <p>
                  {s.status}:{' '}
                  <Badge variant={healthStatusVariant(healthQuery.data.status)}>
                    {healthStatusLabel(healthQuery.data.status, s)}
                  </Badge>
                </p>
                <p>
                  {s.api}:{' '}
                  <Badge variant={healthStatusVariant(healthQuery.data.api.status)}>
                    {healthStatusLabel(healthQuery.data.api.status, s, true)}
                  </Badge>
                </p>
                <p>
                  {s.database}:{' '}
                  <Badge
                    variant={healthStatusVariant(healthQuery.data.database.status)}
                  >
                    {healthStatusLabel(healthQuery.data.database.status, s)}
                  </Badge>
                </p>
                {healthQuery.data.database.status === 'down' &&
                  healthQuery.data.database.detail && (
                    <p className="pl-1 text-xs break-all text-muted-foreground">
                      {s.technicalDetail}: {healthQuery.data.database.detail}
                    </p>
                  )}
                {/* Batch 26.74: an unconfigured audit queue is not
                    shown at all — environments without Redis (the
                    Render demo) simply have no Redis line. A
                    configured Redis always shows, ok or down, so a
                    real incident is never hidden. */}
                {healthQuery.data.redis.status !== 'disabled' && (
                  <>
                    <p>
                      {s.redis}:{' '}
                      <Badge
                        variant={healthStatusVariant(healthQuery.data.redis.status)}
                      >
                        {healthStatusLabel(healthQuery.data.redis.status, s)}
                      </Badge>
                    </p>
                    {healthQuery.data.redis.status === 'down' &&
                      healthQuery.data.redis.detail && (
                        <p className="pl-1 text-xs break-all text-muted-foreground">
                          {s.technicalDetail}: {healthQuery.data.redis.detail}
                        </p>
                      )}
                  </>
                )}
                <p>
                  {s.alembicHead}:{' '}
                  <span className="font-mono text-xs">
                    {healthQuery.data.alembic_head ?? '—'}
                  </span>
                </p>
                <p>
                  {s.checkedAt}: {fmtDate(healthQuery.data.checked_at)}
                </p>
              </CardContent>
            </Card>
          ) : null}
          <Card>
            <CardHeader>
              <CardTitle>{s.activityLog}</CardTitle>
            </CardHeader>
            <CardContent>
              {activityQuery.isLoading ? (
                <LoadingState />
              ) : activityQuery.isError ? (
                <ErrorState message={localizeAdminError(toApiError(activityQuery.error).message, s)} />
              ) : activityQuery.data?.items.length === 0 ? (
                <EmptyState message={s.noActivity} />
              ) : (
                <>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead className="w-10">
                          <span className="sr-only">{s.detail}</span>
                        </TableHead>
                        <TableHead>{s.actor}</TableHead>
                        <TableHead>{s.action}</TableHead>
                        <TableHead>{s.entity}</TableHead>
                        <TableHead>{s.createdAt}</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {(activityQuery.data?.items ?? []).map((e) => {
                        const lines = logDetailLines(e, s, logPlanNames)
                        const expanded = expandedLogId === e.id
                        const known = e.action in LOG_ACTION_KEYS
                        const target =
                          (e.entity_type === 'subscription' ||
                            e.entity_type === 'plan') &&
                          e.entity_label
                            ? logPlanLabel(e.entity_label, logPlanNames, s)
                            : e.entity_label
                        return (
                          <Fragment key={e.id}>
                            <TableRow>
                              <TableCell className="w-10 align-top">
                                {lines.length ? (
                                  <Button
                                    variant="ghost"
                                    size="sm"
                                    aria-expanded={expanded}
                                    aria-label={
                                      expanded
                                        ? s.logCollapseDetail
                                        : s.logExpandDetail
                                    }
                                    onClick={() =>
                                      setExpandedLogId(expanded ? null : e.id)
                                    }
                                  >
                                    {expanded ? (
                                      <ChevronDown className="h-4 w-4" />
                                    ) : (
                                      <ChevronRight className="h-4 w-4" />
                                    )}
                                  </Button>
                                ) : null}
                              </TableCell>
                              <TableCell className="break-all align-top">
                                {e.actor_email ?? s.logUnknownActor}
                              </TableCell>
                              <TableCell className="align-top">
                                {logActionLabel(e.action, s)}
                                {!known ? (
                                  <div className="font-mono text-xs text-muted-foreground">
                                    {e.action}
                                  </div>
                                ) : null}
                              </TableCell>
                              <TableCell className="align-top">
                                {target ? (
                                  <>
                                    {target}
                                    {e.entity_sublabel ? (
                                      <div className="text-xs break-all text-muted-foreground">
                                        {e.entity_sublabel}
                                      </div>
                                    ) : null}
                                  </>
                                ) : (
                                  <>
                                    {logEntityTypeLabel(e.entity_type, s)}
                                    {e.entity_id
                                      ? ` (${e.entity_id.slice(0, 8)})`
                                      : ''}
                                  </>
                                )}
                              </TableCell>
                              <TableCell className="align-top whitespace-nowrap">
                                {fmtDate(e.created_at)}
                              </TableCell>
                            </TableRow>
                            {expanded && lines.length ? (
                              <TableRow>
                                <TableCell colSpan={5} className="bg-muted/30">
                                  <dl className="grid gap-x-4 gap-y-2 py-1 text-sm sm:grid-cols-[200px_1fr]">
                                    {lines.map((line, i) => (
                                      <Fragment key={i}>
                                        <dt className="font-medium text-muted-foreground">
                                          {line.label}
                                        </dt>
                                        <dd className="min-w-0">{line.value}</dd>
                                      </Fragment>
                                    ))}
                                  </dl>
                                </TableCell>
                              </TableRow>
                            ) : null}
                          </Fragment>
                        )
                      })}
                    </TableBody>
                  </Table>
                  {activityQuery.data ? (
                    <Pager
                      page={activityQuery.data.page}
                      pages={activityQuery.data.pages}
                      onPage={setActivityPage}
                      s={s}
                    />
                  ) : null}
                </>
              )}
            </CardContent>
          </Card>
        </div>
      )}
    </div>
  )
}
