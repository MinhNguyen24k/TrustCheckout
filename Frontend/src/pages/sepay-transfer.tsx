import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { billingApi } from '@/lib/api'
import type { PaymentOrder } from '@/lib/types'
import { useOrg } from '@/lib/auth'
import { useLang } from '@/lib/i18n'
import { Alert, Badge } from '@/components/ui/misc'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { EmptyState, LoadingState, PageHeader, fmtVnd } from '@/components/common'

const STRINGS: Record<'vi' | 'en', Record<string, string>> = {
  vi: {
    title: 'Chuyển khoản SePay',
    desc: 'Chuyển khoản đúng số tiền và nội dung bên dưới. Gói chỉ được kích hoạt khi SePay gửi webhook đã xác minh — trang này tự cập nhật trạng thái trong lúc chờ.',
    bank: 'Ngân hàng',
    accountNumber: 'Số tài khoản',
    accountHolder: 'Chủ tài khoản',
    amount: 'Số tiền',
    content: 'Nội dung chuyển khoản',
    contentNote:
      'Nhập đúng nội dung này khi chuyển khoản — SePay nhận diện đơn hàng bằng mã trong nội dung.',
    copy: 'Sao chép',
    copied: 'Đã sao chép',
    qr: 'Quét mã VietQR bằng ứng dụng ngân hàng',
    paid: 'Đã thanh toán — gói đã được kích hoạt.',
    pending: 'Đang chờ SePay xác nhận chuyển khoản…',
    failed: 'Đơn hàng này đã thất bại.',
    noOrder: 'Không tìm thấy đơn hàng.',
    missingOrder: 'Thiếu mã đơn hàng (?order=...).',
    goToBilling: 'Về trang Gói & Thanh toán',
    orderCode: 'Mã đơn',
  },
  en: {
    title: 'SePay bank transfer',
    desc: 'Transfer the exact amount with the content below. The plan activates only when SePay sends a verified webhook — this page updates the status while waiting.',
    bank: 'Bank',
    accountNumber: 'Account number',
    accountHolder: 'Account holder',
    amount: 'Amount',
    content: 'Transfer content',
    contentNote:
      'Type this content exactly when transferring — SePay matches the order by the code in the content.',
    copy: 'Copy',
    copied: 'Copied',
    qr: 'Scan the VietQR code with your banking app',
    paid: 'Paid — the plan is now active.',
    pending: 'Waiting for SePay to confirm the transfer…',
    failed: 'This order has failed.',
    noOrder: 'Order not found.',
    missingOrder: 'Missing order id (?order=...).',
    goToBilling: 'Back to Pricing & Billing',
    orderCode: 'Order code',
  },
}

/**
 * SePay transfer-instructions page. There is no SePay checkout
 * page to redirect to: the customer transfers manually, so this
 * page shows the bank details, the payment code and a VietQR image
 * (all derived from the real order), then polls the backend
 * (every 5 s, up to ~60 s) so the status flips to paid once the
 * SePay webhook arrives and activates the subscription.
 */
export function SepayTransferPage() {
  const { lang } = useLang()
  const s = STRINGS[lang]
  const { org, orgsLoading } = useOrg()
  const [params] = useSearchParams()
  const orderId = params.get('order')
  const [order, setOrder] = useState<PaymentOrder | null>(null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState<string | null>(null)

  useEffect(() => {
    if (!org || !orderId) return
    let cancelled = false
    let attempts = 0
    const fetchOnce = () => {
      billingApi
        .getOrder(org.id, orderId)
        .then((o) => {
          if (cancelled) return
          setOrder(o)
          // Keep polling while the webhook has not arrived yet.
          if (o.status !== 'paid' && attempts < 12) {
            attempts += 1
            window.setTimeout(fetchOnce, 5000)
          }
        })
        .catch((err: unknown) => {
          if (cancelled) return
          setError(err instanceof Error ? err.message : String(err))
        })
    }
    fetchOnce()
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [org, orderId])

  // Loading is derived during render (no setState in the effect):
  // still loading while the org is resolving, or while an order was
  // requested but neither the order nor an error has arrived yet.
  const loading = orgsLoading || (Boolean(org && orderId) && order === null && error === '')

  const copyText = (key: string, text: string) => {
    void navigator.clipboard.writeText(text).then(() => {
      setCopied(key)
      window.setTimeout(() => setCopied((c) => (c === key ? null : c)), 2000)
    })
  }

  if (loading) return <LoadingState />

  return (
    <>
      <PageHeader title={s.title} description={s.desc} />
      {error ? (
        <Alert>{error}</Alert>
      ) : !orderId ? (
        <EmptyState message={s.missingOrder} />
      ) : !order ? (
        <EmptyState message={s.noOrder} />
      ) : (
        <Card className="mx-auto w-full max-w-3xl">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              {order.plan_name}
              <Badge variant={order.status === 'paid' ? 'success' : 'warning'}>
                {order.status}
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-4 text-sm">
            <p>
              {s.orderCode}: <code>{order.sepay_payment_code ?? order.txn_ref}</code>
            </p>
            <dl className="mx-auto max-w-xl space-y-2">
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{s.bank}</dt>
                <dd className="font-medium">{order.sepay_bank_name ?? '—'}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{s.accountNumber}</dt>
                <dd className="flex items-center gap-2">
                  <code className="font-medium">{order.sepay_account_number ?? '—'}</code>
                  {order.sepay_account_number ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        copyText('account', order.sepay_account_number as string)
                      }
                    >
                      {copied === 'account' ? s.copied : s.copy}
                    </Button>
                  ) : null}
                </dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{s.accountHolder}</dt>
                <dd className="font-medium">{order.sepay_account_holder ?? '—'}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{s.amount}</dt>
                <dd className="font-medium">{fmtVnd(order.amount_vnd)}</dd>
              </div>
              <div className="flex justify-between gap-4">
                <dt className="text-muted-foreground">{s.content}</dt>
                <dd className="flex items-center gap-2">
                  <code className="font-medium">{order.sepay_transfer_content ?? '—'}</code>
                  {order.sepay_transfer_content ? (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() =>
                        copyText('content', order.sepay_transfer_content as string)
                      }
                    >
                      {copied === 'content' ? s.copied : s.copy}
                    </Button>
                  ) : null}
                </dd>
              </div>
            </dl>
            <p className="mx-auto max-w-xl text-muted-foreground">{s.contentNote}</p>
            {order.sepay_qr_url ? (
              <div className="flex flex-col items-center pt-2 text-center">
                <p className="mb-3 text-muted-foreground">{s.qr}</p>
                <img
                  src={order.sepay_qr_url}
                  alt="VietQR"
                  className="mx-auto block w-72 max-w-full rounded border bg-white p-2 sm:w-80"
                />
              </div>
            ) : null}
            <Alert tone="info">
              {order.status === 'paid'
                ? s.paid
                : order.status === 'failed'
                  ? s.failed
                  : s.pending}
            </Alert>
            <div className="flex justify-center pt-1">
              <Button asChild className="mt-2">
                <Link to="/app/billing">{s.goToBilling}</Link>
              </Button>
            </div>
          </CardContent>
        </Card>
      )}
    </>
  )
}
