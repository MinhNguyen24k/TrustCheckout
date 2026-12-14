import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { orgApi, settingsApi, toApiError } from '@/lib/api'
import { useAuth, useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang } from '@/lib/i18n'
import { TimezoneSelect } from '@/components/TimezoneSelect'
import type { ActivityLogEntry, OrgSettings } from '@/lib/types'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  fmtDate,
  statusVariant,
} from '@/components/common'
import { Alert, Badge } from '@/components/ui/misc'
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

const STRINGS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    title: 'Cài đặt',
    desc: 'Cài đặt tổ chức, vai trò, thành viên và nhật ký hoạt động.',
    orgSettings: 'Cài đặt tổ chức',
    timezone: 'Múi giờ',
    timezoneCommon: 'Thường dùng',
    timezoneAll: 'Tất cả các múi giờ',
    timezoneSearch: 'Tìm múi giờ…',
    timezoneNoResults: 'Không tìm thấy múi giờ nào.',
    timezoneMore: 'Còn {n} múi giờ khác — gõ thêm để thu hẹp.',
    sessionTimeout: 'Khoảng ngắt phiên hành trình (phút, 1–1440)',
    sessionTimeoutHint:
      'Khoảng cách tối đa giữa 2 sự kiện liên tiếp trong cùng một phiên khách hàng; vượt quá thì tính thành phiên mới. Không ảnh hưởng đến việc đăng nhập.',
    language: 'Ngôn ngữ mặc định',
    notifications: 'Thông báo qua email',
    notifyAudit: 'Kiểm toán hoàn thành',
    notifyAuditDesc: 'Gửi email cho mọi thành viên khi một cuộc kiểm toán hoàn thành.',
    notifyRisk: 'Đã tính điểm rủi ro',
    notifyRiskDesc: 'Gửi email cho mọi thành viên khi tính xong điểm rủi ro.',
    notifyRec: 'Khuyến nghị được phê duyệt',
    notifyRecDesc: 'Gửi email cho mọi thành viên khi một khuyến nghị được phê duyệt.',
    noEmailNote:
      'Email được gửi ngay khi sự kiện xảy ra, nếu dịch vụ email đã được cấu hình trên máy chủ; nếu chưa, lựa chọn chỉ được lưu lại.',
    save: 'Lưu cài đặt',
    saved: 'Đã lưu cài đặt.',
    roles: 'Vai trò & quyền',
    rolesNote:
      'Quyền được hệ thống kiểm tra ở mọi thao tác; bảng này tóm tắt mỗi vai trò được làm gì. Vai trò Phân tích cũ không còn được gán nữa.',
    permissions: 'Quyền hạn',
    members: 'Thành viên',
    addMember: 'Thêm thành viên',
    addMemberHint: 'Chỉ Chủ tổ chức / Quản trị viên được thêm, đổi vai trò hoặc xóa thành viên. Chỉ Chủ tổ chức hiện tại mới cấp thêm vai trò Chủ tổ chức.',
    email: 'Email',
    role: 'Vai trò',
    remove: 'Xóa',
    removeSelf: 'Không thể xóa chính mình',
    removeLastOwner: 'Tổ chức phải giữ ít nhất một Chủ tổ chức',
    ownerOnlyAdd: 'Chỉ Chủ tổ chức hiện tại mới thêm được một Chủ tổ chức khác.',
    ownerOnlyPromote: 'Chỉ Chủ tổ chức hiện tại mới nâng thành viên lên Chủ tổ chức.',
    memberEmailMissing: 'Chưa có tài khoản TrustCheckout với email này; người đó cần đăng ký trước.',
    memberAlreadyExists: 'Người này đã là thành viên của tổ chức.',
    analystDeprecated: 'Vai trò Phân tích không còn được gán; hãy chọn Quản trị viên hoặc Chỉ xem.',
    joinedAt: 'Tham gia lúc',
    activity: 'Nhật ký hoạt động',
    actionFilter: 'Hành động',
    entityFilter: 'Loại đối tượng',
    all: 'Tất cả',
    actor: 'Người thực hiện',
    entity: 'Đối tượng',
    detail: 'Chi tiết',
    prev: 'Trước',
    next: 'Sau',
  },
  en: {
    title: 'Settings',
    desc: 'Organization settings, roles, members and activity log.',
    orgSettings: 'Organization settings',
    timezone: 'Timezone',
    timezoneCommon: 'Common',
    timezoneAll: 'All timezones',
    timezoneSearch: 'Search timezones…',
    timezoneNoResults: 'No timezones match.',
    timezoneMore: '{n} more timezones — type more to narrow down.',
    sessionTimeout: 'Journey session gap (minutes, 1–1440)',
    sessionTimeoutHint:
      'Maximum gap between two consecutive events in one customer session; a longer gap starts a new session. It does not affect sign-in.',
    language: 'Default language',
    notifications: 'Email notifications',
    notifyAudit: 'Audit completed',
    notifyAuditDesc: 'Email all members when an audit completes.',
    notifyRisk: 'Risk computed',
    notifyRiskDesc: 'Email all members when a risk score is computed.',
    notifyRec: 'Recommendation approved',
    notifyRecDesc: 'Email all members when a recommendation is approved.',
    noEmailNote:
      'Emails are sent as soon as the event happens, if the email service is configured on the server; otherwise the choice is only saved.',
    save: 'Save settings',
    saved: 'Settings saved.',
    roles: 'Roles & permissions',
    rolesNote:
      'Permissions are checked by the system on every action; this table summarizes what each role may do. The legacy Analyst role is no longer assignable.',
    permissions: 'Permissions',
    members: 'Members',
    addMember: 'Add member',
    addMemberHint: 'Only the Owner / an Administrator may add, change the role of, or remove members. Only a current Owner may grant the Owner role.',
    email: 'Email',
    role: 'Role',
    remove: 'Remove',
    removeSelf: 'You cannot remove yourself',
    removeLastOwner: 'An organization must keep at least one Owner',
    ownerOnlyAdd: 'Only a current Owner can add another Owner.',
    ownerOnlyPromote: 'Only a current Owner can promote a member to Owner.',
    memberEmailMissing: 'No TrustCheckout account exists for this email; the person must register first.',
    memberAlreadyExists: 'This user is already a member of the organization.',
    analystDeprecated: 'The Analyst role is no longer assignable; choose Administrator or Viewer.',
    joinedAt: 'Joined at',
    activity: 'Activity log',
    actionFilter: 'Action',
    entityFilter: 'Entity type',
    all: 'All',
    actor: 'Actor',
    entity: 'Entity',
    detail: 'Detail',
    prev: 'Previous',
    next: 'Next',
  },
}

/** Wire shape of GET/PATCH /settings. The shared OrgSettings type
 *  declares `notification_preferences`; the backend actually returns
 *  and accepts `notifications: { audit_completed, risk_computed,
 *  recommendation_approved }`. */
type SettingsWire = Omit<OrgSettings, 'notification_preferences'> & {
  notifications?: {
    audit_completed?: boolean
    risk_computed?: boolean
    recommendation_approved?: boolean
  }
  notifications_sent_by_email?: Record<string, boolean>
}

type RoleWire = { role: string; permissions: string[] }
type LogWire = ActivityLogEntry & { detail?: Record<string, unknown> }

/** Roles an organization Administrator may grant. A current Owner
 *  may additionally grant Owner (batch 26.65); the backend remains
 *  the final authorization check. Analyst is deprecated. */
const ASSIGNABLE_ROLES = ['admin', 'viewer']
const OWNER_ASSIGNABLE_ROLES = ['owner', 'admin', 'viewer']

const ROLE_LABELS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    owner: 'Chủ tổ chức',
    admin: 'Quản trị viên',
    viewer: 'Chỉ xem',
    analyst: 'Phân tích (cũ)',
  },
  en: {
    owner: 'Owner',
    admin: 'Administrator',
    viewer: 'Viewer',
    analyst: 'Analyst (legacy)',
  },
}

const ROLE_DESCRIPTIONS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    owner: 'Chủ tổ chức; Chủ tổ chức hiện tại có thể cấp thêm vai trò này cho thành viên khác.',
    admin: 'Vai trò quản trị được gán cho thành viên.',
    viewer: 'Chỉ xem, không sửa dữ liệu.',
    analyst: 'Vai trò cũ, không còn được gán.',
  },
  en: {
    owner: 'Organization owner; a current Owner may grant this role to another member.',
    admin: 'Management role assigned to a member.',
    viewer: 'Read-only; cannot change data.',
    analyst: 'Legacy role, no longer assignable.',
  },
}


/** Batch 26.93: activity-log action / entity codes are internal
 *  values; the Settings page shows localized labels instead of
 *  raw codes such as report.generated. Filter values sent to the
 *  API stay the stored codes. */
const ACTION_LABELS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    'audit.created': 'Tạo kiểm toán',
    'browser_scan.created': 'Quét bằng trình duyệt',
    'finding.reviewed': 'Đánh giá phát hiện',
    'risk.computed': 'Tính điểm rủi ro',
    'recommendation.status_changed': 'Đổi trạng thái khuyến nghị',
    'recommendation.deleted': 'Xóa khuyến nghị',
    'recommendation.cleanup': 'Dọn khuyến nghị cũ',
    'report.generated': 'Tạo báo cáo',
    'report.deleted': 'Xóa báo cáo',
    'settings.updated': 'Cập nhật cài đặt',
    'member.added': 'Thêm thành viên',
    'member.role_changed': 'Đổi vai trò thành viên',
    'member.removed': 'Xóa thành viên',
    'payment.completed': 'Thanh toán hoàn tất',
    'subscription.changed': 'Đổi gói dịch vụ',
  },
  en: {
    'audit.created': 'Audit created',
    'browser_scan.created': 'Browser scan',
    'finding.reviewed': 'Finding reviewed',
    'risk.computed': 'Risk computed',
    'recommendation.status_changed': 'Recommendation status changed',
    'recommendation.deleted': 'Recommendation deleted',
    'recommendation.cleanup': 'Old recommendations cleaned up',
    'report.generated': 'Report generated',
    'report.deleted': 'Report deleted',
    'settings.updated': 'Settings updated',
    'member.added': 'Member added',
    'member.role_changed': 'Member role changed',
    'member.removed': 'Member removed',
    'payment.completed': 'Payment completed',
    'subscription.changed': 'Subscription changed',
  },
}

const ENTITY_LABELS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    audit_job: 'Kiểm toán',
    detection_run: 'Lượt quét',
    finding: 'Phát hiện',
    risk_assessment: 'Đánh giá rủi ro',
    recommendation: 'Khuyến nghị',
    report: 'Báo cáo',
    organization_settings: 'Cài đặt tổ chức',
    organization: 'Tổ chức',
    organization_member: 'Thành viên',
    payment_order: 'Đơn thanh toán',
    subscription: 'Gói dịch vụ',
    website: 'Website',
  },
  en: {
    audit_job: 'Audit',
    detection_run: 'Scan',
    finding: 'Finding',
    risk_assessment: 'Risk assessment',
    recommendation: 'Recommendation',
    report: 'Report',
    organization_settings: 'Organization settings',
    organization: 'Organization',
    organization_member: 'Member',
    payment_order: 'Payment order',
    subscription: 'Subscription',
    website: 'Website',
  },
}

function actionLabel(lang: 'vi' | 'en', action: string): string {
  return ACTION_LABELS[lang][action] ?? action
}

function entityLabel(lang: 'vi' | 'en', entityType: string | null | undefined): string {
  if (!entityType) return ''
  return ENTITY_LABELS[lang][entityType] ?? entityType
}

function roleLabel(lang: 'vi' | 'en', role: string): string {
  return ROLE_LABELS[lang][role] ?? role
}

/** Batch 26.95: the backend object_label for a report entry is the
 *  stored report type (e.g. "unified"); show the localized report
 *  name instead of the raw code. Other labels (website URL, member
 *  email, recommendation title, transaction ref) are already human
 *  readable and pass through unchanged. */
const OBJECT_LABELS: Record<'vi' | 'en', Record<string, string>> = {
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

function objectLabel(
  lang: 'vi' | 'en',
  label: string | null | undefined,
  entityType: string | null | undefined,
): string {
  if (!label) return entityLabel(lang, entityType) || '—'
  return OBJECT_LABELS[lang][label] ?? label
}

/** Localize known backend member-management errors instead of
 *  leaking their English API detail into the Vietnamese UI. */
function localizeMemberError(
  message: string,
  strings: Record<string, string>,
): string {
  if (message === 'Only an Owner can add another Owner') return strings.ownerOnlyAdd
  if (message === 'Only an Owner can promote someone to Owner') {
    return strings.ownerOnlyPromote
  }
  if (message === 'An organization must keep at least one Owner') {
    return strings.removeLastOwner
  }
  if (
    message ===
    'No TrustCheckout account exists for this email; the person must register first.'
  ) {
    return strings.memberEmailMissing
  }
  if (message === 'This user is already a member') {
    return strings.memberAlreadyExists
  }
  if (message === 'Analyst is no longer assignable; use admin or viewer') {
    return strings.analystDeprecated
  }
  return message
}

/**
 * Plain-language capability summary grouped by kind of work, derived
 * from the real permission codes the API returns for the role — so the
 * summary can never claim more (or less) than the backend enforces.
 * Owner and Administrator currently hold the same permission set.
 */
function summarizePermissions(lang: 'vi' | 'en', permissions: string[]): string[] {
  const perms = new Set(permissions)
  const has = (...codes: string[]) => codes.some((c) => perms.has(c))
  const vi = lang === 'vi'
  const lines: string[] = []

  if (has('overview.read', 'journey.read', 'process_mining.read', 'risk.read')) {
    lines.push(
      vi
        ? 'Xem tổng quan, hành trình khách hàng, khai phá quy trình, rủi ro, khuyến nghị và báo cáo'
        : 'View the overview, customer journey, process mining, risk, recommendations and reports',
    )
  }
  if (has('org.update', 'org.members.manage')) {
    lines.push(
      vi
        ? 'Sửa cài đặt tổ chức; thêm, đổi vai trò và xóa thành viên'
        : 'Change organization settings; add members, change their roles and remove them',
    )
  } else if (has('org.read')) {
    lines.push(vi ? 'Xem thông tin tổ chức và thành viên' : 'View organization and member information')
  }
  if (has('website.create', 'website.update', 'website.archive')) {
    lines.push(
      vi ? 'Thêm, sửa và lưu trữ website' : 'Add, edit and archive websites',
    )
  } else if (has('website.read')) {
    lines.push(vi ? 'Xem website' : 'View websites')
  }
  if (has('import.create', 'dataset.delete')) {
    lines.push(
      vi ? 'Nhập dữ liệu và xóa bộ dữ liệu' : 'Import data and delete datasets',
    )
  } else if (has('dataset.read', 'import.read')) {
    lines.push(vi ? 'Xem dữ liệu đã nhập' : 'View imported data')
  }
  if (has('audit.create', 'detection.run', 'finding.review')) {
    lines.push(
      vi
        ? 'Chạy kiểm toán, quét dark pattern và duyệt phát hiện'
        : 'Run audits, scan for dark patterns and review findings',
    )
  } else if (has('audit.read', 'finding.read')) {
    lines.push(
      vi ? 'Xem kết quả kiểm toán và phát hiện' : 'View audit results and findings',
    )
  }
  if (has('risk.compute', 'recommendation.generate', 'report.generate')) {
    lines.push(
      vi
        ? 'Tính điểm rủi ro, tạo khuyến nghị và tạo báo cáo'
        : 'Compute risk scores, generate recommendations and create reports',
    )
  }
  if (has('recommendation.delete')) {
    lines.push(
      vi
        ? 'Xóa khuyến nghị chờ xử lý, đã hủy hoặc đã từ chối và dọn khuyến nghị cũ'
        : 'Delete draft, cancelled or rejected recommendations and clean up old ones',
    )
  }
  if (has('billing.purchase')) {
    lines.push(
      vi ? 'Xem gói và mua hoặc nâng cấp gói' : 'View plans and buy or upgrade a plan',
    )
  } else if (has('billing.read')) {
    lines.push(
      vi ? 'Xem gói và lịch sử thanh toán' : 'View the plan and billing history',
    )
  }
  if (has('activity_log.read')) {
    lines.push(vi ? 'Xem nhật ký hoạt động' : 'View the activity log')
  }
  return lines
}

export function SettingsPage() {
  const { lang, t } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const { user } = useAuth()
  const timeZone = useOrgTimezone()
  const queryClient = useQueryClient()

  const [timezone, setTimezone] = useState('')
  const [timeout, setTimeout] = useState('30')
  const [language, setLanguage] = useState('vi')
  const [notifyAudit, setNotifyAudit] = useState(false)
  const [notifyRisk, setNotifyRisk] = useState(false)
  const [notifyRec, setNotifyRec] = useState(false)
  const [formTouched, setFormTouched] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)
  const [formOk, setFormOk] = useState(false)

  const [newEmail, setNewEmail] = useState('')
  const [newRole, setNewRole] = useState('admin')
  const [memberError, setMemberError] = useState<string | null>(null)

  const [actionFilter, setActionFilter] = useState('')
  const [entityFilter, setEntityFilter] = useState('')
  const [logPage, setLogPage] = useState(1)

  const settingsQuery = useQuery({
    queryKey: ['settings', org?.id],
    queryFn: () => settingsApi.get(org!.id).then((r) => r as unknown as SettingsWire),
    enabled: !!org,
  })
  const rolesQuery = useQuery({
    queryKey: ['roles', org?.id],
    queryFn: () =>
      settingsApi.roles(org!.id).then((r) => r as unknown as { roles: RoleWire[]; note?: string }),
    enabled: !!org,
  })
  const membersQuery = useQuery({
    queryKey: ['members', org?.id],
    queryFn: () => orgApi.members(org!.id),
    enabled: !!org,
  })
  const logQuery = useQuery({
    queryKey: ['activity-log', org?.id, actionFilter, entityFilter, logPage],
    queryFn: () => {
      const params: Record<string, string> = { page: String(logPage) }
      if (actionFilter) params.action = actionFilter
      if (entityFilter) params.entity_type = entityFilter
      return settingsApi.activityLog(org!.id, params)
    },
    enabled: !!org,
  })

  useEffect(() => {
    const d = settingsQuery.data
    if (!d || formTouched) return
    setTimezone(d.timezone ?? '')
    setTimeout(String(d.session_timeout_minutes ?? 30))
    setLanguage(d.default_language ?? 'vi')
    setNotifyAudit(!!d.notifications?.audit_completed)
    setNotifyRisk(!!d.notifications?.risk_computed)
    setNotifyRec(!!d.notifications?.recommendation_approved)
  }, [settingsQuery.data, formTouched])

  const saveSettings = useMutation({
    mutationFn: () =>
      // settingsApi.update is typed with Partial<OrgSettings>, but the
      // backend UpdateSettingsRequest expects `notifications` (not
      // `notification_preferences`); pass the real wire shape through.
      settingsApi.update(
        org!.id,
        {
          timezone,
          session_timeout_minutes: Number(timeout),
          default_language: language,
          notifications: {
            audit_completed: notifyAudit,
            risk_computed: notifyRisk,
            recommendation_approved: notifyRec,
          },
        } as unknown as Partial<OrgSettings>,
      ),
    onSuccess: () => {
      setFormError(null)
      setFormOk(true)
      setFormTouched(false)
      void queryClient.invalidateQueries({ queryKey: ['settings'] })
    },
    onError: (err) => {
      setFormOk(false)
      setFormError(toApiError(err).message)
    },
  })

  const addMember = useMutation({
    mutationFn: () => orgApi.addMember(org!.id, newEmail, newRole),
    onSuccess: () => {
      setMemberError(null)
      setNewEmail('')
      void queryClient.invalidateQueries({ queryKey: ['members'] })
    },
    onError: (err) => setMemberError(localizeMemberError(toApiError(err).message, s)),
  })

  const changeRole = useMutation({
    mutationFn: (args: { userId: string; role: string }) =>
      orgApi.changeRole(org!.id, args.userId, args.role),
    onSuccess: () => {
      setMemberError(null)
      void queryClient.invalidateQueries({ queryKey: ['members'] })
    },
    onError: (err) => setMemberError(localizeMemberError(toApiError(err).message, s)),
  })

  const removeMember = useMutation({
    mutationFn: (userId: string) => orgApi.removeMember(org!.id, userId),
    onSuccess: () => {
      setMemberError(null)
      void queryClient.invalidateQueries({ queryKey: ['members'] })
    },
    onError: (err) => setMemberError(localizeMemberError(toApiError(err).message, s)),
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

  const members = membersQuery.data?.items ?? []
  // Mirror the backend rule (organization_service.remove_member): an org
  // must keep at least one Owner. Also never offer to delete your own row.
  const ownerCount = members.filter((m) => m.role === 'owner').length
  const currentMember = members.find((m) => m.user_id === user?.id)
  const assignableRoles =
    currentMember?.role === 'owner' ? OWNER_ASSIGNABLE_ROLES : ASSIGNABLE_ROLES
  const logItems = (logQuery.data?.items ?? []) as LogWire[]
  const logPages = logQuery.data?.pages ?? 1

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{s.orgSettings}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {settingsQuery.isLoading ? (
              <LoadingState />
            ) : settingsQuery.error ? (
              <ErrorState message={settingsQuery.error.message} />
            ) : (
              <>
                <div className="space-y-1">
                  <Label>{s.timezone}</Label>
                  <TimezoneSelect
                    value={timezone}
                    onChange={(v) => {
                      setTimezone(v)
                      setFormTouched(true)
                    }}
                    labels={{
                      common: s.timezoneCommon,
                      all: s.timezoneAll,
                      searchPlaceholder: s.timezoneSearch,
                      noResults: s.timezoneNoResults,
                      more: s.timezoneMore,
                    }}
                  />
                </div>
                <div className="space-y-1">
                  <Label>{s.sessionTimeout}</Label>
                  <Input
                    type="number"
                    min={1}
                    max={1440}
                    value={timeout}
                    onChange={(e) => {
                      setTimeout(e.target.value)
                      setFormTouched(true)
                    }}
                  />
                  <p className="text-xs text-muted-foreground">{s.sessionTimeoutHint}</p>
                </div>
                <div className="space-y-1">
                  <Label>{s.language}</Label>
                  <Select
                    value={language}
                    onValueChange={(v) => {
                      setLanguage(v)
                      setFormTouched(true)
                    }}
                  >
                    <SelectTrigger>
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="vi">Tiếng Việt (vi)</SelectItem>
                      <SelectItem value="en">English (en)</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                <fieldset className="space-y-2">
                  <legend className="text-sm font-medium">{s.notifications}</legend>
                  <div className="space-y-0.5">
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={notifyAudit}
                        onChange={(e) => {
                          setNotifyAudit(e.target.checked)
                          setFormTouched(true)
                        }}
                      />
                      {s.notifyAudit}
                    </label>
                    <p className="pl-6 text-xs text-muted-foreground">{s.notifyAuditDesc}</p>
                  </div>
                  <div className="space-y-0.5">
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={notifyRisk}
                        onChange={(e) => {
                          setNotifyRisk(e.target.checked)
                          setFormTouched(true)
                        }}
                      />
                      {s.notifyRisk}
                    </label>
                    <p className="pl-6 text-xs text-muted-foreground">{s.notifyRiskDesc}</p>
                  </div>
                  <div className="space-y-0.5">
                    <label className="flex items-center gap-2 text-sm">
                      <input
                        type="checkbox"
                        checked={notifyRec}
                        onChange={(e) => {
                          setNotifyRec(e.target.checked)
                          setFormTouched(true)
                        }}
                      />
                      {s.notifyRec}
                    </label>
                    <p className="pl-6 text-xs text-muted-foreground">{s.notifyRecDesc}</p>
                  </div>
                  <p className="text-xs text-muted-foreground">{s.noEmailNote}</p>
                </fieldset>
                {formError ? (
                  <Alert>
                    {t.error}: {formError}
                  </Alert>
                ) : null}
                {formOk ? <Alert tone="success">{s.saved}</Alert> : null}
                <Button
                  disabled={saveSettings.isPending}
                  onClick={() => void saveSettings.mutate()}
                >
                  {s.save}
                </Button>
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{s.roles}</CardTitle>
          </CardHeader>
          <CardContent>
            {rolesQuery.isLoading ? (
              <LoadingState />
            ) : rolesQuery.error ? (
              <ErrorState message={rolesQuery.error.message} />
            ) : (rolesQuery.data?.roles ?? []).length === 0 ? (
              <EmptyState message={t.noData} />
            ) : (
              <>
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>{s.role}</TableHead>
                      <TableHead>{s.permissions}</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(rolesQuery.data?.roles ?? []).map((r) => (
                      <TableRow key={r.role}>
                        <TableCell className="align-top">
                          <Badge variant={statusVariant(r.role)}>
                            {roleLabel(lang, r.role)}
                          </Badge>
                          {ROLE_DESCRIPTIONS[lang][r.role] ? (
                            <div className="mt-1 text-xs text-muted-foreground">
                              {ROLE_DESCRIPTIONS[lang][r.role]}
                            </div>
                          ) : null}
                        </TableCell>
                        <TableCell className="align-top text-sm">
                          <ul className="list-disc space-y-0.5 pl-4">
                            {summarizePermissions(lang, r.permissions).map((line) => (
                              <li key={line}>{line}</li>
                            ))}
                          </ul>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                <p className="mt-3 text-xs text-muted-foreground">{s.rolesNote}</p>
              </>
            )}
          </CardContent>
        </Card>
      </div>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle>{s.members}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <p className="text-sm text-muted-foreground">{s.addMemberHint}</p>
          {memberError ? (
            <Alert>
              {t.error}: {memberError}
            </Alert>
          ) : null}
          <div className="flex flex-wrap items-end gap-3">
            <div className="w-64 max-w-full space-y-1">
              <Label>{s.email}</Label>
              <Input
                type="email"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                placeholder="user@example.com"
              />
            </div>
            <div className="w-40 space-y-1">
              <Label>{s.role}</Label>
              <Select value={newRole} onValueChange={setNewRole}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {assignableRoles.map((r) => (
                    <SelectItem key={r} value={r}>
                      {roleLabel(lang, r)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <Button
              disabled={!newEmail || addMember.isPending}
              onClick={() => void addMember.mutate()}
            >
              {s.addMember}
            </Button>
          </div>
          {membersQuery.isLoading ? (
            <LoadingState />
          ) : membersQuery.error ? (
            <ErrorState message={membersQuery.error.message} />
          ) : members.length === 0 ? (
            <EmptyState message={t.noData} />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{s.email}</TableHead>
                  <TableHead>{s.role}</TableHead>
                  <TableHead>{s.joinedAt}</TableHead>
                  <TableHead>{t.actions}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {members.map((m) => {
                  const isSelf = m.user_id === user?.id
                  const isLastOwner = m.role === 'owner' && ownerCount <= 1
                  const removeDisabled = isSelf || isLastOwner || removeMember.isPending
                  const removeTitle = isSelf
                    ? s.removeSelf
                    : isLastOwner
                      ? s.removeLastOwner
                      : undefined
                  return (
                  <TableRow key={m.user_id}>
                    <TableCell>
                      <div className="font-medium">{m.email}</div>
                      <div className="text-xs text-muted-foreground">{m.name ?? ''}</div>
                    </TableCell>
                    <TableCell>
                      {m.role === 'owner' ? (
                        <Badge variant={statusVariant(m.role)}>{roleLabel(lang, m.role)}</Badge>
                      ) : (
                        <Select
                          value={m.role}
                          onValueChange={(role) =>
                            void changeRole.mutate({ userId: m.user_id, role })
                          }
                        >
                          <SelectTrigger className="w-36">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {assignableRoles.map((r) => (
                              <SelectItem key={r} value={r}>
                                {roleLabel(lang, r)}
                              </SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )}
                    </TableCell>
                    <TableCell>{fmtDate(m.joined_at, timeZone)}</TableCell>
                    <TableCell>
                      <Button
                        variant="destructive"
                        size="sm"
                        disabled={removeDisabled}
                        title={removeTitle}
                        onClick={() => void removeMember.mutate(m.user_id)}
                      >
                        {s.remove}
                      </Button>
                    </TableCell>
                  </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card className="mt-6">
        <CardHeader>
          <CardTitle>{s.activity}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap gap-3">
            <div className="w-56 max-w-full space-y-1">
              <Label>{s.actionFilter}</Label>
              <Select
                value={actionFilter || 'all'}
                onValueChange={(v) => {
                  setActionFilter(v === 'all' ? '' : v)
                  setLogPage(1)
                }}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">{s.all}</SelectItem>
                  {Object.keys(ACTION_LABELS[lang]).map((code) => (
                    <SelectItem key={code} value={code}>
                      {actionLabel(lang, code)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="w-56 max-w-full space-y-1">
              <Label>{s.entityFilter}</Label>
              <Select
                value={entityFilter || 'all'}
                onValueChange={(v) => {
                  setEntityFilter(v === 'all' ? '' : v)
                  setLogPage(1)
                }}
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">{s.all}</SelectItem>
                  {Object.keys(ENTITY_LABELS[lang]).map((code) => (
                    <SelectItem key={code} value={code}>
                      {entityLabel(lang, code)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          {logQuery.isLoading ? (
            <LoadingState />
          ) : logQuery.error ? (
            <ErrorState
              message={logQuery.error.message}
              onRetry={() => void logQuery.refetch()}
            />
          ) : logItems.length === 0 ? (
            <EmptyState message={t.noData} />
          ) : (
            <>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>{s.actionFilter}</TableHead>
                    <TableHead>{s.entity}</TableHead>
                    <TableHead>{s.actor}</TableHead>
                    <TableHead>{s.detail}</TableHead>
                    <TableHead>{t.createdAt}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {logItems.map((e) => (
                    <TableRow key={e.id}>
                      <TableCell>{actionLabel(lang, e.action)}</TableCell>
                      <TableCell title={e.entity_id ?? ''}>
                        <div className="font-medium">{objectLabel(lang, e.object_label, e.entity_type)}</div>
                        <div className="text-xs text-muted-foreground">
                          {entityLabel(lang, e.entity_type)}
                        </div>
                      </TableCell>
                      <TableCell title={e.actor_id ?? ''}>
                        <div className="font-medium">
                          {e.actor_name ?? e.actor_email ?? e.actor_id ?? '—'}
                        </div>
                        {e.actor_name && e.actor_email ? (
                          <div className="text-xs text-muted-foreground">{e.actor_email}</div>
                        ) : null}
                      </TableCell>
                      <TableCell className="max-w-xs text-xs">
                        {e.summary?.[lang] ?? '—'}
                      </TableCell>
                      <TableCell>{fmtDate(e.created_at, timeZone)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={logPage <= 1}
                  onClick={() => setLogPage((p) => Math.max(1, p - 1))}
                >
                  {s.prev}
                </Button>
                <span className="text-sm text-muted-foreground">
                  {logPage} / {logPages}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={logPage >= logPages}
                  onClick={() => setLogPage((p) => p + 1)}
                >
                  {s.next}
                </Button>
              </div>
            </>
          )}
        </CardContent>
      </Card>
    </>
  )
}
