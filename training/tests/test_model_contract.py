"""Contract tests between the trained model bundle and the ingest Lambda.

The training flow (train.py) and the production scoring path
(lambdas/ingest/handler.py) evolve independently, so these tests verify that
a bundle produced by training still scores identically in production.

Run: cd training && pytest   (requires model.joblib from `make train`)
"""

import pathlib

import joblib
import numpy as np
import pytest

from evaluate import hybrid_predict

MODEL_PATH = pathlib.Path(__file__).resolve().parents[1] / "model.joblib"

requires_model = pytest.mark.skipif(
    not MODEL_PATH.is_file(), reason="model.joblib not trained yet (run make train)"
)

# Normal-ish reading shaped like the SKAB example payload.
READING = {
    "device_id": "dev-01",
    "ts": "2026-10-09T10:00:00Z",
    "metrics": {
        "Accelerometer1RMS": 0.027, "Accelerometer2RMS": 0.040,
        "Current": 1.6, "Pressure": 0.05, "Temperature": 70.3,
        "Thermocouple": 25.1, "Voltage": 219.6, "RateRMS": 32.1,
    },
}

# Feature order must match dataset.FEATURES.
FEATURE_ORDER = [
    "Accelerometer1RMS", "Accelerometer2RMS", "Current", "Pressure",
    "Temperature", "Thermocouple", "Voltage", "RateRMS",
]


def _reading_from_row(row) -> dict:
    reading = {
        "device_id": "dev-01",
        "ts": "2026-10-09T10:00:00Z",
        "metrics": {name: float(value) for name, value in zip(FEATURE_ORDER, row)},
    }
    return reading


@requires_model
def test_bundle_contains_ingest_contract_keys():
    bundle = joblib.load(MODEL_PATH)
    for key in ("model", "scaler", "channels", "mean", "sigma",
                "if_threshold", "z_threshold", "trained_at"):
        assert key in bundle, f"missing key: {key}"
    assert bundle["channels"] == FEATURE_ORDER
    assert len(np.asarray(bundle["mean"]).ravel()) == 8
    assert len(np.asarray(bundle["sigma"]).ravel()) == 8
    assert 0.0 <= bundle["if_threshold"] <= 1.0


@requires_model
def test_ingest_scores_real_bundle():
    import handler as ingest

    bundle = joblib.load(MODEL_PATH)
    score, label = ingest.score_reading(READING, bundle)
    assert 0.0 <= score <= 1.0
    assert label in ("normal", "anomaly")


@requires_model
def test_training_scores_match_ingest_scores():
    import handler as ingest

    bundle = joblib.load(MODEL_PATH)
    rows = np.array([
        [READING["metrics"][name] for name in FEATURE_ORDER],
        # A spike far outside the normal band.
        [v * 3 + 10 for v in (READING["metrics"][name] for name in FEATURE_ORDER)],
    ])
    scores, predictions = hybrid_predict(bundle, rows)

    for i, row in enumerate(rows):
        ingest_score, ingest_label = ingest.score_reading(_reading_from_row(row), bundle)
        assert (predictions[i] == 1) == (ingest_label == "anomaly")
        assert abs(scores[i] - ingest_score) < 1e-9
