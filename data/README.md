# Dataset SKAB

Thư mục này chứa dataset **SKAB (Skoltech Anomaly Benchmark)** — **KHÔNG được commit
vào repo** (đã có trong `.gitignore`) vì:

- Dữ liệu tải được miễn phí từ Kaggle, dung lượng 5 MB;
- Tôn trọng giấy phép GPL v3.0 của dataset: phân phối lại cần kèm giấy phép,
  an toàn hơn là dùng script tái tạo từ nguồn chính thức.

## Cách tải

```bash
./scripts/fetch_skab.sh
```

Hoặc thủ công:

1. Cài Kaggle CLI: `pip install kaggle`
2. Lấy API token từ https://www.kaggle.com/settings → *Create New Token*,
   đặt `kaggle.json` vào `~/.kaggle/` (chmod 600)
3. Chạy:
   ```bash
   kaggle datasets download -d yuriykatser/skoltech-anomaly-benchmark-skab -p data/SKAB --unzip
   ```

Hoặc tải file zip trực tiếp từ trang dataset:
<https://www.kaggle.com/datasets/yuriykatser/skoltech-anomaly-benchmark-skab>
rồi giải nén vào `data/SKAB/`.

## Cấu trúc sau khi tải

```
data/SKAB/
├── anomaly-free/   # 1 file  - che do binh thuong (KHONG nhan) - tap huan luyen
├── valve1/         # 16 file - dong van dau vao bom
├── valve2/         # 4 file  - dong van dau ra bom
└── other/          # 14 file - ro ri, mat can bang rotor, cavitation, ...
```

Đối chiếu với hướng dẫn sử dụng: `data/README.md` này, báo cáo `report/` (mục dataset
SKAB) và file `SKAB.md` ở root repo.

## Nguồn & trích dẫn

- Katser Iurii D., Kozitsin Vyacheslav O., *Skoltech Anomaly Benchmark (SKAB)*,
  Kaggle, 2020. DOI: `10.34740/KAGGLE/DSV/1693952`
- Repository chính thức: <https://github.com/waico/SKAB>
- Giấy phép: **GPL v3.0**
