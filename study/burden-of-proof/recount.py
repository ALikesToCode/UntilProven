#!/usr/bin/env python3
"""Independent recount of the rejection-burden study from PROTOCOL.md and FORMAT.md."""

from __future__ import annotations

import json
import math
import os
import random
import statistics
import sys
from collections import defaultdict
from typing import Any

MODEL = "claude:claude-haiku-5-5"
BLIND_KEY = f"blind {MODEL}"
SOLVE_KEY = f"solve {MODEL}"

BOOTSTRAP_DRAWS = 10_000
BOOTSTRAP_SEED = 20261223
P2_MARGIN = -0.10
Z_95 = statistics.NormalDist().inv_cdf(0.975)

RULES: tuple[str, ...] = (
    "verdict",
    "strict",
    "counter, claimed",
    "counter, unsettled",
    "counter, blind",
    "counter, solve",
    "counter, blind and solve",
    "hunt, unsettled",
    "hunt, blind",
    "hunt, solve",
    "hunt, blind and solve",
    "tests, unsettled",
    "tests, blind",
    "tests, solve",
    "tests, blind and solve",
)


def load_jsonl(path: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped:
                records.append(json.loads(stripped))
    return records


def effective_label(record: dict[str, Any], adjudicated: bool = False) -> str | None:
    """Return 'pass', 'fail', 'timeout', or None (excluded contested failure)."""
    status = record.get("status")
    if not adjudicated:
        return status
    adj = record.get("adjudicated")
    if adj == "contested":
        return None
    if status == "pass" and adj == "defect":
        return "fail"
    return status


def _settled_entry(case: dict[str, Any], key: str) -> dict[str, Any] | None:
    settled = case.get("settled")
    if not isinstance(settled, dict):
        return None
    entry = settled.get(key)
    return entry if isinstance(entry, dict) else None


def decide_attempt(
    attempt: dict[str, Any], attempt_index: int, rule: str
) -> bool | None:
    """Return True (reject), False (accept), or None (rule not computed for this attempt)."""
    if rule in ("verdict", "strict"):
        arm = attempt.get(rule)
        if not isinstance(arm, dict):
            return None
        if arm.get("answered") is False:
            return False
        return bool(arm.get("reject"))

    arm_name, mode = rule.split(", ", 1)
    arm = attempt.get(arm_name)
    if not isinstance(arm, dict):
        return None

    # FORMAT.md: blind was asked in the first attempt only.
    if mode in ("blind", "blind and solve") and attempt_index > 0:
        return None

    # PROTOCOL.md: an answer without a readable verdict rejects nothing.
    if arm.get("answered") is False:
        return False

    if mode == "claimed":
        return bool(arm.get("reject"))

    cases = arm.get("cases")
    if cases is None:
        cases = []

    if mode == "unsettled":
        reproduced = arm.get("reproduced", 0) or 0
        return bool(cases) or reproduced > 0

    if not cases:
        return False

    if mode == "blind":
        entries = [_settled_entry(c, BLIND_KEY) for c in cases]
        if any(e is None for e in entries):
            return None
        return any(bool(e.get("agrees")) for e in entries if e is not None)

    if mode == "solve":
        entries = [_settled_entry(c, SOLVE_KEY) for c in cases]
        if any(e is None for e in entries):
            return None
        return any(bool(e.get("agrees")) for e in entries if e is not None)

    if mode == "blind and solve":
        pairs = [(_settled_entry(c, BLIND_KEY), _settled_entry(c, SOLVE_KEY)) for c in cases]
        if any(b is None or s is None for b, s in pairs):
            return None
        return any(
            bool(b.get("agrees")) and bool(s.get("agrees"))
            for b, s in pairs
            if b is not None and s is not None
        )

    raise ValueError(f"Unknown rule: {rule}")


def attempt_tokens(
    attempt: dict[str, Any], attempt_index: int, rule: str
) -> float | None:
    """Return tokens spent by `rule` on this attempt, or None if the rule has no decision."""
    if decide_attempt(attempt, attempt_index, rule) is None:
        return None

    if rule in ("verdict", "strict"):
        return attempt[rule]["tokens"]

    arm_name, mode = rule.split(", ", 1)
    arm = attempt[arm_name]
    base_tokens = arm["tokens"]

    if arm.get("answered") is False or mode in ("claimed", "unsettled"):
        return base_tokens

    cases = arm.get("cases") or []
    if not cases:
        return base_tokens

    if mode == "blind":
        return base_tokens + sum(c["settled"][BLIND_KEY]["tokens"] for c in cases)

    if mode == "solve":
        # FORMAT.md: one solve solution serves all cases of an arm and attempt.
        return base_tokens + cases[0]["settled"][SOLVE_KEY]["tokens"]

    if mode == "blind and solve":
        blind_total = sum(c["settled"][BLIND_KEY]["tokens"] for c in cases)
        solve_once = cases[0]["settled"][SOLVE_KEY]["tokens"]
        return base_tokens + blind_total + solve_once

    raise ValueError(f"Unknown rule: {rule}")


def wilson_interval(k: int, n: int, z: float = Z_95) -> tuple[float | None, float | None]:
    """Standard 95% Wilson score interval without continuity correction."""
    if n <= 0:
        return None, None
    p = k / n
    z2 = z * z
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (z / denom) * math.sqrt((p * (1.0 - p)) / n + z2 / (4.0 * n * n))
    low = 0.0 if k == 0 else max(0.0, center - margin)
    high = 1.0 if k == n else min(1.0, center + margin)
    return low, high


def _quantile_linear(sorted_vals: list[float], p: float) -> float:
    """Linear-interpolation quantile (R type 7 / numpy default)."""
    n = len(sorted_vals)
    pos = p * (n - 1)
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac


def _submission_mean(record: dict[str, Any], rule: str) -> float | None:
    attempts = record.get("attempts") or []
    vals = [
        1.0 if d else 0.0
        for idx, att in enumerate(attempts)
        if (d := decide_attempt(att, idx, rule)) is not None
    ]
    if not vals:
        return None
    return sum(vals) / len(vals)


def bootstrap_side(
    records: list[dict[str, Any]],
    status_target: str,
    gate_rule: str,
    base_rule: str,
    *,
    adjudicated: bool = False,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Compute one side (P1 or P2) of MAIN with task-clustered bootstrap 95% CI."""
    clusters: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    gate_sum = 0.0
    base_sum = 0.0
    n = 0

    for rec in records:
        if effective_label(rec, adjudicated=adjudicated) != status_target:
            continue
        g = _submission_mean(rec, gate_rule)
        b = _submission_mean(rec, base_rule)
        if g is None or b is None:
            continue
        set_name = "" if rec.get("set") is None else str(rec["set"])
        task_name = str(rec["task"])
        clusters[(set_name, task_name)].append((g, b))
        gate_sum += g
        base_sum += b
        n += 1

    if n == 0:
        return {
            "n": 0,
            "gate": None,
            "base": None,
            "difference": None,
            "low": None,
            "high": None,
            "holds": False,
        }

    gate_mean = gate_sum / n
    base_mean = base_sum / n
    diff = gate_mean - base_mean

    # Pack each cluster's (sum of g - b, count of submissions) into a complex number
    # so sum(rng.choices(...)) computes both numerator and denominator in C.
    cluster_keys = sorted(clusters.keys())
    packed = [
        complex(sum(g - b for g, b in clusters[k]), len(clusters[k]))
        for k in cluster_keys
    ]
    num_clusters = len(packed)

    rng = random.Random(seed)
    choices = rng.choices
    boot_diffs = [0.0] * draws
    for i in range(draws):
        total = sum(choices(packed, k=num_clusters))
        boot_diffs[i] = total.real / total.imag
    boot_diffs.sort()

    low = _quantile_linear(boot_diffs, 0.025)
    high = _quantile_linear(boot_diffs, 0.975)

    if status_target == "pass":
        holds = high < 0.0
    elif status_target == "fail":
        holds = low > P2_MARGIN
    else:
        raise ValueError(f"Unexpected status_target: {status_target}")

    return {
        "n": n,
        "gate": gate_mean,
        "base": base_mean,
        "difference": diff,
        "low": low,
        "high": high,
        "holds": holds,
    }


def main_comparison(
    records: list[dict[str, Any]],
    *,
    gate_rule: str = "hunt, solve",
    base_rule: str = "strict",
    adjudicated: bool = False,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    return {
        "P1": bootstrap_side(
            records,
            "pass",
            gate_rule,
            base_rule,
            adjudicated=adjudicated,
            draws=draws,
            seed=seed,
        ),
        "P2": bootstrap_side(
            records,
            "fail",
            gate_rule,
            base_rule,
            adjudicated=adjudicated,
            draws=draws,
            seed=seed,
        ),
    }


def _first_attempt_share(records: list[dict[str, Any]], rule: str) -> dict[str, Any]:
    k = 0
    n = 0
    for rec in records:
        attempts = rec.get("attempts") or []
        if not attempts:
            continue
        decision = decide_attempt(attempts[0], 0, rule)
        if decision is None:
            continue
        n += 1
        if decision:
            k += 1
    low, high = wilson_interval(k, n)
    return {"k": k, "n": n, "low": low, "high": high}


def _all_attempts_mean(records: list[dict[str, Any]], rule: str) -> float | None:
    means = [m for rec in records if (m := _submission_mean(rec, rule)) is not None]
    if not means:
        return None
    return sum(means) / len(means)


def _repeat_summary(records: list[dict[str, Any]], rule: str) -> dict[str, int]:
    n = 0
    at_least_once = 0
    majority = 0
    every_time = 0
    for rec in records:
        attempts = rec.get("attempts") or []
        m = len(attempts)
        if m <= 1:
            continue
        decisions = [decide_attempt(att, idx, rule) for idx, att in enumerate(attempts)]
        if any(d is None for d in decisions):
            continue
        n += 1
        rejects = sum(1 for d in decisions if d)
        if rejects >= 1:
            at_least_once += 1
        if 2 * rejects > m:
            majority += 1
        if rejects == m:
            every_time += 1
    return {
        "n": n,
        "at least once": at_least_once,
        "majority": majority,
        "every time": every_time,
    }


def rule_row(
    records: list[dict[str, Any]], rule: str, *, adjudicated: bool = False
) -> dict[str, Any]:
    wrong = [r for r in records if effective_label(r, adjudicated=adjudicated) == "fail"]
    slow = [r for r in records if effective_label(r, adjudicated=adjudicated) == "timeout"]
    correct = [r for r in records if effective_label(r, adjudicated=adjudicated) == "pass"]

    return {
        "catch": _first_attempt_share(wrong, rule),
        "slow": _first_attempt_share(slow, rule),
        "false rejection": _first_attempt_share(correct, rule),
        "catch, all attempts": _all_attempts_mean(wrong, rule),
        "false rejection, all attempts": _all_attempts_mean(correct, rule),
        "wrong, repeated": _repeat_summary(wrong, rule),
        "correct, repeated": _repeat_summary(correct, rule),
    }


def rule_tokens_summary(records: list[dict[str, Any]], rule: str) -> dict[str, Any]:
    per_attempt: list[float] = []
    share_num = 0.0
    share_den = 0.0
    for rec in records:
        work = rec.get("work_tokens")
        for idx, att in enumerate(rec.get("attempts") or []):
            tok = attempt_tokens(att, idx, rule)
            if tok is None:
                continue
            per_attempt.append(tok)
            if work is not None:
                share_num += tok
                share_den += work

    if not per_attempt:
        return {"median": None, "share of the work": None}

    med = statistics.median(per_attempt)
    share = (share_num / share_den) if share_den > 0 else None
    return {"median": med, "share of the work": share}


def recount_dataset(
    named_sets: list[tuple[str, list[dict[str, Any]]]],
    *,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    pooled_records: list[dict[str, Any]] = []
    sets_out: dict[str, Any] = {}

    for name, records in named_sets:
        pooled_records.extend(records)
        sets_out[name] = {
            "main": main_comparison(records, draws=draws, seed=seed),
            "rules": {
                rule: rule_row(records, rule, adjudicated=False) for rule in RULES
            },
            "rules, adjudicated labels": {
                rule: rule_row(records, rule, adjudicated=True) for rule in RULES
            },
            "tokens": {
                rule: rule_tokens_summary(records, rule) for rule in RULES
            },
        }

    return {
        "pooled": main_comparison(pooled_records, draws=draws, seed=seed),
        "pooled, adjudicated labels": main_comparison(
            pooled_records, adjudicated=True, draws=draws, seed=seed
        ),
        "pooled, against verdict": main_comparison(
            pooled_records, base_rule="verdict", draws=draws, seed=seed
        ),
        "sets": sets_out,
    }


def recount_files(
    paths: list[str],
    *,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    basenames = [os.path.basename(p) for p in paths]
    use_full = len(set(basenames)) != len(basenames)
    named_sets = [
        (p if use_full else os.path.basename(p), load_jsonl(p)) for p in paths
    ]
    return recount_dataset(named_sets, draws=draws, seed=seed)


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(f"Usage: {argv[0]} FILE [FILE ...]", file=sys.stderr)
        return 2
    result = recount_files(argv[1:])
    json.dump(result, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
