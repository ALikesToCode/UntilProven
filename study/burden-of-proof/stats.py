"""Intervals and tests. Standard library only, and every draw is seeded, so a rerun prints the same digits."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from collections.abc import Hashable, Iterable

Z95 = 1.959963984540054


def wilson(k: int, n: int) -> tuple[float, float]:
    """95% Wilson score interval of a share."""
    if n == 0:
        return (0.0, 1.0)
    p, z2 = k / n, Z95 * Z95
    centre = (p + z2 / (2 * n)) / (1 + z2 / n)
    half = Z95 * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / (1 + z2 / n)
    return (max(0.0, centre - half), min(1.0, centre + half))


def percentiles(values: list[float]) -> tuple[float, float]:
    values = sorted(values)
    return values[int(0.025 * len(values))], values[min(len(values) - 1, math.ceil(0.975 * len(values)) - 1)]


def cluster_bootstrap(units: Iterable[tuple[Hashable, float, float]], draws: int = 10000, seed: int = 20261223) -> tuple[float, float]:
    """95% interval of sum(top) / sum(bottom), drawing whole clusters (tasks) with replacement.

    units: (cluster, top, bottom). For a paired difference between two rules, top is the difference."""
    sums: dict[Hashable, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for cluster, top, bottom in units:
        sums[cluster][0] += top
        sums[cluster][1] += bottom
    parts, rng, found = [tuple(v) for v in sums.values()], random.Random(seed), []
    for _ in range(draws):
        drawn = rng.choices(parts, k=len(parts))
        bottom = sum(b for _, b in drawn)
        if bottom:
            found.append(sum(t for t, _ in drawn) / bottom)
    return percentiles(found) if found else (float("nan"), float("nan"))


def mcnemar(b: int, c: int) -> float:
    """Two-sided exact McNemar test on the two kinds of discordant pairs."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, i) for i in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)
