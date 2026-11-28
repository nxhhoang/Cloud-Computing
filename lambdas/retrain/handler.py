"""Lambda retrain: periodic retraining (FR-12).

Invoked by Step Functions on an EventBridge schedule (iac/modules/schedule).
Detailed flow: report/image/arch/seq-retrain.pdf

Design decision (docs/DECISIONS.md #8): inside the serverless system there is no
labeled evaluation set (labels only exist in the SKAB dataset on the local
machine), so the retrain loop uses the readings already processed in DynamoDB:
readings labeled by the current model (pseudo-labels) form the shared evaluation
set for both the old and the new model - ensuring a like-for-like comparison for
"only replace the model if F1 does not get worse".

Flow (seq-retrain.pdf):
    1. Scan the readings table (up to MAX_ROWS)
    2. Train a new Isolation Forest on the label=normal portion
    3. Evaluate F1 for both old and new models on the same pseudo-labeled set
    4. If F1_new >= F1_old -> PUT model-{version+1}.joblib + latest.json; otherwise keep the old one
    5. Publish the custom f1_score metric to CloudWatch
"""

import io
import json
import logging
import os
from decimal import Decimal
from datetime import datetime, timezone

import boto3
import numpy as np

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE_READINGS = os.environ.get("TABLE_READINGS", "readings")
MODEL_BUCKET = os.environ.get("MODEL_BUCKET", "")
MAX_ROWS = int(os.environ.get("MAX_ROWS", "50000"))
CHANNELS = [
    "Accelerometer1RMS",
    "Accelerometer2RMS",
    "Current",
    "Pressure",
    "Temperature",
    "Thermocouple",
    "Voltage",
    "RateRMS",
]

# Lambda runtime always sets AWS_REGION; the fallback is only for local testing
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

dynamodb = boto3.resource("dynamodb", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)
cloudwatch = boto3.client("cloudwatch", region_name=REGION)


def should_replace(f1_new: float, f1_old: float) -> bool:
    """FR-12: only replace the model if F1 does not get worse (>= allows ties)."""
    return f1_new >= f1_old


def _to_float(value):
    return float(value) if isinstance(value, (int, float, Decimal)) else None


def scan_readings() -> list:
    """Paginated scan of the readings table; each item is a dict {metrics, label}."""
    table = dynamodb.Table(TABLE_READINGS)
    rows = []
    last_key = None
    while len(rows) < MAX_ROWS:
        kwargs = {"Limit": min(1000, MAX_ROWS - len(rows))}
        if last_key:
            kwargs["ExclusiveStartKey"] = last_key
        result = table.scan(**kwargs)
        for item in result.get("Items", []):
            metrics = item.get("metrics") or {}
            vector = [_to_float(metrics.get(c)) for c in CHANNELS]
            if all(v is not None for v in vector):
                rows.append({
                    "vector": vector,
                    "label": 1 if item.get("label") == "anomaly" else 0,
                })
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break
    return rows


def train_new_model(rows: list) -> dict:
    """Train an Isolation Forest on the normal portion; returns a bundle following
    the shared model contract with the ingest Lambda (see lambdas/ingest/handler.py)."""
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import StandardScaler

    x = np.array([r["vector"] for r in rows])
    y = np.array([r["label"] for r in rows])

    # learn only on "normal" data (one-class semi-supervised)
    x_train = x[y == 0]
    scaler = StandardScaler().fit(x_train)
    model = IsolationForest(n_estimators=100, random_state=42).fit(scaler.transform(x_train))

    # score threshold = the (1 - anomaly ratio) quantile of the training data itself
    train_scores = -model.score_samples(scaler.transform(x_train))
    contamination = max(float((y == 1).mean()), 0.01)
    if_threshold = float(np.quantile(train_scores, 1 - contamination))

    return {
        "model": model,
        "scaler": scaler,
        "channels": CHANNELS,
        "mean": x_train.mean(axis=0),
        "sigma": x_train.std(axis=0),
        "if_threshold": if_threshold,
        "z_threshold": 3.0,
        "trained_at": datetime.now(timezone.utc).isoformat(),
    }


def evaluate_f1(bundle: dict, rows: list) -> float:
    """F1 on the pseudo-labeled set (labels assigned by the current model)."""
    from sklearn.metrics import f1_score

    x = np.array([r["vector"] for r in rows])
    y = np.array([r["label"] for r in rows])

    scaler = bundle["scaler"]
    model = bundle["model"]
    scores = -model.score_samples(scaler.transform(x))
    y_pred = (scores >= bundle["if_threshold"]).astype(int)
    return float(f1_score(y, y_pred, zero_division=0))


def handler(event, context):
    """Run one retrain cycle; the result is captured by Step Functions."""
    rows = scan_readings()
    if len(rows) < 100:
        result = {"replaced": False, "reason": "not enough data", "rows": len(rows)}
        logger.info("Retrain skipped: %s", result)
        return result

    logger.info("Retraining with %d readings (%d anomalies)", len(rows),
                sum(r["label"] for r in rows))

    # 1. Read the current model metadata (version, previous F1)
    version = 0
    f1_old = 0.0
    try:
        pointer = s3.get_object(Bucket=MODEL_BUCKET, Key="latest.json")
        version = json.loads(pointer["Body"].read())["version"]
        old_obj = s3.get_object(Bucket=MODEL_BUCKET, Key=f"model-{version}.joblib")
        import joblib

        old_bundle = joblib.load(io.BytesIO(old_obj["Body"].read()))
        f1_old = evaluate_f1(old_bundle, rows)
    except s3.exceptions.NoSuchKey:
        logger.info("No model on S3 yet - first retrain cycle will create version 1")

    # 2. Train + evaluate on the SAME pseudo-labeled set
    new_bundle = train_new_model(rows)
    f1_new = evaluate_f1(new_bundle, rows)
    replaced = should_replace(f1_new, f1_old)

    # 3. Only replace when F1 does not get worse (FR-12)
    if replaced:
        import joblib

        new_version = version + 1
        buf = io.BytesIO()
        joblib.dump(new_bundle, buf)

        s3.put_object(
            Bucket=MODEL_BUCKET,
            Key=f"model-{new_version}.joblib",
            Body=buf.getvalue(),
            ContentType="application/octet-stream",
        )
        # latest pointer for the ingest Lambda to read on its next cold start
        s3.put_object(
            Bucket=MODEL_BUCKET,
            Key="latest.json",
            Body=json.dumps({
                "version": new_version,
                "f1": round(f1_new, 4),
                "rows": len(rows),
                "trained_at": new_bundle["trained_at"],
            }),
            ContentType="application/json",
        )
        logger.info("New model version %d (F1 %.4f >= %.4f)", new_version, f1_new, f1_old)
    else:
        logger.info("Keeping old model: new F1 %.4f < %.4f", f1_new, f1_old)

    # 4. Publish the custom f1_score metric to CloudWatch (NFR-05)
    try:
        cloudwatch.put_metric_data(
            Namespace="SKAB/Retrain",
            MetricData=[{
                "MetricName": "f1_score",
                "Value": f1_new,
                "Unit": "None",
            }],
        )
    except Exception:
        logger.exception("Failed to publish the f1_score metric")

    return {
        "replaced": replaced,
        "version": version + 1 if replaced else version,
        "f1_new": round(f1_new, 4),
        "f1_old": round(f1_old, 4),
        "rows": len(rows),
    }
