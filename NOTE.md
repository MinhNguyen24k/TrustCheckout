# Batch 26.10 — Gói Growth nổi bật hẳn

## Vấn đề
Alan: gói Growth ("Đáng giá nhất") hiện chỉ in đậm viền, chưa đủ nổi
bật so với 3 gói còn lại.

## Thay đổi
- `Frontend/src/pages/landing.tsx` — gói Growth (mã `growth`) giờ là
  featured card:
  - Viền gradient teal → xanh dương (kỹ thuật wrapper gradient +
    `p-[2px]`, bo góc trong 14px khớp bo ngoài 16px).
  - Nền card pha màu teal nhạt ở phía trên
    (`from-teal-soft/70 to-card`), dịu ở cả sáng và tối.
  - Nhãn "Đáng giá nhất" thành pill gradient teal → xanh dương, chữ
    trắng, có icon Sparkles, nổi lên trên mép card
    (`absolute -top-3.5`, căn giữa) thay vì nằm cạnh tên gói.
  - Giá tiền màu teal-2 (tự đổi tông theo sáng/tối, vẫn đủ tương phản).
  - Nút CTA gradient teal → xanh dương thay vì navy, có bóng teal.
  - Bóng đổ teal mềm sau card
    (`shadow-[0_24px_60px_-16px_rgba(14,124,102,0.45)]`).
  - Card nhích to hơn một chút (`lg:scale-[1.02]`) và nhô lên
    (`lg:-translate-y-2`).
- 3 gói còn lại giữ nguyên. Nội dung, giá (lấy từ API), mô tả, tính
  năng, nút CTA, ghi chú dùng thử không đổi.

## Kiểm chứng
- Frontend `tsc -b`: pass.
- Frontend `npm run build` (tsc + vite): pass.
- `oxlint src/pages/landing.tsx`: 0 lỗi, 0 cảnh báo.
- Chưa kiểm tra bằng mắt trên trình duyệt — Alan xem giúp sau khi
  deploy (mục Pricing).

## Cách đẩy
1. Giải nén đè lên `C:\D_Disk\Thuongmaidientu\deploy\trustcheckout-git2`.
2. `git status` → chỉ thấy `Frontend/src/pages/landing.tsx` đổi.
3. `git add -A`, `git commit -m "Featured Growth plan"`, `git push`.
4. Vercel tự deploy. Xong mở https://trust-checkout.vercel.app, kéo
   xuống mục Pricing xem gói Growth.
