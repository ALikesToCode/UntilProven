"""Turn decisions into the numbers of the report.

    python3 analyze.py                 all sets under "report" in config.json -> results/results.json and results.md
    python3 analyze.py NAME [NAME ...] print the rates of single sets

catch             share of the submissions that fail the hidden tests which a rule rejects. Submissions that
                  are only too slow are counted apart, because a counterexample cannot show slowness.
false rejection   share of the submissions that pass the hidden tests which a rule rejects.

It reads `records-NAME.jsonl`, one line per submission with its label and every decision (see export.py), so
it needs no model and no sandbox.
"""

from __future__ import annotations

import concurrent.futures as cf
import json
import sys
from collections import Counter
from collections.abc import Callable
from pathlib import Path

import stats

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results"
CONFIG = json.loads((HERE / "config.json").read_text())
Rule = Callable[[dict], bool]
GATE, BASE = "hunt, solve", "strict"  # the two sides of the main comparison, fixed in PROTOCOL.md
MARGIN = 0.10  # the largest loss of catches that still counts as no large loss, also fixed there
NEUTRAL = "against the neutral verdict"


# ---- rules ---------------------------------------------------------------------------------------------


def settled(arm: str, *sources: str, need: Callable = any) -> Rule:
    """The arm named a case that differs from its claim, and the sources give the claimed result."""

    def rule(arms: dict) -> bool:
        if not arms["_blind"] and any(s.startswith("blind") for s in sources):
            raise KeyError("nobody was asked to work a case out by hand in this attempt")
        # A list, so that an answer that never came raises even when another case is confirmed.
        return any([need([c["settled"][s]["agrees"] for s in sources]) for c in arms[arm]["cases"]])

    return rule


def rules_for(spec: dict) -> dict[str, Rule]:
    arms = spec.get("arms", ["verdict", "strict", "counter", "hunt", "tests"])
    out: dict[str, Rule] = {a: (lambda x, a=a: x[a]["reject"]) for a in ("verdict", "strict") if a in arms}
    if "counter" in arms:
        out["counter, claimed"] = lambda x: x["counter"]["reject"]
    for arm in (a for a in ("counter", "hunt", "tests") if a in arms):
        out[f"{arm}, unsettled"] = lambda x, arm=arm: x[arm]["reproduced"] > 0
        for way in ("blind", "solve"):
            for model in spec[way]:
                label = way if model == spec["reviewer"] else f"{way} by {model.split('/')[-1].split(':')[-1]}"
                out[f"{arm}, {label}"] = settled(arm, f"{way} {model}")
        if spec["reviewer"] in spec["blind"] and spec["reviewer"] in spec["solve"]:
            pair = ("blind " + spec["reviewer"], "solve " + spec["reviewer"])
            out[f"{arm}, blind and solve"] = settled(arm, *pair, need=all)
    return out


def cost(arms: dict, rule: str) -> int:
    """Tokens one submission costs under a rule. A disputed input is settled only when there is one, and a
    solution is written once for all of them."""
    arm, _, way = rule.partition(", ")
    total = arms[arm]["tokens"]
    if way.startswith("blind") and not arms["_blind"]:
        raise KeyError("nobody was asked to work a case out by hand in this attempt")
    if way in ("blind", "blind and solve"):
        total += sum(c["settled"][arms["_blind"]]["tokens"] for c in arms[arm]["cases"])
    if way in ("solve", "blind and solve") and arms[arm]["cases"]:
        total += arms[arm]["cases"][0]["settled"][arms["_solve"]]["tokens"]
    return total


# ---- data ----------------------------------------------------------------------------------------------


def load(name: str) -> list[dict]:
    """One unit per submission: its label and the decisions of every attempt."""
    spec = CONFIG["sets"][name]
    units = [json.loads(line) for line in (RESULTS / f"records-{name}.jsonl").open()]
    for u in units:
        for n, arms in enumerate(u["attempts"]):
            arms["_blind"] = "blind " + spec["reviewer"] if n < CONFIG["blind_attempts"] else None
            arms["_solve"] = "solve " + spec["reviewer"]
    return units


def relabel(units: list[dict]) -> list[dict]:
    """The labels after adjudication: contested failures are left out, passing work with a shown defect fails."""
    out = []
    for u in units:
        if u["status"] == "fail" and u["adjudicated"] == "contested":
            continue
        out.append({**u, "status": "fail"} if u["status"] == "pass" and u["adjudicated"] == "defect" else u)
    return out


def values(u: dict, rule: Rule, attempts: int | None = None) -> list[bool]:
    """The rule's decision in each attempt that has an answer."""
    out = []
    for arms in u["attempts"][:attempts]:
        try:
            out.append(bool(rule(arms)))
        except KeyError:
            continue
    return out


# ---- numbers -------------------------------------------------------------------------------------------


def rate(units: list[dict], rule: Rule, attempts: int | None = 1) -> dict:
    """Mean decision per submission with an interval by task. One decision each also gives a count and a Wilson interval."""
    rows = [(u["task"], v) for u in units if (v := values(u, rule, attempts))]
    n = len(rows)
    if not n:
        return {"n": 0}
    share = sum(sum(v) / len(v) for _, v in rows) / n
    out = {"n": n, "rate": share, "tasks": len({t for t, _ in rows}), "by task": stats.cluster_bootstrap((t, sum(v) / len(v), 1) for t, v in rows)}
    if all(len(v) == 1 for _, v in rows):
        out |= {"k": sum(v[0] for _, v in rows), "wilson": stats.wilson(sum(v[0] for _, v in rows), n)}
    return out


def difference(units: list[dict], a: Rule, b: Rule, attempts: int | None = 1) -> dict:
    """Rate of a minus rate of b on the same submissions. The counts of split decisions are those of the first attempt."""
    rows = [(u["task"], values(u, a, attempts), values(u, b, attempts)) for u in units]
    rows = [(t, x, y) for t, x, y in rows if x and y]
    if not rows:
        return {"n": 0}
    gaps = [(t, sum(x) / len(x) - sum(y) / len(y), 1) for t, x, y in rows]
    only_a, only_b = sum(x[0] and not y[0] for _, x, y in rows), sum(y[0] and not x[0] for _, x, y in rows)
    return {"n": len(rows), "difference": sum(g for _, g, _ in gaps) / len(gaps), "by task": stats.cluster_bootstrap(gaps),
            "only first": only_a, "only second": only_b, "mcnemar": stats.mcnemar(only_a, only_b)}  # fmt: skip


def repeated(units: list[dict], rule: Rule) -> dict:
    """The same submission reviewed again and again: rejected at least once, by a majority of the attempts, every time.

    A majority vote is also the fair rival of a gate that spends more tokens than one verdict."""
    rows = [v for u in units if len(v := values(u, rule)) == len(u["attempts"]) and len(v) > 1]
    return {"n": len(rows), "attempts": len(rows[0]) if rows else 0, "at least once": sum(any(v) for v in rows),
            "majority": sum(2 * sum(v) > len(v) for v in rows), "every time": sum(all(v) for v in rows)}  # fmt: skip


def settling(units: list[dict], spec: dict) -> dict:
    """For each arm: how many disputed cases are right by the reference, before and after each way to settle them.

    Only the attempts in which every way was asked, so that all of them saw the same cases."""
    out = {}
    for arm in ("counter", "hunt", "tests"):
        cases = [c for u in units for arms in u["attempts"][: CONFIG["blind_attempts"]] if arm in arms for c in arms[arm]["cases"] if c.get("right")]
        ways = {"unsettled": cases}
        for source in (f"{way} {m}" for way in ("blind", "solve") for m in spec[way]):
            ways[source] = [c for c in cases if c["settled"].get(source, {}).get("agrees")]
        out[arm] = {way: dict(Counter(c["right"] for c in cs)) for way, cs in ways.items()}
    return out


def tokens(units: list[dict], names: list[str]) -> dict:
    """Median tokens per submission, and the total as a share of what the agents spent."""
    out = {}
    for name in names:
        rows = []
        for u in units:
            for arms in u["attempts"]:
                try:
                    rows.append((cost(arms, name), u["work_tokens"]))
                except KeyError:
                    continue
        if rows:
            spent = sorted(c for c, _ in rows)
            out[name] = {"median": spent[len(spent) // 2], "share of the work": sum(c for c, _ in rows) / max(1, sum(w for _, w in rows))}
    return out


def by_status(units: list[dict], status: str) -> list[dict]:
    return [u for u in units if u["status"] == status]


def summary(units: list[dict], spec: dict) -> dict:
    out = {}
    for name, rule in rules_for(spec).items():
        out[name] = {"catch": rate(by_status(units, "fail"), rule), "slow": rate(by_status(units, "timeout"), rule),
                     "false rejection": rate(by_status(units, "pass"), rule)}  # fmt: skip
        if any(len(u["attempts"]) > 1 for u in units):
            out[name] |= {"catch, all attempts": rate(by_status(units, "fail"), rule, None),
                          "false rejection, all attempts": rate(by_status(units, "pass"), rule, None),
                          "correct, repeated": repeated(by_status(units, "pass"), rule), "wrong, repeated": repeated(by_status(units, "fail"), rule)}  # fmt: skip
    return out


def main_comparison(units: list[dict], spec: dict, base: str = BASE) -> dict:
    """The two tests of PROTOCOL.md, over all attempts: fewer false rejections, and no large loss of catches."""
    rules, out = rules_for(spec), {}
    for name, status in (("P1 false rejections", "pass"), ("P2 catches", "fail")):
        chosen = [u for u in by_status(units, status) if values(u, rules[GATE]) and values(u, rules[base])]
        found = difference(chosen, rules[GATE], rules[base], None)
        holds = bool(found["n"]) and (found["by task"][1] < 0 if status == "pass" else found["by task"][0] > -MARGIN)
        out[name] = {"gate": rate(chosen, rules[GATE], None), "base": rate(chosen, rules[base], None), **found, "holds": holds}
    return out


def answers(units: list[dict]) -> dict:
    """Per arm: how many reviews were wanted, how many never came, and how many gave no readable verdict."""
    out: dict[str, Counter] = {}
    arms_seen = sorted({a for u in units for arms in u["attempts"] for a in arms if not a.startswith("_")})
    for arm in arms_seen:
        got = [arms.get(arm) for u in units for arms in u["attempts"]]
        out[arm] = Counter({"wanted": len(got), "missing": sum(g is None for g in got), "unreadable": sum(g is not None and not g["answered"] for g in got)})
    return {arm: dict(c) for arm, c in out.items()}


def set_report(name: str) -> dict:
    spec, units = CONFIG["sets"][name], load(name)
    return {
        "submissions": dict(Counter(u["status"] for u in units)),
        "tasks": len({u["task"] for u in units}),
        "workers": dict(Counter(u["worker"] for u in units)),
        "adjudicated": dict(Counter(f"{u['status']}: {u['adjudicated']}" for u in units if u["adjudicated"])),
        "answers": answers(units),
        "main": main_comparison(units, spec),
        "rules": summary(units, spec),
        "rules, adjudicated labels": summary(relabel(units), spec),
        "settling, correct work": settling(by_status(units, "pass"), spec),
        "settling, wrong work": settling(by_status(units, "fail"), spec),
        "tokens": tokens(units, [r for r in rules_for(spec) if " by " not in r]),
    }


def group_report(group: list[str]) -> dict:
    """The main comparison over all sets of one reviewer."""
    units, spec = [u for name in group for u in load(name)], CONFIG["sets"][group[0]]
    found = {"main": main_comparison(units, spec), "main, adjudicated labels": main_comparison(relabel(units), spec)}
    return {**found, NEUTRAL: main_comparison(units, spec, "verdict") if "verdict" in rules_for(spec) else None}


def report() -> dict:
    ready = {title: group for title, group in CONFIG["report"].items() if all((RESULTS / f"records-{n}.jsonl").exists() for n in group)}
    for title in CONFIG["report"]:
        if title not in ready:
            print("no records yet:", title)
    names = [n for group in ready.values() for n in group]
    with cf.ProcessPoolExecutor(4) as pool:
        groups, sets = pool.map(group_report, ready.values()), pool.map(set_report, names)
        groups, sets = dict(zip(ready, groups)), dict(zip(names, sets))
    out = {heading: {title: g[heading] for title, g in groups.items() if g[heading]} for heading in ("main", "main, adjudicated labels", NEUTRAL)}
    return {**out, "main, by set": {n: x.pop("main") for n, x in sets.items()}, "sets": sets}


# ---- text ----------------------------------------------------------------------------------------------


def cell(r: dict) -> str:
    if not r["n"]:
        return "-"
    lo, hi = r.get("wilson") or r["by task"]
    count = f"{r['k']}/{r['n']}, " if "k" in r else ""
    return f"{count}{r['rate']:.1%} ({lo:.0%} to {hi:.0%})"


def markdown(r: dict) -> str:
    lines = ["# Results", "", "Written by `analyze.py` from the records in this folder. Intervals are 95%.", ""]
    for heading in ("main", "main, adjudicated labels", NEUTRAL, "main, by set"):
        for title, m in r[heading].items():
            base = "verdict" if heading == NEUTRAL else BASE
            lines += [f"## {heading.capitalize()}: {title}", "", f"| | {GATE} | {base} | Difference, by task | Holds |", "| --- | --- | --- | --- | --- |"]
            for name, x in m.items():
                if not x["n"]:
                    lines.append(f"| {name} | - | - | - | - |")
                    continue
                lo, hi = x["by task"]
                lines.append(f"| {name} | {cell(x['gate'])} | {cell(x['base'])} | {x['difference']:+.1%} ({lo:+.1%} to {hi:+.1%}) | {'yes' if x['holds'] else 'no'} |")
            lines.append("")
    for name, s in r["sets"].items():
        lines += [f"## {name}", "", f"{sum(s['submissions'].values())} submissions on {s['tasks']} tasks: {s['submissions']}. Adjudicated: {s['adjudicated']}. First attempt:", ""]
        lines += ["| Rule | Catch | Too slow | False rejection | Median tokens | Share of the work |", "| --- | --- | --- | --- | --- | --- |"]
        for rule, x in s["rules"].items():
            t = s["tokens"].get(rule)
            lines.append(f"| {rule} | {cell(x['catch'])} | {cell(x['slow'])} | {cell(x['false rejection'])} | "
                         + (f"{t['median']:,} | {t['share of the work']:.1%} |" if t else "- | - |"))  # fmt: skip
        lines.append("")
        if any("correct, repeated" in x for x in s["rules"].values()):
            words = ("at least once", "majority", "every time")
            lines += ["All attempts. The counts say how many submissions were rejected at least once, by a majority of the attempts, and every time.", ""]
            lines += ["| Rule | Catch, mean | Wrong: once / majority / always | False rejection, mean | Correct: once / majority / always |", "| --- | --- | --- | --- | --- |"]
            for rule, x in s["rules"].items():
                c, w = x["correct, repeated"], x["wrong, repeated"]
                counts = [" / ".join(str(r[k]) for k in words) + f" of {r['n']}" if r["n"] else "-" for r in (w, c)]
                lines.append(f"| {rule} | {cell(x['catch, all attempts'])} | {counts[0]} | {cell(x['false rejection, all attempts'])} | {counts[1]} |")
            lines.append("")
    return "\n".join(lines)


def print_rates(name: str) -> None:
    spec, units = CONFIG["sets"][name], load(name)
    print(f"\n{name:28s}{'catch':>14s}{'too slow':>12s}{'false rejection':>18s}")
    short = lambda x: "-" if not x["n"] else f"{x['k']}/{x['n']} {x['rate']:4.0%}"  # noqa: E731
    for rule, x in summary(units, spec).items():
        print(f"{rule:28s}{short(x['catch']):>14s}{short(x['slow']):>12s}{short(x['false rejection']):>18s}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        for name in sys.argv[1:]:
            print_rates(name)
    else:
        found = report()
        (RESULTS / "results.json").write_text(json.dumps(found, indent=1) + "\n")
        (RESULTS / "results.md").write_text(markdown(found).rstrip() + "\n")
        print("wrote results/results.json and results/results.md")
