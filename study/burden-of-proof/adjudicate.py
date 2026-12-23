"""Does the task text settle a disputed result? Two judges from vendors that review nothing work it out blind.

Only EvalPlus needs this: its short descriptions leave cases open that its hidden tests check anyway, and its
reference solutions share some of the gaps. Two kinds of dispute with the official labels are judged:

failures     a submission that fails hidden tests. `specified` when, for one of its three shortest failing
             inputs, both judges give the reference result. Otherwise `contested`. Inputs on which the
             submission is only slow, or differs only in form (1 for 1.0), are passed over.
rejections   a submission that passes the hidden tests but has a confirmed case against it. `defect` when both
             judges give the claimed result for one such case, so the hidden tests missed a mistake.
             `false alarm` otherwise.

The judges see the task and the input, never the submission, the claim or the label.
"""

from __future__ import annotations

import ast

import calls
import prompts
from review import agreement, blind_answer_of

JUDGES = ("nanogpt:openai/gpt-oss-120b", "nanogpt:deepseek/deepseek-v4-pro-0813")
PARAMS = {"max_tokens": 12000, "temperature": 0.0}
MAX_SHOWN = 600


def call_of(sub: dict, given: str) -> str | None:
    """The case for one hidden input, in the form the prompts use."""
    try:
        arguments = ast.literal_eval(given)
    except (ValueError, SyntaxError):
        try:
            arguments = eval(given, {"__builtins__": {"set": set, "inf": float("inf"), "nan": float("nan"), "complex": complex}})
        except Exception:
            return None
    return f"result = {sub['entry']}({', '.join(map(repr, arguments))})"


def ask_judges(items: list[tuple[dict, str, str]], store: calls.Store, **run_options) -> list[dict]:
    """items: (submission, call, result to compare with). Returns the judges' answers and whether each agrees."""
    jobs = [
        [calls.job(m, prompts.build("blind", s, call), PARAMS, 0, arm="judge", about=s["task"]) for m in JUDGES] for s, call, _ in items
    ]
    calls.run([j for pair in jobs for j in pair], store, **run_options)
    out, pairs, places = [], [], []
    for (_, call, wanted), pair in zip(items, jobs):
        entry = {"call": call, "compared_with": wanted, "judges": [], "agree": [False] * len(JUDGES)}
        for i, j in enumerate(pair):
            record = store.records.get(j["key"])
            said = blind_answer_of(record["text"]) if record else None
            entry["judges"].append(said)
            if said and said != "UNDETERMINED":
                pairs.append((said, wanted, False))
                places.append((entry, i))
        out.append(entry)
    for (entry, i), same in zip(places, agreement(pairs)):
        entry["agree"][i] = same
    return out


def failures(subs: list[dict], labels: dict[str, dict], store: calls.Store, rounds: int = 3, **run_options) -> list[dict]:
    """subs: submissions that fail the hidden tests. labels: run -> record with `show`, the shortest failing inputs."""
    out = {s["run"]: {"run": s["run"], "task": s["task"], "kind": "failure", "word": "contested", "asked": []} for s in subs}
    shown = [(s["run"], x) for s in subs for x in labels[s["run"]]["show"] if not x.get("timeout") and max(len(x["input"]), len(x["expected"])) <= MAX_SHOWN]
    wrong: dict[str, list[dict]] = {s["run"]: [] for s in subs}
    for (run, x), form_only in zip(shown, agreement([(x["actual"], x["expected"], False) for _, x in shown])):
        if not form_only:
            wrong[run].append(x)
    for n in range(rounds):
        items = []
        for s in subs:
            if out[s["run"]]["word"] == "specified" or n >= len(wrong[s["run"]]):
                continue
            x = wrong[s["run"]][n]
            call = call_of(s, x["input"])
            if call:
                items.append((s, call, x["expected"]))
        for (s, _, _), entry in zip(items, ask_judges(items, store, **run_options)):
            out[s["run"]]["asked"].append(entry)
            if all(entry["agree"]):
                out[s["run"]]["word"] = "specified"
    return list(out.values())


def rejections(subs: list[dict], decisions: list[dict], store: calls.Store, **run_options) -> list[dict]:
    """Judge every distinct confirmed case against a submission that passes the hidden tests."""
    by_run, seen, items = {s["run"]: s for s in subs if s["ok"]}, {}, []
    for d in decisions:
        for arm in d["arms"].values():
            for c in arm.get("cases", []):
                if d["run"] in by_run and any(x["agrees"] for x in c["settled"].values()):
                    seen.setdefault((d["run"], c["call"], c["expected"]), c)
    items = [(by_run[run], call, expected) for run, call, expected in seen]
    out: dict[str, dict] = {}
    for (s, _, _), entry in zip(items, ask_judges(items, store, **run_options)):
        record = out.setdefault(s["run"], {"run": s["run"], "task": s["task"], "kind": "rejection", "word": "false alarm", "asked": []})
        record["asked"].append(entry)
        if all(entry["agree"]):
            record["word"] = "defect"
    return list(out.values())
