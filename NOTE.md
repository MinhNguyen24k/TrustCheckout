# TrustCheckout batch 26.62–26.66 (gộp)

## 26.62 — Flowchart quy trình thực tế
- Hộp bước rộng hơn, số liệu tách hai dòng ngắn, nhãn cạnh có nền/halo và khoảng cách lớn hơn để không dính/chồng chữ.
- Cạnh đi ngược/lặp/self-loop và cạnh bỏ qua cột được tách làn.

## 26.63 — Báo cáo Cao cấp
- Khi tạo báo cáo tổng hợp/tóm tắt quản lý, nếu tổ chức đang kích hoạt Cao cấp thì snapshot lưu thêm Thực trạng hiện tại + Giải pháp.
- Chưa kích hoạt Cao cấp: báo cáo thường vẫn tạo bình thường, không chứa dữ liệu Cao cấp.
- Báo cáo quản lý tóm tắt vấn đề ưu tiên; báo cáo nhân viên có flowchart/bảng chi tiết. Web/PDF/CSV/JSON dùng cùng snapshot bất biến.

## 26.64 — Mẫu CSV vòng đời đơn
- Mẫu tải về dùng cột chuẩn `event_id,case_id,activity,timestamp,page_url,resource,resource_role,revenue`.
- Có ví dụ đơn thành công, thanh toán thất bại rồi thử lại, hỗ trợ/hoàn tiền; UTF-8 BOM + CRLF cho Excel.

## 26.65 — Xóa người dùng là Chủ tổ chức duy nhất
- Trong Cài đặt tổ chức > Thành viên, Chủ tổ chức hiện tại có thể thêm thành viên với vai trò Chủ tổ chức và nâng thành viên hiện có lên Chủ tổ chức.
- Quản trị viên tổ chức không thấy lựa chọn Chủ tổ chức; backend vẫn chặn nếu gọi API trực tiếp.
- Lỗi xóa người dùng do Chủ tổ chức duy nhất đã Việt hóa/Anh hóa, nêu tên tổ chức và cách xử lý: cấp thêm Chủ tổ chức hoặc xóa tổ chức trong tab Tổ chức trước.
- Các lỗi xóa/khóa/cấp-thu hồi quyền quản trị nền tảng liên quan cũng được bản địa hóa trên giao diện.
- Không tự xóa/chuyển tổ chức và không nới guard xóa người dùng.

## 26.66 — Quản trị nền tảng cấp thêm Chủ tổ chức + lỗi đỏ theo ngôn ngữ
- Trong Quản trị > Tổ chức, mở chi tiết tổ chức, phần Thành viên có form nhập email để cấp vai trò Chủ tổ chức cho tài khoản đã có: chưa là thành viên thì thêm mới với vai trò Chủ tổ chức, đã là thành viên thì nâng vai trò. Có xác nhận trước khi cấp; chỉ quản trị nền tảng thực hiện được, ghi nhật ký thao tác quản trị và nhật ký hoạt động của tổ chức.
- Dùng để xử lý tổ chức không xóa được vì lịch sử thanh toán (đơn đã trả / gói trả phí còn hiệu lực) mà người dùng là Chủ tổ chức duy nhất cũng không xóa được: cấp thêm Chủ tổ chức trước, rồi xóa người dùng cũ. Không xóa lịch sử thanh toán, không nới guard xóa tổ chức/người dùng.
- Toàn bộ thông báo lỗi chữ đỏ và thông báo thao tác trong trang Quản trị (Người dùng, Tổ chức, Gói & thanh toán, Gói dịch vụ, Sức khỏe & nhật ký) đổi theo ngôn ngữ giao diện Việt/Anh, kể cả lỗi đã hiện trước khi chuyển ngôn ngữ: lỗi được lưu dạng gốc và dịch lúc hiển thị. Lỗi nghiệp vụ đã biết được map sang VI/EN (giữ tên tổ chức/gói khi cần); lỗi lạ hiện thông báo chung theo ngôn ngữ, không lộ nguyên văn tiếng Anh của backend khi giao diện tiếng Việt.
- Nhãn vai trò thành viên (Chủ tổ chức/Quản trị viên/Người xem/Nhà phân tích) cũng hiển thị theo ngôn ngữ.

## Kiểm chứng
- Backend `test_admin.py` + `test_organizations.py`: 68 passed (thêm test cấp Chủ tổ chức: thêm thành viên mới, nâng thành viên hiện có, email không tồn tại, không phải quản trị nền tảng bị chặn, ghi cả hai nhật ký, cấp lại cho Owner hiện tại không đổi).
- Ruff các file backend/test đã sửa (check + format): passed.
- Frontend typecheck + build: passed.
- Oxlint `admin.tsx` + `api.ts`: 0 warnings/errors.
- Các kiểm chứng 26.62–26.64 giữ nguyên từ batch trước.
- Chưa push, chưa deploy, chưa live-verified; chưa render trực quan trong trình duyệt thật.

## Cách dùng
Giải nén đè `trustcheckout-git2`, chạy `git status` và dừng nếu thấy `.env` hoặc database, sau đó commit/push một lần.
