"""Baseline nguong co dinh de so sanh voi mo hinh (FR-10).

Canh bao khi mot kenh vuot khoi [mean - k*sigma, mean + k*sigma]
cua du lieu binh thuong (k mac dinh = 3).
"""

import numpy as np


def threshold_baseline(metrics: np.ndarray, k: float = 3.0):
    """Tra (mean, sigma) moi kenh tu du lieu binh thuong.

    metrics: mang (n_samples, n_channels) chi gom du lieu binh thuong.
    """
    mean = metrics.mean(axis=0)
    sigma = metrics.std(axis=0)
    return mean, sigma


def predict(metrics: np.ndarray, mean: np.ndarray, sigma: np.ndarray, k: float = 3.0) -> np.ndarray:
    """Tra nhan 0/1 cho tung mau: 1 neu bat ky kenh nao vuot nguong."""
    z = np.abs(metrics - mean) / np.maximum(sigma, 1e-12)
    return (z.max(axis=1) > k).astype(int)
