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
    notifyAudit: 'Audit hoàn thành',
    notifyAuditDesc: 'Gửi email cho mọi thành viên khi một cuộc kiểm toán hoàn thành.',
    notifyRisk: 'Đã tính điểm rủi ro',
    notifyRiskDesc: 'Gửi email cho mọi thành viên khi tính xong điểm rủi ro.',
    notifyRec: 'Khuyến nghị được phê duyệt',
    notifyRecDesc: 'Gửi email cho mọi thành viên khi một khuyến nghị được phê duyệt.',
    noEmailNote:
      'Email chỉ được gửi khi đã cấu hình SMTP; nếu chưa cấu hình thì lựa chọn chỉ được lưu lại.',
    save: 'Lưu cài đặt',
    saved: 'Đã lưu cài đặt.',
    roles: 'Vai trò & quyền',
    rolesNote: 'Quyền được API kiểm tra trên mọi route; bảng này chỉ mô tả vai trò được phép làm gì.',
    members: 'Thành viên',
    addMember: 'Thêm thành viên',
    addMemberHint: 'Chỉ Owner / Admin được thêm, đổi vai trò hoặc xóa thành viên.',
    email: 'Email',
    role: 'Vai trò',
    remove: 'Xóa',
    removeSelf: 'Không thể xóa chính mình',
    removeLastOwner: 'Tổ chức phải giữ ít nhất một Owner',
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
      'Emails are sent only when SMTP is configured; otherwise the choice is only saved.',
    save: 'Save settings',
    saved: 'Settings saved.',
    roles: 'Roles & permissions',
    rolesNote: 'Permissions are enforced by the API on every route; this table only documents what each role may do.',
    members: 'Members',
    addMember: 'Add member',
    addMemberHint: 'Only Owner / Admin may add, change the role of, or remove members.',
    email: 'Email',
    role: 'Role',
    remove: 'Remove',
    removeSelf: 'You cannot remove yourself',
    removeLastOwner: 'An organization must keep at least one Owner',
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

/** Roles that may be granted through the UI (batch #14): admin and
 *  viewer only. Owner is the creator's system-assigned role, shown
 *  read-only; Analyst is deprecated and no longer assignable. */
const ASSIGNABLE_ROLES = ['admin', 'viewer']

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
    onError: (err) => setMemberError(toApiError(err).message),
  })

  const changeRole = useMutation({
    mutationFn: (args: { userId: string; role: string }) =>
      orgApi.changeRole(org!.id, args.userId, args.role),
    onSuccess: () => {
      setMemberError(null)
      void queryClient.invalidateQueries({ queryKey: ['members'] })
    },
    onError: (err) => setMemberError(toApiError(err).message),
  })

  const removeMember = useMutation({
    mutationFn: (userId: string) => orgApi.removeMember(org!.id, userId),
    onSuccess: () => {
      setMemberError(null)
      void queryClient.invalidateQueries({ queryKey: ['members'] })
    },
    onError: (err) => setMemberError(toApiError(err).message),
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
                      <TableHead>Permissions</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {(rolesQuery.data?.roles ?? []).map((r) => (
                      <TableRow key={r.role}>
                        <TableCell>
                          <Badge variant={statusVariant(r.role)}>{r.role}</Badge>
                        </TableCell>
                        <TableCell className="text-xs">
                          {r.permissions.join(', ')}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                <p className="mt-3 text-xs text-muted-foreground">
                  {rolesQuery.data?.note ?? s.rolesNote}
                </p>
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
                  {ASSIGNABLE_ROLES.map((r) => (
                    <SelectItem key={r} value={r}>
                      {r}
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
                        <Badge variant={statusVariant(m.role)}>{m.role}</Badge>
                      ) : (
                        <Select
                          value={m.role}
                          onValueChange={(role) =>
                            void changeRole.mutate({ userId: m.user_id, role })
                          }
                        >
                          <SelectTrigger className="w-32">
                            <SelectValue />
                          </SelectTrigger>
                          <SelectContent>
                            {ASSIGNABLE_ROLES.map((r) => (
                              <SelectItem key={r} value={r}>
                                {r}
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
              <Input
                value={actionFilter}
                onChange={(e) => {
                  setActionFilter(e.target.value)
                  setLogPage(1)
                }}
                placeholder={s.all}
              />
            </div>
            <div className="w-56 max-w-full space-y-1">
              <Label>{s.entityFilter}</Label>
              <Input
                value={entityFilter}
                onChange={(e) => {
                  setEntityFilter(e.target.value)
                  setLogPage(1)
                }}
                placeholder={s.all}
              />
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
                    <TableHead>Action</TableHead>
                    <TableHead>{s.entity}</TableHead>
                    <TableHead>{s.actor}</TableHead>
                    <TableHead>{s.detail}</TableHead>
                    <TableHead>{t.createdAt}</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {logItems.map((e) => (
                    <TableRow key={e.id}>
                      <TableCell className="font-mono text-xs">{e.action}</TableCell>
                      <TableCell title={e.entity_id ?? ''}>
                        <div className="font-medium">{e.object_label ?? e.entity_type ?? '—'}</div>
                        <div className="text-xs text-muted-foreground">
                          {e.entity_type ?? ''}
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
                      <TableCell
                        className="max-w-xs truncate text-xs"
                        title={e.detail ? JSON.stringify(e.detail) : ''}
                      >
                        {e.summary?.[lang] ??
                          (e.detail ? JSON.stringify(e.detail) : '—')}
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
