"""Retrain Lambda: periodically retrain the Isolation Forest model.

Invoked by the Step Functions state machine on an EventBridge schedule
(iac/modules/schedule).

Because the serverless pipeline has no labeled evaluation set (labels exist
only in the local SKAB dataset and are never uploaded), the retrain loop uses
readings already processed in DynamoDB: readings labeled by the current model
(pseudo-labels) form the shared evaluation set for both the old and the new
model, which makes the "only replace the model if F1 does not get worse"
comparison like-for-like.

Flow of one invocation:

1. Scan the readings table (up to MAX_ROWS).
2. Train a new Isolation Forest on the label=normal portion.
3. Evaluate F1 for both old and new models on the same pseudo-labeled set.
4. If F1_new >= F1_old, write ``model-{version+1}.joblib`` and update
   ``latest.json``; otherwise keep the old model.
5. Publish the custom ``f1_score`` metric to CloudWatch.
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

# The Lambda runtime always sets AWS_REGION; the fallback is only for local testing
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

dynamodb = boto3.resource("dynamodb", region_name=REGION)
s3 = boto3.client("s3", region_name=REGION)
cloudwatch = boto3.client("cloudwatch", region_name=REGION)


def should_replace(f1_new, f1_old):
    """Decide whether the new model should replace the current one.

    Parameters
    ----------
    f1_new : float
        F1 of the newly trained model.
    f1_old : float
        F1 of the current model.

    Returns
    -------
    bool
        True when ``f1_new >= f1_old`` (ties are allowed).

    """
    return f1_new >= f1_old


def _to_float(value):
    """Convert a DynamoDB number to float, or None if not numeric."""
    return float(value) if isinstance(value, (int, float, Decimal)) else None


def scan_readings():
    """Scan the readings table and convert items to feature vectors.

    Returns
    -------
    list of dict
        Each item has a ``vector`` (list of 8 floats, in CHANNELS order)
        and a binary ``label`` (1 = anomaly, 0 = normal). Items with
        missing or non-numeric channels are skipped.

    """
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


def train_new_model(rows):
    """Train a new Isolation Forest on the normal portion of the data.

    Parameters
    ----------
    rows : list of dict
        Output of :func:`scan_readings`.

    Returns
    -------
    dict
        A model bundle following the ingest Lambda's contract (see the
        module docstring of lambdas/ingest/handler.py).

    """
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import StandardScaler

    x = np.array([r["vector"] for r in rows])
    y = np.array([r["label"] for r in rows])

    # One-class setting: learn only on normal data
    x_train = x[y == 0]
    scaler = StandardScaler().fit(x_train)
    model = IsolationForest(n_estimators=100, random_state=42).fit(scaler.transform(x_train))

    # Threshold at the (1 - anomaly ratio) quantile of the training scores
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


def evaluate_f1(bundle, rows):
    """Evaluate the F1 of a model bundle against pseudo-labels.

    Parameters
    ----------
    bundle : dict
        Model bundle (fitted model, scaler, threshold).
    rows : list of dict
        Output of :func:`scan_readings`.

    Returns
    -------
    float
        F1 score; 0.0 when the set has no positives.

    """
    from sklearn.metrics import f1_score

    x = np.array([r["vector"] for r in rows])
    y = np.array([r["label"] for r in rows])

    scaler = bundle["scaler"]
    model = bundle["model"]
    scores = -model.score_samples(scaler.transform(x))
    y_pred = (scores >= bundle["if_threshold"]).astype(int)
    return float(f1_score(y, y_pred, zero_division=0))


def handler(event, context):
    """Run one retrain cycle; the result is captured by Step Functions.

    Parameters
    ----------
    event : dict
        Step Functions payload (unused).
    context : object
        Lambda context (unused).

    Returns
    -------
    dict
        Summary with ``replaced``, ``version``, ``f1_new``, ``f1_old`` and
        ``rows``; or ``{"replaced": False, "reason": "not enough data"}``
        when there is insufficient data.

    """
    rows = scan_readings()
    if len(rows) < 100:
        result = {"replaced": False, "reason": "not enough data", "rows": len(rows)}
        logger.info("Retrain skipped: %s", result)
        return result

    logger.info("Retraining with %d readings (%d anomalies)", len(rows),
                sum(r["label"] for r in rows))

    # Load the current model; version 0 means "no model on S3 yet"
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
        logger.info("No model on S3 yet - the first cycle will create version 1")

    # Train and evaluate both models on the same pseudo-labeled set
    new_bundle = train_new_model(rows)
    f1_new = evaluate_f1(new_bundle, rows)
    replaced = should_replace(f1_new, f1_old)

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
        # Latest pointer, read by the ingest Lambda on its next cold start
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
