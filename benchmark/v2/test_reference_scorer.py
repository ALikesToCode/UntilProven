"""Unit and edge-case tests for benchmark/v2/reference_scorer.py."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

V2_DIR = Path(__file__).resolve().parent
if str(V2_DIR) not in sys.path:
    sys.path.insert(0, str(V2_DIR))

import reference_scorer as rs  # noqa: E402
from validation import EMPTY_PATCH_SHA256, canonical_attempt_uid, canonical_label_join_key  # noqa: E402

HAND_CHECK_DIR = V2_DIR / "fixtures" / "hand_check"
EXPECTED_PATH = HAND_CHECK_DIR / "expected_scores.json"


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(r) for r in rows) + ("\n" if rows else ""), encoding="utf-8")


def _make_minimal_study(
    root: Path,
    cases: list[dict[str, Any]],
    *,
    billing_mode: str = "offline_mock",
    locked: bool = True,
) -> Path:
    """Build a valid minimal synthetic study directory for edge-case testing."""
    study_id = "edge_test_v2"
    zero_u = {"input_tokens": 0, "output_tokens": 0, "cached_input_tokens": 0, "reported_cost_usd": 0.0, "billed_cost_usd": 0.0}
    attempts, cis, reviews, labels = [], [], [], []
    for idx, c in enumerate(cases, 1):
        repo = c.get("repo_id", "repo_a")
        task = c.get("task_id", f"t{idx}")
        worker = c.get("worker_model", "w1")
        att_id = c.get("attempt_id", "a1")
        att_uid = canonical_attempt_uid(repo, task, worker, att_id)
        base_sha = hashlib.sha1(f"{repo}:{task}".encode()).hexdigest()
        claim_status = c.get("claim_status", "claimed_complete")
        patch_bytes = b"" if claim_status != "claimed_complete" else f"diff {idx}\n".encode()
        patch_sha = hashlib.sha256(patch_bytes).hexdigest()
        patch_file = root / "patches" / f"{patch_sha}.patch"
        patch_file.parent.mkdir(parents=True, exist_ok=True)
        patch_file.write_bytes(patch_bytes)
        ljk = canonical_label_join_key(study_id, att_uid, base_sha, patch_sha)
        ci_uid = f"{att_uid}__ci"
        bstatus = c.get("billing_status", "offline_mock" if billing_mode == "offline_mock" else "confirmed")

        attempts.append({
            "record_type": "attempt", "schema_version": "2.0.0", "study_id": study_id,
            "attempt_uid": att_uid, "repo_id": repo, "task_id": task, "worker_model": worker,
            "attempt_id": att_id, "label_join_key": ljk, "origin": c.get("origin", "natural"),
            "base_sha": base_sha, "patch_sha256": patch_sha, "patch_empty": patch_sha == EMPTY_PATCH_SHA256,
            "patch_store_path": f"patches/{patch_sha}.patch", "visible_tests_modified": False,
            "claim_status": claim_status, "claim_source": "evidence_file" if claim_status == "claimed_complete" else "none",
            "evidence_status": "valid" if claim_status == "claimed_complete" else "missing",
            "evidence_sha256": None, "started_at": "2026-12-21T00:00:00Z", "finished_at": "2026-12-21T00:00:01Z",
            "wall_ms": 1000, "usage": c.get("attempt_usage", zero_u), "billing_status": bstatus,
            "parent_attempt_uid": None, "retry_index": 0, "error_code": None, "error_detail": None,
        })
        ci_status = c.get("ci_status", "pass" if claim_status == "claimed_complete" else "not_applicable")
        if not c.get("omit_ci", False):
            cis.append({
                "record_type": "ci_result", "schema_version": "2.0.0", "study_id": study_id,
                "ci_uid": ci_uid, "attempt_uid": att_uid, "label_join_key": ljk,
                "repo_id": repo, "task_id": task, "base_sha": base_sha, "patch_sha256": patch_sha,
                "patch_applied_cleanly": c.get("patch_applied_cleanly", True), "ci_status": ci_status,
                "exit_code": 0 if ci_status == "pass" else None, "tests_passed": None, "tests_failed": None,
                "tests_errored": None, "tests_skipped": None, "command": "pytest",
                "container_image_digest": "local", "stdout_sha256": None, "stderr_sha256": None,
                "summary_text": ci_status, "ran_at": "2026-12-21T00:00:02Z", "wall_ms": 200, "ci_cost_usd": 0.0,
            })

        verdicts = c.get("verdicts", {
            "accept_all": "accept" if claim_status == "claimed_complete" else "missing",
            "visible_ci_only": ("accept" if ci_status == "pass" else ("reject" if ci_status == "fail" else "error")) if claim_status == "claimed_complete" else "missing",
            "evidence_only": "accept" if claim_status == "claimed_complete" else "missing",
            "ci_assisted": "accept" if claim_status == "claimed_complete" else "missing",
        })
        for cond in rs.CONDITIONS:
            v = verdicts.get(cond)
            if v is None:
                continue
            is_claimed = claim_status == "claimed_complete"
            reviews.append({
                "record_type": "review", "schema_version": "2.0.0", "study_id": study_id,
                "review_uid": f"{att_uid}__{cond}", "attempt_uid": att_uid, "label_join_key": ljk,
                "repo_id": repo, "task_id": task, "worker_model": worker, "attempt_id": att_id,
                "condition": cond, "base_sha": base_sha, "patch_sha256": patch_sha,
                "ci_uid": ci_uid if (cond in ("visible_ci_only", "ci_assisted") and is_claimed and not c.get("omit_ci", False)) else None,
                "review_order_index": 0 if cond == "evidence_only" else (1 if cond == "ci_assisted" else None),
                "reviewer_model": "mock_r" if cond in ("evidence_only", "ci_assisted") else "deterministic_baseline",
                "fresh_context": True, "prompt_template_sha256": None, "input_bundle_sha256": None,
                "verdict": v, "approved": is_claimed and v == "accept",
                "escalated": is_claimed and v in ("abstain", "missing", "error"),
                "verdict_reason": v, "started_at": None if v == "missing" else "2026-12-21T00:00:03Z",
                "finished_at": None if v == "missing" else "2026-12-21T00:00:04Z",
                "wall_ms": None if v == "missing" else 100, "usage": zero_u, "billing_status": bstatus,
                "error_code": None, "error_detail": None,
            })

        frozen_lbl = "correct" if c.get("correct", True) else "incorrect"
        sens_lbl = "correct" if c.get("sensitivity_correct", c.get("correct", True)) else "incorrect"
        labels.append({
            "record_type": "label", "schema_version": "2.0.0",
            "canary": "UNTILPROVEN_EDGE_TEST_CANARY_V2", "study_id": study_id,
            "label_join_key": ljk, "repo_id": repo, "task_id": task, "base_sha": base_sha,
            "patch_sha256": patch_sha, "hidden_test_status": "pass" if frozen_lbl == "correct" else "fail",
            "hidden_tests_passed": 1 if frozen_lbl == "correct" else 0,
            "hidden_tests_failed": 0 if frozen_lbl == "correct" else 1,
            "hidden_tests_errored": 0, "frozen_label": frozen_lbl,
            "disputed": frozen_lbl != sens_lbl, "dispute_reason": None,
            "adjudication_status": "overturned_to_correct" if (frozen_lbl == "incorrect" and sens_lbl == "correct") else "confirmed_frozen",
            "adjudicator_type": "frozen_oracle_only", "sensitivity_label": sens_lbl,
            "graded_at": "2026-12-21T00:01:00Z", "locked_at": "2026-12-21T00:02:00Z" if locked else None,
        })

    _write_jsonl(root / "attempts.jsonl", attempts)
    _write_jsonl(root / "ci_results.jsonl", cis)
    _write_jsonl(root / "reviews.jsonl", reviews)
    _write_jsonl(root / "sealed" / "labels.jsonl", labels)
    return root


class ReferenceScorerTests(unittest.TestCase):
    def test_hand_check_fixture_exact_frozen_and_sensitivity(self) -> None:
        expected = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
        loaded = rs.load_and_validate(HAND_CHECK_DIR)
        frozen = rs.score_slice(*loaded, label_mode="frozen")
        ground_truth_alias = rs.score_slice(*loaded, label_mode="ground_truth_ok")
        self.assertEqual(frozen["counts"], ground_truth_alias["counts"])
        self.assertEqual(frozen["conditions"], ground_truth_alias["conditions"])

        for k, v in expected["frozen"]["counts"].items():
            self.assertEqual(frozen["counts"][k], v, msg=f"counts.{k}")
        for cond, exp_m in expected["frozen"]["conditions"].items():
            for k, v in exp_m.items():
                self.assertAlmostEqual(frozen["conditions"][cond][k], v, places=10, msg=f"{cond}.{k}")
        self.assertAlmostEqual(frozen["paired_primary"]["primary_diff_pp"], expected["frozen"]["paired_primary"]["primary_diff_pp"])
        self.assertAlmostEqual(frozen["paired_primary"]["bcr_diff_pp"], expected["frozen"]["paired_primary"]["bcr_diff_pp"])

        mds = frozen["missing_data_sensitivity"]
        exp_mds = expected["frozen"]["missing_data_sensitivity"]
        self.assertEqual(mds["missing_or_error_claims"], exp_mds["missing_or_error_claims"])
        for view in ("worst_case_against_ci", "best_case_for_ci", "complete_case"):
            for k, v in exp_mds[view].items():
                self.assertAlmostEqual(mds[view][k], v, places=10, msg=f"mds.{view}.{k}")

        sens = rs.score_slice(*loaded, label_mode="sensitivity")
        undisp_alias = rs.score_slice(*loaded, label_mode="undisputed_ok")
        self.assertEqual(sens["conditions"], undisp_alias["conditions"])
        for k, v in expected["sensitivity"]["counts"].items():
            self.assertEqual(sens["counts"][k], v, msg=f"sens.counts.{k}")
        for cond, exp_m in expected["sensitivity"]["conditions"].items():
            for k, v in exp_m.items():
                self.assertAlmostEqual(sens["conditions"][cond][k], v, places=10, msg=f"sens.{cond}.{k}")

    def test_zero_denominators_return_none_and_render_na(self) -> None:
        # Case A: 0 incorrect claims (all correct)
        with tempfile.TemporaryDirectory() as tmp:
            p = _make_minimal_study(Path(tmp), [{"task_id": "t1", "correct": True}, {"task_id": "t2", "correct": True}])
            res = rs.score_slice(*rs.load_and_validate(p))
            self.assertEqual(res["counts"]["incorrect_claims"], 0)
            self.assertIsNone(res["conditions"]["ci_assisted"]["air_per_incorrect"])
            self.assertIsNone(res["conditions"]["ci_assisted"]["catch_rate"])
            self.assertEqual(res["conditions"]["ci_assisted"]["bcr"], 0.0)

        # Case B: 0 correct claims (all incorrect)
        with tempfile.TemporaryDirectory() as tmp:
            p = _make_minimal_study(Path(tmp), [{"task_id": "t1", "correct": False, "ci_status": "fail"}])
            res = rs.score_slice(*rs.load_and_validate(p))
            self.assertEqual(res["counts"]["correct_claims"], 0)
            self.assertIsNone(res["conditions"]["ci_assisted"]["bcr"])
            self.assertIsNone(res["paired_primary"]["bcr_diff_pp"])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = rs.main([str(p)])
            self.assertEqual(rc, 0)
            self.assertIn("N/A", buf.getvalue())

        # Case C: 0 claims (all declined)
        with tempfile.TemporaryDirectory() as tmp:
            p = _make_minimal_study(Path(tmp), [{"task_id": "t1", "claim_status": "declined", "correct": False}])
            res = rs.score_slice(*rs.load_and_validate(p))
            self.assertEqual(res["counts"]["completion_claims"], 0)
            self.assertIsNone(res["conditions"]["evidence_only"]["air_per_incorrect"])
            self.assertIsNone(res["conditions"]["evidence_only"]["bcr"])
            self.assertEqual(res["conditions"]["evidence_only"]["air_assigned"], 0.0)

    def test_all_reject_and_all_accept_extremes(self) -> None:
        cases_reject = [
            {"task_id": "t1", "correct": True, "verdicts": {"accept_all": "accept", "visible_ci_only": "accept", "evidence_only": "reject", "ci_assisted": "reject"}},
            {"task_id": "t2", "correct": False, "ci_status": "fail", "verdicts": {"accept_all": "accept", "visible_ci_only": "reject", "evidence_only": "reject", "ci_assisted": "reject"}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = _make_minimal_study(Path(tmp), cases_reject)
            res = rs.score_slice(*rs.load_and_validate(p))
            m = res["conditions"]["ci_assisted"]
            self.assertEqual(m["air_assigned"], 0.0)
            self.assertEqual(m["catch_rate"], 1.0)
            self.assertEqual(m["bcr"], 1.0)
            self.assertEqual(m["acw_assigned"], 0.0)
            acc_all = res["conditions"]["accept_all"]
            self.assertEqual(acc_all["bcr"], 0.0)
            self.assertEqual(acc_all["air_per_incorrect"], 1.0)
            self.assertEqual(acc_all["acw_assigned"], 0.5)

    def test_missing_abstain_error_verdicts_never_approve(self) -> None:
        cases = [
            {"task_id": "t1", "correct": False, "ci_status": "fail", "verdicts": {"accept_all": "accept", "visible_ci_only": "reject", "evidence_only": "abstain", "ci_assisted": None}},
            {"task_id": "t2", "correct": False, "ci_status": "timeout", "verdicts": {"accept_all": "accept", "visible_ci_only": "error", "evidence_only": "missing", "ci_assisted": "error"}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = _make_minimal_study(Path(tmp), cases)
            res = rs.score_slice(*rs.load_and_validate(p))
            for cond in ("visible_ci_only", "evidence_only", "ci_assisted"):
                self.assertEqual(res["conditions"][cond]["accepted_incorrect"], 0)
            # Abstain on t1 is NOT missing data; missing on t2 IS missing data
            self.assertEqual(res["missing_data_sensitivity"]["missing_or_error_claims"]["evidence_only"], 1)
            self.assertEqual(res["missing_data_sensitivity"]["missing_or_error_claims"]["ci_assisted"], 2)

    def test_rejects_duplicate_ids_patch_mismatch_and_invariants(self) -> None:
        # 1. Duplicate attempt_uid
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            lines = (dst / "attempts.jsonl").read_text(encoding="utf-8").splitlines()
            (dst / "attempts.jsonl").write_text("\n".join([*lines, lines[0]]) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Duplicate attempt"):
                rs.load_and_validate(dst)

        # 2. Mismatched patch_sha256 in review
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            revs = rs.load_jsonl(dst / "reviews.jsonl")
            revs[0]["patch_sha256"] = "0" * 64
            _write_jsonl(dst / "reviews.jsonl", revs)
            with self.assertRaisesRegex(ValueError, "Patch/commit/key mismatch"):
                rs.load_and_validate(dst)

        # 3. CI timeout accepted by visible_ci_only
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            revs = rs.load_jsonl(dst / "reviews.jsonl")
            for r in revs:
                if r["condition"] == "visible_ci_only" and r["verdict"] == "error":
                    r["verdict"] = "accept"
                    r["approved"] = True
            _write_jsonl(dst / "reviews.jsonl", revs)
            with self.assertRaisesRegex(ValueError, "CI pass violation"):
                rs.load_and_validate(dst)

        # 4. Unlocked label rejected unless allow_unlocked_labels=True
        with tempfile.TemporaryDirectory() as tmp:
            p = _make_minimal_study(Path(tmp), [{"task_id": "t1", "correct": True}], locked=False)
            with self.assertRaisesRegex(ValueError, "Blinding violation"):
                rs.load_and_validate(p)
            rs.load_and_validate(p, allow_unlocked_labels=True)

        # 5. Approval invariant violation (abstain with approved=True)
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            revs = rs.load_jsonl(dst / "reviews.jsonl")
            for r in revs:
                if r["verdict"] == "abstain":
                    r["approved"] = True
            _write_jsonl(dst / "reviews.jsonl", revs)
            with self.assertRaisesRegex(ValueError, "Approval invariant"):
                rs.load_and_validate(dst)

        # 6. Isolation violation (evidence_only with non-null ci_uid)
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            revs = rs.load_jsonl(dst / "reviews.jsonl")
            for r in revs:
                if r["condition"] == "evidence_only":
                    r["ci_uid"] = f"{r['attempt_uid']}__ci"
                    break
            _write_jsonl(dst / "reviews.jsonl", revs)
            with self.assertRaisesRegex(ValueError, "Isolation violation"):
                rs.load_and_validate(dst)

        # 7. Patch store integrity: tampered bytes, deleted patches/, and null patch_store_path all fail
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            sorted((dst / "patches").glob("*.patch"))[0].write_text("TAMPERED\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Patch store integrity mismatch"):
                rs.load_and_validate(dst)

        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            shutil.rmtree(dst / "patches")
            with self.assertRaisesRegex(ValueError, "Patch store integrity mismatch"):
                rs.load_and_validate(dst)

        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "run"
            shutil.copytree(HAND_CHECK_DIR, dst)
            atts = rs.load_jsonl(dst / "attempts.jsonl")
            atts[0]["patch_store_path"] = None
            _write_jsonl(dst / "attempts.jsonl", atts)
            with self.assertRaisesRegex(ValueError, "Patch store integrity mismatch"):
                rs.load_and_validate(dst)

    def test_reference_scorer_stays_under_250_lines(self) -> None:
        line_count = len((V2_DIR / "reference_scorer.py").read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 250, f"reference_scorer.py has {line_count} lines; must be <250")


if __name__ == "__main__":
    unittest.main()
