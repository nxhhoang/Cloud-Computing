# Hướng dẫn chạy trên toàn bộ hạ tầng AWS

Tài liệu này hướng dẫn chạy demo từ đầu đến cuối trên AWS ở region
`ap-southeast-2` (Sydney): chuẩn bị, tạo hạ tầng, nạp model, deploy dashboard,
kiểm tra với 1 cảm biến, rồi kiểm tra toàn bộ 10 cảm biến, cuối cùng dọn dẹp.

Nếu account của bạn bị Service Control Policy (SCP) giới hạn region, dùng region
được phép (account lab dùng để kiểm thử tài liệu này chỉ cho phép
`ap-southeast-2`; `aws iot describe-endpoint --region <region>` là cách kiểm
tra nhanh). Nếu account cho phép region khác, đổi `AWS_REGION` trong `.env`
và làm lại bước cấu hình AWS CLI cho khớp.

## 1. Dịch vụ và tài nguyên cần có

Trước khi chạy, cần một AWS account có quyền tạo các dịch vụ dưới đây và đã cấu
hình AWS CLI (`aws configure`).

| Dịch vụ | Tài nguyên được tạo | Vai trò |
|---|---|---|
| AWS IoT Core | 10 thing, 10 chứng chỉ X.509, 10 policy, 1 topic rule, 1 logging role | Nhận MQTT/TLS, chuyển reading tới Lambda |
| AWS Lambda | `ingest`, `query` (runtime Python 3.12) | Kiểm tra/chấm điểm reading; phục vụ REST API |
| Amazon DynamoDB | 3 bảng on-demand: `readings`, `anomalies`, `devices` | Lưu dữ liệu gần đây |
| Amazon S3 | 3 bucket: raw, model, dashboard | Data lake thô/quarantine, model, static dashboard (private) |
| Amazon CloudFront | 1 distribution + Origin Access Control | Phục vụ dashboard qua HTTPS; bucket dashboard không public |
| Amazon SNS | 2 topic: `anomaly-alerts`, `budget-alerts` + email subscription | Cảnh báo bất thường và ngân sách |
| Amazon API Gateway | 1 REST API, stage `dev` | API cho dashboard |
| Amazon CloudWatch | Log group ingest, metric filter, 1 alarm, 1 dashboard | Log, metric và cảnh báo lỗi |
| AWS Budgets | 1 ngân sách tháng | Cảnh báo chi phí |
| AWS IAM | Role cho Lambda, IoT logging | Quyền tối thiểu theo vai trò |

Không dùng EC2, NAT Gateway, RDS, SageMaker, hay bất kỳ tài nguyên nào tính phí
cố định theo giờ. EventBridge và Step Functions không còn trong hệ thống.

Công cụ cần có trên máy chạy:

- Terraform >= 1.5, AWS CLI v2, Python 3.11+.
- Python packages: `boto3`, `numpy`, `scikit-learn`, `joblib`, `pandas`,
  `paho-mqtt`, `PyYAML`, `pytest` (cho test).
- Kaggle CLI nếu cần tải lại dataset SKAB.

## 2. Chuẩn bị

```bash
# 1. Cấu hình credentials
aws configure                 # region: ap-southeast-2
aws configure set region ap-southeast-2   # nếu đã chạy aws configure trước đó

# 2. Dataset (chỉ cần lần đầu)
./scripts/fetch_skab.sh

# 3. File cấu hình
cp .env.example .env
# Đặt AWS_REGION=ap-southeast-2 (hoặc region được SCP cho phép), điền ALERT_EMAIL
# và BUDGET_LIMIT; các giá trị khác sẽ cập nhật sau terraform output.
# Makefile tự nạp .env và truyền ALERT_EMAIL, BUDGET_LIMIT, AWS_REGION sang
# Terraform (TF_VAR_*), không cần export thủ công.

# 4. Huấn luyện model local (tạo model.joblib + metrics.json)
make train
```

## 3. Tạo hạ tầng

```bash
make infra                    # package Lambda + terraform init/apply
terraform -chdir=iac output   # iot_endpoint, api_base_url, dashboard_url,
                              # model_bucket, raw_bucket, dashboard_bucket,
                              # ingest_dlq_url
```

Sau khi apply, cập nhật `.env`:

```bash
IOT_ENDPOINT=<iot_endpoint>
API_BASE_URL=<api_base_url>
MODEL_BUCKET=<model_bucket>
RAW_BUCKET=<raw_bucket>
DASHBOARD_BUCKET=<dashboard_bucket>
```

Mở hộp thư `ALERT_EMAIL` và xác nhận **cả hai** email của AWS Notifications:
một cho `anomaly-alerts` (cảnh báo bất thường), một cho `budget-alerts` (cảnh
báo chi phí). Nếu bỏ qua bước này, email không được gửi.

Chứng chỉ thiết bị đã được Terraform ghi vào `simulator/certs/<device>/`.

## 4. Đưa model và dashboard lên AWS

```bash
make upload-model             # model-1.joblib + model-1.json + latest.json
make deploy                   # đồng bộ dashboard lên S3
```

Mở `dashboard_url` để kiểm tra trang web. Đây là URL CloudFront HTTPS; bucket
S3 dashboard được giữ private và chỉ CloudFront đọc được qua Origin Access
Control. Lần tạo distribution đầu tiên có thể mất vài phút trước khi URL phục
vụ; kiểm tra bằng:

```bash
aws cloudfront list-distributions \
  --query "DistributionList.Items[?Comment=='skab-dashboard'].Status" --output text
```

## 5. Kiểm tra với một cảm biến trước

```bash
make simulate DEVICES=dev-01 SIM_DURATION=60
```

Sau 60 giây simulator tự dừng. Kiểm tra từng chặng:

```bash
# Log ingest
aws logs tail /aws/lambda/ingest --since 5m

# Reading đã vào DynamoDB chưa
aws dynamodb query --table-name readings \
  --key-condition-expression "device_id = :d" \
  --expression-attribute-values '{":d":{"S":"dev-01"}}' \
  --max-items 3

# API và dashboard
curl "<API_BASE_URL>/health"
curl "<API_BASE_URL>/devices"
```

Nếu có reading trong DynamoDB và dashboard hiển thị điểm, pipeline đã đúng.
Đo độ trễ bằng cách so sánh `sent_at` trong item với thời điểm reading xuất
hiện trên dashboard (mục tiêu < 10 giây).

## 6. Kiểm tra toàn bộ 10 cảm biến (NFR-02)

Script tự khởi chạy simulator, đợi đủ thời gian, rồi đếm reading trong
DynamoDB theo từng thiết bị:

```bash
python scripts/verify_throughput.py --duration 600
# hoặc: make verify-throughput DURATION=600
```

Kết quả in ra `expected/actual/diff` cho từng thiết bị. Nếu có dòng
`MISMATCH`, cần xem log simulator và Lambda trước khi chạy lại.

## 7. Kiểm tra giám sát (NFR-05)

- CloudWatch Logs: `/aws/lambda/ingest` và `/aws/lambda/query` có log.
- Metric filter `ingest-invalid-reading` tạo metric `SKAB/Ingest`.
- Alarm `ingest-invalid-readings` chuyển `ALARM` khi có ≥ 5 reading sai trong
  5 phút. Có thể tạo lỗi bằng cách invoke trực tiếp:

```bash
echo '{"device_id": "dev-01", "ts": "2026-01-01T00:00:00Z", "metrics": {}}' > bad-reading.json
for i in 1 2 3 4 5 6; do
  aws lambda invoke --function-name ingest \
    --payload fileb://bad-reading.json out.json >/dev/null
done
rm -f bad-reading.json out.json
```

- Dashboard CloudWatch `skab-anomaly-overview` có đồ thị invocation/error và
  invalid readings.

## 8. Dọn dẹp

Dừng mọi simulator đang chạy (Ctrl+C) rồi kiểm tra không còn tiến trình mồ côi.
Xóa build local, sau đó hủy hạ tầng:

```bash
make clean
make destroy
```

Kiểm tra AWS Billing/Cost Explorer và các console IoT Core, Lambda, DynamoDB,
S3, SNS, API Gateway, CloudWatch để chắc chắn không còn tài nguyên. Xóa các
file cert trong `simulator/certs/` nếu không dùng nữa.

## 9. Ước tính chi phí cho 5 phút chạy

### Giả định

- 1 cảm biến gửi 1 reading mỗi 5 giây, tức 60 reading trong 5 phút; N cảm biến
  gửi `60N` reading. Mỗi reading nhỏ hơn 5 KB nên tính 1 message.
- Một IoT Rule với 1 action (Lambda) cho mỗi message.
- Lambda ingest cấu hình 1024 MB: 1 cold start 2 giây cho mỗi đợt chạy, các lần
  sau trung bình 0,1 giây.
- Không có bất thường trong 5 phút đầu (đoạn đầu file SKAB là vận hành bình
  thường), nên không ghi bảng `anomalies`, không publish SNS/email.
- Một người mở dashboard: 3 request API mỗi 5 giây = 36 request/5 phút.
- Log khoảng 1 KB mỗi invocation; bỏ qua lưu lượng mạng và thuế.
- Giá là giá niêm yết theo region `ap-southeast-2`, chưa trừ Free Tier, lấy ngày 06/12/2026.
  Nguồn đơn giá ở mục 10. Nếu tài khoản còn Free Tier, phần lớn hoặc toàn bộ
  chi phí này có thể bằng 0; đối chiếu hạn mức tại
  <https://aws.amazon.com/free/>.

### Đơn giá chính (USD, ap-southeast-2)

| Dịch vụ | Đơn vị | Đơn giá |
|---|---|---|
| IoT Core connectivity | phút kết nối | 0,000000096 |
| IoT Core messaging | message | 0,00000084 |
| IoT Rules triggered | rule | 0,00000018 |
| IoT Actions executed | action | 0,00000018 |
| Lambda request | request | 0,00000020 |
| Lambda duration | GB-giây | 0,0000133334 |
| DynamoDB ghi on-demand | WRU | 0,00000071 |
| DynamoDB đọc on-demand | RRU | 0,0000001425 |
| S3 request PUT/COPY/POST/LIST | request | 0,0000055 |
| S3 request GET | request | 0,00000044 |
| API Gateway REST | request | 0,00000189 |
| SNS publish / email | request / email | 0,0000005 / 0,00002 |
| CloudWatch Logs ingest | GB | 0,67 |
| CloudWatch alarm | alarm-tháng | 0,10 (10 alarm đầu miễn phí) |
| CloudWatch dashboard | dashboard-tháng | 3 dashboard đầu miễn phí |
| AWS Budgets | budget | miễn phí cho giám sát và thông báo |
| CloudFront | request + data transfer | < 0,00001 cho một phiên xem dashboard (xem ghi chú dưới bảng) |

### Chi phí theo số cảm biến

| Khoản mục | 1 cảm biến | 10 cảm biến |
|---|---:|---:|
| IoT Core connectivity | 0,00000048 | 0,00000480 |
| IoT Core messaging | 0,00005040 | 0,00050400 |
| IoT Rules + actions | 0,00002160 | 0,00021600 |
| Lambda request (ingest) | 0,00001200 | 0,00012000 |
| Lambda duration (ingest) | 0,00010533 | 0,00082534 |
| DynamoDB ghi (2 WRU/reading) | 0,00008520 | 0,00085200 |
| S3 PUT raw | 0,00033000 | 0,00330000 |
| CloudWatch Logs ingest | 0,00006586 | 0,00043635 |
| **Cộng (không mở dashboard)** | **0,00067088** | **0,00625848** |
| Dashboard (1 người xem) | 0,00008637 | 0,00008637 |
| **Tổng (có 1 dashboard)** | **0,00075725** | **0,00634485** |

Đơn vị là USD (quy đổi 1 USD = 1 credit). Như vậy 5 phút chạy 1 cảm biến tốn
khoảng 0,0008 credit, chạy toàn bộ 10 cảm biến khoảng 0,006 credit — dưới
1 cent trong cả hai trường hợp. Nếu có bất thường trong 5 phút đó, mỗi bất
thường thêm 1 WRU DynamoDB và 1 email SNS (~0,000021 USD/email).

Các khoản không nằm trong bảng: upload model 1 lần (vài request S3, dưới
0,0001 USD), lưu trữ S3/DynamoDB trong thời gian demo (dưới 0,0001 USD), và
thời gian chạy `make train` trên máy local (không tốn phí AWS). Dashboard tĩnh
được phục vụ qua CloudFront (xem giá tại
https://aws.amazon.com/cloudfront/pricing/): một phiên xem chỉ tải khoảng
15 KB static files, nên chi phí request/data transfer dưới 0,00001 USD; API
Gateway đã tính riêng ở bảng trên vì trình duyệt gọi trực tiếp API.

## 10. Nguồn giá

Đơn giá ở mục 9 được lấy trực tiếp từ AWS Price List cho region
`ap-southeast-2`, truy cập ngày 06/12/2026:

1. AWS Lambda: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSLambda/current/ap-southeast-2/index.json
2. Amazon S3: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/current/ap-southeast-2/index.json
3. Amazon DynamoDB: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonDynamoDB/current/ap-southeast-2/index.json
4. Amazon SNS: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonSNS/current/ap-southeast-2/index.json
5. Amazon API Gateway: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonApiGateway/current/ap-southeast-2/index.json
6. Amazon CloudWatch: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCloudWatch/current/ap-southeast-2/index.json
7. AWS IoT Core: https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSIoT/current/ap-southeast-2/index.json
8. AWS Budgets (giám sát và thông báo miễn phí): https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/
9. Hạn mức AWS Free Tier: https://aws.amazon.com/free/
10. Amazon CloudFront (giá request/data transfer): https://aws.amazon.com/cloudfront/pricing/

Riêng giá email SNS lấy theo bảng giá SNS công bố cho thông báo
Email/Email-JSON: https://aws.amazon.com/sns/pricing/ (0,00002 USD/email).

Giá có thể thay đổi theo thời gian. Trước khi chạy thật, kiểm tra lại bằng
[AWS Pricing Calculator](https://calculator.aws/) hoặc trang giá từng dịch vụ.
