# Batch 26.93 — Việt hoá nhật ký hoạt động + sửa câu chữ Cài đặt / Gói & Thanh toán

## Vấn đề
- Nhật ký hoạt động ở Cài đặt hiện mã tiếng Anh thô (report.generated,
  report.deleted...) và loại đối tượng thô; chi tiết xóa báo cáo hiện JSON thô
  vì backend chưa có tóm tắt cho report.deleted.
- Câu "Email chỉ được gửi khi đã cấu hình SMTP" sai với hệ thống hiện tại
  (email gửi qua Brevo/Mailjet, SMTP chỉ dự phòng).
- Trang Gói ghi "Một tài khoản chỉ có một gói đang hoạt động" — đúng ra là
  một tổ chức. Nhãn cancel_at_period_end, trạng thái gói, Start/End/Price
  và chữ Superseded còn hiện tiếng Anh/mã thô trên giao diện tiếng Việt.

## Thay đổi
- Frontend/src/pages/settings.tsx: nhãn VI/EN cho 15 hành động và 12 loại
  đối tượng; bộ lọc hành động/loại đối tượng thành danh sách chọn theo nhãn
  (giá trị gửi API vẫn là mã gốc); cột chi tiết chỉ hiện tóm tắt dễ đọc,
  không còn JSON thô; sửa câu email và "Kiểm toán hoàn thành".
- Backend/app/services/activity_log_service.py: thêm tóm tắt cho
  report.deleted; việt hoá loại báo cáo, vai trò thành viên, trạng thái
  phát hiện và tên trường cài đặt trong tóm tắt nhật ký.
- Frontend/src/pages/billing.tsx: "Một tổ chức chỉ có một gói đang hoạt
  động" (VI/EN); nhãn "Sẽ hủy khi hết chu kỳ", trạng thái gói, Bắt đầu/
  Kết thúc/Giá theo ngôn ngữ; bỏ mã cancel_at_period_end và chữ Superseded
  khỏi câu tiếng Việt.
- Tests: cập nhật kỳ vọng vai trò trong tóm tắt; thêm kiểm tra tóm tắt
  report.deleted.

Không có migration, không đổi API, không thêm giá trị lưu trữ mới.

## Kiểm chứng local
- pytest: 3 test activity-log / delete-report passed.
- Ruff: sạch trên các file backend đã sửa.
- Frontend: typecheck + production build passed.
- Chưa kiểm chứng live: cần Alan push, chờ Vercel + Render deploy, mở
  Cài đặt (nhật ký) và Gói & Thanh toán để xem.

## Cách áp dụng
Giải nén đè vào trustcheckout-git2, commit, push từ Windows như các batch trước.
