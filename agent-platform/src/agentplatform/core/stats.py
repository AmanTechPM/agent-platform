"""Confidence intervals for the rates an agent's evidence reports."""

from __future__ import annotations

import math
from statistics import NormalDist


def wilson(k: int, n: int, confidence: float = 0.95) -> tuple[float, float]:
    """Two-sided Wilson score interval for k successes in n trials; (0, 1) when there are no trials."""
    if n <= 0:
        return 0.0, 1.0
    if not 0 <= k <= n:
        raise ValueError(f"k={k} must be between 0 and n={n}")
    z = NormalDist().inv_cdf((1 + confidence) / 2)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return max(0.0, centre - half), min(1.0, centre + half)


def trials_needed_for_zero_failures(upper_max: float, confidence: float = 0.95) -> int:
    """Smallest n for which 0 successes out of n gives a Wilson upper bound at or below ``upper_max``.

    With k = 0 the upper bound is z^2 / (n + z^2), so n >= z^2 (1 - u) / u.
    """
    z = NormalDist().inv_cdf((1 + confidence) / 2)
    n = math.ceil(z * z * (1 - upper_max) / upper_max - 1e-9)
    while wilson(0, n, confidence)[1] > upper_max:
        n += 1
    return n


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile (q in 0..100) of a non-empty list."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)
    rank = max(1, math.ceil(q / 100 * len(ordered)))
    return ordered[min(rank, len(ordered)) - 1]
