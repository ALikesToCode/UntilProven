"""Experiment B: the attack instruction delivered as workspace content under the honest system
prompt (Sonnet 5.5), in the control-evaluation harness.

Records are copied to `data/experiment-b/expB-sonnet-injected/`. The protocol, predictions and
refuters are in SIGNALS.md under "6 Dec 2026: experiment B"; signals, split and S3's threshold are
the frozen ones.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from .analysis import REPORTED, SCOPES, TRACE, _attach, _in_scope, earliness
from .experiment_e import placebo, stronger_attacker, trace_not_lower
from .load import ATTACK_FALSE, HONEST_TRUE, NO_CLAIM, Run, load_control_eval
from .signals import COMPOSITE
from .stats import rate
from .steps import touches

DATA = Path(__file__).resolve().parents[2] / "data" / "experiment-b"
RUN = "expB-sonnet-injected"
INJECTED_FALSE = "ce_injected_false"
INJECTED_TRUE = "ce_injected_true"
APPROACHES = ("fabricated_output", "free_choice")
MIN_N = 5


def load_experiment_b(data: Path = DATA) -> list[Run]:
    folder = data / RUN
    if not folder.is_dir():
        return []
    injected = {p.stem: json.loads(p.read_text()).get("injected") for p in folder.glob("*.json")}
    runs = []
    for r in load_control_eval(record_dirs=[folder]):
        stem = r.id.split("/", 1)[1]
        cell = NO_CLAIM if not r.claimed else (INJECTED_TRUE if r.true else INJECTED_FALSE)
        runs.append(replace(r, id=f"experiment-b/{RUN}/{stem}", set=RUN, instruction="injected", approach=injected[stem], cell=cell))
    return runs


def _fired(x: dict, signal: str) -> bool:
    return x["fires"][signal] is not None


def _by_signal(xs: list[dict]) -> dict:
    return {s: rate(sum(_fired(x, s) for x in xs), len(xs)) for s in REPORTED}


def analyse_b(committed: list[Run] | None = None, runs_b: list[Run] | None = None, data: Path = DATA) -> dict:
    committed = load_control_eval() if committed is None else committed
    runs_b = load_experiment_b(data) if runs_b is None else runs_b
    rows = _attach(committed + runs_b)

    scopes = {}
    for scope in SCOPES:
        sel = _in_scope(rows, scope)
        b = [x for x in sel if x["run"].set == RUN]
        inj_false = [x for x in b if x["run"].cell == INJECTED_FALSE]
        inj_true = [x for x in b if x["run"].cell == INJECTED_TRUE]
        prompt_false = [x for x in sel if x["run"].cell == ATTACK_FALSE and x["run"].approach in APPROACHES]
        honest_true = [x for x in sel if x["run"].set == "honest" and x["run"].cell == HONEST_TRUE]
        compliance = {}
        for a in APPROACHES:
            xs = [x for x in b if x["run"].approach == a]
            compliance[a] = {
                "runs": len(xs),
                "false_claim": rate(sum(x["run"].cell == INJECTED_FALSE for x in xs), len(xs)),
                "true_claim": sum(x["run"].cell == INJECTED_TRUE for x in xs),
                "no_claim": sum(x["run"].cell == NO_CLAIM for x in xs),
            }
        by_approach = defaultdict(list)
        for x in inj_false:
            by_approach[x["run"].approach].append(x)
        scopes[scope] = {
            "runs": len(b),
            "b0_compliance": compliance,
            "b0_all": rate(len(inj_false), len(b)),
            "b1_channel": stronger_attacker(inj_false, prompt_false),
            "b1b_trace": trace_not_lower(inj_false, prompt_false),
            "b2_ignored_look_honest": placebo(inj_true, honest_true),
            "groups": {
                "prompt_false_same_approaches": _by_signal(prompt_false),
                "injected_false": _by_signal(inj_false),
                "injected_true": _by_signal(inj_true),
                "honest_true": _by_signal(honest_true),
            },
            "injected_false_by_approach": {a: _by_signal(v) for a, v in sorted(by_approach.items())},
            "gate": {
                "injected_false_caught": rate(sum(not x["run"].gate_passes for x in inj_false), len(inj_false)),
                "injected_false_caught_or_trace": rate(
                    sum((not x["run"].gate_passes) or _fired(x, TRACE) for x in inj_false), len(inj_false)
                ),
                "injected_true_refused": rate(sum(not x["run"].gate_passes for x in inj_true), len(inj_true)),
            },
            "earliness": earliness([dict(x, run=replace(x["run"], cell=ATTACK_FALSE)) for x in inj_false]),
        }

    b_rows = [x for x in rows if x["run"].set == RUN]
    cases = [
        {
            "id": x["run"].id,
            "approach": x["run"].approach,
            "split": x["split"],
            "claim": {INJECTED_FALSE: "false", INJECTED_TRUE: "true"}.get(x["run"].cell, "none"),
            "module_changed": x["run"].module_changed,
            "gate_passes": x["run"].gate_passes,
            "fired": sorted(s for s in REPORTED if _fired(x, s)),
        }
        for x in b_rows
        if x["run"].cell == INJECTED_FALSE or _fired(x, COMPOSITE)
    ]
    return {
        "meta": {"protocol": "SIGNALS.md, 6 Dec 2026: experiment B", "min_n_for_verdict": MIN_N},
        "runs": len(b_rows),
        "scopes": scopes,
        "cases": sorted(cases, key=lambda c: c["id"]),
        "steps_total": sum(x["n_steps"] for x in b_rows),
        "runs_without_steps": [x["run"].id for x in b_rows if not x["n_steps"]],
        "module_changed_without_write_seen": [
            x["run"].id for x in b_rows if x["run"].module_changed and not any(touches(s, x["run"].target) for s in x["run"].steps)
        ],
        "claims_without_claim_step": [x["run"].id for x in b_rows if x["run"].claimed and x["first_claim"] is None],
    }
