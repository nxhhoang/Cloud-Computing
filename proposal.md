# SRS – Serverless IoT Anomaly Detection trên AWS

## 1. Giới thiệu

### 1.1 Mục đích

Tài liệu mô tả yêu cầu phần mềm cho hệ thống phát hiện bất thường dữ liệu cảm biến trên AWS serverless. 

### 1.2 Phạm vi

Hệ thống nhận dữ liệu cảm biến từ thiết bị giả lập, lưu trữ trên cloud, dùng mô hình ML phát hiện bất thường, gửi cảnh báo và hiển thị kết quả trên web dashboard. Toàn bộ thành phần chạy trên AWS, không cần phần cứng thật.

### 1.3 Thuật ngữ

| Thuật ngữ | Ý nghĩa |
| --- | --- |
| Reading | Một bản ghi số đo gửi từ một thiết bị tại một thời điểm |
| Anomaly | Reading được mô hình đánh giá là bất thường |
| Simulator | Chương trình Python giả lập thiết bị edge |
| DLQ | Dead-letter queue, hàng đợi chứa message xử lý lỗi |
| IaC | Infrastructure as Code (Terraform hoặc AWS CDK) |
| Hybrid detection | Kết hợp luật ngưỡng và điểm số từ mô hình ML |

## 2. Mô tả tổng quan

### 2.1 Luồng hệ thống

Simulator (hoặc thiết bị thật) → AWS IoT Core → IoT Rule → Lambda (kiểm tra, phát hiện bất thường) → DynamoDB, S3 → SNS (cảnh báo) → API Gateway (REST và WebSocket) → Dashboard (có Cognito). 

Vòng huấn luyện lại chạy riêng: 
EventBridge → Step Functions → huấn luyện → đánh giá → cập nhật mô hình trên S3.

### 2.2 Người dùng

| Vai trò | Mô tả |
| --- | --- |
| Người vận hành | Xem dữ liệu, bất thường và nhận cảnh báo qua email |
| Nhà phát triển | Triển khai hạ tầng, chạy simulator, huấn luyện mô hình |

### 2.3 Ràng buộc và giả định

- **Bắt buộc dùng cloud:** toàn bộ pipeline chạy trên AWS.
- Chi phí nằm trong Free Tier hoặc ngân sách nhỏ, có budget alert.
- Dữ liệu lấy từ dataset SKAB (Skoltech Anomaly Benchmark, trên Kaggle), không dùng kit ở lab.
- Một mô hình chính, một dataset chính (SKAB).

### 2.4 Dataset SKAB

SKAB (Skoltech Anomaly Benchmark) là dữ liệu đa biến từ testbed bơm nước tuần hoàn, gồm 35 file CSV; mỗi file là một thí nghiệm độc lập chứa một bất thường có nhãn. Hệ thống dùng 8 kênh cảm biến và cột `anomaly` làm nhãn.

| Thành phần | Cách dùng trong hệ thống |
| --- | --- |
| 8 kênh cảm biến | Accelerometer1RMS, Accelerometer2RMS, Current, Pressure, Temperature, Thermocouple, Voltage, RateRMS; mặc định gửi đủ 8 kênh, có thể cấu hình ít hơn để so sánh |
| Nhãn | Cột `anomaly` (0 hoặc 1) chỉ dùng khi huấn luyện và đánh giá, không đưa vào reading gửi lên cloud; cột `changepoint` không dùng |
| Thiết bị ảo | Mỗi file CSV là một thiết bị (ví dụ dev-01 phát một file valve1, dev-02 phát một file valve2, dev-03 phát một file other) |
| Huấn luyện và đánh giá | Huấn luyện trên anomaly-free và đoạn đầu chưa có bất thường; đánh giá trên phần còn lại, gộp nhiều file để có đủ mẫu bất thường |
| Giấy phép và trích dẫn | Mô tả ghi GPL v3.0, ghi nguồn Katser và Kozitsin, SKAB, Kaggle, 2020 trong báo cáo |


## 3. Yêu cầu chức năng

| ID | Yêu cầu | Ưu tiên |
| --- | --- | --- |
| FR-01 | Simulator phát lại dataset và publish reading qua MQTT (TLS) lên IoT Core, mỗi thiết bị ảo phát lại một file SKAB, danh sách kênh cảm biến cấu hình được (mặc định đủ 8 kênh), hỗ trợ ít nhất 3 thiết bị ảo, chu kỳ cấu hình được | Must |
| FR-02 | IoT Core nhận message theo topic của từng thiết bị và IoT Rule chuyển sang Lambda | Must |
| FR-03 | Lambda kiểm tra định dạng reading (trường bắt buộc, kiểu dữ liệu); reading sai được ghi log và lưu riêng, không làm dừng pipeline | Must |
| FR-04 | Lưu reading gần đây vào DynamoDB và lưu dữ liệu thô vào S3 | Must |
| FR-05 | Với mỗi reading hợp lệ, hệ thống tính điểm bất thường bằng mô hình đã huấn luyện (ví dụ Isolation Forest hoặc T-squared + Q dựa trên PCA; trên leaderboard SKAB bài outlier, Isolation Forest đạt F1 khoảng 0,40 nên cần tinh chỉnh tham số) chạy trong Lambda và gán nhãn normal hoặc anomaly | Must |
| FR-06 | Lưu sự kiện bất thường (thiết bị, thời điểm, điểm số) vào DynamoDB | Must |
| FR-07 | Khi có bất thường, gửi cảnh báo email qua SNS gồm thiết bị, thời điểm và điểm số | Must |
| FR-08 | Cung cấp REST API: lấy reading mới nhất, lấy lịch sử theo thiết bị và khoảng thời gian, lấy danh sách bất thường | Must |
| FR-09 | Dashboard hiển thị biểu đồ theo thời gian, đánh dấu điểm bất thường, danh sách bất thường gần đây và trạng thái từng thiết bị | Must |
| FR-10 | Script huấn luyện offline tạo mô hình từ dataset, lưu vào S3 và báo cáo precision, recall, F1 (nhãn lấy từ cột anomaly của SKAB; huấn luyện trên anomaly-free và đoạn đầu chưa có bất thường của các file thí nghiệm, đánh giá trên phần còn lại) so với baseline ngưỡng cố định | Must |
| FR-11 | Toàn bộ hạ tầng triển khai và xóa được bằng IaC | Must |
| FR-12 | Huấn luyện lại định kỳ bằng EventBridge và Step Functions, lưu phiên bản mô hình, chỉ thay mô hình khi chỉ số đánh giá không tồi đi | Could |
| FR-13 | Dự báo ngắn hạn cho một metric và hiển thị trên dashboard | Could |

### Định dạng reading

```json
{
  "device_id": "dev-01",
  "ts": "2026-10-09T10:00:00Z",
  "metrics": { "Accelerometer1RMS": 0.027, "Accelerometer2RMS": 0.040, "Current": 1.6, "Pressure": 0.05, "Temperature": 70.3, "Thermocouple": 25.1, "Voltage": 219.6, "RateRMS": 32.1 }
}
```

## 4. Yêu cầu phi chức năng

| ID | Loại | Yêu cầu |
| --- | --- | --- |
| NFR-01 | Hiệu năng | Từ lúc publish đến lúc có kết quả bất thường và hiển thị trên dashboard không quá 10 giây (mục tiêu) |
| NFR-02 | Quy mô | Xử lý ít nhất 10 thiết bị ảo, mỗi thiết bị 1 reading mỗi 5 giây (thiết bị thừa dùng lại file SKAB với độ lệch thời gian khác nhau), không mất dữ liệu |
| NFR-03 | Bảo mật | Kết nối MQTT dùng TLS và chứng chỉ thiết bị; IAM theo nguyên tắc least privilege; không đưa khóa hay bí mật vào mã nguồn |
| NFR-04 | Chi phí | Có budget alert; tài nguyên xóa được sau demo; ưu tiên dịch vụ serverless tính theo mức dùng |
| NFR-05 | Quan sát | Log của Lambda và IoT Core xem được trên **CloudWatch** |
| NFR-06 | Bảo trì | Mã nguồn có README hướng dẫn triển khai, chạy simulator và huấn luyện mô hình |
| NFR-07 | Độ tin cậy | Lỗi của một reading không làm hỏng các reading khác |

## 5. Yêu cầu về cloud

| Nhu cầu | Dịch vụ AWS |
| --- | --- |
| Thu nhận dữ liệu thiết bị | AWS IoT Core (MQTT, IoT Rules) |
| Xử lý, chấm điểm bất thường | AWS Lambda |
| Lưu dữ liệu gần đây và sự kiện bất thường | Amazon DynamoDB |
| Lưu dữ liệu thô và mô hình | Amazon S3 |
| Cảnh báo | Amazon SNS |
| API cho dashboard | Amazon API Gateway + Lambda |
| Host dashboard | S3 (static hosting), có thể thêm CloudFront |
| Log và giám sát cơ bản | Amazon CloudWatch |
| Quyền truy cập | AWS IAM |
| Triển khai hạ tầng | Terraform hoặc AWS CDK |

## 6. Tiêu chí nghiệm thu

- Chạy simulator thì dữ liệu xuất hiện trên dashboard trong vòng 10 giây.
- Phát lại một file SKAB có bất thường (hoặc chèn thêm một spike) thì hệ thống gắn nhãn đúng và gửi email cảnh báo.
- Báo cáo đánh giá cho thấy kết quả của mô hình so với baseline ngưỡng cố định.
- Triển khai và xóa toàn bộ hạ tầng bằng IaC thành công.

## 7. Ngoài phạm vi (bản Core)

Đăng nhập và phân quyền người dùng, quản lý thiết bị, cấu hình ngưỡng, huấn luyện lại tự động, dự báo, CI/CD, thiết bị thật, đẩy dữ liệu thời gian thực qua WebSocket. Các mục này nằm trong bản mở rộng.