import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { websiteApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useLang } from '@/lib/i18n'
import { formatDateTime } from '@/lib/dates'
import type { Website } from '@/lib/types'
import { Alert } from './ui/misc'
import { Skeleton } from './ui/misc'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from './ui/select'

export function PageHeader({
  title,
  description,
  actions,
}: {
  title: string
  description?: string
  actions?: React.ReactNode
}) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
        {description ? (
          <p className="mt-1 text-sm text-muted-foreground">{description}</p>
        ) : null}
      </div>
      {actions ? <div className="flex gap-2">{actions}</div> : null}
    </div>
  )
}

export function LoadingState() {
  const { t } = useLang()
  return (
    <div className="space-y-3">
      <p className="text-sm text-muted-foreground">{t.loading}</p>
      <Skeleton className="h-10 w-1/3" />
      <Skeleton className="h-40 w-full" />
      <Skeleton className="h-24 w-full" />
    </div>
  )
}

export function ErrorState({
  message,
  onRetry,
}: {
  message: string
  onRetry?: () => void
}) {
  const { t } = useLang()
  return (
    <Alert>
      <div className="flex items-center justify-between gap-4">
        <span>
          {t.error}: {message}
        </span>
        {onRetry ? (
          <button
            type="button"
            onClick={onRetry}
            className="shrink-0 font-medium underline"
          >
            {t.retry}
          </button>
        ) : null}
      </div>
    </Alert>
  )
}

export function EmptyState({ message }: { message: string }) {
  return (
    <div className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
      {message}
    </div>
  )
}

export function useWebsites() {
  const { org } = useOrg()
  return useQuery({
    // NOTE: this key must differ from the WebsitesPage list key
    // (['websites', orgId] returns the Page object). The two hooks
    // shared one key until 2026-12-05, so whichever page fetched first
    // put its shape in the shared cache and the other page read the
    // wrong shape: WebsitesPage got an array, read .items of it as
    // undefined, and crashed on .length — blanking the whole app.
    queryKey: ['websites-items', org?.id],
    queryFn: () => websiteApi.list(org!.id).then((p) => p?.items ?? []),
    enabled: !!org,
  })
}

export function WebsitePicker({
  value,
  onChange,
}: {
  value: string | null
  onChange: (id: string) => void
}) {
  const { t } = useLang()
  const { data: websites, isLoading } = useWebsites()
  const { org } = useOrg()
  // The persisted selection lives in localStorage (one key per org).
  // It is read during render and re-read when the org changes using
  // the documented "adjust state during render" pattern — no effect
  // is needed to keep the two in sync.
  const [local, setLocal] = useState<string>(() =>
    org ? localStorage.getItem(`tc-website-${org.id}`) ?? '' : '',
  )
  const [prevOrgId, setPrevOrgId] = useState(org?.id)
  if (org?.id !== prevOrgId) {
    setPrevOrgId(org?.id)
    setLocal(org ? localStorage.getItem(`tc-website-${org.id}`) ?? '' : '')
  }
  const current = value ?? local ?? ''

  if (isLoading) return <Skeleton className="h-9 w-64" />
  if (!websites || websites.length === 0) {
    return <EmptyState message={t.noData} />
  }
  const selected = current || websites[0].id
  return (
    <Select
      value={selected}
      onValueChange={(id) => {
        setLocal(id)
        if (org) localStorage.setItem(`tc-website-${org.id}`, id)
        onChange(id)
      }}
    >
      <SelectTrigger className="w-72">
        <SelectValue placeholder={t.websites} />
      </SelectTrigger>
      <SelectContent>
        {websites.map((w: Website) => (
          <SelectItem key={w.id} value={w.id}>
            {w.name} — {w.url}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

/** Format an ISO date. Pass the org's IANA timezone (see
 * ``useOrgTimezone`` in ``@/lib/dates``) to render it in that zone;
 * without one the browser's timezone is used, as before. */
export function fmtDate(value?: string | null, timeZone?: string | null) {
  return formatDateTime(value, timeZone)
}

/** Bold the word Cao cấp / Premium inside a label (batch 26.80):
 *  Premium is a paid differentiator, so its name stands out wherever
 *  it labels a feature, badge or section. Other text is unchanged. */
export function BoldPremium({ text }: { text: string }) {
  const parts = text.split(/(Cao cấp|Premium)/g)
  return (
    <>
      {parts.map((part, i) =>
        part === 'Cao cấp' || part === 'Premium' ? (
          <strong key={i} className="font-bold">{part}</strong>
        ) : (
          <span key={i}>{part}</span>
        ),
      )}
    </>
  )
}

export function fmtVnd(value: number) {
  return new Intl.NumberFormat('vi-VN').format(value) + ' ₫'
}

export function statusVariant(
  status: string,
): 'default' | 'secondary' | 'destructive' | 'outline' | 'success' | 'warning' {
  const s = status.toLowerCase()
  if (['verified', 'completed', 'paid', 'active', 'available', 'approved', 'confirmed'].includes(s))
    return 'success'
  if (['failed', 'rejected', 'false_positive', 'cancelled', 'suspended'].includes(s))
    return 'destructive'
  if (['pending', 'pending_verification', 'pending_review', 'queued', 'running', 'in_progress', 'draft'].includes(s))
    return 'warning'
  return 'secondary'
}
