# Batch 26.16 — Hero to kiểu OpenReplay + nút Google thường

## Vấn đề Alan báo
1. Form đăng nhập hiện nút Google cá nhân hoá: avatar, “Đăng nhập với
   tên For” và email. Đây là hành vi mặc định của Google khi trình
   duyệt đang đăng nhập Google, tài khoản đã từng cấp quyền cho
   TrustCheckout và nút ở kích thước `large`.
2. Hero sau batch 26.11 bị cắt cứng ở mép trái, mất gradient mờ dần,
   visual vẫn nhỏ như một dải card mỏng, không to như OpenReplay.

## Nguyên nhân hero
Mask SVG của batch 26.11 tô gradient đen → trắng nhưng cả hai màu
đều **đục hoàn toàn** (alpha = 1). CSS mask ảnh đọc kênh alpha, nên
gradient màu bị bỏ qua và chỉ còn đường biên S-curve cắt cứng. Đó là
lý do bản trước có mờ dần còn bản 26.11 thì mất.

## Thay đổi
- `Frontend/src/pages/auth.tsx`
  - Nút Google chính thức đổi từ `size: 'large'` sang
    `size: 'medium'`. Google không hiển thị bản cá nhân hoá ở kích
    thước medium/small, nên nút luôn là nhãn thường “Đăng nhập bằng
    Google” / “Sign in with Google”, không hiện avatar/tên/email.
  - Luồng đăng nhập giữ nguyên: credential → `/api/v1/auth/google`
    → `/app`.
- `Frontend/src/index.css`
  - `.tc-hero-visual` desktop rộng `66vw` (trước 54vw).
  - Bỏ mask SVG; dùng gradient alpha thật:
    trong suốt → 10% → 32% → 68% → đặc ở 30% chiều rộng, nên mép trái
    tan dần vào nền navy như bản 26.9.
  - Thêm `clip-path: ellipse(...)` để mép trái là một cung lớn kiểu
    OpenReplay thay vì đường thẳng đứng.
  - Dải card mờ cả hai mép rõ hơn; hàng thứ hai chạy ngược chiều;
    chu kỳ marquee 30 giây.
  - Xoá CSS `.tc-hero-arc` không còn dùng.
- `Frontend/src/components/LandingShowcase.tsx`
  - Hero thành một panel sản phẩm lớn màu sáng, cao tối thiểu 580px
    trên desktop, bo góc trái, đổ bóng lớn.
  - Hai hàng card demo chạy ngược chiều nhau thay vì một dải mỏng;
    card desktop rộng 440px (trước 360px), gồm đủ 6 visual kể cả
    Khuyến nghị.
  - Thanh tiêu đề được đệm qua vùng mờ dần nên không bị cắt chữ;
    chữ chuyển sang màu navy trên panel sáng.
  - Card demo padding/chữ to hơn một chút.
- `Frontend/src/pages/landing.tsx`
  - Cột visual được kéo trái `11vw`, nằm dưới cột chữ; panel tràn tới
    mép phải màn hình như OpenReplay.

## File không còn dùng
`Frontend/public/hero-mask.svg` không còn được tham chiếu nữa. Khi
commit, xoá luôn cho sạch:

```powershell
git rm Frontend/public/hero-mask.svg
```

Nếu quên xoá cũng không ảnh hưởng giao diện, chỉ còn một file thừa.

## Kiểm chứng
- Frontend `tsc -b`: pass.
- Frontend `npm run build`: pass.
- `oxlint` trên `auth.tsx`, `landing.tsx`, `LandingShowcase.tsx`:
  0 lỗi; còn 1 cảnh báo có sẵn ở `ResetPasswordPage`
  (`set-state-in-effect`), không liên quan.
- Chưa kiểm chứng trực tiếp bằng trình duyệt trên máy Muse (không có
  Chromium khả dụng trong VM); Alan kiểm tra sau khi Vercel deploy ở
  chiều rộng desktop, cả sáng/tối và trang đăng nhập.

## Cách đẩy
1. Giải nén đè lên `C:\D_Disk\Thuongmaidientu\deploy\trustcheckout-git2`.
2. Chạy `git rm Frontend/public/hero-mask.svg`.
3. `git add -A`, `git commit -m "Big hero panel and plain Google button"`,
   `git push`.
4. Vercel tự deploy. Xong mở trang chủ xem panel hero và trang đăng
   nhập xem nút Google đã về nhãn thường chưa.
