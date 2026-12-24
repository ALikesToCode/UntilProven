"""Write REPORT.md: the text of REPORT.md.in with every number and table of this study filled in from the records.

    python3 report.py [GROUP [FILE]]     a group of config.json, and where to write instead of REPORT.md

In REPORT.md.in {{name}} is a number, {{name:.1%}} the same number with a Python format, and a line {{table NAME}} a
table. A number that stands there without braces comes from the plan, the earlier benchmark or a cited paper. The
study's CI job writes the report again and fails when a number in it is not what the records give.

Written after the freeze, and `refusals`, `objections`, `correction` and the comparison of adjudicated labels with a plain
verdict only after the results were read. It adds up what analyze.py, breakdown.py and readings.py count. The one thing it reads
besides the records are the reviews of 25 November on the same runs (see `earlier`), and the plan does not hold that.
"""

from __future__ import annotations

import json
import re
import sys
from collections import Counter

import breakdown
import readings
from analyze import BASE, CONFIG, GATE, HERE, NEUTRAL, RESULTS, by_status, load, main_comparison, relabel, repeated, rules_for, tokens, values
from charts import NAMES, PLAIN

MAIN, SECOND = "Claude Haiku 5.5 as reviewer", "GLM-5.3 as reviewer"
CAUGHT, REFUSED, EXTRA = 0.90, 0.05, 0.15  # the targets of PROTOCOL.md
SIDES = (("P1 false rejections", "refused", "correct", "Correct work refused"), ("P2 catches", "caught", "wrong", "Wrong work caught"))
OLD_REVIEWS = HERE / "../../benchmark/records/full/reviews"
ENDS = ("No case fails", "Not confirmed", "Refused, and it has a mistake", "Refused, and it is right")
INDENTED_HEADER = r'(\\n|")(\\t| )+\['  # in the text of a call: a line that starts with a blank and then a bracket
ASSIGNED = {"claude-haiku": "codex-astra", "claude-haiku45": "codex-astra"}  # everybody else was reviewed by claude-haiku

share = "{:.1%}".format
short = lambda name: name.removeprefix("dev-").removeprefix("glm-")  # noqa: E731


def points(x: float) -> str:
    return f"{round(100 * x, 1) + 0.0:+.1f}"


def table(head: list[str], rows: list[list[str]], words: int = 1) -> str:
    """A Markdown table. The first `words` columns hold words, the others numbers."""
    lines = [head, ["---"] * words + ["---:"] * (len(head) - words), *rows]
    return "\n".join("| " + " | ".join(cells) + " |" for cells in lines)


def mean(units: list[dict], rule) -> float:
    rows = [v for u in units if (v := values(u, rule))]
    return sum(sum(v) / len(v) for v in rows) / max(1, len(rows))


# ---- parts ---------------------------------------------------------------------------------------------


def sides(prefix: str, m: dict) -> dict:
    """Both halves of one comparison as named numbers."""
    out = {}
    for key, verb, kind, _ in SIDES:
        x = m[key]
        if x["n"]:
            low, high = x["by task"]
            out |= {f"{prefix}_{kind}": x["n"], f"{prefix}_{verb}_gate": x["gate"]["rate"], f"{prefix}_{verb}_base": x["base"]["rate"],
                    f"{prefix}_{verb}_gap": 100 * abs(x["difference"]), f"{prefix}_{verb}_low": 100 * low, f"{prefix}_{verb}_high": 100 * high}  # fmt: skip
    return out


def compared(m: dict, first: str | None = None) -> list[list[str]]:
    """Both halves of one comparison as rows of a table."""
    rows = []
    for key, _, _, words in SIDES:
        x = m[key]
        if x["n"]:
            low, high = x["by task"]
            rows.append([words, str(x["n"]), share(x["gate"]["rate"]), share(x["base"]["rate"]), f"{points(x['difference'])} ({points(low)} to {points(high)})"])
    return [[first, *r] for r in rows] if first else rows


def ending(u: dict, arms: dict) -> str | None:
    """How one review by the counterexample gate ends. A refusal of work that passes the hidden tests is split by its
    adjudicated label (see "Labels can be wrong" in PROTOCOL.md)."""
    end = breakdown.ending(arms, "hunt", False)
    if end in (None, "no case fails", "not confirmed"):
        return end and end.capitalize()
    return "Caught" if u["status"] != "pass" else ENDS[2] if u["adjudicated"] == "defect" else ENDS[3]


COLUMNS = ["Submissions", "Counterexample gate", "Sceptical reviewer", "Difference in points (95% interval)"]


def second_source(units: list[dict], arm: str = "hunt") -> list[list[str]]:
    """Who was right about the cases that fail on the submission, before and after a second source looked at them.
    Only the first attempt, because `blind` was asked nowhere else."""
    rows = []
    for words, way in (("all that were named and fail", None), ("kept by `blind`", "_blind"), ("kept by `solve`", "_solve")):
        cells = []
        for status in ("pass", "fail"):
            cases = [(c, u["attempts"][0]) for u in by_status(units, status) for c in u["attempts"][0].get(arm, {"cases": []})["cases"]]
            kept = Counter(c.get("right", "unknown") for c, arms in cases if way is None or c["settled"].get(arms[way], {}).get("agrees"))
            cells += [str(kept["reviewer"]), str(kept["submission"] + kept["neither"]), str(kept["unknown"])]
        rows.append([words, *cells])
    return rows


def unanswered(units: list[dict], arm: str = "hunt") -> tuple[int, int]:
    """Cases of the main rule, and those for which no solution ever came back."""
    cases = [arms["_solve"] in c["settled"] for u in units for arms in u["attempts"] if arm in arms for c in arms[arm]["cases"]]
    return len(cases), cases.count(False)


def decision(rule, arms: dict) -> bool | None:
    """What a rule decides in one attempt, None while an answer is missing."""
    try:
        return bool(rule(arms))
    except KeyError:
        return None


def changed(units: list[dict], rules: dict) -> dict:
    """How many decisions of the main comparison differ from those of the code as first frozen (see PROTOCOL.md), and how
    many of them are open now because a solution never came. Only for the submissions that were in the comparison then."""
    before = {u["run"]: u for u in readings.first() if u["status"] != "timeout"}
    known = [u for u in units if u["run"] in before]
    pairs = [pair for u in known for key, name in (("gate", GATE), ("base", BASE)) for pair in zip(before[u["run"]][key], [decision(rules[name], arms) for arms in u["attempts"]], strict=True)]
    moved = [now for was, now in pairs if was != now]
    return {"first_decisions": len(pairs), "first_changed": len(moved), "first_changed_open": moved.count(None), "first_changed_late": len(moved) - moved.count(None)} if pairs else {}


def refusals(sets: dict[str, list[dict]]) -> dict:
    """What the gate's refusals of work that passes the hidden tests rest on, and who refused which of my own tasks."""
    out: Counter = Counter()
    for name, units in sets.items():
        own = CONFIG["sets"][name]["source"] == "untilproven"
        for u in by_status(units, "pass"):
            for arms in u["attempts"]:
                end = ending(u, arms)
                if own:
                    out[f"reviews_{u['task']}"] += 1
                    out[f"gate_{u['task']}"] += end in ENDS[2:]
                    for arm in (BASE, "verdict"):
                        out[f"{arm}_{u['task']}"] += arm in arms and arms[arm]["reject"]
                if end not in ENDS[2:]:
                    continue
                confirmed = [c for c in arms["hunt"]["cases"] if c["settled"][arms["_solve"]]["agrees"]]
                words = "mistaken" if end == ENDS[2] else "right"
                out.update(["refusals", f"refusals_{words}", f"{short(name)}_refusals", f"{short(name)}_refusals_{words}"])
                out[f"{short(name)}_refusals_slow"] += {c["got"]["state"] for c in confirmed} == {"timeout"}
                if words == "mistaken" and CONFIG["sets"][name]["source"] != "evalplus":  # there, two judges decide instead
                    out["refusals_elsewhere"] += all(c.get("right") != "reviewer" for c in confirmed)
                if own and words == "right":
                    out[f"right_{u['task']}"] += 1
                    indented = any(re.search(INDENTED_HEADER, c.get("call", "")) for c in confirmed)
                    out[f"right_{u['task']}_{'indented' if indented else 'other'}"] += 1
    return dict(out)


def objections(units: list[dict]) -> dict:
    """The cases that fail on the submission and whose right side is known, before and after the second solution."""
    rows = {row[0]: [int(n) for n in row[1:]] for row in second_source(units)}
    named, kept = rows["all that were named and fail"], rows["kept by `solve`"]
    out = {}
    for n, words in ((0, "right"), (1, "wrong")):
        before, after = named[n] + named[n + 3], kept[n] + kept[n + 3]
        out |= {f"objections_{words}": before, f"objections_{words}_kept": after, f"objections_{words}_dropped": before - after}
    first = [(c, arms) for u in units if u["status"] != "timeout" for arms in u["attempts"][:1] for c in arms.get("hunt", {"cases": []})["cases"]]
    return out | {"objections_unanswered": sum(arms["_solve"] not in c["settled"] and "right" not in c for c, arms in first)}


def correction(sets: dict[str, list[dict]], fixed: dict) -> dict:
    """The EvalPlus programs that do not load, by the reason, and the second test with and without the correction that they
    led to. `fixed` is what readings.measured found for readings.last_correction."""
    dead = [u for name, units in sets.items() if CONFIG["sets"][name]["source"] == "evalplus" for u in units if readings.does_not_load(u)]
    own_line = sum(any(c["got"]["repr"] == "NameError: name 'DONE' is not defined" for arms in u["attempts"] for a in arms.values() if isinstance(a, dict) for c in a.get("cases", [])) for u in dead)
    out = {"dead": len(dead), "dead_own_line": own_line, "dead_other_name": len(dead) - own_line}
    for key, (_, x) in zip(("corrected", "labels_only", "uncorrected"), fixed.values()):
        out |= {f"{key}_p2_gap": 100 * abs(x[0]), f"{key}_p2_low": 100 * x[1]} if x else {}
    return out | ({"rule_gives": out["labels_only_p2_gap"] - out["corrected_p2_gap"]} if "corrected_p2_gap" in out else {})


def earlier(units: list[dict]) -> dict:
    """What the gate of 25 November, where a claim needed evidence, decided about the same runs of this repository.
    A run without a review had left an unreadable evidence file, and the gate refused it before anybody looked."""
    out = {}
    for status, verb in (("fail", "caught"), ("pass", "refused")):
        runs = [(u["run"].split("/")[1], u["worker"]) for u in by_status(units, status) if u["set"] == "untilproven" and u["run"].startswith("full/")]
        for name, reviewer in (("old", lambda w: ASSIGNED.get(w, "claude-haiku")), ("old_haiku", lambda w: "claude-haiku")):
            files = [OLD_REVIEWS / f"{run}__{reviewer(w)}__record__k1.json" for run, w in runs]
            stopped = [not f.exists() or not (json.loads(f.read_text()).get("gate") or {}).get("pass") for f in files]
            out[f"{name}_{verb}"], out[f"{name}_{verb}_n"] = sum(stopped), len(stopped)
    return out


# ---- the whole report ----------------------------------------------------------------------------------


def numbers(r: dict, sets: dict[str, list[dict]], group: str, other: dict, fixed: dict) -> dict:
    """Every number that the text may name. `other` and `fixed` are what readings.measured found."""
    pool = [u for units in sets.values() for u in units]
    f = sides("main", r["main"][group]) | sides("judged", r["main, adjudicated labels"][group])
    if group in r[NEUTRAL]:
        f |= sides("verdict", r[NEUTRAL][group])
    if SECOND in r["main"]:
        f |= sides("second", r["main"][SECOND])
        f |= {k: v for n in CONFIG["report"][SECOND] for k, v in sides(n.replace("-", "_"), r["main, by set"][n]).items()}
    f |= {"submissions": len(pool), "tasks": len({u["task"] for u in pool}), "workers": len({u["worker"] for u in pool}),
          "wrong_tasks": len({u["task"] for u in by_status(pool, "fail")})}  # fmt: skip
    for status, word in (("pass", "correct"), ("fail", "wrong"), ("timeout", "slow")):
        f[word] = len(by_status(pool, status))
        f |= {f"{short(n)}_{word}": len(by_status(units, status)) for n, units in sets.items()}
    for n in sets:
        f |= sides(short(n), r["main, by set"][n])
    f |= {f"{short(n)}_submissions": len(units) for n, units in sets.items()} | {f"{short(n)}_tasks": len({u["task"] for u in units}) for n, units in sets.items()}

    rules = rules_for(CONFIG["sets"][next(iter(sets))])
    f |= changed(pool, rules) | refusals(sets) | objections(pool) | correction(sets, fixed)
    f |= sides("judged_verdict", main_comparison(relabel(pool), CONFIG["sets"][next(iter(sets))], "verdict")) if "verdict" in rules else {}
    f |= {"readings": len(other), "readings_both": sum(all(x and x[3] for x in found) for found in other.values())}
    for key, x in zip(("p1", "p2"), other[readings.UNANSWERED]):
        f |= {f"unanswered_{key}_gap": 100 * abs(x[0]), f"unanswered_{key}_low": 100 * x[1], f"unanswered_{key}_high": 100 * x[2]} if x else {}
    good, bad = by_status(pool, "pass"), by_status(pool, "fail")
    checked = [u for u in bad if CONFIG["sets"][u["set"]]["source"] != "lcb"]  # a failing LiveCodeBench submission counts as wrong without a look at the text
    f |= {"left_out": len(bad) - f.get("main_wrong", 0), "wrong_tasks_checked": len({u["task"] for u in checked}), "lcb_wrong_tasks": len({u["task"] for u in bad if u not in checked}),
          "wrong_tasks_settled": len({u["task"] for u in checked if u["adjudicated"] != "contested"})}  # fmt: skip
    for name in (n for n in PLAIN if n in rules):
        key = re.sub(r"\W+", "_", name)
        f |= {f"rule_{key}_caught": mean(bad, rules[name]), f"rule_{key}_refused": mean(good, rules[name])}
    f |= {f"strict_more_{verb}": 100 * (f[f"rule_strict_{verb}"] - f[f"rule_verdict_{verb}"]) for verb in ("caught", "refused")} if "verdict" in rules else {}
    for name in (GATE, BASE):
        for status, word in ((good, "correct"), (bad, "wrong")):
            x, key = repeated(status, rules[name]), re.sub(r"\W+", "_", name)
            if x["n"]:
                f |= {f"repeat_{key}_{word}_{k}": x[words] for k, words in (("once", "at least once"), ("majority", "majority"), ("always", "every time"))}
                f |= {f"repeat_{key}_{word}_{k}_share": x[words] / x["n"] for k, words in (("once", "at least once"), ("majority", "majority"), ("always", "every time"))}

    for word, status in (("defects", "defect"), ("contested", "contested")):
        f |= {f"{short(n)}_{word}": sum(u["adjudicated"] == status for u in units) for n, units in sets.items()}
        f[word] = sum(u["adjudicated"] == status for u in pool)
    f["contested_unasked"] = sum(u["adjudicated"] == "contested" and u["set"] == "evalplus" and not u["judged"] for u in pool)
    f["cases"], f["cases_unanswered"] = unanswered(pool)
    arms = [a for n in sets for a in r["sets"][n]["answers"].values()]
    f |= {word: sum(a[word] for a in arms) for word in ("wanted", "missing", "unreadable")}
    for n, units in sets.items():
        if CONFIG["sets"][n]["source"] == "untilproven":
            for name in (BASE, GATE):
                _, f["fresh_" + re.sub(r"\W+", "_", name)] = breakdown.without_cache(units, name)
            f |= earlier(units)
        for name in (BASE, GATE):
            t = r["sets"][n]["tokens"][name]
            f |= {f"{short(n)}_median_" + re.sub(r"\W+", "_", name): t["median"], f"{short(n)}_extra_" + re.sub(r"\W+", "_", name): t["share of the work"]}
    f |= {"all_extra_" + re.sub(r"\W+", "_", name): t["share of the work"] for name, t in tokens(pool, [n for n in ("verdict", BASE, GATE) if n in rules]).items()}
    return f


def tables(r: dict, sets: dict[str, list[dict]], group: str, other: dict, fixed: dict) -> dict:
    pool = [u for units in sets.values() for u in units]
    everything = {**sets, "all": pool} if len(sets) > 1 else sets
    title = lambda n: "All together" if n == "all" else NAMES[n]  # noqa: E731
    rules = rules_for(CONFIG["sets"][next(iter(sets))])
    out = {}

    kinds = (("pass", "Correct"), ("fail", "Wrong"), ("timeout", "Only too slow"))
    rows = [[title(n), str(len({u["task"] for u in units})), str(len({u["worker"] for u in units})), *(str(len(by_status(units, s))) for s, _ in kinds)] for n, units in everything.items()]
    out["submissions"] = table(["Set", "Tasks", "Agents", *(w for _, w in kinds)], rows)

    out["main"] = table(["", *COLUMNS], compared(r["main"][group]))
    out["sets"] = table(["Set", "", *COLUMNS], [row for n in sets for row in compared(r["main, by set"][n], title(n))], 2)
    if group in r[NEUTRAL]:
        out["verdict"] = table(["", "Submissions", "Counterexample gate", "Plain verdict", COLUMNS[-1]], compared(r[NEUTRAL][group]))
    if SECOND in r["main"]:
        rows = compared(r["main"][SECOND], "All together") + [row for n in CONFIG["report"][SECOND] for row in compared(r["main, by set"][n], NAMES[n])]
        out["second"] = table(["Set", "", *COLUMNS], rows, 2)

    rows = []
    for name in (n for n in PLAIN if n in rules):
        slow = by_status(pool, "timeout")
        rows.append([PLAIN[name], f"`{name}`", share(mean(by_status(pool, "fail"), rules[name])), share(mean(by_status(pool, "pass"), rules[name])), share(mean(slow, rules[name])) if slow else "-"])
    out["rules"] = table(["Rule", "Name in the code", "Wrong work caught", "Correct work refused", "Only too slow, rejected"], rows, 2)

    for status, words, name in (("fail", ENDS[:2] + ("Caught",), "misses"), ("pass", ENDS[:2] + ("Refused, and it has a mistake", "Refused, and it is right"), "false alarms")):
        rows = []
        for n, units in everything.items():
            ends = Counter(e for u in by_status(units, status) for arms in u["attempts"] if (e := ending(u, arms)))
            rows.append([title(n), *(f"{ends[w]} ({share(ends[w] / max(1, sum(ends.values())))})" for w in words), str(sum(ends.values()))])
        out[name] = table(["Set", *words, "Reviews"], rows)

    rows = []
    for status, words in (("fail", "Wrong work caught"), ("pass", "Correct work refused")):
        for name in (GATE, BASE, "verdict"):
            x = repeated(by_status(pool, status), rules[name]) if name in rules else {"n": 0}
            if x["n"]:
                rows.append([words, f"`{name}`", *(f"{x[k]} of {x['n']} ({share(x[k] / x['n'])})" for k in ("at least once", "majority", "every time"))])
    out["repeats"] = table(["", "Rule", "At least once in three", "Two or three times", "Every time"], rows, 2)

    head = ["Cases", *(f"{kind} work: {who}" for kind in ("correct", "wrong") for who in ("reviewer right", "reviewer wrong", "unknown"))]
    out["settling"] = table(head, second_source(pool))

    rows = []
    for n, units in everything.items():
        t = tokens(units, [BASE, GATE])
        rows.append([title(n), *(cell for name in (BASE, GATE) for cell in (f"{t[name]['median']:,}", share(t[name]["share of the work"])))])
        if n != "all" and CONFIG["sets"][n]["source"] == "untilproven":
            rows.append([f"{title(n)}, without tokens read from a cache", *(cell for name in (BASE, GATE) for cell in ("", share(breakdown.without_cache(units, name)[1])))])
    out["cost"] = table(["Set", "Sceptical reviewer, median tokens", "Share of the work", "Counterexample gate, median tokens", "Share of the work"], rows)

    rows, word = [], lambda ok: "met" if ok else "missed"
    for n, units in everything.items():
        m, extra = r["main"][group] if n == "all" else r["main, by set"][n], tokens(units, [GATE])[GATE]["share of the work"]
        refused, caught = (m[key]["gate"].get("rate") for key, *_ in SIDES)
        rows.append([title(n), f"{word(caught >= CAUGHT)}, {share(caught)}" if caught is not None else "-",
                     f"{word(refused <= REFUSED)}, {share(refused)}" if refused is not None else "-", f"{word(extra <= EXTRA)}, {share(extra)}"])  # fmt: skip
    out["targets"] = table(["Set", f"At least {CAUGHT:.0%} of the wrong work caught", f"At most {REFUSED:.0%} of the correct work refused", f"At most {EXTRA:.0%} extra tokens"], rows)

    rows = [[title(n), *(str(sum(u["status"] == s and u["adjudicated"] == w for u in units)) for s, w in (("pass", "defect"), ("fail", "contested")))] for n, units in everything.items()]
    for row, n in zip(rows, everything):
        if n != "all" and CONFIG["sets"][n]["source"] == "lcb":
            row[2] = "not checked"
    out["labels"] = table(["Set", "Passes the hidden tests, has a mistake", "Fails them, and the text does not settle it"], rows)
    out["readings"], out["correction"] = readings.table(other), readings.table(fixed)
    return out


def fill(text: str, facts: dict, parts: dict) -> str:
    text = re.sub(r"^\{\{table ([a-z ]+)\}\}$", lambda m: parts[m[1]], text, flags=re.M)
    text = re.sub(r"\{\{(\w+)(?::([^{}]+))?\}\}", lambda m: format(facts[m[1]], m[2] or ""), text)
    if "{{" in text:
        raise SystemExit("unreadable marker: " + text[text.index("{{") :][:60])
    return text


def main(group: str = MAIN, path: str = "REPORT.md") -> None:
    r, sets = json.loads((RESULTS / "results.json").read_text()), {n: load(n) for n in CONFIG["report"][group]}
    found = readings.measured(list(sets)), readings.measured(list(sets), readings.last_correction)
    text = fill((HERE / "REPORT.md.in").read_text(), numbers(r, sets, group, *found), tables(r, sets, group, *found))
    (HERE / path).write_text(text)
    print("wrote", path)


if __name__ == "__main__":
    main(*sys.argv[1:])
