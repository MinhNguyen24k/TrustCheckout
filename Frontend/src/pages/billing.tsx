import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { billingApi, toApiError } from '@/lib/api'
import type { Plan } from '@/lib/types'
import { useOrg } from '@/lib/auth'
import { useOrgTimezone } from '@/lib/dates'
import { useLang } from '@/lib/i18n'
import { planCoreLines, planDescription, planExtraLines } from '@/lib/planDisplay'
import { premiumFeatureLines, premiumTitle } from '@/lib/processMiningLevel'
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  fmtDate,
  fmtVnd,
  statusVariant,
} from '@/components/common'
import { Alert, Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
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
    title: 'Gói & Thanh toán',
    desc: 'Mua gói qua chuyển khoản ngân hàng SePay. Gói chỉ được kích hoạt khi máy chủ SePay gửi webhook đã xác minh — bạn chuyển khoản theo hướng dẫn rồi theo dõi trạng thái đơn hàng.',
    plans: 'Các gói',
    current: 'Gói hiện tại',
    noSubscription: 'Chưa có gói trả phí — đang dùng gói Free mặc định.',
    entitlements: 'Hạn mức sử dụng',
    websitesUsed: 'Website đã dùng / giới hạn',
    browserScansUsed: 'Lượt quét trình duyệt trong tháng / giới hạn',
    organizationsUsed: 'Tổ chức đã tạo / giới hạn',
    unlimited: 'Không giới hạn',
    orgOne: 'tổ chức',
    orgsUnit: 'tổ chức',
    browserScanPerMonth: 'lượt quét trình duyệt / tháng',
    browserScansPerMonth: 'lượt quét trình duyệt / tháng',
    perMonth: '/tháng',
    perYear: '/năm',
    monthly: 'Tháng',
    yearly: 'Năm',
    saveTwoMonths: 'Tiết kiệm 2 tháng — trả 10 tháng, dùng 12 tháng',
    period: 'Kỳ hạn',
    buy: 'Mua gói này',
    method: 'Phương thức thanh toán',
    methodNotConfigured: 'Chưa cấu hình trên máy chủ',
    sepayMethod: 'SePay — chuyển khoản ngân hàng',
    orderHistory: 'Lịch sử thanh toán',
    noOrders: 'Chưa có đơn hàng nào.',
    cancel: 'Hủy gói (hết chu kỳ)',
    cancelling: 'Đang hủy…',
    cancelConfirm: 'Hủy gói sẽ có hiệu lực khi hết chu kỳ hiện tại. Bạn có chắc chắn?',
    cancelAtPeriodEnd: 'Sẽ hủy khi hết chu kỳ',
    start: 'Bắt đầu',
    end: 'Kết thúc',
    price: 'Giá',
    confirmChangeTitle: 'Xác nhận đổi gói',
    confirmChangeBody:
      'Đổi gói sẽ thay thế gói hiện tại; gói cũ sẽ bị thay thế. Mua lại cùng gói, cùng kỳ sẽ gia hạn theo kỳ đó (1 tháng hoặc 12 tháng).',
    confirmPeriodBody:
      'Đổi kỳ hạn sẽ thay thế gói hiện tại; gói cũ sẽ bị thay thế. Mua lại cùng gói, cùng kỳ sẽ gia hạn theo kỳ đó (1 tháng hoặc 12 tháng).',
    confirm: 'Xác nhận',
    sepayNotConfigured:
      'SePay chưa được cấu hình trên máy chủ (sepay_not_configured): cần đặt SEPAY_WEBHOOK_SECRET, SEPAY_BANK_CODE, SEPAY_BANK_NAME, SEPAY_ACCOUNT_NUMBER và SEPAY_ACCOUNT_HOLDER.',
    samePlan: 'Mua lại cùng gói, cùng kỳ = gia hạn theo kỳ đó (1 tháng hoặc 12 tháng).',
    diffPlan: 'Đổi gói hoặc đổi kỳ = thay thế gói hiện tại (gói cũ bị thay thế).',
    renewalNote: 'Một tổ chức chỉ có một gói đang hoạt động.',
    txnRef: 'Mã giao dịch',
    provider: 'Cổng',
    amount: 'Số tiền',
    status: 'Trạng thái',
    subscriptionStatus: 'Trạng thái gói',
    paidAt: 'Thanh toán lúc',
  },
  en: {
    title: 'Pricing & Billing',
    desc: 'Buy a plan via SePay bank transfer. A plan activates only when SePay\'s server sends a verified webhook — you transfer following the instructions, then watch the order status.',
    plans: 'Plans',
    current: 'Current subscription',
    noSubscription: 'No paid plan yet — using the default Free plan.',
    entitlements: 'Usage limits',
    websitesUsed: 'Websites used / limit',
    browserScansUsed: 'Browser scans this month / limit',
    organizationsUsed: 'Organizations created / limit',
    unlimited: 'Unlimited',
    orgOne: 'organization',
    orgsUnit: 'organizations',
    browserScanPerMonth: 'browser scan / month',
    browserScansPerMonth: 'browser scans / month',
    perMonth: '/month',
    perYear: '/year',
    monthly: 'Monthly',
    yearly: 'Yearly',
    saveTwoMonths: 'Save 2 months — pay for 10, use 12',
    period: 'Period',
    buy: 'Buy this plan',
    method: 'Payment method',
    methodNotConfigured: 'Not configured on the server',
    sepayMethod: 'SePay — bank transfer',
    orderHistory: 'Payment history',
    noOrders: 'No orders yet.',
    cancel: 'Cancel subscription (at period end)',
    cancelling: 'Cancelling…',
    cancelConfirm: 'Cancelling takes effect at the end of the current period. Are you sure?',
    cancelAtPeriodEnd: 'Cancels at period end',
    start: 'Start',
    end: 'End',
    price: 'Price',
    confirmChangeTitle: 'Confirm plan change',
    confirmChangeBody:
      'Changing plan replaces the current subscription; the old one becomes Superseded. Buying the same plan in the same period renews it for that period (1 month or 12 months).',
    confirmPeriodBody:
      'Changing the billing period replaces the current subscription; the old one becomes Superseded. Buying the same plan in the same period renews it for that period (1 month or 12 months).',
    confirm: 'Confirm',
    sepayNotConfigured:
      'SePay is not configured on the server (sepay_not_configured): SEPAY_WEBHOOK_SECRET, SEPAY_BANK_CODE, SEPAY_BANK_NAME, SEPAY_ACCOUNT_NUMBER and SEPAY_ACCOUNT_HOLDER must be set.',
    samePlan: 'Buying the same plan in the same period = renewal for that period (1 month or 12 months).',
    diffPlan: 'Switching plans or periods = replaces the current one (old becomes Superseded).',
    renewalNote: 'One organization has only one active subscription.',
    txnRef: 'Transaction ref',
    provider: 'Provider',
    amount: 'Amount',
    status: 'Status',
    subscriptionStatus: 'Subscription status',
    paidAt: 'Paid at',
  },
}


const SUBSCRIPTION_STATUS_LABELS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    active: 'Đang hoạt động',
    pending: 'Đang chờ',
    cancelled: 'Đã hủy',
    expired: 'Đã hết hạn',
    superseded: 'Đã bị thay thế',
  },
  en: {
    active: 'Active',
    pending: 'Pending',
    cancelled: 'Cancelled',
    expired: 'Expired',
    superseded: 'Superseded',
  },
}

function subscriptionStatusLabel(lang: 'vi' | 'en', status: string): string {
  return SUBSCRIPTION_STATUS_LABELS[lang][status] ?? status
}

export function BillingPage() {
  const { lang, t } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const timeZone = useOrgTimezone()
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const [selectedPlan, setSelectedPlan] = useState<string | null>(null)
  // Billing period for the purchase, monthly by default. Prices
  // always come from the API (stored monthly + yearly prices).
  const [period, setPeriod] = useState<'monthly' | 'yearly'>('monthly')
  const [buyError, setBuyError] = useState<string | null>(null)
  const [confirmOpen, setConfirmOpen] = useState(false)
  const [confirmCancelOpen, setConfirmCancelOpen] = useState(false)

  const plansQuery = useQuery({
    queryKey: ['billing-plans'],
    queryFn: () => billingApi.plans(),
    enabled: !!org,
  })
  /** Which payment methods the server has configured (never assumed). */
  const providersQuery = useQuery({
    queryKey: ['billing-providers'],
    queryFn: () => billingApi.providers(),
    enabled: !!org,
  })
  const subscriptionQuery = useQuery({
    queryKey: ['billing-subscription', org?.id],
    queryFn: () => billingApi.subscription(org!.id),
    enabled: !!org,
  })
  const entitlementsQuery = useQuery({
    queryKey: ['billing-entitlements', org?.id],
    queryFn: () => billingApi.entitlements(org!.id),
    enabled: !!org,
  })
  const ordersQuery = useQuery({
    queryKey: ['billing-orders', org?.id],
    queryFn: () => billingApi.listOrders(org!.id),
    enabled: !!org,
  })

  const createOrder = useMutation({
    mutationFn: (confirmPlanChange: boolean) =>
      billingApi.createOrder(org!.id, {
        plan_code: selectedPlan!,
        provider: 'sepay',
        billing_period: period,
        return_url: `${window.location.origin}/app/billing/sepay-transfer`,
        confirm_plan_change: confirmPlanChange,
      }),
    onSuccess: (order) => {
      setBuyError(null)
      setConfirmOpen(false)
      // SePay has no payment page to redirect to: the transfer
      // instructions page shows the bank details and polls the
      // order until the webhook activates it.
      void queryClient.invalidateQueries({ queryKey: ['billing-orders'] })
      navigate(`/app/billing/sepay-transfer?order=${order.id}`)
    },
    onError: (err) => {
      const apiErr = toApiError(err)
      if (apiErr.status === 409) {
        // Plan change needs an explicit confirmation.
        setConfirmOpen(true)
        setBuyError(null)
        return
      }
      if (apiErr.status === 503) {
        setBuyError(s.sepayNotConfigured)
        return
      }
      setBuyError(apiErr.message)
    },
  })

  const cancel = useMutation({
    mutationFn: () => billingApi.cancelSubscription(org!.id),
    onSuccess: () => {
      setConfirmCancelOpen(false)
      setBuyError(null)
      void queryClient.invalidateQueries({ queryKey: ['billing-subscription'] })
      void queryClient.invalidateQueries({ queryKey: ['billing-entitlements'] })
    },
    onError: (err) => setBuyError(toApiError(err).message),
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

  const plans = plansQuery.data ?? []
  const subscription = subscriptionQuery.data ?? null
  const entitlements = entitlementsQuery.data ?? null
  const orders = ordersQuery.data?.items ?? []
  const providers = providersQuery.data ?? []
  const isSePayConfigured =
    providers.find((p) => p.code === 'sepay')?.configured ?? true
  const currentPlanCode = subscription?.plan.code ?? null
  const selected = plans.find((p) => p.code === selectedPlan) ?? null
  // A change of plan OR of billing period replaces the
  // subscription (backend asks for confirmation with a 409);
  // the same plan in the same period is a renewal.
  const isPeriodChange =
    selected !== null &&
    subscription !== null &&
    subscription.billing_period !== period
  const isPlanChange =
    (selected !== null &&
      currentPlanCode !== null &&
      selected.code !== currentPlanCode) ||
    isPeriodChange

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />

      <Alert tone="info" className="mb-4">
        {s.renewalNote} {s.samePlan} {s.diffPlan}
      </Alert>

      {buyError ? (
        <Alert className="mb-4">
          {t.error}: {buyError}
        </Alert>
      ) : null}

      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{s.current}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {subscriptionQuery.isLoading ? (
              <LoadingState />
            ) : subscriptionQuery.error ? (
              <ErrorState message={subscriptionQuery.error.message} />
            ) : !subscription ? (
              <EmptyState message={s.noSubscription} />
            ) : (
              <>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="text-lg font-semibold">
                    {subscription.plan.name}
                  </span>
                  <Badge variant={statusVariant(subscription.status)}>
                    {subscriptionStatusLabel(lang, subscription.status)}
                  </Badge>
                  {subscription.cancel_at_period_end ? (
                    <Badge variant="warning">{s.cancelAtPeriodEnd}</Badge>
                  ) : null}
                </div>
                <dl className="space-y-1 text-sm">
                  <div className="flex justify-between gap-4">
                    <dt className="text-muted-foreground">{s.period}</dt>
                    <dd>
                      {subscription.billing_period === 'yearly' ? s.yearly : s.monthly}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-4">
                    <dt className="text-muted-foreground">{s.start}</dt>
                    <dd>{fmtDate(subscription.start_at, timeZone)}</dd>
                  </div>
                  <div className="flex justify-between gap-4">
                    <dt className="text-muted-foreground">{s.end}</dt>
                    <dd>{fmtDate(subscription.end_at, timeZone)}</dd>
                  </div>
                  <div className="flex flex-wrap justify-between gap-x-4 gap-y-1">
                    <dt className="min-w-0 text-muted-foreground">{s.price}</dt>
                    <dd className="shrink-0 whitespace-nowrap text-right">
                      {fmtVnd(
                        subscription.billing_period === 'yearly'
                          ? subscription.plan.price_yearly_vnd
                          : subscription.plan.price_monthly_vnd,
                      )}{' '}
                      {subscription.billing_period === 'yearly' ? s.perYear : s.perMonth}
                    </dd>
                  </div>
                </dl>
                {!subscription.cancel_at_period_end ? (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => setConfirmCancelOpen(true)}
                  >
                    {s.cancel}
                  </Button>
                ) : null}
              </>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>{s.entitlements}</CardTitle>
          </CardHeader>
          <CardContent>
            {entitlementsQuery.isLoading ? (
              <LoadingState />
            ) : entitlementsQuery.error ? (
              <ErrorState message={entitlementsQuery.error.message} />
            ) : !entitlements ? (
              <EmptyState message={t.noData} />
            ) : (
              <dl className="space-y-2 text-sm">
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">Plan</dt>
                  <dd className="font-medium">{entitlements.plan.name}</dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">{s.websitesUsed}</dt>
                  <dd className="font-medium">
                    {entitlements.websites_used} / {entitlements.websites_limit}
                  </dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">{s.browserScansUsed}</dt>
                  <dd className="font-medium">
                    {entitlements.browser_scans_used_this_month} /{' '}
                    {entitlements.browser_scans_limit === null
                      ? s.unlimited
                      : entitlements.browser_scans_limit}
                  </dd>
                </div>
                <div className="flex justify-between gap-4">
                  <dt className="text-muted-foreground">{s.organizationsUsed}</dt>
                  <dd className="font-medium">
                    {entitlements.organizations_used ?? '—'} /{' '}
                    {entitlements.organizations_limit === null
                      ? s.unlimited
                      : (entitlements.organizations_limit ?? '—')}
                  </dd>
                </div>
              </dl>
            )}
          </CardContent>
        </Card>
      </div>

      <h2 className="mb-3 mt-8 text-lg font-semibold">{s.plans}</h2>
      <div className="mb-4 inline-flex rounded-full border bg-card p-1" role="group">
        {(['monthly', 'yearly'] as const).map((p) => (
          <button
            key={p}
            type="button"
            onClick={() => setPeriod(p)}
            aria-pressed={period === p}
            className={
              period === p
                ? 'rounded-full bg-primary px-4 py-1.5 text-sm font-bold text-primary-foreground'
                : 'rounded-full px-4 py-1.5 text-sm font-semibold text-muted-foreground hover:text-foreground'
            }
          >
            {p === 'monthly' ? s.monthly : s.yearly}
          </button>
        ))}
      </div>
      {/* Yearly saving is one shared rule — say it once here, not on
          every plan card. */}
      {period === 'yearly' ? (
        <p className="mb-4 text-sm font-semibold text-teal">{s.saveTwoMonths}</p>
      ) : null}
      {plansQuery.isLoading ? (
        <LoadingState />
      ) : plansQuery.error ? (
        <ErrorState
          message={plansQuery.error.message}
          onRetry={() => void plansQuery.refetch()}
        />
      ) : plans.length === 0 ? (
        <EmptyState message={t.noData} />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
          {plans.map((plan: Plan) => {
            const isCurrent = plan.code === currentPlanCode
            const isSelected = plan.code === selectedPlan
            return (
              <Card
                key={plan.code}
                className={
                  isSelected
                    ? 'border-primary ring-1 ring-primary'
                    : isCurrent
                      ? 'border-emerald-600/50'
                      : undefined
                }
              >
                <CardHeader>
                  <CardTitle className="flex flex-wrap items-center gap-2">
                    {plan.name}
                    {isCurrent ? (
                      <Badge variant="success">Active</Badge>
                    ) : null}
                  </CardTitle>
                  <p className="text-sm text-muted-foreground">
                    {planDescription(plan.code, lang, plan.description)}
                  </p>
                </CardHeader>
                <CardContent className="min-w-0 space-y-3">
                  <div className="flex min-w-0 flex-wrap items-baseline gap-x-1.5">
                    <span className="whitespace-nowrap text-xl font-bold sm:text-2xl">
                      {fmtVnd(
                        period === 'yearly' ? plan.price_yearly_vnd : plan.price_monthly_vnd,
                      )}
                    </span>
                    <span className="shrink-0 whitespace-nowrap text-sm font-normal text-muted-foreground">
                      {period === 'yearly' ? s.perYear : s.perMonth}
                    </span>
                  </div>
                  {period === 'yearly' && plan.price_yearly_vnd > 0 ? (
                    <p className="text-xs text-muted-foreground">
                      ≈ {fmtVnd(Math.round(plan.price_yearly_vnd / 12))}
                      {s.perMonth}
                    </p>
                  ) : null}
                  <ul className="space-y-1 text-sm">
                    {/* Batch 26.28: plan limits are only organizations
                        + browser scans/month. */}
                    <li>
                      {plan.max_organizations === null
                        ? `${s.unlimited} ${s.orgsUnit}`
                        : `${plan.max_organizations} ${
                            plan.max_organizations === 1 ? s.orgOne : s.orgsUnit
                          }`}
                    </li>
                    <li>
                      {plan.max_browser_scans_per_month === null
                        ? `${s.unlimited} ${s.browserScansPerMonth}`
                        : `${plan.max_browser_scans_per_month} ${
                            plan.max_browser_scans_per_month === 1
                              ? s.browserScanPerMonth
                              : s.browserScansPerMonth
                          }`}
                    </li>
                    {/* Batch 26.71: core-first cards, same as landing —
                        limits, core line, Premium block (title + at
                        most 3 short lines, no activation status),
                        then extra lines. Free shows no Premium block. */}
                    {planCoreLines(plan.code, lang).map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                    {plan.process_mining_premium_enabled ? (
                      <li>
                        {premiumTitle(lang)}
                        <ul className="mt-1 grid gap-1 pl-3 text-[13px] leading-snug text-muted-foreground">
                          {premiumFeatureLines(lang).map((line) => (
                            <li key={line} className="flex gap-1.5">
                              <span aria-hidden="true" className="flex-none">
                                ·
                              </span>
                              {line}
                            </li>
                          ))}
                        </ul>
                      </li>
                    ) : null}
                    {planExtraLines(plan.code, lang).map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                  <Button
                    className="w-full"
                    variant={isSelected ? 'default' : 'outline'}
                    disabled={plan.code === 'free'}
                    onClick={() => {
                      setSelectedPlan(plan.code)
                      setBuyError(null)
                    }}
                  >
                    {plan.code === 'free' ? plan.name : s.buy}
                  </Button>
                </CardContent>
              </Card>
            )
          })}
        </div>
      )}

      {selected ? (
        <Card className="mt-4">
          <CardContent className="flex flex-wrap items-end gap-4 pt-6">
            <div className="space-y-1">
              <span className="text-sm font-medium">{s.method}</span>
              <p className="text-sm">
                {s.sepayMethod}
                {!isSePayConfigured ? ` — ${s.methodNotConfigured}` : ''}
              </p>
            </div>
            <Button
              size="lg"
              className="h-auto min-h-10 whitespace-normal"
              disabled={createOrder.isPending || !isSePayConfigured}
              onClick={() => {
                if (isPlanChange) {
                  setConfirmOpen(true)
                } else {
                  void createOrder.mutate(false)
                }
              }}
            >
              {s.buy}: {selected.name} —{' '}
              {fmtVnd(
                period === 'yearly' ? selected.price_yearly_vnd : selected.price_monthly_vnd,
              )}
            </Button>
          </CardContent>
        </Card>
      ) : null}

      <Card className="mt-8">
        <CardHeader>
          <CardTitle>{s.orderHistory}</CardTitle>
        </CardHeader>
        <CardContent>
          {ordersQuery.isLoading ? (
            <LoadingState />
          ) : ordersQuery.error ? (
            <ErrorState
              message={ordersQuery.error.message}
              onRetry={() => void ordersQuery.refetch()}
            />
          ) : orders.length === 0 ? (
            <EmptyState message={s.noOrders} />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>{s.txnRef}</TableHead>
                  <TableHead>Plan</TableHead>
                  <TableHead>{s.period}</TableHead>
                  <TableHead>{s.provider}</TableHead>
                  <TableHead>{s.amount}</TableHead>
                  <TableHead>{s.status}</TableHead>
                  <TableHead>{s.subscriptionStatus}</TableHead>
                  <TableHead>{s.paidAt}</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {orders.map((o) => (
                  <TableRow key={o.id}>
                    <TableCell className="font-mono text-xs">{o.txn_ref}</TableCell>
                    <TableCell>{o.plan_name}</TableCell>
                    <TableCell>
                      {o.billing_period === 'yearly' ? s.yearly : s.monthly}
                    </TableCell>
                    <TableCell>{o.provider}</TableCell>
                    <TableCell>{fmtVnd(o.amount_vnd)}</TableCell>
                    <TableCell>
                      <Badge variant={statusVariant(o.status)}>{o.status}</Badge>
                    </TableCell>
                    <TableCell>{o.subscription_status ?? '—'}</TableCell>
                    <TableCell>{fmtDate(o.paid_at, timeZone)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{s.confirmChangeTitle}</DialogTitle>
            <DialogDescription>
              {isPeriodChange && selected?.code === currentPlanCode
                ? s.confirmPeriodBody
                : s.confirmChangeBody}
            </DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirmOpen(false)}>
              {t.cancel}
            </Button>
            <Button
              disabled={createOrder.isPending}
              onClick={() => void createOrder.mutate(true)}
            >
              {s.confirm}
            </Button>
          </div>
        </DialogContent>
      </Dialog>

      <Dialog open={confirmCancelOpen} onOpenChange={setConfirmCancelOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>{s.cancel}</DialogTitle>
            <DialogDescription>{s.cancelConfirm}</DialogDescription>
          </DialogHeader>
          <div className="flex justify-end gap-2">
            <Button variant="outline" onClick={() => setConfirmCancelOpen(false)}>
              {t.cancel}
            </Button>
            <Button
              variant="destructive"
              disabled={cancel.isPending}
              onClick={() => void cancel.mutate()}
            >
              {cancel.isPending ? s.cancelling : s.confirm}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </>
  )
}
