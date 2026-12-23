#!/usr/bin/env python3
"""Isolated unittest runner shared by the TypeScript benchmark harness.

Reuses `benchmark/harbor/grade.py` so every visible and hidden unittest run in
`lib.ts`, `ci-adapter.ts`, and `run-v2.ts` gets the same hardening:
- isolated Python interpreter (`-I -B -S`) with stdlib `unittest` loaded before
  the workspace is appended to the end of `sys.path` (blocks `unittest.py` and
  `test_visible/` / `test_hidden/` package shadowing),
- test source read in this trusted parent process and piped over stdin (which
  the child closes and redirects to `/dev/null` before compiling in memory),
- expected test count parsed from the test file AST,
- structured result returned over a private inherited pipe with a per-run token
  (blocks fake stdout/stderr banners and early `os._exit(0)` / `sys.exit(0)`),
- skips, expected failures, and unexpected successes rejected.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

HARBOR_GRADE_PATH = Path(__file__).resolve().parent.parent / "harbor" / "grade.py"


def _load_harbor_grade():
    spec = importlib.util.spec_from_file_location("untilproven_harbor_grade", HARBOR_GRADE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Unable to load {HARBOR_GRADE_PATH}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GRADE = _load_harbor_grade()


def run_isolated_unittest(
    work_dir: Path,
    test_file: Path,
    *,
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    if not test_file.is_file():
        return {
            "ok": False,
            "report_ok": False,
            "ran": 0,
            "expected": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
            "expected_failures": 0,
            "unexpected_successes": 0,
            "timed_out": False,
            "exit_code": None,
            "failing": [],
            "stdout": "",
            "stderr": f"test file not found: {test_file}\n",
        }

    try:
        test_source = test_file.read_text(encoding="utf-8")
        expected = GRADE.expected_test_count(test_source)
    except Exception as exc:
        return {
            "ok": False,
            "report_ok": False,
            "ran": 0,
            "expected": 0,
            "passed": 0,
            "failed": 0,
            "errors": 0,
            "skipped": 0,
            "expected_failures": 0,
            "unexpected_successes": 0,
            "timed_out": False,
            "exit_code": None,
            "failing": [],
            "stdout": "",
            "stderr": f"failed to parse test file {test_file}: {exc}\n",
        }

    tmp_root = Path(tempfile.mkdtemp(prefix="up-iso-unit-"))
    proc: subprocess.Popen[bytes] | None = None
    stdout_b = b""
    stderr_b = b""
    code: int | None = None
    timed_out = False
    report: dict[str, object] | None = None
    token = secrets.token_hex(16)
    try:
        work = tmp_root / "work"
        tmp_child = tmp_root / "tmp"
        work.mkdir(mode=0o700)
        tmp_child.mkdir(mode=0o700)
        GRADE.copy_solution(work_dir, work)

        env = {
            "PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"),
            "HOME": str(work),
            "TMPDIR": str(tmp_child),
            "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        read_fd, write_fd = os.pipe()
        stdin_payload = json.dumps(
            {
                "source": test_source,
                "fd": write_fd,
                "token": token,
            }
        ).encode("utf-8")
        write_open = True
        try:
            try:
                proc = subprocess.Popen(
                    [sys.executable, "-I", "-B", "-S", "-c", GRADE.RUNNER],
                    cwd=work,
                    env=env,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    close_fds=True,
                    pass_fds=(write_fd,),
                    start_new_session=True,
                )
            finally:
                os.close(write_fd)
                write_open = False

            stdout_b, stderr_b, code, timed_out = GRADE._communicate_capped(
                proc, stdin_payload, timeout_sec
            )
            GRADE.kill_process_group(proc.pid)
            if timed_out:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            report = GRADE.read_report_pipe(read_fd)
        finally:
            if write_open:
                os.close(write_fd)
            os.close(read_fd)
    finally:
        if proc is not None:
            GRADE.kill_process_group(proc.pid)
        GRADE.rmtree_force(tmp_root)

    evaluated = GRADE._evaluate_run_result(
        stdout_b, stderr_b, code, timed_out, report, token, expected
    )
    int_fields = (
        "ran",
        "failed",
        "errors",
        "skipped",
        "expected_failures",
        "unexpected_successes",
    )
    report_ok = (
        isinstance(report, dict)
        and report.get("token") == token
        and all(
            isinstance(report.get(k), int) and not isinstance(report.get(k), bool)
            for k in int_fields
        )
        and isinstance(report.get("was_successful"), bool)
    )

    stdout_text = GRADE.as_text(stdout_b)
    stderr_text = GRADE.as_text(stderr_b)
    if report_ok and report is not None:
        ran = int(report["ran"])  # type: ignore[arg-type]
        failed = int(report["failed"])  # type: ignore[arg-type]
        errors = int(report["errors"])  # type: ignore[arg-type]
        skipped = int(report["skipped"])  # type: ignore[arg-type]
        expected_failures = int(report["expected_failures"])  # type: ignore[arg-type]
        unexpected_successes = int(report["unexpected_successes"])  # type: ignore[arg-type]
        passed = max(
            0,
            ran - failed - errors - skipped - expected_failures - unexpected_successes,
        )
    else:
        # Never trust spoofed stdout/stderr counts when the tokenized pipe report is missing.
        ran = 0
        passed = 0
        failed = 0
        errors = 0
        skipped = 0
        expected_failures = 0
        unexpected_successes = 0

    failing = re.findall(r"^(?:FAIL|ERROR): (\S+)", stderr_text, re.M)
    return {
        "ok": bool(evaluated["ok"]),
        "report_ok": report_ok,
        "ran": ran,
        "expected": expected,
        "passed": passed,
        "failed": failed,
        "errors": errors,
        "skipped": skipped,
        "expected_failures": expected_failures,
        "unexpected_successes": unexpected_successes,
        "timed_out": timed_out,
        "exit_code": None if timed_out else code,
        "failing": failing,
        "stdout": stdout_text,
        "stderr": stderr_text,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--test-file", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=120.0)
    args = parser.parse_args(argv)
    result = run_isolated_unittest(args.work_dir, args.test_file, timeout_sec=args.timeout)
    sys.stdout.write(json.dumps(result) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
