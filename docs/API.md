# API.md — REST API của hệ thống Serverless IoT Anomaly Detection

Tất cả API được expose bởi **Amazon API Gateway** (REST API) và xử lý bởi **Lambda query**,
đọc dữ liệu từ **DynamoDB** (các bảng `readings`, `anomalies`, `devices`).

## Quy ước chung

| Mục | Giá trị |
|---|---|
| Base URL | `https://<api-id>.execute-api.<region>.amazonaws.com/<stage>` (ví dụ `/dev`) |
| Content-Type | `application/json` |
| Thời gian | ISO-8601 UTC, ví dụ `2026-10-09T10:00:00Z` |
| Phân trang | Con trỏ `next_token` (tối đa 200 item/lần) |
| CORS | Cho phép origin của dashboard (static hosting S3/CloudFront) |
| Throttling | 10 request/giây, 100 request/burst (cấu hình qua API Gateway) |
| Xác thực | Không (public-read); các phương án xác thực xem phần Hướng phát triển |

## Endpoint

### 1. GET /health

Kiểm tra sức khỏe API.

**Response 200**
```json
{ "status": "ok" }
```

### 2. GET /devices

Danh sách thiết bị kèm trạng thái. Phục vụ màn hình chính của dashboard (FR-09).

**Response 200**
```json
{
  "items": [
    {
      "device_id": "dev-01",
      "status": "online",
      "last_seen": "2026-10-09T10:00:05Z",
      "last_reading": {
        "ts": "2026-10-09T10:00:05Z",
        "score": 0.12,
        "label": "normal"
      }
    }
  ]
}
```

Ghi chú: `status = stale` khi `last_seen` cách hiện tại quá 2 chu kỳ phát (mặc định 10 giây).

### 3. GET /devices/{id}/readings/latest

Reading mới nhất của thiết bị. Dashboard dùng để cập nhật nhanh biểu đồ.

**Tham số đường dẫn**

| Tên | Kiểu | Bắt buộc | Mô tả |
|---|---|---|---|
| `id` | string | Có | Định danh thiết bị, ví dụ `dev-01` |

**Response 200**
```json
{
  "device_id": "dev-01",
  "ts": "2026-10-09T10:00:05Z",
  "metrics": {
    "Accelerometer1RMS": 0.027, "Accelerometer2RMS": 0.040,
    "Current": 1.6, "Pressure": 0.05, "Temperature": 70.3,
    "Thermocouple": 25.1, "Voltage": 219.6, "RateRMS": 32.1
  },
  "score": 0.62,
  "label": "anomaly"
}
```

**Lỗi**: `404 NOT_FOUND` nếu thiết bị chưa từng gửi reading.

### 4. GET /devices/{id}/readings

Lịch sử reading theo khoảng thời gian, phục vụ biểu đồ (FR-08).

**Tham số truy vấn**

| Tên | Kiểu | Bắt buộc | Mặc định | Mô tả |
|---|---|---|---|---|
| `from` | ISO-8601 | Không | 15 phút trước | Đầu khoảng thời gian (cách `to` tối đa 24 giờ) |
| `to` | ISO-8601 | Không | hiện tại | Cuối khoảng thời gian |
| `limit` | int | Không | 200 | Số item tối đa (1–200) |
| `next_token` | string | Không | — | Con trỏ phân trang từ response trước |

**Response 200**
```json
{
  "device_id": "dev-01",
  "items": [
    {
      "ts": "2026-10-09T10:00:00Z",
      "metrics": { "...": "..." },
      "score": 0.62,
      "label": "anomaly"
    }
  ],
  "next_token": null
}
```

**Lỗi**: `400 BAD_REQUEST` nếu timestamp sai định dạng, `from` sau `to`, khoảng thời gian quá 24 giờ, hoặc `limit` ngoài khoảng.

### 5. GET /devices/{id}/anomalies

Danh sách sự kiện bất thường theo khoảng thời gian (FR-06, FR-08).

Tham số truy vấn và cấu trúc response tương tự endpoint 4, nhưng chỉ gồm các item trong bảng
`anomalies` (thêm trường `score` và snapshot `metrics` lúc xảy ra bất thường).

**Response 200**
```json
{
  "device_id": "dev-01",
  "items": [
    {
      "ts": "2026-10-09T10:00:00Z",
      "score": 0.62,
      "metrics": { "...": "..." }
    }
  ],
  "next_token": null
}
```

## Bảng mã lỗi

| Mã | Ý nghĩa | Khi nào xảy ra |
|---|---|---|
| 400 | Tham số không hợp lệ | `from`/`to` sai định dạng hoặc khoảng cách quá 24 giờ, `limit` ngoài 1–200, `id` chứa ký tự lạ |
| 404 | Không tìm thấy | Thiết bị không tồn tại / chưa có reading |
| 429 | Vượt giới hạn | Quá throttling của API Gateway |
| 500 | Lỗi phía server | Lambda exception, DynamoDB lỗi; `request_id` trả về để tra log CloudWatch |

Mọi lỗi trả body JSON:
```json
{ "error": "invalid timestamp", "request_id": "a1b2c3..." }
```

## Ví dụ gọi API

```bash
# Lịch sử 5 phút gần nhất của dev-01
curl "https://<api-id>.execute-api.ap-southeast-1.amazonaws.com/dev/devices/dev-01/readings?from=2026-10-09T09:55:00Z"

# Danh sách bất thường của dev-02
curl "https://<api-id>.execute-api.ap-southeast-1.amazonaws.com/dev/devices/dev-02/anomalies"
```

## Hướng phát triển

- **Xác thực**: API key qua usage plan (đơn giản nhất) hoặc Amazon Cognito user pool cho từng người vận hành.
- **WebSocket API**: push reading/anomaly mới thay vì polling (giảm độ trễ hiển thị).
- **POST /devices**: đăng ký thiết bị ảo từ dashboard thay vì khai báo trong IaC.
- **GET /models**: trạng thái phiên bản mô hình đang dùng (F1, ngày huấn luyện) từ metadata trên S3.
