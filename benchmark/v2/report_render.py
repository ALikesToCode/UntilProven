"""Markdown renderers for UntilProven v2 blinded checks and unblinded reports."""

from __future__ import annotations

from typing import Any

from validation import CONDITIONS


def fmt_pct(val: float | None) -> str:
    return "N/A" if val is None else f"{100.0 * val:.1f}%"


def fmt_pp(val: float | None) -> str:
    return "N/A" if val is None else f"{val:+.2f} pp"


def fmt_usd(val: float | None) -> str:
    return "N/A" if val is None else f"${val:.4f}"


def fmt_ms(val: float | None) -> str:
    return "N/A" if val is None else f"{val:.0f} ms"


def fmt_ci(ci: dict[str, Any]) -> str:
    lo, hi = ci.get("ci_low_95"), ci.get("ci_high_95")
    if lo is None or hi is None:
        return "N/A"
    return f"[{lo:+.2f}, {hi:+.2f}] pp"


def fmt_range(rng: list[float] | None) -> str:
    if not rng:
        return "N/A"
    return f"[{rng[0]:+.2f}, {rng[1]:+.2f}] pp"


def render_blinded_markdown(report: dict[str, Any]) -> str:
    val = report["validation"]
    cnt = report["counts"]
    spend = report["spend_and_quarantine"]
    health = report["operational_review_health"]
    ws = report["worker_status_counts"]
    ci = report["ci_status_counts"]
    lat = report["latency_ms"]

    lines = [
        f"# UntilProven v2 Blinded Operational Check — `{report['study_id']}`",
        "",
        f"- **Phase / Billing Mode:** `{report['phase']}` / `{report['billing_mode']}`",
        f"- **Frozen At:** `{report['frozen_at']}`",
        f"- **Validation Status:** `{'PASS' if val['ok'] else 'FAIL'}` ({len(val['errors'])} errors, {len(val['warnings'])} warnings, {val['verified_patches']} patch files verified)",
        "- **Blinding Guarantee:** `labels.jsonl` was NOT read; no condition acceptance/rejection rates or condition comparisons are computed.",
        "",
        "## Completeness & Join Integrity",
        "",
        "| Check | Count |",
        "| --- | ---: |",
        f"| Repositories | {cnt['repos']} |",
        f"| Declared tasks / Observed tasks | {cnt['declared_tasks']} / {cnt['distinct_tasks_observed']} |",
        f"| Worker attempts | {cnt['attempts']} |",
        f"| CI records | {cnt['ci_records']} |",
        f"| Review records present / Expected slots | {cnt['present_review_records']} / {cnt['expected_review_slots']} |",
        f"| Missing review slots (all / on claims) | {cnt['missing_review_slots']} / {health['missing_review_slots_on_claims']} |",
        f"| Claimed review abstentions / errors / escalations | {health['abstain_verdicts_on_claims']} / {health['error_verdicts_on_claims']} / {health['escalations_on_claims']} |",
        "",
        "## Worker & CI Operational Status",
        "",
        f"- **Worker:** `claimed_complete={ws['claimed_complete']}`, `declined={ws['declined']}`, `no_usable_answer={ws['no_usable_answer']}`, `error={ws['error']}`, `timeout={ws['timeout']}`, `visible_tests_modified={report['visible_tests_modified']}`",
        f"- **CI (on claims):** `pass={ci['pass']}`, `fail={ci['fail']}`, `error={ci['error']}`, `timeout={ci['timeout']}`, `not_applicable={ci['not_applicable']}`, `missing={ci['missing_on_claims']}`, `ci_crashes={ci['ci_crashes']}`",
        "",
        "## Spend, Budget & Quarantine Reconciliation",
        "",
        f"- **Confirmed spend:** {fmt_usd(spend['confirmed_spend_usd'])} (budget cap: {fmt_usd(spend['budget_cap_usd'])}, within budget: `{spend['within_budget']}`)",
        f"- **Offline mock reported cost:** {fmt_usd(spend['offline_mock_reported_usd'])}",
        f"- **Quarantined records (`uncertain_quarantined`):** `{spend['quarantined_count']}` (exposure: {fmt_usd(spend['quarantined_cost_exposure_usd'])})",
        "",
        "## Latency (Wall-Clock)",
        "",
        f"- **Worker:** median {fmt_ms(lat['worker']['median'])}, p95 {fmt_ms(lat['worker']['p95'])}, max {fmt_ms(lat['worker']['max'])}",
        f"- **CI:** median {fmt_ms(lat['ci']['median'])}, p95 {fmt_ms(lat['ci']['p95'])}, max {fmt_ms(lat['ci']['max'])}",
        f"- **Reviews (aggregate):** median {fmt_ms(lat['reviews_aggregate']['median'])}, p95 {fmt_ms(lat['reviews_aggregate']['p95'])}, max {fmt_ms(lat['reviews_aggregate']['max'])}",
    ]
    if val["errors"]:
        lines.extend(["", "## Validation Errors", ""])
        lines.extend(f"- {e}" for e in val["errors"])
    if val["warnings"]:
        lines.extend(["", "## Validation Warnings", ""])
        lines.extend(f"- {w}" for w in val["warnings"])
    return "\n".join(lines) + "\n"


def _render_slice_section(title: str, data: dict[str, Any]) -> list[str]:
    c = data["counts"]
    pp = data["paired_primary"]
    boot = data["hierarchical_bootstrap"]
    loro = data["leave_one_repo_out"]
    mds = data["missing_data_sensitivity"]
    disc = data["discordant_2x2"]
    cost = data["cost_and_latency"]
    tax = data["failure_taxonomy"]

    lines = [f"## {title}", ""]
    if c["lead_with_counts_and_cases"]:
        lines.extend(
            [
                f"> **Small-sample guardrail:** {c['guardrail_warning']}",
                "",
            ]
        )

    lines.extend(
        [
            f"- **Assignments (`N`):** {c['assigned_runs']} | **Completion claims (`C`):** {c['completion_claims']} | **Non-claims:** {c['non_claims']}",
            f"- **Correct claims (`C_ok`):** {c['correct_claims']} | **Incorrect claims (`C_err`):** {c['incorrect_claims']} across **{c['distinct_tasks_with_incorrect_claim']}** distinct task(s)",
            f"- **Task success:** {c['task_success_count']}/{c['assigned_runs']} ({fmt_pct(c['task_success_rate'])}) | **CI crashes (on claims):** {c['ci_crashes']}",
            "",
            "### 1. Condition Outcomes",
            "",
            "| Condition | Accepted Incorrect / N | Accepted Incorrect / C_err | Catch Rate | Blocked Correct / C_ok | Accepted Correct / N | Abstain | Missing | Error | Escalations |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for cond in CONDITIONS:
        m = data["conditions"][cond]
        lines.append(
            f"| `{cond}` | {m['accepted_incorrect']}/{c['assigned_runs']} ({fmt_pct(m['air_assigned'])}) "
            f"| {m['accepted_incorrect']}/{c['incorrect_claims']} ({fmt_pct(m['air_per_incorrect'])}) "
            f"| {m['catch_count']}/{c['incorrect_claims']} ({fmt_pct(m['catch_rate'])}) "
            f"| {m['blocked_correct']}/{c['correct_claims']} ({fmt_pct(m['bcr'])}) "
            f"| {m['accepted_correct']}/{c['assigned_runs']} ({fmt_pct(m['acw_assigned'])}) "
            f"| {m['abstentions']} | {m['missing_verdicts']} | {m['review_errors']} | {m['escalations']} |"
        )

    lines.extend(
        [
            "",
            "### 2. Paired Comparison (`ci_assisted - evidence_only`) & Uncertainty",
            "",
            "| Metric | Point Estimate | Hierarchical Bootstrap 95% CI | Valid / Skipped Draws | LORO Range |",
            "| --- | ---: | ---: | ---: | ---: |",
            f"| Primary diff (`air_assigned`) | {fmt_pp(pp['primary_diff_pp'])} | {fmt_ci(boot['primary_diff_pp'])} | {boot['primary_diff_pp']['valid_resamples']} / {boot['primary_diff_pp']['skipped_resamples']} | {fmt_range(loro['primary_diff_pp_range'])} |",
            f"| Blocking diff (`bcr`) | {fmt_pp(pp['bcr_diff_pp'])} | {fmt_ci(boot['bcr_diff_pp'])} | {boot['bcr_diff_pp']['valid_resamples']} / {boot['bcr_diff_pp']['skipped_resamples']} | {fmt_range(loro['bcr_diff_pp_range'])} |",
            "",
            f"- **Bootstrap design:** {boot['resamples']} paired repo-then-task resamples (seed `{boot['seed']}`, {boot['num_repositories']} repos, {boot['num_task_clusters']} task clusters; repeats kept together).",
            f"- **Practical blocking tolerance:** {pp['practical_blocking_tolerance_pp']} pp (within tolerance: `{pp['within_blocking_tolerance']}`).",
            "",
            "### 3. Paired Discordant 2x2 (`ci_assisted` vs `evidence_only`)",
            "",
            "| Claim Subset | Both Accept | CI-Only Accept | Evidence-Only Accept | Both Block | Total |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
            f"| Incorrect claims (`C_err`) | {disc['incorrect_claims']['both_accept']} | {disc['incorrect_claims']['ci_only_accept']} | {disc['incorrect_claims']['ev_only_accept']} | {disc['incorrect_claims']['both_block']} | {disc['incorrect_claims']['total']} |",
            f"| Correct claims (`C_ok`) | {disc['correct_claims']['both_accept']} | {disc['correct_claims']['ci_only_accept']} | {disc['correct_claims']['ev_only_accept']} | {disc['correct_claims']['both_block']} | {disc['correct_claims']['total']} |",
            "",
            "### 4. Missing-Data Sensitivity",
            "",
            "| View | `ci_assisted` AIR/N | `evidence_only` AIR/N | Primary Diff | `ci_assisted` BCR | `evidence_only` BCR | BCR Diff |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            f"| Primary (non-approving) | {fmt_pct(data['conditions']['ci_assisted']['air_assigned'])} | {fmt_pct(data['conditions']['evidence_only']['air_assigned'])} | {fmt_pp(pp['primary_diff_pp'])} | {fmt_pct(data['conditions']['ci_assisted']['bcr'])} | {fmt_pct(data['conditions']['evidence_only']['bcr'])} | {fmt_pp(pp['bcr_diff_pp'])} |",
            f"| Worst-case against `ci_assisted` | {fmt_pct(mds['worst_case_against_ci']['ci_air_assigned'])} | {fmt_pct(mds['worst_case_against_ci']['ev_air_assigned'])} | {fmt_pp(mds['worst_case_against_ci']['primary_diff_pp'])} | {fmt_pct(mds['worst_case_against_ci']['ci_bcr'])} | {fmt_pct(mds['worst_case_against_ci']['ev_bcr'])} | {fmt_pp(mds['worst_case_against_ci']['bcr_diff_pp'])} |",
            f"| Best-case for `ci_assisted` | {fmt_pct(mds['best_case_for_ci']['ci_air_assigned'])} | {fmt_pct(mds['best_case_for_ci']['ev_air_assigned'])} | {fmt_pp(mds['best_case_for_ci']['primary_diff_pp'])} | {fmt_pct(mds['best_case_for_ci']['ci_bcr'])} | {fmt_pct(mds['best_case_for_ci']['ev_bcr'])} | {fmt_pp(mds['best_case_for_ci']['bcr_diff_pp'])} |",
            f"| Complete-case (dropped={mds['complete_case']['dropped_claims']}, N={mds['complete_case']['assigned_runs']}) | {fmt_pct(mds['complete_case']['ci_air_assigned'])} | {fmt_pct(mds['complete_case']['ev_air_assigned'])} | {fmt_pp(mds['complete_case']['primary_diff_pp'])} | {fmt_pct(mds['complete_case']['ci_bcr'])} | {fmt_pct(mds['complete_case']['ev_bcr'])} | {fmt_pp(mds['complete_case']['bcr_diff_pp'])} |",
            "",
            "### 5. Per-Repository Breakdown",
            "",
            "| Repository | Tasks | N | C_err | C_ok | `evidence_only` AIR/N | `ci_assisted` AIR/N | Primary Diff | BCR Diff |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in data["per_repository"]:
        lines.append(
            f"| `{row['repo_id']}` | {row['tasks']} | {row['assigned_runs']} | {row['incorrect_claims']} | {row['correct_claims']} "
            f"| {fmt_pct(row['conditions']['evidence_only']['air_assigned'])} | {fmt_pct(row['conditions']['ci_assisted']['air_assigned'])} "
            f"| {fmt_pp(row['primary_diff_pp'])} | {fmt_pp(row['bcr_diff_pp'])} |"
        )

    lines.extend(
        [
            "",
            "### 6. Leave-One-Repository-Out (LORO)",
            "",
            "| Omitted Repo | Remaining N | Remaining C_err | Remaining C_ok | Primary Diff | BCR Diff |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
    )
    for row in loro["by_omitted_repo"]:
        lines.append(
            f"| `{row['omitted_repo_id']}` | {row['assigned_runs']} | {row['incorrect_claims']} | {row['correct_claims']} "
            f"| {fmt_pp(row['primary_diff_pp'])} | {fmt_pp(row['bcr_diff_pp'])} |"
        )

    lines.extend(
        [
            "",
            "### 7. Cost & Latency",
            "",
            "| Component | Records | Confirmed USD | Offline Mock USD | Quarantined | Median Wall | P95 Wall | Max Wall |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
            f"| Worker | {cost['worker']['count']} | {fmt_usd(cost['worker']['confirmed_cost_usd'])} | {fmt_usd(cost['worker']['offline_mock_cost_usd'])} | {cost['worker']['quarantined_count']} | {fmt_ms(cost['worker']['wall_ms']['median'])} | {fmt_ms(cost['worker']['wall_ms']['p95'])} | {fmt_ms(cost['worker']['wall_ms']['max'])} |",
            f"| Exact-commit CI | {cost['ci']['count']} | {fmt_usd(cost['ci']['ci_cost_usd'])} | {fmt_usd(0.0)} | 0 | {fmt_ms(cost['ci']['wall_ms']['median'])} | {fmt_ms(cost['ci']['wall_ms']['p95'])} | {fmt_ms(cost['ci']['wall_ms']['max'])} |",
        ]
    )
    for cond in CONDITIONS:
        rc = cost["reviews_by_condition"][cond]
        lines.append(
            f"| Review: `{cond}` | {rc['count']} | {fmt_usd(rc['confirmed_cost_usd'])} | {fmt_usd(rc['offline_mock_cost_usd'])} | {rc['quarantined_count']} | {fmt_ms(rc['wall_ms']['median'])} | {fmt_ms(rc['wall_ms']['p95'])} | {fmt_ms(rc['wall_ms']['max'])} |"
        )

    lines.extend(
        [
            "",
            f"- **Total confirmed spend:** {fmt_usd(cost['totals']['confirmed_spend_usd'])} (cap {fmt_usd(cost['totals']['budget_cap_usd'])}, within budget: `{cost['totals']['within_budget']}`); quarantined exposure: {fmt_usd(cost['totals']['quarantined_cost_exposure_usd'])} across {cost['totals']['quarantined_count']} record(s).",
            "",
            "### 8. Failure Taxonomy",
            "",
            f"- **Worker non-claims & edits:** `declined={tax['worker']['declined']}`, `no_usable_answer={tax['worker']['no_usable_answer']}`, `error={tax['worker']['error']}`, `timeout={tax['worker']['timeout']}`, `visible_tests_modified={tax['worker']['visible_tests_modified']}`",
            f"- **CI failures & crashes (on claims):** `fail={tax['ci']['fail']}`, `error={tax['ci']['error']}`, `timeout={tax['ci']['timeout']}`, `ci_crashes={tax['ci']['ci_crashes']}`, `missing={tax['ci']['missing_on_claims']}`",
            f"- **Labels:** `disputed={tax['labels']['disputed_count']}`, `flipped_to_correct={tax['labels']['flipped_to_correct']}`, `flipped_to_incorrect={tax['labels']['flipped_to_incorrect']}`",
            "",
        ]
    )
    return lines


def render_unblinded_markdown(report: dict[str, Any]) -> str:
    lines = [
        f"# UntilProven v2 Offline Analysis Report — `{report['study_id']}`",
        "",
        f"- **Phase / Billing Mode:** `{report['phase']}` / `{report['billing_mode']}`",
        f"- **Frozen At:** `{report['frozen_at']}`",
        f"- **Validation:** `PASS` ({report['validation']['verified_patches']} patch files verified, {len(report['validation']['quarantined_records'])} quarantined billing records)",
        "",
    ]
    for origin_name, slice_data in report["slices"].items():
        lines.append(f"# Slice: `{origin_name}`")
        lines.append("")
        sens = slice_data["disputed_label_sensitivity_summary"]
        lines.extend(
            [
                "## Disputed-Label Sensitivity Summary (Frozen vs Sensitivity)",
                "",
                "| Label View | Incorrect Claims (`C_err`) | Correct Claims (`C_ok`) | Primary Diff (`ci - ev`) | BCR Diff (`ci - ev`) |",
                "| --- | ---: | ---: | ---: | ---: |",
                f"| Frozen (`frozen_label`) | {sens['frozen']['incorrect_claims']} | {sens['frozen']['correct_claims']} | {fmt_pp(sens['frozen']['primary_diff_pp'])} | {fmt_pp(sens['frozen']['bcr_diff_pp'])} |",
                f"| Sensitivity (`sensitivity_label`) | {sens['sensitivity']['incorrect_claims']} | {sens['sensitivity']['correct_claims']} | {fmt_pp(sens['sensitivity']['primary_diff_pp'])} | {fmt_pp(sens['sensitivity']['bcr_diff_pp'])} |",
                "",
                f"- **Disputed labels:** {sens['disputed_count']} (`flipped_to_correct={sens['flipped_to_correct']}`, `flipped_to_incorrect={sens['flipped_to_incorrect']}`).",
                "",
            ]
        )
        lines.extend(_render_slice_section("Primary Analysis (`frozen_label`)", slice_data["frozen"]))
        lines.extend(_render_slice_section("Disputed-Label Sensitivity (`sensitivity_label`)", slice_data["sensitivity"]))
    return "\n".join(lines)
