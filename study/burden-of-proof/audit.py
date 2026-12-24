"""Let a person settle disputed cases without knowing whose answer is whose.

    python3 audit.py build [SET ...]     write audit.html from the records (STUDY_DATA has to hold the task texts)
    python3 audit.py score FILE [...]    compare returned answers with the trusted solutions

A disputed case is an input on which the reviewer and the submission disagree. The page shows the task, the input
and both results in random order, and asks which one the task requires. It runs in the browser, sends nothing, and
lets the person download the answers. LiveCodeBench is left out because its statements are not ours to publish.

Drawn from the `hunt` answers of the first attempt: half against correct work, half against wrong work, one per task,
short enough to read, in the order of a hash. Not part of the plan in PROTOCOL.md, and no rule or number uses it.
"""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path

from analyze import CONFIG, HERE, load

SETS, HALF, PAGE = ("untilproven", "evalplus"), 10, HERE / "audit.html"


def order(words: str) -> str:
    return hashlib.sha256(("burden-of-proof-audit-v1:" + words).encode()).hexdigest()


def plain(result: str) -> str:
    """One way to write a result, so that quotes and spacing do not tell who wrote it."""
    try:
        return repr(ast.literal_eval(result))
    except (ValueError, SyntaxError, MemoryError):
        return result.strip()


def readable(call: str) -> str:
    """The input with its letters instead of escapes, and without comments, which could tell what the reviewer thinks."""
    try:
        return ast.unparse(ast.parse(call))
    except (SyntaxError, ValueError):
        return call


def outcome(got: dict) -> str:
    if got["state"] == "timeout":
        return "no result within 8 seconds"
    return plain(got["repr"]) if got["state"] == "value" else "raises " + got.get("type", "Exception")


def drawn(names: list[str], half: int = HALF) -> list[dict]:
    """The cases of the audit, without their task texts."""
    found: dict[str, list[dict]] = {"pass": [], "fail": []}
    for name in names:
        for u in load(name):
            for c in u["attempts"][0].get("hunt", {}).get("cases", []) if u["status"] in found else []:
                if c["got"]["state"] == "load_error":
                    continue  # the program does not load, so there is nothing for a person to settle
                claimed, actual = plain(c["expected"]), outcome(c["got"])
                if len(c["call"]) <= 300 and max(len(claimed), len(actual)) <= 160 and claimed != actual:
                    found[u["status"]].append({"set": name, "run": u["run"], "task": u["task"], "call": c["call"], "reviewer": claimed, "submission": actual, "right": c.get("right")})
    out, seen = [], set()
    for status in ("pass", "fail"):
        taken = 0
        for c in sorted(found[status], key=lambda c: order(c["run"] + c["call"])):
            if taken < half and c["task"] not in seen:
                seen.add(c["task"])
                taken += 1
                out.append({**c, "work": status})
    return sorted(out, key=lambda c: order("page:" + c["run"] + c["call"]))


def build(names: list[str]) -> None:
    import study  # needs the study's data

    texts = {s["task"]: s["text"] for name in names for s in study.load(CONFIG["sets"][name])}
    cases = []
    for c in drawn(names):
        name = order(c["run"] + c["call"])[:10]
        first = "reviewer" if int(order("side:" + name), 16) % 2 else "submission"
        second = "submission" if first == "reviewer" else "reviewer"
        cases.append({"id": name, "text": texts[c["task"]], "call": readable(c["call"]), "a": c[first], "b": c[second],
                      "whose": {"a": first, "b": second}, "right": c["right"], "work": c["work"]})  # fmt: skip
    data = json.dumps(cases, ensure_ascii=False).replace("</", "<\\/")
    PAGE.write_text((HERE / "inside/audit-page.html").read_text().replace("/*CASES*/[]", data))
    print(len(cases), "cases in", PAGE)


def score(paths: list[str]) -> None:
    """Agreement between each person and the trusted solutions, and what people say about cases against correct work."""
    for path in paths:
        got = json.loads(Path(path).read_text())
        rows = [a for a in got["answers"] if a.get("choice")]
        both = [a for a in rows if a["right"] in ("reviewer", "submission") and a["choice"] in ("reviewer", "submission")]
        same = sum(a["choice"] == a["right"] for a in both)
        share = sum(a["choice"] == "reviewer" for a in both) / max(1, len(both)), sum(a["right"] == "reviewer" for a in both) / max(1, len(both))
        chance = share[0] * share[1] + (1 - share[0]) * (1 - share[1])
        kappa = (same / len(both) - chance) / (1 - chance) if both and chance < 1 else float("nan")
        print(f"{got.get('name') or path}: {len(rows)} cases answered. On the {len(both)} that both settle, {same} agree with the trusted solutions (kappa {kappa:.2f}).")
        for work, words in (("pass", "correct"), ("fail", "wrong")):
            part = [a["choice"] for a in rows if a["work"] == work]
            print(f"  cases against {words} work: " + ", ".join(f"{part.count(w)} {w}" for w in ("reviewer", "submission", "neither", "unclear")))


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("build", "score"):
        raise SystemExit(__doc__)
    build(sys.argv[2:] or list(SETS)) if sys.argv[1] == "build" else score(sys.argv[2:])
