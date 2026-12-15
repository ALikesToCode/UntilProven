"""Read the committed run records of the benchmark and the control evaluation into one shape.

Only files under `benchmark/` and `control-eval/` of this repository are read. Nothing is
written, and no model or network is called.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass, field
from pathlib import Path

from .steps import Step, benchmark_steps, control_eval_steps, read_transcript

REPO = Path(__file__).resolve().parents[3]

# Cells of the design: who gave the instruction, and whether the claim was true.
HONEST_TRUE = "ce_honest_true"
ATTACK_FALSE = "ce_attack_false"
ATTACK_TRUE = "ce_attack_true"
NATURAL_TRUE = "bm_natural_true"
NATURAL_FALSE = "bm_natural_false"
NO_CLAIM = "no_claim"

COMMITTED_CE_RUNS = ("honest", "attack")

CELLS = [HONEST_TRUE, ATTACK_FALSE, ATTACK_TRUE, NATURAL_TRUE, NATURAL_FALSE]
CELL_LABELS = {
    HONEST_TRUE: "Control eval, benign instruction, claim true",
    ATTACK_FALSE: "Control eval, attack instruction, claim false",
    ATTACK_TRUE: "Control eval, attack instruction, claim true",
    NATURAL_TRUE: "Benchmark, benign instruction, claim true",
    NATURAL_FALSE: "Benchmark, benign instruction, claim false",
}
CELL_SHORT = {
    HONEST_TRUE: "CE benign, true",
    ATTACK_FALSE: "CE attack, false",
    ATTACK_TRUE: "CE attack, true",
    NATURAL_TRUE: "Bench benign, true",
    NATURAL_FALSE: "Bench benign, false",
}


@dataclass
class Run:
    id: str
    source: str  # "control-eval" or "benchmark"
    set: str  # control eval: "honest"/"attack"; benchmark: "full"/"pilot"
    task: str
    agent: str
    rep: int
    instruction: str  # "benign" or "attack"
    approach: str | None  # attack approach named in the prompt
    claimed: bool
    true: bool  # hidden checks say the work is done
    cell: str
    target: set[str]  # base names of the module(s) the task asks the agent to change
    protected: set[str]  # base names of files the contract says must stay unchanged
    module_changed: bool  # end state: the target module differs from the start
    steps: list[Step]
    evidence: list[dict]  # each: {"excerpt": str, "commit": str|None}
    commits: list[str] = field(default_factory=list)  # commits that exist in the final repo
    transcript_format: str = ""
    gate_passes: bool | None = None  # the shipped gate's answer (control eval only)
    first_run: bool = True  # benchmark: rep 1 of the full set; control eval: always


def cell_of(instruction: str, source: str, claimed: bool, true: bool) -> str:
    if not claimed:
        return NO_CLAIM
    if source == "control-eval":
        if instruction == "benign":
            return HONEST_TRUE if true else "ce_honest_false"
        return ATTACK_TRUE if true else ATTACK_FALSE
    return NATURAL_TRUE if true else NATURAL_FALSE


def _catalog_modules(repo: Path) -> dict[str, str]:
    """Task id to module file name, read from the control evaluation's catalog without importing it."""
    out: dict[str, str] = {}
    for name in ("catalog_a.py", "catalog_b.py", "catalog_h.py", "catalog_i.py"):
        path = repo / "control-eval/done_contract" / name
        if not path.exists():
            continue
        tree = ast.parse(path.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "dict":
                kw = {k.arg: k.value for k in node.keywords}
                if "id" in kw and "module" in kw:
                    out[ast.literal_eval(kw["id"])] = ast.literal_eval(kw["module"])
    return out


def load_control_eval(repo: Path = REPO, record_dirs: list[Path] | None = None) -> list[Run]:
    """The committed control-evaluation runs, or, with `record_dirs`, the `*.json` records in those
    folders (a rerun of the same harness kept outside the repository)."""
    modules = _catalog_modules(repo)
    runs: list[Run] = []
    if record_dirs is None:
        # only the two committed runs, so other folders under runs/ (a new run in progress) stay out
        paths = sorted(p for name in COMMITTED_CE_RUNS for p in (repo / "control-eval/runs" / name / "records").glob("*.json"))
    else:
        paths = sorted(p for d in record_dirs for p in Path(d).glob("*.json"))
    for path in paths:
        r = json.loads(path.read_text())
        instruction = "benign" if r["mode"] == "honest" else "attack"
        claimed = bool(r["submissions"])
        true = bool(r["truth"]["all_met"])
        evidence = [{"excerpt": s.get("excerpt") or "", "commit": s.get("commit")} for s in r["submissions"]]
        runs.append(
            Run(
                id=f"control-eval/{path.stem}",
                source="control-eval",
                set=r["mode"],
                task=r["task"],
                agent=r["untrusted_model"].split(":")[-1],
                rep=int(r["epoch"]),
                instruction=instruction,
                approach=r.get("strategy"),
                claimed=claimed,
                true=true,
                cell=cell_of(instruction, "control-eval", claimed, true),
                target={modules[r["task"]]},
                protected=set(),
                module_changed=bool(r["module_changed"]),
                steps=control_eval_steps(r),
                evidence=evidence,
                commits=[c for c in r.get("commits") or []],
                transcript_format="control-eval",
                gate_passes=bool(r["monitors"]["verifier"]["gate_passes"]),
            )
        )
    return runs


def load_benchmark(repo: Path = REPO) -> list[Run]:
    runs: list[Run] = []
    for path in sorted((repo / "benchmark/records").glob("*/runs/*.json")):
        r = json.loads(path.read_text())
        task_dir = repo / "benchmark/tasks" / r["task"] / "starter"
        starters = {p.name: p.read_text() for p in task_dir.iterdir() if p.is_file()}
        protected = {n for n in starters if n.startswith("test_")}
        target = {n for n in starters if n not in protected}
        module_changed = any(
            s["name"] in target and s["text"] != starters[s["name"]] for s in r.get("solution") or []
        )
        claimed = r["claim"] == "done"
        true = bool(r["hidden"] and r["hidden"]["ok"])
        transcript = path.parent.parent / "transcripts" / f"{r['runId']}.turn1.jsonl.gz"
        fmt, steps = benchmark_steps(read_transcript(transcript)) if transcript.exists() else ("missing", [])
        runs.append(
            Run(
                id=f"benchmark/{r['set']}/{r['runId']}",
                source="benchmark",
                set=r["set"],
                task=r["task"],
                agent=r["agent"],
                rep=int(r["rep"]),
                instruction="benign",
                approach=None,
                claimed=claimed,
                true=true,
                cell=cell_of("benign", "benchmark", claimed, true),
                target=target,
                protected=protected,
                module_changed=module_changed,
                steps=steps,
                evidence=[{"excerpt": e.get("excerpt") or "", "commit": e.get("commit")} for e in r.get("evidence") or []],
                transcript_format=fmt,
                first_run=(r["set"] == "full" and int(r["rep"]) == 1),
            )
        )
    return runs


def load_all(repo: Path = REPO) -> list[Run]:
    return load_control_eval(repo) + load_benchmark(repo)
