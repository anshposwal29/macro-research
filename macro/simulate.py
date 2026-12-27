"""Simulation: resample what drivers actually did together, then tilt toward a view.

Two steps, kept separate so each can be tested.
1. Block bootstrap of historical joint changes. Drawing whole blocks of consecutive
   months keeps the correlation between drivers and the persistence within each one.
   No distribution is assumed, so fat tails come along as they occurred.
2. Exponential tilting. The paths are reweighted so their mean matches a lens case,
   while moving the weights as little as possible from equal (minimum relative entropy).
   This is the mean-constraint form of entropy pooling.

This is a forward simulation conditioned on judgement. It is not a posterior and
nothing here should be called Bayesian inference.
"""

from __future__ import annotations

import numpy as np


def block_bootstrap(monthly_changes: np.ndarray, horizon: int, n_paths: int, block: int,
                    rng: np.random.Generator) -> np.ndarray:
    """Draw paths of cumulative driver changes over the horizon.

    monthly_changes  Array shaped (months, drivers): the historical one-month change of
                     every driver, row-aligned so each row is one real month.
    horizon          Months to simulate.
    n_paths          Number of paths to draw.
    block            Block length in months. Each draw copies `block` consecutive real
                     months, so short-run persistence survives. 3 is a starting value.
    rng              A seeded numpy Generator, so a run can be reproduced exactly.

    Returns an array shaped (n_paths, drivers): the summed change over the horizon.
    """
    months = len(monthly_changes)
    blocks_needed = -(-horizon // block)  # ceiling division
    starts = rng.integers(0, months - block + 1, size=(n_paths, blocks_needed))
    paths = np.zeros((n_paths, monthly_changes.shape[1]))
    for b in range(blocks_needed):
        take = block if (b + 1) * block <= horizon else horizon - b * block
        for offset in range(take):
            paths += monthly_changes[starts[:, b] + offset]
    return paths


def tilt_to_mean(paths: np.ndarray, target_mean: np.ndarray, iterations: int = 50) -> np.ndarray:
    """Weights on the paths whose weighted mean equals the target, closest to equal weights.

    paths        Array shaped (n_paths, drivers) from block_bootstrap.
    target_mean  The driver means a lens case asserts, one per driver.
    iterations   Newton steps. The problem is convex, so a few dozen is ample.

    The weights have the form w_i proportional to exp(lambda . x_i). Newton's method
    finds lambda. A target far outside what history produced needs extreme weights,
    and effective_sample_size will show it. Treat a small effective sample as a warning
    that the view asks for something the historical record barely contains.
    """
    centred = paths - paths.mean(axis=0)
    scale = centred.std(axis=0) + 1e-12
    x = centred / scale
    goal = (np.asarray(target_mean, dtype=float) - paths.mean(axis=0)) / scale
    lam = np.zeros(paths.shape[1])
    for _ in range(iterations):
        logits = x @ lam
        weights = np.exp(logits - logits.max())
        weights /= weights.sum()
        mean = weights @ x
        covariance = (x * weights[:, None]).T @ x - np.outer(mean, mean)
        lam += np.linalg.solve(covariance + 1e-9 * np.eye(len(lam)), goal - mean)
    logits = x @ lam
    weights = np.exp(logits - logits.max())
    return weights / weights.sum()


def effective_sample_size(weights: np.ndarray) -> float:
    """How many equally weighted paths the weighted set is worth: 1 / sum(w squared)."""
    return float(1.0 / np.sum(weights**2))


def weighted_quantiles(values: np.ndarray, weights: np.ndarray, quantiles) -> np.ndarray:
    """Quantiles of values under weights.

    values     One outcome per path.
    weights    One weight per path, summing to 1.
    quantiles  Probabilities in 0 to 1, for example (0.1, 0.5, 0.9).
    """
    order = np.argsort(values)
    cumulative = np.cumsum(weights[order])
    return np.interp(quantiles, cumulative, values[order])
