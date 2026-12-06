"""Verify NFR-02 throughput: published readings vs readings reaching DynamoDB.

Runs the simulator for a fixed duration, then counts the readings actually
stored in DynamoDB per device and compares them with the number of publish
slots in that window. Use a single device first to confirm the pipeline works
end to end, then run all devices to validate the full NFR-02 load
(10 devices x 1 reading / 5 s x 10 min).

Usage (from the repo root):
    IOT_ENDPOINT=<endpoint> python scripts/verify_throughput.py \
        --devices dev-01 --duration 60
    IOT_ENDPOINT=<endpoint> python scripts/verify_throughput.py --duration 600
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
SIMULATOR_DIR = REPO_ROOT / "simulator"
if str(SIMULATOR_DIR) not in sys.path:
    sys.path.insert(0, str(SIMULATOR_DIR))

from simulator import select_devices  # noqa: E402


def expected_readings(
    duration_seconds: int, interval_seconds: float, offset_seconds: float = 0
) -> int:
    """Count the publish slots of one device inside the run window.

    A device publishes at ``offset_seconds`` and then once per interval. Slots
    racing the exact end of the window are excluded, so the result is a lower
    bound; the caller compares with a small tolerance.

    Parameters
    ----------
    duration_seconds : int
        Length of the run in seconds.
    interval_seconds : float
        Publish interval of the device.
    offset_seconds : float, optional
        Start delay of the device (default 0).

    Returns
    -------
    int
        Expected number of publishes.

    """
    if interval_seconds <= 0 or duration_seconds <= offset_seconds:
        return 0
    return int((duration_seconds - offset_seconds) // interval_seconds)


def load_devices(config_path: Path, selector: str) -> dict:
    """Load the device map and apply a --devices selector."""
    config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
    devices = config.get("devices", {})
    return select_devices(devices, selector), config.get("defaults", {})


def count_readings(client, table: str, device_id: str, start_ts: str, end_ts: str) -> int:
    """Count DynamoDB items for a device in [start_ts, end_ts] (paginated).

    Parameters
    ----------
    client : boto3 DynamoDB client
    table : str
        Table name.
    device_id : str
        Partition key.
    start_ts, end_ts : str
        ISO-8601 Z bounds of the sort key.

    Returns
    -------
    int
        Number of items (Select=COUNT).

    """
    total = 0
    kwargs = {
        "TableName": table,
        "KeyConditionExpression": "device_id = :d AND ts BETWEEN :s AND :e",
        "ExpressionAttributeValues": {
            ":d": {"S": device_id},
            ":s": {"S": start_ts},
            ":e": {"S": end_ts},
        },
        "Select": "COUNT",
    }
    while True:
        response = client.query(**kwargs)
        total += response["Count"]
        if "LastEvaluatedKey" not in response:
            return total
        kwargs["ExclusiveStartKey"] = response["LastEvaluatedKey"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=int, default=600, help="Run length in seconds")
    parser.add_argument("--devices", default="", help="Comma-separated device ids or 'all'")
    parser.add_argument(
        "--config", default=str(SIMULATOR_DIR / "devices.yaml"), help="Path to devices.yaml"
    )
    parser.add_argument("--table", default=None, help="DynamoDB table (default: $TABLE_READINGS or readings)")
    parser.add_argument("--region", default=None, help="AWS region (default: $AWS_REGION or ap-southeast-1)")
    parser.add_argument("--tolerance", type=int, default=2, help="Allowed difference per device")
    args = parser.parse_args()

    if args.duration <= 0:
        parser.error("--duration must be positive")

    devices, defaults = load_devices(Path(args.config), args.devices)
    interval = float(defaults.get("interval_seconds", 5))
    table = args.table or os.environ.get("TABLE_READINGS", "readings")
    region = args.region or os.environ.get("AWS_REGION", "ap-southeast-1")

    expected = {
        device_id: expected_readings(
            args.duration,
            float(device_cfg.get("interval_seconds", interval)),
            float(device_cfg.get("offset_seconds", 0)),
        )
        for device_id, device_cfg in devices.items()
    }
    print(f"Running {len(devices)} device(s) for {args.duration}s; "
          f"expected {sum(expected.values())} readings total.")

    # Run the simulator as a child process so the time window matches exactly.
    command = [
        sys.executable,
        str(SIMULATOR_DIR / "simulator.py"),
        "--config", str(Path(args.config).resolve()),
        "--duration", str(args.duration),
        "--devices", args.devices or "all",
    ]
    started = datetime.now(timezone.utc)
    completed = subprocess.run(command, cwd=REPO_ROOT)
    ended = datetime.now(timezone.utc)
    if completed.returncode != 0:
        raise SystemExit(f"Simulator exited with code {completed.returncode}")

    # ts is stored in second-resolution Z format; pad the window for boundary
    # races at start/stop.
    start_ts = (started - timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    end_ts = (ended + timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%SZ")

    client = boto3.client("dynamodb", region_name=region)
    failures = []
    print(f"\n{'device':<10} {'expected':>9} {'actual':>8} {'diff':>7}  result")
    for device_id, expected_count in expected.items():
        actual = count_readings(client, table, device_id, start_ts, end_ts)
        diff = actual - expected_count
        ok = abs(diff) <= args.tolerance
        if not ok:
            failures.append(device_id)
        print(f"{device_id:<10} {expected_count:>9} {actual:>8} {diff:>+7}  "
              f"{'OK' if ok else 'MISMATCH'}")

    print(f"\nWindow: {start_ts} .. {end_ts} (table={table}, region={region}, "
          f"tolerance=±{args.tolerance})")
    if failures:
        raise SystemExit(f"Throughput mismatch for: {', '.join(failures)}")
    print("All devices within tolerance.")


if __name__ == "__main__":
    main()
