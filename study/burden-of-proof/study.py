"""The steps of the study. Every step resumes where it stopped.

    python3 freeze.py "why"              before the first review of a held-out set
    python3 study.py review SET          all arms on one set, written to out/decisions-<name>.jsonl
    python3 study.py adjudicate SET      the two judges on every dispute of an EvalPlus set, written to out/adjudicated-<name>.jsonl
    python3 study.py relabel SET "why"   go on with corrected labels. The old ones are those in results/records-<name>.jsonl

SET is a key of config.json. Set STUDY_DATA to the folder that holds data/ and out/.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import adjudicate
import calls
import freeze
import referee
import review
import submissions

HERE = Path(__file__).resolve().parent


def every(spec: dict) -> list[dict]:
    """All submissions of a source."""
    if spec["source"] == "untilproven":
        return submissions.untilproven(spec["part"])
    return {"evalplus": submissions.evalplus, "lcb": submissions.livecodebench}[spec["source"]](spec["runs"], spec["labels"])


def load(spec: dict) -> list[dict]:
    """The submissions of one set of the study."""
    subs = [s for s in every(spec) if s["task"] in spec.get("tasks", [s["task"]]) and s["task"] not in spec.get("without", [])]
    return choose(subs, spec.get("wrong"), spec.get("correct"))


def choose(subs: list[dict], wrong: int | None, correct: int | None) -> list[dict]:
    """The first `wrong` failing and `correct` passing submissions in an order fixed by a hash of their names."""
    order = sorted(subs, key=lambda s: hashlib.sha256(("burden-of-proof-v1:" + s["run"]).encode()).hexdigest())
    bad, good = [s for s in order if not s["ok"]], [s for s in order if s["ok"]]
    return bad[:wrong] + good[:correct]


def write(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(len(rows), "records in", path)


def main(step: str, name: str, why: str = "") -> None:
    config = json.loads((HERE / "config.json").read_text())
    spec = config["sets"][name]
    subs = load(spec)
    print(name, len(subs), "submissions,", sum(not s["ok"] for s in subs), "fail the hidden tests", flush=True)
    options = config["run"]
    out = calls.DATA / "out"
    decided = out / f"decisions-{name}.jsonl"
    if step == "review":
        if not name.startswith("dev-"):
            freeze.require(name, subs)
        reviewer = spec["reviewer"]
        store = calls.Store(out / f"calls-{name}.jsonl")
        decisions = review.review(
            subs, reviewer, store, spec["attempts"], spec["blind"], spec["solve"], config["params"], tuple(spec.get("arms", review.ARMS)),
            blind_attempts=config["blind_attempts"], **options,
        )  # fmt: skip
        referee.add_referee(decisions, submissions.references(spec["source"], every(spec)))
        write(decided, decisions)
    elif step == "adjudicate" and spec["source"] == "evalplus":
        store = calls.Store(out / "calls-judges.jsonl")
        labels = {x["run"]: x for x in submissions.read_lines(calls.DATA / spec["labels"])}
        slow = {**options, "per_model": 3}
        rows = adjudicate.rejections(subs, submissions.read_lines(decided), store, **slow)
        rows += adjudicate.failures([s for s in subs if s["status"] == "fail"], labels, store, **slow)
        write(out / f"adjudicated-{name}.jsonl", rows)
    elif step == "relabel" and why:
        before = {u["run"]: u["status"] for u in submissions.read_lines(HERE / f"results/records-{name}.jsonl")}
        print("corrected labels:", freeze.relabel(name, subs, before, why))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(*sys.argv[1:4])
