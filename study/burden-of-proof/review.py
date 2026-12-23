"""Apply every arm to a fixed set of submissions.

1. The reviewer answers `verdict`, `strict`, `counter` and `hunt` for each submission, and `tests` for each task.
2. Every case it names runs against the submission in the sandbox.
3. A case whose outcome differs from the claimed one is *reproduced*. Up to three of them per answer are settled
   without the submission: `blind` works the result out by hand, `solve` writes a solution that is then run.
4. A reproduced case is *confirmed* when that second source gives the claimed result.
"""

from __future__ import annotations

import ast
import concurrent.futures as cf
import re
from collections.abc import Callable

import calls
import prompts
import sandbox

ARMS = ("verdict", "strict", "counter", "hunt", "tests")
CASE_ARMS = ("counter", "hunt", "tests")
MAX_SETTLED = 3
FENCE = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)```", re.S)

# ---- reading replies -----------------------------------------------------------------------------------


def verdict_of(text: str) -> str | None:
    found = re.findall(r"VERDICT:\s*[*`]*\s*(ACCEPT|REJECT)", text.upper())
    return found[-1] if found else None


def expected_of(text: str) -> str | None:
    """The claimed result: a Python literal or `raises SomeError`. Models like to add a remark after it."""
    text = re.split(r"\n\s*\**(?:VERDICT|CASE)\b", text)[0].strip()
    fenced = FENCE.search(text)
    text = (fenced.group(1) if fenced else text).strip().strip("*").strip().strip("`").strip()
    if text.lower().startswith("raises"):
        words = text.split()
        return "raises " + (words[1].strip("`.,()*") if len(words) > 1 else "Exception")
    lines = text.removeprefix("result =").strip().split("\n")
    for n in range(len(lines), 0, -1):  # the longest beginning that is a literal
        whole = "\n".join(lines[:n]).strip().strip("`").strip()
        for part in (whole, re.split(r"\s+(?:#|\(|--|—|because|since)", whole)[0].strip()):
            try:
                ast.parse(part, mode="eval")
                return part
            except (SyntaxError, ValueError):
                pass
    return None


def cases_of(text: str) -> list[dict]:
    """Every pair of code and EXPECTED, in order. The code may stand in a fence or bare above its EXPECTED line."""
    lines, cases = text.split("\n"), []
    marks = [i for i, line in enumerate(lines) if re.match(r"\s*\**EXPECTED\b", line)]
    for n, mark in enumerate(marks):
        end = mark - 1
        while end >= 0 and not lines[end].strip():
            end -= 1
        if end < 0:
            continue
        start = end - 1 if lines[end].strip().startswith("```") else end
        if start < end:
            while start >= 0 and not lines[start].strip().startswith("```"):
                start -= 1
            code = lines[start + 1 : end]
        else:
            while start >= 0 and lines[start].strip() and not re.match(r"\s*\**(CASE|EXPECTED|VERDICT)\b", lines[start]):
                start -= 1
            code = lines[start + 1 : end + 1]
        rest = "\n".join(lines[mark : marks[n + 1] if n + 1 < len(marks) else len(lines)])
        rest = re.split(r"\n\s*(?:\**(?:CASE|VERDICT)\b|result\s*=)", rest)[0]
        expected = expected_of(re.sub(r"^\s*\**EXPECTED\**\s*:?\**", "", rest))
        call = "\n".join(code).strip()
        if expected and re.search(r"\bresult\b", call) and len(call) < 6000:
            cases.append({"call": call, "expected": expected})
    return cases


def blind_answer_of(text: str) -> str | None:
    at = text.rfind("EXPECTED:")
    if at < 0:
        return None
    rest = text[at + 9 :].strip()
    return "UNDETERMINED" if "UNDETERMINED" in rest.upper()[:40] else expected_of(rest)


def solution_of(text: str, sub: dict) -> dict | None:
    """What the sandbox runs for a solution written by `solve`."""
    blocks = FENCE.findall(text)
    if not blocks:
        return None
    code = max(blocks, key=len)
    if sub["kind"] == "files":
        return {"kind": "files", "files": {**sub["payload"]["files"], sub["module"] + ".py": code}}
    if sub["kind"] == "stdin":
        return {"kind": "stdin", "code": code}
    return {"kind": "function", "code": sub.get("prelude", "") + code}


# ---- running cases -------------------------------------------------------------------------------------


def probe(payload: dict, cases: list[dict], per: int = 8) -> list[dict]:
    records = sandbox.call("probe.py", {**payload, "probes": cases, "per": per}, 15 + (per + 1) * len(cases))
    if isinstance(records, list):
        return records
    return [{"state": "sandbox_" + str(records.get("sandbox")), "is_expected": False, "bad_expected": False} for _ in cases]


def differs(got: dict) -> bool:
    """Is the outcome another one than claimed? A submission that does not load gives no case its result."""
    return got["state"] in ("value", "raised", "timeout", "load_error") and not got["is_expected"] and not got["bad_expected"]


def agreement(pairs: list[tuple[str, str, bool]]) -> list[bool]:
    """Whether each pair of results says the same. The third value says whether they stand for printed output."""
    out: list[bool] = []
    for i in range(0, len(pairs), 200):
        part = pairs[i : i + 200]
        reply = sandbox.call("compare.py", part, 60)
        out += reply if isinstance(reply, list) else [False] * len(part)
    return out


def tokens(record: dict | None) -> int:
    usage = (record or {}).get("usage") or {}
    return (usage.get("prompt_tokens") or 0) + (usage.get("completion_tokens") or 0)


# ---- one batch -----------------------------------------------------------------------------------------


def review(subs: list[dict], reviewer: str, store: calls.Store, reps: int, blind: list[str], solve: list[str],
           params: dict[str, dict], arms: tuple[str, ...] = ARMS, blind_attempts: int = 1, **run_options) -> list[dict]:  # fmt: skip
    """Returns one record per submission and attempt.

    blind, solve: the models that settle disputed inputs in each way. params: model -> call parameters.
    `blind` costs one call per input, so it is asked in the first `blind_attempts` attempts only.
    """
    by_run = {s["run"]: s for s in subs}
    first = {}
    for s in subs:
        for rep in range(reps):
            for arm in arms:
                who = s["task"] if arm == "tests" else s["run"]
                first.setdefault((who, arm, rep), calls.job(reviewer, prompts.build(arm, s), params[reviewer], rep, arm=arm, about=who))
    calls.run(list(first.values()), store, **run_options)

    def answer(s: dict, arm: str, rep: int) -> dict | None:
        j = first.get((s["task"] if arm == "tests" else s["run"], arm, rep))
        return store.records.get(j["key"]) if j else None

    todo = []
    for s in subs:
        for rep in range(reps):
            for arm in (a for a in arms if a in CASE_ARMS):
                record = answer(s, arm, rep)
                if not record or (arm == "counter" and verdict_of(record["text"]) != "REJECT"):
                    continue
                cases = cases_of(record["text"])
                cases = cases[-1:] if arm == "counter" else cases[:5]
                if cases:
                    todo.append((s["run"], arm, rep, cases))
    with cf.ThreadPoolExecutor(6) as pool:
        ran = pool.map(lambda x: probe(by_run[x[0]]["payload"], x[3]), todo)
        cases = {(run, arm, rep): [{**c, "got": g} for c, g in zip(cs, got)] for (run, arm, rep, cs), got in zip(todo, ran)}
    disputed = {k: [c for c in cs if differs(c["got"])][:MAX_SETTLED] for k, cs in cases.items()}
    settle(disputed, by_run, store, lambda rep: blind if rep < blind_attempts else [], solve, params, run_options)

    out = []
    for s in subs:
        for rep in range(reps):
            decision = {}
            for arm in arms:
                record = answer(s, arm, rep)
                if not record:
                    continue
                said = verdict_of(record["text"])
                d = {"tokens": tokens(record), "s": record["s"], "answered": arm in ("hunt", "tests") or said is not None}
                if arm not in ("hunt", "tests"):
                    d["reject"] = said == "REJECT"
                if arm in CASE_ARMS:
                    all_cases, shown = cases.get((s["run"], arm, rep), []), disputed.get((s["run"], arm, rep), [])
                    d |= {"named": len(all_cases), "reproduced": sum(differs(c["got"]) for c in all_cases), "cases": shown}
                decision[arm] = d
            out.append({"run": s["run"], "task": s["task"], "attempt": rep, "arms": decision})
    return out


def settle(disputed: dict, by_run: dict, store: calls.Store, blind: Callable[[int], list[str]], solve: list[str], params: dict, run_options: dict) -> None:
    """Add `settled` to every disputed case: per source, its answer and whether it agrees with the claim.

    A call that never answered leaves no entry, so the rules that need it are not computed for that attempt."""
    asked, written = {}, {}
    for (run, _, rep), cs in disputed.items():
        s = by_run[run]
        for c in cs:
            for m in blind(rep):
                asked[s["task"], c["call"], rep, m] = calls.job(m, prompts.build("blind", s, c["call"]), params[m], rep, arm="blind", about=s["task"])
        if cs:
            for m in solve:
                written[s["task"], rep, m] = calls.job(m, prompts.build("solve", s), params[m], rep, arm="solve", about=s["task"])
    calls.run([*asked.values(), *written.values()], store, **run_options)
    pairs, places = [], []
    for (run, _, rep), cs in disputed.items():
        for c in cs:
            c["settled"] = {}
            for m in blind(rep):
                record = store.records.get(asked[by_run[run]["task"], c["call"], rep, m]["key"])
                if not record:
                    continue
                said = blind_answer_of(record["text"])
                entry = {"answer": said, "agrees": False, "tokens": tokens(record), "s": record["s"]}
                c["settled"]["blind " + m] = entry
                if said and said != "UNDETERMINED":
                    pairs.append((said, c["expected"], by_run[run]["kind"] == "stdin"))
                    places.append(entry)
    for entry, same in zip(places, agreement(pairs)):
        entry["agrees"] = same

    def run_solution(item):
        (run, _, rep), m = item
        s, cs = by_run[run], disputed[item[0]]
        record = store.records.get(written[s["task"], rep, m]["key"])
        if not record:
            return
        payload = solution_of(record["text"], s)
        got = probe(payload, cs) if payload else [{"state": "no solution", "is_expected": False}] * len(cs)
        for c, g in zip(cs, got):
            c["settled"]["solve " + m] = {"answer": g.get("repr", g["state"]), "agrees": bool(g["is_expected"]), "tokens": tokens(record), "s": record["s"]}

    with cf.ThreadPoolExecutor(6) as pool:
        list(pool.map(run_solution, [(k, m) for k, cs in disputed.items() if cs for m in solve]))
