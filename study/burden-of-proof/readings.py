"""Does the main result depend on how the plan is read? `python3 readings.py [GROUP]`

    python3 readings.py first    keep what both rules decided with the code as first frozen. Run once, before the
                                 corrections of 23 December (see PROTOCOL.md) were applied to the records

PROTOCOL.md leaves some choices open: how to weigh tasks with several submissions, which kind of bootstrap interval,
what to do with work that is only too slow. A second count written from the protocol alone (recount.py) listed them.
This prints the main comparison under each other reading. Written before the held-out results were read.
"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from statistics import fmean

import stats
from analyze import BASE, CONFIG, GATE, MARGIN, RESULTS, load, relabel, rules_for, values

Row = tuple[str, str, float]  # set, task, gate minus base
FIRST = RESULTS / "first-freeze.jsonl"


def rows(units: list[dict], spec: dict, wanted: tuple[str, ...], base: str = BASE, attempts: int | None = None) -> list[Row]:
    rules, out = rules_for(spec), []
    for u in units:
        gate, other = values(u, rules[GATE], attempts), values(u, rules[base], attempts)
        if u["status"] in wanted and gate and other:
            out.append((u["set"], u["task"], fmean(gate) - fmean(other)))
    return out


def keep_first(group: list[str]) -> None:
    """One line per submission: both decisions of every attempt, without a rate."""
    lines = []
    for name in group:
        rules = rules_for(CONFIG["sets"][name])
        for u in load(name):
            lines.append({**{k: u[k] for k in ("run", "task", "set", "status")}, "gate": values(u, rules[GATE]), "base": values(u, rules[BASE])})
    FIRST.write_text("".join(json.dumps(line) + "\n" for line in lines))
    print(len(lines), "submissions in", FIRST.name)


def first() -> list[dict]:
    return [json.loads(line) for line in FIRST.open()] if FIRST.exists() else []


def planned(found: list[Row]) -> tuple[float, float, float]:
    return fmean(g for _, _, g in found), *stats.cluster_bootstrap((t, g, 1) for _, t, g in found)


def by_task(found: list[Row]) -> tuple[float, float, float]:
    tasks = defaultdict(list)
    for _, task, gap in found:
        tasks[task].append(gap)
    return planned([("", task, fmean(gaps)) for task, gaps in tasks.items()])


def basic(found: list[Row]) -> tuple[float, float, float]:
    middle, low, high = planned(found)
    return middle, 2 * middle - high, 2 * middle - low


def within_sets(found: list[Row], draws: int = 10000) -> tuple[float, float, float]:
    sums: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(lambda: [0.0, 0.0]))
    for name, task, gap in found:
        sums[name][task][0] += gap
        sums[name][task][1] += 1
    parts, rng = [[complex(*v) for v in tasks.values()] for tasks in sums.values()], random.Random(20261223)
    drawn = (sum(sum(rng.choices(p, k=len(p))) for p in parts) for _ in range(draws))
    return fmean(g for _, _, g in found), *stats.percentiles([d.real / d.imag for d in drawn])


def readings(group: list[str]) -> dict[str, tuple]:
    """Each reading as the rows of P1, the rows of P2 and the way to an interval."""
    units, spec = [u for name in group for u in load(name)], CONFIG["sets"][group[0]]
    good, bad = rows(units, spec, ("pass",)), rows(units, spec, ("fail",))
    judged = relabel(units)
    out = {
        "as planned": (good, bad, planned),
        "every task counts the same": (good, bad, by_task),
        "tasks drawn within each set": (good, bad, within_sets),
        "basic bootstrap interval": (good, bad, basic),
        "work that is only too slow counts as wrong": (good, rows(units, spec, ("fail", "timeout")), planned),
        "adjudicated labels": (rows(judged, spec, ("pass",)), rows(judged, spec, ("fail",)), planned),
        "first attempt only": (rows(units, spec, ("pass",), attempts=1), rows(units, spec, ("fail",), attempts=1), planned),
    }
    if before := [u for u in first() if u["set"] in group and u["gate"] and u["base"]]:
        out["the code as first frozen"] = (*([(u["set"], u["task"], fmean(u["gate"]) - fmean(u["base"])) for u in before if u["status"] == s] for s in ("pass", "fail")), planned)
    for name in sorted({u["set"] for u in units}) if len(group) > 1 else []:
        out[f"without {name}"] = ([r for r in good if r[0] != name], [r for r in bad if r[0] != name], planned)
    return out


def main(group: list[str]) -> str:
    lines = ["| Reading | Correct work refused, difference | P1 | Wrong work caught, difference | P2 |", "| --- | ---: | --- | ---: | --- |"]
    for words, (good, bad, way) in readings(group).items():
        cells = []
        for found, holds in ((good, lambda low, high: high < 0), (bad, lambda low, high: low > -MARGIN)):
            if not found:
                cells += ["-", "-"]
                continue
            middle, low, high = way(found)
            cells += [f"{100 * middle:+.1f} ({100 * low:+.1f} to {100 * high:+.1f})", "holds" if holds(low, high) else "does not hold"]
        lines.append(f"| {words} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    mine = "Claude Haiku 5.5 as reviewer"
    if sys.argv[1:] == ["first"]:
        keep_first(CONFIG["report"][mine])
    else:
        print(main(CONFIG["report"][sys.argv[1] if len(sys.argv) > 1 else mine]))
