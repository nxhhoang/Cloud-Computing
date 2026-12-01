"""Query Lambda: REST API serving stored data to the dashboard.

The event is an API Gateway proxy event. Endpoints:

- ``GET /health``
- ``GET /devices`` - device list with online/stale status
- ``GET /devices/{id}/readings/latest`` - latest reading of a device
- ``GET /devices/{id}/readings`` - history by ``from``/``to`` with pagination
- ``GET /devices/{id}/anomalies`` - anomaly events by ``from``/``to``

Responses are JSON with ISO-8601 UTC timestamps and a ``next_token`` pagination
cursor (max 200 items per page). Errors return 400 (invalid parameters), 404
(unknown device), 500 (backend failure) with a JSON body containing ``error``
and ``request_id``.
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
# Stale when last_seen is older than 2 publish intervals (default 10s)
STALE_AFTER_SECONDS = int(os.environ.get("STALE_AFTER_SECONDS", "10"))

MAX_RANGE_HOURS = 24
DEFAULT_RANGE_MINUTES = 15
DEFAULT_LIMIT = 200

DEVICE_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]+$")

# The dashboard is hosted on S3, i.e. a different origin than the API
HEADERS = {
    "Content-Type": "application/json",
    "Access-Control-Allow-Origin": "*",
}

# The Lambda runtime always sets AWS_REGION; the fallback is only for local testing
REGION = os.environ.get("AWS_REGION", "ap-southeast-1")

dynamodb = boto3.resource("dynamodb", region_name=REGION)


class ApiError(Exception):
    """API error carrying the HTTP status code to return."""

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def _parse_iso(value):
    """Parse an ISO-8601 timestamp into a UTC datetime.

    Parameters
    ----------
    value : str
        Timestamp string, with or without the ``Z`` suffix.

    Returns
    -------
    datetime.datetime
        Timezone-aware datetime in UTC.

    Raises
    ------
    ApiError
        If ``value`` is not a string or does not parse.

    """
    if not isinstance(value, str):
        raise ApiError(400, "invalid timestamp")
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ApiError(400, "invalid timestamp")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _canonical(dt):
    """Format a datetime so DynamoDB sort key strings compare consistently.

    Parameters
    ----------
    dt : datetime.datetime

    Returns
    -------
    str
        Timestamp in ``%Y-%m-%dT%H:%M:%SZ`` format.

    """
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _json_default(o):
    """Serialize Decimals as floats; anything else as a string."""
    if isinstance(o, Decimal):
        return float(o)
    return str(o)


def _encode_token(last_evaluated_key):
    """Encode a DynamoDB LastEvaluatedKey as an opaque pagination cursor.

    Parameters
    ----------
    last_evaluated_key : dict
        Key of the last item of the current page.

    Returns
    -------
    str
        URL-safe base64 of the JSON-encoded key.

    """
    return base64.urlsafe_b64encode(json.dumps(last_evaluated_key).encode()).decode()


def _decode_token(token):
    """Decode a pagination cursor back into a DynamoDB exclusive start key.

    Parameters
    ----------
    token : str
        Cursor produced by ``_encode_token``.

    Returns
    -------
    dict
        Key with ``device_id`` and ``ts``.

    Raises
    ------
    ApiError
        If the token is not a valid cursor.

    """
    try:
        key = json.loads(base64.urlsafe_b64decode(token.encode()))
        assert "device_id" in key and "ts" in key
        return key
    except Exception:
        raise ApiError(400, "invalid next_token")


def _query_params(event):
    """Parse and validate the shared query parameters.

    Parameters
    ----------
    event : dict
        API Gateway proxy event.

    Returns
    -------
    dict
        ``from``/``to`` in canonical string form, ``limit`` and
        ``exclusive_start_key``.

    Raises
    ------
    ApiError
        On invalid timestamps, an inverted range, a range over 24 hours,
        an out-of-range limit, or an invalid next_token.

    """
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


def _device_id(event):
    """Extract and validate the device id path parameter.

    Parameters
    ----------
    event : dict
        API Gateway proxy event.

    Returns
    -------
    str
        The device id.

    Raises
    ------
    ApiError
        If the id is missing or contains unexpected characters.

    """
    params = event.get("pathParameters") or {}
    device_id = params.get("id") or ""
    if not DEVICE_ID_PATTERN.match(device_id):
        raise ApiError(400, "invalid device id")
    return device_id


def _response(payload):
    """Wrap a payload in a 200 proxy response with CORS headers."""
    return {
        "statusCode": 200,
        "headers": HEADERS,
        "body": json.dumps(payload, default=_json_default),
    }


def _error_response(status_code, message, request_id=None):
    """Build a JSON error response with the request id for log correlation."""
    return {
        "statusCode": status_code,
        "headers": HEADERS,
        "body": json.dumps({"error": message, "request_id": request_id}),
    }


def get_health():
    """Return the health check payload."""
    return _response({"status": "ok"})


def get_devices():
    """List all devices with status and latest reading.

    A device is stale when its ``last_seen`` is older than
    ``STALE_AFTER_SECONDS``; online devices include their latest reading.

    Returns
    -------
    dict
        Proxy response with ``{"items": [...]}``.

    """
    table = dynamodb.Table(TABLE_DEVICES)

    items = []
    last_key = None
    # Paginated Scan: few devices, no GSI needed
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
        try:
            seen_dt = _parse_iso(last_seen)
            status = "stale" if (now - seen_dt).total_seconds() > STALE_AFTER_SECONDS else "online"
        except (TypeError, ValueError):
            status = "stale"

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


def get_latest(device_id):
    """Return the newest reading of a device.

    Parameters
    ----------
    device_id : str

    Returns
    -------
    dict
        Proxy response with the reading, or 404 if the device has none.

    Raises
    ------
    ApiError
        If the device has not sent any reading yet.

    """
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


def _query_time_range(table_name, device_id, qp):
    """Query a table by partition key and sort key range with pagination.

    Parameters
    ----------
    table_name : str
        Name of the DynamoDB table (``readings`` or ``anomalies``).
    device_id : str
        Partition key value.
    qp : dict
        Parsed query parameters from ``_query_params``.

    Returns
    -------
    dict
        Proxy response with ``items`` and ``next_token``.

    """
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


def get_readings(device_id, qp):
    """Return reading history for the given time range."""
    return _query_time_range(TABLE_READINGS, device_id, qp)


def get_anomalies(device_id, qp):
    """Return anomaly events for the given time range."""
    return _query_time_range(TABLE_ANOMALIES, device_id, qp)


def handler(event, context):
    """Route an API Gateway proxy event to the matching endpoint.

    Parameters
    ----------
    event : dict
        Proxy event with ``path``, ``pathParameters`` and
        ``queryStringParameters``.
    context : object
        Lambda context; used only for the request id.

    Returns
    -------
    dict
        Proxy response with statusCode, headers and a JSON body.

    """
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
        logger.exception("Unhandled error")
        return _error_response(500, "internal error", request_id)
