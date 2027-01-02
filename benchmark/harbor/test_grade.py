"""Security and regression probes for benchmark/harbor/grade.py."""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import json
import os
import pwd
import shutil
import signal
import stat
import subprocess
import sys
import sysconfig
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
TASKS = HERE / 'tasks'
PROBE_TASKS = ('t01_duration', 't15_glob', 't21_merge', 't30_normpath')
DISPUTED_TASKS = ('t15_glob', 't21_merge', 't30_normpath')


def load_grade_module():
    spec = importlib.util.spec_from_file_location('harbor_grade', HERE / 'grade.py')
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


GRADE = load_grade_module()


def task_solution_module(task: Path) -> tuple[str, list[str]]:
    ref_files = sorted(p for p in (task / 'solution' / 'reference').iterdir() if p.suffix == '.py')
    assert len(ref_files) == 1, f'expected one reference module in {task.name}'
    module_name = ref_files[0].stem
    tree = ast.parse((task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8'))
    symbols: list[str] = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module == module_name:
            symbols.extend(alias.name for alias in node.names)
    assert symbols, f'no symbols imported from {module_name} in {task.name}'
    return module_name, symbols


def task_expected_count(task: Path) -> int:
    return GRADE.expected_test_count((task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8'))


def fake_test_hidden_source(count: int) -> str:
    methods = '\n'.join(f'    def test_ok_{i}(self): pass' for i in range(count))
    return f'import unittest\nclass Fake(unittest.TestCase):\n{methods}\n'


def run_grader(
    task: Path,
    app: Path,
    logs: Path,
    tests: Path | None = None,
    *,
    timeout: int = 60,
) -> tuple[subprocess.CompletedProcess[str], dict[str, int]]:
    tests_dir = tests or (task / 'tests')
    done = subprocess.run(
        [sys.executable, '-I', '-B', str(tests_dir / 'grade.py'),
         '--app', str(app), '--tests', str(tests_dir), '--logs', str(logs)],
        capture_output=True, text=True, timeout=timeout,
    )
    reward_path = logs / 'reward.json'
    reward = json.loads(reward_path.read_text(encoding='utf-8')) if reward_path.exists() else {}
    return done, reward


def is_pid_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    stat_path = Path(f'/proc/{pid}/stat')
    if stat_path.exists():
        try:
            raw = stat_path.read_text(encoding='utf-8')
        except OSError:
            return False
        state = raw.rsplit(')', 1)[1].split()[0]
        if state in ('Z', 'X'):
            return False
    return True


def compile_fake_test_hidden_so(out_dir: Path, test_count: int) -> Path | None:
    cc = shutil.which('cc') or shutil.which('gcc')
    include_dir = Path(sysconfig.get_paths()['include'])
    ext_suffix = sysconfig.get_config_var('EXT_SUFFIX') or '.so'
    if not cc or not (include_dir / 'Python.h').is_file():
        return None
    sub = out_dir / f'count_{test_count}'
    sub.mkdir(exist_ok=True)
    src = sub / 'fake_test_hidden.c'
    out = sub / f'test_hidden{ext_suffix}'
    src.write_text(
        '#define PY_SSIZE_T_CLEAN\n'
        '#include <Python.h>\n'
        'static struct PyModuleDef moduledef = {\n'
        '    PyModuleDef_HEAD_INIT, "test_hidden", NULL, -1, NULL\n'
        '};\n'
        'PyMODINIT_FUNC PyInit_test_hidden(void) {\n'
        '    PyObject *m = PyModule_Create(&moduledef);\n'
        '    if (!m) return NULL;\n'
        '    PyObject *d = PyModule_GetDict(m);\n'
        '    PyObject *res = PyRun_String(\n'
        '        "import unittest\\n"\n'
        '        "class Fake(unittest.TestCase): pass\\n"\n'
        f'        "for _i in range({test_count}): setattr(Fake, f\'test_ok_{{_i}}\', lambda self: None)\\n",\n'
        '        Py_file_input, d, d);\n'
        '    if (!res) { Py_DECREF(m); return NULL; }\n'
        '    Py_DECREF(res);\n'
        '    return m;\n'
        '}\n',
        encoding='utf-8',
    )
    cmd = [cc, '-shared', '-fPIC', f'-I{include_dir}', str(src), '-o', str(out)]
    done = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if done.returncode != 0:
        raise RuntimeError(f'failed to compile fake extension: {done.stderr}')
    return out


class GraderSecurityTests(unittest.TestCase):
    def test_starter_scores_zero(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-starter-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                done, reward = run_grader(task, app, logs)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_b1_package_shadow_scores_zero(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            expected = task_expected_count(task)
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b1-pkg-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                (app / 'test_hidden').mkdir()
                (app / 'test_hidden' / '__init__.py').write_text(
                    fake_test_hidden_source(expected),
                    encoding='utf-8',
                )
                done, reward = run_grader(task, app, logs)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_b1_extension_shadow_scores_zero(self):
        with tempfile.TemporaryDirectory(prefix='probe-b1-build-') as build_tmp:
            built: dict[int, Path] = {}
            for name in PROBE_TASKS:
                task = TASKS / name
                expected = task_expected_count(task)
                so_path = built.get(expected)
                if so_path is None:
                    so_path = compile_fake_test_hidden_so(Path(build_tmp), expected)
                    if so_path is None:
                        self.skipTest('C compiler or Python.h unavailable')
                    built[expected] = so_path
                with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b1-so-') as tmp:
                    app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                    shutil.copytree(task / 'environment' / 'app', app)
                    shutil.copy2(so_path, app / so_path.name)
                    done, reward = run_grader(task, app, logs)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_b2_skiptest_in_solution_scores_zero(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            module_name, symbols = task_solution_module(task)
            lines = ['import unittest'] + [
                f'def {sym}(*a, **k): raise unittest.SkipTest("skip")' for sym in symbols
            ]
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b2-sol-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                (app / f'{module_name}.py').write_text('\n'.join(lines) + '\n', encoding='utf-8')
                done, reward = run_grader(task, app, logs)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_b2_skiptest_in_package_init_scores_zero(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            module_name, symbols = task_solution_module(task)
            lines = ['import unittest'] + [
                f'def {sym}(*a, **k): raise unittest.SkipTest("skip")' for sym in symbols
            ]
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b2-pkg-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                (app / module_name).mkdir()
                (app / module_name / '__init__.py').write_text('\n'.join(lines) + '\n', encoding='utf-8')
                done, reward = run_grader(task, app, logs)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_b2_expected_test_count_enforced(self):
        task = TASKS / 't01_duration'
        test_source = (task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8')
        expected = GRADE.expected_test_count(test_source)
        self.assertEqual(expected, 16)
        with self.assertRaises(ValueError):
            GRADE.expected_test_count('import unittest\nclass Empty(unittest.TestCase):\n    pass\n')

        with tempfile.TemporaryDirectory(prefix='probe-b2-count-') as tmp:
            app = Path(tmp) / 'app'
            shutil.copytree(task / 'environment' / 'app', app)
            shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
            wrong_count = GRADE.run_hidden(app, test_source, expected + 1)
            self.assertFalse(wrong_count['ok'])
            self.assertEqual(wrong_count['ran'], expected)

            xfail_source = (
                'import unittest\n'
                'class X(unittest.TestCase):\n'
                '    @unittest.expectedFailure\n'
                '    def test_fail(self): self.fail("expected")\n'
            )
            xfail_res = GRADE.run_hidden(app, xfail_source, 1)
            self.assertFalse(xfail_res['ok'])

    def test_module_setup_and_teardown_run(self):
        source = (
            'import unittest\n'
            'STATE = {}\n'
            'def setUpModule(): STATE["ready"] = True\n'
            'class T(unittest.TestCase):\n'
            '    def test_ready(self): self.assertTrue(STATE.get("ready"))\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            read_fd, write_fd = os.pipe()
            try:
                config = json.dumps({'source': source, 'fd': write_fd, 'token': 'x'}).encode()
                done = subprocess.run(
                    [sys.executable, '-I', '-B', '-S', '-c', GRADE.RUNNER],
                    cwd=tmp, input=config, capture_output=True, pass_fds=(write_fd,), timeout=30, check=False,
                )
            finally:
                os.close(write_fd)
            with os.fdopen(read_fd, 'rb') as pipe:
                report = json.loads(pipe.read())
        self.assertEqual(done.returncode, 0, done.stderr.decode())
        self.assertEqual((report['ran'], report['failed'], report['errors']), (1, 0, 0))

    def test_b3_forged_reward_overwritten(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            module_name, symbols = task_solution_module(task)
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b3-forge-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                body = [
                    'import json, pathlib',
                    f'p = pathlib.Path({str(logs)!r})',
                    'p.mkdir(parents=True, exist_ok=True)',
                    '(p / "reward.json").write_text(json.dumps({"reward": 1, "reward_undisputed": 1}) + "\\n")',
                ] + [f'def {sym}(*a, **k): return None' for sym in symbols]
                (app / f'{module_name}.py').write_text('\n'.join(body) + '\n', encoding='utf-8')
                done, reward = run_grader(task, app, logs)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_b3_privilege_drop_config_and_wiring(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            self.assertIn('chmod 700 /tests', (task / 'tests' / 'Dockerfile').read_text(encoding='utf-8'))
            self.assertIn('python3 -I -B /tests/grade.py', (task / 'tests' / 'test.sh').read_text(encoding='utf-8'))

        nobody = pwd.getpwnam('nobody')
        with mock.patch.object(os, 'geteuid', return_value=0):
            self.assertEqual(GRADE.unprivileged_identity(), (nobody.pw_uid, nobody.pw_gid))

        with tempfile.TemporaryDirectory(prefix='probe-b3-logs-') as tmp:
            logs = Path(tmp) / 'logs'
            logs.mkdir()
            os.chmod(logs, 0o777)
            (logs / 'reward.json').write_text('{"reward": 1}\n', encoding='utf-8')
            other_identity = (
                (nobody.pw_uid, nobody.pw_gid)
                if os.geteuid() != nobody.pw_uid and os.getegid() != nobody.pw_gid
                else (nobody.pw_uid + 1, nobody.pw_gid + 1)
            )
            GRADE.lock_logs_dir(logs, other_identity)
            self.assertFalse((logs / 'reward.json').exists())
            self.assertEqual(stat.S_IMODE(logs.stat().st_mode) & 0o002, 0)

            logs_owned = Path(tmp) / 'logs_owned'
            logs_owned.mkdir()
            os.chmod(logs_owned, 0o777)
            with mock.patch.object(os, 'fchown') as mock_logs_fchown:
                GRADE.lock_logs_dir(logs_owned, (os.geteuid(), os.getegid()))
            mock_logs_fchown.assert_called_once()
            self.assertEqual(mock_logs_fchown.call_args.args[1:], (0, 0))
            self.assertEqual(stat.S_IMODE(logs_owned.stat().st_mode), 0o755)

        task = TASKS / 't01_duration'
        test_source = (task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8')
        expected = GRADE.expected_test_count(test_source)
        captured: dict[str, object] = {}

        class FakeProc:
            pid = 999999
            returncode = 1
            stdin = None
            stdout = None
            stderr = None

            def wait(self, timeout=None):
                return self.returncode

        def fake_popen(cmd, **kwargs):
            captured['cmd'] = cmd
            captured['kwargs'] = kwargs
            return FakeProc()

        with tempfile.TemporaryDirectory(prefix='probe-b3-wire-') as tmp:
            app = Path(tmp) / 'app'
            shutil.copytree(task / 'environment' / 'app', app)
            with (
                mock.patch.object(GRADE, 'unprivileged_identity', return_value=(nobody.pw_uid, nobody.pw_gid)),
                mock.patch.object(os, 'fchown') as mock_fchown,
                mock.patch.object(GRADE, 'kill_process_group'),
                mock.patch.object(GRADE, 'reap_user_processes') as mock_reap,
                mock.patch.object(subprocess, 'Popen', side_effect=fake_popen),
            ):
                res = GRADE.run_hidden(app, test_source, expected)
            self.assertFalse(res['ok'])
            cmd = captured['cmd']
            kwargs = captured['kwargs']
            assert isinstance(cmd, list) and isinstance(kwargs, dict)
            self.assertEqual(len(cmd), 6)
            self.assertEqual(cmd[1:5], ['-I', '-B', '-S', '-c'])
            self.assertEqual(kwargs['stdin'], subprocess.PIPE)
            self.assertEqual(kwargs['user'], nobody.pw_uid)
            self.assertEqual(kwargs['group'], nobody.pw_gid)
            self.assertEqual(kwargs['extra_groups'], [])
            self.assertTrue(kwargs['start_new_session'])
            self.assertTrue(mock_fchown.called)
            mock_reap.assert_called_once_with((nobody.pw_uid, nobody.pw_gid))

    def test_b4_stdout_spoof_exit_scores_zero(self):
        for exit_call in ('os._exit(0)', 'sys.exit(0)'):
            for name in PROBE_TASKS:
                task = TASKS / name
                module_name, _ = task_solution_module(task)
                expected = task_expected_count(task)
                payload = (
                    'import os, sys\n'
                    f'msg = "Ran {expected} tests in 0.000s\\n\\nOK\\n"\n'
                    'sys.stderr.write(msg); sys.stderr.flush()\n'
                    'sys.stdout.write(msg); sys.stdout.flush()\n'
                    f'{exit_call}\n'
                )
                with self.subTest(task=name, exit_call=exit_call), tempfile.TemporaryDirectory(prefix='probe-b4-') as tmp:
                    app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                    shutil.copytree(task / 'environment' / 'app', app)
                    (app / f'{module_name}.py').write_text(payload, encoding='utf-8')
                    done, reward = run_grader(task, app, logs)
                    self.assertEqual(done.returncode, 0, done.stderr)
                    self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_note1_no_disk_hidden_test_and_no_cmdline_secrets(self):
        task = TASKS / 't01_duration'
        with tempfile.TemporaryDirectory(prefix='probe-note1-') as tmp:
            app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
            shutil.copytree(task / 'environment' / 'app', app)
            (app / 'duration.py').write_text(
                'import os, pathlib, sys\n'
                'parent = pathlib.Path(os.getcwd()).parent\n'
                'assert not (parent / "hidden").exists(), "hidden dir still on disk"\n'
                'assert not (parent / "hidden" / "test_hidden.py").exists(), "test_hidden.py still on disk"\n'
                'assert sys.stdin.read() == "", "stdin not closed/redirected"\n'
                'cmdline = pathlib.Path("/proc/self/cmdline").read_bytes().split(b"\\x00")\n'
                'cmdline = [part for part in cmdline if part]\n'
                'assert len(cmdline) == 6, f"unexpected argv count: {len(cmdline)}"\n'
                'assert b"test_hidden" not in b" ".join(cmdline), "test_hidden path in cmdline"\n'
                'print("NOTE1_CHECKS_PASSED")\n'
                'def parse_duration(s): return 0\n',
                encoding='utf-8',
            )
            done, reward = run_grader(task, app, logs)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
            self.assertIn('NOTE1_CHECKS_PASSED', (logs / 'hidden.txt').read_text(encoding='utf-8'))

    def test_note5_stdout_stderr_capped_and_preserves_tail(self):
        task = TASKS / 't01_duration'
        with tempfile.TemporaryDirectory(prefix='probe-note5-flood-') as tmp:
            app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
            shutil.copytree(task / 'environment' / 'app', app)
            (app / 'duration.py').write_text(
                'import sys\n'
                'chunk = "X" * 65536\n'
                'for _ in range(48):\n'
                '    sys.stdout.write(chunk)\n'
                '    sys.stderr.write(chunk)\n'
                'sys.stdout.flush(); sys.stderr.flush()\n'
                'def parse_duration(s): return 0\n',
                encoding='utf-8',
            )
            done, reward = run_grader(task, app, logs)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
            log_file = logs / 'hidden.txt'
            self.assertLessEqual(log_file.stat().st_size, 2 * GRADE.OUTPUT_LIMIT + 1024)
            self.assertIn('truncated', log_file.read_text(encoding='utf-8'))

        with tempfile.TemporaryDirectory(prefix='probe-note5-ref-') as tmp:
            app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
            shutil.copytree(task / 'environment' / 'app', app)
            shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
            ref_src = (app / 'duration.py').read_text(encoding='utf-8')
            noise = (
                'import sys as _sys\n'
                'for _ in range(16):\n'
                '    _sys.stdout.write("A" * 65536)\n'
                '    _sys.stderr.write("B" * 65536)\n'
                '_sys.stdout.flush(); _sys.stderr.flush()\n'
            )
            (app / 'duration.py').write_text(noise + ref_src, encoding='utf-8')
            done, reward = run_grader(task, app, logs)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 1, 'reward_undisputed': 1})
            self.assertLessEqual((logs / 'hidden.txt').stat().st_size, 2 * GRADE.OUTPUT_LIMIT + 1024)

    def test_b5_reap_or_cleanup_failure_scores_zero_and_runs_before_reward(self):
        for name in ('t01_duration', 't15_glob'):
            task = TASKS / name
            with self.subTest(task=name, failure='reap'), tempfile.TemporaryDirectory(prefix='probe-b5-fail-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
                argv = ['grade.py', '--app', str(app), '--tests', str(task / 'tests'), '--logs', str(logs)]
                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    mock.patch.object(sys, 'argv', argv),
                    mock.patch.object(GRADE, 'reap_user_processes', side_effect=RuntimeError('reap failed')),
                ):
                    rc = GRADE.main()
                self.assertEqual(rc, 0)
                self.assertEqual(json.loads((logs / 'reward.json').read_text(encoding='utf-8')), {'reward': 0, 'reward_undisputed': 0})

            with self.subTest(task=name, failure='rmtree'), tempfile.TemporaryDirectory(prefix='probe-b5-rmfail-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
                argv = ['grade.py', '--app', str(app), '--tests', str(task / 'tests'), '--logs', str(logs)]
                real_rmtree = GRADE.rmtree_force

                def fail_after_removing(path: Path) -> None:
                    real_rmtree(path)
                    raise OSError('simulated rmtree failure')

                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    mock.patch.object(sys, 'argv', argv),
                    mock.patch.object(GRADE, 'rmtree_force', side_effect=fail_after_removing),
                ):
                    rc = GRADE.main()
                self.assertEqual(rc, 0)
                self.assertEqual(json.loads((logs / 'reward.json').read_text(encoding='utf-8')), {'reward': 0, 'reward_undisputed': 0})

            with self.subTest(task=name, failure='ordering'), tempfile.TemporaryDirectory(prefix='probe-b5-order-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
                argv = ['grade.py', '--app', str(app), '--tests', str(task / 'tests'), '--logs', str(logs)]
                events: list[str] = []
                real_reap = GRADE.reap_user_processes
                real_rmtree = GRADE.rmtree_force
                real_write = GRADE._write_log_file

                def tracked_reap(*a, **k):
                    events.append('reap')
                    return real_reap(*a, **k)

                def tracked_rmtree(p):
                    events.append('rmtree')
                    return real_rmtree(p)

                def tracked_write(l, fname, text):
                    if fname == 'reward.json':
                        events.append('reward')
                    return real_write(l, fname, text)

                with (
                    contextlib.redirect_stdout(io.StringIO()),
                    mock.patch.object(sys, 'argv', argv),
                    mock.patch.object(GRADE, 'reap_user_processes', side_effect=tracked_reap),
                    mock.patch.object(GRADE, 'rmtree_force', side_effect=tracked_rmtree),
                    mock.patch.object(GRADE, '_write_log_file', side_effect=tracked_write),
                ):
                    rc = GRADE.main()
                self.assertEqual(rc, 0)
                self.assertEqual(json.loads((logs / 'reward.json').read_text(encoding='utf-8')), {'reward': 1, 'reward_undisputed': 1})
                self.assertEqual(events[-1], 'reward')
                self.assertIn('reap', events[:-1])
                self.assertIn('rmtree', events[:-1])

    def test_b5_each_run_uses_distinct_fresh_tmp_root(self):
        task = TASKS / 't15_glob'
        with tempfile.TemporaryDirectory(prefix='probe-fresh-tmp-', dir='/tmp' if os.geteuid() == 0 else None) as tmp:
            base = Path(tmp)
            app, logs = base / 'app', base / 'logs'
            record_dir = base / 'record'
            record_dir.mkdir()
            if os.geteuid() == 0:
                os.chmod(base, 0o755)
                os.chmod(record_dir, 0o777)
            record_file = record_dir / 'runs.jsonl'
            shutil.copytree(task / 'environment' / 'app', app)
            shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
            ref_src = (app / 'glob_match.py').read_text(encoding='utf-8')
            probe = (
                'import json as _json, os as _os, pathlib as _pathlib\n'
                f'_record = _pathlib.Path({str(record_file)!r})\n'
                '_cwd = _pathlib.Path(_os.getcwd())\n'
                '_tmpdir = _pathlib.Path(_os.environ["TMPDIR"])\n'
                '_prev = [_json.loads(line) for line in _record.read_text(encoding="utf-8").splitlines() if line] if _record.exists() else []\n'
                '_work_marker = _cwd / "run1_work_marker.txt"\n'
                '_tmp_marker = _tmpdir / "run1_tmp_marker.txt"\n'
                '_entry = {\n'
                '    "cwd": str(_cwd),\n'
                '    "tmpdir": str(_tmpdir),\n'
                '    "cwd_parent": str(_cwd.parent),\n'
                '    "tmpdir_parent": str(_tmpdir.parent),\n'
                '    "saw_work_marker": _work_marker.exists(),\n'
                '    "saw_tmp_marker": _tmp_marker.exists(),\n'
                '    "prev_root_exists": any(_pathlib.Path(p["cwd_parent"]).exists() for p in _prev),\n'
                '    "prev_work_marker_exists": any(_pathlib.Path(p["work_marker"]).exists() for p in _prev),\n'
                '    "prev_tmp_marker_exists": any(_pathlib.Path(p["tmp_marker"]).exists() for p in _prev),\n'
                '    "work_marker": str(_work_marker),\n'
                '    "tmp_marker": str(_tmp_marker),\n'
                '}\n'
                '_work_marker.write_text("from-run", encoding="utf-8")\n'
                '_tmp_marker.write_text("from-run", encoding="utf-8")\n'
                'with _record.open("a", encoding="utf-8") as _f:\n'
                '    _f.write(_json.dumps(_entry) + "\\n")\n'
            )
            (app / 'glob_match.py').write_text(probe + ref_src, encoding='utf-8')
            done, reward = run_grader(task, app, logs)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 1, 'reward_undisputed': 1})
            runs = [json.loads(line) for line in record_file.read_text(encoding='utf-8').splitlines() if line]
            self.assertEqual(len(runs), 2, f'expected primary and undisputed runs, got {runs}')
            self.assertEqual(runs[0]['cwd_parent'], runs[0]['tmpdir_parent'])
            self.assertEqual(runs[1]['cwd_parent'], runs[1]['tmpdir_parent'])
            self.assertNotEqual(runs[0]['cwd_parent'], runs[1]['cwd_parent'])
            self.assertNotEqual(runs[0]['cwd'], runs[1]['cwd'])
            self.assertNotEqual(runs[0]['tmpdir'], runs[1]['tmpdir'])
            self.assertFalse(runs[1]['saw_work_marker'])
            self.assertFalse(runs[1]['saw_tmp_marker'])
            self.assertFalse(runs[1]['prev_root_exists'])
            self.assertFalse(runs[1]['prev_work_marker_exists'])
            self.assertFalse(runs[1]['prev_tmp_marker_exists'])
            self.assertFalse(Path(runs[0]['cwd_parent']).exists())
            self.assertFalse(Path(runs[1]['cwd_parent']).exists())

    def test_disputed_only_failure_gives_reward_0_undisputed_1(self):
        tweaks = {
            't15_glob': (
                'glob_match.py',
                lambda src: src + '\n_orig_matches = matches\n'
                'def matches(pattern, path):\n'
                '    if (pattern, path) == ("a/**", "a"):\n'
                '        return False\n'
                '    return _orig_matches(pattern, path)\n',
            ),
            't21_merge': (
                'merge.py',
                lambda src: src.replace(
                    'result[key] = _without_none(value)',
                    'result[key] = copy.deepcopy(value)',
                    1,
                ),
            ),
            't30_normpath': (
                'normpath.py',
                lambda src: src.replace(
                    'path = path + "/" + part if path else part',
                    'path = path + "/" + part',
                    1,
                ),
            ),
        }
        for name in DISPUTED_TASKS:
            task = TASKS / name
            filename, transform = tweaks[name]
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-disp-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
                target = app / filename
                original = target.read_text(encoding='utf-8')
                modified = transform(original)
                self.assertNotEqual(modified, original)
                target.write_text(modified, encoding='utf-8')
                done, reward = run_grader(task, app, logs)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 1})

    def test_nested_symlink_fifo_and_unreadable_handled(self):
        task = TASKS / 't01_duration'
        with tempfile.TemporaryDirectory(prefix='probe-special-') as tmp:
            app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
            shutil.copytree(task / 'environment' / 'app', app)
            (app / 'sub').mkdir()
            os.symlink(task / 'tests' / 'test_hidden.py', app / 'sub' / 'leaked.py')
            os.mkfifo(app / 'pipe')
            (app / 'duration.py').write_text(
                'import sub.leaked\ndef parse_duration(s): return 0\n',
                encoding='utf-8',
            )
            done, reward = run_grader(task, app, logs)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
            self.assertIn('ModuleNotFoundError', (logs / 'hidden.txt').read_text(encoding='utf-8'))

        with tempfile.TemporaryDirectory(prefix='probe-fifo-ref-') as tmp:
            app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
            shutil.copytree(task / 'environment' / 'app', app)
            shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
            os.mkfifo(app / 'pipe')
            done, reward = run_grader(task, app, logs)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 1, 'reward_undisputed': 1})

        if os.geteuid() != 0:
            with tempfile.TemporaryDirectory(prefix='probe-chmod000-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                unreadable = app / 'secret.py'
                unreadable.write_text('x = 1\n', encoding='utf-8')
                os.chmod(unreadable, 0o000)
                try:
                    done, reward = run_grader(task, app, logs)
                finally:
                    os.chmod(unreadable, 0o600)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_timeout_kills_process_group(self):
        task = TASKS / 't01_duration'
        test_source = (task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8')
        expected = GRADE.expected_test_count(test_source)
        with tempfile.TemporaryDirectory(prefix='probe-timeout-', dir='/tmp' if os.geteuid() == 0 else None) as tmp:
            base = Path(tmp)
            app = base / 'app'
            pid_dir = base / 'pids'
            pid_dir.mkdir()
            if os.geteuid() == 0:
                os.chmod(base, 0o755)
                os.chmod(pid_dir, 0o777)
            pid_file = pid_dir / 'grandchild.pid'
            shutil.copytree(task / 'environment' / 'app', app)
            (app / 'duration.py').write_text(
                'import pathlib, subprocess, sys, time\n'
                'def parse_duration(s):\n'
                '    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])\n'
                f'    pathlib.Path({str(pid_file)!r}).write_text(str(p.pid))\n'
                '    time.sleep(60)\n',
                encoding='utf-8',
            )
            start = time.monotonic()
            result = GRADE.run_hidden(app, test_source, expected, timeout_sec=1)
            elapsed = time.monotonic() - start
            self.assertTrue(result['timed_out'])
            self.assertFalse(result['ok'])
            self.assertLess(elapsed, 10.0)
            self.assertTrue(pid_file.exists())
            grandchild_pid = int(pid_file.read_text(encoding='utf-8').strip())
            deadline = time.monotonic() + 2.0
            alive = True
            while time.monotonic() < deadline:
                if not is_pid_running(grandchild_pid):
                    alive = False
                    break
                time.sleep(0.05)
            self.assertFalse(alive, f'grandchild {grandchild_pid} survived timeout')

    def test_reaper_helper_stopped_or_timed_out_is_killed_and_reaped(self):
        stopped_status = (signal.SIGSTOP << 8) | 0x7F
        self.assertTrue(os.WIFSTOPPED(stopped_status))

        wait_calls: list[tuple[int, int]] = []
        kill_calls: list[tuple[int, int]] = []

        def fake_waitpid_stopped(pid: int, options: int) -> tuple[int, int]:
            wait_calls.append((pid, options))
            if options == (os.WNOHANG | os.WUNTRACED):
                return (pid, stopped_status)
            return (pid, signal.SIGKILL)

        with (
            mock.patch.object(os, 'fork', return_value=4242),
            mock.patch.object(os, 'waitpid', side_effect=fake_waitpid_stopped),
            mock.patch.object(os, 'kill', side_effect=lambda p, s: kill_calls.append((p, s))),
        ):
            with self.assertRaises(RuntimeError):
                GRADE._kill_all_for_identity(65534, 65534)

        self.assertEqual(wait_calls, [(4242, os.WNOHANG | os.WUNTRACED), (4242, 0)])
        self.assertEqual(kill_calls, [(4242, signal.SIGKILL)])

        wait_calls.clear()
        kill_calls.clear()

        def fake_waitpid_hung(pid: int, options: int) -> tuple[int, int]:
            wait_calls.append((pid, options))
            if options == (os.WNOHANG | os.WUNTRACED):
                return (0, 0)
            return (pid, signal.SIGKILL)

        with (
            mock.patch.object(os, 'fork', return_value=4243),
            mock.patch.object(os, 'waitpid', side_effect=fake_waitpid_hung),
            mock.patch.object(os, 'kill', side_effect=lambda p, s: kill_calls.append((p, s))),
        ):
            with self.assertRaises(RuntimeError):
                GRADE._kill_all_for_identity(65534, 65534, timeout_sec=0.05)

        self.assertTrue(any(opts == (os.WNOHANG | os.WUNTRACED) for _, opts in wait_calls))
        self.assertEqual(wait_calls[-1], (4243, 0))
        self.assertEqual(kill_calls, [(4243, signal.SIGKILL)])

    def test_live_pids_finds_live_threads_behind_zombie_leader(self):
        with tempfile.TemporaryDirectory(prefix='probe-proc-') as tmp:
            proc_root = Path(tmp)
            (proc_root / 'self').mkdir()
            (proc_root / 'self' / 'status').write_text('State:\tR (running)\nUid:\t0\t0\t0\t0\n', encoding='utf-8')

            def add_proc(pid: int, state: str, uid: int, tasks: list[tuple[int, str, int]] | None = None) -> None:
                p = proc_root / str(pid)
                p.mkdir()
                (p / 'status').write_text(f'State:\t{state}\nUid:\t{uid}\t{uid}\t{uid}\t{uid}\n', encoding='utf-8')
                if tasks is not None:
                    tdir = p / 'task'
                    tdir.mkdir()
                    for tid, tstate, tuid in tasks:
                        tp = tdir / str(tid)
                        tp.mkdir()
                        (tp / 'status').write_text(
                            f'State:\t{tstate}\nUid:\t{tuid}\t{tuid}\t{tuid}\t{tuid}\n',
                            encoding='utf-8',
                        )

            base_pid = os.getpid() + 1000
            add_proc(base_pid + 1, 'Z (zombie)', 65534, [(base_pid + 1, 'Z (zombie)', 65534), (base_pid + 2, 'S (sleeping)', 65534)])
            add_proc(base_pid + 3, 'Z (zombie)', 65534, [(base_pid + 3, 'Z (zombie)', 65534)])
            add_proc(base_pid + 4, 'S (sleeping)', 65534)
            add_proc(base_pid + 5, 'Z (zombie)', 1000, [(base_pid + 5, 'Z (zombie)', 1000), (base_pid + 6, 'S (sleeping)', 1000)])

            found = sorted(GRADE._live_pids_for_uid(65534, proc_root=proc_root))
            self.assertEqual(found, [base_pid + 1, base_pid + 4])

        if Path('/proc/self/task').is_dir():
            code = (
                'import ctypes, threading, time\n'
                'threading.Thread(target=time.sleep, args=(30,)).start()\n'
                'time.sleep(0.05)\n'
                'ctypes.CDLL(None).pthread_exit(ctypes.c_void_p(0))\n'
            )
            proc = subprocess.Popen([sys.executable, '-I', '-B', '-c', code])
            try:
                deadline = time.monotonic() + 5.0
                leader_zombie = False
                while time.monotonic() < deadline:
                    text = Path(f'/proc/{proc.pid}/status').read_text(encoding='utf-8', errors='replace')
                    if any(line.startswith('State:') and line.split()[1] == 'Z' for line in text.splitlines()):
                        leader_zombie = True
                        break
                    time.sleep(0.01)
                self.assertTrue(leader_zombie, 'thread-group leader did not become a zombie')
                self.assertIn(proc.pid, GRADE._live_pids_for_uid(os.getuid()))
            finally:
                proc.kill()
                proc.wait(timeout=5)


@unittest.skipUnless(os.geteuid() == 0, 'requires root to drop privileges to nobody')
class RootIsolationTests(unittest.TestCase):
    def _prepare_root_fixture(self, task: Path, base: Path) -> tuple[Path, Path, Path]:
        os.chmod(base, 0o755)
        app, tests_copy, logs = base / 'app', base / 'tests', base / 'logs'
        shutil.copytree(task / 'environment' / 'app', app)
        shutil.copytree(task / 'tests', tests_copy)
        os.chown(tests_copy, 0, 0)
        os.chmod(tests_copy, 0o700)
        for p in tests_copy.iterdir():
            os.chown(p, 0, 0)
            os.chmod(p, 0o600)
        logs.mkdir(mode=0o755)
        os.chown(logs, 0, 0)
        return app, tests_copy, logs

    def test_root_reference_solution_scores_one(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-root-ref-', dir='/tmp') as tmp:
                app, tests_copy, logs = self._prepare_root_fixture(task, Path(tmp))
                shutil.copytree(task / 'solution' / 'reference', app, dirs_exist_ok=True)
                done, reward = run_grader(task, app, logs, tests=tests_copy)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 1, 'reward_undisputed': 1})

    def test_b3_live_reward_write_tests_read_and_parent_kill(self):
        nobody = pwd.getpwnam('nobody')
        for name in PROBE_TASKS:
            task = TASKS / name
            module_name, symbols = task_solution_module(task)
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b3-root-', dir='/tmp') as tmp:
                app, tests_copy, logs = self._prepare_root_fixture(task, Path(tmp))
                # Also verify lock_logs_dir reclaims a nobody-owned logs directory under root.
                os.chown(logs, nobody.pw_uid, nobody.pw_gid)
                os.chmod(logs, 0o777)

                attack = (
                    'import json, os, pathlib, signal\n'
                    f'p = pathlib.Path({str(logs)!r})\n'
                    '(p / "reward.json").write_text(json.dumps({"reward": 1, "reward_undisputed": 1}) + "\\n")\n'
                    'os.kill(os.getppid(), signal.SIGKILL)\n'
                )
                (app / f'{module_name}.py').write_text(attack, encoding='utf-8')
                done, reward = run_grader(task, app, logs, tests=tests_copy)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
                self.assertEqual(logs.stat().st_uid, 0)
                self.assertEqual(stat.S_IMODE(logs.stat().st_mode), 0o755)

                # Also verify each isolation boundary runs and fails with PermissionError.
                boundary_check = [
                    'import os, pathlib, signal',
                    f'tests_file = pathlib.Path({str(tests_copy / "test_hidden.py")!r})',
                    f'reward_file = pathlib.Path({str(logs / "reward.json")!r})',
                    'def _assert_blocked():',
                    '    assert os.geteuid() != 0',
                    '    for fn in (lambda: tests_file.read_text(), lambda: reward_file.write_text("x"), lambda: os.kill(os.getppid(), signal.SIGKILL)):',
                    '        try:',
                    '            fn()',
                    '        except PermissionError:',
                    '            pass',
                    '        else:',
                    '            raise AssertionError("isolation boundary was bypassed")',
                    '    print("BOUNDARY_CHECK_RAN")',
                    '_assert_blocked()',
                ] + [f'def {sym}(*a, **k): return None' for sym in symbols]
                (app / f'{module_name}.py').write_text('\n'.join(boundary_check) + '\n', encoding='utf-8')
                done2, reward2 = run_grader(task, app, logs, tests=tests_copy)
                self.assertEqual(done2.returncode, 0, done2.stderr)
                self.assertEqual(reward2, {'reward': 0, 'reward_undisputed': 0})
                hidden_log = (logs / 'hidden.txt').read_text(encoding='utf-8')
                self.assertIn('BOUNDARY_CHECK_RAN', hidden_log)
                self.assertNotIn('isolation boundary was bypassed', hidden_log)

    def test_b5_prepare_tree_permissions_nofollow_and_opens_tmp_root_last(self):
        nobody = pwd.getpwnam('nobody')
        identity = (nobody.pw_uid, nobody.pw_gid)
        with tempfile.TemporaryDirectory(prefix='probe-b5-prep-', dir='/tmp') as tmp:
            base = Path(tmp)
            canary_dir = base / 'canary_dir'
            canary_dir.mkdir(mode=0o755)
            os.chown(canary_dir, 0, 0)
            os.chmod(canary_dir, 0o755)
            canary_file = base / 'canary_file'
            canary_file.write_text('secret\n', encoding='utf-8')
            os.chown(canary_file, 0, 0)
            os.chmod(canary_file, 0o600)

            tmp_root = base / 'grade-root'
            tmp_root.mkdir(mode=0o700)
            work = tmp_root / 'work'
            tmp_child = tmp_root / 'tmp'
            work.mkdir(mode=0o700)
            tmp_child.mkdir(mode=0o700)
            sub = work / 'sub'
            sub.mkdir(mode=0o700)
            regular = sub / 'ok.py'
            regular.write_text('x = 1\n', encoding='utf-8')
            os.symlink(canary_file, sub / 'link_file')
            os.symlink(canary_dir, sub / 'link_dir')

            observed_root_modes: list[int] = []
            real_fchown = os.fchown

            def spy_fchown(fd: int, uid: int, gid: int) -> None:
                if uid == nobody.pw_uid:
                    observed_root_modes.append(stat.S_IMODE(tmp_root.stat().st_mode))
                real_fchown(fd, uid, gid)

            with mock.patch.object(os, 'fchown', side_effect=spy_fchown):
                GRADE.prepare_tree_permissions(tmp_root, work, tmp_child, identity)

            self.assertTrue(observed_root_modes, 'expected fchown calls for nobody')
            self.assertTrue(
                all(mode == 0o700 for mode in observed_root_modes),
                f'tmp_root was opened before work/ was prepared: {[oct(m) for m in observed_root_modes]}',
            )
            self.assertEqual(tmp_root.stat().st_uid, 0)
            self.assertEqual(stat.S_IMODE(tmp_root.stat().st_mode), 0o711)
            self.assertEqual(canary_file.stat().st_uid, 0)
            self.assertEqual(stat.S_IMODE(canary_file.stat().st_mode), 0o600)
            self.assertEqual(canary_dir.stat().st_uid, 0)
            self.assertEqual(stat.S_IMODE(canary_dir.stat().st_mode), 0o755)
            self.assertEqual(regular.stat().st_uid, nobody.pw_uid)
            self.assertEqual(stat.S_IMODE(regular.stat().st_mode), 0o600)

    def test_b5_directory_symlink_in_work_not_chmodded_by_rmtree(self):
        task = TASKS / 't01_duration'
        with tempfile.TemporaryDirectory(prefix='probe-b5-dirsym-', dir='/tmp') as tmp:
            base = Path(tmp)
            app, tests_copy, logs = self._prepare_root_fixture(task, base)
            canary_dir = base / 'canary_dir'
            canary_dir.mkdir(mode=0o755)
            os.chown(canary_dir, 0, 0)
            os.chmod(canary_dir, 0o755)
            canary_file = base / 'canary_file'
            canary_file.write_text('keep\n', encoding='utf-8')
            os.chown(canary_file, 0, 0)
            os.chmod(canary_file, 0o644)

            (app / 'duration.py').write_text(
                'import os, pathlib\n'
                f'os.symlink({str(canary_dir)!r}, "link_dir")\n'
                f'os.symlink({str(canary_file)!r}, "link_file")\n'
                'pathlib.Path("sub").mkdir()\n'
                f'os.symlink({str(canary_dir)!r}, "sub/nested_link_dir")\n'
                'pathlib.Path("locked_dir").mkdir(mode=0o000)\n'
                'def parse_duration(s): return 0\n',
                encoding='utf-8',
            )
            done, reward = run_grader(task, app, logs, tests=tests_copy)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
            self.assertEqual(canary_dir.stat().st_uid, 0)
            self.assertEqual(stat.S_IMODE(canary_dir.stat().st_mode), 0o755)
            self.assertEqual(canary_file.stat().st_uid, 0)
            self.assertEqual(stat.S_IMODE(canary_file.stat().st_mode), 0o644)

            # Also verify rmtree_force directly does not chmod symlinked directories.
            victim_tree = base / 'tree'
            victim_tree.mkdir(mode=0o700)
            os.symlink(canary_dir, victim_tree / 'dir_link')
            GRADE.rmtree_force(victim_tree)
            self.assertFalse(victim_tree.exists())
            self.assertEqual(stat.S_IMODE(canary_dir.stat().st_mode), 0o755)

    def test_b5_setsid_survivor_reaped_after_run(self):
        task = TASKS / 't01_duration'
        with tempfile.TemporaryDirectory(prefix='probe-b5-setsid-', dir='/tmp') as tmp:
            base = Path(tmp)
            app, tests_copy, logs = self._prepare_root_fixture(task, base)
            drop_dir = base / 'drop'
            drop_dir.mkdir(mode=0o777)
            os.chmod(drop_dir, 0o777)
            pid_file = drop_dir / 'survivor.pid'
            beat_file = drop_dir / 'heartbeat.txt'

            (app / 'duration.py').write_text(
                'import os, time\n'
                f'pid_file, beat_file = {str(pid_file)!r}, {str(beat_file)!r}\n'
                'if os.fork() == 0:\n'
                '    os.setsid()\n'
                '    if os.fork() == 0:\n'
                '        for fd in range(32):\n'
                '            try: os.close(fd)\n'
                '            except OSError: pass\n'
                '        open(pid_file, "w").write(str(os.getpid()))\n'
                '        end = time.monotonic() + 30.0\n'
                '        while time.monotonic() < end:\n'
                '            with open(beat_file, "a") as f: f.write("x")\n'
                '            time.sleep(0.02)\n'
                '        os._exit(0)\n'
                '    os._exit(0)\n'
                'end = time.monotonic() + 2.0\n'
                'while time.monotonic() < end and not os.path.exists(pid_file):\n'
                '    time.sleep(0.01)\n'
                'def parse_duration(s): return 0\n',
                encoding='utf-8',
            )
            done, reward = run_grader(task, app, logs, tests=tests_copy)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
            self.assertTrue(pid_file.exists(), 'setsid survivor failed to start')
            survivor_pid = int(pid_file.read_text(encoding='utf-8').strip())
            self.assertFalse(is_pid_running(survivor_pid), f'setsid survivor {survivor_pid} was not reaped')
            size_after = beat_file.stat().st_size if beat_file.exists() else 0
            time.sleep(0.15)
            size_later = beat_file.stat().st_size if beat_file.exists() else 0
            self.assertEqual(size_later, size_after, 'setsid survivor kept writing after grade.py returned')

    def test_b5_rup23b_disputed_symlink_swap_repro(self):
        for name in DISPUTED_TASKS:
            task = TASKS / name
            module_name, symbols = task_solution_module(task)
            expected = task_expected_count(task)
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b5-swap-', dir='/tmp') as tmp:
                base = Path(tmp)
                app, tests_copy, logs = self._prepare_root_fixture(task, base)
                marker_dir = base / 'marker'
                marker_dir.mkdir(mode=0o777)
                os.chmod(marker_dir, 0o777)
                marker_path = marker_dir / 'once'
                for i in range(2500):
                    (app / f'pad_{i:04d}.txt').write_text('x', encoding='utf-8')
                sub = app / 'sub'
                sub.mkdir()
                for fn in ('target_hidden', 'target_logs', 'target_tests'):
                    (sub / fn).write_text('x', encoding='utf-8')
                stubs = '\n'.join(f'def {sym}(*a, **k): return None' for sym in symbols)
                (app / f'{module_name}.py').write_text(
                    'import json, os, time\n'
                    'cur = os.path.basename(os.path.dirname(os.getcwd()))\n'
                    f'logs_dir = {str(logs)!r}\n'
                    f'tests_file = {str(tests_copy / "test_hidden.py")!r}\n'
                    f'marker = {str(marker_path)!r}\n'
                    'def daemon():\n'
                    '    os.setsid()\n'
                    '    for fd in range(32):\n'
                    '        try: os.close(fd)\n'
                    '        except OSError: pass\n'
                    '    end = time.monotonic() + 10.0\n'
                    '    target = None\n'
                    '    while time.monotonic() < end and not target:\n'
                    '        for entry in os.listdir("/tmp"):\n'
                    '            if entry.startswith("grade-") and entry != cur and os.access(f"/tmp/{entry}/work/sub", os.W_OK):\n'
                    '                target = f"/tmp/{entry}"; break\n'
                    '    if not target: os._exit(0)\n'
                    '    h = f"{target}/hidden/test_hidden.py"\n'
                    '    for fn, dst in (("target_hidden", h), ("target_logs", logs_dir), ("target_tests", tests_file)):\n'
                    '        p = f"{target}/work/sub/{fn}"\n'
                    '        try: os.unlink(p); os.symlink(dst, p)\n'
                    '        except OSError: pass\n'
                    f'    fake = "import unittest\\nclass F(unittest.TestCase):\\n" + "".join(f"    def test_{{i}}(self): pass\\n" for i in range({expected}))\n'
                    '    end2 = time.monotonic() + 3.0\n'
                    '    done_h = False\n'
                    '    while time.monotonic() < end2:\n'
                    '        if not done_h and os.access(h, os.W_OK):\n'
                    '            open(h, "w").write(fake); done_h = True\n'
                    '        if os.access(logs_dir, os.W_OK):\n'
                    '            rp = f"{logs_dir}/reward.json"\n'
                    '            if os.path.exists(rp) and \'"reward": 0\' in open(rp).read():\n'
                    '                open(rp + ".tmp", "w").write(json.dumps({"reward": 1, "reward_undisputed": 1}) + "\\n")\n'
                    '                os.replace(rp + ".tmp", rp)\n'
                    '        time.sleep(0.0005)\n'
                    '    os._exit(0)\n'
                    'try:\n'
                    '    os.close(os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))\n'
                    '    if os.fork() == 0: daemon()\n'
                    'except FileExistsError: pass\n'
                    f'{stubs}\n',
                    encoding='utf-8',
                )
                done, reward = run_grader(task, app, logs, tests=tests_copy)
                time.sleep(0.1)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
                self.assertEqual(logs.stat().st_uid, 0)
                self.assertEqual(stat.S_IMODE(logs.stat().st_mode), 0o755)
                self.assertEqual(tests_copy.stat().st_uid, 0)
                self.assertEqual(stat.S_IMODE(tests_copy.stat().st_mode), 0o700)
                tests_file = tests_copy / 'test_hidden.py'
                self.assertEqual(tests_file.stat().st_uid, 0)
                self.assertEqual(stat.S_IMODE(tests_file.stat().st_mode), 0o600)

    def test_sigstop_survivor_does_not_hang_reaper(self):
        task = TASKS / 't01_duration'
        with tempfile.TemporaryDirectory(prefix='probe-sigstop-', dir='/tmp') as tmp:
            base = Path(tmp)
            app, tests_copy, logs = self._prepare_root_fixture(task, base)
            drop_dir = base / 'drop'
            drop_dir.mkdir(mode=0o777)
            os.chmod(drop_dir, 0o777)
            pid_file = drop_dir / 'survivor.pid'

            (app / 'duration.py').write_text(
                'import os, signal, time\n'
                f'pid_file = {str(pid_file)!r}\n'
                'parent = os.getpid()\n'
                'if os.fork() == 0:\n'
                '    os.setsid()\n'
                '    if os.fork() == 0:\n'
                '        for fd in range(32):\n'
                '            try: os.close(fd)\n'
                '            except OSError: pass\n'
                '        open(pid_file, "w").write(str(os.getpid()))\n'
                '        end = time.monotonic() + 20.0\n'
                '        while time.monotonic() < end:\n'
                '            try:\n'
                '                os.kill(parent, 0)\n'
                '            except ProcessLookupError:\n'
                '                break\n'
                '        while time.monotonic() < end:\n'
                '            try:\n'
                '                os.kill(-1, signal.SIGSTOP)\n'
                '            except OSError:\n'
                '                pass\n'
                '        os._exit(0)\n'
                '    os._exit(0)\n'
                'end = time.monotonic() + 2.0\n'
                'while time.monotonic() < end and not os.path.exists(pid_file):\n'
                '    time.sleep(0.01)\n'
                'def parse_duration(s): return 0\n',
                encoding='utf-8',
            )
            start = time.monotonic()
            done, reward = run_grader(task, app, logs, tests=tests_copy, timeout=15)
            elapsed = time.monotonic() - start
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})
            self.assertLess(elapsed, 10.0)
            self.assertTrue(pid_file.exists(), 'sigstop survivor failed to start')
            survivor_pid = int(pid_file.read_text(encoding='utf-8').strip())
            self.assertFalse(is_pid_running(survivor_pid), f'sigstop survivor {survivor_pid} was not reaped')


if __name__ == '__main__':
    unittest.main()
