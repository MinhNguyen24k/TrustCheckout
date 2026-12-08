# Batch 26.6 — Extension tự đổi URL localhost đã lưu sang bản deploy

## Vì sao cần batch này

Batch 26.5 mới chỉ đổi giá trị mặc định trong code (`popup.js`), nhưng còn
thiếu hai chỗ nên máy Alan vẫn thấy localhost:

1. `popup.html` vẫn ghi cứng `value="http://localhost:8000"` và
   `value="http://localhost:5173"` trong hai ô nhập. Cả máy cài mới cũng
   thấy localhost, vì `loadSettings()` chỉ ghi đè khi đã có giá trị lưu.
2. Máy đã cài từ trước thì extension lưu sẵn hai địa chỉ localhost trong
   `chrome.storage.local`, giá trị đã lưu luôn thắng giá trị mặc định mới.

Batch này sửa cả hai chỗ, để sau khi Reload extension là popup tự hiện
đúng hai địa chỉ deploy, không cần sửa tay.

## Thay đổi

### `BrowserExtension/popup.html`

- Ô API base URL: `http://localhost:8000` →
  `https://trustcheckout-api.onrender.com`
- Ô App URL: `http://localhost:5173` →
  `https://trust-checkout.vercel.app`

### `BrowserExtension/popup.js` — `loadSettings()` tự migrate một lần

Khi mở popup, nếu giá trị đã lưu đúng bằng mặc định localhost cũ
(`http://localhost:8000` / `http://localhost:5173`, so sánh sau khi bỏ
dấu `/` cuối) thì tự đổi sang mặc định deploy mới và lưu lại ngay.

Giá trị nào người dùng tự gõ (khác hai mặc định localhost cũ) thì được
giữ nguyên — một máy đang chạy local dev có chủ đích sẽ không bị ghi đè.
Sau khi migrate, muốn quay lại localhost thì sửa lại hai ô như bình thường.

## Cách nhận

1. Giải nén đè lên `trustcheckout-git2`, commit, push như mọi batch.
2. Đợi deploy (batch này chỉ đổi extension nên không cần đợi Render).
3. Mở `chrome://extensions`, bấm **Reload** ở extension TrustCheckout
   Browser Scan.
4. Mở popup: hai ô phải hiện sẵn
   `https://trustcheckout-api.onrender.com` và
   `https://trust-checkout.vercel.app`, rồi đăng nhập
   bằng `enteinmark@gmail.com`.

## Kiểm chứng

- `node --check popup.js` OK.
- Không có test tự động cho extension; kiểm chứng bằng tay theo bước 4 ở
  trên. `popup.html` thay đổi hai thuộc tính `value`, không đổi cấu trúc.
