#!/usr/bin/env bash
# Download the SKAB dataset from Kaggle into data/SKAB/ (the repo does not commit the dataset).
# Prerequisites: Kaggle CLI installed (pip install kaggle) and kaggle.json
# (API token) placed at ~/.kaggle/ -- see https://www.kaggle.com/settings -> Create New Token.
set -euo pipefail
cd "$(dirname "$0")/.."

command -v kaggle >/dev/null 2>&1 || {
  echo "ERROR: Kaggle CLI is not installed. Run: pip install kaggle"
  echo "       and place kaggle.json in ~/.kaggle/ (permissions 600)."
  exit 1
}

mkdir -p data/SKAB
echo "Downloading SKAB from Kaggle..."
kaggle datasets download -d yuriykatser/skoltech-anomaly-benchmark-skab \
  -p data/SKAB --unzip

echo "Checking the extracted structure..."
for d in anomaly-free valve1 valve2 other; do
  if [ ! -d "data/SKAB/$d" ]; then
    echo "WARNING: data/SKAB/$d not found -- check the unzip result."
    exit 1
  fi
done

echo "OK: dataset is at data/SKAB/ (4 groups, 35 CSV files, ~5 MB)."
echo "Remember the citation: Katser & Kozitsin, SKAB, Kaggle, 2020 (GPL v3.0)."
