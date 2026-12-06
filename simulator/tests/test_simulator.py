"""Tests for the simulator payload and the contract with the ingest Lambda.

These tests run without AWS or the SKAB dataset: CSV rows are synthetic, so
the suite is safe to run on CI.
"""

import threading
import time

import pytest
from simulator import (
    CSV_COLUMN_MAPPING,
    REQUIRED_CHANNELS,
    build_reading_payload,
    find_cert_file,
    load_config,
    load_env_defaults,
    resolve_data_path,
    run_device_simulator,
)

CSV_ROW = {
    "datetime": "2020-01-31 11:59:12",
    "Accelerometer1RMS": "0.027",
    "Accelerometer2RMS": "0.040",
    "Current": "1.6",
    "Pressure": "0.05",
    "Temperature": "70.3",
    "Thermocouple": "25.1",
    "Voltage": "219.6",
    "Volume Flow RateRMS": "32.1",
    "anomaly": "0",
    "changepoint": "0",
}


def test_column_mapping_covers_all_channels():
    mapped = {CSV_COLUMN_MAPPING.get(col, col) for col in CSV_ROW}
    for channel in REQUIRED_CHANNELS:
        assert channel in mapped


def test_payload_passes_ingest_validation():
    import handler as ingest

    reading = build_reading_payload("dev-01", CSV_ROW, "all")
    assert ingest.validate_reading(reading) is True


def test_payload_shape_and_skipped_columns():
    reading = build_reading_payload("dev-01", CSV_ROW, "all")
    assert reading["device_id"] == "dev-01"
    assert set(reading["metrics"]) == set(REQUIRED_CHANNELS)
    # Labels and timestamps never reach the metrics payload
    assert "anomaly" not in reading["metrics"]
    assert "changepoint" not in reading["metrics"]
    assert reading["metrics"]["RateRMS"] == pytest.approx(32.1)
    # ts is UTC ISO-8601 in Z format, parsable by the ingest Lambda
    assert reading["ts"].endswith("Z")
    from datetime import datetime

    datetime.fromisoformat(reading["ts"].replace("Z", "+00:00"))


def test_payload_includes_sent_at_for_latency_measurements():
    import re
    from datetime import datetime

    reading = build_reading_payload("dev-01", CSV_ROW, "all")
    assert "sent_at" in reading
    # millisecond precision so sub-second latency can be measured
    assert re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$", reading["sent_at"])
    datetime.fromisoformat(reading["sent_at"].replace("Z", "+00:00"))


def test_payload_can_omit_sent_at():
    reading = build_reading_payload("dev-01", CSV_ROW, "all", include_sent_at=False)
    assert "sent_at" not in reading


def test_channel_filter():
    reading = build_reading_payload("dev-01", CSV_ROW, ["Current", "Voltage"])
    assert set(reading["metrics"]) == {"Current", "Voltage"}


def test_load_config_resolves_devices():
    config = load_config("devices.yaml")
    devices = config["devices"]
    # At least 3 devices per the spec, 10 configured for the throughput check
    assert len(devices) >= 3
    assert config["defaults"]["mqtt_port"] == 8883
    assert config["defaults"]["topic_template"] == "device/{device_id}/reading"
    for dev_id, dev_cfg in devices.items():
        assert "file" in dev_cfg, f"{dev_id} has no assigned CSV file"


def test_resolve_data_path_finds_local_dataset():
    # data/SKAB is gitignored and may be absent (CI); only assert on this repo
    try:
        path = resolve_data_path("anomaly-free/anomaly-free.csv")
    except FileNotFoundError:
        pytest.skip("SKAB dataset not fetched locally")
    assert path.is_file()


def test_find_cert_file_prefers_terraform_names(tmp_path):
    (tmp_path / "certificate.pem.crt").write_text("cert")
    (tmp_path / "private.pem.key").write_text("key")
    (tmp_path / "AmazonRootCA1.pem").write_text("ca")
    assert find_cert_file(tmp_path, "cert").name == "certificate.pem.crt"
    assert find_cert_file(tmp_path, "ca").name == "AmazonRootCA1.pem"


def test_find_cert_file_accepts_console_download_names(tmp_path):
    # Certificates downloaded manually from the AWS console use these names
    (tmp_path / "device.pem.crt").write_text("cert")
    (tmp_path / "root-CA.crt").write_text("ca")
    assert find_cert_file(tmp_path, "cert").name == "device.pem.crt"
    assert find_cert_file(tmp_path, "ca").name == "root-CA.crt"


def test_find_cert_file_missing(tmp_path):
    with pytest.raises(FileNotFoundError):
        find_cert_file(tmp_path, "key")


def test_load_env_defaults_sets_only_missing_values(tmp_path, monkeypatch):
    import os

    env_file = tmp_path / ".env"
    env_file.write_text(
        "IOT_ENDPOINT=abc123-ats.iot.ap-southeast-1.amazonaws.com\n"
        "AWS_REGION=ap-southeast-1\n"
        "# comment\n"
        "\n",
        encoding="utf-8",
    )
    monkeypatch.delenv("IOT_ENDPOINT", raising=False)
    monkeypatch.setenv("AWS_REGION", "us-east-1")

    load_env_defaults(env_file)

    assert os.environ["IOT_ENDPOINT"] == "abc123-ats.iot.ap-southeast-1.amazonaws.com"
    assert os.environ["AWS_REGION"] == "us-east-1"  # existing wins


def test_dry_run_loop_publishes_and_stops(tmp_path):
    """One dry-run cycle on a 2-row CSV, stopped via the stop event."""
    header = ";".join(CSV_ROW)
    csv_path = tmp_path / "sample.csv"
    csv_path.write_text(
        header + "\n" + ";".join(str(v) for v in CSV_ROW.values()) + "\n"
        + ";".join(str(v) for v in CSV_ROW.values()) + "\n",
        encoding="utf-8",
    )

    device_cfg = {"file": str(csv_path), "offset_seconds": 0, "channels": "all"}
    defaults = {"interval_seconds": 0, "mqtt_port": 8883,
               "topic_template": "device/{device_id}/reading"}
    stop_event = threading.Event()

    worker = threading.Thread(
        target=run_device_simulator,
        args=("dev-01", device_cfg, defaults, "", tmp_path, True, stop_event),
        daemon=True,
    )
    worker.start()
    time.sleep(0.5)
    stop_event.set()
    worker.join(timeout=5)
    assert not worker.is_alive()
