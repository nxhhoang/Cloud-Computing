# Quyết định kỹ thuật

Ghi lại các quyết định đáng chú ý trong lúc hiện thực (đối chiếu mục "Lựa chọn
công nghệ" trong `report/` để biết lý do đầy đủ).

| # | Quyết định | Lý do tóm tắt | Ngày |
|---|---|---|---|
| 1 | AWS thay vì GCP/Azure | Hệ sinh thái IoT + serverless trưởng thành; Free Tier | |
| 2 | Isolation Forest + luật ngưỡng (hybrid) | Nhẹ, chạy trong Lambda; bù F1 thấp bằng ngưỡng + tuning | |
| 3 | Terraform thay vì CDK | State file giúp `destroy` sạch; tách hạ tầng khỏi code app | |
| 4 | DynamoDB on-demand cho dữ liệu gần đây | Mẫu truy cập key-value (device + ts); không quản trị | |
| 5 | S3 raw + model tách bucket | Vòng đời khác nhau: lifecycle vs versioning | |

<!-- Mỗi quyết định mới: thêm dòng, ghi ngắn gọn; chi tiết dài thì viết mục riêng bên dưới. -->
