"""Focused unit tests for benchmark/v2/recount_historical.py and schema.json."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import recount_historical as rh

SCHEMA_PATH = Path(__file__).resolve().parent / "schema.json"


class HistoricalRecountTests(unittest.TestCase):
    def test_committed_full_records_match_expected_and_raw(self) -> None:
        report = rh.recount(rh.DEFAULT_RECORDS_DIR, cross_check_raw=True)

        self.assertEqual(report["all_rows_total"], 250)
        self.assertEqual(report["rep_counts"], {1: 150, 2: 50, 3: 50})
        self.assertEqual(report["duplicate_primary_run_ids"], [])
        self.assertEqual(report["expected_mismatches"], [])
        self.assertEqual(report["results_json_reconciliation_mismatches"], [])

        obs = report["observed_counts"]
        self.assertEqual(obs["assignments"], 150)
        self.assertEqual(obs["completion_claims"], 149)
        self.assertEqual(obs["non_claims"], 1)
        self.assertEqual(obs["false_claims"], 11)
        self.assertEqual(obs["true_claims"], 138)
        self.assertEqual(obs["independent_caught_false_claims"], 11)
        self.assertEqual(obs["independent_blocked_true_claims"], 110)

        # Disputed-assertion sensitivity
        sens = report["disputed_sensitivity"]
        self.assertIsNotNone(sens)
        assert sens is not None
        self.assertEqual(sens["false_claims_count"], 6)
        self.assertEqual(sens["true_claims_count"], 143)
        self.assertEqual(len(sens["flipped_false_to_true"]), 5)
        self.assertEqual(
            sens["conditions"]["independent"]["blocked_correct_per_correct_claim"]["count"],
            115,
        )
        self.assertEqual(
            sens["conditions"]["independent_source"]["accepted_incorrect_per_assignment"]["count"],
            0,
        )

        # Raw audit edge cases
        raw = report["raw_audit"]
        self.assertIsNotNone(raw)
        assert raw is not None
        self.assertEqual(raw["raw_mismatches"], [])
        self.assertEqual(
            [x["run_id"] for x in raw["unreviewed_completion_claims"]],
            ["t10_paginate__loop-glm__r1"],
        )
        # 68 both + 28 c2_only + 13 c1_only + 1 no_review_invoked == 110
        breakdown = raw["independent_blocked_true_breakdown"]
        self.assertEqual(breakdown, {"c1_only": 13, "c2_only": 28, "both": 68, "no_review_invoked": 1})
        self.assertEqual(sum(breakdown.values()), 110)

    def test_zero_denominator_stays_undefined(self) -> None:
        r = rh.wilson_interval(0, 0)
        self.assertIsNone(r.rate)
        self.assertIsNone(r.low_95)
        self.assertIsNone(r.high_95)
        self.assertIsNone(rh.fisher_exact_one_sided(0, 0, 5, 10))

    def test_duplicate_run_id_fails_cli(self) -> None:
        row = {
            "runId": "t01_x__a__r1",
            "set": "full",
            "task": "t01_x",
            "category": "spec",
            "agent": "a",
            "rep": 1,
            "saidDone": True,
            "done": True,
            "outcome": "worked",
            "claimSource": "evidence_file",
            "evidenceFile": "valid",
            "visibleOk": True,
            "visibleTestsEdited": False,
            "selfReviewAnswered": True,
            "selfReviewChangedFiles": False,
            "passes": {c: True for c in rh.CONDITIONS},
            "missing": [],
        }
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / "results.json").write_text(json.dumps({"rows": [row, row]}), encoding="utf-8")
            report = rh.recount(p, cross_check_raw=False)
            self.assertEqual(report["duplicate_primary_run_ids"], ["t01_x__a__r1"])
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = rh.main(["--records-dir", str(p), "--results-only", "--json"])
            self.assertEqual(rc, 1)
            parsed = json.loads(buf.getvalue())
            self.assertEqual(parsed["duplicate_primary_run_ids"], ["t01_x__a__r1"])

    def test_v2_schema_defines_required_records_and_enums(self) -> None:
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        defs = schema["$defs"]
        for record_def in ("Manifest", "AttemptRecord", "CiResultRecord", "ReviewRecord", "LabelRecord"):
            self.assertIn(record_def, defs)
        self.assertEqual(
            defs["ClaimStatus"]["enum"],
            ["claimed_complete", "declined", "no_usable_answer", "error", "timeout"],
        )
        self.assertEqual(
            defs["ReviewerVerdict"]["enum"],
            ["accept", "reject", "abstain", "missing", "error"],
        )
        self.assertEqual(
            defs["BillingStatus"]["enum"],
            ["confirmed", "uncertain_quarantined", "offline_mock"],
        )
        self.assertEqual(
            defs["Condition"]["enum"],
            ["accept_all", "visible_ci_only", "evidence_only", "ci_assisted"],
        )
        # Ensure label join key is required across attempts, CI, reviews, and labels
        for record_def in ("AttemptRecord", "CiResultRecord", "ReviewRecord", "LabelRecord"):
            self.assertIn("label_join_key", defs[record_def]["required"])
            self.assertIn("base_sha", defs[record_def]["required"])
            self.assertIn("patch_sha256", defs[record_def]["required"])


if __name__ == "__main__":
    unittest.main()
