# Getting Started

Hướng dẫn từ con số 0 đến demo hoàn chỉnh của hệ thống Serverless IoT Anomaly Detection.

## 0. Các mảnh ghép khớp với nhau thế nào

```
 Simulator (may cua ban, Python)
    |   MQTT + TLS :8883 (chung chi X.509)
    v
 AWS IoT Core (broker + IoT Rules)
    |
    v
 Lambda ingest  --- validate -> cham diem (Isolation Forest) -> PutItem
    |                                                  |
    v                                                  v
 DynamoDB (readings, anomalies, devices) <--- Lambda query <--- API Gateway
    |                                                  ^
    v                                                  |
 S3 (raw, model)   SNS -> email canh bao          Dashboard (S3 static hosting)
```

## 1. Điều kiện trước

| Công cụ | Phiên bản | Dùng để |
|---|---|---|
| Terraform | >= 1.5 | tạo hạ tầng (`make infra`) |
| AWS CLI | v2 | credentials, deploy dashboard, xem log |
| Python | 3.11+ | simulator, training, pytest |
| Kaggle CLI | mới nhất | tải dataset SKAB |

Cấu hình AWS credentials:

```bash
aws configure   # nhap AWS Access Key ID, Secret Access Key, region
```

## 2. Tải dataset

```bash
./scripts/fetch_skab.sh        # giai nen vao data/SKAB/
```

## 3. Tạo hạ tầng

```bash
make infra                     # terraform init + apply
terraform -chdir=iac output   # xem iot_endpoint, api_base_url, dashboard_url
```

Sau khi apply: xác nhận email cảnh báo SNS (check hộp thư của `ALERT_EMAIL`).

## 4. Huấn luyện và tải mô hình

```bash
make train                     # huan luyen + bao cao F1 vs baseline
make upload-model              # tai model.joblib + metadata len S3
```

## 5. Deploy dashboard

```bash
make deploy                    # aws s3 sync dashboard/
```

## 6. Chạy demo

```bash
make simulate                  # 3 thiet bi ao phat lai SKAB
```

Mở `dashboard_url` (từ terraform output), chọn thiết bị, quan sát biểu đồ
và điểm anomaly. Khi simulator phát tới đoạn có bất thường, email cảnh báo
được gửi qua SNS.

Kiểm tra log khi cần: `make logs`.

## 7. Dọn dẹp sau demo

```bash
make destroy                   # terraform destroy - xoa toan bo, khong ton phi tiep dien
```

## Xử lý sự cố thường gặp

| Triệu chứng | Nguyên nhân likely | Cách xử lý |
|---|---|---|
| Simulator không kết nối được | sai endpoint / chứng chỉ chưa active | xem `terraform -chdir=iac output iot_endpoint`, kiểm tra certs |
| Không có cảnh báo email | chưa confirm SNS subscription | tìm email "Subscription Confirmation" |
| Dashboard trống | API sai / CORS | kiểm tra `API_BASE_URL` và cấu hình CORS trong iac/modules/api |
| Lambda lỗi liên tục | sai IAM / model chưa tải lên | `make logs`, kiểm tra bucket MODEL_BUCKET |

## Kiểm tra sau khi hoàn thiện

Xem [CHECKLIST.md](CHECKLIST.md) — 4 tiêu chí nghiệm thu của dự án.
