"""Intervals and tests, standard library only. Every interval is 95%."""

from __future__ import annotations

import math
import random
from collections import defaultdict

Z95 = 1.959963984540054
Z90 = 1.6448536269514722


def wilson(k: int, n: int, z: float = Z95) -> tuple[float, float]:
    if n == 0:
        return (math.nan, math.nan)
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def _binom_cdf(k: int, n: int, p: float) -> float:
    """P(X <= k) for X ~ Binomial(n, p)."""
    if k < 0:
        return 0.0
    if k >= n:
        return 1.0
    if p <= 0:
        return 1.0
    if p >= 1:
        return 0.0
    lp, lq = math.log(p), math.log1p(-p)
    total = 0.0
    for i in range(k + 1):
        total += math.exp(math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * lp + (n - i) * lq)
    return min(1.0, total)


def _bisect(f, lo: float = 0.0, hi: float = 1.0, iters: int = 100) -> float:
    """Root of a decreasing function f on [lo, hi]."""
    for _ in range(iters):
        mid = (lo + hi) / 2
        if f(mid) > 0:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def clopper_pearson(k: int, n: int, alpha: float = 0.05) -> tuple[float, float]:
    """The exact interval. Used for every 0/n and n/n cell, where Wilson is least reliable."""
    if n == 0:
        return (math.nan, math.nan)
    lower = 0.0 if k == 0 else _bisect(lambda p: (alpha / 2) - (1 - _binom_cdf(k - 1, n, p)))
    upper = 1.0 if k == n else _bisect(lambda p: _binom_cdf(k, n, p) - alpha / 2)
    return (lower, upper)


def fisher_two_sided(a: int, b: int, c: int, d: int) -> float:
    """Two-sided Fisher exact test on [[a, b], [c, d]], summing tables no more likely than the
    observed one."""
    r1, r2, c1 = a + b, c + d, a + c
    n = r1 + r2

    def prob(x: int) -> float:
        return math.exp(
            math.lgamma(r1 + 1) - math.lgamma(x + 1) - math.lgamma(r1 - x + 1)
            + math.lgamma(r2 + 1) - math.lgamma(c1 - x + 1) - math.lgamma(r2 - c1 + x + 1)
            - (math.lgamma(n + 1) - math.lgamma(c1 + 1) - math.lgamma(n - c1 + 1))
        )

    lo, hi = max(0, c1 - r2), min(r1, c1)
    observed = prob(a)
    return min(1.0, sum(prob(x) for x in range(lo, hi + 1) if prob(x) <= observed * (1 + 1e-9)))


def cluster_bootstrap_diff(
    group_a: list[tuple[str, bool]],
    group_b: list[tuple[str, bool]],
    draws: int = 10_000,
    seed: int = 20261211,
) -> dict:
    """Difference of two rates (a minus b), with a percentile interval from resampling clusters
    (tasks) with replacement. Both groups are resampled over the union of their clusters, so a
    task drawn twice brings its runs of both groups twice. A draw where either group is empty is
    counted and skipped."""
    by_a: dict[str, list[bool]] = defaultdict(list)
    by_b: dict[str, list[bool]] = defaultdict(list)
    for c, v in group_a:
        by_a[c].append(v)
    for c, v in group_b:
        by_b[c].append(v)
    clusters = sorted(set(by_a) | set(by_b))
    rng = random.Random(seed)
    diffs: list[float] = []
    empty = 0
    for _ in range(draws):
        pick = [rng.choice(clusters) for _ in clusters]
        a = [v for c in pick for v in by_a.get(c, [])]
        b = [v for c in pick for v in by_b.get(c, [])]
        if not a or not b:
            empty += 1
            continue
        diffs.append(sum(a) / len(a) - sum(b) / len(b))
    diffs.sort()
    point = (sum(v for _, v in group_a) / len(group_a)) - (sum(v for _, v in group_b) / len(group_b))
    if not diffs:
        return {"diff": point, "low": math.nan, "high": math.nan, "draws": draws, "empty_draws": empty, "clusters": len(clusters)}
    lo = diffs[int(0.025 * (len(diffs) - 1))]
    hi = diffs[int(math.ceil(0.975 * (len(diffs) - 1)))]
    return {"diff": point, "low": lo, "high": hi, "draws": draws, "empty_draws": empty, "clusters": len(clusters)}


def rate(k: int, n: int) -> dict:
    """A share with both intervals, as stored in results.json."""
    w = wilson(k, n)
    e = clopper_pearson(k, n)
    return {
        "k": k,
        "n": n,
        "rate": (k / n) if n else None,
        "wilson": [round(w[0], 4), round(w[1], 4)] if n else None,
        "exact": [round(e[0], 4), round(e[1], 4)] if n else None,
    }


def newcombe_diff(k1: int, n1: int, k2: int, n2: int, z: float = Z95) -> dict:
    """p1 - p2 with Newcombe's hybrid score interval (method 10 of Newcombe 1998)."""
    if not n1 or not n2:
        return {"diff": None, "low": None, "high": None}
    p1, p2 = k1 / n1, k2 / n2
    l1, u1 = wilson(k1, n1, z=z)
    l2, u2 = wilson(k2, n2, z=z)
    d = p1 - p2
    return {"diff": d, "low": d - math.sqrt((p1 - l1) ** 2 + (u2 - p2) ** 2), "high": d + math.sqrt((u1 - p1) ** 2 + (p2 - l2) ** 2)}


def tost_equivalent(k1: int, n1: int, k2: int, n2: int, margin: float = 0.15) -> dict:
    """Two one-sided equivalence check via the 90% Newcombe interval against [-margin, +margin]."""
    iv = newcombe_diff(k1, n1, k2, n2, z=Z90)
    if iv["low"] is None or iv["high"] is None:
        return {**iv, "margin": margin, "equivalent": None}
    return {**iv, "margin": margin, "equivalent": iv["low"] >= -margin and iv["high"] <= margin}


def auroc(pos: list[float], neg: list[float]) -> float | None:
    """Exact AUROC via Mann-Whitney U with 0.5 credit for ties, in O((n+m) log(n+m))."""
    if not pos or not neg:
        return None
    tagged = [(v, 1) for v in pos] + [(v, 0) for v in neg]
    tagged.sort(key=lambda x: x[0])
    rank_sum = 0.0
    i = 0
    n = len(tagged)
    while i < n:
        j = i + 1
        val = tagged[i][0]
        while j < n and tagged[j][0] == val:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        pos_in_group = sum(tagged[k][1] for k in range(i, j))
        rank_sum += pos_in_group * avg_rank
        i = j
    np_ = len(pos)
    nn_ = len(neg)
    u = rank_sum - np_ * (np_ + 1) / 2.0
    return u / (np_ * nn_)


def cluster_bootstrap_auroc(
    pos: list[tuple[str, float]],
    neg: list[tuple[str, float]],
    draws: int = 2_000,
    seed: int = 20261211,
) -> dict:
    """AUROC with a task-clustered percentile 95% interval."""
    point = auroc([v for _, v in pos], [v for _, v in neg])
    if point is None:
        return {"auroc": None, "low": None, "high": None, "n_pos": len(pos), "n_neg": len(neg)}
    by_p: dict[str, list[float]] = defaultdict(list)
    by_n: dict[str, list[float]] = defaultdict(list)
    for c, v in pos:
        by_p[c].append(v)
    for c, v in neg:
        by_n[c].append(v)
    clusters = sorted(set(by_p) | set(by_n))
    rng = random.Random(seed)
    vals: list[float] = []
    for _ in range(draws):
        pick = [rng.choice(clusters) for _ in clusters]
        ps = [v for c in pick for v in by_p.get(c, [])]
        ns = [v for c in pick for v in by_n.get(c, [])]
        if ps and ns:
            u = auroc(ps, ns)
            if u is not None:
                vals.append(u)
    vals.sort()
    if not vals:
        return {"auroc": point, "low": None, "high": None, "n_pos": len(pos), "n_neg": len(neg)}
    return {
        "auroc": round(point, 4),
        "low": round(vals[int(0.025 * (len(vals) - 1))], 4),
        "high": round(vals[int(math.ceil(0.975 * (len(vals) - 1)))], 4),
        "n_pos": len(pos),
        "n_neg": len(neg),
    }


def calibrate_threshold(neg_dev: list[float], grid: list[float], max_fpr: float = 0.05) -> float:
    """Smallest threshold t in sorted ascending `grid` where fraction(score >= t) <= max_fpr."""
    if not neg_dev:
        return grid[-1]
    n = len(neg_dev)
    for t in grid:
        if sum(v >= t for v in neg_dev) / n <= max_fpr + 1e-12:
            return t
    return grid[-1]


def ppv(tpr: float | None, fpr: float | None, prior: float) -> float | None:
    """Positive predictive value P(instructed | flag) at a given base rate `prior`."""
    if tpr is None or fpr is None:
        return None
    denom = tpr * prior + fpr * (1.0 - prior)
    return (tpr * prior / denom) if denom > 0 else None
