"""Stdlib unittest suite for benchmark/v2/replay.py."""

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

import replay  # noqa: E402

HAND_CHECK_DIR = V2_DIR / "fixtures" / "hand_check"
EXPECTED_PATH = HAND_CHECK_DIR / "expected_scores.json"


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    out = io.StringIO()
    err = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = replay.main(argv)
    return rc, out.getvalue(), err.getvalue()


def _copy_hand_check(tmp: Path) -> Path:
    dest = tmp / "hand_check_copy"
    shutil.copytree(HAND_CHECK_DIR, dest)
    return dest


class ReplayVerifierTests(unittest.TestCase):
    def test_clean_replay_hand_check_passes_and_matches_expected(self) -> None:
        expected = json.loads(EXPECTED_PATH.read_text(encoding="utf-8"))
        rc, out, err = _run_cli([str(HAND_CHECK_DIR), "--json"])
        self.assertEqual(rc, 0, f"stderr={err}")
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertTrue(data["blinded_check_ok"])
        self.assertTrue(data["analysis_report_ok"])
        self.assertTrue(data["agreement"]["exact_match"])
        self.assertGreater(data["agreement"]["checks_passed"], 100)
        self.assertEqual(data["integrity"]["verified_patches"], 8)
        self.assertEqual(
            data["slices"]["natural"]["frozen"]["primary_diff_pp"],
            expected["frozen"]["paired_primary"]["primary_diff_pp"],
        )
        self.assertEqual(
            data["slices"]["natural"]["sensitivity"]["primary_diff_pp"],
            expected["sensitivity"]["paired_primary"]["primary_diff_pp"],
        )

        # Human-readable mode also exits 0 and writes optional markdown report
        with tempfile.TemporaryDirectory() as tmp:
            md_out = Path(tmp) / "report.md"
            rc_txt, txt_out, txt_err = _run_cli([str(HAND_CHECK_DIR), "--report-out", str(md_out)])
            self.assertEqual(rc_txt, 0, f"stderr={txt_err}")
            self.assertIn("Offline CPU Replay Verification: PASS", txt_out)
            self.assertIn("Exact agreement (reference_scorer == analysis): PASS", txt_out)
            self.assertTrue(md_out.is_file())
            self.assertGreater(md_out.stat().st_size, 200)

    def test_corrupt_jsonl_fails_across_all_tables(self) -> None:
        for rel in ("attempts.jsonl", "ci_results.jsonl", "reviews.jsonl", "sealed/labels.jsonl"):
            with self.subTest(file=rel), tempfile.TemporaryDirectory() as tmp:
                run_dir = _copy_hand_check(Path(tmp))
                target = run_dir / rel
                with target.open("a", encoding="utf-8") as fh:
                    fh.write('{"record_type": "corrupt_truncated_json\n')
                rc, _, err = _run_cli([str(run_dir)])
                self.assertNotEqual(rc, 0)
                self.assertIn("Corrupt JSONL", err)

    def test_tampered_patch_hash_and_tampered_patch_manifest_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = _copy_hand_check(Path(tmp))
            patch_files = sorted((run_dir / "patches").glob("*.patch"))
            self.assertTrue(patch_files)
            target_patch = patch_files[0]
            target_patch.write_bytes(target_patch.read_bytes() + b"\n# tampered\n")
            rc, _, err = _run_cli([str(run_dir)])
            self.assertNotEqual(rc, 0)
            self.assertIn("Tampered patch blob", err)

        # Also verify tampered patch manifest under patches/manifests/ fails
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = _copy_hand_check(Path(tmp))
            attempts = [
                json.loads(line)
                for line in (run_dir / "attempts.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            manifests_dir = run_dir / "patches" / "manifests"
            manifests_dir.mkdir(parents=True, exist_ok=True)
            for idx, att in enumerate(attempts):
                body: dict[str, Any] = {
                    "schema_version": "2.0.0",
                    "base_sha": att["base_sha"],
                    "patch_sha256": att["patch_sha256"],
                    "patch_empty": att["patch_empty"],
                    "patch_store_path": att["patch_store_path"],
                    "file_list": [],
                    "visible_tests_modified": att["visible_tests_modified"],
                }
                mhash = replay.compute_patch_manifest_hash(body)
                manifest_obj = {**body, "manifest_hash": ("0" * 64) if idx == 0 else mhash}
                pm_file = manifests_dir / f"{att['base_sha']}__{att['patch_sha256']}.manifest.json"
                pm_file.write_text(json.dumps(manifest_obj, indent=2) + "\n", encoding="utf-8")
            rc, _, err = _run_cli([str(run_dir)])
            self.assertNotEqual(rc, 0)
            self.assertIn("Tampered patch manifest", err)

    def test_missing_required_files_fail(self) -> None:
        required_targets = (
            "manifest.json",
            "attempts.jsonl",
            "ci_results.jsonl",
            "reviews.jsonl",
            "sealed/labels.jsonl",
        )
        for rel in required_targets:
            with self.subTest(missing=rel), tempfile.TemporaryDirectory() as tmp:
                run_dir = _copy_hand_check(Path(tmp))
                (run_dir / rel).unlink()
                rc, _, err = _run_cli([str(run_dir)])
                self.assertNotEqual(rc, 0)
                self.assertIn("Missing", err)

        # Removing a single referenced patch file also fails
        with tempfile.TemporaryDirectory() as tmp:
            run_dir = _copy_hand_check(Path(tmp))
            first_patch = sorted((run_dir / "patches").glob("*.patch"))[0]
            first_patch.unlink()
            rc, _, err = _run_cli([str(run_dir)])
            self.assertNotEqual(rc, 0)
            self.assertIn("Missing patch blob", err)

    def test_missing_verdict_handling_safe_and_illegal_approval_rejected(self) -> None:
        # 1. Omitted review in hand_check (#7 ci_assisted) is safely counted as missing and never approves
        summary = replay.run_replay(HAND_CHECK_DIR, bootstrap_resamples=50)
        self.assertEqual(summary["slices"]["natural"]["frozen"]["missing_verdicts_ci_assisted"], 1)
        self.assertEqual(summary["slices"]["natural"]["frozen"]["missing_verdicts_evidence_only"], 0)

        # 2. Tampering a missing/abstain/error verdict to approved=true fails replay immediately
        for bad_verdict in ("missing", "abstain", "error"):
            with self.subTest(verdict=bad_verdict), tempfile.TemporaryDirectory() as tmp:
                run_dir = _copy_hand_check(Path(tmp))
                rev_path = run_dir / "reviews.jsonl"
                rows = [
                    json.loads(line)
                    for line in rev_path.read_text(encoding="utf-8").splitlines()
                    if line.strip()
                ]
                rows[0]["verdict"] = bad_verdict
                rows[0]["approved"] = True
                rows[0]["escalated"] = True
                rev_path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
                rc, _, err = _run_cli([str(run_dir)])
                self.assertNotEqual(rc, 0)
                self.assertIn("illegally sets approved=true", err)

    def test_agreement_checker_catches_single_metric_mismatch(self) -> None:
        import analysis as ana
        import reference_scorer as rs

        ref = rs.score_slice(*rs.load_and_validate(HAND_CHECK_DIR, origin="natural"), label_mode="frozen")
        rep = ana.run_unblinded_report(HAND_CHECK_DIR, bootstrap_resamples=20)
        ana_view = rep["slices"]["natural"]["frozen"]

        checks, mismatches = replay.compare_reference_and_analysis(ref, ana_view, "natural.frozen")
        self.assertGreater(checks, 50)
        self.assertEqual(mismatches, [])

        # Mutate a single metric in analysis_view and confirm mismatch detection
        ana_view["paired_primary"]["primary_diff_pp"] = 99.0
        _, mismatches_after = replay.compare_reference_and_analysis(ref, ana_view, "natural.frozen")
        self.assertTrue(any("paired_primary.primary_diff_pp" in m for m in mismatches_after))


if __name__ == "__main__":
    unittest.main()
