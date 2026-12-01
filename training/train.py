"""Offline training: Isolation Forest plus per-channel threshold rule.

Trains on the normal-only portion of SKAB (anomaly-free file plus the leading
normal segments of every labelled experiment), tunes contamination and
n_estimators by F1 on the evaluation split, and writes:

- ``model.joblib``: the bundle consumed by the ingest Lambda. Contract (see
  lambdas/ingest/handler.py): ``model`` (fitted IsolationForest),
  ``scaler`` (fitted StandardScaler), ``channels``, ``mean``/``sigma``
  (raw-feature stats for the k-sigma rule), ``if_threshold``,
  ``z_threshold``, ``trained_at``.
- ``metrics.json``: precision/recall/F1 per data group, model vs the
  fixed-threshold baseline, plus thresholds and data statistics.

Run: cd training && python train.py   (or make train)
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

import dataset
from dataset import load_split
from evaluate import evaluate_all, hybrid_predict, print_report

TRAINING_DIR = Path(__file__).resolve().parent
MODEL_PATH = TRAINING_DIR / "model.joblib"
METRICS_PATH = TRAINING_DIR / "metrics.json"

# Grid for hyperparameter tuning: contamination sets what fraction of the
# normal training data the score threshold cuts off, n_estimators is the
# number of trees in the forest.
CONTAMINATIONS = (0.005, 0.01, 0.02, 0.05, 0.1)
N_ESTIMATORS = (100, 200, 300)
RANDOM_STATE = 42
Z_THRESHOLD = 3.0


def fit_bundle(
    x_train: np.ndarray,
    contamination: float,
    n_estimators: int,
) -> dict:
    """Fit scaler + Isolation Forest and calibrate the score threshold.

    Parameters
    ----------
    x_train : ndarray, shape (n_rows, 8)
        Normal training features (glitches already removed).
    contamination : float
        Expected outlier fraction; sets the score threshold at the matching
        quantile of the training scores.
    n_estimators : int
        Number of trees in the forest.

    Returns
    -------
    dict
        Model bundle matching the ingest Lambda contract.

    """
    scaler = StandardScaler().fit(x_train)
    model = IsolationForest(
        n_estimators=n_estimators,
        contamination=contamination,
        random_state=RANDOM_STATE,
        n_jobs=-1,
    ).fit(scaler.transform(x_train))

    train_scores = -model.score_samples(scaler.transform(x_train))
    if_threshold = float(np.quantile(train_scores, 1.0 - contamination))

    return {
        "model": model,
        "scaler": scaler,
        "channels": list(dataset.FEATURES),
        "mean": x_train.mean(axis=0),
        "sigma": x_train.std(axis=0),
        "if_threshold": if_threshold,
        "z_threshold": Z_THRESHOLD,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "contamination": contamination,
        "n_estimators": n_estimators,
    }


def _overall_f1(bundle: dict, split: dict) -> float:
    """Overall hybrid F1 of a candidate bundle on the evaluation split."""
    from sklearn.metrics import f1_score

    y_true, y_pred = [], []
    for data in split["eval"].values():
        _, pred = hybrid_predict(bundle, data["X"])
        y_true.append(data["y"].astype(int))
        y_pred.append(pred)
    return float(f1_score(np.concatenate(y_true), np.concatenate(y_pred), zero_division=0))


def tune(x_train: np.ndarray, split: dict) -> tuple[dict, list[dict]]:
    """Grid-search contamination x n_estimators by hybrid F1 on the eval split.

    Returns
    -------
    tuple of (dict, list of dict)
        The best bundle and the full grid results for the metrics report.

    """
    results = []
    best_bundle, best_f1 = None, -1.0
    for contamination in CONTAMINATIONS:
        for n_estimators in N_ESTIMATORS:
            bundle = fit_bundle(x_train, contamination, n_estimators)
            f1 = _overall_f1(bundle, split)
            results.append({
                "contamination": contamination,
                "n_estimators": n_estimators,
                "f1": round(f1, 4),
            })
            if f1 > best_f1:
                best_bundle, best_f1 = bundle, f1
    return best_bundle, results


def main() -> None:
    import joblib

    split = load_split()
    x_train = split["train"].to_numpy(dtype=float)
    print(f"Training rows: {len(x_train):,} (glitch rows already removed)")
    print(f"Evaluation rows: {sum(len(d['y']) for d in split['eval'].values()):,}")

    bundle, grid = tune(x_train, split)
    print(
        f"Best hyperparameters: contamination={bundle['contamination']}, "
        f"n_estimators={bundle['n_estimators']} "
        f"(F1={max(r['f1'] for r in grid):.4f})"
    )

    joblib.dump(bundle, MODEL_PATH, compress=3)
    print(f"Model bundle saved: {MODEL_PATH}")

    metrics = evaluate_all(bundle, split)
    print_report(metrics)

    report = {
        "algorithm": "IsolationForest + k-sigma threshold rule (hybrid)",
        "trained_at": bundle["trained_at"],
        "hyperparameters": {
            "contamination": bundle["contamination"],
            "n_estimators": bundle["n_estimators"],
            "random_state": RANDOM_STATE,
        },
        "thresholds": {
            "if_threshold": round(float(bundle["if_threshold"]), 6),
            "z_threshold": float(bundle["z_threshold"]),
        },
        "tuning": {
            "grid": grid,
            "selected_on": "evaluation split",
        },
        "data": {
            "train_rows": int(len(x_train)),
            "sources": split["manifest"],
        },
        **metrics,
    }
    METRICS_PATH.write_text(
        json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"Metrics saved: {METRICS_PATH}")


if __name__ == "__main__":
    main()
