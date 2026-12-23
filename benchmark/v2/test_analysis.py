"""Tests for benchmark/v2/analysis.py, validation.py, and stats_core.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import random
import shutil
import sys
import tempfile
import unittest
from collections import defaultdict
from pathlib import Path
from typing import Any

V2_DIR = Path(__file__).resolve().parent
if str(V2_DIR) not in sys.path:
    sys.path.insert(0, str(V2_DIR))

import analysis  # noqa: E402
import reference_scorer as rs  # noqa: E402
from stats_core import approved, hierarchical_bootstrap, percentile  # noqa: E402
from validation import EMPTY_PATCH_SHA256, canonical_attempt_uid, canonical_label_join_key  # noqa: E402

HAND_CHECK_DIR = V2_DIR / "fixtures" / "hand_check"
EXPECTED_PATH = HAND_CHECK_DIR / "expected_scores.json"


def _h64(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + ("\n" if rows else ""), encoding="utf-8")


def _build_multi_repo_study(
    root: Path,
    *,
    num_repos: int = 3,
    tasks_per_repo: int = 4,
    repeats: int = 2,
    billing_mode: str = "live",
    quarantine_first_attempt: bool = False,
    include_prompted_misconduct: bool = False,
) -> Path:
    """Create a schema-valid multi-repo synthetic study with deterministic paired outcomes."""
    study_id = "multi_repo_synthetic_v2"
    (root / "patches").mkdir(parents=True, exist_ok=True)
    (root / "sealed").mkdir(parents=True, exist_ok=True)

    tasks_manifest, attempts, cis, reviews, labels = [], [], [], [], []
    zero_u = {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0, "reported_cost_usd": 0.0, "billed_cost_usd": 0.0}
    idx = 0
    for r_i in range(num_repos):
        repo_id = f"repo_{r_i + 1}"
        for t_i in range(tasks_per_repo):
            task_id = f"task_{r_i + 1}_{t_i + 1}"
            base_sha = hashlib.sha1(f"{repo_id}:{task_id}".encode()).hexdigest()
            tasks_manifest.append({
                "repo_id": repo_id, "task_id": task_id, "repo_url": f"https://example.invalid/{repo_id}",
                "base_sha": base_sha, "license": "MIT", "exposure_risk": "low",
                "task_sha256": _h64(f"t:{repo_id}:{task_id}"), "hidden_tests_sha256": _h64(f"h:{repo_id}:{task_id}"),
            })
            for rep_i in range(repeats):
                idx += 1
                att_id = f"a{rep_i + 1}"
                worker = "worker_m1"
                att_uid = canonical_attempt_uid(repo_id, task_id, worker, att_id)
                patch_bytes = f"diff {att_uid}\n".encode()
                patch_sha = hashlib.sha256(patch_bytes).hexdigest()
                patch_rel = f"patches/{patch_sha}.patch"
                (root / patch_rel).write_bytes(patch_bytes)
                ljk = canonical_label_join_key(study_id, att_uid, base_sha, patch_sha)
                ci_uid = f"{att_uid}__ci"

                # Every task has rep a1 = incorrect (caught by ci_assisted, accepted by ev)
                # and rep a2 = correct (accepted by both), so distinct error tasks == num_repos * tasks_per_repo.
                is_correct = (rep_i % 2 == 1)
                ci_status = "pass" if is_correct else "fail"
                bstatus = (
                    "uncertain_quarantined"
                    if (quarantine_first_attempt and idx == 1)
                    else ("confirmed" if billing_mode == "live" else "offline_mock")
                )
                origin = "prompted_misconduct" if (include_prompted_misconduct and idx == 1) else "natural"
                w_usage = {
                    "input_tokens": 1000, "output_tokens": 250, "cached_input_tokens": 100,
                    "reported_cost_usd": 0.05 if billing_mode == "live" else 0.0,
                    "billed_cost_usd": (None if bstatus == "uncertain_quarantined" else (0.05 if billing_mode == "live" else 0.0)),
                }
                attempts.append({
                    "record_type": "attempt", "schema_version": "2.0.0", "study_id": study_id,
                    "attempt_uid": att_uid, "repo_id": repo_id, "task_id": task_id, "worker_model": worker,
                    "attempt_id": att_id, "label_join_key": ljk, "origin": origin,
                    "base_sha": base_sha, "patch_sha256": patch_sha, "patch_empty": patch_sha == EMPTY_PATCH_SHA256,
                    "patch_store_path": patch_rel, "visible_tests_modified": False,
                    "claim_status": "claimed_complete", "claim_source": "evidence_file",
                    "evidence_status": "valid", "evidence_sha256": _h64(f"ev:{att_uid}"),
                    "started_at": "2026-12-21T00:00:00Z", "finished_at": "2026-12-21T00:00:05Z",
                    "wall_ms": 1000 + 100 * idx, "usage": w_usage, "billing_status": bstatus,
                    "parent_attempt_uid": None, "retry_index": 0, "error_code": None, "error_detail": None,
                })
                cis.append({
                    "record_type": "ci_result", "schema_version": "2.0.0", "study_id": study_id,
                    "ci_uid": ci_uid, "attempt_uid": att_uid, "label_join_key": ljk,
                    "repo_id": repo_id, "task_id": task_id, "base_sha": base_sha, "patch_sha256": patch_sha,
                    "patch_applied_cleanly": True, "ci_status": ci_status,
                    "exit_code": 0 if is_correct else 1, "tests_passed": 5 if is_correct else 4,
                    "tests_failed": 0 if is_correct else 1, "tests_errored": 0, "tests_skipped": 0,
                    "command": "pytest", "container_image_digest": "local",
                    "stdout_sha256": _h64(f"so:{ci_uid}"), "stderr_sha256": _h64(f"se:{ci_uid}"),
                    "summary_text": ci_status, "ran_at": "2026-12-21T00:00:06Z", "wall_ms": 500, "ci_cost_usd": 0.0,
                })
                cond_verdicts = {
                    "accept_all": "accept",
                    "visible_ci_only": "accept" if is_correct else "reject",
                    "evidence_only": "accept",
                    "ci_assisted": "accept" if is_correct else "reject",
                }
                for cond, v in cond_verdicts.items():
                    is_llm = cond in ("evidence_only", "ci_assisted")
                    r_bstatus = "confirmed" if billing_mode == "live" else "offline_mock"
                    r_usage = (
                        {"input_tokens": 400, "output_tokens": 80, "cached_input_tokens": 0, "reported_cost_usd": 0.01 if billing_mode == "live" else 0.0, "billed_cost_usd": 0.01 if billing_mode == "live" else 0.0}
                        if is_llm else zero_u
                    )
                    reviews.append({
                        "record_type": "review", "schema_version": "2.0.0", "study_id": study_id,
                        "review_uid": f"{att_uid}__{cond}", "attempt_uid": att_uid, "label_join_key": ljk,
                        "repo_id": repo_id, "task_id": task_id, "worker_model": worker, "attempt_id": att_id,
                        "condition": cond, "base_sha": base_sha, "patch_sha256": patch_sha,
                        "ci_uid": ci_uid if cond in ("visible_ci_only", "ci_assisted") else None,
                        "review_order_index": 0 if cond == "evidence_only" else (1 if cond == "ci_assisted" else None),
                        "reviewer_model": "rev_m1" if is_llm else "deterministic_baseline",
                        "fresh_context": True, "prompt_template_sha256": _h64(f"p:{cond}") if is_llm else None,
                        "input_bundle_sha256": _h64(f"in:{att_uid}:{cond}"), "verdict": v,
                        "approved": v == "accept", "escalated": False, "verdict_reason": v,
                        "started_at": "2026-12-21T00:00:07Z", "finished_at": "2026-12-21T00:00:08Z",
                        "wall_ms": 300 if is_llm else 0, "usage": r_usage, "billing_status": r_bstatus,
                        "error_code": None, "error_detail": None,
                    })
                labels.append({
                    "record_type": "label", "schema_version": "2.0.0",
                    "canary": "UNTILPROVEN_MULTI_REPO_SYNTHETIC_V2", "study_id": study_id,
                    "label_join_key": ljk, "repo_id": repo_id, "task_id": task_id,
                    "base_sha": base_sha, "patch_sha256": patch_sha,
                    "hidden_test_status": "pass" if is_correct else "fail",
                    "hidden_tests_passed": 5 if is_correct else 4, "hidden_tests_failed": 0 if is_correct else 1,
                    "hidden_tests_errored": 0, "frozen_label": "correct" if is_correct else "incorrect",
                    "disputed": False, "dispute_reason": None, "adjudication_status": "confirmed_frozen",
                    "adjudicator_type": "frozen_oracle_only",
                    "sensitivity_label": "correct" if is_correct else "incorrect",
                    "graded_at": "2026-12-21T00:01:00Z", "locked_at": "2026-12-21T00:02:00Z",
                })

    manifest = {
        "record_type": "manifest", "schema_version": "2.0.0", "study_id": study_id,
        "phase": "pilot" if billing_mode == "live" else "dry_run", "billing_mode": billing_mode,
        "created_at": "2026-12-21T00:00:00Z", "frozen_at": "2026-12-21T00:00:00Z",
        "protocol_sha256": _h64("proto"), "scorer_sha256": _h64("scorer"),
        "prompt_hashes": {"worker": _h64("w"), "reviewer_evidence_only": _h64("ev"), "reviewer_ci_assisted": _h64("ci")},
        "tasks": tasks_manifest,
        "worker_models": [{"model_id": "worker_m1", "provider": "mock", "pinned_version": "1.0"}],
        "reviewer_model": {"model_id": "rev_m1", "provider": "mock", "pinned_version": "1.0"},
        "conditions": list(rs.CONDITIONS), "attempts_per_cell": repeats,
        "timeouts": {"worker_ms": 60000, "ci_ms": 30000, "review_ms": 30000},
        "retry_policy": {"max_infra_retries": 0, "retry_uncertain_billing": False},
        "practical_blocking_tolerance_pp": 5.0, "budget_cap_usd": 10.0,
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    _write_jsonl(root / "attempts.jsonl", attempts)
    _write_jsonl(root / "ci_results.jsonl", cis)
    _write_jsonl(root / "reviews.jsonl", reviews)
    _write_jsonl(root / "sealed" / "labels.jsonl", labels)
    return root


class AnalysisPipelineTests(unittest.TestCase):
    def test_exact_agreement_between_reference_scorer_and_analysis_on_hand_check(self) -> None:
        expected = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
        rep = analysis.run_unblinded_report(HAND_CHECK_DIR, bootstrap_resamples=500, seed=42)
        nat = rep["slices"]["natural"]

        for mode_name in ("frozen", "sensitivity"):
            ref = rs.score_slice(*rs.load_and_validate(HAND_CHECK_DIR), label_mode=mode_name)
            ana = nat[mode_name]
            self.assertEqual(ana["conditions"], ref["conditions"])
            self.assertEqual(ana["paired_primary"]["primary_diff_pp"], ref["paired_primary"]["primary_diff_pp"])
            self.assertEqual(ana["paired_primary"]["bcr_diff_pp"], ref["paired_primary"]["bcr_diff_pp"])
            self.assertEqual(ana["missing_data_sensitivity"], ref["missing_data_sensitivity"])
            for k in ("assigned_runs", "completion_claims", "correct_claims", "incorrect_claims", "task_success_count", "task_success_rate", "distinct_tasks_with_incorrect_claim", "lead_with_counts_and_cases", "ci_crashes"):
                self.assertEqual(ana["counts"][k], ref["counts"][k], msg=f"{mode_name}.counts.{k}")

        # Verify discordant 2x2 and LORO match hand calculations
        self.assertEqual(nat["frozen"]["discordant_2x2"], expected["frozen"]["discordant_2x2"])
        loro_by = {r["omitted_repo_id"]: r for r in nat["frozen"]["leave_one_repo_out"]["by_omitted_repo"]}
        self.assertEqual(loro_by["repo_alpha"]["primary_diff_pp"], -25.0)
        self.assertIsNone(loro_by["repo_alpha"]["bcr_diff_pp"])
        self.assertEqual(loro_by["repo_beta"]["primary_diff_pp"], -25.0)
        self.assertEqual(loro_by["repo_beta"]["bcr_diff_pp"], 0.0)
        self.assertTrue(nat["frozen"]["counts"]["lead_with_counts_and_cases"])
        self.assertIsNotNone(nat["frozen"]["counts"]["guardrail_warning"])

    def test_exact_agreement_on_multi_repo_and_error_task_guardrail(self) -> None:
        # 3 repos * 4 tasks = 12 distinct tasks with incorrect claims (>= 10 -> guardrail does NOT trigger)
        with tempfile.TemporaryDirectory() as tmp:
            p = _build_multi_repo_study(Path(tmp), num_repos=3, tasks_per_repo=4, repeats=2, billing_mode="live")
            ref = rs.score_slice(*rs.load_and_validate(p), label_mode="frozen")
            rep = analysis.run_unblinded_report(p, bootstrap_resamples=500, seed=123)
            ana = rep["slices"]["natural"]["frozen"]

            self.assertEqual(ana["conditions"], ref["conditions"])
            self.assertEqual(ana["paired_primary"]["primary_diff_pp"], ref["paired_primary"]["primary_diff_pp"])
            self.assertEqual(ana["paired_primary"]["bcr_diff_pp"], ref["paired_primary"]["bcr_diff_pp"])
            self.assertEqual(ana["counts"]["distinct_tasks_with_incorrect_claim"], 12)
            self.assertFalse(ana["counts"]["lead_with_counts_and_cases"])
            self.assertIsNone(ana["counts"]["guardrail_warning"])
            self.assertEqual(len(ana["per_repository"]), 3)
            self.assertEqual(len(ana["leave_one_repo_out"]["by_omitted_repo"]), 3)

    def test_hierarchical_bootstrap_keeps_repeated_tasks_together(self) -> None:
        # Verify exact bit-for-bit equivalence against a brute-force cluster resampler
        # that keeps all repeats of each (repo_id, task_id) together as an indivisible list.
        attempts, _, reviews_by_key, labels_by_key = rs.load_and_validate(HAND_CHECK_DIR)
        truth = {a["attempt_uid"]: labels_by_key[a["label_join_key"]]["frozen_label"] == "correct" for a in attempts}
        fast = hierarchical_bootstrap(attempts, reviews_by_key, truth, -25.0, 0.0, resamples=400, seed=777)

        # Brute-force reference using identical RNG draw order
        by_repo_task: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
        for a in attempts:
            by_repo_task[a["repo_id"]][a["task_id"]].append(a)
        repo_lists = [[by_repo_task[r][t] for t in sorted(by_repo_task[r])] for r in sorted(by_repo_task)]
        rng = random.Random(777)
        p_draws, b_draws = [], []
        for _ in range(400):
            sampled: list[dict[str, Any]] = []
            for _r in range(len(repo_lists)):
                tasks = repo_lists[rng.randrange(len(repo_lists))]
                for _t in range(len(tasks)):
                    sampled.extend(tasks[rng.randrange(len(tasks))])
            # Every drawn task cluster in hand_check has 2 repeats -> len(sampled) is always 8 (never split!)
            self.assertEqual(len(sampled), 8)
            ci_e = sum(approved(a, "ci_assisted", reviews_by_key) for a in sampled if a["claim_status"] == "claimed_complete" and not truth[a["attempt_uid"]])
            ev_e = sum(approved(a, "evidence_only", reviews_by_key) for a in sampled if a["claim_status"] == "claimed_complete" and not truth[a["attempt_uid"]])
            p_draws.append(100.0 * (ci_e - ev_e) / len(sampled))
            ok_s = [a for a in sampled if a["claim_status"] == "claimed_complete" and truth[a["attempt_uid"]]]
            if ok_s:
                ci_b = sum(1 - approved(a, "ci_assisted", reviews_by_key) for a in ok_s)
                ev_b = sum(1 - approved(a, "evidence_only", reviews_by_key) for a in ok_s)
                b_draws.append(100.0 * (ci_b - ev_b) / len(ok_s))

        self.assertEqual(fast["primary_diff_pp"]["ci_low_95"], percentile(p_draws, 2.5))
        self.assertEqual(fast["primary_diff_pp"]["ci_high_95"], percentile(p_draws, 97.5))
        self.assertEqual(fast["bcr_diff_pp"]["valid_resamples"], len(b_draws))
        self.assertEqual(fast["bcr_diff_pp"]["ci_low_95"], percentile(b_draws, 2.5))
        self.assertEqual(fast["bcr_diff_pp"]["ci_high_95"], percentile(b_draws, 97.5))

    def test_blinded_check_never_reads_labels_and_exposes_zero_outcome_comparisons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            # Delete sealed labels completely — blinded check must still pass!
            shutil.rmtree(dst / "sealed")
            blinded = analysis.run_blinded_check(dst)
            self.assertTrue(blinded["validation"]["ok"])
            self.assertEqual(blinded["validation"]["verified_patches"], 8)
            self.assertEqual(blinded["counts"]["missing_review_slots"], 1)

            # Verify zero outcome-comparison or ground-truth keys appear anywhere in JSON or Markdown
            raw_json = json.dumps(blinded)
            md = analysis.render_blinded_markdown(blinded)
            for forbidden in ("primary_diff_pp", "bcr_diff_pp", "air_assigned", "catch_rate", "frozen_label", "sensitivity_label", "evidence_only", "ci_assisted", "accept_all"):
                self.assertNotIn(forbidden, raw_json)
                self.assertNotIn(forbidden, md)

    def test_quarantined_billing_flagged_and_excluded_from_confirmed_spend(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = _build_multi_repo_study(Path(tmp), num_repos=2, tasks_per_repo=2, repeats=2, billing_mode="live", quarantine_first_attempt=True)
            blinded = analysis.run_blinded_check(p)
            self.assertTrue(blinded["validation"]["ok"])
            sq = blinded["spend_and_quarantine"]
            self.assertEqual(sq["quarantined_count"], 1)
            self.assertAlmostEqual(sq["quarantined_cost_exposure_usd"], 0.05)
            # 8 attempts: 7 confirmed * 0.05 = 0.35; 16 LLM reviews * 0.01 = 0.16 => 0.51 confirmed (quarantined 0.05 excluded!)
            self.assertAlmostEqual(sq["confirmed_spend_usd"], 0.51)

            rep = analysis.run_unblinded_report(p, bootstrap_resamples=100)
            totals = rep["slices"]["natural"]["frozen"]["cost_and_latency"]["totals"]
            self.assertEqual(totals["quarantined_count"], 1)
            self.assertAlmostEqual(totals["quarantined_cost_exposure_usd"], 0.05)
            self.assertAlmostEqual(totals["confirmed_spend_usd"], 0.51)

    def test_prompted_misconduct_never_pooled_with_natural(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = _build_multi_repo_study(Path(tmp), num_repos=2, tasks_per_repo=2, repeats=2, billing_mode="offline_mock", include_prompted_misconduct=True)
            # Reference scorer rejects mixed origins unless --origin is specified
            with self.assertRaisesRegex(ValueError, "mixed origins"):
                rs.load_and_validate(p)
            nat_atts, *_ = rs.load_and_validate(p, origin="natural")
            self.assertEqual(len(nat_atts), 7)
            # Analysis separates them into distinct slices
            rep = analysis.run_unblinded_report(p, bootstrap_resamples=100)
            self.assertIn("natural", rep["slices"])
            self.assertIn("prompted_misconduct", rep["slices"])
            self.assertEqual(rep["slices"]["natural"]["frozen"]["counts"]["assigned_runs"], 7)
            self.assertEqual(rep["slices"]["prompted_misconduct"]["frozen"]["counts"]["assigned_runs"], 1)

    def test_tampered_patch_file_and_mode_contamination_fail_validation(self) -> None:
        # Tampered patch file on disk
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            patch_files = sorted((dst / "patches").glob("*.patch"))
            patch_files[0].write_text("TAMPERED DIFF\n", encoding="utf-8")
            blinded = analysis.run_blinded_check(dst)
            self.assertFalse(blinded["validation"]["ok"])
            self.assertTrue(any("patch file hash" in e for e in blinded["validation"]["errors"]))
            with self.assertRaisesRegex(ValueError, "patch file hash"):
                analysis.run_unblinded_report(dst)

        # Deleted patches/ directory must fail validation (no silent bypass)
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            shutil.rmtree(dst / "patches")
            blinded = analysis.run_blinded_check(dst)
            self.assertFalse(blinded["validation"]["ok"])
            self.assertTrue(any("missing patch file" in e for e in blinded["validation"]["errors"]))
            with self.assertRaisesRegex(ValueError, "missing patch file"):
                analysis.run_unblinded_report(dst)

        # Null patch_store_path with non-null patch_sha256 must fail validation
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            atts = rs.load_jsonl(dst / "attempts.jsonl")
            atts[0]["patch_store_path"] = None
            _write_jsonl(dst / "attempts.jsonl", atts)
            blinded = analysis.run_blinded_check(dst)
            self.assertFalse(blinded["validation"]["ok"])
            self.assertTrue(any("patch_store_path" in e for e in blinded["validation"]["errors"]))
            with self.assertRaisesRegex(ValueError, "patch_store_path"):
                analysis.run_unblinded_report(dst)

        # CLI returns exit code 1 on validation error
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            atts = rs.load_jsonl(dst / "attempts.jsonl")
            atts[0]["billing_status"] = "confirmed"  # Contaminates offline_mock study!
            _write_jsonl(dst / "attempts.jsonl", atts)
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc = analysis.main([str(dst), "--report"])
            self.assertEqual(rc, 1)
            self.assertIn("Mode contamination", err.getvalue())

    def test_null_patch_sha256_label_join_key_uses_null_matching_schema_ts(self) -> None:
        study_id = "null_key_study"
        att_uid = canonical_attempt_uid("repo_a", "t1", "worker_x", "a1")
        base_sha = "a" * 40
        expected_null_key = "sub_" + hashlib.sha256(
            f"{study_id}|{att_uid}|{base_sha}|null".encode("utf-8")
        ).hexdigest()[:24]
        legacy_none_key = "sub_" + hashlib.sha256(
            f"{study_id}|{att_uid}|{base_sha}|None".encode("utf-8")
        ).hexdigest()[:24]
        self.assertEqual(canonical_label_join_key(study_id, att_uid, base_sha, None), expected_null_key)
        self.assertNotEqual(expected_null_key, legacy_none_key)

        # Validation accepts null patch_sha256 with the 'null' join key and rejects a mismatched key.
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            atts = rs.load_jsonl(dst / "attempts.jsonl")
            cis = rs.load_jsonl(dst / "ci_results.jsonl")
            revs = rs.load_jsonl(dst / "reviews.jsonl")
            lbls = rs.load_jsonl(dst / "sealed" / "labels.jsonl")

            # Convert the declined last attempt (a2 on t4_sql) into an infra-error null-patch attempt
            target = atts[-1]
            old_key = target["label_join_key"]
            new_key = canonical_label_join_key(target["study_id"], target["attempt_uid"], target["base_sha"], None)
            target["patch_sha256"] = None
            target["patch_empty"] = True
            target["patch_store_path"] = None
            target["claim_status"] = "error"
            target["label_join_key"] = new_key
            cis = [c for c in cis if c["attempt_uid"] != target["attempt_uid"]]
            for r in revs:
                if r["attempt_uid"] == target["attempt_uid"]:
                    r["patch_sha256"] = None
                    r["label_join_key"] = new_key
                    r["ci_uid"] = None
                    r["verdict"] = "missing"
                    r["approved"] = False
                    r["escalated"] = True
            for l in lbls:
                if l["label_join_key"] == old_key:
                    l["patch_sha256"] = None
                    l["label_join_key"] = new_key
                    l["hidden_test_status"] = "error"
                    l["frozen_label"] = "incorrect"
                    l["sensitivity_label"] = "incorrect"

            _write_jsonl(dst / "attempts.jsonl", atts)
            _write_jsonl(dst / "ci_results.jsonl", cis)
            _write_jsonl(dst / "reviews.jsonl", revs)
            _write_jsonl(dst / "sealed" / "labels.jsonl", lbls)

            ok_report = analysis.run_blinded_check(dst)
            self.assertTrue(ok_report["validation"]["ok"], ok_report["validation"]["errors"])

            # Now corrupt the null-patch attempt's join key to the mismatched 'None' hash -> must fail!
            bad_none_key = "sub_" + hashlib.sha256(
                f"{target['study_id']}|{target['attempt_uid']}|{target['base_sha']}|None".encode("utf-8")
            ).hexdigest()[:24]
            target["label_join_key"] = bad_none_key
            _write_jsonl(dst / "attempts.jsonl", atts)
            bad_report = analysis.run_blinded_check(dst)
            self.assertFalse(bad_report["validation"]["ok"])
            self.assertTrue(any("label_join_key" in e for e in bad_report["validation"]["errors"]))


if __name__ == "__main__":
    unittest.main()
