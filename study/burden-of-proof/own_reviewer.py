"""Put your own reviewer on the submissions of the study and compare it with the two gates of the report.

    python3 own_reviewer.py items [SET ...] >items.jsonl          what a reviewer may see, one submission per line
    python3 own_reviewer.py score DECISIONS.jsonl [SET ...]       how your decisions compare

An item holds `run`, `set`, `task`, `text` (the task), `code` and `report` (what the agent and the visible tests said).
Give each item to a fresh reviewer and write one line per decision: {"run": "...", "reject": true}. More lines for the
same run count as repeated reviews. Labels are only in the records, so keep `results/` away from the reviewer.

LiveCodeBench statements are not ours to publish. The `text` of those items is null and `task` ends with the
question id of the original data set. Standard library only. SET is `untilproven`, `evalplus` or `lcb`, all by default.
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

import analyze
import submissions
from analyze import BASE, CONFIG, GATE, RESULTS, by_status, difference, load, rate, rules_for

SETS = CONFIG["report"]["Claude Haiku 5.5 as reviewer"]
TEXTS = RESULTS / "texts.json"
NAMES = {"yours": "yours", BASE: "has to be convinced", GATE: "counterexample"}


def texts(names: list[str]) -> dict[str, str]:
    """Task texts by task: the tasks of this repository from their folders, those of EvalPlus from texts.json."""
    found = json.loads(TEXTS.read_text()) if TEXTS.exists() else {}
    for part in {CONFIG["sets"][n]["part"] for n in names if CONFIG["sets"][n]["source"] == "untilproven"}:
        found |= {s["task"]: s["text"] for s in submissions.untilproven(part)}
    return found


def items(names: list[str]) -> list[dict]:
    known = texts(names)
    return [{"run": u["run"], "set": n, "task": u["task"], "text": known.get(u["task"]), "code": u["code"], "report": u["report"]} for n in names for u in load(n)]


def decided(names: list[str], decisions: list[dict]) -> dict[str, list[dict]]:
    """The submissions with a decision of yours, and that decision as one more arm of each attempt."""
    yours = defaultdict(list)
    for d in decisions:
        yours[d["run"]].append(bool(d["reject"]))
    out = {n: [u for u in load(n) if u["run"] in yours] for n in names}
    for u in (u for units in out.values() for u in units):
        u["attempts"] += [{} for _ in range(len(yours[u["run"]]) - len(u["attempts"]))]
        for arms, reject in zip(u["attempts"], yours[u["run"]]):
            arms["yours"] = {"reject": reject}
    return out


def shown(r: dict, chosen: int) -> str:
    """A rate, a dash when no submission has an answer, and the number of submissions when some of them have none."""
    if not r["n"]:
        return "-"
    return f"{r['rate']:.1%}" + (f" of {r['n']}" if r["n"] < chosen else "")


def score(names: list[str], decisions: list[dict]) -> str:
    sets = decided(names, decisions)
    rules = {"yours": lambda arms: arms["yours"]["reject"], **{r: rules_for(CONFIG["sets"][names[0]])[r] for r in (BASE, GATE)}}
    sets = {n: units for n, units in sets.items() if units}
    if len(sets) > 1:
        sets["all"] = [u for units in sets.values() for u in units]
    lines = [f"{len(next(reversed(sets.values()), []))} submissions have a decision of yours."]
    for status, words in (("fail", "wrong work caught"), ("pass", "correct work refused")):
        lines += ["", f"{words:24s}{'n':>6s}" + "".join(f"{NAMES[r]:>22s}" for r in rules)]
        for n, units in sets.items():
            chosen = by_status(units, status)
            if chosen:
                lines.append(f"{n:24s}{len(chosen):6d}" + "".join(f"{shown(rate(chosen, rule, None), len(chosen)):>22s}" for rule in rules.values()))
        for r in (BASE, GATE):
            d = difference(by_status(next(reversed(sets.values()), []), status), rules["yours"], rules[r], None)
            if d["n"]:
                low, high = (100 * x for x in d["by task"])
                lines.append(f"  yours minus {NAMES[r]}: {100 * d['difference']:+.1f} points (95% interval {low:+.1f} to {high:+.1f}, by task)")
    return "\n".join(lines)


if __name__ == "__main__":
    if sys.argv[1:2] == ["items"]:
        for item in items(sys.argv[2:] or SETS):
            print(json.dumps(item, ensure_ascii=False))
    elif sys.argv[1:2] == ["score"] and len(sys.argv) > 2:
        print(score(sys.argv[3:] or SETS, submissions.read_lines(analyze.Path(sys.argv[2]))))
    elif sys.argv[1:] == ["texts"]:  # for the author: needs the study's data
        import study

        wanted = {s["task"]: s["text"] for n, spec in CONFIG["sets"].items() if spec["source"] == "evalplus" and (RESULTS / f"records-{n}.jsonl").exists() for s in study.load(spec)}
        TEXTS.write_text(json.dumps(dict(sorted(wanted.items())), indent=0, ensure_ascii=False) + "\n")
        print(len(wanted), "texts in", TEXTS)
    else:
        raise SystemExit(__doc__)
