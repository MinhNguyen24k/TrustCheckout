import { useEffect, useRef, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Bell } from 'lucide-react'
import { useNavigate } from 'react-router-dom'
import { notificationApi } from '@/lib/api'
import { formatDateTime, useOrgTimezone } from '@/lib/dates'
import { useLang } from '@/lib/i18n'
import { cn } from '@/lib/utils'
import { Button } from './ui/button'

/** Header bell (batch 26.41): in-app notifications for the signed-in
 * user — e.g. being assigned a recommendation. Polls every 30s,
 * shows the unread count, and marks items read on open. */
export function NotificationBell() {
  const { t } = useLang()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const timeZone = useOrgTimezone()
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement>(null)

  const { data } = useQuery({
    queryKey: ['notifications'],
    queryFn: () => notificationApi.list(),
    refetchInterval: 30_000,
  })
  const unread = data?.unread_count ?? 0
  const items = data?.items ?? []

  const invalidate = () =>
    void queryClient.invalidateQueries({ queryKey: ['notifications'] })
  const markRead = useMutation({
    mutationFn: (id: string) => notificationApi.markRead(id),
    onSuccess: invalidate,
  })
  const markAllRead = useMutation({
    mutationFn: () => notificationApi.markAllRead(),
    onSuccess: invalidate,
  })

  useEffect(() => {
    if (!open) return
    const onClick = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', onClick)
    return () => document.removeEventListener('mousedown', onClick)
  }, [open])

  return (
    <div ref={rootRef} className="relative">
      <Button
        variant="ghost"
        size="icon"
        onClick={() => setOpen((v) => !v)}
        title={t.notifications}
        aria-label={t.notifications}
      >
        <Bell className="h-4 w-4" />
        {unread > 0 ? (
          <span className="absolute -right-0.5 -top-0.5 flex h-4 min-w-4 items-center justify-center rounded-full bg-destructive px-1 text-[10px] font-bold text-destructive-foreground">
            {unread > 99 ? '99+' : unread}
          </span>
        ) : null}
      </Button>
      {open ? (
        <div className="absolute right-0 top-full z-50 mt-2 w-80 max-w-[90vw] rounded-md border bg-popover text-popover-foreground shadow-md">
          <div className="flex items-center justify-between border-b px-3 py-2">
            <span className="text-sm font-semibold">{t.notifications}</span>
            {unread > 0 ? (
              <button
                type="button"
                className="text-xs text-muted-foreground hover:text-foreground"
                onClick={() => markAllRead.mutate()}
              >
                {t.notificationsMarkAllRead}
              </button>
            ) : null}
          </div>
          <div className="max-h-80 overflow-y-auto">
            {items.length === 0 ? (
              <p className="px-3 py-4 text-sm text-muted-foreground">
                {t.notificationsEmpty}
              </p>
            ) : (
              items.map((item) => (
                <button
                  key={item.id}
                  type="button"
                  className={cn(
                    'block w-full border-b px-3 py-2 text-left last:border-b-0 hover:bg-accent',
                    !item.read_at && 'bg-accent/50',
                  )}
                  onClick={() => {
                    if (!item.read_at) markRead.mutate(item.id)
                    setOpen(false)
                    if (item.link) navigate(item.link)
                  }}
                >
                  <span className="flex items-center gap-2 text-sm font-medium">
                    {!item.read_at ? (
                      <span className="h-2 w-2 shrink-0 rounded-full bg-destructive" />
                    ) : null}
                    {item.title}
                  </span>
                  {item.body ? (
                    <span className="mt-0.5 block text-xs text-muted-foreground">
                      {item.body}
                    </span>
                  ) : null}
                  <span className="mt-0.5 block text-[11px] text-muted-foreground">
                    {formatDateTime(item.created_at, timeZone)}
                  </span>
                </button>
              ))
            )}
          </div>
        </div>
      ) : null}
    </div>
  )
}
