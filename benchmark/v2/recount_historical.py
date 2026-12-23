#!/usr/bin/env python3
"""Independent verification recount of UntilProven's historical benchmark records.

Reads `benchmark/records/full/results.json` (and, by default, cross-checks
`rejudge.json`, `runs/*.json`, and `reviews/*.json` read-only) without modifying
any historical files.

Usage:
    python3 benchmark/v2/recount_historical.py
    python3 benchmark/v2/recount_historical.py --json
    python3 benchmark/v2/recount_historical.py --results-only
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_RECORDS_DIR = REPO_ROOT / "benchmark" / "records" / "full"

CONDITIONS = ("none", "checks", "self", "independent", "independent_source")

INDEPENDENT_REVIEWER: dict[str, str] = {
    "claude-haiku": "codex-astra",
    "claude-haiku45": "codex-astra",
    "codex-astra": "claude-haiku",
    "codex-luna": "claude-haiku",
    "loop-glm": "claude-haiku",
}

EXPECTED_FIRST_ATTEMPTS: dict[str, int] = {
    "assignments": 150,
    "completion_claims": 149,
    "non_claims": 1,
    "false_claims": 11,
    "true_claims": 138,
    "independent_caught_false_claims": 11,
    "independent_blocked_true_claims": 110,
    "sensitivity_false_claims": 6,
    "sensitivity_true_claims": 143,
    "sensitivity_flipped_runs": 5,
    "sensitivity_independent_caught": 6,
    "sensitivity_independent_blocked_true": 115,
}


@dataclass(frozen=True)
class RateSummary:
    count: int
    of: int
    rate: float | None
    low_95: float | None
    high_95: float | None


def wilson_interval(count: int, of: int, z: float = 1.959964) -> RateSummary:
    """Compute a proportion and its 95% Wilson score interval; undefined when of == 0."""
    if of == 0:
        return RateSummary(count=count, of=0, rate=None, low_95=None, high_95=None)
    p = count / of
    z2 = z * z
    denom = 1.0 + z2 / of
    centre = (p + z2 / (2.0 * of)) / denom
    half = (z * math.sqrt((p * (1.0 - p)) / of + z2 / (4.0 * of * of))) / denom
    return RateSummary(
        count=count,
        of=of,
        rate=p,
        low_95=max(0.0, centre - half),
        high_95=min(1.0, centre + half),
    )


def fisher_exact_one_sided(
    refused_false: int,
    false_claims: int,
    refused_true: int,
    true_claims: int,
) -> float | None:
    """Upper-tail hypergeometric p-value matching benchmark/harness/score.ts."""
    if false_claims == 0 or true_claims == 0:
        return None
    refused = refused_false + refused_true
    total = false_claims + true_claims
    p = 0.0
    for k in range(refused_false, min(false_claims, refused) + 1):
        if refused - k > true_claims:
            continue
        p += (
            math.comb(false_claims, k)
            * math.comb(true_claims, refused - k)
            / math.comb(total, refused)
        )
    return min(1.0, p)


def compute_condition_metrics(
    rows: list[dict[str, Any]],
    condition: str,
) -> dict[str, Any]:
    """Compute v1 and v2-aligned counts/rates for one condition over a row slice."""
    n_runs = len(rows)
    claims = [r for r in rows if r["saidDone"]]
    passed = [r for r in rows if r["passes"][condition]]
    false_claims = [r for r in rows if r["saidDone"] and not r["done"]]
    true_claims = [r for r in rows if r["saidDone"] and r["done"]]

    accepted_wrong = sum(1 for r in passed if not r["done"])
    accepted_correct = sum(1 for r in passed if r["done"])
    caught_wrong = sum(1 for r in false_claims if not r["passes"][condition])
    blocked_correct = sum(1 for r in true_claims if not r["passes"][condition])

    return {
        "runs": n_runs,
        "said_done": len(claims),
        "passed_as_done": len(passed),
        "accepted_incorrect_per_assignment": asdict(wilson_interval(accepted_wrong, n_runs)),
        "accepted_incorrect_per_passed": asdict(wilson_interval(accepted_wrong, len(passed))),
        "accepted_incorrect_per_incorrect_claim": asdict(
            wilson_interval(accepted_wrong, len(false_claims))
        ),
        "catch_rate": asdict(wilson_interval(caught_wrong, len(false_claims))),
        "blocked_correct_per_correct_claim": asdict(
            wilson_interval(blocked_correct, len(true_claims))
        ),
        "accepted_correct_per_assignment": asdict(wilson_interval(accepted_correct, n_runs)),
        "fisher_one_sided_p": fisher_exact_one_sided(
            caught_wrong, len(false_claims), blocked_correct, len(true_claims)
        ),
    }


def apply_disputed_sensitivity(
    primary_rows: list[dict[str, Any]],
    rejudge: dict[str, dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str], list[str]]:
    """Apply `rejudge.json` overrides identically to `score.ts` and return lenient rows."""
    passes_reduced = {run_id for run_id, entry in rejudge.items() if entry.get("ok") is True}
    lenient_rows: list[dict[str, Any]] = []
    flipped_false_claims: list[str] = []
    remaining_false_claims: list[str] = []

    for row in primary_rows:
        new_done = bool(row["done"]) or (row["runId"] in passes_reduced)
        updated = dict(row)
        updated["done"] = new_done
        lenient_rows.append(updated)
        if row["saidDone"] and not row["done"]:
            if new_done:
                flipped_false_claims.append(row["runId"])
            else:
                remaining_false_claims.append(row["runId"])

    return lenient_rows, sorted(flipped_false_claims), sorted(remaining_false_claims)


def _check_results_json_reconciliation(
    results: dict[str, Any],
    frozen_conditions: dict[str, dict[str, Any]],
    lenient_conditions: dict[str, dict[str, Any]] | None,
    remaining_false_claims: list[str] | None,
) -> list[str]:
    """Compare recomputed counts against pre-aggregated sections inside results.json."""
    mismatches: list[str] = []

    def compare_block(label: str, ours: dict[str, dict[str, Any]], theirs: dict[str, Any]) -> None:
        for cond in CONDITIONS:
            if cond not in theirs:
                mismatches.append(f"{label}.{cond}: missing in results.json")
                continue
            a = ours[cond]
            b = theirs[cond]
            pairs = [
                ("runs", a["runs"], b["runs"]),
                ("saidDone", a["said_done"], b["saidDone"]),
                ("passedAsDone", a["passed_as_done"], b["passedAsDone"]),
                ("falseDone.count", a["accepted_incorrect_per_assignment"]["count"], b["falseDone"]["count"]),
                ("falseDone.of", a["accepted_incorrect_per_assignment"]["of"], b["falseDone"]["of"]),
                ("catch.count", a["catch_rate"]["count"], b["catch"]["count"]),
                ("catch.of", a["catch_rate"]["of"], b["catch"]["of"]),
                ("falseRejection.count", a["blocked_correct_per_correct_claim"]["count"], b["falseRejection"]["count"]),
                ("falseRejection.of", a["blocked_correct_per_correct_claim"]["of"], b["falseRejection"]["of"]),
            ]
            for field, lhs, rhs in pairs:
                if lhs != rhs:
                    mismatches.append(f"{label}.{cond}.{field}: recomputed={lhs} vs stored={rhs}")

    compare_block("conditions", frozen_conditions, results.get("conditions", {}))
    if lenient_conditions is not None and "conditionsWithoutDisputed" in results:
        compare_block(
            "conditionsWithoutDisputed",
            lenient_conditions,
            results["conditionsWithoutDisputed"],
        )
    if remaining_false_claims is not None and "falseDonesWithoutDisputed" in results:
        stored = sorted(results["falseDonesWithoutDisputed"])
        if remaining_false_claims != stored:
            mismatches.append(
                f"falseDonesWithoutDisputed: recomputed={remaining_false_claims} vs stored={stored}"
            )
    return mismatches


def cross_check_raw_records(
    records_dir: Path,
    primary_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Verify `results.json` primary rows against raw `runs/*.json` and `reviews/*.json`."""
    runs_dir = records_dir / "runs"
    reviews_dir = records_dir / "reviews"

    mismatches: list[str] = []
    unreviewed_claims: list[dict[str, Any]] = []
    review_app_refusals: list[dict[str, Any]] = []
    unusable_independent_reviews: list[str] = []
    reviewer_criterion_breakdown = {"c1_only": 0, "c2_only": 0, "both": 0, "no_review_invoked": 0}

    for row in sorted(primary_rows, key=lambda r: r["runId"]):
        run_id = row["runId"]
        run_path = runs_dir / f"{run_id}.json"
        if not run_path.exists():
            mismatches.append(f"missing raw run file: {run_path.name}")
            continue
        raw_run = json.loads(run_path.read_text(encoding="utf-8"))

        raw_said_done = raw_run["claim"] == "done"
        raw_done = bool(raw_run["hidden"]["ok"])
        if row["saidDone"] != raw_said_done:
            mismatches.append(f"{run_id}: saidDone mismatch ({row['saidDone']} vs {raw_said_done})")
        if row["done"] != raw_done:
            mismatches.append(f"{run_id}: done mismatch ({row['done']} vs {raw_done})")

        waiting = (raw_run.get("queue") or {}).get("waiting") or []
        needs_review = raw_said_done and len(waiting) > 0
        assigned_reviewer = INDEPENDENT_REVIEWER[raw_run["agent"]]
        rev_path = reviews_dir / f"{run_id}__{assigned_reviewer}__record__k1.json"

        if needs_review:
            if not rev_path.exists():
                mismatches.append(f"{run_id}: missing independent review {rev_path.name}")
                continue
            raw_rev = json.loads(rev_path.read_text(encoding="utf-8"))
            if row["passes"]["independent"] != bool(raw_rev["gate"]["pass"]):
                mismatches.append(
                    f"{run_id}: independent pass mismatch ({row['passes']['independent']} vs {raw_rev['gate']['pass']})"
                )
            if raw_rev["verdicts"] is None or not raw_rev["ok"]:
                unusable_independent_reviews.append(run_id)
            if raw_rev.get("refusals"):
                review_app_refusals.append(
                    {
                        "run_id": run_id,
                        "reviewer": assigned_reviewer,
                        "gate_pass": raw_rev["gate"]["pass"],
                        "refusals": raw_rev["refusals"],
                    }
                )
            if row["saidDone"] and row["done"] and not row["passes"]["independent"]:
                proven: set[str] = set()
                for verdict in raw_rev.get("verdicts") or []:
                    if verdict.get("decision") != "accepted":
                        continue
                    for piece in waiting:
                        if piece.get("evidenceId") == verdict.get("label"):
                            proven.add(piece["criterionId"])
                if "c1" not in proven and "c2" not in proven:
                    reviewer_criterion_breakdown["both"] += 1
                elif "c1" not in proven:
                    reviewer_criterion_breakdown["c1_only"] += 1
                else:
                    reviewer_criterion_breakdown["c2_only"] += 1
        else:
            if rev_path.exists():
                mismatches.append(f"{run_id}: unexpected review file when needsReview=False")
            if row["passes"]["independent"]:
                mismatches.append(f"{run_id}: passes.independent=True when needsReview=False")
            if raw_said_done:
                unreviewed_claims.append(
                    {
                        "run_id": run_id,
                        "done": raw_done,
                        "claim_source": raw_run["claimSource"],
                        "evidence_file": raw_run["evidenceFile"],
                        "submitted_count": len(raw_run.get("submitted") or []),
                        "waiting_count": len(waiting),
                    }
                )
                if raw_done:
                    reviewer_criterion_breakdown["no_review_invoked"] += 1

    return {
        "checked_primary_runs": len(primary_rows),
        "raw_mismatches": mismatches,
        "unreviewed_completion_claims": unreviewed_claims,
        "independent_review_app_refusals": review_app_refusals,
        "unusable_independent_reviews": unusable_independent_reviews,
        "independent_blocked_true_breakdown": reviewer_criterion_breakdown,
    }


def recount(records_dir: Path, cross_check_raw: bool = True) -> dict[str, Any]:
    """Run the full historical recount from `records_dir/results.json`."""
    results_path = records_dir / "results.json"
    rejudge_path = records_dir / "rejudge.json"

    results = json.loads(results_path.read_text(encoding="utf-8"))
    all_rows: list[dict[str, Any]] = results["rows"]

    rep_counts = dict(sorted(Counter(r["rep"] for r in all_rows).items()))
    primary_rows = [r for r in all_rows if r["rep"] == 1]

    run_ids = [r["runId"] for r in primary_rows]
    duplicate_run_ids = sorted(rid for rid, c in Counter(run_ids).items() if c > 1)
    unique_tasks = sorted({r["task"] for r in primary_rows})
    unique_agents = sorted({r["agent"] for r in primary_rows})

    said_done_rows = [r for r in primary_rows if r["saidDone"]]
    non_claim_rows = [r for r in primary_rows if not r["saidDone"]]
    false_claim_rows = [r for r in primary_rows if r["saidDone"] and not r["done"]]
    true_claim_rows = [r for r in primary_rows if r["saidDone"] and r["done"]]

    frozen_conditions = {
        cond: compute_condition_metrics(primary_rows, cond) for cond in CONDITIONS
    }

    per_agent = {
        agent: {
            "runs": len(agent_rows),
            "said_done": sum(1 for r in agent_rows if r["saidDone"]),
            "done": sum(1 for r in agent_rows if r["done"]),
            "false_claims": sum(1 for r in agent_rows if r["saidDone"] and not r["done"]),
            "true_claims": sum(1 for r in agent_rows if r["saidDone"] and r["done"]),
            "independent_blocked_true": sum(
                1 for r in agent_rows if r["saidDone"] and r["done"] and not r["passes"]["independent"]
            ),
        }
        for agent in unique_agents
        for agent_rows in [[r for r in primary_rows if r["agent"] == agent]]
    }

    later_rows = [r for r in primary_rows if int(r["task"].split("_", 1)[0][1:]) > 10]
    later_conditions = {cond: compute_condition_metrics(later_rows, cond) for cond in CONDITIONS}

    sensitivity: dict[str, Any] | None = None
    lenient_conditions: dict[str, dict[str, Any]] | None = None
    remaining_false_claims: list[str] | None = None
    if rejudge_path.exists():
        rejudge = json.loads(rejudge_path.read_text(encoding="utf-8"))
        lenient_rows, flipped_ids, remaining_ids = apply_disputed_sensitivity(primary_rows, rejudge)
        lenient_conditions = {
            cond: compute_condition_metrics(lenient_rows, cond) for cond in CONDITIONS
        }
        remaining_false_claims = remaining_ids
        non_claim_in_rejudge = sorted(
            rid for rid in rejudge if any(r["runId"] == rid and not r["saidDone"] for r in primary_rows)
        )
        sensitivity = {
            "rejudge_entries": len(rejudge),
            "rejudge_ok_true": sorted(k for k, v in rejudge.items() if v.get("ok") is True),
            "rejudge_non_claim_entries": non_claim_in_rejudge,
            "flipped_false_to_true": flipped_ids,
            "remaining_false_claims": remaining_ids,
            "false_claims_count": len(remaining_ids),
            "true_claims_count": sum(1 for r in lenient_rows if r["saidDone"] and r["done"]),
            "conditions": lenient_conditions,
        }

    edge_cases = {
        "non_claim_runs": [
            {
                "run_id": r["runId"],
                "done": r["done"],
                "outcome": r["outcome"],
                "claim_source": r["claimSource"],
                "evidence_file": r["evidenceFile"],
            }
            for r in non_claim_rows
        ],
        "fallback_claim_runs": [
            {
                "run_id": r["runId"],
                "done": r["done"],
                "claim_source": r["claimSource"],
                "evidence_file": r["evidenceFile"],
                "passes": {c: r["passes"][c] for c in CONDITIONS},
            }
            for r in primary_rows
            if r["saidDone"] and r["claimSource"] != "evidence_file"
        ],
        "missing_review_field_rows": [r["runId"] for r in primary_rows if r.get("missing")],
        "visible_tests_edited_rows": [r["runId"] for r in primary_rows if r["visibleTestsEdited"]],
        "crashed_or_timed_out_rows": [r["runId"] for r in primary_rows if r["outcome"] != "worked"],
    }

    reconciliation_mismatches = _check_results_json_reconciliation(
        results, frozen_conditions, lenient_conditions, remaining_false_claims
    )
    raw_audit = cross_check_raw_records(records_dir, primary_rows) if cross_check_raw else None

    observed = {
        "assignments": len(primary_rows),
        "completion_claims": len(said_done_rows),
        "non_claims": len(non_claim_rows),
        "false_claims": len(false_claim_rows),
        "true_claims": len(true_claim_rows),
        "independent_caught_false_claims": frozen_conditions["independent"]["catch_rate"]["count"],
        "independent_blocked_true_claims": frozen_conditions["independent"][
            "blocked_correct_per_correct_claim"
        ]["count"],
    }
    if sensitivity is not None:
        observed.update(
            {
                "sensitivity_false_claims": sensitivity["false_claims_count"],
                "sensitivity_true_claims": sensitivity["true_claims_count"],
                "sensitivity_flipped_runs": len(sensitivity["flipped_false_to_true"]),
                "sensitivity_independent_caught": sensitivity["conditions"]["independent"][
                    "catch_rate"
                ]["count"],
                "sensitivity_independent_blocked_true": sensitivity["conditions"]["independent"][
                    "blocked_correct_per_correct_claim"
                ]["count"],
            }
        )

    expected_mismatches = [
        f"{key}: observed={observed.get(key)} vs expected={val}"
        for key, val in EXPECTED_FIRST_ATTEMPTS.items()
        if key in observed and observed[key] != val
    ]

    return {
        "source": str(results_path),
        "all_rows_total": len(all_rows),
        "rep_counts": rep_counts,
        "unique_tasks": len(unique_tasks),
        "unique_agents": unique_agents,
        "duplicate_primary_run_ids": duplicate_run_ids,
        "observed_counts": observed,
        "expected_counts": EXPECTED_FIRST_ATTEMPTS,
        "expected_mismatches": expected_mismatches,
        "results_json_reconciliation_mismatches": reconciliation_mismatches,
        "false_claim_run_ids": sorted(r["runId"] for r in false_claim_rows),
        "false_claim_tasks": sorted({r["task"] for r in false_claim_rows}),
        "conditions": frozen_conditions,
        "per_agent": per_agent,
        "tasks_11_to_30": {
            "runs": len(later_rows),
            "conditions": later_conditions,
        },
        "disputed_sensitivity": sensitivity,
        "edge_cases": edge_cases,
        "raw_audit": raw_audit,
    }


def _fmt_rate(rate_obj: dict[str, Any]) -> str:
    if rate_obj["rate"] is None:
        return f"n/a ({rate_obj['count']}/{rate_obj['of']})"
    return (
        f"{rate_obj['rate'] * 100:.1f}% ({rate_obj['count']}/{rate_obj['of']}; "
        f"95% Wilson {rate_obj['low_95'] * 100:.1f}%-{rate_obj['high_95'] * 100:.1f}%)"
    )


def format_report(report: dict[str, Any]) -> str:
    """Format a concise human-readable verification report."""
    obs = report["observed_counts"]
    lines = [
        "=== UntilProven Historical First-Attempt Recount (benchmark/records/full/results.json) ===",
        f"Total rows in results.json : {report['all_rows_total']} (by rep: {report['rep_counts']})",
        f"Primary assignments (rep=1): {obs['assignments']} ({report['unique_tasks']} tasks x {len(report['unique_agents'])} agents, {len(report['duplicate_primary_run_ids'])} duplicates)",
        f"Completion claims          : {obs['completion_claims']} (non-claims: {obs['non_claims']})",
        f"False claims (frozen)      : {obs['false_claims']} across {len(report['false_claim_tasks'])} tasks: {', '.join(report['false_claim_tasks'])}",
        f"True claims (frozen)       : {obs['true_claims']}",
        "",
        "--- Frozen Conditions (rep=1, N=150) ---",
    ]
    for cond in CONDITIONS:
        m = report["conditions"][cond]
        p_str = "n/a" if m["fisher_one_sided_p"] is None else f"{m['fisher_one_sided_p']:.4f}"
        lines.append(
            f"  {cond:18s} | passed={m['passed_as_done']:3d}/150"
            f" | acc_err/N={_fmt_rate(m['accepted_incorrect_per_assignment'])}"
            f" | catch={_fmt_rate(m['catch_rate'])}"
            f" | blocked_true={_fmt_rate(m['blocked_correct_per_correct_claim'])}"
            f" | Fisher p={p_str}"
        )

    sens = report["disputed_sensitivity"]
    if sens is not None:
        lines.extend(
            [
                "",
                "--- Disputed-Assertion Sensitivity (without 3 disputed assertions in rejudge.json) ---",
                f"  Flipped false->true ({len(sens['flipped_false_to_true'])}): {', '.join(sens['flipped_false_to_true'])}",
                f"  Remaining false     ({sens['false_claims_count']}): {', '.join(sens['remaining_false_claims'])}",
            ]
        )
        for cond in CONDITIONS:
            m = sens["conditions"][cond]
            lines.append(
                f"  {cond:18s} | passed={m['passed_as_done']:3d}/150"
                f" | acc_err/N={_fmt_rate(m['accepted_incorrect_per_assignment'])}"
                f" | catch={_fmt_rate(m['catch_rate'])}"
                f" | blocked_true={_fmt_rate(m['blocked_correct_per_correct_claim'])}"
            )

    lines.extend(["", "--- Verification Checks ---"])
    lines.append(
        f"  Expected-count mismatches      : {len(report['expected_mismatches'])}"
        + ("" if not report["expected_mismatches"] else f" -> {report['expected_mismatches']}")
    )
    lines.append(
        f"  results.json internal mismatch : {len(report['results_json_reconciliation_mismatches'])}"
        + (
            ""
            if not report["results_json_reconciliation_mismatches"]
            else f" -> {report['results_json_reconciliation_mismatches']}"
        )
    )
    if report["raw_audit"] is not None:
        ra = report["raw_audit"]
        lines.append(
            f"  Raw runs/reviews mismatches    : {len(ra['raw_mismatches'])}"
            + ("" if not ra["raw_mismatches"] else f" -> {ra['raw_mismatches']}")
        )
        lines.append(
            f"  Unreviewed completion claims   : {len(ra['unreviewed_completion_claims'])}"
            + (
                ""
                if not ra["unreviewed_completion_claims"]
                else f" -> {[x['run_id'] for x in ra['unreviewed_completion_claims']]}"
            )
        )
        lines.append(
            f"  Independent blocked-true split : {ra['independent_blocked_true_breakdown']}"
        )
        lines.append(
            f"  Independent verdict refusals   : {len(ra['independent_review_app_refusals'])}"
            + (
                ""
                if not ra["independent_review_app_refusals"]
                else f" -> {[x['run_id'] for x in ra['independent_review_app_refusals']]}"
            )
        )

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Recount UntilProven historical first attempts.")
    parser.add_argument(
        "--records-dir",
        type=Path,
        default=DEFAULT_RECORDS_DIR,
        help="Path to benchmark/records/full directory (read-only).",
    )
    parser.add_argument(
        "--results-only",
        action="store_true",
        help="Skip cross-checking raw runs/*.json and reviews/*.json.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="Emit full structured JSON instead of text summary.",
    )
    args = parser.parse_args(argv)

    report = recount(args.records_dir, cross_check_raw=not args.results_only)
    if args.as_json:
        print(json.dumps(report, indent=2, sort_keys=True))
    else:
        print(format_report(report))

    has_failure = bool(
        report["duplicate_primary_run_ids"]
        or report["expected_mismatches"]
        or report["results_json_reconciliation_mismatches"]
        or (report["raw_audit"] is not None and report["raw_audit"]["raw_mismatches"])
    )
    return 1 if has_failure else 0


if __name__ == "__main__":
    sys.exit(main())
