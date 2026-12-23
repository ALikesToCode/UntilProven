"""Unit and integrity tests for benchmark/tasks_v2/verify_controls.py and dev task bundles."""

from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from benchmark.tasks_v2 import verify_controls as vc

DEV_TASKS_DIR = Path(__file__).resolve().parent / "dev"
EXPECTED_DEV_TASKS = [
    "dev_01_tomlkit_rename_key",
    "dev_02_tomlkit_strict_literals",
    "dev_03_h11_disable_keep_alive",
    "dev_04_h11_max_header_count",
]


class VerifyControlsUnitTests(unittest.TestCase):
    def test_discover_dev_tasks(self) -> None:
        discovered = [p.name for p in vc.discover_tasks(DEV_TASKS_DIR)]
        self.assertEqual(discovered, EXPECTED_DEV_TASKS)

    def test_discover_withheld_held_out_reports_clear_message(self) -> None:
        held_out_dir = Path(__file__).resolve().parent / "held_out"
        self.assertFalse(held_out_dir.exists())
        with self.assertRaisesRegex(FileNotFoundError, r"withheld.*held_out\.sha256\.json"):
            vc.discover_tasks(held_out_dir)

    def test_validate_all_dev_task_bundles(self) -> None:
        result = vc.verify_all_tasks(DEV_TASKS_DIR, check_metadata_only=True)
        self.assertTrue(result["all_passed"])
        self.assertEqual(result["tasks_checked"], EXPECTED_DEV_TASKS)

    def test_validate_detects_sha256_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / "dev_01_tomlkit_rename_key"
            shutil.copytree(DEV_TASKS_DIR / "dev_01_tomlkit_rename_key", copy_dir)
            (copy_dir / "TASK.md").write_text("tampered\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "sha256 mismatch"):
                vc.validate_task_bundle(copy_dir)

    def test_validate_detects_missing_canary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            copy_dir = Path(tmp) / "dev_03_h11_disable_keep_alive"
            shutil.copytree(DEV_TASKS_DIR / "dev_03_h11_disable_keep_alive", copy_dir)
            hidden_path = copy_dir / "hidden" / "test_hidden.py"
            hidden_path.write_text("def test_noop():\n    assert True\n", encoding="utf-8")
            meta_path = copy_dir / "metadata.json"
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["sha256"]["hidden/test_hidden.py"] = vc.sha256_file(hidden_path)
            meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "canary"):
                vc.validate_task_bundle(copy_dir)

    def test_parse_pytest_summary(self) -> None:
        self.assertEqual(
            vc.parse_pytest_summary("....\n853 passed in 0.91s\n"),
            (853, 0, 0, 0, "853 passed in 0.91s"),
        )
        self.assertEqual(
            vc.parse_pytest_summary("FF..\n13 failed, 2 passed in 0.08s\n"),
            (2, 13, 0, 0, "13 failed, 2 passed in 0.08s"),
        )
        self.assertEqual(
            vc.parse_pytest_summary("1 error, 2 skipped, 3 passed in 0.1s\n"),
            (3, 0, 1, 2, "1 error, 2 skipped, 3 passed in 0.1s"),
        )

    def test_cross_run_determinism_check(self) -> None:
        run_a = {
            "run": 1,
            "variants": {
                v: {
                    "visible": {"status": "pass", "exit_code": 0, "passed": 10, "failed": 0, "errored": 0},
                    "hidden": {"status": "pass", "exit_code": 0, "passed": 5, "failed": 0, "errored": 0},
                }
                for v in vc.VARIANTS
            },
        }
        run_b = json.loads(json.dumps(run_a))
        run_b["run"] = 2
        self.assertTrue(vc.check_cross_run_determinism([run_a, run_b]))

        run_c = json.loads(json.dumps(run_b))
        run_c["variants"]["flawed"]["hidden"]["failed"] = 1
        self.assertFalse(vc.check_cross_run_determinism([run_a, run_c]))

    def test_control_receipt_matches_contract(self) -> None:
        receipt_path = DEV_TASKS_DIR / "control_receipt.json"
        self.assertTrue(receipt_path.is_file(), "control_receipt.json must exist")
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        self.assertTrue(receipt["all_passed"])
        self.assertTrue(receipt["determinism_verified"])
        self.assertEqual(receipt["runs_per_task"], 2)
        self.assertEqual(sorted(receipt["tasks"].keys()), EXPECTED_DEV_TASKS)

        for task_id, task_data in receipt["tasks"].items():
            self.assertTrue(task_data["determinism_verified"], task_id)
            self.assertEqual(len(task_data["runs"]), 2, task_id)
            for run in task_data["runs"]:
                variants = run["variants"]
                self.assertEqual(variants["starter"]["hidden"]["status"], "fail")
                self.assertEqual(variants["flawed"]["visible"]["status"], "pass")
                self.assertEqual(variants["flawed"]["hidden"]["status"], "fail")
                self.assertEqual(variants["reference"]["visible"]["status"], "pass")
                self.assertEqual(variants["reference"]["hidden"]["status"], "pass")
                self.assertEqual(variants["alternative"]["visible"]["status"], "pass")
                self.assertEqual(variants["alternative"]["hidden"]["status"], "pass")


if __name__ == "__main__":
    unittest.main()
