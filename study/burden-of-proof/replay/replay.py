"""Recount archived decisions. This file is also the entry point of the standalone ZIP."""

import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict
from statistics import fmean, median
from zipfile import ZipFile

DIGEST = "6cb59cb0e3bd28ea64e4203220ed779378e9de259b62f5bde91b026419ab1ddc"
SEED = 20261223
DRAWS = 10_000


def records(data: bytes) -> list[dict]:
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError("decisions.jsonl differs from the released decision table")
    return [json.loads(line) for line in data.splitlines()]


def mean_decision(row: dict, rule: str, let_through: bool) -> float | None:
    decisions = []
    for attempt in row["attempts"]:
        if rule in attempt:
            decisions.append(attempt[rule]["reject"])
        elif rule == "gate" and let_through and "unconfirmed" in attempt:
            decisions.append(attempt["unconfirmed"])
    return fmean(decisions) if decisions else None


def interval(clusters: dict[int, list[float]]) -> tuple[float, float]:
    # Keep all submissions from a drawn task together and reweight by the
    # number of submissions drawn. Each value is already a paired difference.
    rng = random.Random(SEED)
    groups = [(sum(group), len(group)) for group in clusters.values()]
    estimates = []
    for _ in range(DRAWS):
        sample = rng.choices(groups, k=len(groups))
        estimates.append(sum(gap for gap, _ in sample) / sum(n for _, n in sample))
    estimates.sort()
    return estimates[DRAWS // 40], estimates[-1 - DRAWS // 40]


def compare(rows: list[dict], status: str, other: str, let_through: bool = False) -> dict:
    gaps = defaultdict(list)
    gate, baseline = [], []
    for row in rows:
        if row["status"] != status:
            continue
        a = mean_decision(row, "gate", let_through)
        b = mean_decision(row, other, False)
        if a is not None and b is not None:
            gate.append(a)
            baseline.append(b)
            gaps[row["task"]].append(a - b)
    low, high = interval(gaps)
    return {
        "submissions": len(gate),
        "tasks": len(gaps),
        "gate_pct": round(100 * fmean(gate), 6),
        other + "_pct": round(100 * fmean(baseline), 6),
        "difference_pp": round(100 * (fmean(gate) - fmean(baseline)), 6),
        "interval95_pp": [round(100 * bound, 6) for bound in (low, high)],
    }


def matched_reviewers(data: list[dict], status: str) -> dict:
    """Exploratory interaction: how much does the gate-minus-strict gap change by reviewer?"""
    first = {row["submission"]: row["attempts"][0] for row in data if row["reviewer"] == "primary"}
    gaps = defaultdict(list)
    primary, secondary = [], []
    for row in data:
        if row["reviewer"] != "secondary" or row["status"] != status:
            continue
        a, b = first[row["submission"]], row["attempts"][0]
        if any("gate" not in x or "strict" not in x for x in (a, b)):
            continue
        a_gap = a["gate"]["reject"] - a["strict"]["reject"]
        b_gap = b["gate"]["reject"] - b["strict"]["reject"]
        primary.append(a_gap)
        secondary.append(b_gap)
        gaps[row["task"]].append(b_gap - a_gap)
    return {
        "submissions": len(primary),
        "tasks": len(gaps),
        "primary_gap_pp": round(100 * fmean(primary), 6),
        "secondary_gap_pp": round(100 * fmean(secondary), 6),
        "secondary_minus_primary_pp": round(100 * (fmean(secondary) - fmean(primary)), 6),
        "interval95_pp": [round(100 * bound, 6) for bound in interval(gaps)],
    }


def resources(rows: list[dict], rules: list[str]) -> dict:
    attempts = [a for row in rows for a in row["attempts"]]
    complete = [a for a in attempts if all(rule in a for rule in rules)]
    out = {"attempts": len(attempts), "complete": len(complete)}
    for rule in rules:
        times = sorted(a[rule]["tenths"] for a in complete)
        out[rule] = {
            "median_tokens": median(a[rule]["tokens"] for a in complete),
            "median_model_seconds": median(times) / 10,
            "p95_model_seconds": times[math.ceil(len(times) * 0.95) - 1] / 10,
        }
    return out


def summarize(data: list[dict]) -> dict:
    result = {"data_sha256": DIGEST, "seed": SEED, "task_draws": DRAWS}
    for reviewer in ("primary", "secondary"):
        rows = [row for row in data if row["reviewer"] == reviewer]
        baselines = ["strict", "verdict"] if reviewer == "primary" else ["strict"]
        report = {
            "submissions": len(rows),
            "tasks": len({row["task"] for row in rows}),
            "labels": dict(Counter(row["status"] for row in rows)),
            "resources": resources(rows, ["gate", *baselines]),
        }
        for baseline in baselines:
            report["against_" + baseline] = {
                "false_rejections": compare(rows, "pass", baseline),
                "catches": compare(rows, "fail", baseline),
            }
        if reviewer == "primary":
            report["catches_if_unconfirmed_passes"] = compare(rows, "fail", "strict", let_through=True)
        result[reviewer] = report
    result["matched_first_attempt"] = {}
    for name in ("all", "untilproven", "evalplus", "lcb"):
        label = "all" if name == "all" else "without_" + name
        subset = [row for row in data if row["set"] != name]
        result["matched_first_attempt"][label] = {
            "false_rejections": matched_reviewers(subset, "pass"),
            "catches": matched_reviewers(subset, "fail"),
        }
    return result


if __name__ == "__main__":
    with ZipFile(sys.argv[0]) as archive:
        print(json.dumps(summarize(records(archive.read("decisions.jsonl"))), indent=2))
