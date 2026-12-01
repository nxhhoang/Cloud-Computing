"""Tests for the retrain Lambda - run with: pytest.

Tests the replace-or-keep decision logic plus the handler loop with fake AWS.
"""

import io
import json
from decimal import Decimal

import numpy as np
import pytest

import handler


# ---------------------------------------------------------------- helpers

def make_row(anomaly: bool, seed: int = 0):
    """One fake reading: normal hovers around 10, anomalies drift far away."""
    rng = np.random.default_rng(seed)
    base = 10.0 if not anomaly else 25.0
    return (base + rng.normal(0, 0.5, size=8)).tolist()


class FakeNoSuchKey(Exception):
    pass


class FakeS3:
    exceptions = type("ex", (), {"NoSuchKey": FakeNoSuchKey})()

    def __init__(self, existing=None):
        self.objects = dict(existing or {})
        self.puts = []

    def get_object(self, Bucket, Key):
        if Key not in self.objects:
            raise FakeNoSuchKey(Key)
        return {"Body": io.BytesIO(self.objects[Key])}

    def put_object(self, Bucket, Key, Body, ContentType=None):
        body = Body if isinstance(Body, bytes) else Body.encode()
        self.puts.append((Key, Body))
        self.objects[Key] = body


class FakeCloudWatch:
    def __init__(self):
        self.metrics = []

    def put_metric_data(self, Namespace, MetricData):
        self.metrics.append((Namespace, MetricData))


class FakeScanResult:
    def __init__(self, items):
        self._items = items

    def get(self, key, default=None):
        return {"Items": self._items, "LastEvaluatedKey": None}.get(key, default)


class FakeTable:
    def __init__(self, items=None):
        self.items = items or []

    def scan(self, Limit=None, **kw):
        return FakeScanResult(self.items[:Limit])


@pytest.fixture
def fake_aws(monkeypatch):
    s3 = FakeS3()
    cw = FakeCloudWatch()
    table = FakeTable()
    monkeypatch.setattr(handler, "s3", s3)
    monkeypatch.setattr(handler, "cloudwatch", cw)
    monkeypatch.setattr(handler, "dynamodb", type("D", (), {
        "Table": staticmethod(lambda name: table),
    })())
    return s3, cw, table


def build_table_rows(n_normal=150, n_anomaly=50):
    """Items shaped like DynamoDB responses: Decimal metrics + label."""
    items = []
    i = 0
    for _ in range(n_normal):
        items.append((make_row(False, i), "normal"))
        i += 1
    for _ in range(n_anomaly):
        items.append((make_row(True, i), "anomaly"))
        i += 1
    return [
        {
            "device_id": "dev-01",
            "ts": f"2026-10-09T09:00:{n:02d}Z",
            "metrics": {c: Decimal(str(v)) for c, v in zip(handler.CHANNELS, vector)},
            "label": label,
            "score": Decimal("0.9"),
        }
        for n, (vector, label) in enumerate(items)
    ]


def dump_bundle(bundle) -> bytes:
    import joblib

    buf = io.BytesIO()
    joblib.dump(bundle, buf)
    return buf.getvalue()


def make_old_bundle(if_threshold=0.999):
    """A real old model (fitted on normal data), with an arbitrary threshold."""
    from sklearn.ensemble import IsolationForest
    from sklearn.preprocessing import StandardScaler

    x = np.array([make_row(False, i) for i in range(300)])
    scaler = StandardScaler().fit(x)
    model = IsolationForest(n_estimators=50, random_state=0).fit(scaler.transform(x))
    return {
        "model": model, "scaler": scaler, "channels": handler.CHANNELS,
        "mean": x.mean(axis=0), "sigma": x.std(axis=0),
        "if_threshold": if_threshold, "z_threshold": 3.0,
        "trained_at": "old",
    }


# ---------------------------------------------------------------- should_replace

def test_should_replace_when_better():
    assert handler.should_replace(f1_new=0.8, f1_old=0.7) is True


def test_should_replace_when_equal():
    """A tie counts as 'not worse', so the new model still replaces the old one."""
    assert handler.should_replace(f1_new=0.7, f1_old=0.7) is True


def test_should_not_replace_when_worse():
    assert handler.should_replace(f1_new=0.6, f1_old=0.7) is False


# ---------------------------------------------------------------- handler

def test_retrain_first_run_creates_v1(fake_aws):
    s3, cw, table = fake_aws
    table.items = build_table_rows()

    result = handler.handler({}, None)

    # no prior model -> creates model-1.joblib + latest.json
    assert result["replaced"] is True
    assert result["version"] == 1
    keys = [k for k, _ in s3.puts]
    assert "model-1.joblib" in keys
    assert "latest.json" in keys
    latest = json.loads(dict(s3.puts)["latest.json"])
    assert latest["version"] == 1
    # custom f1_score metric is published
    assert cw.metrics and cw.metrics[0][1][0]["MetricName"] == "f1_score"


def test_retrain_not_enough_data_skips(fake_aws):
    s3, cw, table = fake_aws
    table.items = build_table_rows(n_normal=10, n_anomaly=2)

    result = handler.handler({}, None)

    assert result["replaced"] is False
    assert result["reason"] == "not enough data"
    assert not s3.puts


def test_retrain_replaces_when_better_than_old(fake_aws):
    """Old model has a very high threshold (F1 near 0) -> better new model wins."""
    s3, cw, table = fake_aws
    table.items = build_table_rows()
    s3.objects["latest.json"] = json.dumps({"version": 4}).encode()
    s3.objects["model-4.joblib"] = dump_bundle(make_old_bundle(if_threshold=0.999))

    result = handler.handler({}, None)

    assert result["replaced"] is True
    assert result["version"] == 5
    assert result["f1_new"] > result["f1_old"]
    keys = [k for k, _ in s3.puts]
    assert "model-5.joblib" in keys
    assert "latest.json" in keys


def test_retrain_keeps_model_when_worse(fake_aws, monkeypatch):
    """Force the new F1 below the old one -> keep the old model, write nothing to S3."""
    s3, cw, table = fake_aws
    table.items = build_table_rows()
    s3.objects["latest.json"] = json.dumps({"version": 4}).encode()
    s3.objects["model-4.joblib"] = dump_bundle(make_old_bundle())

    def fake_evaluate(bundle, rows):
        return 0.99 if bundle.get("trained_at") == "old" else 0.10

    monkeypatch.setattr(handler, "evaluate_f1", fake_evaluate)

    result = handler.handler({}, None)

    assert result["replaced"] is False
    assert result["version"] == 4
    assert not s3.puts
