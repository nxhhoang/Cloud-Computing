"""Upload the trained model and its metadata to the S3 model bucket.

Versioning scheme: reads ``latest.json`` from the bucket (version starts at 1
when absent) and uploads:

- ``model.joblib``  -> ``model-{version}.joblib``
- ``metrics.json``  -> ``model-{version}.json``
- ``latest.json``   -> pointer (``{"version": ...}``) read by the ingest
  Lambda on its next cold start

Run: cd training && python upload.py   (or make upload-model)
"""

from __future__ import annotations

import json
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

TRAINING_DIR = Path(__file__).resolve().parent
MODEL_PATH = TRAINING_DIR / "model.joblib"
METRICS_PATH = TRAINING_DIR / "metrics.json"
ENV_PATH = TRAINING_DIR.parent / ".env"


def load_env(path: str | Path = ENV_PATH) -> dict:
    """Read simple KEY=VALUE pairs from .env (no external dependency)."""
    values = {}
    if Path(path).is_file():
        for line in Path(path).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip()
    return values


def next_version(s3, bucket: str) -> int:
    """Return the next model version: current latest.json version + 1."""
    try:
        obj = s3.get_object(Bucket=bucket, Key="latest.json")
        return int(json.loads(obj["Body"].read())["version"]) + 1
    except s3.exceptions.NoSuchKey:
        return 1
    except ClientError as exc:
        status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        if status == 404:
            return 1
        raise


def main() -> None:
    for path in (MODEL_PATH, METRICS_PATH):
        if not path.is_file():
            raise FileNotFoundError(
                f"{path.name} not found. Run `make train` first."
            )

    env = load_env()
    bucket = env.get("MODEL_BUCKET", "")
    if not bucket:
        raise RuntimeError("MODEL_BUCKET is empty. Fill it in .env (see terraform output model_bucket).")
    region = env.get("AWS_REGION", "ap-southeast-1")
    s3 = boto3.client("s3", region_name=region)

    version = next_version(s3, bucket)
    metrics = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    latest = {
        "version": version,
        "f1": metrics["model"]["overall"]["f1"],
        "trained_at": metrics["trained_at"],
    }

    s3.upload_file(
        str(MODEL_PATH), bucket, f"model-{version}.joblib",
        ExtraArgs={"ContentType": "application/octet-stream"},
    )
    s3.upload_file(
        str(METRICS_PATH), bucket, f"model-{version}.json",
        ExtraArgs={"ContentType": "application/json"},
    )
    s3.put_object(
        Bucket=bucket,
        Key="latest.json",
        Body=json.dumps(latest, indent=2).encode("utf-8"),
        ContentType="application/json",
    )

    print(f"model-{version}.joblib  -> s3://{bucket}/model-{version}.joblib")
    print(f"model-{version}.json   -> s3://{bucket}/model-{version}.json")
    print(f"latest.json            -> s3://{bucket}/latest.json (version={version}, "
          f"F1={latest['f1']})")


if __name__ == "__main__":
    main()
