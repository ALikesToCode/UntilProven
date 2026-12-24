"""Does the main result depend on how the plan is read? `python3 readings.py [GROUP]`

    python3 readings.py first    keep what both rules decided with the code as first frozen. Run once, before the
                                 corrections of 23 December (see PROTOCOL.md) were applied to the records

PROTOCOL.md leaves some choices open: how to weigh tasks with several submissions, which kind of bootstrap interval,
what to do with work that is only too slow. A second count written from the protocol alone (recount.py) listed them.
This prints the main comparison under each other reading. Written before the held-out results were read, except for the
last reading, `UNANSWERED`, and for `last_correction`, which shows what the correction of 24 December changed.
"""

from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from collections.abc import Callable
from statistics import fmean

import stats
from analyze import BASE, CONFIG, GATE, MARGIN, RESULTS, Rule, load, relabel, rules_for, values
from charts import NAMES

Row = tuple[str, str, float]  # set, task, gate minus base
FIRST = RESULTS / "first-freeze.jsonl"
UNANSWERED = "a solution that never came lets the work through"
UNFINISHED = "mbpp-739__qwen3-coder-30b-a3b-instruct__r0"  # differs from the reference on inputs that its grader never reached (PROTOCOL.md)


def without_an_answer(arms: dict) -> bool:
    """The gate as it would work in daily use: when no solution comes, nothing is confirmed and the work goes through."""
    return any(c["settled"].get(arms["_solve"], {}).get("agrees") for c in arms["hunt"]["cases"])


def does_not_load(u: dict) -> bool:
    """A function that fails before any input runs: it does not load, or lacks what the task asks for. A program that reads
    standard input runs inside the case, so it is never marked like this."""
    return any(c["got"]["state"] == "load_error" for arms in u["attempts"] for a in arms.values() if isinstance(a, dict) for c in a.get("cases", []))


def rows(units: list[dict], spec: dict, wanted: tuple[str, ...], base: str = BASE, attempts: int | None = None, rule: Rule | None = None) -> list[Row]:
    rules, out = rules_for(spec), []
    for u in units:
        gate, other = values(u, rule or rules[GATE], attempts), values(u, rules[base], attempts)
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
    return [json.loads(line) for line in FIRST.read_text().splitlines()] if FIRST.exists() else []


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
        out[f"without {NAMES[name]}"] = ([r for r in good if r[0] != name], [r for r in bad if r[0] != name], planned)
    out[UNANSWERED] = (rows(units, spec, ("pass",), rule=without_an_answer), rows(units, spec, ("fail",), rule=without_an_answer), planned)
    return out


def last_correction(group: list[str]) -> dict[str, tuple]:
    """The main comparison with and without the correction made after the results were read (see PROTOCOL.md). Before it,
    a program that does not load counted as only too slow, and no case could reject it."""
    units, spec = [u for name in group for u in load(name)], CONFIG["sets"][group[0]]
    dead = {(u["set"], u["run"]) for u in units if does_not_load(u)}
    good, bad, gate = rows(units, spec, ("pass",)), rows(units, spec, ("fail",)), rules_for(spec)[GATE]
    unfinished = rows([u for u in units if u["run"] == UNFINISHED], spec, ("timeout",))
    lets_them_through = lambda u: (lambda arms: False) if (u["set"], u["run"]) in dead else gate  # noqa: E731
    return {
        "labels and rule corrected, the main result": (good, bad, planned),
        "only the labels corrected": (good, [r for u in units for r in rows([u], spec, ("fail",), rule=lets_them_through(u))], planned),
        "nothing corrected": (good, rows([u for u in units if (u["set"], u["run"]) not in dead], spec, ("fail",)), planned),
        **({"one more slow program counted as wrong": (good, bad + unfinished, planned)} if unfinished else {}),
    }


TESTS = (lambda low, high: high < 0, lambda low, high: low > -MARGIN)  # P1 and P2 of PROTOCOL.md, given an interval


def measured(group: list[str], ways: Callable[[list[str]], dict[str, tuple]] | None = None) -> dict[str, list[tuple[float, float, float, bool] | None]]:
    """Per reading and per test the difference, its interval and whether the test holds. None without a submission."""
    out = {}
    for words, (good, bad, way) in (ways or readings)(group).items():
        found = [way(rows) if rows else None for rows in (good, bad)]
        out[words] = [(*x, test(*x[1:])) if x else None for x, test in zip(found, TESTS)]
    return out


def table(found: dict[str, list[tuple[float, float, float, bool] | None]]) -> str:
    lines = ["| Reading | Correct work refused, difference | P1 | Wrong work caught, difference | P2 |", "| --- | ---: | --- | ---: | --- |"]
    for words, sides in found.items():
        cells = []
        for x in sides:
            cells += [f"{100 * x[0]:+.1f} ({100 * x[1]:+.1f} to {100 * x[2]:+.1f})", "holds" if x[3] else "does not hold"] if x else ["-", "-"]
        lines.append(f"| {words} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    mine = "Claude Haiku 5.5 as reviewer"
    if sys.argv[1:] == ["first"]:
        keep_first(CONFIG["report"][mine])
    else:
        group = CONFIG["report"][sys.argv[1] if len(sys.argv) > 1 else mine]
        print(table(measured(group)), table(measured(group, last_correction)), sep="\n\n")
