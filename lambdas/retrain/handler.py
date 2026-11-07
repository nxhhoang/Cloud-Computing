"""Lambda retrain: huan luyen lai dinh ky (FR-12).

Duoc Step Functions goi theo lich EventBridge.
Xem lu chi tiet: report/image/arch/seq-retrain.pdf
"""

# TODO: client boto3 s3 + sklearn


def handler(event, context):
    # TODO (theo seq-retrain.pdf):
    #   1. GET du lieu "binh thuong" tu bucket raw (label=normal)
    #   2. GET metadata model hien tai (F1, version)
    #   3. Huan luyen Isolation Forest moi
    #   4. Danh gia F1 tren tap chuan
    #   5. Neu F1_moi >= F1_cu:
    #        PUT model-{version+1}.joblib + metadata JSON len S3
    #      Nguoc lai: chi log, giu nguyen model cu
    #   6. Ghi custom metric f1_score len CloudWatch
    raise NotImplementedError
