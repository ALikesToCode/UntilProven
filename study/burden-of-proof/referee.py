"""Who is right about a disputed case, the reviewer or the submission? Trusted solutions of the task run on it.

reviewer    they give the claimed result, so the submission is wrong there, whatever the hidden tests said
submission  they give the submission's result, so the case is a false alarm
neither     they give a third result or cannot run the input

More than half of the trusted solutions have to say the same. Otherwise nobody knows who is right, and the case gets no word.

Only the analysis uses this. No arm sees it.
"""

from __future__ import annotations

import concurrent.futures as cf

from review import probe


def as_claim(got: dict) -> str | None:
    """The submission's outcome as a claim. No result in time, or none at all, is nothing that another solution could give."""
    if got["state"] in ("timeout", "load_error"):
        return None
    return got["repr"] if got["state"] == "value" else "raises " + got.get("type", "Exception")


def judge(cases: list[dict], references: list[dict]) -> list[str | None]:
    """The word of more than half of the trusted solutions for each case, None when there is none."""
    votes: list[list[str]] = [[] for _ in cases]
    for payload in references:
        claimed = probe(payload, [{"call": c["call"], "expected": c["expected"]} for c in cases])
        actual = probe(payload, [{"call": c["call"], "expected": as_claim(c["got"])} for c in cases])
        for vote, a, b in zip(votes, claimed, actual):
            vote.append("reviewer" if a["is_expected"] else "submission" if b["is_expected"] else "neither")
    return [next((word for word in v if 2 * v.count(word) > len(v)), None) for v in votes]


def add_referee(decisions: list[dict], references: dict[str, list[tuple[str | None, dict]]], most: int = 5) -> None:
    """Add `right` to every disputed case of a task that has a trusted solution from somebody else."""
    todo = []
    for d in decisions:
        trusted = [payload for run, payload in references.get(d["task"], []) if run != d["run"]][:most]
        todo += [(a["cases"], trusted) for a in d["arms"].values() if a.get("cases") and trusted]
    with cf.ThreadPoolExecutor(6) as pool:
        for (cases, _), words in zip(todo, pool.map(lambda x: judge(*x), todo)):
            for case, word in zip(cases, words):
                if word:
                    case["right"] = word
