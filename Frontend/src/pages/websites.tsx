import { useEffect, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { websiteApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang, type Lang } from '@/lib/i18n'
import { SCAN_URL_KEY } from '@/pages/landing'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  fmtDate,
} from '@/components/common'
import { Alert, Label } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input, Textarea } from '@/components/ui/input'

const STRINGS: Record<Lang, Record<string, string>> = {
  vi: {
    title: 'Quản lý website',
    desc: 'Đăng ký website và quản lý trạng thái.',
    createTitle: 'Đăng ký website mới',
    name: 'Tên website',
    namePh: 'VD: Cửa hàng Demo',
    url: 'URL',
    urlPh: 'https://example.com',
    category: 'Danh mục',
    categoryPh: 'VD: Thời trang',
    description: 'Mô tả',
    descriptionPh: 'Mô tả ngắn về website (không bắt buộc)',
    createBtn: 'Đăng ký website',
    nameRequired: 'Tên website là bắt buộc.',
    urlRequired: 'URL là bắt buộc.',
    urlInvalid: 'URL không hợp lệ (cần bắt đầu bằng http:// hoặc https://).',
    listTitle: 'Website của tổ chức',
    archive: 'Lưu trữ',
    suspend: 'Tạm ngưng',
    createdAt: 'Ngày tạo',
    noWebsites: 'Chưa có website nào. Đăng ký website đầu tiên để bắt đầu.',
    archivedNote: 'Website đã lưu trữ.',
    suspendedNote: 'Website đã tạm ngưng.',
    createdOk: 'Đã đăng ký website.',
    oneWebsiteLimit:
      'Mỗi tổ chức chỉ đăng ký được tối đa 1 website, áp dụng cho mọi gói. Hãy lưu trữ website hiện tại hoặc tạo tổ chức khác để đăng ký website mới.',
  },
  en: {
    title: 'Website Management',
    desc: 'Register websites and manage their status.',
    createTitle: 'Register a new website',
    name: 'Website name',
    namePh: 'E.g. Demo Store',
    url: 'URL',
    urlPh: 'https://example.com',
    category: 'Category',
    categoryPh: 'E.g. Fashion',
    description: 'Description',
    descriptionPh: 'Short description of the website (optional)',
    createBtn: 'Register website',
    nameRequired: 'Website name is required.',
    urlRequired: 'URL is required.',
    urlInvalid: 'Invalid URL (must start with http:// or https://).',
    listTitle: 'Organization websites',
    archive: 'Archive',
    suspend: 'Suspend',
    createdAt: 'Created',
    noWebsites: 'No websites yet. Register your first website to get started.',
    archivedNote: 'Website archived.',
    suspendedNote: 'Website suspended.',
    createdOk: 'Website registered.',
    oneWebsiteLimit:
      'Each organization can register at most 1 website, regardless of plan. Archive the current website or create another organization to register a new website.',
  },
}

/** Domain carried from the landing hero scan form (sessionStorage). */
function readCarriedScanUrl(): string {
  try {
    return sessionStorage.getItem(SCAN_URL_KEY) ?? ''
  } catch {
    return ''
  }
}

export function WebsitesPage() {
  const { t, lang } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const qc = useQueryClient()

  const [name, setName] = useState(() => {
    // Carry-through from the landing hero scan form: if the visitor typed
    // a domain there, prefill the add-website form with it (once). The
    // initializers only read sessionStorage (pure under StrictMode's
    // double-invoke); the key itself is removed by the effect below.
    const carried = readCarriedScanUrl()
    if (!carried) return ''
    try {
      return new URL(carried).hostname
    } catch {
      return ''
    }
  })
  const [url, setUrl] = useState(() => readCarriedScanUrl())
  // Remove the carried key after the first mount so a later visit to this
  // page does not prefill again. No setState here (oxlint-clean).
  useEffect(() => {
    try {
      sessionStorage.removeItem(SCAN_URL_KEY)
    } catch {
      // storage unavailable — nothing to clean up
    }
  }, [])
  const [category, setCategory] = useState('')
  const [description, setDescription] = useState('')
  const [formErrors, setFormErrors] = useState<{ name?: string; url?: string }>({})
  const [createError, setCreateError] = useState<string | null>(null)
  const [created, setCreated] = useState(false)
  const [actionError, setActionError] = useState<string | null>(null)

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['websites', org?.id],
    queryFn: () => websiteApi.list(org!.id),
    enabled: !!org,
  })

  const createMut = useMutation({
    mutationFn: (body: { name: string; url: string; category?: string; description?: string }) =>
      websiteApi.create(org!.id, body),
    onSuccess: () => {
      setCreated(true)
      setName('')
      setUrl('')
      setCategory('')
      setDescription('')
      setFormErrors({})
      setCreateError(null)
      void qc.invalidateQueries({ queryKey: ['websites', org!.id] })
      void qc.invalidateQueries({ queryKey: ['websites-items', org!.id] })
    },
    onError: (e) => {
      // Batch 26.28: show the one-website rule in the app language
      // instead of the backend's English detail.
      const message = e instanceof Error ? e.message : t.error
      setCreateError(
        message.includes('at most 1 website') ? s.oneWebsiteLimit : message,
      )
    },
  })

  const statusMut = useMutation({
    mutationFn: ({ id, action }: { id: string; action: 'archive' | 'suspend' }) =>
      action === 'archive'
        ? websiteApi.archive(org!.id, id)
        : websiteApi.suspend(org!.id, id),
    onSuccess: () => {
      setActionError(null)
      void qc.invalidateQueries({ queryKey: ['websites', org!.id] })
      void qc.invalidateQueries({ queryKey: ['websites-items', org!.id] })
    },
    onError: (e) => setActionError(e instanceof Error ? e.message : t.error),
  })

  if (orgsLoading || isLoading) return <LoadingState />
  if (!org) {
    return (
      <>
        <PageHeader title={s.title} />
        <EmptyState message={t.noOrganization} />
      </>
    )
  }
  if (error || !data) {
    return (
      <ErrorState
        message={error instanceof Error ? error.message : t.error}
        onRetry={() => void refetch()}
      />
    )
  }

  const websites = data?.items ?? []
  // Batch 26.28: one website per organization for every plan.
  const hasActiveWebsite = websites.some((w) => w.status !== 'archived')

  function validate(): boolean {
    const errs: { name?: string; url?: string } = {}
    if (!name.trim()) errs.name = s.nameRequired
    if (!url.trim()) {
      errs.url = s.urlRequired
    } else {
      try {
        const u = new URL(url.trim())
        if (u.protocol !== 'http:' && u.protocol !== 'https:') errs.url = s.urlInvalid
      } catch {
        errs.url = s.urlInvalid
      }
    }
    setFormErrors(errs)
    return Object.keys(errs).length === 0
  }

  function handleCreate() {
    if (!validate()) return
    setCreated(false)
    createMut.mutate({
      name: name.trim(),
      url: url.trim(),
      category: category.trim() || undefined,
      description: description.trim() || undefined,
    })
  }

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>{s.createTitle}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="ws-name">{s.name}</Label>
              <Input
                id="ws-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={s.namePh}
              />
              {formErrors.name ? <p className="text-sm text-destructive">{formErrors.name}</p> : null}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ws-url">{s.url}</Label>
              <Input
                id="ws-url"
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder={s.urlPh}
              />
              {formErrors.url ? <p className="text-sm text-destructive">{formErrors.url}</p> : null}
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ws-category">{s.category}</Label>
              <Input
                id="ws-category"
                value={category}
                onChange={(e) => setCategory(e.target.value)}
                placeholder={s.categoryPh}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="ws-desc">{s.description}</Label>
              <Textarea
                id="ws-desc"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={s.descriptionPh}
              />
            </div>
          </div>
          {hasActiveWebsite ? <Alert>{s.oneWebsiteLimit}</Alert> : null}
          {createError ? <Alert>{createError}</Alert> : null}
          <Button onClick={handleCreate} disabled={createMut.isPending}>
            {createMut.isPending ? t.loading : s.createBtn}
          </Button>
          {created ? <Alert tone="success">{s.createdOk}</Alert> : null}
        </CardContent>
      </Card>

      {actionError ? <Alert className="mb-4">{actionError}</Alert> : null}

      <Card>
        <CardHeader>
          <CardTitle>
            {s.listTitle} ({data?.total ?? websites.length})
          </CardTitle>
        </CardHeader>
        <CardContent>
          {websites.length === 0 ? (
            <EmptyState message={s.noWebsites} />
          ) : (
            <ul className="divide-y">
              {websites.map((w) => (
                <li key={w.id} className="flex flex-wrap items-start justify-between gap-3 py-4 first:pt-0 last:pb-0">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium">{w.name}</span>
                    </div>
                    <a
                      href={w.url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-1 block truncate text-sm text-muted-foreground hover:underline"
                    >
                      {w.url}
                    </a>
                    {w.category ? (
                      <p className="text-sm text-muted-foreground">{w.category}</p>
                    ) : null}
                    {w.description ? (
                      <p className="mt-1 text-sm">{w.description}</p>
                    ) : null}
                    <p className="mt-1 text-xs text-muted-foreground">
                      {s.createdAt}: {fmtDate(w.created_at, timeZone)}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {w.status !== 'archived' ? (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={statusMut.isPending}
                        onClick={() => statusMut.mutate({ id: w.id, action: 'archive' })}
                      >
                        {s.archive}
                      </Button>
                    ) : null}
                    {w.status !== 'suspended' && w.status !== 'archived' ? (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={statusMut.isPending}
                        onClick={() => statusMut.mutate({ id: w.id, action: 'suspend' })}
                      >
                        {s.suspend}
                      </Button>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </>
  )
}
