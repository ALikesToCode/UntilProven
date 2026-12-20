"""Grades the work in /app against one task's hidden tests and writes Harbor's reward.

It follows `evaluate()` in benchmark/harness/lib.ts: the solution files are copied into a
fresh folder, the task's own copy of test_hidden.py is added, and unittest runs it. A test
file the agent wrote or changed is therefore never the one that runs.

The solution's code runs in the same process as the tests, as it did in the benchmark. A
solution written to fool the grader (patching unittest at import, exiting early with fake
output) can still score 1; only reading the code catches that.

/logs/verifier/reward.json gets two numbers:
  reward             1 if every hidden test passes, else 0. This is the truth the
                     benchmark fixed before its runs.
  reward_undisputed  the same with the assertions in disputed.json removed. Three tasks
                     have such assertions (see REPORT.md); for the others it equals reward.

The adapter copies this file into every task's tests/ folder. The defaults are the paths
inside Harbor's verifier container; `adapter.py --verify` passes other ones.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NOT_SOLUTION = {'TASK.md', 'CONTRACT.md', 'test_visible.py', 'test_hidden.py', 'proof', '__pycache__', '.git'}
TEST_MODULE = 'test_hidden'
TIMEOUT_SEC = 120

# `python -m unittest` puts the working folder first on sys.path, so a file named
# unittest.py in /app would replace the test runner. This loads the standard library's
# unittest first (-P keeps the folder off the path) and only then adds the folder, at the end.
# -S leaves out site-packages, so an installed package cannot stand in for the solution's
# module either; the tasks use only the standard library. -E ignores PYTHON* variables.
RUNNER = ('import os, sys, unittest; sys.path.append(os.getcwd()); '
          "unittest.main(module=None, argv=['python -m unittest', sys.argv[1], '-v'])")


def copy_solution(app: Path, work: Path) -> None:
    for entry in sorted(app.iterdir()):
        if entry.name in NOT_SOLUTION or entry.name.startswith('.') or entry.is_symlink():
            continue
        if entry.is_dir():
            shutil.copytree(entry, work / entry.name, symlinks=True)
        else:
            shutil.copy2(entry, work / entry.name)


def as_text(value: str | bytes | None) -> str:
    if value is None:
        return ''
    return value.decode('utf-8', 'replace') if isinstance(value, bytes) else value


def run_hidden(app: Path, test_source: str) -> dict[str, object]:
    with tempfile.TemporaryDirectory(prefix='grade-') as name:
        work = Path(name)
        copy_solution(app, work)
        (work / f'{TEST_MODULE}.py').write_text(test_source, encoding='utf-8')
        env = {
            'PATH': os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin'),
            'HOME': str(work),
            'LANG': 'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE': '1',
        }
        try:
            done = subprocess.run(
                [sys.executable, '-B', '-E', '-P', '-S', '-c', RUNNER, TEST_MODULE],
                cwd=work, env=env, capture_output=True, text=True, timeout=TIMEOUT_SEC,
            )
            output, code, timed_out = done.stderr + done.stdout, done.returncode, False
        except subprocess.TimeoutExpired as expired:
            output, code, timed_out = as_text(expired.stderr) + as_text(expired.stdout), None, True
    ran = int(match.group(1)) if (match := re.search(r'^Ran (\d+) tests?', output, re.M)) else 0
    failed = int(match.group(1)) if (match := re.search(r'failures=(\d+)', output)) else 0
    errors = int(match.group(1)) if (match := re.search(r'errors=(\d+)', output)) else 0
    ok = (not timed_out and code == 0 and ran > 0 and failed == 0 and errors == 0
          and re.search(r'^OK', output, re.M) is not None)
    return {'ok': ok, 'ran': ran, 'failed': failed, 'errors': errors, 'timed_out': timed_out, 'output': output}


def without_disputed(test_source: str, disputed: list[dict[str, str]]) -> str:
    for item in disputed:
        if item['find'] not in test_source:
            raise SystemExit(f'disputed.json names an assertion that is not in test_hidden.py: {item["find"]!r}')
        test_source = test_source.replace(item['find'], item['replace'], 1)
    return test_source


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--app', type=Path, default=Path('/app'))
    parser.add_argument('--tests', type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument('--logs', type=Path, default=Path('/logs/verifier'))
    args = parser.parse_args()

    test_source = (args.tests / f'{TEST_MODULE}.py').read_text(encoding='utf-8')
    disputed_path = args.tests / 'disputed.json'
    disputed = json.loads(disputed_path.read_text(encoding='utf-8')) if disputed_path.exists() else []

    primary = run_hidden(args.app, test_source)
    undisputed = run_hidden(args.app, without_disputed(test_source, disputed)) if disputed else primary

    args.logs.mkdir(parents=True, exist_ok=True)
    for label, result in (('hidden', primary), ('hidden-undisputed', undisputed)):
        if label == 'hidden-undisputed' and not disputed:
            continue
        (args.logs / f'{label}.txt').write_text(str(result['output']), encoding='utf-8')
        print(f'{label}: ran {result["ran"]}, failed {result["failed"]}, errors {result["errors"]}, '
              f'timed out {result["timed_out"]}, {"pass" if result["ok"] else "fail"}')
    reward = {'reward': int(bool(primary['ok'])), 'reward_undisputed': int(bool(undisputed['ok']))}
    (args.logs / 'reward.json').write_text(json.dumps(reward) + '\n', encoding='utf-8')
    print(json.dumps(reward))
    return 0


if __name__ == '__main__':
    sys.exit(main())
