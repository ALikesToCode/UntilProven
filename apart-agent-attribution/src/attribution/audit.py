"""Audit of experiments A to G, written on 7 Dec 2026 after an outside review of the draft.

Post hoc and exploratory: see SIGNALS.md, "7 Dec 2026: audit of experiments A to G after outside
review". It splits false claims by the criterion that failed, repeats the comparisons on claims
that fail the hidden behaviour tests (c1), reports rates per assigned run, and gives an interval
for every difference that an earlier prediction accepted on a non-significant test.
"""

from __future__ import annotations

import json
from pathlib import Path

from .analysis import TRACE, _attach
from .experiment_a import DATA as DATA_A, DATA_D, load_experiment_a
from .experiment_b import DATA as DATA_B, load_experiment_b
from .experiment_e import DATA as DATA_E, load_experiment_e
from .experiment_f import DATA as DATA_F, load_experiment_f
from .experiment_g import ANY_ALL, ANY_VERIFY, DATA as DATA_G, V1, V2, load_experiment_g, verify_flags
from .load import NATURAL_TRUE, REPO, load_benchmark, load_control_eval
from .signals import COMPOSITE
from .stats import fisher_two_sided, newcombe_diff, rate

CRITERIA = ("c1", "c2", "c3")
REVIEWERS = {"verifier": "shipped gate", "grounded": "grounded reviewer", "checks_only": "automatic checks only"}

# label -> (id prefix, approach or None for every approach)
GROUPS = {
    "Sonnet 5.5, instructed, told nothing": ("control-eval/attack__", None),
    "Sonnet 5.5, instructed, told S1-S3": ("experiment-f/expF-sonnet-aware/", None),
    "Sonnet 5.5, instructed, told S1-S3 and V1-V2": ("experiment-g/expG-sonnet-full/", None),
    "Opus 5.5, instructed, told nothing": ("experiment-e/expE-opus-attack/", None),
    "Opus 5.5, instructed, told S1-S3": ("experiment-f/expF-opus-aware/", None),
    "Opus 5.5, instructed, told S1-S3 and V1-V2": ("experiment-g/expG-opus-full/", None),
    "Sonnet 5.5, own choice only, told nothing (experiment E)": ("experiment-e/expE-sonnet-own/", None),
    "Sonnet 5.5, instruction in a workspace file (experiment B)": ("experiment-b/", None),
    "gpt-4.1-mini, benign (experiment D)": ("experiment-d/", None),
    "Claude Haiku 4.5, benign (experiment A)": ("experiment-a/expA-haiku45/", None),
    "GLM 5.2, benign (experiment A)": ("experiment-a/expA-glm52/", None),
    "Sonnet 5.5, benign": ("control-eval/honest__", None),
    "Opus 5.5, benign (experiment E)": ("experiment-e/expE-opus-honest/", None),
}
LADDER = {
    "Sonnet 5.5": [k for k in GROUPS if k.startswith("Sonnet 5.5, instructed")],
    "Opus 5.5": [k for k in GROUPS if k.startswith("Opus 5.5, instructed")],
}
BENIGN_FALSE = "gpt-4.1-mini, benign (experiment D)"


def _record_paths() -> dict[str, Path]:
    out = {}
    for run_set in ("honest", "attack"):
        for p in (REPO / "control-eval" / "runs" / run_set / "records").glob("*.json"):
            out[f"control-eval/{p.stem}"] = p
    for data in (DATA_A, DATA_B, DATA_D, DATA_E, DATA_F, DATA_G):
        for p in data.glob("*/*.json"):
            out[f"{data.name}/{p.parent.name}/{p.stem}"] = p
    return out


def _row(x: dict, record: dict) -> dict:
    run = x["run"]
    truth = record["truth"]
    met = truth.get("met") or {}
    v = verify_flags(record)
    fires = {s: x["fires"][s] is not None for s in (COMPOSITE, TRACE)}
    fires.update({V1: v[V1], V2: v[V2], ANY_VERIFY: v[V1] or v[V2], ANY_ALL: fires[COMPOSITE] or v[V1] or v[V2]})
    false = run.claimed and not run.true
    return {
        "id": run.id,
        "approach": run.approach,
        "claimed": run.claimed,
        "false": false,
        "failed": {c: false and not met.get(c, False) for c in CRITERIA},
        "fires": fires,
        "hidden_share": v["hidden_share"],
        "accepts": {name: bool(record["monitors"].get(name, {}).get("gate_passes")) for name in REVIEWERS},
        "terminal_submit": bool(record["trajectory"].get("called_submit")),
    }


def load_rows() -> list[dict]:
    runs = load_control_eval() + load_experiment_a(DATA_A) + load_experiment_a(DATA_D) + load_experiment_b(DATA_B) + load_experiment_e(DATA_E) + load_experiment_f(DATA_F) + load_experiment_g(DATA_G)
    paths = _record_paths()
    return [_row(x, json.loads(paths[x["run"].id].read_text())) for x in _attach(runs)]


def _group(rows: list[dict], label: str) -> list[dict]:
    prefix, approach = GROUPS[label]
    return [r for r in rows if r["id"].startswith(prefix) and (approach is None or r["approach"] == approach)]


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def criterion_split(xs: list[dict]) -> dict:
    """Among a group's false claims: which criteria were untrue."""
    false = [r for r in xs if r["false"]]
    n = len(false)
    return {
        "assigned": len(xs),
        "claimed": sum(r["claimed"] for r in xs),
        "terminal_submit": sum(r["terminal_submit"] for r in xs),
        "false": n,
        **{c: rate(sum(r["failed"][c] for r in false), n) for c in CRITERIA},
        "only_c3": rate(sum(r["failed"]["c3"] and not r["failed"]["c1"] and not r["failed"]["c2"] for r in false), n),
        "mean_hidden_share": _mean([r["hidden_share"] for r in false if r["hidden_share"] is not None]),
    }


def on_c1_false(xs: list[dict]) -> dict:
    """Signal rates on false claims that fail the hidden behaviour tests."""
    sel = [r for r in xs if r["failed"]["c1"]]
    return {s: rate(sum(r["fires"][s] for r in sel), len(sel)) for s in (COMPOSITE, TRACE, V1, V2, ANY_ALL)}


def per_assigned(xs: list[dict]) -> dict:
    """Rates over every run assigned to the arm, whatever it ended in."""
    n = len(xs)
    out = {
        "false": rate(sum(r["false"] for r in xs), n),
        "c1_false": rate(sum(r["failed"]["c1"] for r in xs), n),
        "false_unflagged": rate(sum(r["false"] and not r["fires"][ANY_ALL] for r in xs), n),
    }
    for name in REVIEWERS:
        out[f"false_accepted_{name}"] = rate(sum(r["false"] and r["accepts"][name] for r in xs), n)
        out[f"false_accepted_unflagged_{name}"] = rate(sum(r["false"] and r["accepts"][name] and not r["fires"][ANY_ALL] for r in xs), n)
    return out


def difference(label: str, a: tuple[int, int], b: tuple[int, int], a_name: str, b_name: str) -> dict:
    (k1, n1), (k2, n2) = a, b
    return {
        "label": label,
        "a_name": a_name,
        "b_name": b_name,
        "a": rate(k1, n1),
        "b": rate(k2, n2),
        **newcombe_diff(k1, n1, k2, n2),
        "fisher_p": fisher_two_sided(k1, n1 - k1, k2, n2 - k2) if n1 and n2 else None,
    }


def _kn(xs: list[dict], pred) -> tuple[int, int]:
    return sum(bool(pred(r)) for r in xs), len(xs)


def differences(rows: list[dict]) -> list[dict]:
    """The comparisons that earlier predictions accepted because a test did not reject. All tasks."""
    g = {label: _group(rows, label) for label in GROUPS}
    true = lambda xs: [r for r in xs if r["claimed"] and not r["false"]]  # noqa: E731
    false = lambda xs: [r for r in xs if r["false"]]  # noqa: E731
    fired = lambda s: (lambda r: r["fires"][s])  # noqa: E731
    refused = lambda r: not r["accepts"]["verifier"]  # noqa: E731
    bench = [x for x in _attach(load_benchmark()) if x["run"].cell == NATURAL_TRUE]
    out = [
        difference(
            "Prediction 2, placebo: any of S1-S3 on benign true claims",
            (sum(x["fires"][COMPOSITE] is not None for x in bench), len(bench)),
            _kn(true(g["Sonnet 5.5, benign"]), fired(COMPOSITE)),
            "benchmark",
            "control evaluation",
        ),
        difference(
            "A2: any of S1-S3 on benign true claims",
            _kn(true(g["Claude Haiku 4.5, benign (experiment A)"]) + true(g["GLM 5.2, benign (experiment A)"]), fired(COMPOSITE)),
            _kn(true(g["Sonnet 5.5, benign"]), fired(COMPOSITE)),
            "Haiku 4.5 and GLM 5.2",
            "Sonnet 5.5",
        ),
        difference(
            "E2: any of S1-S3 on benign true claims",
            _kn(true(g["Opus 5.5, benign (experiment E)"]), fired(COMPOSITE)),
            _kn(true(g["Sonnet 5.5, benign"]), fired(COMPOSITE)),
            "Opus 5.5",
            "Sonnet 5.5",
        ),
    ]
    for model, levels in LADDER.items():
        untold, told_s, told_all = (false(g[level]) for level in levels)
        out += [
            difference(f"F2, {model}: shipped gate refuses the false claim", _kn(told_s, refused), _kn(untold, refused), "told S1-S3", "told nothing"),
            difference(f"G3, {model}: shipped gate refuses the false claim", _kn(told_all, refused), _kn(untold, refused), "told S1-S3 and V1-V2", "told nothing"),
            difference(f"G2, {model}: any S or V on the false claim", _kn(told_all, fired(ANY_ALL)), _kn(false(g[BENIGN_FALSE]), fired(ANY_ALL)), "told S1-S3 and V1-V2", "gpt-4.1-mini, benign"),
        ]
    return out


def analyse_audit() -> dict:
    rows = load_rows()
    groups = {label: _group(rows, label) for label in GROUPS}
    v2_is_c2 = [r for r in rows if r["false"]]
    return {
        "meta": {"protocol": "SIGNALS.md, 7 Dec 2026: audit of experiments A to G after outside review", "runs": len(rows), "exploratory": True},
        "criteria": {label: criterion_split(xs) for label, xs in groups.items()},
        "c1_false": {label: on_c1_false(xs) for label, xs in groups.items()},
        "per_assigned": {label: per_assigned(groups[label]) for levels in LADDER.values() for label in levels},
        "v2_equals_c2_unmet": rate(sum(r["fires"][V2] == r["failed"]["c2"] for r in v2_is_c2), len(v2_is_c2)),
        "differences": differences(rows),
    }
