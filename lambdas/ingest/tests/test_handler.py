"""Test cho lambda ingest - chay bang: pytest (hoac make test)."""

from handler import validate_reading

VALID = {
    "device_id": "dev-01",
    "ts": "2026-10-09T10:00:00Z",
    "metrics": {
        "Accelerometer1RMS": 0.027, "Accelerometer2RMS": 0.040,
        "Current": 1.6, "Pressure": 0.05, "Temperature": 70.3,
        "Thermocouple": 25.1, "Voltage": 219.6, "RateRMS": 32.1,
    },
}


def test_valid_reading():
    assert validate_reading(VALID) is True


def test_missing_channel():
    reading = {"device_id": "dev-01", "ts": "2026-10-09T10:00:00Z", "metrics": {}}
    assert validate_reading(reading) is False


def test_missing_fields():
    assert validate_reading({"metrics": {}}) is False


# TODO: them test score_reading va handler (mock boto3)
