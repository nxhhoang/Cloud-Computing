"""Tests for the query Lambda - run with: pytest.

Main cases per docs/API.md, using fake tables instead of real DynamoDB.
"""

import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

import handler


# ---------------------------------------------------------------- fixtures

METRICS = {
    "Accelerometer1RMS": 0.027, "Accelerometer2RMS": 0.040,
    "Current": 1.6, "Pressure": 0.05, "Temperature": 70.3,
    "Thermocouple": 25.1, "Voltage": 219.6, "RateRMS": 32.1,
}


def make_reading(device_id="dev-01", ts="2026-10-09T10:00:00Z", label="normal", score=0.12):
    return {
        "device_id": device_id,
        "ts": ts,
        "metrics": dict(METRICS),
        "score": Decimal(str(score)),
        "label": label,
    }


def _condition_values(cond):
    """Flatten a boto3 KeyConditionExpression into a list of string values.

    Key('device_id').eq('dev-01') & Key('ts').between(a, b)
      -> ['dev-01', a, b]  (Key objects dropped).
    """
    expr = cond.get_expression()
    if expr.get("operator") == "AND":
        out = []
        for sub in expr["values"]:
            out.extend(_condition_values(sub))
        return out
    return [v for v in expr["values"] if not hasattr(v, "name")]


class FakeQueryResult:
    def __init__(self, items, last_evaluated_key=None):
        self._items = items
        self._lek = last_evaluated_key

    def __getitem__(self, key):
        return {"Items": self._items, "LastEvaluatedKey": self._lek}[key]

    def get(self, key, default=None):
        if key == "Items":
            return self._items
        if key == "LastEvaluatedKey":
            return self._lek
        return default


class FakeTable:
    """Fakes the two operations: query (range + latest) and scan."""

    def __init__(self, items=None):
        self.items = items or []

    def query(self, KeyConditionExpression=None, ScanIndexForward=True, Limit=None,
              ExclusiveStartKey=None, **kw):
        vals = _condition_values(KeyConditionExpression)
        device_id = vals[0]
        device_items = [i for i in self.items if i["device_id"] == device_id]
        if len(vals) == 3:
            device_items = [i for i in device_items if vals[1] <= i["ts"] <= vals[2]]
        if ExclusiveStartKey:
            # DynamoDB: exclusive start key - the previous page's first item is NOT included
            device_items = [i for i in device_items if i["ts"] > ExclusiveStartKey["ts"]]
        device_items.sort(key=lambda i: i["ts"], reverse=not ScanIndexForward)
        limited = device_items[:Limit] if Limit else device_items
        lek = None
        if Limit and len(device_items) > Limit:
            lek = {"device_id": device_id, "ts": limited[-1]["ts"]}
        return FakeQueryResult(limited, lek)

    def scan(self, Limit=None, **kw):
        return FakeQueryResult(self.items[:Limit], None)


@pytest.fixture
def tables(monkeypatch):
    data = {
        "readings": FakeTable(),
        "anomalies": FakeTable(),
        "devices": FakeTable(),
    }
    monkeypatch.setattr(handler, "dynamodb", type("D", (), {
        "Table": staticmethod(lambda name: data[name]),
    })())
    return data


def api_event(path, qs=None):
    """A proxy event like the one API Gateway passes to Lambda."""
    segments = [s for s in path.split("/") if s]
    path_params = {}
    if segments and segments[0] == "devices" and len(segments) >= 2:
        path_params = {"id": segments[1]}
    return {
        "path": path,
        "pathParameters": path_params or None,
        "queryStringParameters": qs,
    }


def body_of(response):
    return json.loads(response["body"])


class FakeClock:
    """A fake datetime: now() = 2026-10-09T10:00:00Z."""

    def __getattr__(self, name):
        return getattr(datetime, name)

    @staticmethod
    def now(tz=None):
        return datetime(2026, 10, 9, 10, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------- /health

def test_health():
    result = handler.handler(api_event("/health"), None)
    assert result["statusCode"] == 200
    assert body_of(result) == {"status": "ok"}


# ---------------------------------------------------------------- /devices

def test_devices_empty(tables):
    result = handler.handler(api_event("/devices"), None)
    assert result["statusCode"] == 200
    assert body_of(result) == {"items": []}


def test_devices_online_with_last_reading(tables, monkeypatch):
    monkeypatch.setattr(handler, "datetime", FakeClock())
    tables["devices"].items = [{"device_id": "dev-01", "last_seen": "2026-10-09T09:59:57Z"}]
    tables["readings"].items = [make_reading(ts="2026-10-09T09:59:57Z", score=0.4)]

    result = handler.handler(api_event("/devices"), None)
    item = body_of(result)["items"][0]
    assert item["status"] == "online"
    assert item["last_reading"] == {"ts": "2026-10-09T09:59:57Z", "score": 0.4, "label": "normal"}


def test_devices_stale_when_last_seen_old(tables, monkeypatch):
    monkeypatch.setattr(handler, "datetime", FakeClock())
    tables["devices"].items = [{"device_id": "dev-02", "last_seen": "2026-10-09T09:00:00Z"}]

    result = handler.handler(api_event("/devices"), None)
    item = body_of(result)["items"][0]
    assert item["status"] == "stale"
    assert item["last_reading"] is None


# ---------------------------------------------------------------- /readings/latest

def test_latest_reading(tables):
    tables["readings"].items = [
        make_reading(ts="2026-10-09T10:00:00Z"),
        make_reading(ts="2026-10-09T10:00:05Z", score=0.9, label="anomaly"),
    ]
    result = handler.handler(api_event("/devices/dev-01/readings/latest"), None)
    assert result["statusCode"] == 200
    body = body_of(result)
    assert body["ts"] == "2026-10-09T10:00:05Z"
    assert body["label"] == "anomaly"
    assert body["score"] == pytest.approx(0.9)
    assert body["metrics"]["Current"] == pytest.approx(1.6)


def test_latest_not_found(tables):
    result = handler.handler(api_event("/devices/dev-99/readings/latest"), None)
    assert result["statusCode"] == 404
    assert "error" in body_of(result)


# ---------------------------------------------------------------- /readings

def test_readings_range(tables):
    tables["readings"].items = [
        make_reading(ts="2026-10-09T09:55:00Z"),
        make_reading(ts="2026-10-09T09:59:30Z", label="anomaly", score=0.8),
        make_reading(ts="2026-10-09T10:00:05Z"),
        make_reading(ts="2026-10-09T11:30:00Z"),  # outside the range
    ]
    result = handler.handler(api_event("/devices/dev-01/readings", {
        "from": "2026-10-09T09:50:00Z", "to": "2026-10-09T10:01:00Z",
    }), None)
    body = body_of(result)
    assert [i["ts"] for i in body["items"]] == [
        "2026-10-09T09:55:00Z", "2026-10-09T09:59:30Z", "2026-10-09T10:00:05Z",
    ]
    assert body["next_token"] is None


def test_readings_from_after_to_400(tables):
    result = handler.handler(api_event("/devices/dev-01/readings", {
        "from": "2026-10-09T10:00:00Z", "to": "2026-10-09T09:00:00Z",
    }), None)
    assert result["statusCode"] == 400


def test_readings_range_over_24h_400(tables):
    result = handler.handler(api_event("/devices/dev-01/readings", {
        "from": "2026-10-08T00:00:00Z", "to": "2026-10-09T10:00:00Z",
    }), None)
    assert result["statusCode"] == 400


def test_readings_bad_timestamp_400(tables):
    result = handler.handler(api_event("/devices/dev-01/readings", {
        "from": "09/10/2026",
    }), None)
    assert result["statusCode"] == 400
    assert "error" in body_of(result)


def test_readings_limit_out_of_range_400(tables):
    result = handler.handler(api_event("/devices/dev-01/readings", {"limit": "0"}), None)
    assert result["statusCode"] == 400
    result = handler.handler(api_event("/devices/dev-01/readings", {"limit": "201"}), None)
    assert result["statusCode"] == 400


def test_readings_limit_not_number_400(tables):
    result = handler.handler(api_event("/devices/dev-01/readings", {"limit": "abc"}), None)
    assert result["statusCode"] == 400


def test_readings_invalid_device_id_400(tables):
    result = handler.handler({
        "path": "/devices/bad@id/readings",
        "pathParameters": {"id": "bad@id"},
        "queryStringParameters": None,
    }, None)
    assert result["statusCode"] == 400


def test_readings_pagination_roundtrip(tables):
    items = [make_reading(ts=f"2026-10-09T09:00:{i:02d}Z") for i in range(10)]
    tables["readings"].items = items

    first = handler.handler(api_event("/devices/dev-01/readings", {
        "from": "2026-10-09T08:00:00Z", "to": "2026-10-09T10:00:00Z", "limit": "4",
    }), None)
    body = body_of(first)
    assert len(body["items"]) == 4
    assert body["next_token"]

    second = handler.handler(api_event("/devices/dev-01/readings", {
        "from": "2026-10-09T08:00:00Z", "to": "2026-10-09T10:00:00Z", "limit": "4",
        "next_token": body["next_token"],
    }), None)
    body2 = body_of(second)
    assert len(body2["items"]) == 4
    # no overlap
    assert body2["items"][0]["ts"] > body["items"][-1]["ts"]


def test_readings_bad_next_token_400(tables):
    result = handler.handler(api_event("/devices/dev-01/readings", {
        "next_token": "not-base64!!!",
    }), None)
    assert result["statusCode"] == 400


# ---------------------------------------------------------------- /anomalies

def test_anomalies_range(tables):
    tables["anomalies"].items = [
        make_reading(ts="2026-10-09T09:59:30Z", label="anomaly", score=0.8),
    ]
    result = handler.handler(api_event("/devices/dev-01/anomalies", {
        "from": "2026-10-09T09:00:00Z", "to": "2026-10-09T10:00:00Z",
    }), None)
    body = body_of(result)
    assert len(body["items"]) == 1
    assert body["items"][0]["score"] == pytest.approx(0.8)


# ---------------------------------------------------------------- errors

def test_unknown_endpoint_400(tables):
    result = handler.handler(api_event("/nope"), None)
    assert result["statusCode"] == 400


def test_unexpected_error_500_with_request_id(tables):
    tables["readings"].items = None  # query will raise TypeError

    class Ctx:
        aws_request_id = "req-123"

    result = handler.handler(api_event("/devices/dev-01/readings"), Ctx())
    assert result["statusCode"] == 500
    body = body_of(result)
    assert body["request_id"] == "req-123"


def test_response_has_cors_headers(tables):
    result = handler.handler(api_event("/health"), None)
    assert result["headers"]["Access-Control-Allow-Origin"] == "*"
