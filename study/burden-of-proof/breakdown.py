"""Where do the misses and the false alarms of the counterexample rules come from? `python3 breakdown.py [GROUP]`

Not part of the plan in PROTOCOL.md: this was written after the freeze and before the held-out results were read.
It reads the published records, counts every attempt, and prints two tables per set.

Wrong work ends in one of these ways:
  no case fails      the reviewer named no input on which the work differs from what it expects
  not confirmed      a named case does fail, and the independent solution does not give the claimed result
  caught             the independent solution gives the claimed result
Correct work ends in the same ways. A refusal is split by what the trusted solutions say about its case:
  both were wrong    they side with the work, so the reviewer and the second solution share a mistake
  tests missed it    they side with the reviewer, so the work has a mistake that the hidden tests do not show
  unclear            they give a third result, or there is no trusted solution

The last lines give the cost once more for the coding agents of this repository. An agent reads its own context
again at every step, and most of that comes from a cache at a lower price. analyze.py counts those tokens in full.
"""

from __future__ import annotations

import json
import sys
from collections import Counter

from analyze import CONFIG, GATE, HERE, by_status, cost, load

WRONG = ("no case fails", "not confirmed", "caught")
CORRECT = ("no case fails", "not confirmed", "both were wrong", "tests missed it", "unclear")


def ending(arms: dict, arm: str, correct: bool) -> str | None:
    got = arms.get(arm)
    if got is None:
        return None
    if not got["reproduced"]:
        return "no case fails"
    if any(arms["_solve"] not in c["settled"] for c in got["cases"]):
        return None  # the independent solution never came
    confirmed = [c for c in got["cases"] if c["settled"][arms["_solve"]]["agrees"]]
    if not confirmed:
        return "not confirmed"
    if not correct:
        return "caught"
    words = {c.get("right") for c in confirmed}
    return "tests missed it" if "reviewer" in words else "both were wrong" if words == {"submission"} else "unclear"


def lost(units: list[dict], arm: str) -> tuple[int, int]:
    """Wrong work whose failing cases were not confirmed: attempts, and those in which the reviewer had a case right."""
    rows = [arms for u in units for arms in u["attempts"] if ending(arms, arm, False) == "not confirmed"]
    return len(rows), sum(any(c.get("right") == "reviewer" for c in arms[arm]["cases"]) for arms in rows)


def without_cache(units: list[dict], rule: str = GATE) -> tuple[float, float]:
    """What a rule costs as a share of all tokens of the agents, and of those that did not come from a cache."""
    spent = everything = fresh = 0
    for u in units:
        usage = json.loads((HERE / f"../../benchmark/records/{u['run'].replace('/', '/runs/')}.json").read_text())["work"]["usage"]
        for arms in u["attempts"]:
            try:
                spent += cost(arms, rule)
            except KeyError:
                continue
            everything += u["work_tokens"]
            fresh += u["work_tokens"] - (usage.get("cachedInputTokens") or 0)
    return spent / everything, spent / fresh


def report(group: list[str]) -> None:
    for arm in ("hunt", "counter"):
        for status, words in (("fail", WRONG), ("pass", CORRECT)):
            print(f"\n{arm}, solve on {'wrong' if status == 'fail' else 'correct'} work, all attempts")
            print(f"{'':18s}" + "".join(f"{w:>17s}" for w in words) + f"{'attempts':>12s}")
            everything: Counter = Counter()
            for name in group:
                ends = Counter(e for u in by_status(load(name), status) for arms in u["attempts"] if (e := ending(arms, arm, status == "pass")))
                everything += ends
                print(f"{name:18s}" + "".join(f"{ends[w]:>17d}" for w in words) + f"{sum(ends.values()):>12d}")
            print(f"{'all':18s}" + "".join(f"{everything[w]:>17d}" for w in words) + f"{sum(everything.values()):>12d}")
            if status == "fail":
                n, right = lost([u for name in group for u in by_status(load(name), "fail")], arm)
                print(f"In {right} of the {n} attempts that were not confirmed, the reviewer had the right result for a failing case.")
    for name in (n for n in group if CONFIG["sets"][n]["source"] == "untilproven"):
        both = " and ".join(f"{share:.1%}" for share in without_cache(load(name)))
        print(f"\n{name}: {GATE} costs {both} of the agents' tokens, counting all of them and only those not read from a cache.")


if __name__ == "__main__":
    report(CONFIG["report"][sys.argv[1] if len(sys.argv) > 1 else "Claude Haiku 5.5 as reviewer"])
