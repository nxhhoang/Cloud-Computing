"""Evaluate the hybrid model against the fixed-threshold baseline.

Scoring mirrors the production path in the ingest Lambda
(lambdas/ingest/handler.py): a reading is an anomaly when the normalized
Isolation Forest score reaches ``if_threshold`` or any channel crosses the
k-sigma band. The baseline is the fixed k-sigma rule only (baseline.py).

Run standalone: cd training && python evaluate.py   (requires model.joblib)
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from sklearn.metrics import f1_score, precision_score, recall_score

import baseline

REPO_ROOT = Path(__file__).resolve().parents[1]
TRAINING_DIR = Path(__file__).resolve().parent


def load_bundle(path: str | Path = TRAINING_DIR / "model.joblib") -> dict:
    """Load the model bundle produced by train.py."""
    import joblib

    return joblib.load(path)


def hybrid_predict(bundle: dict, x) -> tuple[np.ndarray, np.ndarray]:
    """Score a feature matrix exactly like the ingest Lambda does.

    Parameters
    ----------
    bundle : dict
        Model bundle (see train.py).
    x : array-like, shape (n_samples, 8)
        Raw feature values in ``bundle["channels"]`` order.

    Returns
    -------
    tuple of (ndarray, ndarray)
        Anomaly scores in [0, 1] and binary predictions (1 = anomaly).

    """
    x = np.asarray(x, dtype=float)
    scaled = bundle["scaler"].transform(x)
    s_if = np.clip(-bundle["model"].score_samples(scaled), 0.0, 1.0)

    mean = np.asarray(bundle["mean"], dtype=float)
    sigma = np.maximum(np.asarray(bundle["sigma"], dtype=float), 1e-12)
    z = np.abs(x - mean) / sigma
    z_max = z.max(axis=1)
    k = float(bundle["z_threshold"])
    s_z = np.minimum(z_max / (2.0 * k), 1.0)

    scores = np.maximum(s_if, s_z)
    predictions = (s_if >= float(bundle["if_threshold"])) | (z_max > k)
    return scores, predictions.astype(int)


def _prf(y_true: np.ndarray, y_pred: np.ndarray) -> dict:
    return {
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
    }


def evaluate_all(bundle: dict, split: dict) -> dict:
    """Compute per-group and overall metrics for model and baseline.

    Parameters
    ----------
    bundle : dict
        Model bundle; its mean/sigma also drive the baseline.
    split : dict
        Output of dataset.load_split().

    Returns
    -------
    dict
        ``model``/``baseline`` metrics per group plus ``overall`` and the
        combined confusion counts.

    """
    mean = np.asarray(bundle["mean"], dtype=float)
    sigma = np.maximum(np.asarray(bundle["sigma"], dtype=float), 1e-12)

    y_true_all, y_model_all, y_base_all = [], [], []
    result = {"model": {}, "baseline": {}}
    for group, data in split["eval"].items():
        _, y_model = hybrid_predict(bundle, data["X"])
        y_base = baseline.predict(
            data["X"].to_numpy(dtype=float), mean, sigma, k=bundle["z_threshold"]
        )
        y_true = data["y"].astype(int)

        result["model"][group] = _prf(y_true, y_model)
        result["baseline"][group] = _prf(y_true, y_base)

        y_true_all.append(y_true)
        y_model_all.append(y_model)
        y_base_all.append(y_base)

    y_true = np.concatenate(y_true_all)
    y_model = np.concatenate(y_model_all)
    y_base = np.concatenate(y_base_all)
    result["model"]["overall"] = _prf(y_true, y_model)
    result["baseline"]["overall"] = _prf(y_true, y_base)
    result["counts"] = {
        "eval_rows": int(len(y_true)),
        "eval_anomalies": int(y_true.sum()),
        "model_flagged": int(y_model.sum()),
        "baseline_flagged": int(y_base.sum()),
    }
    return result


def print_report(metrics: dict) -> None:
    """Print a compact model-vs-baseline table to stdout."""
    print(f"\n{'group':<10} {'P (model)':>10} {'R (model)':>10} {'F1 (model)':>11}"
          f" {'P (base)':>10} {'R (base)':>10} {'F1 (base)':>11}")
    for group in list(metrics["model"]):
        m = metrics["model"][group]
        b = metrics["baseline"][group]
        print(f"{group:<10} {m['precision']:>10.4f} {m['recall']:>10.4f} {m['f1']:>11.4f}"
              f" {b['precision']:>10.4f} {b['recall']:>10.4f} {b['f1']:>11.4f}")
    counts = metrics["counts"]
    print(f"\nEval rows: {counts['eval_rows']:,} "
          f"(anomalies: {counts['eval_anomalies']:,}, "
          f"{100 * counts['eval_anomalies'] / counts['eval_rows']:.1f}%)")


def main() -> None:
    bundle = load_bundle()
    from dataset import load_split

    split = load_split()
    metrics = evaluate_all(bundle, split)
    print_report(metrics)


if __name__ == "__main__":
    main()
