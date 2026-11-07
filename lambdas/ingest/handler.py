"""Lambda ingest: kiem tra, cham diem bat thuong, luu tru, canh bao (FR-03..FR-07).

Event: message MQTT (reading JSON) do IoT Rule chuyen tiep.
Xem lu chi tiet: report/image/arch/seq-ingest.pdf
"""

import json
import os

REQUIRED_CHANNELS = [
    "Accelerometer1RMS",
    "Accelerometer2RMS",
    "Current",
    "Pressure",
    "Temperature",
    "Thermocouple",
    "Voltage",
    "RateRMS",
]

# TODO: khoi tao client boto3 (dynamodb, s3, sns) + cache model toan cuc
#   - MODEL_BUCKET lay tu bien moi truong
#   - lan dau (cold start): tai model-*.joblib tu S3 va giu trong bien global


def validate_reading(reading: dict) -> bool:
    """Kiem tra schema: device_id, ts ISO-8601, 8 kenh la so (FR-03)."""
    # TODO:
    #   - du truong device_id (str), ts (ISO-8601)
    #   - metrics chua du REQUIRED_CHANNELS, gia tri deu la number
    #   - tra False neu khong hop le
    raise NotImplementedError


def score_reading(reading: dict) -> float:
    """Tinh diem bat thuong: Isolation Forest + luat nguong (FR-05).

    TODO: hybrid detection nhu report/text/tech-stack.tex
    """
    raise NotImplementedError


def handler(event, context):
    # TODO (theo seq-ingest.pdf):
    #   1. validate_reading(event):
    #        - sai -> log CloudWatch + PUT vao prefix quarantine/ tren S3, return
    #   2. PUT ban tho reading vao raw/ tren S3 (FR-04)
    #   3. score = score_reading(event)
    #   4. PutItem bang readings (PK=device_id, SK=ts, score, label, TTL 7 ngay)
    #   5. neu label == "anomaly":
    #        - PutItem bang anomalies (FR-06)
    #        - sns.publish {device, ts, score} (FR-07)
    #   6. loi AWS SDK -> retry/exception, khong lam dut pipeline (NFR-07)
    return {"statusCode": 200, "body": json.dumps({"status": "ok"})}
