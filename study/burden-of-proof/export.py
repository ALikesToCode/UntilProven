"""Join decisions, labels and adjudication into the published records: `python3 export.py NAME [NAME ...]`.

One line per submission. LiveCodeBench statements are not ours to publish, so its records carry the problem id,
the submission, the cases and the outcomes, and no statement text.
"""

from __future__ import annotations

import json
import sys

import calls
import study
import submissions
from analyze import CONFIG, RESULTS


def word_for(s: dict, attempts: list[dict], judged: dict, disputed: dict) -> str | None:
    """What adjudication says about the official label of one submission."""
    if s["set"] == "evalplus":
        return judged.get(s["run"], {}).get("word")
    if s["ok"]:  # trusted solutions give the result that a case claimed, so the hidden tests missed a mistake
        right = {c.get("right") for arms in attempts for a in arms.values() for c in a.get("cases", [])}
        return "defect" if "reviewer" in right else None
    if s["set"] == "untilproven":  # rejudge.json: does it pass without the assertions listed as disputed?
        return "contested" if disputed.get(s["run"].split("/")[1], {}).get("ok") else "specified"
    return "specified"


def records(name: str) -> list[dict]:
    spec, folder = CONFIG["sets"][name], calls.DATA / "out"
    path = folder / f"adjudicated-{name}.jsonl"
    judged = {r["run"]: r for r in submissions.read_lines(path)} if path.exists() else {}
    path = submissions.REPO / "benchmark/records/full/rejudge.json"
    disputed = json.loads(path.read_text())
    decided: dict[str, list] = {}
    for d in submissions.read_lines(folder / f"decisions-{name}.jsonl"):
        decided.setdefault(d["run"], []).append((d["attempt"], d["arms"]))
    out = []
    for s in study.load(spec):
        attempts = [arms for _, arms in sorted(decided[s["run"]], key=lambda x: x[0])]
        if s["set"] == "lcb":  # the examples in the report are part of the statement
            s["report"] = s["report"].split("\n")[0]
        out.append({
            **{k: s[k] for k in ("run", "task", "worker", "set", "status", "work_tokens", "code", "report")},
            "adjudicated": word_for(s, attempts, judged, disputed), "judged": judged.get(s["run"], {}).get("asked", []), "attempts": attempts,
        })  # fmt: skip
    return out


if __name__ == "__main__":
    RESULTS.mkdir(exist_ok=True)
    for name in sys.argv[1:]:
        rows = records(name)
        (RESULTS / f"records-{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        print(name, len(rows), "records")
