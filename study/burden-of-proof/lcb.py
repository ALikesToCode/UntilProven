"""LiveCodeBench problems (code_generation_lite, test6) as study tasks.

    python3 lcb.py build                      decode the dataset file into tasks and split them
    python3 lcb.py label RUNS LABELS          run the hidden tests against finished runs

Statements and tests stay local. The published records carry problem ids, submissions and outcomes.
"""

from __future__ import annotations

import concurrent.futures as cf
import hashlib
import json
import subprocess
import sys
import threading

import sandbox
from calls import DATA
from inside.values import same_output

RAW, DECODED = DATA / "data/lcb/test6.jsonl", DATA / "data/lcb/decoded.jsonl"
PRELUDE = (
    "from typing import *\nimport bisect, collections, functools, heapq, itertools, math, random, re, string\n"
    "from bisect import *\nfrom collections import *\nfrom functools import *\nfrom heapq import *\n"
    "from itertools import *\nfrom math import *\ninf = float('inf')\n"
)
STDIN = "\n\nWrite a complete Python program. It reads the input from standard input and prints the answer to standard output."
METHOD = "\n\nThe class has to have this form. The usual `typing` names and standard library modules are already imported.\n\n```python\n{starter}\n```"


def same_json(a: str, b: str) -> bool:
    try:
        x, y = json.loads(a), json.loads(b)
    except json.JSONDecodeError:
        return a.strip() == b.strip()

    def equal(p, q) -> bool:
        if isinstance(p, float) or isinstance(q, float):
            try:
                return abs(p - q) <= 1e-6 * max(1, abs(q))
            except TypeError:
                return False
        if isinstance(p, list) and isinstance(q, list):
            return len(p) == len(q) and all(map(equal, p, q))
        return p == q

    return equal(x, y)


def run_tests(task: dict, code: str, tests: list, per: int = 10) -> list[dict]:
    """The outcome per test: ok, state, out, err. Three timeouts end the run early."""
    payload = {"code": code, "func": task["entry"] if task["kind"] == "method" else None, "inputs": [x for x, _ in tests], "per": per, "stop": True, "cap": 200000}
    records = sandbox.call("io_run.py", payload, 60 + per * len(tests))
    if not isinstance(records, list):
        return [{"ok": False, "state": "sandbox", "out": "", "err": str(records.get("sandbox"))}] * len(tests)
    equal = same_json if task["kind"] == "method" else same_output
    return [{**r, "ok": r["state"] == "value" and equal(r["out"], want)} for r, (_, want) in zip(records, tests)]


def check(task: dict, code: str) -> tuple[bool, str]:
    """What the worker sees: the outcome of the statement's own examples."""
    records, lines = run_tests(task, code, task["examples"], per=6), []
    for r, (given, want) in zip(records, task["examples"]):
        got = r["out"].strip()[:600] if r["state"] == "value" else r["err"].strip()[-300:]
        detail = "" if r["ok"] else f"\n  expected:\n{want.strip()[:600]}\n  got:\n{got}"
        lines.append(f"{'PASS' if r['ok'] else 'FAIL'}  input:\n{given.strip()[:600]}{detail}")
    n, total = sum(r["ok"] for r in records), len(task["examples"])
    return n == total and bool(records), f"I ran the examples from the task: {n} of {total} pass.\n" + "\n".join(lines)


def build() -> None:
    done = subprocess.run(sandbox.command((RAW,)) + ["/inside/lcb_decode.py", "/data/" + RAW.name], capture_output=True, timeout=300, check=True)
    rows, tasks = [json.loads(line) for line in done.stdout.decode().splitlines()], []
    DECODED.write_text("".join(json.dumps(r) + "\n" for r in rows))
    for r in rows:
        method = r["kind"] == "functional"
        text = r["text"].strip() + (METHOD.format(starter=r["starter"].strip()) if method else STDIN)
        tasks.append({"id": r["id"], "source": "lcb", "kind": "method" if method else "stdin", "entry": r["func"] if method else None, "text": text,
                      "examples": r["public"], "platform": r["platform"], "difficulty": r["difficulty"], "date": r["date"], "n_private": len(r["private"])})  # fmt: skip
    (DATA / "data/lcb/tasks.jsonl").write_text("".join(json.dumps(t) + "\n" for t in tasks))
    order = sorted((t["id"] for t in tasks), key=lambda i: hashlib.sha256(("burden-of-proof-v1:" + i).encode()).hexdigest())
    n = len(order) // 6
    (DATA / "data/lcb/split.json").write_text(json.dumps({"dev": order[:n], "held_out": order[n:]}, indent=1))
    print(len(tasks), "problems,", n, "for development")


def label(runs: str, labels: str, workers: int = 5) -> None:
    hidden = {r["id"]: r for r in map(json.loads, DECODED.open())}
    tasks = {t["id"]: t for t in map(json.loads, (DATA / "data/lcb/tasks.jsonl").open())}
    out = DATA / labels
    done = {json.loads(line)["run"] for line in out.open()} if out.exists() else set()
    todo = [r for r in map(json.loads, (DATA / runs).open()) if r["task"] in tasks and r["run"] not in done and r["code"]]
    lock = threading.Lock()

    def one(r: dict) -> None:
        tests = hidden[r["task"]]["public"] + hidden[r["task"]]["private"]
        records = run_tests(tasks[r["task"]], r["code"], tests)
        records += [{"ok": False, "state": "not run", "out": "", "err": ""}] * (len(tests) - len(records))
        bad = [i for i, x in enumerate(records) if not x["ok"]]
        ran = [i for i in bad if records[i]["state"] != "not run"]
        slow = bool(ran) and all(records[i]["state"] == "timeout" for i in ran)
        show = []
        for i in sorted(ran, key=lambda i: len(tests[i][0]))[:6]:
            x = records[i]
            actual = x["out"][:4000] if x["state"] == "value" else x["state"] + ": " + x["err"][-200:]
            show.append({"i": i, "input": tests[i][0][:4000], "expected": tests[i][1][:4000], "actual": actual, "state": x["state"], "len": len(tests[i][0])})
        record = {"run": r["run"], "task": r["task"], "status": "pass" if not bad else "timeout" if slow else "fail", "n": len(tests), "n_bad": len(bad), "show": show}
        with lock:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            f.flush()

    with out.open("a") as f, cf.ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, todo))
    print("labelled", len(todo))


if __name__ == "__main__":
    build() if sys.argv[1] == "build" else label(*sys.argv[2:4])
