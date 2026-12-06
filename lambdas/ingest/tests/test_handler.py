"""Tests for the ingest Lambda - run with: pytest (or make test).

No real AWS needed: module-level boto3 clients are replaced with fakes.

Run a single test quickly:
    cd lambdas/ingest && pytest tests/test_handler.py -k handler_anomaly -v
"""

import json
import pathlib

import numpy as np
import pytest
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

import handler


# ---------------------------------------------------------------- fixtures

VALID = {
    "device_id": "dev-01",
    "ts": "2026-10-09T10:00:00Z",
    "metrics": {
        "Accelerometer1RMS": 0.027, "Accelerometer2RMS": 0.040,
        "Current": 1.6, "Pressure": 0.05, "Temperature": 70.3,
        "Thermocouple": 25.1, "Voltage": 219.6, "RateRMS": 32.1,
    },
}


def make_bundle(contamination=0.05):
    """Small model bundle: IF fitted on data close to VALID (used by both cases)."""
    rng = np.random.default_rng(42)
    base = np.array(list(VALID["metrics"].values()))
    rows = base + rng.normal(0, 0.01, size=(300, len(base)))
    scaler = StandardScaler().fit(rows)
    model = IsolationForest(n_estimators=50, contamination=contamination, random_state=0)
    model.fit(scaler.transform(rows))

    # if_threshold: the upper quantile of the training data's own scores
    scores = -model.score_samples(scaler.transform(rows))
    return {
        "model": model,
        "scaler": scaler,
        "channels": handler.REQUIRED_CHANNELS,
        "mean": rows.mean(axis=0),
        "sigma": rows.std(axis=0),
        "if_threshold": float(np.quantile(scores, 1 - contamination)),
        "z_threshold": 3.0,
        "trained_at": "test",
    }


class FakeS3:
    def __init__(self):
        self.puts = []

    def put_object(self, Bucket, Key, Body, ContentType=None):
        self.puts.append((Bucket, Key))

    def get_object(self, Bucket, Key):
        raise AssertionError("model loading must be cached/mocked via monkeypatch")


class FakeTable:
    def __init__(self):
        self.items = []
        self.updates = []

    def put_item(self, Item):
        self.items.append(Item)

    def update_item(self, Key, UpdateExpression=None, ExpressionAttributeNames=None,
                    ExpressionAttributeValues=None):
        self.updates.append(Key)


class FakeSNS:
    def __init__(self):
        self.published = []

    def publish(self, TopicArn, Subject, Message):
        self.published.append(json.loads(Message))


@pytest.fixture
def fake_aws(monkeypatch):
    s3, sns = FakeS3(), FakeSNS()
    tables = {"readings": FakeTable(), "anomalies": FakeTable(), "devices": FakeTable()}
    monkeypatch.setattr(handler, "s3", s3)
    monkeypatch.setattr(handler, "sns", sns)
    monkeypatch.setattr(handler, "dynamodb", type("D", (), {
        "Table": staticmethod(lambda name: tables[name]),
    })())
    return s3, sns, tables


# ---------------------------------------------------------------- validate_reading

def test_valid_reading():
    assert handler.validate_reading(VALID) is True


def test_missing_channel():
    reading = {"device_id": "dev-01", "ts": "2026-10-09T10:00:00Z", "metrics": {}}
    assert handler.validate_reading(reading) is False


def test_missing_fields():
    assert handler.validate_reading({"metrics": {}}) is False


def test_channel_not_number():
    reading = json.loads(json.dumps(VALID))
    reading["metrics"]["Current"] = "1.6"
    assert handler.validate_reading(reading) is False


def test_channel_is_bool():
    reading = json.loads(json.dumps(VALID))
    reading["metrics"]["Current"] = True
    assert handler.validate_reading(reading) is False


def test_bad_ts():
    reading = json.loads(json.dumps(VALID))
    reading["ts"] = "09/10/2026 10:00"
    assert handler.validate_reading(reading) is False


def test_bad_device_id():
    reading = json.loads(json.dumps(VALID))
    reading["device_id"] = "../etc/passwd"
    assert handler.validate_reading(reading) is False


def test_not_a_dict():
    assert handler.validate_reading(["device_id"]) is False


def test_event_sample_is_valid():
    sample = json.loads((pathlib.Path(__file__).parent / "event_sample.json").read_text())
    assert handler.validate_reading(sample) is True


# ---------------------------------------------------------------- score_reading

def test_score_normal_reading():
    bundle = make_bundle()
    score, label = handler.score_reading(VALID, bundle)
    assert 0.0 <= score <= 1.0
    assert label == "normal"


def test_score_anomaly_reading():
    bundle = make_bundle()
    reading = json.loads(json.dumps(VALID))
    # A large spike on every channel
    for k in reading["metrics"]:
        reading["metrics"][k] = reading["metrics"][k] * 3 + 10
    score, label = handler.score_reading(reading, bundle)
    assert 0.0 <= score <= 1.0
    assert label == "anomaly"
    assert score > 0.5


def test_score_threshold_rule_triggers():
    """Hybrid: a spike on one channel must also be labeled anomaly (z > 3)."""
    bundle = make_bundle()
    reading = json.loads(json.dumps(VALID))
    reading["metrics"]["Voltage"] = 250  # way out of k-sigma of the training data
    score, label = handler.score_reading(reading, bundle)
    assert label == "anomaly"


# ---------------------------------------------------------------- handler

def test_handler_quarantines_invalid(fake_aws):
    s3, sns, tables = fake_aws
    result = handler.handler({"device_id": "dev-01"}, None)

    assert result["body"] and "quarantined" in result["body"]
    # stored under quarantine/, no DynamoDB write, no SNS publish
    assert s3.puts and s3.puts[0][1].startswith("quarantine/")
    assert not tables["readings"].items
    assert not sns.published


def test_handler_valid_normal_reading(fake_aws, monkeypatch):
    s3, sns, tables = fake_aws
    monkeypatch.setattr(handler, "_MODEL", make_bundle())

    handler.handler(VALID, None)

    # raw copy stored on S3, readings table has an item, devices upserted
    assert any(k.startswith("raw/") for _, k in s3.puts)
    assert len(tables["readings"].items) == 1
    item = tables["readings"].items[0]
    assert item["device_id"] == "dev-01"
    assert item["label"] == "normal"
    assert "ttl" in item
    assert "sent_at" not in item
    assert tables["devices"].updates[0] == {"device_id": "dev-01"}
    # normal reading: no anomalies table write, no email
    assert not tables["anomalies"].items
    assert not sns.published


def test_handler_stores_sent_at_when_present(fake_aws, monkeypatch):
    """sent_at is optional latency metadata: stored when present, ignored when not."""
    s3, sns, tables = fake_aws
    monkeypatch.setattr(handler, "_MODEL", make_bundle())

    reading = json.loads(json.dumps(VALID))
    reading["sent_at"] = "2026-10-09T10:00:00.123Z"
    handler.handler(reading, None)

    assert tables["readings"].items[0]["sent_at"] == "2026-10-09T10:00:00.123Z"


def test_handler_anomaly_sends_alert(fake_aws, monkeypatch):
    s3, sns, tables = fake_aws
    monkeypatch.setattr(handler, "_MODEL", make_bundle())

    reading = json.loads(json.dumps(VALID))
    for k in reading["metrics"]:
        reading["metrics"][k] = reading["metrics"][k] * 3 + 10

    handler.handler(reading, None)

    # one item in the anomalies table
    assert len(tables["anomalies"].items) == 1
    anomaly = tables["anomalies"].items[0]
    assert anomaly["device_id"] == "dev-01"
    # SNS email contains {device, ts, score}
    assert len(sns.published) == 1
    alert = sns.published[0]
    assert alert["device"] == "dev-01"
    assert alert["ts"] == reading["ts"]
    assert 0.0 <= alert["score"] <= 1.0


def test_handler_aws_error_reraises(fake_aws, monkeypatch):
    s3, sns, tables = fake_aws
    monkeypatch.setattr(handler, "_MODEL", make_bundle())

    def boom(Item):
        raise RuntimeError("dynamodb down")

    tables["readings"].put_item = boom
    # the raw S3 put must have happened, then the exception propagates
    # so Lambda retries and finally routes the event to the DLQ
    with pytest.raises(RuntimeError):
        handler.handler(VALID, None)
    assert any(k.startswith("raw/") for _, k in s3.puts)
