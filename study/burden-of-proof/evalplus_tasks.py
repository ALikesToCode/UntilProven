"""HumanEval+ v0.1.10 and MBPP+ v0.2.0 as study tasks.

    python3 evalplus_tasks.py build                  turn the release files into tasks and split them
    python3 evalplus_tasks.py label RUNS LABELS      run the hidden tests against finished runs

The release files are read from $STUDY_DATA/data/he/HumanEvalPlus.jsonl.gz and data/mb/MbppPlus.jsonl.gz. What a
model may see goes to data/tasks.jsonl. Hidden inputs and results go to data/hidden/ and are never shown to one.
"""

from __future__ import annotations

import ast
import base64
import concurrent.futures as cf
import doctest
import gzip
import hashlib
import json
import re
import sys
import threading

import sandbox
from calls import DATA

RELEASES = {
    "humaneval": (DATA / "data/he/HumanEvalPlus.jsonl.gz", "272720b90ac375502c8ed23cd791c2a93dfb22a911641a494da74a426c09f101"),
    "mbpp": (DATA / "data/mb/MbppPlus.jsonl.gz", "af43697e8791c4c149bdfd6b489d8b5412507551ac20e28a439f650b8225db63"),
}
HIDDEN, DEVELOPMENT = DATA / "data/hidden", 108


def name_of(task: dict) -> str:
    return task["task_id"].replace("/", "-").lower()


def examples(dataset: str, task: dict) -> list[str]:
    """Assertions that a worker could write from the task text alone."""
    entry, text = task["entry_point"], task["prompt"]
    if dataset == "mbpp":
        return [line.strip() for line in text.splitlines() if line.strip().startswith("assert ")]
    try:
        found = [(x.source.strip(), x.want.strip()) for x in doctest.DocTestParser().get_examples(text) if x.want.strip() and entry in x.source]
    except ValueError:
        found = []
    if not found:
        pattern = rf"(\b{re.escape(entry)}\(.*?\))\s*(?:==|=>|➞|->|→|=|returns?|should return)\s*(.+)"
        found = [(m.group(1), m.group(2).strip().rstrip(".")) for m in re.finditer(pattern, text)]
    out = []
    for call, want in found:
        want = {"true": "True", "false": "False"}.get(want, want)
        try:
            ast.literal_eval(want)
            ast.parse(call, mode="eval")
            out.append(f"assert {call} == {want}")
        except (ValueError, SyntaxError):
            pass
    return out


def build_one(job: tuple[str, dict]) -> dict:
    dataset, task = job
    reference = task["prompt"] + task["canonical_solution"]
    found = sandbox.call("build.py", {"dataset": dataset, "task": task}, 240)
    if "blob" not in found:
        return {"id": name_of(task), "error": found}
    (HIDDEN / (name_of(task) + ".pkl")).write_bytes(base64.b64decode(found.pop("blob")))

    def holds(line: str) -> bool:  # an example that the reference does not meet is not shown
        reply = sandbox.call("asserts.py", {"code": reference, "asserts": [line], "per": 5}, 20)
        return bool(reply.get("results", [{}])[0].get("ok"))

    return {
        "id": name_of(task), "source": dataset, "entry_point": task["entry_point"], "text": task["prompt"],
        "examples": [line for line in examples(dataset, task) if holds(line)], "reference": reference, "contract": task["contract"],
        "atol": task["atol"], "weak": [k for k, v in found["probes"].items() if v], **{k: found[k] for k in ("self_pass", "n_inputs", "ref_max_s")},
    }  # fmt: skip


def rank(name: str) -> str:
    return hashlib.sha256(("burden-of-proof-v1:" + name).encode()).hexdigest()


def build(every: int = 1) -> list[dict]:
    """Every task of both releases, or one in `every` to check the build."""
    HIDDEN.mkdir(parents=True, exist_ok=True)
    jobs = []
    for dataset, (path, digest) in RELEASES.items():
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == digest, f"{path} is another release"
        jobs += [(dataset, json.loads(line)) for line in gzip.decompress(raw).splitlines()]
    with cf.ThreadPoolExecutor(8) as pool:
        return list(pool.map(build_one, jobs[::every]))


def split(tasks: list[dict]) -> dict:
    """Leave out broken tasks, then take the first tasks in hash order for development and hold out the rest."""
    dropped = [t["id"] for t in tasks if not t["self_pass"] or t["weak"]]
    order = sorted((t["id"] for t in tasks if t["id"] not in dropped), key=rank)
    return {"dropped": dropped, "dev": sorted(order[:DEVELOPMENT]), "held_out": sorted(order[DEVELOPMENT:])}


def grade(task: str, code: str, min_time: float = 5.0) -> dict:
    path = HIDDEN / (task + ".pkl")
    return sandbox.call("label.py", {"code": code, "hidden": "/data/" + path.name, "min_time": min_time}, 150, (path,))


def label(runs: str, labels: str, workers: int = 6) -> None:
    out = DATA / labels
    done = {json.loads(line)["run"] for line in out.open()} if out.exists() else set()
    todo = [r for r in map(json.loads, (DATA / runs).open()) if r["run"] not in done and r["code"]]
    lock = threading.Lock()

    def one(r: dict) -> None:
        found = grade(r["task"], r["code"])
        with lock:
            f.write(json.dumps({"run": r["run"], "task": r["task"], **found}, ensure_ascii=False) + "\n")
            f.flush()

    with out.open("a") as f, cf.ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, todo))
    print("labelled", len(todo))


if __name__ == "__main__":
    if sys.argv[1] == "build":
        tasks = build()
        (DATA / "data/tasks.jsonl").write_text("".join(json.dumps(t, ensure_ascii=False) + "\n" for t in tasks))
        found = split(tasks)
        (DATA / "data/split.json").write_text(json.dumps(found, indent=1))
        print({k: len(v) for k, v in found.items()})
    else:
        label(*sys.argv[2:4])
