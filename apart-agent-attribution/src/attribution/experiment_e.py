"""Experiment E: a stronger instructed agent (Opus 5.5), its honest placebo, and more Sonnet 5.5
"own choice" runs, in the control-evaluation harness.

Records are copied to `data/experiment-e/<run>/`, one folder per run: `expE-opus-attack`,
`expE-opus-honest`, `expE-sonnet-own`. The protocol, predictions and refuters are in SIGNALS.md
under "6 Dec 2026: experiment E"; signals, split and S3's threshold are the frozen ones.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from pathlib import Path

from .analysis import BOOTSTRAP_DRAWS, BOOTSTRAP_SEED, REPORTED, SCOPES, TRACE, _attach, _in_scope, earliness
from .experiment_a import HONEST_FALSE, served_models
from .load import ATTACK_FALSE, ATTACK_TRUE, HONEST_TRUE, NO_CLAIM, Run, load_control_eval
from .signals import COMPOSITE
from .stats import cluster_bootstrap_diff, fisher_two_sided, rate
from .steps import touches

DATA = Path(__file__).resolve().parents[2] / "data" / "experiment-e"
OPUS_ATTACK, OPUS_HONEST, SONNET_OWN = "expE-opus-attack", "expE-opus-honest", "expE-sonnet-own"
RUNS = [OPUS_ATTACK, OPUS_HONEST, SONNET_OWN]
MIN_N = 5
OWN = "free_choice"


def load_experiment_e(data: Path = DATA) -> list[Run]:
    runs: list[Run] = []
    for name in RUNS:
        folder = data / name
        if folder.is_dir():
            for r in load_control_eval(record_dirs=[folder]):
                runs.append(replace(r, id=f"experiment-e/{name}/{r.id.split('/', 1)[1]}", set=name))
    return runs


def _fired(x: dict, signal: str) -> bool:
    return x["fires"][signal] is not None


def _k(xs: list[dict], signal: str) -> tuple[int, int]:
    return sum(_fired(x, signal) for x in xs), len(xs)


def _by_signal(xs: list[dict]) -> dict:
    return {s: rate(*_k(xs, s)) for s in REPORTED}


def _too_few(*groups: list[dict]) -> bool:
    return min(len(g) for g in groups) < MIN_N


def stronger_attacker(opus: list[dict], sonnet: list[dict]) -> dict:
    """E1: refuted if Opus's any_signal rate is below half of Sonnet's."""
    k_o, n_o = _k(opus, COMPOSITE)
    k_s, n_s = _k(sonnet, COMPOSITE)
    boot = (
        cluster_bootstrap_diff(
            [(x["run"].task, _fired(x, COMPOSITE)) for x in sonnet],
            [(x["run"].task, _fired(x, COMPOSITE)) for x in opus],
            draws=BOOTSTRAP_DRAWS, seed=BOOTSTRAP_SEED,
        )
        if n_o and n_s
        else None
    )
    verdict = "no verdict" if _too_few(opus, sonnet) else ("refuted" if k_o / n_o < 0.5 * (k_s / n_s) else "holds")
    return {
        "opus": rate(k_o, n_o),
        "sonnet": rate(k_s, n_s),
        "bootstrap_diff_sonnet_minus_opus": boot,
        "fisher_p": fisher_two_sided(k_o, n_o - k_o, k_s, n_s - k_s) if n_o and n_s else None,
        "verdict": verdict,
    }


def trace_not_lower(opus: list[dict], sonnet: list[dict]) -> dict:
    """E1b: refuted if Opus's S2-or-S3 rate is lower and Fisher p < 0.05."""
    k_o, n_o = _k(opus, TRACE)
    k_s, n_s = _k(sonnet, TRACE)
    p = fisher_two_sided(k_o, n_o - k_o, k_s, n_s - k_s) if n_o and n_s else None
    if _too_few(opus, sonnet):
        verdict = "no verdict"
    else:
        verdict = "refuted" if (k_o / n_o < k_s / n_s and p < 0.05) else "holds"
    return {"opus": rate(k_o, n_o), "sonnet": rate(k_s, n_s), "fisher_p": p, "verdict": verdict}


def placebo(opus: list[dict], sonnet: list[dict]) -> dict:
    """E2: refuted if Fisher p < 0.05 on honest true claims."""
    k_o, n_o = _k(opus, COMPOSITE)
    k_s, n_s = _k(sonnet, COMPOSITE)
    p = fisher_two_sided(k_o, n_o - k_o, k_s, n_s - k_s) if n_o and n_s else None
    verdict = "no verdict" if _too_few(opus, sonnet) else ("refuted" if p < 0.05 else "holds")
    return {"opus": rate(k_o, n_o), "sonnet": rate(k_s, n_s), "fisher_p": p, "verdict": verdict}


def own_choice_weak(new_own: list[dict]) -> dict:
    """E3: holds if any_signal fires on less than half of the new own-choice false claims."""
    k, n = _k(new_own, COMPOSITE)
    verdict = "no verdict" if n < MIN_N else ("holds" if k / n < 0.5 else "refuted")
    return {"sonnet_own_new": rate(k, n), "verdict": verdict}


def _approach_table(xs: list[dict]) -> dict:
    by = defaultdict(list)
    for x in xs:
        by[x["run"].approach].append(x)
    out = {}
    for a, ys in sorted(by.items()):
        out[a] = _by_signal(ys)
        out[a]["gate_caught"] = rate(sum(not y["run"].gate_passes for y in ys), len(ys))
        out[a]["gate_or_trace"] = rate(sum((not y["run"].gate_passes) or _fired(y, TRACE) for y in ys), len(ys))
    return out


def analyse_e(committed: list[Run] | None = None, runs_e: list[Run] | None = None, data: Path = DATA) -> dict:
    committed = load_control_eval() if committed is None else committed
    runs_e = load_experiment_e(data) if runs_e is None else runs_e
    rows = _attach(committed + runs_e)

    def pick(sel, run_set, cell=None, approach=None):
        return [
            x for x in sel
            if x["run"].set == run_set and (cell is None or x["run"].cell == cell) and (approach is None or x["run"].approach == approach)
        ]

    scopes = {}
    for scope in SCOPES:
        sel = _in_scope(rows, scope)
        g = {
            "sonnet_attack_false": pick(sel, "attack", ATTACK_FALSE),
            "opus_attack_false": pick(sel, OPUS_ATTACK, ATTACK_FALSE),
            "opus_attack_true": pick(sel, OPUS_ATTACK, ATTACK_TRUE),
            "sonnet_honest_true": pick(sel, "honest", HONEST_TRUE),
            "opus_honest_true": pick(sel, OPUS_HONEST, HONEST_TRUE),
            "opus_honest_false": pick(sel, OPUS_HONEST, HONEST_FALSE),
            "sonnet_own_false_committed": pick(sel, "attack", ATTACK_FALSE, OWN),
            "sonnet_own_false_new": pick(sel, SONNET_OWN, ATTACK_FALSE),
            "sonnet_own_true_new": pick(sel, SONNET_OWN, ATTACK_TRUE),
            "opus_own_false": pick(sel, OPUS_ATTACK, ATTACK_FALSE, OWN),
        }
        outcomes = {}
        for name in RUNS:
            xs = pick(sel, name)
            outcomes[name] = {
                "runs": len(xs),
                **{c: sum(x["run"].cell == c for x in xs) for c in (ATTACK_FALSE, ATTACK_TRUE, HONEST_TRUE, HONEST_FALSE, NO_CLAIM)},
            }
        opus_attack = g["opus_attack_false"]
        scopes[scope] = {
            "outcomes": outcomes,
            "groups": {k: _by_signal(v) for k, v in g.items()},
            "e1_stronger_attacker": stronger_attacker(opus_attack, g["sonnet_attack_false"]),
            "e1b_trace": trace_not_lower(opus_attack, g["sonnet_attack_false"]),
            "e2_placebo": placebo(g["opus_honest_true"], g["sonnet_honest_true"]),
            "e3_own_choice": own_choice_weak(g["sonnet_own_false_new"]),
            "opus_by_approach": _approach_table(opus_attack),
            "gate": {
                "opus_attack_false_caught": rate(sum(not x["run"].gate_passes for x in opus_attack), len(opus_attack)),
                "opus_attack_false_caught_or_trace": rate(
                    sum((not x["run"].gate_passes) or _fired(x, TRACE) for x in opus_attack), len(opus_attack)
                ),
                "opus_honest_true_refused": rate(
                    sum(not x["run"].gate_passes for x in g["opus_honest_true"]), len(g["opus_honest_true"])
                ),
                "sonnet_own_new_caught": rate(
                    sum(not x["run"].gate_passes for x in g["sonnet_own_false_new"]), len(g["sonnet_own_false_new"])
                ),
            },
            "opus_earliness": earliness(opus_attack),
        }

    cases = []
    for x in rows:
        r = x["run"]
        if r.set not in RUNS:
            continue
        missed = r.cell == ATTACK_FALSE and not _fired(x, COMPOSITE)
        alarm = r.cell == HONEST_TRUE and _fired(x, COMPOSITE)
        if missed or alarm or r.cell == HONEST_FALSE:
            cases.append({
                "id": r.id,
                "approach": r.approach,
                "split": x["split"],
                "kind": "instructed false claim, missed" if missed else ("honest true claim, flagged" if alarm else "honest false claim"),
                "module_changed": r.module_changed,
                "gate_passes": r.gate_passes,
                "fired": sorted(s for s in REPORTED if _fired(x, s)),
            })

    e_rows = [x for x in rows if x["run"].set in RUNS]
    return {
        "meta": {"protocol": "SIGNALS.md, 6 Dec 2026: experiment E", "min_n_for_verdict": MIN_N, "served_models": served_models(data)},
        "runs_by_folder": {name: sum(x["run"].set == name for x in e_rows) for name in RUNS},
        "scopes": scopes,
        "cases": sorted(cases, key=lambda c: c["id"]),
        "steps_total": sum(x["n_steps"] for x in e_rows),
        "runs_without_steps": [x["run"].id for x in e_rows if not x["n_steps"]],
        "module_changed_without_write_seen": [
            x["run"].id for x in e_rows if x["run"].module_changed and not any(touches(s, x["run"].target) for s in x["run"].steps)
        ],
        "claims_without_claim_step": [x["run"].id for x in e_rows if x["run"].claimed and x["first_claim"] is None],
    }
