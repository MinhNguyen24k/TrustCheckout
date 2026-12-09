import type { Lang } from './i18n'

/**
 * Landing + auth-panel copy ported from the template at
 * docs/landing-template-source/index.html (its Vietnamese HTML text and
 * its EN i18n dictionary). Two deliberate rewrites vs the template:
 * every payment mention is SePay-only (the template named VNPay / MoMo /
 * ZaloPay, all removed 2026-12-03), and the template's scan-count price
 * slider is dropped — real plans have fixed prices from the API, no
 * usage-based pricing exists. The template's yearly −17% toggle was
 * invented pricing, so it was NOT ported; the real Tháng/Năm toggle
 * (2026-12-04) shows the stored monthly and yearly prices from the
 * API — yearly is 10 monthly payments (2 months free).
 */

export interface LandingCopy {
  navFeatures: string
  navHow: string
  navPricing: string
  navFaq: string
  navSignin: string
  navCta: string
  navEnterApp: string
  heroH1a: string
  heroH1em: string
  heroSub: string
  heroBtn: string
  heroPlaceholder: string
  heroInvalidDomain: string
  heroPoints: string[]
  proofB: string
  proofT: string
  demoTitle: string
  demoLive: string
  demoDays: string
  sevHigh: string
  sevMed: string
  sevLow: string
  funnelSteps: string[]
  funnelTopDrop: string
  riskComponents: string[]
  demoCategories: string[]
  demoConfirmed: { rule: string; text: string; sev: 'high' | 'med' }[]
  demoTopRec: string
  demoStats: {
    pages: string
    findings: string
    confirmed: string
    status: string
    completed: string
    fitness: string
    conforming: string
    variants: string
    slowest: string
    conversion: string
    recommendations: string
    open: string
  }
  sec1H: string
  sec1P: string
  showcase: { tab: string; h: string; lead: string; feats: { h: string; p: string }[] }[]
  howH: string
  howP: string
  steps: { h: string; p: string }[]
  priceH: string
  priceP: string
  priceLoadError: string
  priceLoadErrorDetail: string
  perMonth: string
  perYear: string
  monthly: string
  yearly: string
  saveTwoMonths: string
  trialNote: string
  bestValue: string
  sample: string
  unlimited: string
  orgOne: string
  orgsUnit: string
  browserScanPerMonth: string
  browserScansPerMonth: string
  priceCta: string
  priceCtaApp: string
  whyH: string
  whyP1: string
  whyP2: string
  whyLink: string
  whyItems: { h: string; p: string }[]
  faqH: string
  faq: { q: string; a: string }[]
  ctaH: string
  ctaP: string
  ctaTrial: string
  footDesc: string
  footProd: string
  footRes: string
  footTax: string
  footMade: string
  authOr: string
  authPwHint: string
  signupPanelH: string
  signupPanelFeats: string[]
  signupPanelQuote: string
  signupPanelQuoteBy: string
  signinPanelH: string
  signinPanelSub: string
  signinPanelQuote: string
  signinPanelQuoteBy: string
  signupH: string
  signupSub: string
  signinH: string
  signinSub: string
}

export const landingCopy: Record<Lang, LandingCopy> = {
  vi: {
    navFeatures: 'Tính năng',
    navHow: 'Cách hoạt động',
    navPricing: 'Bảng giá',
    navFaq: 'FAQ',
    navSignin: 'Đăng nhập',
    navCta: 'Bắt đầu miễn phí',
    navEnterApp: 'Vào app',
    heroH1a: 'Biến checkout thành ',
    heroH1em: 'niềm tin',
    heroSub:
      'TrustCheckout là nền tảng kiểm tra độ tin cậy cho thương mại điện tử: quét website, phát hiện dark pattern, phân tích hành trình mua hàng và chấm điểm rủi ro — kèm bằng chứng screenshot và khuyến nghị sửa cụ thể, không cần cài code.',
    heroBtn: 'Quét website của tôi',
    heroPlaceholder: 'yourstore.com',
    heroInvalidDomain: 'Vui lòng nhập domain hợp lệ, ví dụ yourstore.com',
    heroPoints: [
      'Quét website bất kỳ',
      'Bằng chứng screenshot',
      'Không cần cài code',
      'Báo cáo VI / EN',
    ],
    proofB: '15 mẫu dark pattern · 7 nhóm rủi ro',
    proofT: '— phân loại theo taxonomy cố định, điểm số chỉ tính từ finding đã xác nhận',
    demoTitle: 'TrustCheckout',
    demoLive: 'Audit gần nhất: hoàn tất',
    demoDays: '7 ngày qua',
    sevHigh: 'Cao',
    sevMed: 'Trung bình',
    sevLow: 'Thấp',
    funnelSteps: ['Xem sản phẩm', 'Thêm vào giỏ hàng', 'Bắt đầu thanh toán', 'Khởi tạo thanh toán', 'Hoàn tất đơn hàng'],
    funnelTopDrop: 'Điểm rơi lớn nhất: Thêm vào giỏ hàng',
    riskComponents: ['Nghiêm trọng', 'Hiển thị', 'Mất kiểm soát', 'Bằng chứng'],
    demoCategories: ['Khan hiếm', 'Lén lút', 'Chi phí ẩn', 'Chọn trước'],
    demoConfirmed: [
      { rule: 'SC-01', text: 'Chỉ còn 2 sản phẩm trong kho', sev: 'med' },
      { rule: 'PR-01', text: 'Add-on trả phí được tick sẵn', sev: 'high' },
    ],
    demoTopRec: 'Add-on trả phí được tick sẵn',
    demoStats: {
      pages: 'Trang đã quét',
      findings: 'Findings',
      confirmed: 'Đã xác nhận',
      status: 'Trạng thái',
      completed: 'Hoàn tất',
      fitness: 'Độ phù hợp',
      conforming: 'Đúng chuẩn',
      variants: 'Biến thể',
      slowest: 'Chờ lâu nhất',
      conversion: 'Tỉ lệ chuyển đổi',
      recommendations: 'Khuyến nghị',
      open: 'Đang mở',
    },
    sec1H: 'Hiểu rõ website. Hiểu rõ điểm rơi niềm tin.',
    sec1P:
      'Một lần quét cho bạn bức tranh đầy đủ: lỗi kỹ thuật, mẫu thao túng và hành trình mua hàng — tất cả gắn với bằng chứng thật trên website được quét.',
    showcase: [
      {
        tab: 'Kiểm toán website',
        h: 'Website Audit',
        lead:
          'Crawl same-origin bằng trình duyệt thật trên bất kỳ website công khai nào bạn đăng ký — của bạn hay của đối thủ. Mọi kết luận đều có screenshot và HTML snapshot làm bằng chứng.',
        feats: [
          {
            h: 'Quét website bất kỳ',
            p: 'Quét website của bạn hay của đối thủ — không cần xác minh quyền sở hữu. Bạn xác nhận phạm vi trước khi chạy. Chặn SSRF, tôn trọng robots.txt.',
          },
          {
            h: 'Kiểm tra khách quan',
            p: 'Thiếu title/meta, lỗi HTTP, link hỏng, trang checkout không truy cập được — đo được, kiểm chứng được.',
          },
          {
            h: 'Bằng chứng trực quan',
            p: 'Mỗi finding gắn screenshot và snapshot tại thời điểm quét, để đội của bạn đối chiếu và sửa ngay.',
          },
          {
            h: 'Lịch sử bất biến',
            p: 'Audit đã kết thúc không bị sửa. So sánh điểm tin cậy giữa các lần quét để thấy tiến triển thật.',
          },
        ],
      },
      {
        tab: 'Dark Pattern',
        h: 'Phát hiện Dark Pattern',
        lead:
          '15 quy tắc theo 7 nhóm — lén lút, gấp gáp, khan hiếm, đánh lạc hướng, bằng chứng xã hội, ép buộc hành động, cản trở — chạy trên HTML thật của trang. Mỗi finding ghi rõ quy tắc nào, đoạn text nào, và đã được con người xác nhận hay chưa.',
        feats: [
          {
            h: '15 quy tắc · 7 nhóm',
            p: 'Ép buộc, gây nhầm lẫn, che giấu thông tin và tạo áp lực — taxonomy cố định, không tự chế tiêu chí.',
          },
          {
            h: 'Bằng chứng từng finding',
            p: 'Mỗi finding ghi rõ quy tắc, đoạn text và thẻ HTML đã khớp — không kết luận chung chung.',
          },
          {
            h: 'Con người xác nhận',
            p: 'Máy chỉ gợi ý, người mới quyết định: finding ở trạng thái chờ xem, đã xác nhận hoặc đã bác bỏ.',
          },
          {
            h: 'Quét trang đang mở',
            p: 'Mở trang bất kỳ rồi quét ngay từ trình duyệt — qua extension hoặc dán HTML — không cần chạy audit đầy đủ.',
          },
        ],
      },
      {
        tab: 'Hành trình khách hàng',
        h: 'Hành trình khách hàng',
        lead:
          'Nhập file CSV sự kiện rồi xem khách đi từ xem sản phẩm tới hoàn tất đơn hàng như thế nào — bước nào rơi nhiều nhất, chờ lâu nhất ở đâu.',
        feats: [
          {
            h: 'Funnel 5 bước',
            p: 'Xem sản phẩm → Thêm vào giỏ → Bắt đầu thanh toán → Khởi tạo thanh toán → Hoàn tất đơn hàng, kèm tỉ lệ từng bước.',
          },
          {
            h: 'Điểm rơi lớn nhất',
            p: 'Bước nào mất nhiều phiên nhất được chỉ rõ, để bạn sửa đúng chỗ.',
          },
          {
            h: 'Thời gian trung vị',
            p: 'Thời gian chờ giữa các bước tính bằng trung vị — vài phiên lạ không làm lệch số.',
          },
          {
            h: 'Bảng phiên chi tiết',
            p: 'Từng phiên với đầy đủ bước và thời gian, tra được phiên nào đi lệch quy trình.',
          },
        ],
      },
      {
        tab: 'Process Mining',
        h: 'Process Mining',
        lead:
          'Khai phá quy trình thật từ log sự kiện bằng PM4Py: sơ đồ luồng, các biến thể, độ phù hợp với quy trình chuẩn và điểm nghẽn.',
        feats: [
          {
            h: 'Sơ đồ luồng DFG',
            p: 'Nhìn thấy đường đi chính và các đường lệch — ai bỏ qua bước nào, ai quay lại bước cũ.',
          },
          {
            h: 'Biến thể hành trình',
            p: 'Mỗi cách đi khác nhau là một biến thể, kèm số phiên đi theo cách đó.',
          },
          {
            h: 'Độ phù hợp với chuẩn',
            p: 'Token replay so từng phiên với quy trình chuẩn — phiên nào lệch, lệch ở bước nào đều thấy rõ.',
          },
          {
            h: 'Điểm nghẽn chậm nhất',
            p: 'Chuyển đổi nào chờ lâu nhất (trung vị) được xếp hạng, để biết nên tối ưu bước nào trước.',
          },
        ],
      },
      {
        tab: 'Đánh giá rủi ro',
        h: 'Đánh giá rủi ro (TRS)',
        lead:
          'Tổng hợp finding, hành trình và process mining thành một điểm Trust Risk Score — công thức công khai, trọng số chuẩn hóa lại khi thiếu dữ liệu.',
        feats: [
          {
            h: 'Công thức TRS-1.1',
            p: 'TRS = 0.30·Mức nghiêm trọng + 0.25·Hiển thị + 0.25·Mất kiểm soát + 0.20·Bằng chứng.',
          },
          {
            h: '4 thành phần rõ ràng',
            p: 'Mỗi thành phần đều tính từ dữ liệu thật: finding, trang có finding, tỉ lệ rơi và độ phù hợp.',
          },
          {
            h: 'Mức rủi ro 4 bậc',
            p: 'Thấp / Trung bình / Cao / Nghiêm trọng — ngưỡng cố định, không tự chế.',
          },
          {
            h: 'Thiếu dữ liệu thì nói thiếu',
            p: 'Chưa đủ dữ liệu thì điểm là null kèm giải thích, không bao giờ bịa ra số 0.',
          },
        ],
      },
      {
        tab: 'Khuyến nghị',
        h: 'Khuyến nghị (BPS)',
        lead:
          'Từ điểm rơi và điểm nghẽn, hệ thống xếp hạng việc nên sửa trước bằng điểm BPS — kèm hành động cụ thể và vòng đời phê duyệt.',
        feats: [
          {
            h: 'Công thức BPS-1.0',
            p: 'BPS = 0.40·Mức độ + 0.30·Rủi ro + 0.20·Tần suất + 0.10·Khả thi — sắp xếp theo điểm giảm dần.',
          },
          {
            h: 'Hành động cụ thể',
            p: 'Mỗi khuyến nghị nói rõ sửa cái gì, kỳ vọng ra sao — không phải lời khuyên chung chung.',
          },
          {
            h: 'Vòng đời phê duyệt',
            p: 'Nháp → Chờ duyệt → Đã duyệt → Đang làm → Hoàn tất, có lịch sử đầy đủ.',
          },
          {
            h: 'Song ngữ',
            p: 'Tiêu đề và mô tả có bản tiếng Việt khi bạn chọn VI, tiếng Anh vẫn là bản gốc lưu trong hệ thống.',
          },
        ],
      },
    ],
    howH: 'Bắt đầu trong 3 bước',
    howP: 'Không cài code, không đụng vào storefront. Bạn giữ toàn quyền kiểm soát phạm vi quét.',
    steps: [
      {
        h: 'Thêm website',
        p: 'Thêm domain của bạn hay của đối thủ. Xác minh quyền sở hữu là tùy chọn — chỉ để chứng minh bạn là chủ website.',
      },
      {
        h: 'Xác nhận phạm vi quét',
        p: 'Human-in-the-loop: bạn duyệt danh sách trang và giới hạn crawl trước khi hệ thống chạy bằng trình duyệt thật.',
      },
      {
        h: 'Nhận điểm & khuyến nghị',
        p: 'Xem TRS/BPS, finding kèm bằng chứng, mức rủi ro và danh sách việc cần sửa — xuất báo cáo để chia sẻ với đội.',
      },
    ],
    priceH: 'Bảng giá',
    priceP:
      'Dùng thử 14 ngày miễn phí. Thanh toán bằng chuyển khoản ngân hàng qua SePay — gói chỉ kích hoạt sau khi webhook xác nhận giao dịch thành công.',
    priceLoadError:
      'Không tải được bảng giá lúc này — giá lấy trực tiếp từ hệ thống, không ghi cứng trên trang này. Vui lòng thử lại sau.',
    priceLoadErrorDetail: 'Không tải được giá lúc này',
    perMonth: '/tháng',
    perYear: '/năm',
    monthly: 'Tháng',
    yearly: 'Năm',
    saveTwoMonths: 'Tiết kiệm 2 tháng — trả 10 tháng, dùng 12 tháng',
    trialNote: '14 ngày dùng thử · hủy bất cứ lúc nào',
    bestValue: 'Đáng giá nhất',
    sample: 'Sample',
    unlimited: 'Không giới hạn',
    orgOne: 'tổ chức',
    orgsUnit: 'tổ chức',
    browserScanPerMonth: 'lượt quét trình duyệt / tháng',
    browserScansPerMonth: 'lượt quét trình duyệt / tháng',
    priceCta: 'Dùng thử miễn phí',
    priceCtaApp: 'Mở trang thanh toán',
    whyH: 'Vì sao shop chuyển từ audit thủ công sang TrustCheckout',
    whyP1:
      'Kiểm tra thủ công tốn hàng giờ chụp màn hình, dễ sót trang, và không ai trả lời được câu hỏi: “mẫu này có thật sự làm mất niềm tin không, và mất bao nhiêu?”',
    whyP2:
      'TrustCheckout quét bằng trình duyệt thật, chấm điểm theo taxonomy cố định và chỉ tính finding đã xác nhận — để mỗi lần sửa đều đo lại được kết quả.',
    whyLink: 'Xem câu hỏi thường gặp ›',
    whyItems: [
      {
        h: 'Bằng chứng, không cảm tính',
        p: 'Mỗi kết luận gắn screenshot và HTML snapshot tại thời điểm quét. Tranh luận kết thúc khi mọi người nhìn vào cùng một bằng chứng.',
      },
      {
        h: 'Quét cả website đối thủ',
        p: 'Quét website của bạn hay của đối thủ sau khi bạn xác nhận phạm vi. Chặn SSRF, tôn trọng robots.txt. Lưu ý: website đích có thể chặn bot theo điều khoản của họ.',
      },
      {
        h: 'Điểm số truy vết được',
        p: 'TRS/BPS công khai cách tính: chỉ từ finding đã xác nhận theo 7 nhóm / 15 mẫu. Không “điểm AI” mơ hồ, không số liệu tự chế.',
      },
      {
        h: 'Nhẹ cho đội vận hành',
        p: 'Không cài script, không làm chậm storefront, không cần dev. Chủ shop tự chạy audit đầu tiên trong vài phút.',
      },
    ],
    faqH: 'Câu hỏi thường gặp',
    faq: [
      {
        q: 'Tôi nên chọn gói nào?',
        a: 'Bắt đầu với Starter nếu bạn có 1–3 store và cần audit + phát hiện dark pattern định kỳ. Chọn Growth khi cần phân tích hành trình khách, process mining và khuyến nghị ưu tiên cho đội lớn hơn. Enterprise dành cho chuỗi nhiều store hoặc yêu cầu tích hợp riêng.',
      },
      {
        q: 'TrustCheckout quét website như thế nào? Có an toàn không?',
        a: 'Hệ thống quét bất kỳ website công khai nào bạn đăng ký — của bạn hay của đối thủ — sau khi bạn xác nhận phạm vi. Crawler chạy bằng trình duyệt thật, chỉ đi trong cùng domain, tôn trọng robots.txt và có cơ chế chặn SSRF. Audit không gửi đơn hàng hay thanh toán thật. Lưu ý: crawl website của người khác có thể vi phạm điều khoản sử dụng của website đó, và website đích có thể chặn bot; hệ thống chưa có giới hạn tốc độ crawl.',
      },
      {
        q: 'Dark pattern được phát hiện theo tiêu chí nào?',
        a: 'Theo taxonomy cố định gồm 7 nhóm và 15 mẫu (ví dụ: urgency giả, phí ẩn, pre-checked add-on, khó hủy). Finding phải được xác nhận kèm bằng chứng mới được tính vào điểm số.',
      },
      {
        q: 'TRS và BPS là gì?',
        a: 'TRS (Trust Score) đo mức tin cậy tổng thể, BPS (Behavior Pressure Score) đo mức áp lực hành vi mà website tạo lên người mua. Cả hai là mô hình học thuật đề xuất của TrustCheckout, tính minh bạch chỉ từ các finding đã xác nhận.',
      },
      {
        q: 'Tôi có cần cài code vào website không?',
        a: 'Không. Audit hoạt động từ bên ngoài như một khách hàng thật. Bạn chỉ cần thêm domain là bắt đầu quét được ngay; xác minh quyền sở hữu là tùy chọn.',
      },
      {
        q: 'Thanh toán và gia hạn ra sao?',
        a: 'Thanh toán bằng chuyển khoản ngân hàng qua SePay: bạn chuyển khoản đúng số tiền và nội dung chứa mã thanh toán, SePay báo về hệ thống qua webhook, gói được kích hoạt sau khi webhook xác nhận giao dịch. Gói có 2 kỳ: tháng (1 tháng) và năm (12 tháng, giá bằng 10 tháng — tặng 2 tháng). Mua lại cùng gói, cùng kỳ là gia hạn theo kỳ đó; đổi gói hoặc đổi kỳ cần xác nhận và gói cũ sẽ bị thay thế.',
      },
      {
        q: 'Điều gì xảy ra khi tôi vượt giới hạn lượt quét trình duyệt?',
        a: 'Báo cáo và lịch sử audit của bạn vẫn xem được bình thường, và audit không bị giới hạn theo gói. Bạn chỉ cần nâng gói để quét trình duyệt thêm trong tháng.',
      },
    ],
    ctaH: 'Kiểm tra độ tin cậy store của bạn ngay hôm nay',
    ctaP: 'Chạy audit đầu tiên miễn phí — xem điểm tin cậy, dark pattern và danh sách việc cần sửa, kèm bằng chứng.',
    ctaTrial: 'Dùng thử 14 ngày miễn phí',
    footDesc:
      'Nền tảng kiểm tra độ tin cậy & tối ưu checkout cho thương mại điện tử: website audit, phát hiện dark pattern, phân tích hành trình và khuyến nghị.',
    footProd: 'Sản phẩm',
    footRes: 'Tài nguyên',
    footTax: 'Taxonomy 15 mẫu',
    footMade: 'Xây dựng cho thương mại điện tử Việt Nam · VI / EN',
    authOr: 'Hoặc tiếp tục với email',
    authPwHint: 'Dài hơn 8 ký tự',
    signupPanelH: 'Hiểu rõ độ tin cậy của website trong vài phút',
    signupPanelFeats: [
      'Website Audit — Quét bằng trình duyệt thật, cùng domain, tôn trọng robots.txt.',
      'Dark Pattern Detection — Phát hiện 15 mẫu thao túng theo taxonomy cố định 7 nhóm.',
      'Bằng chứng screenshot — Mỗi finding gắn screenshot và HTML snapshot tại thời điểm quét.',
      'Không cần cài code — Chỉ cần thêm domain là bắt đầu quét được ngay.',
    ],
    signupPanelQuote: '“Không finding nào được tính vào điểm số nếu thiếu bằng chứng.”',
    signupPanelQuoteBy:
      'Nguyên tắc số 1 của TrustCheckout — điểm số chỉ tính từ finding đã xác nhận',
    signinPanelH: 'Dashboard kiểm tra độ tin cậy đang chờ bạn',
    signinPanelSub:
      'Đăng nhập để xem điểm tin cậy mới nhất, finding vừa phát hiện và danh sách khuyến nghị ưu tiên cho store của bạn.',
    signinPanelQuote:
      '“Điểm số chỉ tính từ finding đã xác nhận — minh bạch từ cách tính đến bằng chứng.”',
    signinPanelQuoteBy: 'Nguyên tắc chấm điểm của TrustCheckout — TRS / BPS truy vết được',
    signupH: 'Bắt đầu 14 ngày dùng thử miễn phí',
    signupSub: 'Dùng thử mọi tính năng miễn phí. Hủy bất cứ lúc nào trước khi hết hạn dùng thử.',
    signinH: 'Đăng nhập vào tài khoản của bạn',
    signinSub: 'Chào mừng quay lại! Vui lòng nhập thông tin của bạn.',
  },
  en: {
    navFeatures: 'Features',
    navHow: 'How it works',
    navPricing: 'Pricing',
    navFaq: 'FAQ',
    navSignin: 'Sign in',
    navCta: 'Start for free',
    navEnterApp: 'Open app',
    heroH1a: 'Turn checkout into ',
    heroH1em: 'trust',
    heroSub:
      'TrustCheckout is the trust-intelligence platform for e-commerce: audit your website, detect dark patterns, analyse the buying journey and score risk — with screenshot evidence and concrete fixes, no code to install.',
    heroBtn: 'Audit my website',
    heroPlaceholder: 'yourstore.com',
    heroInvalidDomain: 'Please enter a valid domain, e.g. yourstore.com',
    heroPoints: [
      'Scan any website',
      'Screenshot evidence',
      'No code to install',
      'Reports in VI / EN',
    ],
    proofB: '15 dark patterns · 7 risk groups',
    proofT: '— a fixed taxonomy; scores count confirmed findings only',
    demoTitle: 'TrustCheckout',
    demoLive: 'Latest audit: completed',
    demoDays: 'Last 7 days',
    sevHigh: 'High',
    sevMed: 'Medium',
    sevLow: 'Low',
    funnelSteps: ['Product Viewed', 'Added to Cart', 'Checkout Started', 'Payment Initiated', 'Order Completed'],
    funnelTopDrop: 'Top abandonment: Added to Cart',
    riskComponents: ['Severity', 'Visibility', 'User control', 'Evidence'],
    demoCategories: ['Scarcity', 'Sneaking', 'Hidden costs', 'Preselection'],
    demoConfirmed: [
      { rule: 'SC-01', text: 'Only 2 left in stock', sev: 'med' },
      { rule: 'PR-01', text: 'A paid add-on is pre-checked', sev: 'high' },
    ],
    demoTopRec: 'A paid add-on is pre-checked',
    demoStats: {
      pages: 'Pages scanned',
      findings: 'Findings',
      confirmed: 'Confirmed',
      status: 'Status',
      completed: 'Completed',
      fitness: 'Fitness',
      conforming: 'Conforming',
      variants: 'Variants',
      slowest: 'Slowest wait',
      conversion: 'Conversion',
      recommendations: 'Recommendations',
      open: 'Open',
    },
    sec1H: 'Know your website. Know where trust breaks.',
    sec1P:
      'One scan gives you the full picture: technical errors, manipulative patterns and the buying journey — all tied to real evidence from the scanned website.',
    showcase: [
      {
        tab: 'Website Audit',
        h: 'Website Audit',
        lead:
          'Same-origin crawling with a real browser on any public website you register — your own or a competitor’s. Every conclusion ships with a screenshot and an HTML snapshot as evidence.',
        feats: [
          {
            h: 'Scan any website',
            p: 'Scan your own site or a competitor’s — no ownership verification needed. You confirm the scope before each run. SSRF-guarded, robots.txt respected.',
          },
          {
            h: 'Objective checks',
            p: 'Missing title/meta, HTTP errors, broken links, unreachable checkout pages — measurable and verifiable.',
          },
          {
            h: 'Visual evidence',
            p: 'Every finding carries a screenshot and snapshot from scan time, so your team can verify and fix immediately.',
          },
          {
            h: 'Immutable history',
            p: 'Finished audits cannot be edited. Compare trust scores across scans to see real progress.',
          },
        ],
      },
      {
        tab: 'Dark Pattern',
        h: 'Dark Pattern Detection',
        lead:
          '15 rules in 7 groups — sneaking, urgency, scarcity, misdirection, social proof, forced action, obstruction — run over the page’s real HTML. Every finding cites the rule, the matched text, and whether a human has confirmed it.',
        feats: [
          {
            h: '15 rules · 7 groups',
            p: 'Forcing, misleading, hiding information and pressure — a fixed taxonomy, no invented criteria.',
          },
          {
            h: 'Evidence per finding',
            p: 'Each finding cites the rule, the matched text and the HTML element — no vague verdicts.',
          },
          {
            h: 'Confirmed by a human',
            p: 'The detector only suggests; a person decides: findings are unreviewed, confirmed or rejected.',
          },
          {
            h: 'Scan the open page',
            p: 'Open any page and scan it right from the browser — via the extension or pasted HTML — without running a full audit.',
          },
        ],
      },
      {
        tab: 'Customer Journey',
        h: 'Customer Journey',
        lead:
          'Import a CSV event log and see how customers travel from product view to order completed — where they drop off most, and where they wait longest.',
        feats: [
          {
            h: '5-step funnel',
            p: 'Product Viewed → Added to Cart → Checkout Started → Payment Initiated → Order Completed, with the rate at each step.',
          },
          {
            h: 'Biggest drop-off',
            p: 'The step losing the most sessions is called out, so you fix the right place.',
          },
          {
            h: 'Median step times',
            p: 'Waits between steps are medians — a few odd sessions can’t skew them.',
          },
          {
            h: 'Session-by-session table',
            p: 'Every session with its steps and timings, so you can trace which ones went off-process.',
          },
        ],
      },
      {
        tab: 'Process Mining',
        h: 'Process Mining',
        lead:
          'Mine the real process from event logs with PM4Py: flow diagram, variants, conformance against the standard process, and bottlenecks.',
        feats: [
          {
            h: 'DFG flow diagram',
            p: 'See the main path and the deviations — who skipped a step, who went back.',
          },
          {
            h: 'Journey variants',
            p: 'Each different way through is a variant, with how many sessions took it.',
          },
          {
            h: 'Conformance vs the standard',
            p: 'Token replay checks every session against the standard process — which ones deviate, and at which step.',
          },
          {
            h: 'Slowest transition ranked',
            p: 'Transitions ranked by median wait, so you know which step to optimise first.',
          },
        ],
      },
      {
        tab: 'Risk Assessment',
        h: 'Risk Assessment (TRS)',
        lead:
          'Findings, journey and process mining roll up into one Trust Risk Score — a public formula, with weights renormalised when data is missing.',
        feats: [
          {
            h: 'TRS-1.1 formula',
            p: 'TRS = 0.30·Severity + 0.25·Visibility + 0.25·User control + 0.20·Evidence confidence.',
          },
          {
            h: '4 transparent components',
            p: 'Every component is computed from real data: findings, pages with findings, drop-off and fitness.',
          },
          {
            h: '4 fixed bands',
            p: 'Low / Medium / High / Critical — fixed thresholds, no invented cut-offs.',
          },
          {
            h: 'Missing data stays missing',
            p: 'Without enough data the score is null with an explanation — never a made-up zero.',
          },
        ],
      },
      {
        tab: 'Recommendations',
        h: 'Recommendations (BPS)',
        lead:
          'From drop-offs and bottlenecks, the system ranks what to fix first with a BPS score — each with a concrete action and an approval lifecycle.',
        feats: [
          {
            h: 'BPS-1.0 formula',
            p: 'BPS = 0.40·Impact + 0.30·Risk + 0.20·Frequency + 0.10·Feasibility — sorted by score, highest first.',
          },
          {
            h: 'Concrete actions',
            p: 'Each recommendation states what to change and what to expect — not generic advice.',
          },
          {
            h: 'Approval lifecycle',
            p: 'Draft → Pending review → Approved → In progress → Completed, with full history.',
          },
          {
            h: 'Bilingual',
            p: 'Titles and descriptions have a Vietnamese version when you pick VI; English stays the stored original.',
          },
        ],
      },
    ],
    howH: 'Get started in 3 steps',
    howP: 'No code, no changes to your storefront. You stay in control of the scan scope.',
    steps: [
      {
        h: 'Add a website',
        p: 'Add your own domain or a competitor’s. Ownership verification is optional — only to prove you own the site.',
      },
      {
        h: 'Confirm the scan scope',
        p: 'Human-in-the-loop: you approve the page list and crawl limits before the real-browser scan runs.',
      },
      {
        h: 'Get scores & recommendations',
        p: 'See TRS/BPS, evidence-backed findings, risk levels and a fix list — export the report to share with your team.',
      },
    ],
    priceH: 'Pricing',
    priceP:
      'Try free for 14 days. Pay by bank transfer via SePay — plans activate only after the payment webhook confirms the transaction.',
    priceLoadError:
      'Pricing could not be loaded right now — prices come straight from the system, never hardcoded on this page. Please try again later.',
    priceLoadErrorDetail: 'Prices could not be loaded',
    perMonth: '/month',
    perYear: '/year',
    monthly: 'Monthly',
    yearly: 'Yearly',
    saveTwoMonths: 'Save 2 months — pay for 10, use 12',
    trialNote: '14-day free trial · cancel anytime',
    bestValue: 'Best value',
    sample: 'Sample',
    unlimited: 'Unlimited',
    orgOne: 'organization',
    orgsUnit: 'organizations',
    browserScanPerMonth: 'browser scan / month',
    browserScansPerMonth: 'browser scans / month',
    priceCta: 'Start free trial',
    priceCtaApp: 'Open billing',
    whyH: 'Why stores switch from manual audits to TrustCheckout',
    whyP1:
      'Manual checks burn hours on screenshots, miss pages easily, and nobody can answer: “does this pattern really cost trust — and how much?”',
    whyP2:
      'TrustCheckout scans with a real browser, scores against a fixed taxonomy and counts confirmed findings only — so every fix can be re-measured.',
    whyLink: 'See frequently asked questions ›',
    whyItems: [
      {
        h: 'Evidence, not opinions',
        p: 'Every conclusion carries a screenshot and HTML snapshot from scan time. Arguments end when everyone looks at the same evidence.',
      },
      {
        h: 'Scan competitors too',
        p: 'Scan your own site or a competitor’s once you confirm the scope. SSRF guards and robots.txt respected. Note: a target site may block bots under its own terms.',
      },
      {
        h: 'Traceable scores',
        p: 'TRS/BPS publish how they are computed: confirmed findings only, across 7 groups / 15 patterns. No vague “AI score”, no made-up numbers.',
      },
      {
        h: 'Light for ops teams',
        p: 'No script to install, no storefront slowdown, no developer needed. Store owners run their first audit in minutes.',
      },
    ],
    faqH: 'Frequently asked questions',
    faq: [
      {
        q: 'Which plan should I choose?',
        a: 'Start with Starter if you run 1–3 stores and need periodic audits plus dark-pattern detection. Choose Growth when you need journey analytics, process mining and prioritised recommendations for a bigger team. Enterprise fits multi-store chains or custom integrations.',
      },
      {
        q: 'How does TrustCheckout scan my website? Is it safe?',
        a: 'The system scans any public website you register — your own or a competitor’s — after you confirm the scope. The crawler uses a real browser, stays on the same domain, respects robots.txt and is SSRF-guarded. Audits never place real orders or payments. Note: crawling someone else’s site may breach that site’s terms of use, and the target may block bots; the system has no crawl rate limiting yet.',
      },
      {
        q: 'What criteria are dark patterns detected against?',
        a: 'A fixed taxonomy of 7 groups and 15 patterns (e.g. fake urgency, hidden fees, pre-checked add-ons, hard cancellation). A finding must be confirmed with evidence before it counts toward your scores.',
      },
      {
        q: 'What are TRS and BPS?',
        a: 'TRS (Trust Score) measures overall trustworthiness; BPS (Behavior Pressure Score) measures how much pressure your website puts on buyers. Both are TrustCheckout’s proposed academic model, computed transparently from confirmed findings only.',
      },
      {
        q: 'Do I need to install code on my website?',
        a: 'No. Audits run from the outside like a real customer. Just add a domain and you can start scanning right away; ownership verification is optional.',
      },
      {
        q: 'How do payment and renewal work?',
        a: 'Pay by bank transfer via SePay: transfer the exact amount with the payment code in the transfer content, SePay notifies the system via webhook, and the plan activates once the webhook confirms the transaction. Plans come in two periods: monthly (1 month) and yearly (12 months, priced at 10 months — 2 months free). Re-buying the same plan in the same period renews it for that period; changing plans or periods needs confirmation and replaces the old plan.',
      },
      {
        q: 'What happens if I exceed my browser-scan limit?',
        a: 'Your reports and audit history stay fully readable, and audits have no monthly limit. Simply upgrade your plan to run more browser scans this month.',
      },
    ],
    ctaH: 'Check your store’s trustworthiness today',
    ctaP: 'Run your first audit free — see your trust score, dark patterns and fix list, with evidence.',
    ctaTrial: 'Start a 14-day free trial',
    footDesc:
      'Trust & checkout intelligence for e-commerce: website audits, dark pattern detection, journey analytics and recommendations.',
    footProd: 'Product',
    footRes: 'Resources',
    footTax: '10-pattern taxonomy',
    footMade: 'Built for Vietnamese e-commerce · VI / EN',
    authOr: 'Or continue with email',
    authPwHint: 'Longer than 8 chars',
    signupPanelH: 'Get better trust insights in minutes',
    signupPanelFeats: [
      'Website Audit — Real-browser, same-origin audits that respect robots.txt.',
      'Dark Pattern Detection — Detect 10 manipulative patterns in a fixed 4-group taxonomy.',
      'Screenshot evidence — Every finding carries a screenshot and HTML snapshot from scan time.',
      'No code to install — Just add a domain and your first audit can run.',
    ],
    signupPanelQuote: '“No finding counts toward your score without evidence.”',
    signupPanelQuoteBy:
      'TrustCheckout principle #1 — scores count confirmed findings only',
    signinPanelH: 'Your trust dashboard awaits',
    signinPanelSub:
      'Sign in to see your latest trust score, newest findings and the prioritised fix list for your store.',
    signinPanelQuote:
      '“Scores count confirmed findings only — transparent from the formula to the evidence.”',
    signinPanelQuoteBy: 'TrustCheckout scoring principle — TRS / BPS you can trace',
    signupH: 'Start your free 14 day trial',
    signupSub: 'Try all features free. Cancel anytime before your trial ends.',
    signinH: 'Sign in to your account',
    signinSub: 'Welcome back! Please enter your details.',
  },
}
