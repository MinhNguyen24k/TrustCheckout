import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from 'react'

export type Lang = 'vi' | 'en'

const dict = {
  vi: {
    appName: 'TrustCheckout',
    tagline: 'Nền tảng phân tích độ tin cậy và thanh toán cho thương mại điện tử',
    signIn: 'Đăng nhập',
    signUp: 'Đăng ký',
    signOut: 'Đăng xuất',
    email: 'Email',
    password: 'Mật khẩu',
    name: 'Họ tên',
    login: 'Đăng nhập',
    register: 'Tạo tài khoản',
    noAccount: 'Chưa có tài khoản?',
    hasAccount: 'Đã có tài khoản?',
    verifyEmailTitle: 'Xác minh email',
    verifyEmailHint:
      'Tài khoản mới cần xác minh email trước khi đăng nhập. Trong môi trường dev, đường dẫn xác minh được trả về khi đăng ký.',
    verifyEmailSent:
      'Chúng tôi đã gửi một email xác minh tới địa chỉ của bạn — hãy mở hộp thư và nhấn vào đường dẫn trong email.',
    resendVerification: 'Gửi lại email xác minh',
    resendVerificationSent:
      'Đã gửi lại email xác minh — hãy kiểm tra hộp thư (cả mục Spam) và nhấn vào đường dẫn mới nhất.',
    forgotPassword: 'Quên mật khẩu?',
    forgotPasswordTitle: 'Quên mật khẩu',
    forgotPasswordHint:
      'Nhập email tài khoản của bạn — chúng tôi sẽ gửi một đường dẫn đặt lại mật khẩu, hết hạn sau 1 giờ và chỉ dùng được một lần.',
    forgotPasswordSent:
      'Nếu tài khoản tồn tại với email này, chúng tôi đã gửi đường dẫn đặt lại mật khẩu — hãy kiểm tra hộp thư (cả mục Spam) và nhấn vào đường dẫn mới nhất.',
    resetPasswordTitle: 'Đặt lại mật khẩu',
    newPassword: 'Mật khẩu mới',
    confirmPassword: 'Nhập lại mật khẩu mới',
    passwordsMismatch: 'Hai mật khẩu không khớp.',
    resetPasswordSuccess:
      'Đã đặt lại mật khẩu. Bạn có thể đăng nhập bằng mật khẩu mới.',
    resetPassword: 'Đặt lại mật khẩu',
    backToLogin: 'Quay lại đăng nhập',
    googleSignIn: 'Đăng nhập bằng Google',
    googleUnavailable: 'Google chưa được cấu hình trên máy chủ này.',
    loading: 'Đang tải…',
    error: 'Đã có lỗi xảy ra',
    retry: 'Thử lại',
    crashTitle: 'Trang này gặp lỗi hiển thị',
    crashMessage:
      'Đã xảy ra lỗi khi hiển thị trang. Bạn có thể thử lại hoặc tải lại trang — dữ liệu của bạn không bị ảnh hưởng.',
    reloadPage: 'Tải lại trang',
    save: 'Lưu',
    cancel: 'Hủy',
    create: 'Tạo',
    back: 'Quay lại',
    search: 'Tìm kiếm',
    noData: 'Chưa có dữ liệu.',
    empty: 'Trống',
    overview: 'Tổng quan',
    websites: 'Quản lý website',
    audits: 'Kiểm toán website',
    findings: 'Phát hiện Dark Pattern',
    data: 'Quản lý dữ liệu',
    journey: 'Hành trình khách hàng',
    processMining: 'Process Mining',
    risk: 'Đánh giá rủi ro',
    recommendations: 'Khuyến nghị',
    reports: 'Báo cáo',
    billing: 'Gói & Thanh toán',
    settings: 'Cài đặt',
    admin: 'Quản trị',
    organizations: 'Tổ chức',
    newOrganization: 'Tổ chức mới',
    selectOrganization: 'Chọn tổ chức',
    noOrganization:
      'Bạn chưa thuộc tổ chức nào. Tạo một tổ chức để bắt đầu.',
    dashboard: 'Bảng điều khiển',
    landingTitle: 'Website của bạn có minh bạch với khách hàng không?',
    landingSubtitle:
      'TrustCheckout kiểm toán website, phát hiện dark pattern, phân tích hành trình mua hàng và chấm điểm rủi ro minh bạch — bằng dữ liệu thật, có bằng chứng.',
    landingCta: 'Mở bảng điều khiển',
    landingCta2: 'Xem cách hoạt động',
    featureAudit: 'Website Audit',
    featureAuditDesc: 'Quét trang bằng Playwright, lưu bằng chứng HTML.',
    featureDark: 'Dark Pattern Detection',
    featureDarkDesc: '15 quy tắc rule-based, 7 nhóm: Sneaking, Urgency, Scarcity, Misdirection, Social Proof, Forced Action, Obstruction.',
    featureJourney: 'Customer Journey',
    featureJourneyDesc: 'Funnel 5 bước từ dữ liệu sự kiện thật của bạn.',
    featureRisk: 'Risk Assessment',
    featureRiskDesc: 'Điểm TRS = 0.30S + 0.25V + 0.25U + 0.20E, mô hình học thuật đề xuất.',
    formulaNote:
      'TRS và BPS là thang điểm riêng của TrustCheckout, tính từ dữ liệu thật trên website của bạn.',
    notImplemented: 'Chưa triển khai',
    planned: 'Đã lên kế hoạch',
    viewDetails: 'Xem chi tiết',
    status: 'Trạng thái',
    createdAt: 'Ngày tạo',
    actions: 'Thao tác',
    chatAssistant: 'Trợ lý AI',
    notifications: 'Thông báo',
    notificationsEmpty: 'Chưa có thông báo nào.',
    notificationsMarkAllRead: 'Đánh dấu tất cả đã đọc',
    chatSalesTitle: 'Hỏi về TrustCheckout',
    chatSalesBotNote:
      'Trợ lý ảo (bot) — trả lời theo tài liệu sản phẩm, không phải nhân viên thật.',
    chatAssistantBotNote:
      'Trợ lý ảo (bot) — trả lời dựa trên dữ liệu thật của tổ chức bạn.',
    chatPlaceholder: 'Nhập câu hỏi…',
    chatSend: 'Gửi',
    chatSuggested: 'Câu hỏi gợi ý',
    chatThinking: 'Đang trả lời…',
    chatSources: 'Nguồn',
    chatAiLabel: 'Trả lời bởi AI',
    chatClose: 'Đóng',
    chatContact: 'Liên hệ Zalo / SĐT:',
  },
  en: {
    appName: 'TrustCheckout',
    tagline: 'E-commerce trust & checkout intelligence platform',
    signIn: 'Sign in',
    signUp: 'Sign up',
    signOut: 'Sign out',
    email: 'Email',
    password: 'Password',
    name: 'Full name',
    login: 'Sign in',
    register: 'Create account',
    noAccount: "Don't have an account?",
    hasAccount: 'Already have an account?',
    verifyEmailTitle: 'Verify email',
    verifyEmailHint:
      'New accounts must verify their email before signing in. In dev, the verification link is returned on register.',
    verifyEmailSent:
      'We sent a verification email to your address — open your inbox and follow the link in the email.',
    resendVerification: 'Resend verification email',
    resendVerificationSent:
      'Verification email resent — check your inbox (including Spam) and follow the newest link.',
    forgotPassword: 'Forgot password?',
    forgotPasswordTitle: 'Forgot password',
    forgotPasswordHint:
      'Enter your account email — we will send a password-reset link, which expires after 1 hour and can only be used once.',
    forgotPasswordSent:
      'If an account exists for this email, we sent a password-reset link — check your inbox (including Spam) and follow the newest link.',
    resetPasswordTitle: 'Reset password',
    newPassword: 'New password',
    confirmPassword: 'Confirm new password',
    passwordsMismatch: 'The two passwords do not match.',
    resetPasswordSuccess:
      'Your password has been reset. You can sign in with your new password.',
    resetPassword: 'Reset password',
    backToLogin: 'Back to sign in',
    googleSignIn: 'Sign in with Google',
    googleUnavailable: 'Google is not configured on this server.',
    loading: 'Loading…',
    error: 'Something went wrong',
    retry: 'Retry',
    crashTitle: 'This page failed to render',
    crashMessage:
      'Something went wrong while rendering this page. You can retry or reload the page — your data is not affected.',
    reloadPage: 'Reload page',
    save: 'Save',
    cancel: 'Cancel',
    create: 'Create',
    back: 'Back',
    search: 'Search',
    noData: 'No data yet.',
    empty: 'Empty',
    overview: 'Overview',
    websites: 'Website Management',
    audits: 'Website Audit',
    findings: 'Dark Pattern Detection',
    data: 'Data Management',
    journey: 'Customer Journey',
    processMining: 'Process Mining',
    risk: 'Risk Assessment',
    recommendations: 'Recommendations',
    reports: 'Reports',
    billing: 'Pricing & Billing',
    settings: 'Settings',
    admin: 'Admin',
    organizations: 'Organizations',
    newOrganization: 'New organization',
    selectOrganization: 'Select organization',
    noOrganization: 'You do not belong to any organization yet. Create one to start.',
    dashboard: 'Dashboard',
    landingTitle: 'Is your website transparent to your customers?',
    landingSubtitle:
      'TrustCheckout audits websites, detects dark patterns, analyses the checkout journey and scores transparency risk — with real data and evidence.',
    landingCta: 'Open dashboard',
    landingCta2: 'How it works',
    featureAudit: 'Website Audit',
    featureAuditDesc: 'Playwright crawl with stored HTML evidence.',
    featureDark: 'Dark Pattern Detection',
    featureDarkDesc: '15 rule-based rules in 7 groups: Sneaking, Urgency, Scarcity, Misdirection, Social Proof, Forced Action, Obstruction.',
    featureJourney: 'Customer Journey',
    featureJourneyDesc: '5-step funnel from your real event data.',
    featureRisk: 'Risk Assessment',
    featureRiskDesc: 'TRS = 0.30S + 0.25V + 0.25U + 0.20E, a proposed academic model.',
    formulaNote: 'TRS and BPS are TrustCheckout\u2019s own scoring scales, computed from real data on your website.',
    notImplemented: 'Not implemented',
    planned: 'Planned',
    viewDetails: 'View details',
    status: 'Status',
    createdAt: 'Created',
    actions: 'Actions',
    chatAssistant: 'AI Assistant',
    notifications: 'Notifications',
    notificationsEmpty: 'No notifications yet.',
    notificationsMarkAllRead: 'Mark all as read',
    chatSalesTitle: 'Ask about TrustCheckout',
    chatSalesBotNote:
      'Virtual assistant (bot) — answers from product documentation, not a human agent.',
    chatAssistantBotNote:
      'Virtual assistant (bot) — answers from your organization’s real data.',
    chatPlaceholder: 'Type your question…',
    chatSend: 'Send',
    chatSuggested: 'Suggested questions',
    chatThinking: 'Answering…',
    chatSources: 'Sources',
    chatAiLabel: 'Answered by AI',
    chatClose: 'Close',
    chatContact: 'Contact via Zalo / Phone:',
  },
} as const

export type Dict = { [K in keyof (typeof dict)['vi']]: string }

interface LangCtx {
  lang: Lang
  setLang: (l: Lang) => void
  t: Dict
}

const Ctx = createContext<LangCtx>({
  lang: 'vi',
  setLang: () => undefined,
  t: dict.vi,
})

export function LangProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(() => {
    const saved = localStorage.getItem('tc-lang')
    return saved === 'en' ? 'en' : 'vi'
  })
  useEffect(() => {
    localStorage.setItem('tc-lang', lang)
    document.documentElement.lang = lang
  }, [lang])
  const setLang = (l: Lang) => setLangState(l)
  return (
    <Ctx.Provider value={{ lang, setLang, t: dict[lang] }}>
      {children}
    </Ctx.Provider>
  )
}

export function useLang() {
  return useContext(Ctx)
}
