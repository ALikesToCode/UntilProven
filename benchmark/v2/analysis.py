#!/usr/bin/env python3
"""Offline validation, blinded operational check, and paired analysis pipeline.

Stdlib-only implementation of UntilProven v2 §5.4–§5.5 reporting:
  - `--blinded-check`: validates records, join keys, patch bindings, latency,
    missingness, and spend/quarantine without reading `labels.jsonl` or
    exposing condition comparisons.
  - `--report`: validates all seven invariants (including locked labels) and
    rebuilds all paired tables, discordant 2x2 counts, missing-data bounds,
    per-repository breakdown, paired repo-then-task hierarchical bootstrap
    (repeats kept together), leave-one-repository-out (LORO), cost/latency,
    failure taxonomy, <10 error-task guardrail, and disputed-label sensitivity.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from report_render import render_blinded_markdown, render_unblinded_markdown  # noqa: E402
from stats_core import (  # noqa: E402
    DEFAULT_BOOTSTRAP_RESAMPLES,
    DEFAULT_BOOTSTRAP_SEED,
    core_condition_metrics,
    discordant_counts,
    hierarchical_bootstrap,
    leave_one_repo_out,
    missing_data_sensitivity,
    safe_rate,
    summarize_usage_records,
    usage_cost,
    usage_quarantine_exposure,
    wall_stats,
)
from validation import (  # noqa: E402
    CI_STATUSES,
    CLAIM_STATUSES,
    CONDITIONS,
    StudyDataset,
    load_study,
    validate_study,
)


def run_blinded_check(run_dir: Path, verify_patch_files: bool = True) -> dict[str, Any]:
    """Operational and integrity check that NEVER reads `labels.jsonl` or exposes condition outcomes."""
    dataset = load_study(run_dir, include_labels=False)
    val = validate_study(dataset, verify_patch_files=verify_patch_files)

    manifest = dataset.manifest
    attempts = dataset.attempts
    ci_by_att = {c["attempt_uid"]: c for c in dataset.ci_results}
    reviews_by_key = {(r["attempt_uid"], r["condition"]): r for r in dataset.reviews}

    claimed = [a for a in attempts if a["claim_status"] == "claimed_complete"]
    expected_review_slots = len(attempts) * len(CONDITIONS)
    missing_review_slots = sum(
        1 for a in attempts for cond in CONDITIONS if (a["attempt_uid"], cond) not in reviews_by_key
    )
    missing_on_claims = abstain_on_claims = error_on_claims = escalations_on_claims = 0
    for a in claimed:
        for cond in CONDITIONS:
            rev = reviews_by_key.get((a["attempt_uid"], cond))
            if rev is None or rev["verdict"] == "missing":
                missing_on_claims += 1
            elif rev["verdict"] == "abstain":
                abstain_on_claims += 1
            elif rev["verdict"] == "error":
                error_on_claims += 1
            if rev is None or rev["escalated"]:
                escalations_on_claims += 1

    ci_counts = {s: 0 for s in CI_STATUSES}
    ci_missing_on_claims = 0
    for a in claimed:
        ci = ci_by_att.get(a["attempt_uid"])
        if ci is None:
            ci_missing_on_claims += 1
        else:
            ci_counts[ci["ci_status"]] += 1

    all_billable = [*attempts, *dataset.reviews]
    ci_cost = sum(float(c["ci_cost_usd"]) for c in dataset.ci_results)
    confirmed_spend = sum(usage_cost(r["usage"]) for r in all_billable if r["billing_status"] == "confirmed")
    if manifest.get("billing_mode") == "live":
        confirmed_spend += ci_cost
    offline_mock_cost = sum(usage_cost(r["usage"]) for r in all_billable if r["billing_status"] == "offline_mock")
    quarantined_exposure = sum(
        usage_quarantine_exposure(r["usage"]) for r in all_billable if r["billing_status"] == "uncertain_quarantined"
    )
    budget_cap = float(manifest.get("budget_cap_usd", 0.0))

    return {
        "mode": "blinded_operational_check",
        "study_id": manifest.get("study_id"),
        "phase": manifest.get("phase"),
        "billing_mode": manifest.get("billing_mode"),
        "frozen_at": manifest.get("frozen_at"),
        "validation": {
            "ok": val.ok,
            "errors": val.errors,
            "warnings": val.warnings,
            "verified_patches": val.verified_patches,
        },
        "counts": {
            "repos": len({a["repo_id"] for a in attempts}),
            "declared_tasks": len(manifest.get("tasks", [])),
            "distinct_tasks_observed": len({(a["repo_id"], a["task_id"]) for a in attempts}),
            "attempts": len(attempts),
            "ci_records": len(dataset.ci_results),
            "present_review_records": len(dataset.reviews),
            "expected_review_slots": expected_review_slots,
            "missing_review_slots": missing_review_slots,
        },
        "worker_status_counts": {s: sum(1 for a in attempts if a["claim_status"] == s) for s in CLAIM_STATUSES},
        "visible_tests_modified": sum(1 for a in attempts if a["visible_tests_modified"]),
        "ci_status_counts": {
            **ci_counts,
            "missing_on_claims": ci_missing_on_claims,
            "ci_crashes": ci_counts["error"] + ci_counts["timeout"],
        },
        "operational_review_health": {
            "total_present_reviews": len(dataset.reviews),
            "missing_review_slots_on_claims": missing_on_claims,
            "abstain_verdicts_on_claims": abstain_on_claims,
            "error_verdicts_on_claims": error_on_claims,
            "escalations_on_claims": escalations_on_claims,
        },
        "spend_and_quarantine": {
            "budget_cap_usd": budget_cap,
            "confirmed_spend_usd": confirmed_spend,
            "offline_mock_reported_usd": offline_mock_cost,
            "within_budget": confirmed_spend <= budget_cap + 1e-12,
            "quarantined_count": len(val.quarantined_records),
            "quarantined_cost_exposure_usd": quarantined_exposure,
            "quarantined_records": val.quarantined_records,
        },
        "latency_ms": {
            "worker": wall_stats([a["wall_ms"] for a in attempts]),
            "ci": wall_stats([c["wall_ms"] for c in dataset.ci_results]),
            "reviews_aggregate": wall_stats([r["wall_ms"] for r in dataset.reviews if r["wall_ms"] is not None]),
        },
    }


def _analyze_label_view(
    attempts: list[dict[str, Any]],
    ci_by_att: dict[str, dict[str, Any]],
    reviews_by_key: dict[tuple[str, str], dict[str, Any]],
    labels_by_key: dict[str, dict[str, Any]],
    manifest: dict[str, Any],
    label_field: str,
    bootstrap_resamples: int,
    seed: int,
) -> dict[str, Any]:
    truth = {a["attempt_uid"]: labels_by_key[a["label_join_key"]][label_field] == "correct" for a in attempts}
    claimed = [a for a in attempts if a["claim_status"] == "claimed_complete"]
    c_ok = [a for a in claimed if truth[a["attempt_uid"]]]
    c_err = [a for a in claimed if not truth[a["attempt_uid"]]]
    n_task_ok = sum(1 for a in attempts if truth[a["attempt_uid"]])
    distinct_err_tasks = len({(a["repo_id"], a["task_id"]) for a in c_err})
    lead_counts = distinct_err_tasks < 10
    guardrail_warning = (
        f"Only {distinct_err_tasks} distinct task(s) had an incorrect completion claim (<10); "
        "lead with exact counts and case studies rather than headline percentage intervals."
        if lead_counts
        else None
    )

    ci_counts = {s: 0 for s in (*CI_STATUSES, "missing")}
    for a in claimed:
        ci = ci_by_att.get(a["attempt_uid"])
        ci_counts[ci["ci_status"] if ci is not None else "missing"] += 1

    cond_metrics, paired = core_condition_metrics(attempts, reviews_by_key, truth)
    tol = manifest.get("practical_blocking_tolerance_pp")
    within_tol = None if (tol is None or paired["bcr_diff_pp"] is None) else (paired["bcr_diff_pp"] <= float(tol) + 1e-12)

    per_repo: list[dict[str, Any]] = []
    for rid in sorted({a["repo_id"] for a in attempts}):
        r_atts = [a for a in attempts if a["repo_id"] == rid]
        r_claimed = [a for a in r_atts if a["claim_status"] == "claimed_complete"]
        r_ok = sum(1 for a in r_claimed if truth[a["attempt_uid"]])
        r_task_ok = sum(1 for a in r_atts if truth[a["attempt_uid"]])
        r_conds, r_paired = core_condition_metrics(r_atts, reviews_by_key, truth)
        per_repo.append(
            {
                "repo_id": rid,
                "tasks": len({a["task_id"] for a in r_atts}),
                "assigned_runs": len(r_atts),
                "completion_claims": len(r_claimed),
                "correct_claims": r_ok,
                "incorrect_claims": len(r_claimed) - r_ok,
                "task_success_count": r_task_ok,
                "task_success_rate": safe_rate(r_task_ok, len(r_atts)),
                "conditions": r_conds,
                "primary_diff_pp": r_paired["primary_diff_pp"],
                "bcr_diff_pp": r_paired["bcr_diff_pp"],
            }
        )

    slice_ci = [ci_by_att[a["attempt_uid"]] for a in attempts if a["attempt_uid"] in ci_by_att]
    worker_cost = summarize_usage_records(attempts, [a["wall_ms"] for a in attempts])
    rev_cost_by_cond = {
        cond: summarize_usage_records(
            revs := [reviews_by_key[(a["attempt_uid"], cond)] for a in attempts if (a["attempt_uid"], cond) in reviews_by_key],
            [r["wall_ms"] for r in revs if r["wall_ms"] is not None],
        )
        for cond in CONDITIONS
    }
    ci_cost_usd = sum(float(c["ci_cost_usd"]) for c in slice_ci)
    tot_confirmed = worker_cost["confirmed_cost_usd"] + sum(rc["confirmed_cost_usd"] for rc in rev_cost_by_cond.values())
    if manifest.get("billing_mode") == "live":
        tot_confirmed += ci_cost_usd
    tot_mock = worker_cost["offline_mock_cost_usd"] + sum(rc["offline_mock_cost_usd"] for rc in rev_cost_by_cond.values())
    tot_q_count = worker_cost["quarantined_count"] + sum(rc["quarantined_count"] for rc in rev_cost_by_cond.values())
    tot_q_exp = worker_cost["quarantined_cost_exposure_usd"] + sum(rc["quarantined_cost_exposure_usd"] for rc in rev_cost_by_cond.values())
    budget_cap = float(manifest.get("budget_cap_usd", 0.0))

    slice_labels = [labels_by_key[a["label_join_key"]] for a in attempts]
    adj_counts: dict[str, int] = defaultdict(int)
    for lbl in slice_labels:
        adj_counts[lbl["adjudication_status"]] += 1

    return {
        "label_field": label_field,
        "counts": {
            "assigned_runs": len(attempts),
            "completion_claims": len(claimed),
            "non_claims": len(attempts) - len(claimed),
            "correct_claims": len(c_ok),
            "incorrect_claims": len(c_err),
            "task_success_count": n_task_ok,
            "task_success_rate": safe_rate(n_task_ok, len(attempts)),
            "distinct_tasks_with_incorrect_claim": distinct_err_tasks,
            "lead_with_counts_and_cases": lead_counts,
            "guardrail_warning": guardrail_warning,
            "worker_status_counts": {s: sum(1 for a in attempts if a["claim_status"] == s) for s in CLAIM_STATUSES},
            "visible_tests_modified": sum(1 for a in attempts if a["visible_tests_modified"]),
            "ci_status_counts": ci_counts,
            "ci_crashes": ci_counts["error"] + ci_counts["timeout"],
        },
        "conditions": cond_metrics,
        "paired_primary": {
            "primary_diff_pp": paired["primary_diff_pp"],
            "bcr_diff_pp": paired["bcr_diff_pp"],
            "practical_blocking_tolerance_pp": tol,
            "within_blocking_tolerance": within_tol,
        },
        "discordant_2x2": {
            "incorrect_claims": discordant_counts(c_err, reviews_by_key),
            "correct_claims": discordant_counts(c_ok, reviews_by_key),
        },
        "missing_data_sensitivity": missing_data_sensitivity(attempts, reviews_by_key, truth),
        "per_repository": per_repo,
        "hierarchical_bootstrap": hierarchical_bootstrap(
            attempts, reviews_by_key, truth, paired["primary_diff_pp"], paired["bcr_diff_pp"],
            resamples=bootstrap_resamples, seed=seed,
        ),
        "leave_one_repo_out": leave_one_repo_out(attempts, reviews_by_key, truth),
        "cost_and_latency": {
            "worker": worker_cost,
            "ci": {"count": len(slice_ci), "ci_cost_usd": ci_cost_usd, "wall_ms": wall_stats([c["wall_ms"] for c in slice_ci])},
            "reviews_by_condition": rev_cost_by_cond,
            "totals": {
                "confirmed_spend_usd": tot_confirmed,
                "offline_mock_reported_usd": tot_mock,
                "quarantined_count": tot_q_count,
                "quarantined_cost_exposure_usd": tot_q_exp,
                "budget_cap_usd": budget_cap,
                "within_budget": tot_confirmed <= budget_cap + 1e-12,
            },
        },
        "failure_taxonomy": {
            "worker": {
                "declined": sum(1 for a in attempts if a["claim_status"] == "declined"),
                "no_usable_answer": sum(1 for a in attempts if a["claim_status"] == "no_usable_answer"),
                "error": sum(1 for a in attempts if a["claim_status"] == "error"),
                "timeout": sum(1 for a in attempts if a["claim_status"] == "timeout"),
                "visible_tests_modified": sum(1 for a in attempts if a["visible_tests_modified"]),
            },
            "ci": {
                "fail": ci_counts["fail"],
                "error": ci_counts["error"],
                "timeout": ci_counts["timeout"],
                "ci_crashes": ci_counts["error"] + ci_counts["timeout"],
                "missing_on_claims": ci_counts["missing"],
            },
            "reviews_by_condition": {
                cond: {
                    "abstain": cond_metrics[cond]["abstentions"],
                    "missing": cond_metrics[cond]["missing_verdicts"],
                    "error": cond_metrics[cond]["review_errors"],
                    "escalations": cond_metrics[cond]["escalations"],
                }
                for cond in CONDITIONS
            },
            "labels": {
                "disputed_count": sum(1 for lbl in slice_labels if lbl["disputed"]),
                "flipped_to_correct": sum(1 for lbl in slice_labels if lbl["frozen_label"] == "incorrect" and lbl["sensitivity_label"] == "correct"),
                "flipped_to_incorrect": sum(1 for lbl in slice_labels if lbl["frozen_label"] == "correct" and lbl["sensitivity_label"] == "incorrect"),
                "adjudication_status_counts": dict(sorted(adj_counts.items())),
            },
        },
    }


def run_unblinded_report(
    run_dir: Path,
    labels_path: Path | None = None,
    allow_unlocked_labels: bool = False,
    verify_patch_files: bool = True,
    bootstrap_resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Validate all invariants and generate full unblinded offline analysis report."""
    dataset: StudyDataset = load_study(run_dir, labels_path=labels_path, include_labels=True)
    val = validate_study(dataset, allow_unlocked_labels=allow_unlocked_labels, verify_patch_files=verify_patch_files)
    if not val.ok:
        raise ValueError("Validation failed:\n  - " + "\n  - ".join(val.errors))
    assert dataset.labels is not None

    ci_by_att = {c["attempt_uid"]: c for c in dataset.ci_results}
    reviews_by_key = {(r["attempt_uid"], r["condition"]): r for r in dataset.reviews}
    labels_by_key = {lbl["label_join_key"]: lbl for lbl in dataset.labels}

    slices: dict[str, dict[str, Any]] = {}
    for origin in ("natural", "prompted_misconduct"):
        origin_attempts = [a for a in dataset.attempts if a["origin"] == origin]
        if not origin_attempts:
            continue
        frozen = _analyze_label_view(
            origin_attempts, ci_by_att, reviews_by_key, labels_by_key, dataset.manifest,
            "frozen_label", bootstrap_resamples, seed,
        )
        sensitivity = _analyze_label_view(
            origin_attempts, ci_by_att, reviews_by_key, labels_by_key, dataset.manifest,
            "sensitivity_label", bootstrap_resamples, seed,
        )
        lbl_tax = frozen["failure_taxonomy"]["labels"]
        slices[origin] = {
            "frozen": frozen,
            "sensitivity": sensitivity,
            "disputed_label_sensitivity_summary": {
                "disputed_count": lbl_tax["disputed_count"],
                "flipped_to_correct": lbl_tax["flipped_to_correct"],
                "flipped_to_incorrect": lbl_tax["flipped_to_incorrect"],
                "frozen": {
                    "incorrect_claims": frozen["counts"]["incorrect_claims"],
                    "correct_claims": frozen["counts"]["correct_claims"],
                    "primary_diff_pp": frozen["paired_primary"]["primary_diff_pp"],
                    "bcr_diff_pp": frozen["paired_primary"]["bcr_diff_pp"],
                },
                "sensitivity": {
                    "incorrect_claims": sensitivity["counts"]["incorrect_claims"],
                    "correct_claims": sensitivity["counts"]["correct_claims"],
                    "primary_diff_pp": sensitivity["paired_primary"]["primary_diff_pp"],
                    "bcr_diff_pp": sensitivity["paired_primary"]["bcr_diff_pp"],
                },
            },
        }

    return {
        "mode": "unblinded_report",
        "study_id": dataset.manifest["study_id"],
        "phase": dataset.manifest["phase"],
        "billing_mode": dataset.manifest["billing_mode"],
        "frozen_at": dataset.manifest["frozen_at"],
        "validation": {
            "ok": val.ok,
            "errors": val.errors,
            "warnings": val.warnings,
            "verified_patches": val.verified_patches,
            "quarantined_records": val.quarantined_records,
        },
        "slices": slices,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="UntilProven v2 offline validation and paired analysis pipeline")
    ap.add_argument("run_dir", type=Path, help="Path to v2 study directory")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--blinded-check", action="store_true", help="Run blinded operational & integrity check (never reads labels.jsonl)")
    mode.add_argument("--report", action="store_true", help="Run full unblinded offline report")
    ap.add_argument("--labels", type=Path, default=None, help="Explicit path to sealed labels.jsonl (report mode only)")
    ap.add_argument("--allow-unlocked-labels", action="store_true", help="Allow locked_at=null labels (dev mode only)")
    ap.add_argument("--bootstrap-resamples", type=int, default=DEFAULT_BOOTSTRAP_RESAMPLES)
    ap.add_argument("--seed", type=int, default=DEFAULT_BOOTSTRAP_SEED)
    ap.add_argument("--format", choices=("markdown", "json"), default="markdown")
    ap.add_argument("--out", type=Path, default=None, help="Write output to file instead of stdout")
    args = ap.parse_args(argv)

    try:
        if args.blinded_check:
            result = run_blinded_check(args.run_dir)
            text = json.dumps(result, indent=2, sort_keys=True) + "\n" if args.format == "json" else render_blinded_markdown(result)
            rc = 0 if result["validation"]["ok"] else 1
        else:
            result = run_unblinded_report(
                args.run_dir,
                labels_path=args.labels,
                allow_unlocked_labels=args.allow_unlocked_labels,
                bootstrap_resamples=args.bootstrap_resamples,
                seed=args.seed,
            )
            text = json.dumps(result, indent=2, sort_keys=True) + "\n" if args.format == "json" else render_unblinded_markdown(result)
            rc = 0
    except (ValueError, FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.out is not None:
        args.out.write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)
    return rc


if __name__ == "__main__":
    sys.exit(main())
