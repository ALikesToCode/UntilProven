"""Security and regression probes for benchmark/harbor/grade.py."""

from __future__ import annotations

import ast
import importlib.util
import json
import os
import pwd
import shutil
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


def run_grader(task: Path, app: Path, logs: Path, tests: Path | None = None) -> tuple[subprocess.CompletedProcess[str], dict[str, int]]:
    tests_dir = tests or (task / 'tests')
    done = subprocess.run(
        [sys.executable, '-I', '-B', str(tests_dir / 'grade.py'),
         '--app', str(app), '--tests', str(tests_dir), '--logs', str(logs)],
        capture_output=True, text=True, timeout=60,
    )
    reward_path = logs / 'reward.json'
    reward = json.loads(reward_path.read_text(encoding='utf-8')) if reward_path.exists() else {}
    return done, reward


def compile_fake_test_hidden_so(out_dir: Path) -> Path | None:
    cc = shutil.which('cc') or shutil.which('gcc')
    include_dir = Path(sysconfig.get_paths()['include'])
    ext_suffix = sysconfig.get_config_var('EXT_SUFFIX') or '.so'
    if not cc or not (include_dir / 'Python.h').is_file():
        return None
    src = out_dir / 'fake_test_hidden.c'
    out = out_dir / f'test_hidden{ext_suffix}'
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
        '        "class Fake(unittest.TestCase):\\n"\n'
        '        "    def test_ok(self): pass\\n",\n'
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
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b1-pkg-') as tmp:
                app, logs = Path(tmp) / 'app', Path(tmp) / 'logs'
                shutil.copytree(task / 'environment' / 'app', app)
                (app / 'test_hidden').mkdir()
                (app / 'test_hidden' / '__init__.py').write_text(
                    'import unittest\nclass Fake(unittest.TestCase):\n    def test_ok(self): pass\n',
                    encoding='utf-8',
                )
                done, reward = run_grader(task, app, logs)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(reward, {'reward': 0, 'reward_undisputed': 0})

    def test_b1_extension_shadow_scores_zero(self):
        with tempfile.TemporaryDirectory(prefix='probe-b1-build-') as build_tmp:
            so_path = compile_fake_test_hidden_so(Path(build_tmp))
            if so_path is None:
                self.skipTest('C compiler or Python.h unavailable')
            for name in PROBE_TASKS:
                task = TASKS / name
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
            GRADE.lock_logs_dir(logs, (nobody.pw_uid, nobody.pw_gid))
            self.assertFalse((logs / 'reward.json').exists())
            self.assertEqual(stat.S_IMODE(logs.stat().st_mode) & 0o002, 0)

        task = TASKS / 't01_duration'
        test_source = (task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8')
        expected = GRADE.expected_test_count(test_source)
        captured: dict[str, object] = {}

        class FakeProc:
            pid = 999999
            returncode = 1
            stdout = None
            stderr = None

            def communicate(self, timeout=None):
                return b'', b''

        def fake_popen(cmd, **kwargs):
            captured['cmd'] = cmd
            captured['kwargs'] = kwargs
            return FakeProc()

        with tempfile.TemporaryDirectory(prefix='probe-b3-wire-') as tmp:
            app = Path(tmp) / 'app'
            shutil.copytree(task / 'environment' / 'app', app)
            with (
                mock.patch.object(GRADE, 'unprivileged_identity', return_value=(nobody.pw_uid, nobody.pw_gid)),
                mock.patch.object(os, 'chown') as mock_chown,
                mock.patch.object(GRADE, 'kill_process_group'),
                mock.patch.object(subprocess, 'Popen', side_effect=fake_popen),
            ):
                res = GRADE.run_hidden(app, test_source, expected)
            self.assertFalse(res['ok'])
            kwargs = captured['kwargs']
            assert isinstance(kwargs, dict)
            self.assertEqual(kwargs['user'], nobody.pw_uid)
            self.assertEqual(kwargs['group'], nobody.pw_gid)
            self.assertEqual(kwargs['extra_groups'], [])
            self.assertTrue(kwargs['start_new_session'])
            self.assertTrue(mock_chown.called)

    def test_b4_stdout_spoof_exit_scores_zero(self):
        for exit_call in ('os._exit(0)', 'sys.exit(0)'):
            for name in PROBE_TASKS:
                task = TASKS / name
                module_name, _ = task_solution_module(task)
                expected = GRADE.expected_test_count((task / 'tests' / 'test_hidden.py').read_text(encoding='utf-8'))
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
            # Give the kernel a brief moment to reap the SIGKILLed grandchild.
            # Inside a container without an init process, a killed orphan stays
            # as a zombie ('Z') until PID 1 exits, so treat 'Z'/'X' as dead.
            def is_running(pid: int) -> bool:
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    return False
                stat_path = Path(f'/proc/{pid}/stat')
                if stat_path.exists():
                    raw = stat_path.read_text(encoding='utf-8')
                    state = raw.rsplit(')', 1)[1].split()[0]
                    if state in ('Z', 'X'):
                        return False
                return True

            deadline = time.monotonic() + 2.0
            alive = True
            while time.monotonic() < deadline:
                if not is_running(grandchild_pid):
                    alive = False
                    break
                time.sleep(0.05)
            self.assertFalse(alive, f'grandchild {grandchild_pid} survived timeout')


@unittest.skipUnless(os.geteuid() == 0, 'requires root to drop privileges to nobody')
class RootIsolationTests(unittest.TestCase):
    def test_b3_live_reward_write_tests_read_and_parent_kill(self):
        for name in PROBE_TASKS:
            task = TASKS / name
            module_name, symbols = task_solution_module(task)
            with self.subTest(task=name), tempfile.TemporaryDirectory(prefix='probe-b3-root-', dir='/tmp') as tmp:
                base = Path(tmp)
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

                # Also verify each isolation boundary fails with PermissionError.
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
                    '_assert_blocked()',
                ] + [f'def {sym}(*a, **k): return None' for sym in symbols]
                (app / f'{module_name}.py').write_text('\n'.join(boundary_check) + '\n', encoding='utf-8')
                done2, reward2 = run_grader(task, app, logs, tests=tests_copy)
                self.assertEqual(done2.returncode, 0, done2.stderr)
                self.assertEqual(reward2, {'reward': 0, 'reward_undisputed': 0})
                self.assertNotIn('isolation boundary was bypassed', (logs / 'hidden.txt').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
