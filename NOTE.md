# TrustCheckout batch 26.75 — Việt hóa nhật ký quản trị và hiện chi tiết thay đổi

Batch lẻ chỉ Frontend, nối tiếp 26.74 đã live. Không sửa backend,
không migration (vẫn ở `0030_enterprise_copy`). Chưa push, chưa
deploy, chưa live-verified.

## Đã sửa

Quản trị nền tảng > Sức khỏe & nhật ký:

- Cả 17 mã hành động quản trị hiện có đều hiện bằng ngôn ngữ người
  dùng, tiếng Việt và tiếng Anh: Đã ẩn gói dịch vụ, Đã sửa gói dịch
  vụ, Đã xóa người dùng, Đã cấp quyền Chủ tổ chức, Đã gán gói đăng
  ký, Đã hủy gói đăng ký, Đã khóa/mở khóa người dùng, Đã cấp/thu hồi
  quyền quản trị nền tảng… Giao diện tiếng Việt không còn mã
  `admin.*` cho hành động đã biết. Hành động lạ trong tương lai hiện
  “Thao tác quản trị khác” kèm mã kỹ thuật nhỏ ở dòng phụ.
- Mỗi dòng có nút mũi tên mở chi tiết thay đổi từ dữ liệu nhật ký đã
  lưu, theo danh sách trường an toàn cho từng loại hành động — không
  đổ JSON thô, không hiện mật khẩu/token/khóa bí mật:
  - Sửa gói dịch vụ: từng trường đã đổi hiện giá trị cũ → mới (tên,
    giá tháng/năm dạng tiền Việt, lượt quét/tháng, số tổ chức tối đa,
    Cao cấp, nhãn đáng giá nhất, mô tả, danh sách tính năng). Hạn mức
    trống hiện “Không giới hạn”. Lần lưu không đổi gì hiện rõ là
    không có trường nào thay đổi.
  - Sửa người dùng: tên/email cũ → mới, kèm lưu ý xác minh lại email
    khi email thay đổi.
  - Sửa gói đăng ký: gói, kỳ thanh toán, ngày hết hạn cũ → mới.
  - Gán gói đăng ký: gói, kỳ thanh toán, ngày hết hạn, nguồn “quản
    trị viên gán trực tiếp, không qua đơn thanh toán”, và ghi rõ gói
    trả phí trước đó đã bị thay thế nếu có.
  - Cấp Chủ tổ chức: email người nhận và vai trò trước đó (chưa là
    thành viên / Quản trị viên / Người xem…) → Chủ tổ chức.
  - Tạo/xóa/khóa/mở khóa/ẩn/hiện lại/cấp/thu hồi quyền/hủy gói: dòng
    “Kết quả” giải thích tác dụng thật, ví dụ gói bị ẩn không mua
    hoặc gán mới được nữa nhưng gói hiện có và lịch sử thanh toán
    được giữ lại.
- Tên gói trong cột Đối tượng và trong chi tiết lấy theo tên gói hiện
  tại (kể cả gói đã ẩn) thay vì mã gói; mã gói vẫn ở dòng phụ nhỏ
  khi backend gửi kèm. Người thực hiện không còn tài khoản hiện
  “Không rõ người thực hiện”. Vai trò, kỳ thanh toán, đúng/sai, hạn
  mức trống và ngày tháng đều bản địa hóa; chi tiết tiếng Việt không
  còn tên trường snake_case.
- Chỉ mở một dòng chi tiết tại một thời điểm; nút mở/thu có nhãn trợ
  năng. Nhật ký vẫn chỉ thêm mới, phân trang giữ nguyên, thẻ Sức khỏe
  của 26.74 giữ nguyên (dòng Redis vẫn ẩn khi không cấu hình, vẫn
  hiện khi Redis đã cấu hình mà mất kết nối).

## Kiểm chứng

- Rà bằng code: 17/17 mã hành động ở backend đều có nhãn; khóa chuỗi
  tiếng Việt và tiếng Anh khớp nhau hoàn toàn; mọi cấu trúc chi tiết
  mà backend lưu đều đã đối chiếu với danh sách trường hiển thị.
- Frontend typecheck, Vite build và oxlint file đã sửa đều đạt.
- Frontend chưa có bộ test tự động nên không có unit test mới; backend
  không đụng tới. Chưa xem trực quan trong trình duyệt thật.

## Alan làm tay

1. Giải nén zip đè lên
   `C:\D_Disk\Thuongmaidientu\deploy\trustcheckout-git2`.
2. Chạy `git status`; dừng lại nếu thấy `.env` hoặc database. Bình
   thường chỉ thấy `Frontend/src/pages/admin.tsx` và `NOTE.md`.
3. `git add -A`, commit với thông điệp
   `Batch 26.75 localized admin action log details`, rồi `git push`.
4. Chỉ chờ Vercel deploy; Render không cần làm gì, không migration.
5. Kiểm tra live ở Quản trị > Sức khỏe & nhật ký:
   - Không còn mã `admin.*`; dòng đầu đọc là “Đã ẩn gói dịch vụ —
     Siêu Khuyến Mãi”, mở chi tiết thấy dòng Kết quả.
   - Mở các dòng sửa Enterprise/Growth: thấy từng trường cũ → mới,
     giá dạng tiền Việt, hạn mức trống là “Không giới hạn”.
   - Dòng xóa fighter, cấp Chủ tổ chức cho Demo Company (email người
     nhận + vai trò cũ → Chủ tổ chức) và gán Enterprise cho techshop
     (gói, kỳ, ngày hết hạn, nguồn gán trực tiếp) đều mở được.
   - Cột Đối tượng hiện tên gói thay vì mã gói ở các dòng gói đăng ký.
   - Đổi tiếng Anh, chế độ tối và thu hẹp cửa sổ: nhãn, chi tiết và
     bảng không vỡ bố cục; chuyển trang nhật ký vẫn bình thường.
