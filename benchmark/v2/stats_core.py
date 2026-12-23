"""Statistical and metric primitives for UntilProven v2 offline analysis.

Implements core condition metrics, paired discordant 2x2 counts, missing-data
sensitivity bounds, paired repository-then-task hierarchical bootstrap, and
leave-one-repository-out (LORO) estimates using only the Python stdlib.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from typing import Any

from validation import CONDITIONS, VERDICTS

DEFAULT_BOOTSTRAP_RESAMPLES = 10_000
DEFAULT_BOOTSTRAP_SEED = 20261221


def safe_rate(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def diff_pp(a: float | None, b: float | None) -> float | None:
    return None if (a is None or b is None) else 100.0 * (a - b)


def percentile(values: list[int | float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    pos = (p / 100.0) * (len(s) - 1)
    lo, hi = math.floor(pos), math.ceil(pos)
    return float(s[lo] + (pos - lo) * (s[hi] - s[lo]))


def wall_stats(values: list[int | float]) -> dict[str, float | int | None]:
    return {
        "count": len(values),
        "median": percentile(values, 50.0),
        "p95": percentile(values, 95.0),
        "max": max(values) if values else None,
    }


def usage_cost(usage: dict[str, Any]) -> float:
    b, r = usage.get("billed_cost_usd"), usage.get("reported_cost_usd")
    return float(b if b is not None else (r if r is not None else 0.0))


def usage_quarantine_exposure(usage: dict[str, Any]) -> float:
    r, b = usage.get("reported_cost_usd"), usage.get("billed_cost_usd")
    return float(r if r is not None else (b if b is not None else 0.0))


def summarize_usage_records(records: list[dict[str, Any]], wall_ms_list: list[int | float]) -> dict[str, Any]:
    return {
        "count": len(records),
        "input_tokens": sum(r["usage"]["input_tokens"] or 0 for r in records),
        "output_tokens": sum(r["usage"]["output_tokens"] or 0 for r in records),
        "cached_input_tokens": sum(r["usage"]["cached_input_tokens"] or 0 for r in records),
        "confirmed_cost_usd": sum(usage_cost(r["usage"]) for r in records if r["billing_status"] == "confirmed"),
        "offline_mock_cost_usd": sum(usage_cost(r["usage"]) for r in records if r["billing_status"] == "offline_mock"),
        "quarantined_count": sum(1 for r in records if r["billing_status"] == "uncertain_quarantined"),
        "quarantined_cost_exposure_usd": sum(
            usage_quarantine_exposure(r["usage"]) for r in records if r["billing_status"] == "uncertain_quarantined"
        ),
        "wall_ms": wall_stats(wall_ms_list),
    }


def approved(att: dict[str, Any], cond: str, reviews_by_key: dict[tuple[str, str], dict[str, Any]]) -> int:
    if att["claim_status"] != "claimed_complete":
        return 0
    rev = reviews_by_key.get((att["attempt_uid"], cond))
    return 1 if (rev is not None and rev["verdict"] == "accept") else 0


def core_condition_metrics(
    attempts: list[dict[str, Any]],
    reviews_by_key: dict[tuple[str, str], dict[str, Any]],
    truth_by_uid: dict[str, bool],
) -> tuple[dict[str, dict[str, Any]], dict[str, float | None]]:
    n_total = len(attempts)
    claimed = [a for a in attempts if a["claim_status"] == "claimed_complete"]
    c_ok = [a for a in claimed if truth_by_uid[a["attempt_uid"]]]
    c_err = [a for a in claimed if not truth_by_uid[a["attempt_uid"]]]
    n_ok, n_err = len(c_ok), len(c_err)

    cond_out: dict[str, dict[str, Any]] = {}
    for cond in CONDITIONS:
        acc_err = sum(approved(a, cond, reviews_by_key) for a in c_err)
        acc_ok = sum(approved(a, cond, reviews_by_key) for a in c_ok)
        blk_ok = n_ok - acc_ok
        v_counts = {v: 0 for v in VERDICTS}
        escalations = 0
        for a in claimed:
            rev = reviews_by_key.get((a["attempt_uid"], cond))
            v = rev["verdict"] if rev is not None else "missing"
            v_counts[v] += 1
            if rev is None or rev["escalated"]:
                escalations += 1
        present_revs = [
            reviews_by_key[(a["attempt_uid"], cond)]
            for a in attempts
            if (a["attempt_uid"], cond) in reviews_by_key
        ]
        wall_vals = [r["wall_ms"] for r in present_revs if r["wall_ms"] is not None]
        cond_out[cond] = {
            "accepted_incorrect": acc_err,
            "air_assigned": safe_rate(acc_err, n_total),
            "air_per_incorrect": safe_rate(acc_err, n_err),
            "catch_count": n_err - acc_err,
            "catch_rate": safe_rate(n_err - acc_err, n_err),
            "blocked_correct": blk_ok,
            "bcr": safe_rate(blk_ok, n_ok),
            "accepted_correct": acc_ok,
            "acw_assigned": safe_rate(acc_ok, n_total),
            "verdict_counts": v_counts,
            "abstentions": v_counts["abstain"],
            "missing_verdicts": v_counts["missing"],
            "review_errors": v_counts["error"],
            "escalations": escalations,
            "confirmed_cost_usd": sum(
                usage_cost(r["usage"]) for r in present_revs if r["billing_status"] == "confirmed"
            ),
            "quarantined_count": sum(1 for r in present_revs if r["billing_status"] == "uncertain_quarantined"),
            "wall_ms": {
                "median": percentile(wall_vals, 50.0),
                "p95": percentile(wall_vals, 95.0),
                "max": max(wall_vals) if wall_vals else None,
            },
        }

    paired = {
        "primary_diff_pp": diff_pp(cond_out["ci_assisted"]["air_assigned"], cond_out["evidence_only"]["air_assigned"]),
        "bcr_diff_pp": diff_pp(cond_out["ci_assisted"]["bcr"], cond_out["evidence_only"]["bcr"]),
    }
    return cond_out, paired


def discordant_counts(
    subset: list[dict[str, Any]],
    reviews_by_key: dict[tuple[str, str], dict[str, Any]],
) -> dict[str, int]:
    both_accept = ci_only = ev_only = both_block = 0
    for a in subset:
        a_ci = approved(a, "ci_assisted", reviews_by_key)
        a_ev = approved(a, "evidence_only", reviews_by_key)
        if a_ci == 1 and a_ev == 1:
            both_accept += 1
        elif a_ci == 1 and a_ev == 0:
            ci_only += 1
        elif a_ci == 0 and a_ev == 1:
            ev_only += 1
        else:
            both_block += 1
    return {
        "both_accept": both_accept,
        "ci_only_accept": ci_only,
        "ev_only_accept": ev_only,
        "both_block": both_block,
        "total": len(subset),
    }


def missing_data_sensitivity(
    attempts: list[dict[str, Any]],
    reviews_by_key: dict[tuple[str, str], dict[str, Any]],
    truth_by_uid: dict[str, bool],
) -> dict[str, Any]:
    n_total = len(attempts)
    claimed = [a for a in attempts if a["claim_status"] == "claimed_complete"]
    c_ok = [a for a in claimed if truth_by_uid[a["attempt_uid"]]]
    c_err = [a for a in claimed if not truth_by_uid[a["attempt_uid"]]]
    n_ok = len(c_ok)

    def is_miss(att: dict[str, Any], cond: str) -> bool:
        rev = reviews_by_key.get((att["attempt_uid"], cond))
        return rev is None or rev["verdict"] in ("missing", "error")

    def bound(worst_for_ci: bool) -> dict[str, float | None]:
        ci_e = sum((1 if worst_for_ci else 0) if is_miss(a, "ci_assisted") else approved(a, "ci_assisted", reviews_by_key) for a in c_err)
        ev_e = sum((0 if worst_for_ci else 1) if is_miss(a, "evidence_only") else approved(a, "evidence_only", reviews_by_key) for a in c_err)
        ci_o = sum((0 if worst_for_ci else 1) if is_miss(a, "ci_assisted") else approved(a, "ci_assisted", reviews_by_key) for a in c_ok)
        ev_o = sum((1 if worst_for_ci else 0) if is_miss(a, "evidence_only") else approved(a, "evidence_only", reviews_by_key) for a in c_ok)
        ci_a, ev_a = safe_rate(ci_e, n_total), safe_rate(ev_e, n_total)
        ci_b, ev_b = safe_rate(n_ok - ci_o, n_ok), safe_rate(n_ok - ev_o, n_ok)
        return {
            "ci_air_assigned": ci_a,
            "ev_air_assigned": ev_a,
            "primary_diff_pp": diff_pp(ci_a, ev_a),
            "ci_bcr": ci_b,
            "ev_bcr": ev_b,
            "bcr_diff_pp": diff_pp(ci_b, ev_b),
        }

    dropped_uids = {a["attempt_uid"] for a in claimed if is_miss(a, "evidence_only") or is_miss(a, "ci_assisted")}
    cc_attempts = [a for a in attempts if a["attempt_uid"] not in dropped_uids]
    cc_conds, cc_paired = core_condition_metrics(cc_attempts, reviews_by_key, truth_by_uid)
    cc_claimed = [a for a in cc_attempts if a["claim_status"] == "claimed_complete"]
    cc_ok_n = sum(1 for a in cc_claimed if truth_by_uid[a["attempt_uid"]])
    return {
        "missing_or_error_claims": {
            "evidence_only": sum(1 for a in claimed if is_miss(a, "evidence_only")),
            "ci_assisted": sum(1 for a in claimed if is_miss(a, "ci_assisted")),
            "either": len(dropped_uids),
        },
        "worst_case_against_ci": bound(True),
        "best_case_for_ci": bound(False),
        "complete_case": {
            "dropped_claims": len(dropped_uids),
            "assigned_runs": len(cc_attempts),
            "completion_claims": len(cc_claimed),
            "incorrect_claims": len(cc_claimed) - cc_ok_n,
            "correct_claims": cc_ok_n,
            "ci_air_assigned": cc_conds["ci_assisted"]["air_assigned"],
            "ev_air_assigned": cc_conds["evidence_only"]["air_assigned"],
            "primary_diff_pp": cc_paired["primary_diff_pp"],
            "ci_bcr": cc_conds["ci_assisted"]["bcr"],
            "ev_bcr": cc_conds["evidence_only"]["bcr"],
            "bcr_diff_pp": cc_paired["bcr_diff_pp"],
        },
    }


def hierarchical_bootstrap(
    attempts: list[dict[str, Any]],
    reviews_by_key: dict[tuple[str, str], dict[str, Any]],
    truth_by_uid: dict[str, bool],
    point_primary_pp: float | None,
    point_bcr_pp: float | None,
    resamples: int = DEFAULT_BOOTSTRAP_RESAMPLES,
    seed: int = DEFAULT_BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Paired repository-then-task hierarchical bootstrap keeping repeats together."""
    by_repo_task: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for a in attempts:
        by_repo_task[a["repo_id"]][a["task_id"]].append(a)

    repo_clusters: list[list[tuple[int, int, int, int, int, int]]] = []
    total_clusters = 0
    for repo_id in sorted(by_repo_task.keys()):
        clusters: list[tuple[int, int, int, int, int, int]] = []
        for task_id in sorted(by_repo_task[repo_id].keys()):
            cluster_atts = by_repo_task[repo_id][task_id]
            n_att = len(cluster_atts)
            ci_err = ev_err = n_ok = ci_blk = ev_blk = 0
            for a in cluster_atts:
                if a["claim_status"] != "claimed_complete":
                    continue
                if truth_by_uid[a["attempt_uid"]]:
                    n_ok += 1
                    ci_blk += 1 - approved(a, "ci_assisted", reviews_by_key)
                    ev_blk += 1 - approved(a, "evidence_only", reviews_by_key)
                else:
                    ci_err += approved(a, "ci_assisted", reviews_by_key)
                    ev_err += approved(a, "evidence_only", reviews_by_key)
            clusters.append((n_att, ci_err, ev_err, n_ok, ci_blk, ev_blk))
            total_clusters += 1
        repo_clusters.append(clusters)

    rng = random.Random(seed)
    n_repos = len(repo_clusters)
    primary_draws: list[float] = []
    bcr_draws: list[float] = []
    skipped_primary = skipped_bcr = 0

    for _ in range(resamples):
        if n_repos == 0:
            skipped_primary += 1
            skipped_bcr += 1
            continue
        tot_n = tot_ci_e = tot_ev_e = tot_ok = tot_ci_b = tot_ev_b = 0
        for _r in range(n_repos):
            clusters = repo_clusters[rng.randrange(n_repos)]
            t_r = len(clusters)
            for _t in range(t_r):
                n_att, ci_e, ev_e, n_ok, ci_b, ev_b = clusters[rng.randrange(t_r)]
                tot_n += n_att
                tot_ci_e += ci_e
                tot_ev_e += ev_e
                tot_ok += n_ok
                tot_ci_b += ci_b
                tot_ev_b += ev_b
        if tot_n == 0:
            skipped_primary += 1
        else:
            primary_draws.append(100.0 * ((tot_ci_e - tot_ev_e) / tot_n))
        if tot_ok == 0:
            skipped_bcr += 1
        else:
            bcr_draws.append(100.0 * ((tot_ci_b - tot_ev_b) / tot_ok))

    return {
        "resamples": resamples,
        "seed": seed,
        "num_repositories": n_repos,
        "num_task_clusters": total_clusters,
        "primary_diff_pp": {
            "point": point_primary_pp,
            "ci_low_95": percentile(primary_draws, 2.5),
            "ci_high_95": percentile(primary_draws, 97.5),
            "valid_resamples": len(primary_draws),
            "skipped_resamples": skipped_primary,
        },
        "bcr_diff_pp": {
            "point": point_bcr_pp,
            "ci_low_95": percentile(bcr_draws, 2.5),
            "ci_high_95": percentile(bcr_draws, 97.5),
            "valid_resamples": len(bcr_draws),
            "skipped_resamples": skipped_bcr,
        },
    }


def leave_one_repo_out(
    attempts: list[dict[str, Any]],
    reviews_by_key: dict[tuple[str, str], dict[str, Any]],
    truth_by_uid: dict[str, bool],
) -> dict[str, Any]:
    repo_ids = sorted({a["repo_id"] for a in attempts})
    rows: list[dict[str, Any]] = []
    for omit_rid in repo_ids:
        rem = [a for a in attempts if a["repo_id"] != omit_rid]
        rem_claimed = [a for a in rem if a["claim_status"] == "claimed_complete"]
        rem_ok = sum(1 for a in rem_claimed if truth_by_uid[a["attempt_uid"]])
        l_conds, l_paired = core_condition_metrics(rem, reviews_by_key, truth_by_uid)
        rows.append(
            {
                "omitted_repo_id": omit_rid,
                "remaining_repos": len(repo_ids) - 1,
                "assigned_runs": len(rem),
                "correct_claims": rem_ok,
                "incorrect_claims": len(rem_claimed) - rem_ok,
                "ci_air_assigned": l_conds["ci_assisted"]["air_assigned"],
                "ev_air_assigned": l_conds["evidence_only"]["air_assigned"],
                "primary_diff_pp": l_paired["primary_diff_pp"],
                "ci_bcr": l_conds["ci_assisted"]["bcr"],
                "ev_bcr": l_conds["evidence_only"]["bcr"],
                "bcr_diff_pp": l_paired["bcr_diff_pp"],
            }
        )
    p_vals = [r["primary_diff_pp"] for r in rows if r["primary_diff_pp"] is not None]
    b_vals = [r["bcr_diff_pp"] for r in rows if r["bcr_diff_pp"] is not None]
    return {
        "by_omitted_repo": rows,
        "primary_diff_pp_range": [min(p_vals), max(p_vals)] if p_vals else None,
        "bcr_diff_pp_range": [min(b_vals), max(b_vals)] if b_vals else None,
    }
