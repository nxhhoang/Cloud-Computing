"""Lambda query: REST API serving data to the dashboard (FR-08, spec in docs/API.md).

Event: an API Gateway proxy event. Response format and error codes follow docs/API.md.

Endpoints:
    GET /health
    GET /devices                       -> device list + online/stale status
    GET /devices/{id}/readings/latest  -> latest reading
    GET /devices/{id}/readings         -> history by from/to, limit, next_token
    GET /devices/{id}/anomalies        -> anomaly events by from/to
"""

import base64
import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key

logger = logging.getLogger()
logger.setLevel(logging.INFO)

TABLE_READINGS = os.environ.get("TABLE_READINGS", "readings")
TABLE_ANOMALIES = os.environ.get("TABLE_ANOMALIES", "anomalies")
TABLE_DEVICES = os.environ.get("TABLE_DEVICES", "devices")
# docs/API.md: stale when last_seen is older than 2 publish intervals (default 10s)
STALE_AFTER_SECONDS = int(os.environ.get("STALE_AFTER_SECONDS", "10"))

MAX_RANGE_HOURS = 24
DEFAULT_RANGE_MINUTES = 15
DEFAULT_LIMIT = 200

DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

# CORS: the dashboard on S3 has a different origin than the API (docs/API.md)
HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
}

# Lambda runtime always sets AWS_REGION; the fallback is only for local testing
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

dynamodb = boto3.resource("dynamodb", region_name=REGION)


class ApiError(Exception):
    """Error mapped to its HTTP status code, per the table in docs/API.md."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


# ---------------------------------------------------------------- helpers

def _parse_iso(value: str) -> datetime:
    if not isinstance(value, str):
        raise ApiError(400, "invalid timestamp")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(400, "invalid timestamp")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _canonical(dt: datetime) -> str:
    """Canonical format so DynamoDB sort key strings compare consistently."""
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_default(o):
    if isinstance(o, Decimal):
        return float(o)
    return str(o)


def _encode_token(last_evaluated_key: dict) -> str:
    return base64.urlsafe_b64encode(json.dumps(last_evaluated_key).encode()).decode()


def _decode_token(token: str) -> dict:
    try:
        key = json.loads(base64.urlsafe_b64decode(token.encode()))
        assert "device_id" in key and "ts" in key
        return key
    except Exception:
        raise ApiError(400, "invalid next_token")


def _query_params(event: dict) -> dict:
    """Parse + validate the shared query parameters (from, to, limit, next_token)."""
    params = event.get("queryStringParameters") or {}

    to_dt = _parse_iso(params["to"]) if params.get("to") else datetime.now(timezone.utc)
    from_dt = (
        _parse_iso(params["from"])
        if params.get("from")
        else to_dt - timedelta(minutes=DEFAULT_RANGE_MINUTES)
    )
    if from_dt > to_dt:
        raise ApiError(400, "from must be before or equal to to")
    if to_dt - from_dt > timedelta(hours=MAX_RANGE_HOURS):
        raise ApiError(400, "time range must not exceed 24 hours")

    if params.get("limit") is not None:
        try:
            limit = int(params["limit"])
        except ValueError:
            raise ApiError(400, "limit must be an integer")
        if not 1 <= limit <= DEFAULT_LIMIT:
            raise ApiError(400, "limit out of range 1..200")
    else:
        limit = DEFAULT_LIMIT

    next_key = _decode_token(params["next_token"]) if params.get("next_token") else None
    return {
        "from": _canonical(from_dt),
        "to": _canonical(to_dt),
        "limit": limit,
        "exclusive_start_key": next_key,
    }


def _device_id(event: dict) -> str:
    params = event.get("pathParameters") or {}
    device_id = params.get("id") or ""
    if not DEVICE_ID_PATTERN.match(device_id):
        raise ApiError(400, "invalid device id")
    return device_id


def _response(payload: dict) -> dict:
    return {
        "statusCode": 200,
        "headers": HEADERS,
        "body": json.dumps(payload, default=_json_default),
    }


def _error_response(status_code: int, message: str, request_id=None) -> dict:
    return {
        "statusCode": status_code,
        "headers": HEADERS,
        "body": json.dumps({"error": message, "request_id": request_id}),
    }


# ---------------------------------------------------------------- endpoints

def get_health():
    return _response({"status": "ok"})


def get_devices():
    table = dynamodb.Table(TABLE_DEVICES)

    items = []
    last_key = None
    # paginated Scan (few devices, no GSI needed)
    for _ in range(10):
        kwargs = {"Limit": 100}
        if last_key:
            kwargs["ExclusiveStartKey"] = last_key
        result = table.scan(**kwargs)
        items.extend(result.get("Items", []))
        last_key = result.get("LastEvaluatedKey")
        if not last_key:
            break

    now = datetime.now(timezone.utc)
    readings = dynamodb.Table(TABLE_READINGS)
    out = []
    for item in items:
        device_id = item["device_id"]
        last_seen = item.get("last_seen")
        # docs/API.md: stale when last_seen is older than 2 publish intervals
        try:
            seen_dt = _parse_iso(last_seen)
            status = "stale" if (now - seen_dt).total_seconds() > STALE_AFTER_SECONDS else "online"
        except (TypeError, ValueError):
            status = "stale"

        # latest reading so the dashboard can update quickly (FR-09)
        last_reading = None
        if status == "online":
            latest = readings.query(
                KeyConditionExpression=Key("device_id").eq(device_id),
                ScanIndexForward=False,
                Limit=1,
            ).get("Items", [])
            if latest:
                last_reading = {
                    "ts": latest[0]["ts"],
                    "score": latest[0].get("score"),
                    "label": latest[0].get("label"),
                }

        out.append({
            "device_id": device_id,
            "status": status,
            "last_seen": last_seen,
            "last_reading": last_reading,
        })

    return _response({"items": out})


def get_latest(device_id: str):
    table = dynamodb.Table(TABLE_READINGS)
    items = table.query(
        KeyConditionExpression=Key("device_id").eq(device_id),
        ScanIndexForward=False,
        Limit=1,
    ).get("Items", [])
    if not items:
        raise ApiError(404, "device has not sent any reading yet")
    item = items[0]
    return _response({
        "device_id": item["device_id"],
        "ts": item["ts"],
        "metrics": item.get("metrics", {}),
        "score": item.get("score"),
        "label": item.get("label"),
    })


def _query_time_range(table_name: str, device_id: str, qp: dict, extra_item_fields=()):
    table = dynamodb.Table(table_name)
    kwargs = {
        "KeyConditionExpression": (
            Key("device_id").eq(device_id) & Key("ts").between(qp["from"], qp["to"])
        ),
        "Limit": qp["limit"],
        "ScanIndexForward": True,
    }
    if qp["exclusive_start_key"]:
        kwargs["ExclusiveStartKey"] = qp["exclusive_start_key"]

    result = table.query(**kwargs)
    return _response({
        "device_id": device_id,
        "items": result.get("Items", []),
        "next_token": (
            _encode_token(result["LastEvaluatedKey"])
            if result.get("LastEvaluatedKey")
            else None
        ),
    })


def get_readings(device_id: str, qp: dict):
    return _query_time_range(TABLE_READINGS, device_id, qp)


def get_anomalies(device_id: str, qp: dict):
    return _query_time_range(TABLE_ANOMALIES, device_id, qp)


# ---------------------------------------------------------------- router

def handler(event, context):
    request_id = getattr(context, "aws_request_id", None)
    try:
        path = (event.get("path") or "/").rstrip("/")
        segments = [s for s in path.split("/") if s]

        if path == "/health":
            return get_health()

        if segments == ["devices"]:
            return get_devices()

        if segments and segments[0] == "devices":
            device_id = _device_id(event)
            if len(segments) == 3 and segments[2] == "readings":
                return get_readings(device_id, _query_params(event))
            if len(segments) == 4 and segments[2] == "readings" and segments[3] == "latest":
                return get_latest(device_id)
            if len(segments) == 3 and segments[2] == "anomalies":
                return get_anomalies(device_id, _query_params(event))

        raise ApiError(400, "endpoint not found")

    except ApiError as e:
        logger.warning("API error %s: %s", e.status_code, e.message)
        return _error_response(e.status_code, e.message, request_id)
    except Exception:
        # 500: Lambda/DynamoDB errors; return request_id so logs can be traced (docs/API.md)
        logger.exception("Unhandled error")
        return _error_response(500, "internal error", request_id)
