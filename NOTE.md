# Batch 26.23 — Gói & thanh toán: xổ chi tiết + sửa kỳ thanh toán

Gồm cả 26.20 (gán gói cho tổ chức đã có), 26.21 (xổ chi tiết tổ chức),
26.22 (kỳ thanh toán + ngày hết hạn ở tab Tổ chức) vì cùng file.

- Tab Gói & thanh toán: mỗi dòng gói đăng ký bấm xổ ra xem người tạo,
  mức sử dụng, thành viên và website của tổ chức.
- Form Sửa gói đăng ký thêm chọn kỳ thanh toán hàng tháng/hàng năm;
  đổi kỳ giữ nguyên ngày hết hạn trừ khi sửa tay.

Chỉ sửa Frontend/src/pages/admin.tsx, không migration.
Kiểm chứng: tsc + vite build pass, oxlint 0 lỗi. Chưa test live.
Giải nén đè lên trustcheckout-git2, commit, push.
