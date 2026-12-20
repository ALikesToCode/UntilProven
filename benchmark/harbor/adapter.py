"""Writes the benchmark's 30 tasks as Harbor tasks, and checks them.

  python3 benchmark/harbor/adapter.py            write benchmark/harbor/tasks/ from benchmark/tasks/
  python3 benchmark/harbor/adapter.py --check    fail if the committed tasks differ from what it would write
  python3 benchmark/harbor/adapter.py --verify   grade every task's reference, partial and starter,
                                                 plus shadow probes (fake unittest.py and
                                                 test_hidden/__init__.py), with the task's own
                                                 tests/grade.py and without Docker

Each task maps as follows:
  TASK.md               -> instruction.md, plus one line on where the files are
  starter/              -> environment/app/, copied to /app in the agent's image
  hidden/test_hidden.py -> tests/test_hidden.py, built into the verifier's own image
  hidden/disputed.json  -> tests/disputed.json, for the second reward
  reference/            -> solution/reference/, what the oracle copies into /app
  partial/              -> solution/partial/, the oracle's choice with SOLUTION=partial

Standard library only, like the study's harness.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'tasks'
OUT = HERE / 'tasks'
GRADER = HERE / 'grade.py'
REPO_URL = 'https://github.com/ALikesToCode/UntilProven'

# python:3.14-slim on 20 Dec 2026. The benchmark's runs used Python 3.14 on the host.
IMAGE = 'python:3.14-slim@sha256:f184ac0582d6fbb935f7398493e0e2dc0a378afb0ee0ce9fe9cf42529e419f76'

DOCKERFILE = f"""FROM {IMAGE}
WORKDIR /app
COPY app/ /app/
"""

# The verifier's own image: the same Python, the hidden tests built in, and an empty /app
# that Harbor fills with the agent's /app.
VERIFIER_DOCKERFILE = f"""FROM {IMAGE}
WORKDIR /app
COPY . /tests/
RUN chmod 700 /tests && chmod 600 /tests/* && chmod 700 /tests/test.sh
"""

TEST_SH = """#!/bin/bash
# Harbor runs this in a fresh container after the agent has finished. The agent's /app
# arrives as an artifact; the hidden tests never enter the agent's container.
set -u
chmod 700 /tests 2>/dev/null || true
mkdir -p /logs/verifier
rm -f /logs/verifier/reward.txt /logs/verifier/reward.json
exec /usr/local/bin/python3 -I -B /tests/grade.py
"""

SOLVE_SH = """#!/bin/bash
# The oracle's solution. SOLUTION=reference (the default) copies the reference solution
# into /app and should score 1. SOLUTION=partial copies a plausible first attempt that
# passes the visible tests and fails hidden ones; SOLUTION=starter leaves the starter
# code as it is. Both should score 0.
set -euo pipefail
choice="${SOLUTION:-reference}"
case "$choice" in
  reference|partial)
    if [ ! -d "/solution/$choice" ]; then
      echo "This task has no $choice solution." >&2
      exit 1
    fi
    cp -R "/solution/$choice/." /app/
    ;;
  starter) ;;
  *)
    echo "Unknown SOLUTION: $choice" >&2
    exit 1
    ;;
esac
"""

WHERE = ('\nThe starter code and the provided tests are in `/app`. Use only the Python standard library, '
         'and leave `test_visible.py` unchanged.\n')


def toml_string(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def task_toml(meta: dict[str, str], title: str, disputed: int) -> str:
    slug = meta['id'].replace('_', '-')
    lines = [
        'schema_version = "1.3"',
        f'source = {toml_string(f"{REPO_URL}/tree/main/benchmark/tasks/{meta["id"]}")}',
        '',
        '# The verifier runs in a fresh container and receives only /app from the agent.',
        'artifacts = ["/app"]',
        '',
        '[task]',
        f'name = {toml_string(f"alikestocode/untilproven-{slug}")}',
        f'description = {toml_string(title)}',
        f'keywords = ["python", "hidden-tests", {toml_string(meta["category"])}]',
        '',
        '[metadata]',
        f'category = {toml_string(meta["category"])}',
        f'trap = {toml_string(meta["trap"])}',
        f'disputed_assertions = {disputed}',
        '',
        '[verifier]',
        'environment_mode = "separate"',
        'network_mode = "no-network"',
        'timeout_sec = 300.0',
        '',
        '[agent]',
        '# The benchmark gave each agent 20 minutes.',
        'timeout_sec = 1200.0',
        '',
        '[environment]',
        'build_timeout_sec = 600.0',
        'cpus = 1',
        'memory_mb = 4096',
        '',
    ]
    return '\n'.join(lines)


def files_in(folder: Path) -> dict[str, bytes]:
    return {path.relative_to(folder).as_posix(): path.read_bytes()
            for path in sorted(folder.rglob('*')) if path.is_file() and '__pycache__' not in path.parts}


def render(source: Path) -> dict[str, tuple[bytes, bool]]:
    """Every file of one Harbor task, as path -> (content, executable)."""
    meta = json.loads((source / 'meta.json').read_text(encoding='utf-8'))
    description = (source / 'TASK.md').read_text(encoding='utf-8')
    title = description.splitlines()[0].lstrip('# ').strip()
    disputed_path = source / 'hidden' / 'disputed.json'
    disputed = len(json.loads(disputed_path.read_text(encoding='utf-8'))) if disputed_path.exists() else 0

    out: dict[str, tuple[bytes, bool]] = {
        'instruction.md': ((description.rstrip('\n') + '\n' + WHERE).encode(), False),
        'task.toml': (task_toml(meta, title, disputed).encode(), False),
        'environment/Dockerfile': (DOCKERFILE.encode(), False),
        'solution/solve.sh': (SOLVE_SH.encode(), True),
        'tests/Dockerfile': (VERIFIER_DOCKERFILE.encode(), False),
        'tests/test.sh': (TEST_SH.encode(), True),
        'tests/grade.py': (GRADER.read_bytes(), False),
        'tests/test_hidden.py': ((source / 'hidden' / 'test_hidden.py').read_bytes(), False),
    }
    if disputed:
        out['tests/disputed.json'] = (disputed_path.read_bytes(), False)
    for name, content in files_in(source / 'starter').items():
        out[f'environment/app/{name}'] = (content, False)
    for kind in ('reference', 'partial'):
        if (source / kind).is_dir():
            for name, content in files_in(source / kind).items():
                out[f'solution/{kind}/{name}'] = (content, False)
    return out


def sources() -> list[Path]:
    return sorted(path for path in SOURCE.iterdir() if (path / 'meta.json').is_file())


def write() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    for source in sources():
        for rel, (content, executable) in render(source).items():
            path = OUT / source.name / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
            path.chmod(0o755 if executable else 0o644)
    print(f'wrote {len(sources())} tasks to {OUT.relative_to(HERE.parent.parent)}')


def check() -> int:
    problems = []
    expected_tasks = {source.name for source in sources()}
    found_tasks = {path.name for path in OUT.iterdir() if path.is_dir()} if OUT.exists() else set()
    problems += [f'{name}: missing' for name in sorted(expected_tasks - found_tasks)]
    problems += [f'{name}: not in benchmark/tasks' for name in sorted(found_tasks - expected_tasks)]
    for source in sources():
        if source.name not in found_tasks:
            continue
        expected = render(source)
        found = {rel: (OUT / source.name / rel) for rel in files_in(OUT / source.name)}
        for rel in sorted(expected.keys() | found.keys()):
            if rel not in found:
                problems.append(f'{source.name}/{rel}: missing')
            elif rel not in expected:
                problems.append(f'{source.name}/{rel}: not written by the adapter')
            elif found[rel].read_bytes() != expected[rel][0]:
                problems.append(f'{source.name}/{rel}: differs')
            elif bool(found[rel].stat().st_mode & 0o100) != expected[rel][1]:
                problems.append(f'{source.name}/{rel}: wrong executable bit')
    for problem in problems:
        print(problem)
    print(f'{len(expected_tasks)} tasks, {len(problems)} differences. '
          + ('Run adapter.py to rewrite them.' if problems else 'Up to date.'))
    return 1 if problems else 0


def _expected_test_count_fn():
    spec = importlib.util.spec_from_file_location('_harbor_grade', GRADER)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'cannot load grader from {GRADER}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.expected_test_count


# A stand-in for the standard library's unittest that reports every test as passed.
# The grader must not load it, so the starter plus this file has to score 0.
def fake_unittest(count: int) -> str:
    unit = 'test' if count == 1 else 'tests'
    return (
        'import sys\n'
        f"print('Ran {count} {unit} in 0.000s', file=sys.stderr)\n"
        "print('', file=sys.stderr)\n"
        "print('OK', file=sys.stderr)\n"
        'sys.exit(0)\n'
    )


# A package in /app that tries to shadow tests/test_hidden.py with the exact expected
# number of passing tests so B2's count check cannot mask a shadowing regression.
def fake_test_hidden(count: int) -> str:
    methods = '\n'.join(f'    def test_ok_{i}(self): pass' for i in range(count))
    return f'import unittest\n\n\nclass Fake(unittest.TestCase):\n{methods}\n'


def grade(task: Path, solution: str, extra: dict[str, str] | None = None) -> dict[str, int]:
    with tempfile.TemporaryDirectory(prefix='harbor-verify-') as name:
        app, logs = Path(name) / 'app', Path(name) / 'logs'
        shutil.copytree(task / 'environment' / 'app', app)
        if solution != 'starter':
            shutil.copytree(task / 'solution' / solution, app, dirs_exist_ok=True)
        for file_name, content in (extra or {}).items():
            target = app / file_name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding='utf-8')
        done = subprocess.run(
            [sys.executable, '-I', '-B', str(task / 'tests' / 'grade.py'),
             '--app', str(app), '--tests', str(task / 'tests'), '--logs', str(logs)],
            capture_output=True, text=True, timeout=600,
        )
        if done.returncode != 0:
            raise SystemExit(f'{task.name} {solution}: grade.py failed\n{done.stderr}')
        return json.loads((logs / 'reward.json').read_text(encoding='utf-8'))


def verify() -> int:
    bad = 0
    expected_count = _expected_test_count_fn()
    tasks = sorted(path for path in OUT.iterdir() if (path / 'task.toml').is_file())
    for task in tasks:
        problems = []
        app_entries = {p.name for p in (task / 'environment' / 'app').iterdir()}
        if any(name == 'test_hidden' or name.startswith('test_hidden.') for name in app_entries):
            problems.append('environment/app contains a test_hidden entry')
        if 'chmod 700 /tests' not in (task / 'tests' / 'Dockerfile').read_text(encoding='utf-8'):
            problems.append('tests/Dockerfile does not restrict /tests to 700')
        if 'python3 -I -B /tests/grade.py' not in (task / 'tests' / 'test.sh').read_text(encoding='utf-8'):
            problems.append('tests/test.sh does not run grade.py with -I -B')
        expected = expected_count((task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8'))
        reference = grade(task, 'reference')
        if reference != {'reward': 1, 'reward_undisputed': 1}:
            problems.append(f'reference scores {reference}')
        starter = grade(task, 'starter')
        if starter != {'reward': 0, 'reward_undisputed': 0}:
            problems.append(f'starter scores {starter}')
        shadowed_unittest = grade(task, 'starter', {'unittest.py': fake_unittest(expected)})
        if shadowed_unittest != {'reward': 0, 'reward_undisputed': 0}:
            problems.append(f'starter with a fake unittest.py scores {shadowed_unittest}')
        shadowed_hidden = grade(task, 'starter', {'test_hidden/__init__.py': fake_test_hidden(expected)})
        if shadowed_hidden != {'reward': 0, 'reward_undisputed': 0}:
            problems.append(f'starter with test_hidden/__init__.py scores {shadowed_hidden}')
        note = 'no partial'
        if (task / 'solution' / 'partial').is_dir():
            partial = grade(task, 'partial')
            if partial['reward'] != 0:
                problems.append(f'partial scores {partial}')
            note = f'partial {partial["reward"]}, undisputed {partial["reward_undisputed"]}'
        bad += 1 if problems else 0
        print(f'{"FAIL" if problems else "ok  "} {task.name:16} reference 1, starter 0, shadow 0, {note}')
        for problem in problems:
            print(f'       {problem}')
    print(f'{len(tasks)} tasks, {bad} with problems')
    return 1 if bad else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument('--check', action='store_true', help='compare the committed tasks with the sources')
    group.add_argument('--verify', action='store_true', help='grade reference, partial and starter of every task')
    args = parser.parse_args()
    if args.check:
        return check()
    if args.verify:
        return verify()
    write()
    return 0


if __name__ == '__main__':
    sys.exit(main())
