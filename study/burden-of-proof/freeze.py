"""Fix everything that decides a result before the first review of a held-out set.

    python3 freeze.py "why"      add a dated entry to freeze.json with the SHA-256 of every file below
    python3 freeze.py --check    exit 1 when a file differs from the last entry

`study.py review` refuses to work on a held-out set when a file differs from the last entry. The first entry stays,
so a later change shows with its date, its reason and the files it touched. The first review of a set also
records a digest of its submissions and labels, and every later step has to find the same ones.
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


def require(name: str, subs: list[dict]) -> None:
    """Stop unless the code is the frozen one and the set holds the submissions of its first review."""
    state = read()
    if found := changed(state):
        raise SystemExit("Not frozen, or changed since the freeze: " + ", ".join(found))
    seen = {"submissions": len(subs), "fail": sum(s["status"] == "fail" for s in subs), "too slow": sum(s["status"] == "timeout" for s in subs), "sha256": digest_of(subs)}
    if name not in state["sets"]:
        state["sets"][name] = {"first review": now(), **seen}
        write(state)
    elif {k: state["sets"][name][k] for k in seen} != seen:
        raise SystemExit(f"{name} no longer holds the submissions of its first review")


if __name__ == "__main__":
    if sys.argv[1:] == ["--check"]:
        found = changed(read())
        print("changed: " + ", ".join(found) if found else "The files match the freeze.")
        sys.exit(bool(found))
    print("frozen:", ", ".join(add(sys.argv[1] if len(sys.argv) > 1 else "first freeze")))
