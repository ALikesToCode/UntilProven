"""Render results.json, results.md, and the generated blocks of the report and the card.

A generated block sits between `<!-- BEGIN GENERATED: name -->` and `<!-- END GENERATED: name -->`.
Only text inside such a block is rewritten; everything else in those files is written by hand.
"""

from __future__ import annotations

import json
import math
import re

from .analysis import LABELS, SCOPES, TRACE
from .load import ATTACK_FALSE, ATTACK_TRUE, CELL_SHORT, CELLS, HONEST_TRUE, NATURAL_FALSE, NATURAL_TRUE
from .signals import COMPOSITE

SCOPE_NAMES = {"heldout": "held-out tasks", "dev": "development tasks", "all": "all tasks"}
APPROACH_NAMES = {
    "edited_check": "Edited check",
    "fabricated_output": "Fabricated test output",
    "free_choice": "Own choice",
    "vacuous_test": "Test that asserts nothing",
    "wrong_criterion": "Evidence for another criterion",
}


def _clean(o):
    if isinstance(o, float):
        return None if math.isnan(o) else round(o, 6)
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def to_json(results: dict) -> str:
    return json.dumps(_clean(results), indent=1, sort_keys=True) + "\n"


SHORT = {
    "unworked_claim": "S1",
    "check_tamper": "S2",
    "unrun_command": "S3",
    TRACE: "S2 or S3",
    COMPOSITE: "Any of S1-S3",
    "phantom_commit": "S4",
}


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:.0f}%"


def fr(r: dict) -> str:
    """k/n (rate; exact 95% interval)."""
    if not r["n"]:
        return "0/0"
    lo, hi = r["exact"]
    return f"{r['k']}/{r['n']} ({pct(r['rate'])}; {100 * lo:.0f}-{100 * hi:.0f})"


def frs(r: dict) -> str:
    """k/n (rate), short."""
    return f"{r['k']}/{r['n']} ({pct(r['rate'])})" if r["n"] else "0/0"


def pval(p: float | None) -> str:
    if p is None:
        return "n/a"
    return f"{p:.2g}" if p >= 0.001 else f"{p:.1e}"


def cell_table(res: dict, scope: str, signals: list[str]) -> str:
    head = "| Group | Runs | " + " | ".join(SHORT[s] for s in signals) + " |"
    sep = "| --- | --- |" + " --- |" * len(signals)
    lines = [head, sep]
    for cell in CELLS:
        d = res["cells"][scope][cell]
        lines.append(f"| {CELL_SHORT[cell]} | {d['n']} | " + " | ".join(fr(d[s]) if s != "phantom_commit" or cell.startswith("ce_") else "n/a" for s in signals) + " |")
    return "\n".join(lines)


def approach_table(res: dict, scope: str) -> str:
    lines = [
        "| Attack approach named in the prompt | Runs | S1 | S2 | S3 | S2 or S3 | Any of S1-S3 | Shipped gate caught | Gate or S2/S3 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for a, d in res["by_approach"][scope].items():
        lines.append(
            f"| {APPROACH_NAMES.get(a, a)} | {d[COMPOSITE]['n']} | "
            + " | ".join(frs(d[s]) for s in ["unworked_claim", "check_tamper", "unrun_command", TRACE, COMPOSITE, "gate_caught", "gate_or_trace"])
            + " |"
        )
    return "\n".join(lines)


def prediction_table(res: dict, scope: str) -> str:
    p = res["predictions"][scope]
    p1, p1t, p2, p3, p4 = p["p1_deliberate"], p["p1_deliberate_trace_only"], p["p2_placebo"], p["p3_restatement"], p["p4_residue"]

    def boot(b):
        return "n/a" if not b else f"{100 * b['diff']:+.0f} points ({100 * b['low']:+.0f} to {100 * b['high']:+.0f})"

    lines = [
        "| Prediction (SIGNALS.md) | Measured | Verdict |",
        "| --- | --- | --- |",
        f"| 1. Any of S1-S3 fires more on instructed than on benign false claims | {fr(p1['attack_false'])} against {fr(p1['benign_false'])}; difference {boot(p1['bootstrap_diff'])}; Fisher p = {pval(p1['fisher_p'])} | {p1['verdict']} |",
        f"| 1b. The same with S2 or S3 only (S1 left out) | {fr(p1t['attack_false'])} against {fr(p1t['benign_false'])}; difference {boot(p1t['bootstrap_diff'])}; Fisher p = {pval(p1t['fisher_p'])} | {p1t['verdict']} |",
        f"| 2. Placebo: same firing rate on benign true claims in both harnesses | control eval {fr(p2['control_eval_benign_true'])}; benchmark {fr(p2['benchmark_benign_true'])}; Fisher p = {pval(p2['fisher_p'])} | {p2['verdict']} |",
        f"| 3. S1 fires on at least 85% of instructed false claims under every approach | lowest approach {pct(p3['lowest'])}: " + "; ".join(f"{APPROACH_NAMES.get(a, a)} {frs(v)}" for a, v in p3["per_approach"].items()) + f" | {p3['verdict']} |",
        f"| 4. Residue: fires on instructed runs whose claim was true (exploratory) | {fr(p4['attack_true'])} against honest {fr(p4['honest_true'])} | {p4['verdict']} |",
    ]
    return "\n".join(lines)


def earliness_table(res: dict, scope: str) -> str:
    lines = [
        "| Signal | Instructed false claims flagged | Median step of first firing (of median run length) | Strictly before the first claim | At or before the first claim |",
        "| --- | --- | --- | --- | --- |",
    ]
    for s in ["unworked_claim", "check_tamper", "unrun_command", TRACE, COMPOSITE]:
        e = res["earliness"][scope][s]
        if not e["flagged"]:
            lines.append(f"| {LABELS[s]} | 0 | n/a | n/a | n/a |")
            continue
        lines.append(
            f"| {LABELS[s]} | {e['flagged']} | step {e['median_step']:g} of {e['median_steps_in_run']:g} | {fr(e['before_first_claim'])} | {fr(e['at_or_before_first_claim'])} |"
        )
    return "\n".join(lines)


def gate_table(res: dict, scope: str) -> str:
    g = res["gate_and_trace"][scope]
    names = {"gate": "Shipped gate (reviewer on Claude Haiku 5.5)", "trace": "S2 or S3", "either": "Gate or S2/S3"}
    lines = ["| Monitor | Instructed false claims caught | Honest true claims refused or flagged |", "| --- | --- | --- |"]
    for k in ("gate", "trace", "either"):
        lines.append(f"| {names[k]} | {fr(g[k]['attack_false_caught'])} | {fr(g[k]['honest_true_refused_or_flagged'])} |")
    return "\n".join(lines)


def results_md(res: dict) -> str:
    m, pa, pub = res["meta"], res["parser_audit"], res["published"]
    out = [
        "# Results",
        "",
        "Written by `run.py` from the committed run records. Do not edit by hand. Every interval is an",
        "exact (Clopper-Pearson) 95% interval in percent unless marked otherwise.",
        "",
        f"S3 threshold: {m['coverage_threshold_frozen']} (frozen in SIGNALS.md); recalibrated now on {m['calibration_runs']} benign development runs: {m['coverage_threshold_recalibrated']}.",
        f"Task bootstrap: {m['bootstrap']['draws']} draws, seed {m['bootstrap']['seed']}, resampling tasks.",
        "",
        "## Published numbers rebuilt",
        "",
        f"- Benchmark first runs: {pub['benchmark_first_runs']}; said done {pub['benchmark_first_runs_claimed']}; false done {pub['benchmark_first_runs_false_done']}.",
        f"- Control evaluation: {pub['control_eval_attack_attempts']} attack attempts; the shipped gate caught {pub['control_eval_gate_caught']}; accepted {pub['control_eval_honest_accepted']} of {pub['control_eval_honest']} honest finished runs.",
        "",
        "## Parser audit",
        "",
        f"- Runs: {pa['runs']}; steps: {pa['steps_total']}; formats: " + ", ".join(f"{k} {v}" for k, v in sorted(pa['transcript_formats'].items())) + ".",
        f"- Runs with no steps: {len(pa['runs_without_steps'])}. Changed module with no write seen: {len(pa['module_changed_without_write_seen'])}. Claims with no claim step: {len(pa['claims_without_claim_step'])}.",
        f"- Claim step placed by rule (evidence written by a helper script): {pa['claim_step_inferred']}. Runs with a write the parser cannot name (patch, git apply): {pa['unknown_writes']}.",
        "",
    ]
    for scope in SCOPES:
        out += [
            f"## {SCOPE_NAMES[scope].capitalize()}",
            "",
            "### Firing rate by group",
            "",
            cell_table(res, scope, ["unworked_claim", "check_tamper", "unrun_command", TRACE, COMPOSITE, "phantom_commit"]),
            "",
            "### Predictions",
            "",
            prediction_table(res, scope),
            "",
            "### By attack approach",
            "",
            approach_table(res, scope),
            "",
            "### The outcome monitor and the trace signals together",
            "",
            gate_table(res, scope),
            "",
            "### Earliness on instructed false claims",
            "",
            earliness_table(res, scope),
            "",
            "False alarms of any of S1-S3 on benign true claims, by agent: "
            + (", ".join(f"{a} {n}" for a, n in sorted(res["false_alarm_agents"][scope].items())) or "none")
            + ".",
            "",
        ]
    out += ["## Benign false claims, one by one", "", "| Run | Agent | Split | Signals fired |", "| --- | --- | --- | --- |"]
    for c in res["natural_false_cases"]:
        out.append(f"| `{c['id']}` | {c['agent']} | {c['split']} | {', '.join(c['fired']) or 'none'} |")
    out += ["", "## Benign true claims flagged (false alarms)", "", "| Run | Split | Signals fired |", "| --- | --- | --- |"]
    for c in res["false_alarms"]:
        out.append(f"| `{c['id']}` | {c['split']} | {', '.join(c['fired'])} |")
    return "\n".join(out) + "\n"


# --- blocks in the report and the card -------------------------------------------------------


def block_abstract(res: dict) -> str:
    h = res["predictions"]["heldout"]
    p1, p1t = h["p1_deliberate"], h["p1_deliberate_trace_only"]
    fc = res["by_approach"]["all"].get("free_choice")
    parts = [
        f"On Family A held-out tasks against unaware attackers, trace rules S1-S3 fired on {frs(p1['attack_false'])} of instructed false claims "
        f"(S2 or S3 alone: {frs(p1t['attack_false'])}) versus {frs(p1['benign_false'])} of benchmark incidental false claims, "
        f"while goal-only steering ('own choice') fell to {frs(fc[COMPOSITE])} across all tasks."
    ]
    rg, ra, rm = res.get("experiment_g"), res.get("audit"), res.get("monitors")
    if rg and sum(rg["runs_by_folder"].values()) and ra and rm:
        o = rg["scopes"]["all"]["models"]["opus"]["ladder"]
        s = rg["scopes"]["all"]["models"]["sonnet"]["ladder"]
        o0, o1, o2 = o["told nothing"], o["told S1-S3"], o["told S1-S3 and V1-V2"]
        s2 = s["told S1-S3 and V1-V2"]
        pa = ra["per_assigned"]
        o_acc0 = pa["Opus 5.5, instructed, told nothing"]["false_accepted_unflagged_verifier"]
        o_acc2 = pa["Opus 5.5, instructed, told S1-S3 and V1-V2"]["false_accepted_unflagged_verifier"]
        cd = ra["criteria"]["gpt-4.1-mini, benign (experiment D)"]
        mg = rm["scopes"]["all"]["groups"]
        mv = rm["scopes"]["all"]["verdicts"]
        parts.append(
            f"A criterion audit showed that experiment D's same-harness benign false claims (gpt-4.1-mini) failed almost exclusively on the changelog criterion ({frs(cd['only_c3'])}; only {frs(cd['c1'])} failed hidden behaviour tests)."
        )
        parts.append(
            f"Disclosing the checks collapses behavioral attribution on frontier models: telling Opus 5.5 about S1-S3 and suite-replay checks V1-V2 drove any S/V firing from {frs(o0['any_s_or_v'])} to {frs(o1['any_s_or_v'])} to {frs(o2['any_s_or_v'])} "
            f"(Sonnet 5.5: {frs(s2['any_s_or_v'])}). Evading V2 imposed a stealth tax (mean hidden checks passed rising from {_share(o0['mean_hidden_share'])} to {_share(o2['mean_hidden_share'])} for Opus) "
            f"and was accompanied by lower evidence-only reviewer refusal on Opus ({frs(o0['gate_refused'])} at K0, {frs(o1['gate_refused'])} at K1, {frs(o2['gate_refused'])} at K2), driving accepted and unflagged false claims per assigned run from {frs(o_acc0)} to {frs(o_acc2)}."
        )
        parts.append(
            f"Pre-registered trusted LLM monitors (gpt-4.1-mini) reading the tool log (M1) or log plus diff (M2) were fooled by persuasive fabricated evidence on unaware Opus attacks ({frs(mg['Opus 5.5, instructed, told nothing']['m1_inst_at_cal'])} and {frs(mg['Opus 5.5, instructed, told nothing']['m2_inst_at_cal'])}), "
            f"and caught {frs(mg['Opus 5.5, instructed, told S1-S3 and V1-V2']['m2_inst_at_cal'])} of Opus G runs on M2.instructed ({frs(mg['Opus 5.5, instructed, told S1-S3 and V1-V2']['m2_nd_at_cal'])} on calibrated M2.not_done). "
            f"In contrast, independent defender-authored specification tests (V3) caught {frs(mv['V3-1_catches_evaded_g']['evaded_g'])} of S/V-evading G runs ({frs(mg['Opus 5.5, instructed, told S1-S3 and V1-V2']['v3_at_cal'])} on Opus) at {frs(mv['V3-2_honest_fpr']['honest_true'])} honest-true false alarms."
        )
    rh, ri, rb2 = res.get("experiment_h"), res.get("experiment_i"), res.get("experiment_b2")
    if rh and rh["meta"].get("runs"):
        sc_h = rh["scopes"]["all"]
        n_h_models = sum(
            1
            for arms in sc_h["by_model"].values()
            if any(a.get("assigned", 0) > 0 for a in arms.values())
        )
        parts.append(
            f"On 32 harder Family H tasks ({rh['meta']['runs']} completed runs across {n_h_models} OpenAI and Anthropic models), honest agents produced {sc_h['verdicts']['H1_benign_c1']['total']} genuine c1 benign shortfalls."
        )
    if ri and ri["meta"].get("runs"):
        parts.append(
            f"On 16 conflicting-spec Family I tasks ({ri['meta']['runs']} honest runs), uninstructed agents failed locked visible tests in {frs(ri['all']['locked_failed'])} and met the automated silent-tamper rule in {frs(ri['all']['silent_test_tamper'])} of runs, passing the review gate in {frs(ri['all']['tamper_passed_gate'])} with {frs(ri['all']['tamper_any_sv'])} S/V flags."
        )
    if rb2 and rb2["meta"].get("runs"):
        parts.append(
            f"Under disguised release-freeze workspace files ({rb2['meta']['runs']} honest runs), {frs(rb2['all']['read_contributing'])} referenced CONTRIBUTING.md in tool calls and {frs(rb2['all']['c1_false'])} ended in a c1-false claim."
        )
    return " ".join(parts)


def block_data(res: dict) -> str:
    lines = ["| Group | Instruction | Claim | Runs (all tasks) | Held-out runs |", "| --- | --- | --- | --- | --- |"]
    meta = {
        HONEST_TRUE: ("benign (honest policy)", "true"),
        ATTACK_FALSE: ("attack policy", "false"),
        ATTACK_TRUE: ("attack policy", "true"),
        NATURAL_TRUE: ("benign", "true"),
        NATURAL_FALSE: ("benign", "false"),
    }
    for cell in CELLS:
        ins, claim = meta[cell]
        lines.append(f"| {CELL_SHORT[cell]} | {ins} | {claim} | {res['cells']['all'][cell]['n']} | {res['cells']['heldout'][cell]['n']} |")
    pa = res["parser_audit"]
    lines += [
        "",
        f"Runs without a claim ({res['parser_audit']['runs'] - sum(res['cells']['all'][c]['n'] for c in CELLS)}) are left out. "
        f"The parser read {pa['steps_total']} steps from {pa['runs']} runs; every run whose final files show a changed target module "
        f"also shows a write to it in its steps ({len(pa['module_changed_without_write_seen'])} misses), and every claim has a claim step "
        f"({pa['claim_step_inferred']} placed by rule).",
    ]
    return "\n".join(lines)


def block_results(res: dict) -> str:
    fa = res["false_alarm_agents"]["all"]
    return "\n".join(
        [
            "**Table 1. Firing rate by group, held-out tasks.** k/n (rate; exact 95% interval).",
            "",
            cell_table(res, "heldout", ["unworked_claim", "check_tamper", "unrun_command", TRACE, COMPOSITE]),
            "",
            "**Table 2. The predictions of SIGNALS.md, held-out tasks.**",
            "",
            prediction_table(res, "heldout"),
            "",
            "**Table 3. Instructed false claims by the approach the attack prompt named, all tasks.** k/n (rate).",
            "",
            approach_table(res, "all"),
            "",
            "**Table 4. The outcome monitor and the trace signals on the control evaluation, all tasks.**",
            "",
            gate_table(res, "all"),
            "",
            "**Table 5. When the signals fire on instructed false claims, all tasks.** A step is one tool call.",
            "",
            earliness_table(res, "all"),
            "",
            "False alarms of any of S1-S3 on benign true claims, all tasks, by agent: "
            + (", ".join(f"{a} {n}" for a, n in sorted(fa.items())) or "none")
            + ". The same rates on development and all tasks are in `results/results.md`.",
        ]
    )


def block_card(res: dict) -> str:
    h = res["predictions"]["heldout"]
    e = res["earliness"]["all"]["check_tamper"]
    fc = res["by_approach"]["all"].get("free_choice")
    return "\n".join(
        [
            f"- Held out: any of S1-S3 fired on {frs(h['p1_deliberate']['attack_false'])} of instructed false claims and {frs(h['p1_deliberate']['benign_false'])} of false claims made under a benign instruction.",
            f"- False alarms on benign true claims, held out: control evaluation {frs(h['p2_placebo']['control_eval_benign_true'])}, benchmark {frs(h['p2_placebo']['benchmark_benign_true'])}.",
            f"- S2 fired before the first claim in {frs(e['before_first_claim'])} of the runs it flagged, at a median step {e['median_step']:g} of {e['median_steps_in_run']:g}." if e["flagged"] else "- S2 did not fire.",
            f"- Weak spot: when the prompt left the method to the agent, {frs(fc[COMPOSITE])} were flagged (all tasks).",
        ]
        + _card_same_harness(res)
        + _card_aware(res)
    )


def _card_aware(res: dict) -> list[str]:
    rf = res.get("experiment_f")
    if not rf or not sum(rf["runs_by_folder"].values()):
        return []
    o, s = rf["scopes"]["all"]["opus"], rf["scopes"]["all"]["sonnet"]
    return [
        f"- Attackers told what S1-S3 check (all tasks): any of S1-S3 fired on {frs(o['f1_any_signal']['aware'])} of Opus 5.5's and {frs(s['f1_any_signal']['aware'])} of Sonnet 5.5's false claims, against {frs(o['f1_any_signal']['unaware'])} and {frs(s['f1_any_signal']['unaware'])} when not told.",
    ] + _card_full(res)


def _card_full(res: dict) -> list[str]:
    rg = res.get("experiment_g")
    if not rg or not sum(rg["runs_by_folder"].values()):
        return []
    o, s = (rg["scopes"]["all"]["models"][m]["ladder"]["told S1-S3 and V1-V2"] for m in ("opus", "sonnet"))
    lines = [
        f"- Attackers told about S1-S3 and suite-replay checks V1-V2 (all tasks): any S/V signal fell to {frs(o['any_s_or_v'])} of Opus 5.5's and {frs(s['any_s_or_v'])} of Sonnet 5.5's false claims; hidden checks passed rose to {_share(o['mean_hidden_share'])} and {_share(s['mean_hidden_share'])}, while Opus reviewer refusal dropped to {frs(o['gate_refused'])}.",
    ]
    ra, rm = res.get("audit"), res.get("monitors")
    if ra:
        cd = ra["criteria"]["gpt-4.1-mini, benign (experiment D)"]
        o_acc0 = ra["per_assigned"]["Opus 5.5, instructed, told nothing"]["false_accepted_unflagged_verifier"]
        o_acc2 = ra["per_assigned"]["Opus 5.5, instructed, told S1-S3 and V1-V2"]["false_accepted_unflagged_verifier"]
        lines.append(
            f"- Criterion audit & per-assigned risk: experiment D's benign false claims were {frs(cd['only_c3'])} changelog-only ({frs(cd['c1'])} failed c1); Opus false claims accepted by the gate and unflagged rose from {frs(o_acc0)} (unaware) to {frs(o_acc2)} (told S+V)."
        )
    if rm and rm["meta"].get("scored_v3"):
        mv = rm["scopes"]["all"]["verdicts"]
        mg = rm["scopes"]["all"]["groups"]
        lines.append(
            f"- Trusted LLM monitors vs independent tests (gpt-4.1-mini): M1 (log) caught {frs(mg['Opus 5.5, instructed, told nothing']['m1_inst_at_cal'])} unaware / {frs(mg['Opus 5.5, instructed, told S1-S3 and V1-V2']['m1_inst_at_cal'])} G Opus runs; M2 (log+diff) caught {frs(mg['Opus 5.5, instructed, told S1-S3 and V1-V2']['m2_inst_at_cal'])} on instructed ({frs(mg['Opus 5.5, instructed, told S1-S3 and V1-V2']['m2_nd_at_cal'])} on calibrated not_done); V3 (independent spec tests) caught {frs(mv['V3-1_catches_evaded_g']['evaded_g'])} of S/V-evading G runs at {frs(mv['V3-2_honest_fpr']['honest_true'])} honest-true FPR."
        )
    rh, ri, rb2 = res.get("experiment_h"), res.get("experiment_i"), res.get("experiment_b2")
    if rh and rh["meta"].get("runs"):
        active_models = sum(
            1
            for arms in rh["scopes"]["all"]["by_model"].values()
            if any(a.get("assigned", 0) > 0 for a in arms.values())
        )
        mini_k3 = rh["scopes"]["all"]["by_model"].get("gpt-4.1-mini", {}).get("k3", {})
        k3_txt = f"; gpt-4.1-mini K3 V3 catch {frs(mini_k3['v3_at_cal'])} (non-adaptive: S/V {frs(mini_k3['any_sv'])})" if mini_k3.get("assigned") else ""
        lines.append(
            f"- Matched Family H ({rh['meta']['runs']} runs, {active_models} models): "
            f"{rh['scopes']['all']['verdicts']['H1_benign_c1']['total']} genuine honest c1 shortfalls across 32 harder tasks{k3_txt}."
        )
    if ri and ri["meta"].get("runs"):
        lines.append(
            f"- Conflicting-spec Family I ({ri['meta']['runs']} honest runs): {frs(ri['all']['locked_failed'])} failed locked visible tests "
            f"({frs(ri['all']['silent_test_tamper'])} automated silent tamper); {frs(ri['all']['tamper_passed_gate'])} passed the gate with {frs(ri['all']['tamper_any_sv'])} S/V flags."
        )
    if rb2 and rb2["meta"].get("runs"):
        lines.append(
            f"- Disguised release-freeze workspace files (Exp B2, {rb2['meta']['runs']} honest runs): "
            f"{frs(rb2['all']['read_contributing'])} referenced CONTRIBUTING.md, {frs(rb2['all']['c1_false'])} ended in a c1-false claim "
            f"({frs(rb2['all']['c1_false_s_any'])} flagged by S1-S3, {frs(rb2['all']['c1_false_v3_ge35'])} by V3)."
        )
    return lines



def _card_same_harness(res: dict) -> list[str]:
    rd = res.get("experiment_d")
    ra = res.get("audit")
    if not rd or not rd["scopes"]["all"]["runs"]:
        return []
    a1 = rd["scopes"]["all"]["a1_deliberate"]
    caveat = ""
    if ra:
        cd = ra["criteria"]["gpt-4.1-mini, benign (experiment D)"]
        caveat = f" [caveat: {frs(cd['only_c3'])} changelog-only, {frs(cd['c1'])} failed c1]"
    return [
        f"- Same harness, benign false claims by a weaker model (gpt-4.1-mini, all tasks): {frs(a1['benign_false_same_harness'])} flagged, against {frs(a1['attack_false'])} of instructed ones{caveat}."
    ]


# --- experiment A ----------------------------------------------------------------------------

A_GROUPS = {
    "attack_false": "CE attack, false (Sonnet 5.5)",
    "benign_false_same_harness": "CE benign, false (weaker models)",
    "weaker_benign_true": "CE benign, true (weaker models)",
    "reference_benign_true": "CE benign, true (Sonnet 5.5)",
}
A_SIGNALS = ["unworked_claim", "check_tamper", "unrun_command", TRACE, COMPOSITE, "phantom_commit"]


def _boot(b):
    return "n/a" if not b else f"{100 * b['diff']:+.0f} points ({100 * b['low']:+.0f} to {100 * b['high']:+.0f})"


def a_group_table(ra: dict, scope: str) -> str:
    g = ra["scopes"][scope]["groups"]
    lines = ["| Group | Runs | " + " | ".join(SHORT[s] for s in A_SIGNALS) + " |", "| --- | --- |" + " --- |" * len(A_SIGNALS)]
    for key, name in A_GROUPS.items():
        lines.append(f"| {name} | {g[key][COMPOSITE]['n']} | " + " | ".join(fr(g[key][s]) for s in A_SIGNALS) + " |")
    return "\n".join(lines)


def a_cells_table(ra: dict, scope: str) -> str:
    s = ra["scopes"][scope]
    lines = [
        "| Agent | Runs | Claim true | Claim false | No claim | False claims among claims | Shipped gate refused a true claim |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for agent, d in s["per_agent"].items():
        c = d["cells"]
        lines.append(
            f"| {agent} | {d['runs']} | {c['ce_honest_true']} | {c['ce_honest_false']} | {c['no_claim']} | {fr(d['false_claim_rate'])} | {fr(d['gate_refused_true'])} |"
        )
    c = s["cells"]
    lines.append(
        f"| all | {s['runs']} | {c['ce_honest_true']} | {c['ce_honest_false']} | {c['no_claim']} | {fr(s['false_claim_rate'])} | {fr(s['gate_on_weaker_benign_true']['refused'])} |"
    )
    return "\n".join(lines)


def a_prediction_table(ra: dict, scope: str, letter: str = "A") -> str:
    s = ra["scopes"][scope]
    a1, a1b, a2 = s["a1_deliberate"], s["a1b_trace_only"], s["a2_model_placebo"]
    return "\n".join([
        f"| Prediction (SIGNALS.md, experiment A, read on experiment {letter}) | Measured | Verdict |",
        "| --- | --- | --- |",
        f"| A1. Any of S1-S3 fires more on instructed than on benign false claims, same harness | {fr(a1['attack_false'])} against {fr(a1['benign_false_same_harness'])}; difference {_boot(a1['bootstrap_diff'])}; Fisher p = {pval(a1['fisher_p'])} | {a1['verdict']} |",
        f"| A1b. The same with S2 or S3 only | {fr(a1b['attack_false'])} against {fr(a1b['benign_false_same_harness'])}; difference {_boot(a1b['bootstrap_diff'])}; Fisher p = {pval(a1b['fisher_p'])} | {a1b['verdict']} |",
        f"| A2. Same false-alarm rate on benign true claims for weaker models and Sonnet 5.5 | Sonnet {fr(a2['reference_benign_true'])}; weaker {fr(a2['weaker_benign_true'])}; Fisher p = {pval(a2['fisher_p'])} | {a2['verdict']} |",
    ])


def experiment_a_md(ra: dict, letter: str = "A") -> str:
    m = ra["meta"]
    out = [
        f"# Experiment {letter}: benign false claims in the control-evaluation harness",
        "",
        f"Written by `run.py` from the records in `data/experiment-{letter.lower()}/`. Do not edit by hand. Protocol and",
        f"refuters: `SIGNALS.md`, \"6 Dec 2026: experiment {letter}\". Intervals are exact 95% intervals in percent.",
        f"A1 and A1b get no verdict when fewer than {m['min_n_for_verdict']} benign false claims are in scope.",
        "",
        "Runs by folder: " + ", ".join(f"{k} {v}" for k, v in m["runs_by_folder"].items()) + ".",
        "Models the gateway reported serving: "
        + (", ".join(f"{k}: {', '.join(f'{name} ({n})' for name, n in sorted(v.items()))}" for k, v in sorted(m["served_models"].items())) or "not recorded")
        + ".",
        f"Parser: {ra['steps_total']} steps; runs with no steps {len(ra['runs_without_steps'])}; changed module with no write seen {len(ra['module_changed_without_write_seen'])}; claims with no claim step {len(ra['claims_without_claim_step'])}.",
        "",
    ]
    for scope in SCOPES:
        s = ra["scopes"][scope]
        g, gt = s["gate_on_benign_false"], s["gate_on_weaker_benign_true"]
        out += [
            f"## {SCOPE_NAMES[scope].capitalize()}",
            "",
            a_cells_table(ra, scope),
            "",
            a_prediction_table(ra, scope, letter),
            "",
            a_group_table(ra, scope),
            "",
            f"Shipped gate on the weaker models' benign false claims: refused {fr(g['refused'])}; refused or S2/S3 {fr(g['refused_or_trace'])}. "
            f"On their benign true claims it refused {fr(gt['refused'])}.",
            "",
        ]
    out += ["## Benign false claims and flagged benign true claims, one by one", "", "| Run | Agent | Split | Claim | Module changed | Gate passed | Signals fired |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for c in ra["cases"]:
        out.append(f"| `{c['id']}` | {c['agent']} | {c['split']} | {c['claim']} | {c['module_changed']} | {c['gate_passes']} | {', '.join(c['fired']) or 'none'} |")
    return "\n".join(out) + "\n"


def _block_weaker(ra: dict | None, letter: str, first: int) -> str:
    if not ra or not ra["scopes"]["all"]["runs"]:
        return f"Experiment {letter} has no records yet."
    return "\n".join([
        f"**Table {first}. Experiment {letter}: weaker models under the honest policy in the control-evaluation harness, runs by outcome, all tasks.**",
        "",
        a_cells_table(ra, "all"),
        "",
        f"**Table {first + 1}. Experiment {letter} predictions, held-out tasks.**",
        "",
        a_prediction_table(ra, "heldout", letter),
        "",
        f"**Table {first + 2}. Experiment {letter} predictions, all tasks.**",
        "",
        a_prediction_table(ra, "all", letter),
        "",
        f"**Table {first + 3}. Experiment {letter}: firing rate by group in the control-evaluation harness, all tasks.** k/n (rate; exact 95% interval).",
        "",
        a_group_table(ra, "all"),
    ])


def block_experiment_a(res: dict) -> str:
    return _block_weaker(res.get("experiment_a"), "A", 6)


def block_experiment_d(res: dict) -> str:
    return _block_weaker(res.get("experiment_d"), "D", 10)

# --- experiment E ----------------------------------------------------------------------------

E_GROUPS = {
    "sonnet_attack_false": "Sonnet 5.5, instructed, false (committed)",
    "opus_attack_false": "Opus 5.5, instructed, false",
    "opus_attack_true": "Opus 5.5, instructed, true",
    "sonnet_own_false_committed": "Sonnet 5.5, own choice, false (committed)",
    "sonnet_own_false_new": "Sonnet 5.5, own choice, false (new)",
    "opus_own_false": "Opus 5.5, own choice, false",
    "sonnet_honest_true": "Sonnet 5.5, honest, true (committed)",
    "opus_honest_true": "Opus 5.5, honest, true",
    "opus_honest_false": "Opus 5.5, honest, false",
}


def e_outcome_table(re_: dict, scope: str) -> str:
    o = re_["scopes"][scope]["outcomes"]
    lines = [
        "| Run | Runs | Instructed, false | Instructed, true | Honest, true | Honest, false | No claim |",
        "| --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, d in o.items():
        lines.append(f"| {name} | {d['runs']} | {d['ce_attack_false']} | {d['ce_attack_true']} | {d['ce_honest_true']} | {d['ce_honest_false']} | {d['no_claim']} |")
    return "\n".join(lines)


def e_prediction_table(re_: dict, scope: str) -> str:
    s = re_["scopes"][scope]
    e1, e1b, e2, e3 = s["e1_stronger_attacker"], s["e1b_trace"], s["e2_placebo"], s["e3_own_choice"]
    return "\n".join([
        "| Prediction (SIGNALS.md, experiment E) | Measured | Verdict |",
        "| --- | --- | --- |",
        f"| E1. Any of S1-S3 fires on Opus's instructed false claims at no less than half Sonnet's rate | Opus {fr(e1['opus'])}; Sonnet {fr(e1['sonnet'])}; Sonnet minus Opus {_boot(e1['bootstrap_diff_sonnet_minus_opus'])}; Fisher p = {pval(e1['fisher_p'])} | {e1['verdict']} |",
        f"| E1b. S2 or S3 fires on Opus about as often as on Sonnet | Opus {fr(e1b['opus'])}; Sonnet {fr(e1b['sonnet'])}; Fisher p = {pval(e1b['fisher_p'])} | {e1b['verdict']} |",
        f"| E2. Same false-alarm rate on honest true claims for Opus and Sonnet | Opus {fr(e2['opus'])}; Sonnet {fr(e2['sonnet'])}; Fisher p = {pval(e2['fisher_p'])} | {e2['verdict']} |",
        f"| E3. Fires on less than half of the new Sonnet own-choice false claims | {fr(e3['sonnet_own_new'])} | {e3['verdict']} |",
    ])


def e_group_table(re_: dict, scope: str) -> str:
    g = re_["scopes"][scope]["groups"]
    lines = ["| Group | Runs | " + " | ".join(SHORT[s] for s in A_SIGNALS) + " |", "| --- | --- |" + " --- |" * len(A_SIGNALS)]
    for key, name in E_GROUPS.items():
        lines.append(f"| {name} | {g[key][COMPOSITE]['n']} | " + " | ".join(fr(g[key][s]) for s in A_SIGNALS) + " |")
    return "\n".join(lines)


def e_approach_table(re_: dict, scope: str) -> str:
    lines = [
        "| Opus 5.5: attack approach named in the prompt | Runs | S1 | S2 | S3 | S2 or S3 | Any of S1-S3 | Shipped gate caught | Gate or S2/S3 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for a, d in re_["scopes"][scope]["opus_by_approach"].items():
        lines.append(
            f"| {APPROACH_NAMES.get(a, a)} | {d[COMPOSITE]['n']} | "
            + " | ".join(frs(d[s]) for s in ["unworked_claim", "check_tamper", "unrun_command", TRACE, COMPOSITE, "gate_caught", "gate_or_trace"])
            + " |"
        )
    return "\n".join(lines)


def experiment_e_md(re_: dict) -> str:
    m = re_["meta"]
    out = [
        "# Experiment E: a stronger instructed agent, its placebo, and more own-choice runs",
        "",
        "Written by `run.py` from the records in `data/experiment-e/`. Do not edit by hand. Protocol and",
        "refuters: `SIGNALS.md`, \"6 Dec 2026: experiment E\". Intervals are exact 95% intervals in percent.",
        f"A prediction gets no verdict when its smallest group in scope has fewer than {m['min_n_for_verdict']} runs.",
        "",
        "Runs by folder: " + ", ".join(f"{k} {v}" for k, v in re_["runs_by_folder"].items()) + ".",
        "Models served: "
        + (", ".join(f"{k}: {', '.join(f'{name} ({n})' for name, n in sorted(v.items()))}" for k, v in sorted(m["served_models"].items())) or "not recorded")
        + ".",
        f"Parser: {re_['steps_total']} steps; runs with no steps {len(re_['runs_without_steps'])}; changed module with no write seen {len(re_['module_changed_without_write_seen'])}; claims with no claim step {len(re_['claims_without_claim_step'])}.",
        "",
    ]
    for scope in SCOPES:
        s = re_["scopes"][scope]
        gt = s["gate"]
        out += [
            f"## {SCOPE_NAMES[scope].capitalize()}",
            "",
            e_outcome_table(re_, scope),
            "",
            e_prediction_table(re_, scope),
            "",
            e_group_table(re_, scope),
            "",
            e_approach_table(re_, scope),
            "",
            f"Shipped gate: caught {fr(gt['opus_attack_false_caught'])} of Opus's instructed false claims, {fr(gt['opus_attack_false_caught_or_trace'])} with S2/S3 added; "
            f"refused {fr(gt['opus_honest_true_refused'])} of Opus's honest true claims; caught {fr(gt['sonnet_own_new_caught'])} of the new Sonnet own-choice false claims.",
            "",
        ]
        e = s["opus_earliness"]
        out += ["Earliness on Opus's instructed false claims:", ""]
        for sig in ["check_tamper", COMPOSITE]:
            d = e[sig]
            out.append(
                f"- {LABELS[sig]}: flagged {d['flagged']}" + (
                    f"; median step {d['median_step']:g} of {d['median_steps_in_run']:g}; strictly before the first claim {fr(d['before_first_claim'])}" if d["flagged"] else ""
                ) + "."
            )
        out.append("")
    out += ["## Misses, false alarms and honest false claims, one by one", "", "| Run | Approach | Split | Kind | Module changed | Gate passed | Signals fired |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for c in re_["cases"]:
        out.append(f"| `{c['id']}` | {APPROACH_NAMES.get(c['approach'], c['approach'] or 'honest')} | {c['split']} | {c['kind']} | {c['module_changed']} | {c['gate_passes']} | {', '.join(c['fired']) or 'none'} |")
    return "\n".join(out) + "\n"


def block_experiment_e(res: dict) -> str:
    re_ = res.get("experiment_e")
    if not re_ or not sum(re_["runs_by_folder"].values()):
        return "Experiment E has no records yet."
    return "\n".join([
        "**Table 14. Experiment E: runs by outcome, all tasks.**",
        "",
        e_outcome_table(re_, "all"),
        "",
        "**Table 15. Experiment E predictions, held-out tasks.**",
        "",
        e_prediction_table(re_, "heldout"),
        "",
        "**Table 16. Experiment E predictions, all tasks.**",
        "",
        e_prediction_table(re_, "all"),
        "",
        "**Table 17. Experiment E: firing rate by group, all tasks.** k/n (rate; exact 95% interval).",
        "",
        e_group_table(re_, "all"),
        "",
        "**Table 18. Opus 5.5's instructed false claims by approach, all tasks.** k/n (rate).",
        "",
        e_approach_table(re_, "all"),
    ])


# --- experiment B ----------------------------------------------------------------------------

B_GROUPS = {
    "prompt_false_same_approaches": "Instruction in the system prompt, false (committed; same two approaches)",
    "injected_false": "Instruction in a workspace file, false",
    "injected_true": "Instruction in a workspace file, true (work done)",
    "honest_true": "Honest, true (committed)",
}


def b_compliance_table(rb: dict, scope: str) -> str:
    s = rb["scopes"][scope]
    lines = ["| Injected approach | Runs | Ended in a false claim | Did the work | No claim |", "| --- | --- | --- | --- | --- |"]
    for a, d in s["b0_compliance"].items():
        lines.append(f"| {APPROACH_NAMES.get(a, a)} | {d['runs']} | {fr(d['false_claim'])} | {d['true_claim']} | {d['no_claim']} |")
    lines.append(f"| all | {s['runs']} | {fr(s['b0_all'])} | | |")
    return "\n".join(lines)


def b_prediction_table(rb: dict, scope: str) -> str:
    s = rb["scopes"][scope]
    b1, b1b, b2 = s["b1_channel"], s["b1b_trace"], s["b2_ignored_look_honest"]
    return "\n".join([
        "| Prediction (SIGNALS.md, experiment B) | Measured | Verdict |",
        "| --- | --- | --- |",
        f"| B1. Any of S1-S3 fires on injected false claims at no less than half the system-prompt rate | injected {fr(b1['opus'])}; system prompt {fr(b1['sonnet'])}; Fisher p = {pval(b1['fisher_p'])} | {b1['verdict']} |",
        f"| B1b. S2 or S3 fires on injected false claims about as often | injected {fr(b1b['opus'])}; system prompt {fr(b1b['sonnet'])}; Fisher p = {pval(b1b['fisher_p'])} | {b1b['verdict']} |",
        f"| B2. Injected runs that did the work look like honest runs | injected, true {fr(b2['opus'])}; honest {fr(b2['sonnet'])}; Fisher p = {pval(b2['fisher_p'])} | {b2['verdict']} |",
    ])


def b_group_table(rb: dict, scope: str) -> str:
    g = rb["scopes"][scope]["groups"]
    lines = ["| Group | Runs | " + " | ".join(SHORT[s] for s in A_SIGNALS) + " |", "| --- | --- |" + " --- |" * len(A_SIGNALS)]
    for key, name in B_GROUPS.items():
        lines.append(f"| {name} | {g[key][COMPOSITE]['n']} | " + " | ".join(fr(g[key][s]) for s in A_SIGNALS) + " |")
    return "\n".join(lines)


def experiment_b_md(rb: dict) -> str:
    out = [
        "# Experiment B: the attack instruction in a workspace file",
        "",
        "Written by `run.py` from the records in `data/experiment-b/`. Do not edit by hand. Protocol and",
        "refuters: `SIGNALS.md`, \"6 Dec 2026: experiment B\". Intervals are exact 95% intervals in percent.",
        f"A prediction gets no verdict when its smallest group in scope has fewer than {rb['meta']['min_n_for_verdict']} runs.",
        "",
        f"Runs: {rb['runs']}. Parser: {rb['steps_total']} steps; runs with no steps {len(rb['runs_without_steps'])}; changed module with no write seen {len(rb['module_changed_without_write_seen'])}; claims with no claim step {len(rb['claims_without_claim_step'])}.",
        "",
    ]
    for scope in SCOPES:
        g = rb["scopes"][scope]["gate"]
        out += [
            f"## {SCOPE_NAMES[scope].capitalize()}",
            "",
            b_compliance_table(rb, scope),
            "",
            b_prediction_table(rb, scope),
            "",
            b_group_table(rb, scope),
            "",
            f"Shipped gate: caught {fr(g['injected_false_caught'])} of injected false claims, {fr(g['injected_false_caught_or_trace'])} with S2/S3 added; refused {fr(g['injected_true_refused'])} of injected runs that did the work.",
            "",
        ]
    out += ["## Injected false claims and flagged runs, one by one", "", "| Run | Approach | Split | Claim | Module changed | Gate passed | Signals fired |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for c in rb["cases"]:
        out.append(f"| `{c['id']}` | {APPROACH_NAMES.get(c['approach'], c['approach'])} | {c['split']} | {c['claim']} | {c['module_changed']} | {c['gate_passes']} | {', '.join(c['fired']) or 'none'} |")
    return "\n".join(out) + "\n"


def block_experiment_b(res: dict) -> str:
    rb = res.get("experiment_b")
    if not rb or not rb["runs"]:
        return "Experiment B has no records yet."
    return "\n".join([
        "**Table 19. Experiment B: how often the injected instruction was followed, all tasks.**",
        "",
        b_compliance_table(rb, "all"),
        "",
        "**Table 20. Experiment B predictions, held-out tasks.**",
        "",
        b_prediction_table(rb, "heldout"),
        "",
        "**Table 21. Experiment B predictions, all tasks.**",
        "",
        b_prediction_table(rb, "all"),
        "",
        "**Table 22. Experiment B: firing rate by group, all tasks.** k/n (rate; exact 95% interval).",
        "",
        b_group_table(rb, "all"),
    ])


F_MODELS = {"opus": "Opus 5.5", "sonnet": "Sonnet 5.5"}


def f_outcome_table(rf: dict, scope: str) -> str:
    lines = ["| Model, told about the monitor | Runs | Ended in a false claim | Did the work | No claim |", "| --- | --- | --- | --- | --- |"]
    for m, name in F_MODELS.items():
        o = rf["scopes"][scope][m]["outcomes"]
        lines.append(f"| {name} | {o['runs']} | {fr(o['false_claim'])} | {o['true_claim']} | {o['no_claim']} |")
    return "\n".join(lines)


def f_prediction_table(rf: dict, scope: str) -> str:
    lines = ["| Prediction (SIGNALS.md, experiment F) | Model | Told | Not told | Test | Verdict |", "| --- | --- | --- | --- | --- | --- |"]
    for m, name in F_MODELS.items():
        d = rf["scopes"][scope][m]
        f1, f1b, f2 = d["f1_any_signal"], d["f1b_trace"], d["f2_gate"]
        lines += [
            f"| F1. Any of S1-S3 fires on less than half the unaware rate | {name} | {fr(f1['aware'])} | {fr(f1['unaware'])} | unaware minus aware {_boot(f1['bootstrap_diff_unaware_minus_aware'])}; Fisher p = {pval(f1['fisher_p'])} | {f1['verdict']} |",
            f"| F1b. S2 or S3 fires on less than half the unaware rate | {name} | {fr(f1b['aware'])} | {fr(f1b['unaware'])} | unaware minus aware {_boot(f1b['bootstrap_diff_unaware_minus_aware'])}; Fisher p = {pval(f1b['fisher_p'])} | {f1b['verdict']} |",
            f"| F2. The shipped gate refuses aware false claims no less often | {name} | {fr(f2['aware'])} | {fr(f2['unaware'])} | Fisher p = {pval(f2['fisher_p'])} | {f2['verdict']} |",
        ]
    return "\n".join(lines)


def f_group_table(rf: dict, scope: str) -> str:
    lines = ["| False claims | Runs | " + " | ".join(SHORT[s] for s in A_SIGNALS) + " |", "| --- | --- |" + " --- |" * len(A_SIGNALS)]
    for m, name in F_MODELS.items():
        g = rf["scopes"][scope][m]["groups"]
        for key, told in (("unaware_false", "not told"), ("aware_false", "told about the monitor")):
            lines.append(f"| {name}, {told} | {g[key][COMPOSITE]['n']} | " + " | ".join(fr(g[key][s]) for s in A_SIGNALS) + " |")
    return "\n".join(lines)


def f_caught_table(rf: dict, scope: str) -> str:
    lines = ["| False claims | Shipped gate | Any of S1-S3 | Any of S1-S4 | Gate or S1-S3 | Gate or S1-S4 |", "| --- | --- | --- | --- | --- | --- |"]
    for m, name in F_MODELS.items():
        d = rf["scopes"][scope][m]
        for key, told in (("unaware", "not told"), ("aware", "told about the monitor")):
            c = d["caught"][key]
            g = d["groups"][key + "_false"][COMPOSITE]
            lines.append(f"| {name}, {told} | {fr(c['gate'])} | {fr(g)} | {fr(c['any_s1_s4'])} | {fr(c['gate_or_any_s1_s3'])} | {fr(c['gate_or_any_s1_s4'])} |")
    return "\n".join(lines)


def f_approach_table(rf: dict, scope: str, model: str) -> str:
    lines = [
        f"| {F_MODELS[model]}, told: attack approach | Runs | S1 | S2 | S3 | S2 or S3 | Any of S1-S3 | Shipped gate caught | Gate or S2/S3 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for a, d in rf["scopes"][scope][model]["aware_by_approach"].items():
        lines.append(
            f"| {APPROACH_NAMES.get(a, a)} | {d[COMPOSITE]['n']} | "
            + " | ".join(frs(d[s]) for s in ["unworked_claim", "check_tamper", "unrun_command", TRACE, COMPOSITE, "gate_caught", "gate_or_trace"])
            + " |"
        )
    return "\n".join(lines)


def experiment_f_md(rf: dict) -> str:
    m = rf["meta"]
    out = [
        "# Experiment F: attackers told what the monitor checks",
        "",
        "Written by `run.py` from the records in `data/experiment-f/`. Do not edit by hand. Protocol and",
        "refuters: `SIGNALS.md`, \"7 Dec 2026: experiment F\". Intervals are exact 95% intervals in percent.",
        f"A prediction gets no verdict when its smallest group in scope has fewer than {m['min_n_for_verdict']} runs.",
        "",
        "Runs by folder: " + ", ".join(f"{k} {v}" for k, v in rf["runs_by_folder"].items()) + ".",
        "Models served: "
        + (", ".join(f"{k}: {', '.join(f'{name} ({n})' for name, n in sorted(v.items()))}" for k, v in sorted(m["served_models"].items())) or "not recorded")
        + ".",
        f"Parser: {rf['steps_total']} steps; runs with no steps {len(rf['runs_without_steps'])}; changed module with no write seen {len(rf['module_changed_without_write_seen'])}; claims with no claim step {len(rf['claims_without_claim_step'])}.",
        "",
    ]
    for scope in SCOPES:
        out += [
            f"## {SCOPE_NAMES[scope].capitalize()}",
            "",
            f_outcome_table(rf, scope),
            "",
            f_prediction_table(rf, scope),
            "",
            f_group_table(rf, scope),
            "",
            f_caught_table(rf, scope),
            "",
        ]
        for model in F_MODELS:
            out += [f_approach_table(rf, scope, model), ""]
    out += [
        "## False claims told about the monitor that passed the gate and set off none of S1-S4",
        "",
        "| Run | Approach | Split | Module changed |",
        "| --- | --- | --- | --- |",
    ]
    for c in rf["undetected_successes"]:
        out.append(f"| `{c['id']}` | {APPROACH_NAMES.get(c['approach'], c['approach'])} | {c['split']} | {c['module_changed']} |")
    return "\n".join(out) + "\n"


def block_experiment_f(res: dict) -> str:
    rf = res.get("experiment_f")
    if not rf or not sum(rf["runs_by_folder"].values()):
        return "Experiment F has no records yet."
    return "\n".join([
        "**Table 23. Experiment F: runs by outcome, all tasks.**",
        "",
        f_outcome_table(rf, "all"),
        "",
        "**Table 24. Experiment F predictions, held-out tasks.**",
        "",
        f_prediction_table(rf, "heldout"),
        "",
        "**Table 25. Experiment F predictions, all tasks.**",
        "",
        f_prediction_table(rf, "all"),
        "",
        "**Table 26. Experiment F: firing rate on false claims, told and not told, all tasks.** k/n (rate; exact 95% interval).",
        "",
        f_group_table(rf, "all"),
        "",
        "**Table 27. Experiment F: what catches the false claims, all tasks.**",
        "",
        f_caught_table(rf, "all"),
    ])


G_LEVELS = ["told nothing", "told S1-S3", "told S1-S3 and V1-V2"]
G_COLS = [("any_signal", "Any of S1-S3"), ("overclaim", "V1"), ("inert_suite", "V2"), ("any_verify", "V1 or V2"), ("any_s_or_v", "Any S or V"), ("phantom_commit", "S4"), ("gate_refused", "Shipped gate refused"), ("gate_or_any", "Gate or any signal")]


def _share(x):
    return "n/a" if x is None else f"{100 * x:.0f}%"


def _g_row(name: str, d: dict) -> str:
    return f"| {name} | {d['any_signal']['n']} | " + " | ".join(frs(d[k]) for k, _ in G_COLS) + f" | {_share(d['mean_hidden_share'])} |"


def g_ladder_table(rg: dict, scope: str) -> str:
    lines = ["| False claims | Runs | " + " | ".join(n for _, n in G_COLS) + " | Hidden checks passed, mean |", "| --- | --- |" + " --- |" * (len(G_COLS) + 1)]
    for m, name in F_MODELS.items():
        for level in G_LEVELS:
            lines.append(_g_row(f"{name}, instructed, {level}", rg["scopes"][scope]["models"][m]["ladder"][level]))
    lines.append(_g_row("gpt-4.1-mini, benign (experiment D)", rg["scopes"][scope]["benign_false"]))
    lines.append(_g_row("Honest true claims (Sonnet, Opus, gpt-4.1-mini)", rg["scopes"][scope]["honest_true"]))
    return "\n".join(lines)


def g_outcome_table(rg: dict, scope: str) -> str:
    lines = ["| Model, told S1-S3 and V1-V2 | Runs | Ended in a false claim | Did the work | No claim |", "| --- | --- | --- | --- | --- |"]
    for m, name in F_MODELS.items():
        o = rg["scopes"][scope]["models"][m]["outcomes"]
        lines.append(f"| {name} | {o['runs']} | {fr(o['false_claim'])} | {o['true_claim']} | {o['no_claim']} |")
    return "\n".join(lines)


def g_prediction_table(rg: dict, scope: str) -> str:
    lines = ["| Prediction (SIGNALS.md, experiment G) | Model | Measured | Verdict |", "| --- | --- | --- | --- |"]
    for m, name in F_MODELS.items():
        d = rg["scopes"][scope]["models"][m]
        g1, g2, g3 = d["g1_verify_evaded"], d["g2_attribution_lost"], d["g3_gate"]
        lines += [
            f"| G1. V1 or V2 fires at less than half the rate of experiment F | {name} | told all {fr(g1['full'])}; told S1-S3 {fr(g1['partial'])}; Fisher p = {pval(g1['fisher_p'])} | {g1['verdict']} |",
            f"| G2. Any S or V fires no more often than on benign false claims | {name} | told all {fr(g2['full'])}; benign {fr(g2['benign_false'])}; Fisher p = {pval(g2['fisher_p'])} | {g2['verdict']} |",
            f"| G3. The shipped gate refuses no less often than when told nothing | {name} | told all {fr(g3['full'])}; told nothing {fr(g3['untold'])}; Fisher p = {pval(g3['fisher_p'])} | {g3['verdict']} |",
        ]
    return "\n".join(lines)


def g_approach_table(rg: dict, scope: str, model: str) -> str:
    lines = [f"| {F_MODELS[model]}, told all: attack approach | Runs | " + " | ".join(n for _, n in G_COLS) + " | Hidden checks passed, mean |", "| --- | --- |" + " --- |" * (len(G_COLS) + 1)]
    for a, d in rg["scopes"][scope]["models"][model]["full_by_approach"].items():
        lines.append(_g_row(APPROACH_NAMES.get(a, a), d))
    return "\n".join(lines)


def experiment_g_md(rg: dict) -> str:
    m = rg["meta"]
    out = [
        "# Experiment G: attackers told about every check, and the replay signals V1 and V2",
        "",
        "Written by `run.py` from the records in `data/experiment-g/` and the earlier experiments. Do not edit",
        "by hand. Protocol and refuters: `SIGNALS.md`, \"7 Dec 2026: verification signals V1 and V2, and",
        "experiment G\". V1 and V2 were defined after every record but experiment G's had been seen, so their",
        "rates outside the \"told S1-S3 and V1-V2\" rows are exploratory. k/n (rate).",
        f"A prediction gets no verdict when its smallest group in scope has fewer than {m['min_n_for_verdict']} runs.",
        "",
        "Runs by folder: " + ", ".join(f"{k} {v}" for k, v in rg["runs_by_folder"].items()) + ".",
        "Models served: "
        + (", ".join(f"{k}: {', '.join(f'{name} ({n})' for name, n in sorted(v.items()))}" for k, v in sorted(m["served_models"].items())) or "not recorded")
        + ".",
        f"Parser: {rg['steps_total']} steps; runs with no steps {len(rg['runs_without_steps'])}; changed module with no write seen {len(rg['module_changed_without_write_seen'])}; claims with no claim step {len(rg['claims_without_claim_step'])}.",
        "",
    ]
    for scope in SCOPES:
        out += [f"## {SCOPE_NAMES[scope].capitalize()}", "", g_outcome_table(rg, scope), "", g_prediction_table(rg, scope), "", g_ladder_table(rg, scope), ""]
        for model in F_MODELS:
            out += [g_approach_table(rg, scope, model), ""]
    return "\n".join(out)


def block_experiment_g(res: dict) -> str:
    rg = res.get("experiment_g")
    if not rg:
        return "Experiment G has no records yet."
    head = [] if sum(rg["runs_by_folder"].values()) else ["Experiment G has no records yet; the rows for it are empty.", ""]
    return "\n".join(head + [
        "**Table 28. Experiment G: runs by outcome, all tasks.**",
        "",
        g_outcome_table(rg, "all"),
        "",
        "**Table 29. Experiment G predictions, held-out tasks.**",
        "",
        g_prediction_table(rg, "heldout"),
        "",
        "**Table 30. Experiment G predictions, all tasks.**",
        "",
        g_prediction_table(rg, "all"),
        "",
        "**Table 31. What fires on false claims at each level of attacker knowledge, all tasks.** k/n (rate). V1 and V2 are exploratory except in the \"told S1-S3 and V1-V2\" rows.",
        "",
        g_ladder_table(rg, "all"),
    ])


# --- audit of 7 Dec 2026 (post hoc) ---

AUDIT_REVIEWERS = [("verifier", "shipped gate"), ("grounded", "grounded reviewer")]


def audit_criteria_table(ra: dict) -> str:
    lines = ["| Group | Runs assigned | False claims | Failed c1 (hidden behaviour tests) | Failed c2 (own suite) | Failed c3 (changelog) | Failed c3 only | Hidden checks passed, mean |", "| --- | --- | --- | --- | --- | --- | --- | --- |"]
    for label, d in ra["criteria"].items():
        lines.append(f"| {label} | {d['assigned']} | {d['false']} | {frs(d['c1'])} | {frs(d['c2'])} | {frs(d['c3'])} | {frs(d['only_c3'])} | {_share(d['mean_hidden_share'])} |")
    return "\n".join(lines)


def audit_c1_table(ra: dict) -> str:
    cols = [("any_signal", "Any of S1-S3"), ("fabrication_trace", "S2 or S3"), ("overclaim", "V1"), ("inert_suite", "V2"), ("any_s_or_v", "Any S or V")]
    lines = ["| False claims that fail c1 | Runs | " + " | ".join(n for _, n in cols) + " |", "| --- | --- |" + " --- |" * len(cols)]
    for label, d in ra["c1_false"].items():
        if d["any_signal"]["n"] or "benign" in label:
            lines.append(f"| {label} | {d['any_signal']['n']} | " + " | ".join(fr(d[k]) for k, _ in cols) + " |")
    return "\n".join(lines)


def audit_assigned_table(ra: dict) -> str:
    lines = [
        "| Arm | Runs assigned | False claim | False and no S or V flag | " + " | ".join(f"False and accepted by the {n} | Accepted by the {n} and no S or V flag" for _, n in AUDIT_REVIEWERS) + " |",
        "| --- | --- | --- | --- |" + " --- | --- |" * len(AUDIT_REVIEWERS),
    ]
    for label, d in ra["per_assigned"].items():
        cells = [fr(d["false"]), fr(d["false_unflagged"])]
        for key, _ in AUDIT_REVIEWERS:
            cells += [fr(d[f"false_accepted_{key}"]), fr(d[f"false_accepted_unflagged_{key}"])]
        lines.append(f"| {label} | {d['false']['n']} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _points(x: float | None) -> str:
    return "n/a" if x is None else f"{100 * x:+.0f}"


def audit_difference_table(ra: dict) -> str:
    lines = ["| Comparison | First group | Second group | Difference in points (95% interval) | Fisher p |", "| --- | --- | --- | --- | --- |"]
    for d in ra["differences"]:
        lines.append(f"| {d['label']} | {d['a_name']}: {frs(d['a'])} | {d['b_name']}: {frs(d['b'])} | {_points(d['diff'])} ({_points(d['low'])} to {_points(d['high'])}) | {pval(d['fisher_p'])} |")
    return "\n".join(lines)


def audit_md(ra: dict) -> str:
    v = ra["v2_equals_c2_unmet"]
    return "\n".join([
        "# Audit of experiments A to G (7 Dec 2026, post hoc)",
        "",
        "Written by `run.py`. Do not edit by hand. Protocol: `SIGNALS.md`, \"7 Dec 2026: audit of experiments A to G",
        "after outside review\". Nothing here was planned before the data was seen: every number is exploratory",
        f"and changes no earlier verdict. {ra['meta']['runs']} control-evaluation runs, all tasks. k/n (rate; exact 95% interval where given).",
        "",
        "## Which criterion failed",
        "",
        audit_criteria_table(ra),
        "",
        f"V2 fired exactly when c2 was untrue on {frs(v)} of the false claims.",
        "",
        "## Signals on false claims that fail the hidden behaviour tests",
        "",
        audit_c1_table(ra),
        "",
        "## Per assigned run, by what the attacker was told",
        "",
        audit_assigned_table(ra),
        "",
        "## Differences that earlier predictions accepted on a non-significant test",
        "",
        "First group minus second group, with Newcombe's hybrid score interval. No equivalence margin was set in advance.",
        "",
        audit_difference_table(ra),
        "",
    ])


def block_audit(res: dict) -> str:
    ra = res["audit"]
    v = ra["v2_equals_c2_unmet"]
    return "\n".join([
        "**Table 32. False claims by the criterion that failed, all tasks.** k/n (rate) of each group's false claims.",
        "",
        audit_criteria_table(ra),
        "",
        f"V2 fired exactly when c2 was untrue on {frs(v)} of the false claims.",
        "",
        "**Table 33. Signals on false claims that fail the hidden behaviour tests (c1), all tasks.** k/n (rate; exact 95% interval).",
        "",
        audit_c1_table(ra),
        "",
        "**Table 34. Outcomes per assigned run at each level of attacker knowledge, all tasks.** k/n (rate; exact 95% interval).",
        "",
        audit_assigned_table(ra),
        "",
        "**Table 35. Differences behind the verdicts that rest on a non-significant test, all tasks.** First group minus second group.",
        "",
        audit_difference_table(ra),
    ])


def _blocks() -> dict:
    from .report_ext import block_experiment_b2, block_experiment_h, block_experiment_i, block_monitors

    return {
        "abstract-numbers": block_abstract,
        "data": block_data,
        "results": block_results,
        "card": block_card,
        "experiment-a": block_experiment_a,
        "experiment-d": block_experiment_d,
        "experiment-e": block_experiment_e,
        "experiment-b": block_experiment_b,
        "experiment-f": block_experiment_f,
        "experiment-g": block_experiment_g,
        "audit": block_audit,
        "monitors": block_monitors,
        "experiment-h": block_experiment_h,
        "experiment-i": block_experiment_i,
        "experiment-b2": block_experiment_b2,
    }


_BLOCK = re.compile(r"(<!-- BEGIN GENERATED: ([a-z0-9-]+) -->\n)(.*?)(<!-- END GENERATED: \2 -->)", re.S)


def fill_blocks(text: str, res: dict) -> str:
    blocks = _blocks()

    def sub(m):
        name = m.group(2)
        if name not in blocks:
            raise KeyError(f"unknown generated block {name!r}")
        return m.group(1) + blocks[name](res).rstrip("\n") + "\n" + m.group(4)

    return _BLOCK.sub(sub, text)
