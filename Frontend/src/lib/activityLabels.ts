import type { Lang } from '@/lib/i18n'

/** Shared canonical activity labels (batch 26.80).
 *  Backend stores canonical English activity names; every page must
 *  render them through this one mapping so VI never leaks raw names
 *  like "Order Confirmed" and pages cannot drift apart. Unknown /
 *  custom activities are user data and shown as-is. */
const ACTIVITY_LABELS_VI: Record<string, string> = {
  'Product Viewed': 'Xem sản phẩm',
  'Added to Cart': 'Thêm vào giỏ hàng',
  'Checkout Started': 'Bắt đầu thanh toán',
  'Payment Initiated': 'Khởi tạo thanh toán',
  'Payment Failed': 'Thanh toán thất bại',
  'Order Completed': 'Hoàn tất đơn hàng',
  'Order Confirmed': 'Xác nhận đơn',
  'Order Packed': 'Đóng gói',
  'Order Shipped': 'Đang giao hàng',
  'Order Delivered': 'Giao thành công',
  'Delivery Failed': 'Giao thất bại',
  'Refund Completed': 'Hoàn tiền',
  'Support Requested': 'Yêu cầu hỗ trợ',
  page_view: 'Xem sản phẩm',
  add_to_cart: 'Thêm vào giỏ hàng',
  begin_checkout: 'Bắt đầu thanh toán',
  add_payment_info: 'Nhập thông tin thanh toán',
  purchase: 'Hoàn tất đơn hàng',
}

export function activityLabel(
  name: string | null | undefined,
  lang: Lang,
): string {
  if (!name) return '—'
  return lang === 'vi' ? (ACTIVITY_LABELS_VI[name] ?? name) : name
}
