#!/usr/bin/env bash
# Tai dataset SKAB tu Kaggle ve data/SKAB/ (repo khong commit dataset).
# Dieu kien: da cai Kaggle CLI (pip install kaggle) va dat kaggle.json
# (API token) tai ~/.kaggle/ -- xem https://www.kaggle.com/settings -> Create New Token.
set -euo pipefail
cd "$(dirname "$0")/.."

command -v kaggle >/dev/null 2>&1 || {
  echo "LOI: chua cai Kaggle CLI. Chay: pip install kaggle"
  echo "     va dat kaggle.json vao ~/.kaggle/ (permissions 600)."
  exit 1
}

mkdir -p data/SKAB
echo "Dang tai SKAB tu Kaggle..."
kaggle datasets download -d yuriykatser/skoltech-anomaly-benchmark-skab \
  -p data/SKAB --unzip

echo "Kiem tra cau truc..."
for d in anomaly-free valve1 valve2 other; do
  if [ ! -d "data/SKAB/$d" ]; then
    echo "CANH BAO: khong thay data/SKAB/$d -- kiem tra ket qua giai nen."
    exit 1
  fi
done

echo "OK: dataset nam tai data/SKAB/ (4 nhom, 35 file CSV, ~5 MB)."
echo "Ghi nho nguon khi trich dan: Katser & Kozitsin, SKAB, Kaggle, 2020 (GPL v3.0)."
