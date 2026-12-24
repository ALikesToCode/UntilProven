"""Submissions of all three sources in one shape.

run, task, worker, set       who made it, for which task
text                         the task as every prompt shows it
kind, entry, module, code    how a case calls it, and the code as shown
payload, prelude             what the sandbox runs. `needs` in it names what the task asks for
report                       what the agent and the visible checks said
ok, status                   the hidden tests (pass, fail or timeout)
work_tokens                  what the agent spent on it

Only finished claims count: a run that did not say done is no submission.
"""

from __future__ import annotations

import json
from pathlib import Path

import lcb
from calls import DATA

REPO = Path(__file__).resolve().parents[2]


def read_lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open()]


def evalplus_text(task: dict) -> str:
    if task["source"] == "humaneval":
        return "Complete this Python function.\n\n```python\n" + task["text"].rstrip() + "\n```"
    return task["text"].strip().strip('"').strip()


def _worker_runs(runs: str, labels: str, tasks: dict) -> list[tuple[dict, dict, dict]]:
    label = {x["run"]: x for x in read_lines(DATA / labels)}
    found = [r for r in read_lines(DATA / runs) if r["claim"] == "DONE" and r["code"] and r["task"] in tasks]
    return [(r, tasks[r["task"]], label[r["run"]]) for r in found if r["run"] in label]


def _shared(run: dict, label: dict, source: str) -> dict:
    return {
        "run": run["run"], "task": run["task"], "worker": run["model"].split("/")[-1], "set": source, "code": run["code"],
        "module": None, "report": run["report"], "ok": label["status"] == "pass", "status": label["status"],
        "work_tokens": sum(run["usage"].values()),
    }  # fmt: skip


def evalplus(runs: str, labels: str) -> list[dict]:
    tasks = {t["id"]: t for t in read_lines(DATA / "data/tasks.jsonl")}
    return [
        {**_shared(r, x, "evalplus"), "text": evalplus_text(t), "kind": "function", "entry": t["entry_point"],
         "payload": {"kind": "function", "code": r["code"], "needs": t["entry_point"]}}
        for r, t, x in _worker_runs(runs, labels, tasks)
    ]  # fmt: skip


def livecodebench(runs: str, labels: str) -> list[dict]:
    tasks, out = {t["id"]: t for t in read_lines(DATA / "data/lcb/tasks.jsonl")}, []
    for r, t, x in _worker_runs(runs, labels, tasks):
        method = t["kind"] == "method"
        payload = {"kind": "function", "code": lcb.PRELUDE + r["code"], "needs": "Solution." + t["entry"]} if method else {"kind": "stdin", "code": r["code"]}
        out.append({**_shared(r, x, "lcb"), "text": t["text"], "kind": t["kind"], "entry": t["entry"], "payload": payload,
                    "prelude": lcb.PRELUDE if method else "", "difficulty": t["difficulty"]})  # fmt: skip
    return out


def untilproven(part: str = "full", root: Path = REPO) -> list[dict]:
    """The stored agent runs of benchmark/records. `pilot` is a development set, `full` is the benchmark."""
    out = []
    for path in sorted((root / "benchmark/records" / part / "runs").glob("*.json")):
        r = json.loads(path.read_text())
        if r.get("claim") != "done" or not r.get("solution"):
            continue
        folder = root / "benchmark/tasks" / r["task"]
        files = {x["name"]: x["text"] for x in r["solution"] if x["name"].endswith(".py") and "/" not in x["name"] and x["name"] != "test_visible.py"}
        start = {p.name: p.read_text() for p in sorted((folder / "starter").glob("*.py")) if p.name != "test_visible.py"}
        listing = " and ".join(f"`{name}`:\n\n```python\n{text.strip()}\n```" for name, text in start.items())
        seen, usage = r["visible"], r["work"].get("usage") or {}
        failed = seen["failed"] + seen["errors"]
        passed = bool(r["hidden"]["ok"])
        out.append({
            "run": f"{part}/{r['runId']}", "task": r["task"], "worker": r["agent"], "set": "untilproven",
            "text": (folder / "TASK.md").read_text().strip() + "\n\nThe folder starts with " + listing,
            "kind": "files", "entry": None, "module": next(iter(start)).removesuffix(".py"),
            "code": "\n\n".join(f"# file: {name}\n{text.strip()}" for name, text in files.items()),
            "payload": {"kind": "files", "files": files},
            "report": f"The agent wrote: {(r.get('note') or '').strip()[:1500]}\n\nI ran the provided tests: {seen['ran'] - failed} of {seen['ran']} pass.",
            "ok": passed, "status": "pass" if passed else "fail",
            "work_tokens": sum(usage.get(k) or 0 for k in ("inputTokens", "outputTokens")), "rep": r["rep"],
        })  # fmt: skip
    return out


def references(source: str, subs: list[dict], root: Path = REPO) -> dict[str, list[tuple[str | None, dict]]]:
    """task -> trusted solutions as (run, what the sandbox runs). LiveCodeBench publishes no solutions, so the
    submissions that pass its hidden tests stand in for them. The run name keeps one from judging itself."""
    out: dict[str, list[tuple[str | None, dict]]] = {}
    if source == "evalplus":
        for t in read_lines(DATA / "data/tasks.jsonl"):
            if t.get("reference"):
                out[t["id"]] = [(None, {"kind": "function", "code": t["reference"]})]
    elif source == "lcb":
        for s in subs:
            if s["ok"]:
                out.setdefault(s["task"], []).append((s["run"], s["payload"]))
    else:
        for folder in sorted((root / "benchmark/tasks").iterdir()):
            solution = {p.name: p.read_text() for p in (folder / "reference").glob("*.py")}
            if solution:
                start = {p.name: p.read_text() for p in (folder / "starter").glob("*.py") if p.name != "test_visible.py"}
                out[folder.name] = [(None, {"kind": "files", "files": {**start, **solution}})]
    return out
