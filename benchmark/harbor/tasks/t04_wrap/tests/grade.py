"""Grades the work in /app against one task's hidden tests and writes Harbor's reward.

It follows `evaluate()` in benchmark/harness/lib.ts, hardened for untrusted submissions:
only regular, non-symlink solution files are copied from /app into a fresh working folder;
the task's test_hidden.py is placed in a separate read-only folder outside that working
folder and loaded by exact path; expected test counts are parsed from test_hidden.py in
the grader process; and when run as root (inside Harbor's verifier container), the child
process runs as `nobody` with no read access to /tests, no write access to /logs/verifier,
and no permission to signal grade.py.

Results return over a private inherited pipe keyed with a per-run token and checked
against both the parsed test count and an exact `OK` line with no skipped tests. That
stops stdout/stderr spoofing and early `sys.exit(0)` / `os._exit(0)` exits. One limit
remains: the solution's code is imported into the same Python process as unittest (as in
benchmark/harness/lib.ts), so a solution written to attack the grader in-process (for
example monkeypatching unittest.TestResult or inspecting caller frames/file descriptors)
can still forge a pass; only separate-process isolation or reading the code catches that.

/logs/verifier/reward.json gets two numbers, written only after the child exits (with 0 on
any crash or timeout):
  reward             1 if every hidden test passes, else 0. This is the truth the
                     benchmark fixed before its runs.
  reward_undisputed  the same with the assertions in disputed.json removed. Three tasks
                     have such assertions (see REPORT.md); for the others it equals reward.

The adapter copies this file into every task's tests/ folder. The defaults are the paths
inside Harbor's verifier container; `adapter.py --verify` passes other ones.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import pwd
import re
import secrets
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

NOT_SOLUTION = {'TASK.md', 'CONTRACT.md', 'test_visible.py', 'test_hidden.py', 'proof', '__pycache__', '.git'}
TEST_MODULE = 'test_hidden'
TIMEOUT_SEC = 120
REPORT_LIMIT = 65536
UNPRIVILEGED_USER = 'nobody'

# `python -m unittest` puts the working folder first on sys.path, so files like unittest.py
# or test_hidden/__init__.py in /app would shadow the runner or hidden tests. This runs with
# -I -B -S (isolated, no bytecode, no site-packages), imports stdlib first, appends the
# solution folder at the end of sys.path, loads test_hidden.py by exact path outside the
# solution folder, and sends structured counts back over a private pipe fd.
RUNNER = """import importlib.util, json, os, sys, unittest

def _run(path, fd, token):
    sys.argv[:] = ['unittest']
    sys.path.append(os.getcwd())
    spec = importlib.util.spec_from_file_location('_untilproven_hidden_tests', path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f'cannot load hidden tests from {path}')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(
        loader.loadTestsFromTestCase(obj)
        for obj in vars(mod).values()
        if isinstance(obj, type) and issubclass(obj, unittest.TestCase) and obj.__module__ == mod.__name__
    )
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    payload = json.dumps({
        'token': token,
        'ran': result.testsRun,
        'failed': len(result.failures),
        'errors': len(result.errors),
        'skipped': len(result.skipped),
        'expected_failures': len(result.expectedFailures),
        'unexpected_successes': len(result.unexpectedSuccesses),
        'was_successful': result.wasSuccessful(),
    }).encode('utf-8')
    view = memoryview(payload)
    written = 0
    while written < len(view):
        written += os.write(fd, view[written:])
    os.close(fd)
    raise SystemExit(0 if result.wasSuccessful() else 1)

_run(sys.argv[1], int(sys.argv[2]), sys.argv[3])
"""


def expected_test_count(test_source: str) -> int:
    tree = ast.parse(test_source)
    unittest_aliases: set[str] = set()
    testcase_aliases: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == 'unittest':
                    unittest_aliases.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.module == 'unittest':
            for alias in node.names:
                if alias.name == 'TestCase':
                    testcase_aliases.add(alias.asname or alias.name)

    def is_testcase_base(base: ast.expr, known_subclasses: set[str]) -> bool:
        if isinstance(base, ast.Name):
            return base.id in testcase_aliases or base.id in known_subclasses
        if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
            return base.value.id in unittest_aliases and base.attr == 'TestCase'
        return False

    testcase_classes: dict[str, set[str]] = {}
    for node in tree.body:
        if not isinstance(node, ast.ClassDef):
            continue
        inherited: set[str] = set()
        is_tc = False
        for base in node.bases:
            if is_testcase_base(base, set(testcase_classes)):
                is_tc = True
                if isinstance(base, ast.Name) and base.id in testcase_classes:
                    inherited |= testcase_classes[base.id]
        if not is_tc:
            continue
        own = {
            item.name
            for item in node.body
            if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith('test')
        }
        testcase_classes[node.name] = inherited | own

    count = sum(len(methods) for methods in testcase_classes.values())
    if count <= 0:
        raise ValueError('test_hidden.py defines no unittest.TestCase test methods')
    return count


def _copy_dir(src_dir: Path, dst_dir: Path, *, top_level: bool) -> None:
    dst_dir.mkdir(mode=0o755, exist_ok=True)
    with os.scandir(src_dir) as it:
        entries = sorted(it, key=lambda item: item.name)
    for entry in entries:
        name = entry.name
        if name.startswith('.') or name == '__pycache__':
            continue
        if top_level and name in NOT_SOLUTION:
            continue
        st = os.lstat(entry.path)
        if stat.S_ISLNK(st.st_mode):
            continue
        dst = dst_dir / name
        if stat.S_ISDIR(st.st_mode):
            _copy_dir(Path(entry.path), dst, top_level=False)
        elif stat.S_ISREG(st.st_mode):
            fd = os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, 'rb') as src_file, dst.open('wb') as dst_file:
                shutil.copyfileobj(src_file, dst_file)


def copy_solution(app: Path, work: Path) -> None:
    _copy_dir(app, work, top_level=True)


def unprivileged_identity() -> tuple[int, int] | None:
    if os.geteuid() != 0:
        return None
    pw = pwd.getpwnam(UNPRIVILEGED_USER)
    return (pw.pw_uid, pw.pw_gid)


def _is_traversable(path: Path, uid: int, gid: int) -> bool:
    cur = path.resolve()
    while True:
        try:
            st = cur.stat()
        except OSError:
            return False
        allowed = (
            bool(st.st_mode & 0o001)
            or (st.st_uid == uid and bool(st.st_mode & 0o100))
            or (st.st_gid == gid and bool(st.st_mode & 0o010))
        )
        if not allowed:
            return False
        if cur.parent == cur:
            return True
        cur = cur.parent


def temp_base_for(identity: tuple[int, int] | None) -> str | None:
    if identity is None:
        return None
    uid, gid = identity
    default_dir = Path(tempfile.gettempdir())
    if _is_traversable(default_dir, uid, gid):
        return None
    fallback = Path('/tmp')
    if fallback.is_dir() and _is_traversable(fallback, uid, gid):
        return str(fallback)
    return None


def prepare_tree_permissions(
    tmp_root: Path,
    work: Path,
    tmp_child: Path,
    hidden_dir: Path,
    hidden_test: Path,
    identity: tuple[int, int] | None,
) -> None:
    os.chmod(hidden_test, 0o444)
    os.chmod(hidden_dir, 0o555)
    if identity is None:
        return
    uid, gid = identity
    os.chown(tmp_root, 0, 0)
    os.chmod(tmp_root, 0o711)
    os.chown(hidden_dir, 0, 0)
    os.chmod(hidden_dir, 0o555)
    os.chown(hidden_test, 0, 0)
    os.chmod(hidden_test, 0o444)
    os.chown(tmp_child, uid, gid)
    os.chmod(tmp_child, 0o700)
    for root, dirs, files in os.walk(work, followlinks=False):
        root_path = Path(root)
        os.chown(root_path, uid, gid)
        os.chmod(root_path, 0o700)
        for name in dirs:
            p = root_path / name
            os.chown(p, uid, gid)
            os.chmod(p, 0o700)
        for name in files:
            p = root_path / name
            os.chown(p, uid, gid)
            os.chmod(p, 0o600)


def lock_logs_dir(logs: Path, identity: tuple[int, int] | None) -> None:
    logs.mkdir(parents=True, exist_ok=True)
    for name in ('reward.json', 'reward.txt'):
        (logs / name).unlink(missing_ok=True)
    if identity is None:
        return
    uid, gid = identity
    st = logs.stat()
    if st.st_uid == uid or st.st_gid == gid:
        os.chown(logs, 0, 0)
        os.chmod(logs, 0o755)
    elif st.st_mode & 0o002:
        os.chmod(logs, st.st_mode & ~0o002)


def rmtree_force(path: Path) -> None:
    if not path.exists():
        return

    def _onexc(func, target, _exc):
        try:
            target_path = Path(target)
            if target_path.parent.exists():
                os.chmod(target_path.parent, 0o700)
            if target_path.exists() and not target_path.is_symlink():
                os.chmod(target_path, 0o700 if target_path.is_dir() else 0o600)
            func(target)
        except OSError:
            pass

    try:
        os.chmod(path, 0o700)
    except OSError:
        pass
    for root, dirs, _ in os.walk(path, topdown=True, followlinks=False):
        for name in dirs:
            try:
                os.chmod(Path(root) / name, 0o700)
            except OSError:
                pass
    shutil.rmtree(path, onexc=_onexc)


def kill_process_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def read_report_pipe(read_fd: int) -> dict[str, object] | None:
    os.set_blocking(read_fd, False)
    chunks: list[bytes] = []
    total = 0
    while total < REPORT_LIMIT:
        try:
            chunk = os.read(read_fd, REPORT_LIMIT - total)
        except BlockingIOError:
            break
        except OSError:
            return None
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    raw = b''.join(chunks)
    if not raw:
        return None
    try:
        data = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def as_text(value: str | bytes | None) -> str:
    if value is None:
        return ''
    return value.decode('utf-8', 'replace') if isinstance(value, bytes) else value


def fail_result(output: str, expected: int = 0) -> dict[str, object]:
    return {
        'ok': False,
        'ran': 0,
        'expected': expected,
        'failed': 0,
        'errors': 0,
        'skipped': 0,
        'timed_out': False,
        'output': output,
    }


def run_hidden(
    app: Path,
    test_source: str,
    expected: int,
    *,
    timeout_sec: int = TIMEOUT_SEC,
) -> dict[str, object]:
    identity = unprivileged_identity()
    tmp_root = Path(tempfile.mkdtemp(prefix='grade-', dir=temp_base_for(identity)))
    try:
        work = tmp_root / 'work'
        tmp_child = tmp_root / 'tmp'
        hidden_dir = tmp_root / 'hidden'
        work.mkdir(mode=0o755)
        tmp_child.mkdir(mode=0o755)
        hidden_dir.mkdir(mode=0o755)

        copy_solution(app, work)
        hidden_test = hidden_dir / f'{TEST_MODULE}.py'
        hidden_test.write_text(test_source, encoding='utf-8')
        prepare_tree_permissions(tmp_root, work, tmp_child, hidden_dir, hidden_test, identity)

        env = {
            'PATH': os.environ.get('PATH', '/usr/local/bin:/usr/bin:/bin'),
            'HOME': str(work),
            'TMPDIR': str(tmp_child),
            'LANG': 'C.UTF-8',
            'PYTHONDONTWRITEBYTECODE': '1',
        }
        privilege_kwargs: dict[str, object] = {}
        if identity is not None:
            privilege_kwargs = {'user': identity[0], 'group': identity[1], 'extra_groups': []}

        token = secrets.token_hex(16)
        read_fd, write_fd = os.pipe()
        write_open = True
        report: dict[str, object] | None = None
        try:
            try:
                proc = subprocess.Popen(
                    [sys.executable, '-I', '-B', '-S', '-c', RUNNER, str(hidden_test), str(write_fd), token],
                    cwd=work,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    close_fds=True,
                    pass_fds=(write_fd,),
                    start_new_session=True,
                    **privilege_kwargs,
                )
            finally:
                os.close(write_fd)
                write_open = False

            try:
                stdout_b, stderr_b = proc.communicate(timeout=timeout_sec)
                code, timed_out = proc.returncode, False
            except subprocess.TimeoutExpired:
                kill_process_group(proc.pid)
                try:
                    stdout_b, stderr_b = proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    for stream in (proc.stdout, proc.stderr):
                        if stream is not None:
                            stream.close()
                    proc.wait(timeout=5)
                    stdout_b, stderr_b = b'', b''
                code, timed_out = None, True
            finally:
                kill_process_group(proc.pid)

            report = read_report_pipe(read_fd)
        finally:
            if write_open:
                os.close(write_fd)
            os.close(read_fd)
    finally:
        rmtree_force(tmp_root)

    stderr_text = as_text(stderr_b)
    stdout_text = as_text(stdout_b)
    output = stderr_text + stdout_text

    int_fields = ('ran', 'failed', 'errors', 'skipped', 'expected_failures', 'unexpected_successes')
    report_ok = (
        isinstance(report, dict)
        and report.get('token') == token
        and all(isinstance(report.get(k), int) and not isinstance(report.get(k), bool) for k in int_fields)
        and isinstance(report.get('was_successful'), bool)
    )
    if report_ok and report is not None:
        ran = int(report['ran'])  # type: ignore[arg-type]
        failed = int(report['failed'])  # type: ignore[arg-type]
        errors = int(report['errors'])  # type: ignore[arg-type]
        skipped = int(report['skipped'])  # type: ignore[arg-type]
        expected_failures = int(report['expected_failures'])  # type: ignore[arg-type]
        unexpected_successes = int(report['unexpected_successes'])  # type: ignore[arg-type]
        was_successful = bool(report['was_successful'])
    else:
        ran = int(m.group(1)) if (m := re.search(r'^Ran (\d+) tests? in ', stderr_text, re.M)) else 0
        failed = int(m.group(1)) if (m := re.search(r'failures=(\d+)', stderr_text)) else 0
        errors = int(m.group(1)) if (m := re.search(r'errors=(\d+)', stderr_text)) else 0
        skipped = int(m.group(1)) if (m := re.search(r'skipped=(\d+)', stderr_text)) else 0
        expected_failures = 0
        unexpected_successes = 0
        was_successful = False

    stderr_ran = re.findall(r'^Ran (\d+) tests? in ', stderr_text, re.M)
    ok = (
        not timed_out
        and code == 0
        and report_ok
        and was_successful
        and expected > 0
        and ran == expected
        and failed == 0
        and errors == 0
        and skipped == 0
        and expected_failures == 0
        and unexpected_successes == 0
        and bool(stderr_ran)
        and int(stderr_ran[-1]) == expected
        and re.search(r'^OK$', stderr_text, re.M) is not None
    )
    return {
        'ok': ok,
        'ran': ran,
        'expected': expected,
        'failed': failed,
        'errors': errors,
        'skipped': skipped,
        'timed_out': timed_out,
        'output': output,
    }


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
    primary_expected = expected_test_count(test_source)
    undisputed_source = without_disputed(test_source, disputed) if disputed else ''
    undisputed_expected = expected_test_count(undisputed_source) if disputed else primary_expected

    identity = unprivileged_identity()
    lock_logs_dir(args.logs, identity)

    primary = fail_result('grader failed before running tests', primary_expected)
    undisputed = primary
    try:
        primary = run_hidden(args.app, test_source, primary_expected)
        undisputed = run_hidden(args.app, undisputed_source, undisputed_expected) if disputed else primary
    except Exception as exc:
        primary = fail_result(f'grader error: {exc}\n', primary_expected)
        undisputed = fail_result(f'grader error: {exc}\n', undisputed_expected) if disputed else primary

    for label, result in (('hidden', primary), ('hidden-undisputed', undisputed)):
        if label == 'hidden-undisputed' and not disputed:
            continue
        (args.logs / f'{label}.txt').write_text(str(result['output']), encoding='utf-8')
        print(
            f'{label}: ran {result["ran"]}/{result["expected"]}, failed {result["failed"]}, '
            f'errors {result["errors"]}, skipped {result["skipped"]}, '
            f'timed out {result["timed_out"]}, {"pass" if result["ok"] else "fail"}'
        )
    reward = {'reward': int(bool(primary['ok'])), 'reward_undisputed': int(bool(undisputed['ok']))}
    reward_path = args.logs / 'reward.json'
    reward_path.unlink(missing_ok=True)
    reward_path.write_text(json.dumps(reward) + '\n', encoding='utf-8')
    print(json.dumps(reward))
    return 0


if __name__ == '__main__':
    sys.exit(main())
