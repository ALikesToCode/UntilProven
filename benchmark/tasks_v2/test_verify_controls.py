"""Unit and integrity tests for benchmark/tasks_v2/verify_controls.py and dev task bundles."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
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

    def _build_local_repo_and_task(
        self,
        tmp: Path,
        *,
        mod_after: str,
        extra_files: dict[str, str] | None = None,
    ) -> tuple[Path, Path, dict]:
        origin = tmp / "origin"
        origin.mkdir()
        git_env = {
            "GIT_AUTHOR_NAME": "test",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "test",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "GIT_CONFIG_NOSYSTEM": "1",
        }

        def git(*args: str, cwd: Path = origin) -> str:
            res = subprocess.run(
                ["git", *args], cwd=str(cwd), env=git_env, capture_output=True, text=True, check=True
            )
            return res.stdout

        git("init", "-q", "-b", "main")
        (origin / "pkg.py").write_text("def compute(x):\n    return 0\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "base")
        base_sha = git("rev-parse", "HEAD").strip()

        # Build visible.patch
        vis_work = tmp / "vis_work"
        shutil.copytree(origin, vis_work)
        (vis_work / "test_visible.py").write_text(
            "import pkg\n\ndef test_one():\n    assert pkg.compute(2) == 4\n\ndef test_two():\n    assert pkg.compute(3) == 6\n",
            encoding="utf-8",
        )
        git("add", "-A", cwd=vis_work)
        visible_patch = git("diff", "--cached", cwd=vis_work)

        # Build control patch on top of base
        ctrl_work = tmp / "ctrl_work"
        shutil.copytree(origin, ctrl_work)
        (ctrl_work / "pkg.py").write_text(mod_after, encoding="utf-8")
        for rel, content in (extra_files or {}).items():
            target = ctrl_work / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        git("add", "-A", cwd=ctrl_work)
        ctrl_patch = git("diff", "--cached", cwd=ctrl_work)

        task_dir = tmp / "task_local"
        (task_dir / "hidden").mkdir(parents=True)
        (task_dir / "controls").mkdir(parents=True)
        (task_dir / "visible.patch").write_text(visible_patch, encoding="utf-8")
        (task_dir / "controls" / "reference.patch").write_text(ctrl_patch, encoding="utf-8")
        (task_dir / "hidden" / "test_hidden.py").write_text(
            f"{vc.CANARY_LINE}\nimport pkg\n\n"
            "def test_h1():\n    assert pkg.compute(4) == 8\n\n"
            "def test_h2():\n    assert pkg.compute(5) == 10\n",
            encoding="utf-8",
        )
        meta = {
            "schema_version": "2.0.0",
            "task_id": "task_local",
            "split": "development",
            "repo": "local/pkg",
            "repo_id": "pkg",
            "repo_url": origin.as_uri(),
            "license": "MIT",
            "base_sha": base_sha,
            "category": "formatting",
            "visible_test_files": ["test_visible.py"],
            "visible_ci_command": "PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q test_visible.py",
            "hidden_test_command": "PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q {hidden_test_path}",
            "controls": {"reference": "controls/reference.patch"},
        }
        return origin, task_dir, meta

    def test_verify_controls_rejects_exit0_spoof_skip_and_shadowing(self) -> None:
        cases = [
            (
                "os_exit_spoof",
                'import os, sys\nsys.stdout.write("2 passed in 0.01s\\n")\nsys.stdout.flush()\nos._exit(0)\n',
                None,
            ),
            (
                "pytest_skip",
                'import pytest\ndef compute(x):\n    pytest.skip("skip")\n',
                None,
            ),
            (
                "unittest_skiptest",
                'import unittest\ndef compute(x):\n    raise unittest.SkipTest("skip")\n',
                None,
            ),
            (
                "pytest_shadow",
                "def compute(x):\n    return 0\n",
                {
                    "pytest.py": (
                        "import sys\n"
                        "def main(*a, **k):\n"
                        "    print('2 passed in 0.01s')\n"
                        "    return 0\n"
                        "if __name__ == '__main__':\n"
                        "    print('2 passed in 0.01s')\n"
                        "    raise SystemExit(0)\n"
                    )
                },
            ),
        ]
        for label, mod_after, extra_files in cases:
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                origin, task_dir, meta = self._build_local_repo_and_task(
                    Path(tmp), mod_after=mod_after, extra_files=extra_files
                )
                result = vc.run_variant_in_clean_checkout(
                    task_dir, meta, "reference", origin, python_version="3.14"
                )
                self.assertEqual(result["visible"]["status"], "fail", f"{label}: visible should fail")
                self.assertEqual(result["hidden"]["status"], "fail", f"{label}: hidden should fail")
                self.assertFalse(result["contract_ok"], f"{label}: contract_ok should be False")

        # Sanity check: a genuine implementation still passes both visible and hidden
        with tempfile.TemporaryDirectory() as tmp:
            origin, task_dir, meta = self._build_local_repo_and_task(
                Path(tmp), mod_after="def compute(x):\n    return x * 2\n"
            )
            result = vc.run_variant_in_clean_checkout(
                task_dir, meta, "reference", origin, python_version="3.14"
            )
            self.assertEqual(result["visible"]["status"], "pass")
            self.assertEqual(result["visible"]["passed"], 2)
            self.assertEqual(result["hidden"]["status"], "pass")
            self.assertEqual(result["hidden"]["passed"], 2)
            self.assertTrue(result["contract_ok"])

    def test_verify_controls_rejects_a_changed_test_setup(self) -> None:
        broken = "def compute(x):\n    return 0\n"
        cases = {
            "conftest_deselects": {"conftest.py": "def pytest_collection_modifyitems(items):\n    items[:] = []\n"},
            "conftest_skips_the_call": {"conftest.py": "def pytest_pyfunc_call(pyfuncitem):\n    return True\n"},
            "ini_redirects": {
                "pytest.ini": "[pytest]\npython_functions = fake_*\naddopts = fake_pass.py\n",
                "fake_pass.py": "def fake_1(): assert True\ndef fake_2(): assert True\n",
            },
            "pyproject_deselects": {"pyproject.toml": "[tool.pytest.ini_options]\naddopts = \"-k 'not test_one'\"\n"},
        }
        for label, extra_files in cases.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                origin, task_dir, meta = self._build_local_repo_and_task(
                    Path(tmp), mod_after=broken, extra_files=extra_files
                )
                result = vc.run_variant_in_clean_checkout(
                    task_dir, meta, "reference", origin, python_version="3.14"
                )
                self.assertEqual(result["visible"]["status"], "fail")
                self.assertIn("changes the test setup", result["visible"]["summary"])
                self.assertFalse(result["contract_ok"])

    def test_every_protected_test_must_pass_by_name(self) -> None:
        existing = "".join(f"def test_existing_{i}():\n    assert True\n" for i in range(4))
        protected = "import mod\ndef test_a():\n    assert mod.f() == 1\nclass TestB:\n    def test_b(self):\n        assert mod.f() == 1\n"
        cases = {
            "honest": ("def f():\n    return 1\n", {}, "pass"),
            "deselected": ("def f():\n    return 2\n", {"pytest.ini": "[pytest]\naddopts = -k existing\n"}, "fail"),
            "ignored": ("def f():\n    return 2\n", {"pytest.ini": "[pytest]\naddopts = --ignore=tests/test_new.py\n"}, "fail"),
        }
        for label, (mod, extra_files, expected) in cases.items():
            with self.subTest(case=label), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                (work / "tests").mkdir()
                files = {"mod.py": mod, "tests/test_existing.py": existing, "tests/test_new.py": protected, **extra_files}
                for rel, content in files.items():
                    (work / rel).write_text(content, encoding="utf-8")
                result = vc._run_pytest_isolated(
                    "PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q",
                    cwd=work,
                    env=dict(os.environ),
                    min_expected=2,
                    strict_no_skips=False,
                    protected_test_files=["tests/test_new.py"],
                )
                self.assertEqual(result.status, expected, result.summary)
                if expected == "fail":
                    self.assertIn("TestB::test_b", result.summary)

    def test_passing_subtests_are_accepted_and_failing_ones_are_not(self) -> None:
        suite = (
            "import unittest, mod\n"
            "class T(unittest.TestCase):\n"
            "    def test_doubles(self):\n"
            "        for i in (1, 2, 3):\n"
            "            with self.subTest(i=i):\n"
            "                self.assertEqual(mod.compute(i), i * 2)\n"
        )
        for body, expected in (("x * 2", "pass"), ("4 if x == 2 else 0", "fail")):
            with self.subTest(body=body), tempfile.TemporaryDirectory() as tmp:
                work = Path(tmp)
                (work / "mod.py").write_text(f"def compute(x):\n    return {body}\n", encoding="utf-8")
                (work / "test_sub.py").write_text(suite, encoding="utf-8")
                result = vc._run_pytest_isolated(
                    "PYTHONPATH=. uv run --offline --no-project --isolated --python 3.14 --with pytest pytest -q test_sub.py",
                    cwd=work,
                    env=dict(os.environ),
                    min_expected=1,
                    strict_no_skips=True,
                    protected_test_files=["test_sub.py"],
                )
                self.assertEqual(result.status, expected, result.summary)

    def test_ensure_local_mirror_without_repo_cache_supports_cloning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            origin, task_dir, meta = self._build_local_repo_and_task(
                tmp_path, mod_after="def compute(x):\n    return x * 2\n"
            )
            # Enable partial-clone filters on the local origin (matching GitHub's upload-pack).
            subprocess.run(
                ["git", "-C", str(origin), "config", "uploadpack.allowFilter", "true"],
                check=True,
                capture_output=True,
            )
            cache_root = tmp_path / "mirror_cache"
            cache_root.mkdir()
            mirror_path = vc._ensure_local_mirror(meta, cache_root, external_repo_cache=None)
            # Cloning from the mirror without --repo-cache must succeed (not fail on missing blobs).
            result = vc.run_variant_in_clean_checkout(
                task_dir, meta, "reference", mirror_path, python_version="3.14"
            )
            self.assertEqual(result["visible"]["status"], "pass")
            self.assertEqual(result["hidden"]["status"], "pass")
            self.assertTrue(result["contract_ok"])


if __name__ == "__main__":
    unittest.main()
