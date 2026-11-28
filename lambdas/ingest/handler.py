"""Lambda ingest: validate, anomaly-score, store, alert (FR-03..FR-07).

Event: MQTT message (reading JSON) forwarded by the IoT Rule (SELECT * FROM 'device/+/reading').
Detailed flow: report/image/arch/seq-ingest.pdf

Model contract on S3 (model bucket):
  - latest.json            : {"version": <int>}                 - pointer to the current version
  - model-{version}.joblib : dict {model, scaler, channels, mean, sigma,
                                   if_threshold, z_threshold, trained_at}
    * model        : fitted sklearn IsolationForest
    * scaler       : fitted sklearn StandardScaler
    * channels     : input order of the 8 channels for the model
    * mean, sigma  : numpy arrays of 8 elements for the k-sigma threshold rule (baseline.py)
    * if_threshold : IF score threshold in the [0,1] domain
    * z_threshold  : number of sigmas k for the threshold rule (default 3.0)

The returned score lies in [0,1]; higher = further from the normal operating mode.
Label is "anomaly" when:
  - the normalized Isolation Forest score >= if_threshold, OR
  - any single channel crosses k-sigma (hybrid detection - report/text/tech-stack.tex).
"""

import io
import json
import logging
import os
import re
import time
from datetime import datetime, timezone
from decimal import Decimal

import boto3
import numpy as np

logger = logging.getLogger()
logger.setLevel(logging.INFO)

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

DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

# Environment variables set by Terraform (iac/modules/lambda)
TABLE_READINGS = os.environ.get("TABLE_READINGS", "readings")
TABLE_ANOMALIES = os.environ.get("TABLE_ANOMALIES", "anomalies")
TABLE_DEVICES = os.environ.get("TABLE_DEVICES", "devices")
RAW_BUCKET = os.environ.get("RAW_BUCKET", "")
MODEL_BUCKET = os.environ.get("MODEL_BUCKET", "")
ALERT_TOPIC_ARN = os.environ.get("ALERT_TOPIC_ARN", "")
TTL_DAYS = int(os.environ.get("TTL_DAYS", "7"))  # FR-04: only keep recent data

# Lambda runtime always sets AWS_REGION; the fallback is only for local testing
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

dynamodb = boto3.resource("dynamodb", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)
sns = boto3.client("sns", region_name=REGION)

# Model cache in a container-global variable (later invocations skip the S3 load)
_MODEL = None


def _load_model():
    """Load the model from S3 on the first call (cold start) and cache it - seq-ingest step 4."""
    global _MODEL
    if _MODEL is not None:
        return _MODEL

    import joblib

    pointer = s3.get_object(Bucket=MODEL_BUCKET, Key="latest.json")
    version = json.loads(pointer["Body"].read())["version"]
    obj = s3.get_object(Bucket=MODEL_BUCKET, Key=f"model-{version}.joblib")
    _MODEL = joblib.load(io.BytesIO(obj["Body"].read()))
    _MODEL.setdefault("z_threshold", 3.0)
    logger.info("Loaded model version %s (if_threshold=%.3f)", version, _MODEL["if_threshold"])
    return _MODEL


def _parse_ts(ts: str) -> datetime:
    """Parse an ISO-8601 timestamp (supports the Z suffix)."""
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def validate_reading(reading: dict) -> bool:
    """Check the schema: device_id, ISO-8601 ts, 8 numeric channels (FR-03)."""
    if not isinstance(reading, dict):
        return False
    device_id = reading.get("device_id")
    if not isinstance(device_id, str) or not DEVICE_ID_PATTERN.match(device_id):
        return False
    ts = reading.get("ts")
    if not isinstance(ts, str):
        return False
    try:
        _parse_ts(ts)
    except ValueError:
        return False
    metrics = reading.get("metrics")
    if not isinstance(metrics, dict):
        return False
    for channel in REQUIRED_CHANNELS:
        value = metrics.get(channel)
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
    return True


def score_reading(reading: dict, bundle: dict) -> tuple:
    """Compute the anomaly score: Isolation Forest + threshold rule (FR-05, hybrid).

    Returns (score: float 0..1, label: "normal" | "anomaly").
    """
    channels = bundle["channels"]
    x = np.array([[reading["metrics"][c] for c in channels]], dtype=float)

    # 1) Isolation Forest score: -score_samples >= 0, higher = more anomalous
    if_raw = float(-bundle["model"].score_samples(bundle["scaler"].transform(x))[0])
    s_if = min(max(if_raw, 0.0), 1.0)

    # 2) k-sigma threshold rule per channel (baseline.py)
    mean = np.asarray(bundle["mean"], dtype=float)
    sigma = np.maximum(np.asarray(bundle["sigma"], dtype=float), 1e-12)
    z = np.abs(x[0] - mean) / sigma
    z_max = float(z.max())
    s_z = min(z_max / (2.0 * float(bundle["z_threshold"])), 1.0)

    score = max(s_if, s_z)
    is_anomaly = s_if >= float(bundle["if_threshold"]) or z_max > float(bundle["z_threshold"])
    return score, ("anomaly" if is_anomaly else "normal")


def _to_decimal(value):
    """boto3 does not accept floats - convert to Decimal."""
    return Decimal(str(value))


def _quarantine(reading) -> None:
    """Malformed reading: log + store separately on S3, do not break the pipeline (FR-03)."""
    device_id = reading.get("device_id") if isinstance(reading, dict) else None
    ts = reading.get("ts") if isinstance(reading, dict) else None
    safe_device = device_id if isinstance(device_id, str) and DEVICE_ID_PATTERN.match(device_id) else "unknown"
    safe_ts = ts if isinstance(ts, str) and re.match(r"^[\w:.\-+]+$", ts) else datetime.now(timezone.utc).isoformat()
    key = f"quarantine/{safe_device}/{safe_ts}.json"
    s3.put_object(
        Bucket=RAW_BUCKET,
        Key=key,
        Body=json.dumps(reading, default=str),
        ContentType="application/json",
    )
    logger.warning("Malformed reading, stored at s3://%s/%s", RAW_BUCKET, key)


def handler(event, context):
    """Process 1 reading following seq-ingest.pdf.

    The event is the MQTT message payload (IoT Rule SELECT * FROM 'device/+/reading').
    """
    try:
        # 1. Validate the format (FR-03)
        if not validate_reading(event):
            logger.warning("Invalid reading: %s", json.dumps(event, default=str)[:500])
            _quarantine(event)
            return {"statusCode": 200, "body": json.dumps({"status": "quarantined"})}

        device_id = event["device_id"]
        ts = event["ts"]
        ts_dt = _parse_ts(ts)

        # 2. Store the raw copy in S3 raw (FR-04)
        s3.put_object(
            Bucket=RAW_BUCKET,
            Key=f"raw/{device_id}/{ts_dt:%Y/%m/%d}/{ts}.json",
            Body=json.dumps(event),
            ContentType="application/json",
        )

        # 3. Compute the anomaly score (FR-05)
        bundle = _load_model()
        score, label = score_reading(event, bundle)

        # 4. PutItem into the readings table (FR-04), 7-day TTL
        metrics_ddb = {k: _to_decimal(v) for k, v in event["metrics"].items()}
        table_readings = dynamodb.Table(TABLE_READINGS)
        table_readings.put_item(
            Item={
                "device_id": device_id,
                "ts": ts,
                "metrics": metrics_ddb,
                "score": _to_decimal(round(score, 4)),
                "label": label,
                "ttl": int(time.time()) + TTL_DAYS * 86400,
            }
        )

        # Upsert the devices table for dashboard status (FR-09)
        table_devices = dynamodb.Table(TABLE_DEVICES)
        table_devices.update_item(
            Key={"device_id": device_id},
            UpdateExpression="SET last_seen = :ts, #s = :st",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":ts": ts, ":st": "online"},
        )

        # 5. Anomaly: write to the anomalies table (FR-06) + SNS email (FR-07)
        if label == "anomaly":
            table_anomalies = dynamodb.Table(TABLE_ANOMALIES)
            table_anomalies.put_item(
                Item={
                    "device_id": device_id,
                    "ts": ts,
                    "score": _to_decimal(round(score, 4)),
                    "metrics": metrics_ddb,
                }
            )
            sns.publish(
                TopicArn=ALERT_TOPIC_ARN,
                Subject=f"[SKAB] Anomaly at {device_id}",
                Message=json.dumps(
                    {
                        "device": device_id,
                        "ts": ts,
                        "score": round(score, 4),
                    },
                    ensure_ascii=False,
                ),
            )

        return {"statusCode": 200, "body": json.dumps({"status": label, "score": round(score, 4)})}

    except Exception:
        # NFR-07: AWS SDK errors -> raise so Lambda retries, then routes to the DLQ
        # (aws_lambda_function_event_invoke_config on_failure = ingest-dlq)
        logger.exception("Failed to process reading: %s", json.dumps(event, default=str)[:500])
        raise
