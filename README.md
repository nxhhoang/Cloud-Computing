# Serverless IoT Anomaly Detection trên AWS

Hệ thống phát hiện bất thường dữ liệu cảm biến IoT hoàn toàn serverless trên AWS: nhận
dữ liệu từ các thiết bị ảo (phát lại dataset [SKAB](https://www.kaggle.com/datasets/yuriykatser/skoltech-anomaly-benchmark-skab))
qua MQTT, chấm điểm bất thường bằng mô hình học máy (Isolation Forest), lưu trữ, gửi cảnh báo
email và hiển thị trên dashboard web. Toàn bộ hạ tầng khai báo bằng Terraform, tạo -- xóa
bằng một lệnh.

| Thư mục | Nội dung |
|---|---|
| `iac/` | Terraform: IoT Core, Lambda, DynamoDB, S3, SNS, API Gateway, EventBridge, budget |
| `simulator/` | Python + paho-mqtt: phát lại SKAB như các thiết bị ảo (FR-01) |
| `lambdas/` | 3 hàm Lambda (Python): `ingest` (xử lý + chấm điểm), `query` (REST API), `retrain` (huấn luyện lại định kỳ) |
| `training/` | Script huấn luyện offline + đánh giá F1 so với baseline ngưỡng (FR-10) |
| `dashboard/` | Web tĩnh (HTML/JS + Chart.js), host trên S3 (FR-09) |
| `scripts/` | Tải dataset, deploy dashboard, chạy thử handler cục bộ |
| `docs/` | Đặc tả API, hướng dẫn, checklist nghiệm thu, quyết định kỹ thuật |
| `report/` | Báo cáo LaTeX + sơ đồ PlantUML |
| `slide/` | Slide seminar AWS services |

## Quick start

Điều kiện trước: Terraform, AWS CLI (đã cấu hình credentials), Python 3.11+,
Kaggle CLI (để tải dataset).

```bash
# 1. Tải dataset SKAB vào data/SKAB (không commit vào repo)
./scripts/fetch_skab.sh

# 2. Tạo toàn bộ hạ tầng trên AWS
make infra

# 3. Huấn luyện mô hình và tải lên S3
make train && make upload-model

# 4. Deploy dashboard tĩnh
make deploy

# 5. Chạy 3 thiết bị ảo phát lại SKAB
make simulate
```

Mở dashboard URL (terraform output) và đăng ký email cảnh báo qua SNS subscription
(xem [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md) chi tiết từng bước).

## Dataset

Dataset SKAB **không nằm trong repo** (5 MB, giấy phép GPL v3.0). Tải bằng:

```bash
./scripts/fetch_skab.sh          # dùng Kaggle CLI, giải nén vào data/SKAB/
```

Nguồn: Katser Iurii D., Kozitsin Vyacheslav O., "Skoltech Anomaly Benchmark (SKAB)",
Kaggle, 2020, DOI `10.34740/KAGGLE/DSV/1693952`. Chi tiết xem
[data/README.md](data/README.md).

## Common commands

| Lệnh | Chức năng |
|---|---|
| `make infra` / `make destroy` | tạo / xóa toàn bộ hạ tầng (Terraform) |
| `make train` | huấn luyện offline + báo cáo F1 vs baseline |
| `make upload-model` | tải model.joblib + metadata lên S3 |
| `make deploy` | sync dashboard tĩnh lên S3 |
| `make simulate` | chạy các thiết bị ảo phát lại SKAB |
| `make logs` | tail log hàm ingest qua CloudWatch |
| `make test` | pytest cho cả 3 hàm Lambda |
| `make clean` | xóa artifact cục bộ |

## Documentation

- [docs/GETTING_STARTED.md](docs/GETTING_STARTED.md): từ con số 0 đến demo hoàn chỉnh
- [docs/API.md](docs/API.md): đặc tả REST API
- [docs/CHECKLIST.md](docs/CHECKLIST.md): checklist nghiệm thu
- [docs/DECISIONS.md](docs/DECISIONS.md): quyết định kỹ thuật
- [report/](report/): báo cáo thiết kế chi tiết (yêu cầu, kiến trúc, diagrams)
