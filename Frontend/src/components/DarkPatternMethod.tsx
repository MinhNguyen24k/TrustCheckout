import { useLang, type Lang } from '@/lib/i18n'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'

/**
 * How dark patterns are determined (batch 26.40) — shown up front on
 * the Website Audit and Dark Pattern Detection pages so users know
 * the method and its limits before scanning. The copy mirrors the
 * backend rule engine (15 rules / 7 Mathur types in
 * detection_engine.py); if rules change, update this text too.
 */
const STRINGS: Record<
  Lang,
  {
    title: string
    howTitle: string
    how: string[]
    typesTitle: string
    types: [string, string][]
    limitTitle: string
    limit: string
  }
> = {
  vi: {
    title: 'Cách xác định dark pattern',
    howTitle: 'Hệ thống quét như thế nào',
    how: [
      'Quét mã HTML của trang đang hiển thị — cả nội dung chữ lẫn cấu trúc trang (ô chọn được tích sẵn, lựa chọn được chọn sẵn). Phần tử đang ẩn không bị quét.',
      'Ảnh chụp màn hình chỉ được lưu làm bằng chứng để đối chiếu, hệ thống không phân tích ảnh.',
      'Đối chiếu với 15 quy tắc thuộc 7 loại dark pattern dưới đây. Mỗi phát hiện lưu lại câu chữ khớp, vị trí trên trang, lý do bị gắn cờ và độ tin cậy.',
    ],
    typesTitle: '7 loại được kiểm tra, kèm ví dụ điều kiện gắn cờ',
    types: [
      ['Khan hiếm', '“Chỉ còn 1–10 sản phẩm”, “sắp hết hàng”, “số lượng có hạn”.'],
      ['Gấp gáp', 'Đồng hồ đếm ngược, “ưu đãi kết thúc hôm nay”, “chỉ còn vài giờ”.'],
      [
        'Lén lút',
        'Sản phẩm tự thêm vào giỏ, tự động gia hạn, phí phát sinh chỉ hiện lúc thanh toán.',
      ],
      [
        'Ép buộc hành động',
        'Tích sẵn tiện ích trả phí hoặc đồng ý nhận quảng cáo, chọn sẵn gói trả phí, bắt tạo tài khoản mới được thanh toán.',
      ],
      ['Đánh lạc hướng', 'Nút từ chối dùng lời chê bai, ví dụ “Không, tôi không muốn tiết kiệm tiền”.'],
      ['Bằng chứng xã hội', '“27 người đang xem”, “1.000 người đã mua”.'],
      ['Cản trở', 'Chỉ cho hủy đăng ký qua điện thoại, không có hủy trực tuyến.'],
    ],
    limitTitle: 'Giới hạn cần biết',
    limit:
      'Kết quả là tín hiệu nghi ngờ theo quy tắc, không phải kết luận chắc chắn. Hệ thống có thể báo nhầm — ví dụ kho thật sự chỉ còn 4 sản phẩm — hoặc bỏ sót khi trang diễn đạt khác với các mẫu đã biết. Hãy xem bằng chứng của từng phát hiện rồi xác nhận, bác bỏ hoặc báo sai.',
  },
  en: {
    title: 'How dark patterns are determined',
    howTitle: 'How the scan works',
    how: [
      'The scan reads the HTML of the page as displayed — both its text and its structure (pre-checked boxes, pre-selected options). Hidden elements are not scanned.',
      'The screenshot is only stored as evidence for reference; the system does not analyse the image.',
      'The page is checked against 15 rules across the 7 dark-pattern types below. Each finding records the matched wording, its location on the page, why it was flagged, and a confidence score.',
    ],
    typesTitle: 'The 7 types checked, with example flagging conditions',
    types: [
      ['Scarcity', '“Only 1–10 left”, “selling fast”, “limited stock”.'],
      ['Urgency', 'Countdown timers, “offer ends today”, “only a few hours left”.'],
      [
        'Sneaking',
        'Items added to the cart without clear notice, auto-renewal, fees that only appear at checkout.',
      ],
      [
        'Forced action',
        'Pre-checked paid add-ons or marketing consent, pre-selected paid options, an account required before checkout.',
      ],
      ['Misdirection', 'Decline buttons that shame the user, e.g. “No, I don’t want to save money”.'],
      ['Social proof', '“27 people are viewing this”, “1,000 people bought this”.'],
      ['Obstruction', 'Cancellation only by phone, with no online cancellation.'],
    ],
    limitTitle: 'Limits to know',
    limit:
      'Results are rule-based suspicion signals, not certain conclusions. The system can flag something harmless — for example stock that really is down to 4 items — or miss a pattern worded differently from the known examples. Review the evidence for each finding, then confirm, dismiss, or report it as a false positive.',
  },
}

export function DarkPatternMethod() {
  const { lang } = useLang()
  const s = STRINGS[lang]
  return (
    <Card className="mb-6">
      <CardHeader>
        <CardTitle>{s.title}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4 text-sm">
        <div className="space-y-1.5">
          <h3 className="font-medium">{s.howTitle}</h3>
          <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
            {s.how.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
        <div className="space-y-1.5">
          <h3 className="font-medium">{s.typesTitle}</h3>
          <ul className="grid gap-x-6 gap-y-1 pl-5 text-muted-foreground md:grid-cols-2">
            {s.types.map(([name, example]) => (
              <li key={name} className="list-disc">
                <span className="font-medium text-foreground">{name}:</span> {example}
              </li>
            ))}
          </ul>
        </div>
        <div className="space-y-1.5">
          <h3 className="font-medium">{s.limitTitle}</h3>
          <p className="text-muted-foreground">{s.limit}</p>
        </div>
      </CardContent>
    </Card>
  )
}
