"""Huan luyen offline: Isolation Forest + luat nguong (FR-10).

Tap huan luyen: data/SKAB/anomaly-free/anomaly-free.csv + doan dau chua co bat thuong
cua cac file thi nghiem (truoc changepoint dau tien).
Nhan anomaly KHONG duoc dua vao tap huan luyen (semi-supervised mot lop).

Chay: cd training && python train.py   (hoac make train)
"""

# TODO (theo report/text/project-overview.tex):
#   1. Doc data/SKAB/anomaly-free + doan dau cac file thi nghiem
#   2. Tien xu ly: loai glitch khoi dong (Voltage ~1V, Current ~233A),
#      chuan hoa (StandardScaler)
#   3. Huan luyen Isolation Forest; tinh chim (contamination, n_estimators)
#   4. Luu model.joblib + scaler vao training/
#   5. Goi evaluate.py de bao cao precision/recall/F1 vs baseline

if __name__ == "__main__":
    raise NotImplementedError
