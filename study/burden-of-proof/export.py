"""Join decisions, labels and adjudication into the published records: `python3 export.py NAME [NAME ...]`.

One line per submission. LiveCodeBench statements are not ours to publish, so its records carry the problem id,
the submission, the cases and the outcomes, and no statement text. Where a submission or a case repeats 25 or more
words of the statement in a row, such as a long example, a note stands in their place.
"""

from __future__ import annotations

import json
import re
import sys

import calls
import study
import submissions
from analyze import CONFIG, RESULTS

WORD, RUN = re.compile(r"[A-Za-z0-9]+"), 25


def without_quotes(x, statement: str):
    """The same record, without any run of 25 or more words that also stands in the statement."""
    if isinstance(x, dict):
        return {k: without_quotes(v, statement) for k, v in x.items()}
    if isinstance(x, list):
        return [without_quotes(v, statement) for v in x]
    if not isinstance(x, str):
        return x
    words, known = list(WORD.finditer(x)), [w.lower() for w in WORD.findall(statement)]
    runs = {tuple(known[i : i + RUN]) for i in range(len(known) - RUN + 1)}
    quoted = sorted({n for i in range(len(words) - RUN + 1) if tuple(w[0].lower() for w in words[i : i + RUN]) in runs for n in range(i, i + RUN)})
    out, at = [], 0
    for first in (n for n in quoted if n - 1 not in quoted):
        last = first
        while last + 1 in quoted:
            last += 1
        out += [x[at : words[first].start()], f"[{last - first + 1} words of the statement left out]"]
        at = words[last].end()
    return "".join([*out, x[at:]])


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
        record = {
            **{k: s[k] for k in ("run", "task", "worker", "set", "status", "work_tokens", "code", "report")},
            "adjudicated": word_for(s, attempts, judged, disputed), "judged": judged.get(s["run"], {}).get("asked", []), "attempts": attempts,
        }  # fmt: skip
        out.append(without_quotes(record, s["text"]) if s["set"] == "lcb" else record)
    return out


if __name__ == "__main__":
    RESULTS.mkdir(exist_ok=True)
    for name in sys.argv[1:]:
        rows = records(name)
        (RESULTS / f"records-{name}.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
        print(name, len(rows), "records")
