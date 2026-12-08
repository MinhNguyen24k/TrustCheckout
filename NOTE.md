# Batch #26.5 — Extension mặc định trỏ về bản deploy

## Yêu cầu (Alan, 2026-12-08 06:39)

Khi tải extension về, hai ô URL mặc định đang là localhost
(`http://localhost:8000` / `http://localhost:5173`). Alan muốn
mặc định trỏ về bản deploy mới.

## Thay đổi trong batch này

- `BrowserExtension/popup.js` — mặc định mới:
  - API base URL: `https://trustcheckout-api.onrender.com`
  - App URL: `https://trust-checkout.vercel.app`
- `BrowserExtension/README.md` — hướng dẫn dùng cập nhật theo:
  mặc định là bản demo deploy, localhost chỉ còn là trường hợp
  chạy dev local.

## Lưu ý quan trọng

- Thay đổi này chỉ áp dụng cho **lượt cài mới** (hoặc sau khi xóa
  storage của extension). Trên máy Alan, hai ô này đã được lưu
  vào storage của extension từ lần dùng trước, nên sau khi reload
  extension ở `chrome://extensions` nó **vẫn hiện localhost**.
  Chỉ cần sửa hai ô một lần này (như đã hướng dẫn) là từ sau nó
  nhớ giá trị mới. Muốn thấy mặc định mới ngay thì gỡ extension
  ra rồi Load unpacked lại.
- Sau khi cập nhật file extension, nhớ reload extension ở
  `chrome://extensions` (nút mũi tên tròn trên thẻ TrustCheckout)
  — Chrome không tự nhận file thay đổi.

## Kiểm chứng (chạy local, 2026-12-08)

- `node --check popup.js`: syntax OK.
- Không có test tự động cho extension (code JS thuần, không có
  test runner) — cần Alan kiểm tra bằng tay sau khi reload.

## Alan cần làm

1. **Giải nén batch #26.5 này đè lên `trustcheckout-git2` cùng
   với batch #26.4** (nếu chưa push 26.4), commit + push một lần.
   Zip này không chứa `.env`.
2. Reload extension ở `chrome://extensions`.
3. Sửa hai ô URL một lần cuối này thành URL deploy (nếu nó vẫn
   hiện localhost do giá trị cũ đã lưu), rồi đăng nhập bằng
   `enteinmark@gmail.com`.
