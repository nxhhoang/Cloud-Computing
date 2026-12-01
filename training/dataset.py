"""SKAB dataset loading and the train/evaluation split.

Data strategy:
- Training set: the complete anomaly-free file plus the leading normal segment
  of every labelled experiment (rows before the first positive ``anomaly`` or
  ``changepoint`` value). Labels are used only to find this cutoff and never
  appear as features.
- Evaluation set: the remaining rows of each labelled experiment, kept per
  group (valve1, valve2, other) so metrics can be reported per group.
- Startup glitches (Current > 20 A or Voltage < 100 V) are removed from the
  training data only; evaluation data is kept untouched.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_ROOT = REPO_ROOT / "data" / "SKAB"

FEATURES = [
    "Accelerometer1RMS",
    "Accelerometer2RMS",
    "Current",
    "Pressure",
    "Temperature",
    "Thermocouple",
    "Voltage",
    "RateRMS",
]
COLUMN_ALIASES = {"Volume Flow RateRMS": "RateRMS"}
GROUPS = ("valve1", "valve2", "other")

# The anomaly-free file contains pump start-up glitches where Current jumps to
# ~233 A and Voltage drops to ~1 V while the normal operating level is around
# 2.5 A and 228 V; these bounds separate the glitches from real readings.
GLITCH_CURRENT_MAX = 20.0
GLITCH_VOLTAGE_MIN = 100.0


def read_skab_csv(path: str | Path) -> pd.DataFrame:
    """Read a SKAB CSV (semicolon-separated) and normalize column names."""
    frame = pd.read_csv(path, sep=";")
    frame.columns = [str(col).strip() for col in frame.columns]
    frame = frame.rename(columns=COLUMN_ALIASES)
    missing = [name for name in FEATURES if name not in frame.columns]
    if missing:
        raise ValueError(f"{path} is missing sensor columns: {missing}")
    return frame


def feature_matrix(frame: pd.DataFrame) -> pd.DataFrame:
    """Select the 8 feature columns, coerced to numeric values."""
    features = frame.loc[:, FEATURES].copy()
    for column in FEATURES:
        features[column] = pd.to_numeric(features[column], errors="coerce")
    return features.replace([np.inf, -np.inf], np.nan)


def drop_glitch_rows(features: pd.DataFrame) -> pd.DataFrame:
    """Remove pump start-up glitches from training data."""
    keep = (features["Current"] <= GLITCH_CURRENT_MAX) & (
        features["Voltage"] >= GLITCH_VOLTAGE_MIN
    )
    return features.loc[keep].dropna(how="all")


def _normal_prefix(frame: pd.DataFrame) -> tuple[pd.DataFrame, int | None]:
    """Cut the leading rows before the first positive anomaly/changepoint."""
    masks = []
    for label_col in ("anomaly", "changepoint"):
        if label_col in frame.columns:
            values = pd.to_numeric(frame[label_col], errors="coerce").fillna(0)
            masks.append(values.to_numpy() > 0)
    if not masks:
        raise ValueError("labelled experiments must contain anomaly/changepoint columns")
    first_positive = np.flatnonzero(np.logical_or.reduce(masks))
    cutoff = int(first_positive[0]) if len(first_positive) else len(frame)
    return frame.iloc[:cutoff], cutoff


def load_split(data_root: str | Path = DATA_ROOT) -> dict:
    """Build the training matrix and the per-group evaluation sets.

    Returns
    -------
    dict
        ``train``: DataFrame of normal training rows (glitches removed);
        ``eval``: {group: {"X": DataFrame, "y": ndarray}} using the ``anomaly``
        column as ground truth;
        ``manifest``: per-file rows selected for training.

    """
    root = Path(data_root)
    train_parts = []
    manifest = []

    anomaly_free_path = root / "anomaly-free" / "anomaly-free.csv"
    if not anomaly_free_path.is_file():
        raise FileNotFoundError(
            f"Dataset not found at {root}. Run ./scripts/fetch_skab.sh first."
        )
    anomaly_free = feature_matrix(read_skab_csv(anomaly_free_path))
    anomaly_free = drop_glitch_rows(anomaly_free)
    train_parts.append(anomaly_free)
    manifest.append({
        "source": "anomaly-free/anomaly-free.csv",
        "train_rows": int(len(anomaly_free)),
        "cutoff_index": None,
    })

    eval_sets: dict[str, dict] = {}
    for group in GROUPS:
        group_dir = root / group
        if not group_dir.is_dir():
            continue
        paths = sorted(
            group_dir.glob("*.csv"),
            key=lambda p: (0, int(p.stem)) if p.stem.isdigit() else (1, p.name),
        )
        x_parts, y_parts = [], []
        for path in paths:
            frame = read_skab_csv(path)
            if "anomaly" not in frame.columns:
                raise ValueError(f"{path} has no anomaly label for evaluation")
            prefix, cutoff = _normal_prefix(frame)
            prefix_features = drop_glitch_rows(feature_matrix(prefix))
            train_parts.append(prefix_features)
            manifest.append({
                "source": f"{group}/{path.name}",
                "train_rows": int(len(prefix_features)),
                "cutoff_index": cutoff,
            })

            remainder = frame.iloc[cutoff:]
            x_parts.append(feature_matrix(remainder))
            y_parts.append(
                pd.to_numeric(remainder["anomaly"], errors="coerce").fillna(0).to_numpy()
            )
        eval_sets[group] = {
            "X": pd.concat(x_parts, ignore_index=True),
            "y": np.concatenate(y_parts),
        }

    train = (
        pd.concat(train_parts, ignore_index=True)
        .dropna(how="any")
        .reset_index(drop=True)
    )
    return {"train": train, "eval": eval_sets, "manifest": manifest}
