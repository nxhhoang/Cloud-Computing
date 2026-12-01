"""Fixed-threshold baseline the trained model is compared against.

An alert is raised when any channel leaves the [mean - k*sigma, mean + k*sigma]
band of the normal training data (k defaults to 3).
"""

import numpy as np


def threshold_baseline(metrics: np.ndarray, k: float = 3.0):
    """Compute per-channel (mean, sigma) from normal data.

    Parameters
    ----------
    metrics : ndarray, shape (n_samples, n_channels)
        Normal training data only.
    k : float, optional
        Number of sigmas the band extends on each side (unused here, kept
        for API symmetry with :func:`predict`).

    Returns
    -------
    tuple of (ndarray, ndarray)
        Per-channel mean and standard deviation.

    """
    mean = metrics.mean(axis=0)
    sigma = metrics.std(axis=0)
    return mean, sigma


def predict(metrics: np.ndarray, mean: np.ndarray, sigma: np.ndarray, k: float = 3.0) -> np.ndarray:
    """Label each sample: 1 when any channel leaves the k-sigma band.

    Parameters
    ----------
    metrics : ndarray, shape (n_samples, n_channels)
        Samples to label.
    mean : ndarray, shape (n_channels,)
        Per-channel mean of the normal data.
    sigma : ndarray, shape (n_channels,)
        Per-channel standard deviation of the normal data.
    k : float, optional
        Number of sigmas for the band (default 3).

    Returns
    -------
    ndarray
        Binary labels, 1 = anomaly.

    """
    z = np.abs(metrics - mean) / np.maximum(sigma, 1e-12)
    return (z.max(axis=1) > k).astype(int)
