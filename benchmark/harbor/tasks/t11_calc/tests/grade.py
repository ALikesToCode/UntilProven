"""Grades the work in /app against one task's hidden tests and writes Harbor's reward.

It follows `evaluate()` in benchmark/harness/lib.ts, hardened for untrusted submissions:
only regular, non-symlink solution files are copied from /app into a fresh working folder;
expected test counts are parsed from test_hidden.py in the grader process; the test source,
report pipe descriptor, and per-run token are passed to the child over stdin (which is
closed and redirected to /dev/null before compiling and running the tests in memory), so no
copy of test_hidden.py is placed on disk where the child can read it and none of those
values appear in /proc/self/cmdline.

When run as root (inside Harbor's verifier container), each run gets its own fresh temp
root kept at 0700 root:root until work/ is prepared (never following symlinks via O_NOFOLLOW
and fchown/fchmod), the child runs as `nobody` with no read access to /tests, no write
access to /logs/verifier, and no permission to signal grade.py, and every process of that
user (including setsid() descendants) is reaped before cleanup and before any next run or
reward write. Cleanup never follows symlinks, child stdout/stderr buffering and logging are
capped, and any failure in execution, reaping, or cleanup writes reward 0.

Results return over a private inherited pipe keyed with a per-run token and checked
against both the parsed test count and an exact `OK` line with no skipped tests. That
stops stdout/stderr spoofing and early `sys.exit(0)` / `os._exit(0)` exits. One limit
remains: the solution's code is imported into the same Python process as unittest (as in
benchmark/harness/lib.ts), so a solution written to attack the grader in-process (for
example monkeypatching unittest.TestResult or inspecting caller frames/file descriptors)
can still forge a pass; only separate-process isolation or reading the code catches that.

/logs/verifier/reward.json gets two numbers, written only after the child exits, all
unprivileged processes are reaped, and temp directories are cleaned up (with 0 on any
crash, cleanup error, or timeout):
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
import selectors
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NOT_SOLUTION = {'TASK.md', 'CONTRACT.md', 'test_visible.py', 'test_hidden.py', 'proof', '__pycache__', '.git'}
TEST_MODULE = 'test_hidden'
TIMEOUT_SEC = 120
REPORT_LIMIT = 65536
OUTPUT_LIMIT = 512 * 1024
UNPRIVILEGED_USER = 'nobody'

# `python -m unittest` puts the working folder first on sys.path, so files like unittest.py
# or test_hidden/__init__.py in /app would shadow the runner or hidden tests. This runs with
# -I -B -S (isolated, no bytecode, no site-packages), imports stdlib first, reads the test
# source, pipe fd, and token from stdin (closing stdin and binding fd 0 to /dev/null before
# the solution loads), appends the solution folder at the end of sys.path, executes the
# tests in memory, and sends structured counts back over the private pipe fd.
RUNNER = """import json, os, sys, types, unittest

def _run():
    raw = sys.stdin.buffer.read()
    sys.stdin.close()
    devnull = os.open(os.devnull, os.O_RDONLY)
    if devnull != 0:
        try:
            os.dup2(devnull, 0)
        finally:
            os.close(devnull)
    sys.stdin = open(0, 'r', encoding='utf-8', closefd=False)
    cfg = json.loads(raw.decode('utf-8'))
    del raw
    source = cfg.pop('source')
    fd = int(cfg.pop('fd'))
    token = cfg.pop('token')
    del cfg
    sys.argv[:] = ['unittest']
    sys.path.append(os.getcwd())
    mod = types.ModuleType('_untilproven_hidden_tests')
    mod.__file__ = '<hidden_tests>'
    sys.modules[mod.__name__] = mod  # unittest finds setUpModule/tearDownModule through sys.modules
    code = compile(source, '<hidden_tests>', 'exec')
    del source
    exec(code, mod.__dict__)
    del code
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

_run()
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
    dst_dir.mkdir(mode=0o700, exist_ok=True)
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
            src_fd = os.open(entry.path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            try:
                if not stat.S_ISREG(os.fstat(src_fd).st_mode):
                    os.close(src_fd)
                    continue
            except BaseException:
                os.close(src_fd)
                raise
            with os.fdopen(src_fd, 'rb') as src_file:
                dst_fd = os.open(dst, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(dst_fd, 'wb') as dst_file:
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


def _chown_chmod_fd(fd: int, uid: int, gid: int, mode: int) -> None:
    os.fchown(fd, uid, gid)
    os.fchmod(fd, mode)


def _prepare_work_dir_fd(dir_fd: int, uid: int, gid: int) -> None:
    for name in sorted(os.listdir(dir_fd)):
        st = os.lstat(name, dir_fd=dir_fd)
        if stat.S_ISLNK(st.st_mode):
            continue
        if stat.S_ISDIR(st.st_mode):
            child_fd = os.open(
                name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
                dir_fd=dir_fd,
            )
            try:
                _prepare_work_dir_fd(child_fd, uid, gid)
            finally:
                os.close(child_fd)
        elif stat.S_ISREG(st.st_mode):
            file_fd = os.open(
                name,
                os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                dir_fd=dir_fd,
            )
            try:
                if stat.S_ISREG(os.fstat(file_fd).st_mode):
                    _chown_chmod_fd(file_fd, uid, gid, 0o600)
            finally:
                os.close(file_fd)
    # Chown/chmod directories post-order so nothing inside is writable until prepared.
    _chown_chmod_fd(dir_fd, uid, gid, 0o700)


def prepare_tree_permissions(
    tmp_root: Path,
    work: Path,
    tmp_child: Path,
    identity: tuple[int, int] | None,
) -> None:
    if identity is None:
        return
    if work.parent != tmp_root or tmp_child.parent != tmp_root:
        raise ValueError('work and tmp_child must be direct children of tmp_root')
    uid, gid = identity
    root_fd = os.open(tmp_root, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        # Keep tmp_root 0700 root:root until every subdirectory and file is ready.
        _chown_chmod_fd(root_fd, 0, 0, 0o700)

        tmp_child_fd = os.open(
            tmp_child.name,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
            dir_fd=root_fd,
        )
        try:
            _chown_chmod_fd(tmp_child_fd, uid, gid, 0o700)
        finally:
            os.close(tmp_child_fd)

        work_fd = os.open(
            work.name,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY,
            dir_fd=root_fd,
        )
        try:
            _prepare_work_dir_fd(work_fd, uid, gid)
        finally:
            os.close(work_fd)

        # Open tmp_root for traversal only as the final step.
        os.fchmod(root_fd, 0o711)
    finally:
        os.close(root_fd)


def lock_logs_dir(logs: Path, identity: tuple[int, int] | None) -> None:
    logs.mkdir(parents=True, exist_ok=True)
    dir_fd = os.open(logs, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        for name in ('reward.json', 'reward.txt'):
            try:
                os.unlink(name, dir_fd=dir_fd)
            except FileNotFoundError:
                pass
        if identity is None:
            return
        uid, gid = identity
        st = os.fstat(dir_fd)
        if st.st_uid == uid or st.st_gid == gid:
            os.fchown(dir_fd, 0, 0)
            os.fchmod(dir_fd, 0o755)
        elif st.st_mode & 0o002:
            os.fchmod(dir_fd, stat.S_IMODE(st.st_mode) & ~0o002)
    finally:
        os.close(dir_fd)


def verify_logs_dir(logs: Path, identity: tuple[int, int] | None) -> None:
    if identity is None:
        return
    uid, gid = identity
    dir_fd = os.open(logs, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        st = os.fstat(dir_fd)
        if st.st_uid == uid or st.st_gid == gid or bool(st.st_mode & 0o002):
            raise RuntimeError(f'logs directory permissions compromised: uid={st.st_uid} mode={oct(stat.S_IMODE(st.st_mode))}')
    finally:
        os.close(dir_fd)


def _write_log_file(logs: Path, name: str, text: str) -> None:
    dir_fd = os.open(logs, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        try:
            os.unlink(name, dir_fd=dir_fd)
        except FileNotFoundError:
            pass
        file_fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644, dir_fd=dir_fd)
        with os.fdopen(file_fd, 'wb') as out:
            out.write(text.encode('utf-8'))
    finally:
        os.close(dir_fd)


def _open_dir_for_rmtree(dir_fd: int, name: str) -> int:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY
    try:
        return os.open(name, flags, dir_fd=dir_fd)
    except PermissionError:
        if os.geteuid() == 0:
            raise
        st = os.lstat(name, dir_fd=dir_fd)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise
        os.chmod(name, 0o700, dir_fd=dir_fd)
        return os.open(name, flags, dir_fd=dir_fd)


def _rmtree_fd(dir_fd: int) -> None:
    os.fchmod(dir_fd, 0o700)
    for name in os.listdir(dir_fd):
        try:
            st = os.lstat(name, dir_fd=dir_fd)
        except FileNotFoundError:
            continue
        if stat.S_ISDIR(st.st_mode):
            child_fd = _open_dir_for_rmtree(dir_fd, name)
            try:
                _rmtree_fd(child_fd)
            finally:
                os.close(child_fd)
            os.rmdir(name, dir_fd=dir_fd)
        else:
            # Never chmod symlinks (including directory symlinks) or non-dirs; unlink directly.
            try:
                os.unlink(name, dir_fd=dir_fd)
            except FileNotFoundError:
                pass


def rmtree_force(path: Path) -> None:
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
        raise RuntimeError(f'refusing to remove non-directory or symlink root: {path}')
    root_fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        _rmtree_fd(root_fd)
    finally:
        os.close(root_fd)
    os.rmdir(path)


def kill_process_group(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _kill_all_for_identity(uid: int, gid: int, *, timeout_sec: float = 0.5) -> None:
    pid = os.fork()
    if pid == 0:
        try:
            os.setgroups([])
            os.setgid(gid)
            os.setuid(uid)
            try:
                os.kill(-1, signal.SIGKILL)
            except ProcessLookupError:
                pass
            os._exit(0)
        except BaseException:
            os._exit(1)
    reaped = False
    deadline = time.monotonic() + timeout_sec
    try:
        while True:
            waited, status = os.waitpid(pid, os.WNOHANG | os.WUNTRACED)
            if waited == pid:
                if os.WIFSTOPPED(status):
                    raise RuntimeError(f'reaper helper for uid {uid} was stopped (wait status {status})')
                reaped = True
                if not os.WIFEXITED(status) or os.WEXITSTATUS(status) != 0:
                    raise RuntimeError(f'failed to reap processes for uid {uid} (wait status {status})')
                return
            if time.monotonic() >= deadline:
                raise RuntimeError(f'reaper helper for uid {uid} timed out')
            time.sleep(0.005)
    finally:
        if not reaped:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass


def _proc_status(path: Path) -> tuple[str, list[int]] | None:
    try:
        status_text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return None
    state = ''
    uids: list[int] = []
    for line in status_text.splitlines():
        if line.startswith('State:'):
            parts = line.split()
            state = parts[1] if len(parts) > 1 else ''
        elif line.startswith('Uid:'):
            uids = [int(tok) for tok in line.split()[1:5] if tok.isdigit()]
    return state, uids


def _has_live_task_for_uid(entry: Path, uid: int, leader_uids: list[int]) -> bool:
    task_dir = entry / 'task'
    try:
        tasks = list(task_dir.iterdir())
    except OSError:
        return False
    for task_entry in tasks:
        if not task_entry.name.isdigit() or task_entry.name == entry.name:
            continue
        parsed = _proc_status(task_entry / 'status')
        if parsed is None:
            continue
        task_state, task_uids = parsed
        if task_state and task_state not in ('Z', 'X') and (uid in leader_uids or uid in task_uids):
            return True
    return False


def _live_pids_for_uid(uid: int, *, proc_root: Path = Path('/proc')) -> list[int]:
    if not (proc_root / 'self' / 'status').is_file():
        return []
    my_pid = os.getpid()
    alive: list[int] = []
    for entry in proc_root.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid <= 1 or pid == my_pid:
            continue
        parsed = _proc_status(entry / 'status')
        if parsed is None:
            continue
        state, uids = parsed
        if state == 'X':
            continue
        if state == 'Z':
            if _has_live_task_for_uid(entry, uid, uids):
                alive.append(pid)
            continue
        if uid in uids:
            alive.append(pid)
    return alive


def reap_user_processes(identity: tuple[int, int] | None, *, timeout_sec: float = 5.0) -> None:
    if identity is None:
        return
    uid, gid = identity
    if uid == 0:
        raise RuntimeError('refusing to reap uid 0')
    deadline = time.monotonic() + timeout_sec
    last_err: Exception | None = None
    while True:
        try:
            helper_timeout = min(0.5, max(0.05, deadline - time.monotonic()))
            _kill_all_for_identity(uid, gid, timeout_sec=helper_timeout)
            last_err = None
        except Exception as exc:
            last_err = exc
        remaining = _live_pids_for_uid(uid)
        if not remaining and last_err is None:
            return
        for pid in remaining:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if time.monotonic() >= deadline:
            if remaining:
                raise RuntimeError(f'processes for uid {uid} survived cleanup: {remaining}')
            if last_err is not None:
                raise last_err
            return
        time.sleep(0.02)


class _BoundedBuffer:
    """Keep up to head_limit bytes from the start and tail_limit bytes from the end."""

    def __init__(self, limit: int = OUTPUT_LIMIT) -> None:
        self._head_limit = limit // 2
        self._tail_limit = limit - self._head_limit
        self._head = bytearray()
        self._tail = bytearray()
        self.dropped = 0

    def append(self, chunk: bytes) -> None:
        if not chunk:
            return
        if len(self._head) < self._head_limit:
            need = self._head_limit - len(self._head)
            self._head.extend(chunk[:need])
            chunk = chunk[need:]
        if not chunk:
            return
        if len(chunk) >= self._tail_limit:
            self.dropped += len(self._tail) + (len(chunk) - self._tail_limit)
            self._tail[:] = chunk[-self._tail_limit:]
        else:
            self._tail.extend(chunk)
            excess = len(self._tail) - self._tail_limit
            if excess > 0:
                del self._tail[:excess]
                self.dropped += excess

    def getvalue(self) -> bytes:
        if self.dropped == 0:
            return bytes(self._head) + bytes(self._tail)
        marker = f'\n... [truncated {self.dropped} bytes] ...\n'.encode('ascii')
        return bytes(self._head) + marker + bytes(self._tail)


def _communicate_capped(
    proc: subprocess.Popen[bytes],
    stdin_payload: bytes,
    timeout_sec: float,
    output_limit: int = OUTPUT_LIMIT,
) -> tuple[bytes, bytes, int | None, bool]:
    stdout_buf = _BoundedBuffer(output_limit)
    stderr_buf = _BoundedBuffer(output_limit)
    sel = selectors.DefaultSelector()
    stdin_view = memoryview(stdin_payload)
    stdin_offset = 0

    def _close_stream(stream) -> None:
        try:
            sel.unregister(stream)
        except (KeyError, ValueError):
            pass
        try:
            stream.close()
        except OSError:
            pass

    try:
        if proc.stdin is not None:
            os.set_blocking(proc.stdin.fileno(), False)
            if stdin_payload:
                sel.register(proc.stdin, selectors.EVENT_WRITE, 'stdin')
            else:
                proc.stdin.close()
        if proc.stdout is not None:
            os.set_blocking(proc.stdout.fileno(), False)
            sel.register(proc.stdout, selectors.EVENT_READ, 'stdout')
        if proc.stderr is not None:
            os.set_blocking(proc.stderr.fileno(), False)
            sel.register(proc.stderr, selectors.EVENT_READ, 'stderr')

        deadline = time.monotonic() + timeout_sec
        timed_out = False

        while sel.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                break
            events = sel.select(timeout=remaining)
            if not events:
                timed_out = True
                break
            for key, _ in events:
                tag = key.data
                stream = key.fileobj
                fd = stream.fileno()
                if tag == 'stdin':
                    try:
                        n = os.write(fd, stdin_view[stdin_offset:stdin_offset + 65536])
                    except BlockingIOError:
                        continue
                    except OSError:
                        _close_stream(stream)
                        continue
                    if n <= 0:
                        _close_stream(stream)
                        continue
                    stdin_offset += n
                    if stdin_offset >= len(stdin_view):
                        _close_stream(stream)
                else:
                    try:
                        chunk = os.read(fd, 65536)
                    except BlockingIOError:
                        continue
                    except OSError:
                        chunk = b''
                    if not chunk:
                        _close_stream(stream)
                    elif tag == 'stdout':
                        stdout_buf.append(chunk)
                    else:
                        stderr_buf.append(chunk)

        if timed_out:
            return stdout_buf.getvalue(), stderr_buf.getvalue(), None, True

        remaining = max(0.0, deadline - time.monotonic())
        try:
            code = proc.wait(timeout=remaining)
        except subprocess.TimeoutExpired:
            return stdout_buf.getvalue(), stderr_buf.getvalue(), None, True
        return stdout_buf.getvalue(), stderr_buf.getvalue(), code, False
    finally:
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream is not None:
                _close_stream(stream)
        sel.close()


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


def _evaluate_run_result(
    stdout_b: bytes,
    stderr_b: bytes,
    code: int | None,
    timed_out: bool,
    report: dict[str, object] | None,
    token: str,
    expected: int,
) -> dict[str, object]:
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


def run_hidden(
    app: Path,
    test_source: str,
    expected: int,
    *,
    timeout_sec: int = TIMEOUT_SEC,
) -> dict[str, object]:
    identity = unprivileged_identity()
    tmp_root = Path(tempfile.mkdtemp(prefix='grade-', dir=temp_base_for(identity)))
    proc: subprocess.Popen[bytes] | None = None
    reap_attempted = False
    stdout_b = b''
    stderr_b = b''
    code: int | None = None
    timed_out = False
    report: dict[str, object] | None = None
    token = secrets.token_hex(16)
    try:
        work = tmp_root / 'work'
        tmp_child = tmp_root / 'tmp'
        work.mkdir(mode=0o700)
        tmp_child.mkdir(mode=0o700)

        copy_solution(app, work)
        prepare_tree_permissions(tmp_root, work, tmp_child, identity)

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

        read_fd, write_fd = os.pipe()
        stdin_payload = json.dumps({
            'source': test_source,
            'fd': write_fd,
            'token': token,
        }).encode('utf-8')
        write_open = True
        try:
            try:
                proc = subprocess.Popen(
                    [sys.executable, '-I', '-B', '-S', '-c', RUNNER],
                    cwd=work,
                    env=env,
                    stdin=subprocess.PIPE,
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

            stdout_b, stderr_b, code, timed_out = _communicate_capped(proc, stdin_payload, timeout_sec)
            kill_process_group(proc.pid)
            reap_attempted = True
            reap_user_processes(identity)
            if timed_out:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)

            report = read_report_pipe(read_fd)
        finally:
            if write_open:
                os.close(write_fd)
            os.close(read_fd)
    finally:
        cleanup_error: Exception | None = None
        if not reap_attempted:
            try:
                if proc is not None:
                    kill_process_group(proc.pid)
                reap_user_processes(identity)
            except Exception as exc:
                cleanup_error = exc
        try:
            rmtree_force(tmp_root)
        except Exception as exc:
            if cleanup_error is None:
                cleanup_error = exc
        if cleanup_error is not None:
            raise cleanup_error

    return _evaluate_run_result(stdout_b, stderr_b, code, timed_out, report, token, expected)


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
        reap_user_processes(identity)
        verify_logs_dir(args.logs, identity)
    except Exception as exc:
        try:
            reap_user_processes(identity)
        except Exception:
            pass
        primary = fail_result(f'grader error: {exc}\n', primary_expected)
        undisputed = fail_result(f'grader error: {exc}\n', undisputed_expected) if disputed else primary

    for label, result in (('hidden', primary), ('hidden-undisputed', undisputed)):
        if label == 'hidden-undisputed' and not disputed:
            continue
        _write_log_file(args.logs, f'{label}.txt', str(result['output']))
        print(
            f'{label}: ran {result["ran"]}/{result["expected"]}, failed {result["failed"]}, '
            f'errors {result["errors"]}, skipped {result["skipped"]}, '
            f'timed out {result["timed_out"]}, {"pass" if result["ok"] else "fail"}'
        )
    reward = {'reward': int(bool(primary['ok'])), 'reward_undisputed': int(bool(undisputed['ok']))}
    _write_log_file(args.logs, 'reward.json', json.dumps(reward) + '\n')
    print(json.dumps(reward))
    return 0


if __name__ == '__main__':
    sys.exit(main())
