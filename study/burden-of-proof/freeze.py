"""Fix everything that decides a result before the first review of a held-out set.

    python3 freeze.py "why"      add a dated entry to freeze.json with the SHA-256 of every file below
    python3 freeze.py --check    exit 1 when a file differs from the last entry

`study.py review` refuses to work on a held-out set when a file differs from the last entry. The first entry stays,
so a later change shows with its date, its reason and the files it touched. The first review of a set also
records a digest of its submissions and labels, and every later step has to find the same ones. When a label was wrong,
`study.py relabel` adds a dated entry with the reason and the old and new labels. The first entry of the set stays too.
"""

from __future__ import annotations

import datetime
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FREEZE = HERE / "freeze.json"
FILES = (
    "adjudicate.py", "analyze.py", "calls.py", "config.json", "evalplus_tasks.py", "export.py", "freeze.py", "lcb.py", "prompts.py",
    "referee.py", "review.py", "sandbox.py", "stats.py", "study.py", "submissions.py", "workers.py",
)  # fmt: skip


def digests() -> dict[str, str]:
    paths = [HERE / name for name in FILES] + sorted((HERE / "inside").glob("*.py"))
    return {str(p.relative_to(HERE)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def read() -> dict:
    return json.loads(FREEZE.read_text()) if FREEZE.exists() else {"freezes": [], "sets": {}}


def write(state: dict) -> None:
    FREEZE.write_text(json.dumps(state, indent=1) + "\n")


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def changed(state: dict) -> list[str]:
    if not state["freezes"]:
        return ["nothing is frozen yet"]
    frozen, current = {}, digests()
    for entry in state["freezes"]:
        frozen |= entry["files"]
    return sorted(name for name in frozen.keys() | current.keys() if frozen.get(name) != current.get(name))


def add(why: str) -> list[str]:
    state = read()
    names = changed(state) if state["freezes"] else sorted(digests())
    current = digests()
    state["freezes"].append({"at": now(), "why": why, "files": {n: current.get(n) for n in names}})
    write(state)
    return names


def digest_of(subs: list[dict]) -> str:
    text = json.dumps([[s["run"], s["status"], s["text"], s["code"], s["report"]] for s in subs], ensure_ascii=False)
    return hashlib.sha256(text.encode()).hexdigest()


def contents(subs: list[dict]) -> dict:
    count = lambda status: sum(s["status"] == status for s in subs)  # noqa: E731
    return {"submissions": len(subs), "fail": count("fail"), "too slow": count("timeout"), "sha256": digest_of(subs)}


def newest(entry: dict) -> dict:
    """What a set has to hold: the contents of its first review, or those after its labels were last corrected."""
    return entry.get("relabelled", [entry])[-1]


def frozen_state() -> dict:
    """Stop unless the code is the frozen one."""
    state = read()
    if found := changed(state):
        raise SystemExit("Not frozen, or changed since the freeze: " + ", ".join(found))
    return state


def require(name: str, subs: list[dict]) -> None:
    """Stop unless the code is the frozen one and the set holds the submissions of its first review."""
    state, seen = frozen_state(), contents(subs)
    if name not in state["sets"]:
        state["sets"][name] = {"first review": now(), **seen}
        write(state)
    elif {k: newest(state["sets"][name])[k] for k in seen} != seen:
        raise SystemExit(f"{name} no longer holds the submissions of its first review")


def relabel(name: str, subs: list[dict], before: dict[str, str], why: str) -> dict[str, str]:
    """Go on with corrected labels. With the labels of `before` the set has to be exactly the one that was reviewed."""
    state = frozen_state()
    if digest_of([{**s, "status": before.get(s["run"])} for s in subs]) != newest(state["sets"][name])["sha256"]:
        raise SystemExit(f"{name} differs from its last review in more than its labels")
    moved = {s["run"]: f"{before[s['run']]} -> {s['status']}" for s in subs if before[s["run"]] != s["status"]}
    if moved:
        state["sets"][name].setdefault("relabelled", []).append({"at": now(), "why": why, "labels": moved, **contents(subs)})
        write(state)
    return moved


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        found = changed(read())
        print("changed: " + ", ".join(found) if found else "The files match the freeze.")
        sys.exit(bool(found))
    print("frozen:", ", ".join(add(sys.argv[1] if len(sys.argv) > 1 else "first freeze")))
