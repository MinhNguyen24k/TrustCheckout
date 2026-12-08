# Batch 26.17 — Báo cáo tổng hợp: đưa kết luận cốt lõi lên đầu

## Vấn đề
Báo cáo Unified Report cũ bị “nửa nạc nửa mỡ”: mở đầu bằng metadata,
methodology và limitations tiếng Anh, tiếp theo là summary với raw key
(`trs_score`, `total_findings`…), rồi mới tới nhận định tiếng Việt.
Cùng một sự thật bị lặp ở meaning, issues, causes và actions; còn có
`35%%`, BPS/TRS 4 số thập phân, expected outcome cũ hứa chuyển đổi
“tăng lên trên 20%” dù dữ liệu hiện tại đã khác, người tạo báo cáo hiện
UUID, và bảng danh sách bị bóp ở màn hình vừa.

## Thay đổi chính
- Báo cáo mới mở đầu bằng **Kết luận cốt lõi**: mức rủi ro, vấn đề chính,
  tín hiệu hành trình/quy trình và độ tin cậy/căn cứ dữ liệu (số phiên,
  trace, job kiểm toán; mẫu nhỏ được nói rõ là tín hiệu ban đầu).
- Ngay sau kết luận là **Việc cần làm trước** với việc cụ thể, kết quả kỳ
  vọng và BPS làm tròn 1 số thập phân; không lặp danh sách hành động
  trong phần nhận định nữa.
- Vấn đề và nguyên nhân được gộp trong PDF; giao diện web cũng đưa kết
  luận và hành động lên trước chỉ số chính và bằng chứng chi tiết.
- PDF dùng một ngôn ngữ từ đầu tới cuối theo ngôn ngữ mặc định của tổ
  chức: tiêu đề, nhãn, trạng thái, nhóm, bước hành trình, ngày giờ theo
  múi giờ tổ chức. Methodology/hạn chế chuyển xuống cuối báo cáo.
- Chỉ số chính có nhãn dễ đọc; tỉ lệ hiện dạng phần trăm, điểm làm tròn
  hợp lý, không còn raw key hay `%%`.
- Bỏ clause expected outcome dựa trên tỉ lệ chuyển đổi cũ trong bằng
  chứng khuyến nghị, kể cả khi render lại khuyến nghị tiếng Anh đã lưu.
- API báo cáo trả thêm `generated_by_name` và `generated_by_email`;
  giao diện hiện tên/email thay vì UUID.
- Trang Báo cáo chỉ chia hai cột ở màn hình rất rộng (`xl`), tránh bảng
  danh sách bị bóp và phải cuộn ngang ở màn hình vừa.
- Prompt Gemini yêu cầu meaning là kết luận cốt lõi 2–3 câu, không liệt
  kê lại hành động; evidence pack có thêm số phiên/trace/case đúng luồng/
  job kiểm toán để nhận định về độ tin cậy dữ liệu vẫn bám số thật.

## Báo cáo cũ
- Báo cáo cũ vẫn xem được như trước.
- Xuất lại PDF của báo cáo cũ sẽ dùng bố cục và định dạng mới; các lỗi
  trình bày như `%%` và clause expected outcome cũ cũng được làm sạch
  khi render.
- Nội dung snapshot đã lưu không bị sửa; muốn có phần “Kết luận cốt lõi”
  theo cách viết mới thì tạo một báo cáo tổng hợp mới.
- Không có migration.

## Kiểm chứng
- `pytest tests/test_reports.py tests/test_pdf_export.py tests/test_recommendation_service.py`: 77 passed.
- `pytest tests/test_recommendations.py`: 11 passed.
- Ruff check + format check trên các file backend/test đã sửa: pass.
- Frontend `tsc -b`, `npm run build`, `oxlint src/pages/reports.tsx`: pass.
- Chưa push và chưa kiểm chứng trực tiếp trên bản deploy.

## Cách đẩy
Giải nén đè lên thư mục clone đang dùng, kiểm tra `git status`, rồi
`git add -A`, commit và push như các batch trước.
