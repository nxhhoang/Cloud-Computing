# Checklist nghiệm thu

4 tiêu chí nghiệm thu (đối chiếu mục "Tiêu chí nghiệm thu" trong `report/`):

- [ ] **Hiển thị < 10 giây.** Chạy simulator, một reading mới xuất hiện trên dashboard
      trong vòng 10 giây kể từ lúc publish (NFR-01).
      *Cách đo:* thêm `sent_at` vào reading, đo chênh lệch với thời điểm hiển thị,
      lấy trung vị trên 100 reading.
- [ ] **Phát hiện bất thường đúng.** Phát lại một file SKAB có bất thường
      (hoặc chèn một spike) — hệ thống gắn nhãn đúng và gửi email cảnh báo
      gồm thiết bị, thời điểm, điểm số (FR-05, FR-07).
- [ ] **Báo cáo đánh giá mô hình.** Đánh giá cho thấy precision, recall, F1
      của mô hình so với baseline ngưỡng cố định (FR-10). Kết quả lưu trong
      `training/metrics.json`.
- [ ] **IaC triển khai và xóa sạch.** `make infra` dựng toàn bộ hạ tầng,
      `make destroy` xóa sạch — kiểm tra Billing console không còn tài nguyên
      (FR-11, NFR-04).

Kiểm tra phụ (NFR):

- [ ] 10 thiết bị ảo × 1 reading/5 giây chạy 10 phút không mất dữ liệu (NFR-02)
- [ ] Bơm reading sai định dạng vào simulator — pipeline không dừng (NFR-07)
- [ ] Budget alert hoạt động khi vượt ngưỡng cấu hình (NFR-04)
- [ ] Log Lambda/IoT xem được trên CloudWatch (NFR-05)
