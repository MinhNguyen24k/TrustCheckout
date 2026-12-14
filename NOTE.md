# Batch 26.92 — Đổi cách diễn đạt phạm vi quét trong báo cáo

Giải nén đè vào trustcheckout-git2, commit, push. Chỉ backend, không
migration. Khi báo cáo đã có lượt quét trang ghi nhận phát hiện, kết
luận kiểm toán chuyển thành câu phạm vi tích cực: kết quả dựa trên
các lượt quét trang, trang chưa quét chưa nằm trong phạm vi báo cáo.
Không còn khối "Vấn đề cần giải quyết: Chưa kiểm toán toàn bộ
website" làm báo cáo trông như bị thiếu. Báo cáo đã lưu giữ nguyên
bản chụp cũ; xóa và tạo lại sau khi deploy để thấy câu mới.
