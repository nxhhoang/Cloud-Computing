"""Ingest Lambda: validate, anomaly-score, store, and alert on sensor readings.

The event is the MQTT message payload (reading JSON) forwarded by the IoT
Rule ``SELECT * FROM 'device/+/reading'``.

Model artifact contract on the S3 model bucket:

- ``latest.json``: ``{"version": <int>}``, a pointer to the current version.
- ``model-{version}.joblib``: a dict with keys ``model`` (fitted IsolationForest),
  ``scaler`` (fitted StandardScaler), ``channels`` (input order of the 8 sensor
  channels), ``mean`` and ``sigma`` (per-channel statistics for the k-sigma rule),
  ``if_threshold`` (IF score threshold in [0, 1]), ``z_threshold`` (number of
  sigmas, default 3.0) and ``trained_at``.

The final score lies in [0, 1]; higher means further from the normal operating
mode. A reading is labeled "anomaly" when the normalized Isolation Forest score
reaches ``if_threshold`` or any channel crosses the k-sigma band (hybrid
detection).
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

# Set by Terraform (iac/modules/lambda)
TABLE_READINGS = os.environ.get("TABLE_READINGS", "readings")
TABLE_ANOMALIES = os.environ.get("TABLE_ANOMALIES", "anomalies")
TABLE_DEVICES = os.environ.get("TABLE_DEVICES", "devices")
RAW_BUCKET = os.environ.get("RAW_BUCKET", "")
MODEL_BUCKET = os.environ.get("MODEL_BUCKET", "")
ALERT_TOPIC_ARN = os.environ.get("ALERT_TOPIC_ARN", "")
TTL_DAYS = int(os.environ.get("TTL_DAYS", "7"))  # readings expire after this many days

# The Lambda runtime always sets AWS_REGION; the fallback is only for local testing
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

dynamodb = boto3.resource("dynamodb", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)
sns = boto3.client("sns", region_name=REGION)

# Container-global model cache so later invocations skip the S3 load
_MODEL = None


def _load_model():
    """Load the model bundle from S3 on cold start and cache it in memory.

    Returns
    -------
    dict
        The model bundle described in the module docstring.

    """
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


def _parse_ts(ts):
    """Parse an ISO-8601 timestamp.

    Parameters
    ----------
    ts : str
        Timestamp string, with or without the ``Z`` suffix.

    Returns
    -------
    datetime.datetime
        Timezone-aware datetime in UTC.

    """
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def validate_reading(reading):
    """Check the reading schema.

    Parameters
    ----------
    reading : dict
        Raw MQTT payload.

    Returns
    -------
    bool
        True when ``device_id`` is a safe identifier, ``ts`` parses as
        ISO-8601, and ``metrics`` contains all 8 channels as numbers.

    """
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


def score_reading(reading, bundle):
    """Compute the anomaly score using Isolation Forest plus the k-sigma rule.

    Parameters
    ----------
    reading : dict
        A validated reading.
    bundle : dict
        Model bundle (see the module docstring).

    Returns
    -------
    tuple of (float, str)
        The score in [0, 1] and the label ``"anomaly"`` or ``"normal"``.

    """
    channels = bundle["channels"]
    x = np.array([[reading["metrics"][c] for c in channels]], dtype=float)

    # Isolation Forest score: -score_samples >= 0, higher = more anomalous
    if_raw = float(-bundle["model"].score_samples(bundle["scaler"].transform(x))[0])
    s_if = min(max(if_raw, 0.0), 1.0)

    # k-sigma rule on each channel; the more sigmas away, the higher the score
    mean = np.asarray(bundle["mean"], dtype=float)
    sigma = np.maximum(np.asarray(bundle["sigma"], dtype=float), 1e-12)
    z = np.abs(x[0] - mean) / sigma
    z_max = float(z.max())
    s_z = min(z_max / (2.0 * float(bundle["z_threshold"])), 1.0)

    score = max(s_if, s_z)
    is_anomaly = s_if >= float(bundle["if_threshold"]) or z_max > float(bundle["z_threshold"])
    return score, ("anomaly" if is_anomaly else "normal")


def _to_decimal(value):
    """Convert a Python number to Decimal, the numeric type boto3 accepts.

    Parameters
    ----------
    value : int or float
        Number to convert.

    Returns
    -------
    decimal.Decimal

    """
    return Decimal(str(value))


def _quarantine(reading):
    """Store a malformed reading under ``quarantine/`` on S3 for inspection."""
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
    """Process a single reading: validate, store raw, score, persist, alert.

    Parameters
    ----------
    event : dict
        MQTT message payload (the reading JSON).
    context : object
        Lambda context (unused).

    Returns
    -------
    dict
        Response with the resulting label and score.

    Raises
    ------
    Exception
        Re-raised on AWS SDK failures so Lambda retries the event and,
        once retries are exhausted, routes it to the SQS DLQ.

    """
    try:
        # 1. Validate the format
        if not validate_reading(event):
            logger.warning("Invalid reading: %s", json.dumps(event, default=str)[:500])
            _quarantine(event)
            return {"statusCode": 200, "body": json.dumps({"status": "quarantined"})}

        device_id = event["device_id"]
        ts = event["ts"]
        ts_dt = _parse_ts(ts)

        # 2. Store the raw copy on S3
        s3.put_object(
            Bucket=RAW_BUCKET,
            Key=f"raw/{device_id}/{ts_dt:%Y/%m/%d}/{ts}.json",
            Body=json.dumps(event),
            ContentType="application/json",
        )

        # 3. Score the reading
        bundle = _load_model()
        score, label = score_reading(event, bundle)

        # 4. Persist the reading with a TTL; sent_at is optional metadata
        #    used for latency measurements
        metrics_ddb = {k: _to_decimal(v) for k, v in event["metrics"].items()}
        item = {
            "device_id": device_id,
            "ts": ts,
            "metrics": metrics_ddb,
            "score": _to_decimal(round(score, 4)),
            "label": label,
            "ttl": int(time.time()) + TTL_DAYS * 86400,
        }
        if isinstance(event.get("sent_at"), str):
            item["sent_at"] = event["sent_at"]

        table_readings = dynamodb.Table(TABLE_READINGS)
        table_readings.put_item(Item=item)

        # Upsert device status for the dashboard
        table_devices = dynamodb.Table(TABLE_DEVICES)
        table_devices.update_item(
            Key={"device_id": device_id},
            UpdateExpression="SET last_seen = :ts, #s = :st",
            ExpressionAttributeNames={"#s": "status"},
            ExpressionAttributeValues={":ts": ts, ":st": "online"},
        )

        # 5. On an anomaly, persist the event and publish the alert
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
        logger.exception("Failed to process reading: %s", json.dumps(event, default=str)[:500])
        raise
