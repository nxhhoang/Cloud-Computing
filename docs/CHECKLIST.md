# Checklist nghiệm thu

4 tiêu chí nghiệm thu (đối chiếu mục "Tiêu chí nghiệm thu" trong `report/`):

- [x] **Hiển thị < 10 giây.** Chạy simulator, một reading mới xuất hiện trên dashboard
      trong vòng 10 giây kể từ lúc publish (NFR-01).
      *Cách đo:* thêm `sent_at` vào reading, đo chênh lệch với thời điểm hiển thị,
      lấy trung vị trên 100 reading.
      *Kết quả 06/12/2026:* 100 mẫu, p50 = 0,585 s, p95 = 0,966 s, max = 0,983 s
      (thời điểm API trả reading; dashboard polling 5 giây).
- [x] **Phát hiện bất thường đúng.** Phát lại một file SKAB có bất thường
      (hoặc chèn một spike) — hệ thống gắn nhãn đúng và gửi email cảnh báo
      gồm thiết bị, thời điểm, điểm số (FR-05, FR-07).
      *Kết quả 06/12/2026:* 427 sự kiện bất thường được lưu; email SNS đã nhận
      được sau khi xác nhận subscription.
- [x] **Báo cáo đánh giá mô hình.** Đánh giá cho thấy precision, recall, F1
      của mô hình so với baseline ngưỡng cố định (FR-10). Kết quả lưu trong
      `training/metrics.json`.
      *Kết quả:* F1 hybrid = 0,3384 (Isolation Forest thuần 0,3378) so với
      baseline 0,0811 trên 18.531 điểm đánh giá.
- [x] **IaC triển khai và xóa sạch.** `make infra` dựng toàn bộ hạ tầng,
      `make destroy` xóa sạch — kiểm tra Billing console không còn tài nguyên
      (FR-11, NFR-04).
      *Kết quả 06/12/2026:* `apply` tạo 150 tài nguyên trên account sạch;
      `destroy` xóa toàn bộ tài nguyên do Terraform quản lý. Các tài nguyên có
      sẵn từ trước của account (một chứng chỉ IoT, bucket `skab-raw-data-dev`,
      budget mặc định) không thuộc state nên được giữ nguyên.

Kiểm tra phụ (NFR):

- [x] 10 thiết bị ảo × 1 reading/5 giây chạy 10 phút không mất dữ liệu (NFR-02)
      *Kết quả 06/12/2026:* 1.182/1.182 reading vào DynamoDB, sai lệch 0 ở cả 10
      thiết bị (script `scripts/verify_throughput.py`).
- [x] Bơm reading sai định dạng vào simulator — pipeline không dừng (NFR-07)
      *Kết quả 06/12/2026:* 5/100 reading lỗi được ghi vào `quarantine/`,
      95 reading hợp lệ vẫn được xử lý, 5 log `Invalid reading` trên CloudWatch.
- [ ] Budget alert hoạt động khi vượt ngưỡng cấu hình (NFR-04)
- [x] Log Lambda/IoT xem được trên CloudWatch (NFR-05)
      *Kết quả 06/12/2026:* log group `/aws/lambda/ingest`,
      `/aws/lambda/query`; metric filter và alarm `ingest-invalid-readings`
      chuyển ALARM khi có đủ 5 reading lỗi trong 5 phút.
