import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { orgApi } from '@/lib/api'
import { useOrg } from '@/lib/auth'
import { useLang } from '@/lib/i18n'
import { EmptyState, ErrorState, LoadingState, PageHeader, statusVariant } from '@/components/common'
import { Badge } from '@/components/ui/misc'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

export function OverviewPage() {
  const { t } = useLang()
  const { org, orgsLoading } = useOrg()
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['overview', org?.id],
    queryFn: () => orgApi.overview(org!.id),
    enabled: !!org,
  })

  if (orgsLoading || isLoading) return <LoadingState />
  if (!org) {
    return (
      <>
        <PageHeader title={t.overview} />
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

  const modules = Object.entries(data.modules)
  return (
    <>
      <PageHeader title={t.overview} description={org.name} />
      <div className="grid gap-4 md:grid-cols-4">
        <StatCard label={t.websites} value={String(data.websites.total)} />
        <StatCard
          label="Verified"
          value={`${data.websites.verified_percentage ?? '—'}%`}
        />
        <StatCard label={t.organizations} value={String(data.members.total)} />
        <StatCard
          label="Recent websites"
          value={String(data.recent_websites.length)}
        />
      </div>

      <div className="mt-6 grid gap-4 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{t.websites}</CardTitle>
          </CardHeader>
          <CardContent>
            {data.recent_websites.length === 0 ? (
              <EmptyState message={t.noData} />
            ) : (
              <ul className="space-y-2">
                {data.recent_websites.map((w) => (
                  <li key={w.id} className="flex items-center justify-between gap-2 text-sm">
                    <Link to="/app/websites" className="font-medium hover:underline">
                      {w.name}
                    </Link>
                    <Badge variant={statusVariant(w.status)}>{w.status}</Badge>
                  </li>
                ))}
              </ul>
            )}
            <div className="mt-4">
              <Link to="/app/websites" className="text-sm font-medium text-primary underline">
                {t.viewDetails} →
              </Link>
            </div>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Modules</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-2">
              {modules.map(([key, mod]) => (
                <li key={key} className="flex items-center justify-between gap-2 text-sm">
                  <span className="capitalize">{key.replaceAll('_', ' ')}</span>
                  <span className="flex items-center gap-2">
                    <Badge variant={mod.status === 'available' ? 'success' : 'secondary'}>
                      {mod.status}
                    </Badge>
                    <span className="text-muted-foreground">
                      {mod.count ?? '—'}
                    </span>
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>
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
