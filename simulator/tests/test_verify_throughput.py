"""Tests for scripts/verify_throughput.py and the simulator device selector.

No AWS calls: the DynamoDB client is faked and the only subprocess is the
simulator in dry-run mode with a temporary one-device config.
"""

import subprocess
import sys
import time

import pytest
from simulator import select_devices
from verify_throughput import count_readings, expected_readings, load_devices


# ---------------------------------------------------------------- expected

def test_expected_readings_full_window():
    # 600s at 1 reading / 5s, no offset -> 120 slots
    assert expected_readings(600, 5) == 120


def test_expected_readings_with_offset():
    # device starts 10s late -> 118 slots in a 600s window
    assert expected_readings(600, 5, offset_seconds=10) == 118


def test_expected_readings_offset_longer_than_run():
    assert expected_readings(60, 5, offset_seconds=120) == 0


def test_expected_readings_bad_interval():
    assert expected_readings(600, 0) == 0


# ---------------------------------------------------------------- selection

def test_select_devices_all_by_default():
    devices = {"dev-01": {"file": "a.csv"}, "dev-02": {"file": "b.csv"}}
    assert select_devices(devices, "") == devices
    assert select_devices(devices, "all") == devices


def test_select_devices_subset():
    devices = {"dev-01": {"file": "a.csv"}, "dev-02": {"file": "b.csv"}}
    assert select_devices(devices, "dev-02") == {"dev-02": {"file": "b.csv"}}
    assert list(select_devices(devices, "dev-01, dev-02")) == ["dev-01", "dev-02"]


def test_select_devices_unknown_raises():
    with pytest.raises(KeyError):
        select_devices({"dev-01": {}}, "dev-99")


def test_load_devices_reads_config(tmp_path):
    config = tmp_path / "devices.yaml"
    config.write_text(
        "devices:\n"
        "  dev-01:\n    file: valve1/0.csv\n    offset_seconds: 0\n"
        "  dev-02:\n    file: valve2/0.csv\n    offset_seconds: 10\n"
        "defaults:\n  interval_seconds: 5\n",
        encoding="utf-8",
    )
    devices, defaults = load_devices(config, "dev-02")
    assert list(devices) == ["dev-02"]
    assert defaults["interval_seconds"] == 5


# ---------------------------------------------------------------- count

class FakeDynamo:
    """Returns two pages then stops, recording the query args."""

    def __init__(self):
        self.calls = []
        self.pages = [
            {"Count": 30, "LastEvaluatedKey": {"device_id": {"S": "dev-01"}, "ts": {"S": "x"}}},
            {"Count": 12},
        ]

    def query(self, **kwargs):
        self.calls.append(kwargs)
        return self.pages[len(self.calls) - 1]


def test_count_readings_paginates():
    client = FakeDynamo()
    total = count_readings(client, "readings", "dev-01", "a", "b")
    assert total == 42
    assert client.calls[1]["ExclusiveStartKey"] == {
        "device_id": {"S": "dev-01"}, "ts": {"S": "x"}
    }
    assert client.calls[0]["Select"] == "COUNT"
# ---------------------------------------------------------------- duration


def test_simulator_duration_stops_cleanly(tmp_path):
    """A 1-second dry-run exits by itself with a temp 1-device config."""
    import pathlib

    simulator_dir = pathlib.Path(__file__).resolve().parents[1]
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(
        "datetime;Accelerometer1RMS;Accelerometer2RMS;Current;Pressure;"
        "Temperature;Thermocouple;Voltage;Volume Flow RateRMS;anomaly;changepoint\n"
        "2020-01-01 00:00:00;0.027;0.040;1.6;0.05;70.3;25.1;219.6;32.1;0;0\n",
        encoding="utf-8",
    )
    config = tmp_path / "devices.yaml"
    config.write_text(
        "devices:\n"
        "  dev-01:\n"
        f"    file: {csv_path.as_posix()}\n"
        "    offset_seconds: 0\n"
        "    channels: all\n"
        "defaults:\n"
        "  interval_seconds: 1\n"
        "  mqtt_port: 8883\n"
        "  topic_template: \"device/{device_id}/reading\"\n",
        encoding="utf-8",
    )

    start = time.monotonic()
    completed = subprocess.run(
        [
            sys.executable,
            str(simulator_dir / "simulator.py"),
            "--dry-run",
            "--config", str(config),
            "--devices", "dev-01",
            "--duration", "1",
        ],
        cwd=simulator_dir,
        capture_output=True,
        timeout=20,
    )
    elapsed = time.monotonic() - start

    assert completed.returncode == 0, completed.stderr.decode()
    assert elapsed < 10

