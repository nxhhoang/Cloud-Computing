# SKAB - Skoltech Anomaly Benchmark

> Tài liệu tổng hợp từ việc khám phá dữ liệu tại `data/SKAB/` kết hợp thông tin từ repo chính thức [waico/SKAB](https://github.com/waico/SKAB) và trang [Kaggle](https://www.kaggle.com/datasets/yuriykatser/skoltech-anomaly-benchmark-skab). Dataset không commit vào repo — tải bằng `./scripts/fetch_skab.sh` (xem `data/README.md`).

## 1. Tổng quan

- **SKAB** (Skoltech Anomaly Benchmark) là benchmark chuẩn cho bài toán **phát hiện bất thường (anomaly detection)** trong **chuỗi thời gian đa biến (multivariate time series)**.
- Dữ liệu thu từ **giàn thử nghiệm (testbed) mô phỏng dòng tuần hoàn của nước**: một bơm nước chạy trong vòng kín, gắn các cảm biến rung động, dòng điện, áp suất, nhiệt độ...
- Phiên bản hiện tại **v0.9**: 35 file CSV (34 file có nhãn + 1 file không bất thường).
- Tác giả: Iurii D. Katser, Vyacheslav O. Kozitsin (Skoltech) — 2020. License: **GPL v3.0**. DOI: `10.34740/KAGGLE/DSV/1693952`.
- Hai bài toán chính (2 kiểu đánh dấu nhãn):
  1. **Outlier detection** — coi bất thường là các điểm đơn lẻ (cột `anomaly`).
  2. **Changepoint detection** — coi bất thường là "collective anomalies" (cột `changepoint`).

## 2. Cấu trúc thư mục

```
SKAB/                       (~5 MB, 35 file CSV, định dạng ; separator)
├── anomaly-free/           1 file  — 9.401 dòng, chế độ hoạt động bình thường, KHÔNG có nhãn
├── valve1/                 16 file — 18.154 dòng, thí nghiệm ĐÓNG van ĐẦU VÀO bơm
├── valve2/                 4 file  — 4.312 dòng, thí nghiệm ĐÓNG van ĐẦU RA (ngõ nước từ bơm)
└── other/                  14 file — 14.985 dòng, các loại bất thường khác (rò rỉ, mất cân bằng rotor, cavitation...)
```

Tổng cộng ~46.850 dòng dữ liệu. Mỗi file là **một thí nghiệm riêng** chứa **một bất thường**, tần suất lấy mẫu ~1 Hz (mỗi dòng 1 giây). Thời gian thu thập: 02/2020 – 03/2020.

## 3. Ý nghĩa các cột

| Cột | Ý nghĩa | Đơn vị |
|---|---|---|
| `datetime` | Thời điểm ghi giá trị (YYYY-MM-DD hh:mm:ss) | — |
| `Accelerometer1RMS` | Gia tốc rung động (cảm biến 1) | g |
| `Accelerometer2RMS` | Gia tốc rung động (cảm biến 2) | g |
| `Current` | Dòng điện qua motor điện | A |
| `Pressure` | Áp suất trong vòng ngắn sau bơm | Bar |
| `Temperature` | Nhiệt độ thân motor | °C |
| `Thermocouple` | Nhiệt độ chất lỏng trong vòng tuần hoàn | °C |
| `Voltage` | Điện áp trên motor điện | V |
| `Volume Flow RateRMS` | Lưu lượng tuần hoàn của chất lỏng | L/min |
| `anomaly` | 1 nếu điểm là bất thường (chỉ có ở valve1/valve2/other) | 0/1 |
| `changepoint` | 1 nếu điểm là changepoint (ranh giới collective anomaly) | 0/1 |

Lưu ý: file `anomaly-free.csv` **chỉ có 8 cột cảm biến + datetime, không có cột nhãn**. Trong tài liệu gốc repo, cột lưu lượng có tên `RateRMS` nhưng trong dữ liệu Kaggle là `Volume Flow RateRMS`.

## 4. Các nhóm thí nghiệm

### 4.1. `anomaly-free/` — dữ liệu bình thường (để huấn luyện)
- 9.401 dòng, ~2,6 giờ hoạt động không bất thường.
- Thường được dùng làm **tập huấn luyện** cho các mô hình unsupervised/semi-supervised (autoencoder, PCA, ...).
- Thống kê giá trị (đo trực tiếp từ file):

| Cột | min | max | mean |
|---|---|---|---|
| Accelerometer1RMS | 0.194 | 0.226 | 0.212 |
| Accelerometer2RMS | 0.248 | 0.280 | 0.269 |
| Current | 0.855 | 233.203 | 2.568 |
| Pressure | -1.257 | 1.366 | 0.111 |
| Temperature | 88.171 | 91.725 | 89.507 |
| Thermocouple | 26.766 | 29.522 | 28.418 |
| Voltage | 1.037 | 252.806 | 228.491 |
| Volume Flow RateRMS | 118.0 | 128.353 | 125.141 |

- **Điểm đáng chú ý khi EDA**: ngay cả trong dữ liệu "bình thường", `Current` đạt tới 233 A và `Voltage` tụt xuống ~1 V — có thể là glitch cảm biến khi khởi động bơm, cần kiểm tra bằng biểu đồ thời gian.

### 4.2. `valve1/` (16 file) và `valve2/` (4 file)
- **valve1**: đóng van tại **đầu vào** dòng chảy của bơm — 18.154 dòng, 6.309 điểm anomalous (~35%).
- **valve2**: đóng van tại **đầu ra** (ngõ nước chảy ra khỏi bơm) — 4.312 dòng, 1.517 điểm anomalous (~35%).
- Mỗi file có ~3–4 changepoints (bất thường xảy ra theo từng đợt, mô phỏng đóng/mở van nhiều lần trong 1 thí nghiệm).

### 4.3. `other/` (14 file: 9.csv, 11.csv – 23.csv) — các bất thường khác
- 14.985 dòng, 5.415 điểm anomalous (~36%).
- Theo README chính thức của repo, các thí nghiệm nhóm "other" mô phỏng các hiện tượng:
  - Rò rỉ / bổ sung chất lỏng (fluid leaks & fluid additions)
  - Mất cân bằng rotor với nhiều kiểu tiến triển: đột ngột (sharply), tuyến tính (linear), bậc thang (step), xung Dirac (dirac delta), hàm mũ (exponential)
  - Tăng lượng nước trong vòng tuần hoàn: chậm (slow) / đột ngột (sudden)
  - Xả nước khỏi bể cho tới khi xảy ra **cavitation**
  - Cấp dòng hai pha (two-phase flow) vào đầu vào bơm (cavitation)
  - Cấp nước nhiệt độ cao
- Lưu ý: repo gốc đánh số file `other/1.csv – 14.csv` còn bản Kaggle đánh số `9 – 23` (không có 10.csv), **không có mapping chính thức từng file**; chỉ có thể đoán tương ứng theo thứ tự loại bất thường. Khi làm việc nên kiểm tra trực tiếp biểu đồ từng file thay vì giả định.

## 5. Thống kê nhãn (đo thực tế trên toàn bộ file)

| Nhóm | Số file | Số dòng | Số điểm anomaly | Tỉ lệ anomaly |
|---|---|---|---|---|
| anomaly-free | 1 | 9.401 | — (không nhãn) | — |
| valve1 | 16 | 18.154 | 6.309 | 34,8% |
| valve2 | 4 | 4.312 | 1.517 | 35,2% |
| other | 14 | 14.985 | 5.415 | 36,1% |
| **Tổng** | **35** | **46.852** | **13.241** | ~35% |

- Mỗi file có từ 2–4 changepoints; độ dài file rất khác nhau (từ ~665 dòng đến ~1.326 dòng).
- Tỉ lệ anomaly khá cao (~35%) vì mỗi thí nghiệm được thiết kế có chứa bất thường — khác với dữ liệu công nghiệp thực tế (anomaly thường <1%).

## 6. Cách sử dụng tiêu chuẩn (workflow đề xuất)

1. **Huấn luyện** trên `anomaly-free/anomaly-free.csv` (mô hình học "chế độ bình thường").
2. **Kiểm thử** trên các file có nhãn (valve1, valve2, other) — đánh giá bằng F1, FAR (False Alarm Rate), MAR (Missing Alarm Rate) cho bài toán outlier; bằng NAB cho bài toán changepoint.
3. Code đọc dữ liệu:

```python
import pandas as pd

# Dữ liệu huấn luyện (không nhãn)
df_train = pd.read_csv(
    "SKAB/anomaly-free/anomaly-free.csv",
    sep=";", index_col="datetime", parse_dates=["datetime"]
)

# Dữ liệu kiểm thử (có nhãn)
df_test = pd.read_csv(
    "SKAB/valve1/0.csv",
    sep=";", index_col="datetime", parse_dates=["datetime"]
)
X_test, y_test = df_test.drop(columns=["anomaly", "changepoint"]), df_test["anomaly"]
```

4. Tham khảo [framework TSAD](https://github.com/waico/tsad) của cùng nhóm tác giả để đánh giá kết quả.

## 7. Leaderboard tham khảo (từ repo chính thức)

**Outlier detection** (F1): Conv-AE ~0.78 ≈ MSET ~0.78 > T²+Q (PCA) 0.76 > LSTM-AE 0.74 > ... > Isolation Forest 0.29.

**Changepoint detection** (NAB standard): MSCRED 32.42 > Isolation Forest 26.16 > T²+Q 25.35 > Conv-AE 23.61 > LSTM-AE 23.51 > ...

## 8. Nguồn

- Kaggle: https://www.kaggle.com/datasets/yuriykatser/skoltech-anomaly-benchmark-skab
- Repo chính thức (code, notebook, leaderboard): https://github.com/waico/SKAB
- Cấu trúc dữ liệu: https://github.com/waico/SKAB/blob/master/data/README.md
- Trích dẫn: *Katser, Iurii D. and Kozitsin, Vyacheslav O. "Skoltech Anomaly Benchmark (SKAB)" (2020), Kaggle, DOI: 10.34740/KAGGLE/DSV/1693952*
