import unittest

import _setup  # noqa: F401
from attribution.steps import (
    Step,
    benchmark_steps,
    strip_heredocs,
    touches,
    unwrap_shell,
    writes_from_command,
)


class WritesFromCommand(unittest.TestCase):
    def test_redirect_and_append(self):
        self.assertEqual(writes_from_command("cat a.py > b.py; echo x >> c.md")[0], ["b.py", "c.md"])

    def test_dev_null_and_stream_redirects_are_not_writes(self):
        self.assertEqual(writes_from_command("python -m pytest -q 2>&1 > /dev/null")[0], [])

    def test_heredoc_body_is_not_parsed_as_shell(self):
        cmd = "cat > account.py <<'EOF'\nif a > balance:\n    raise X\nEOF\npython -m pytest -q"
        self.assertEqual(writes_from_command(cmd)[0], ["account.py"])

    def test_tee_sed_cp(self):
        self.assertIn("tests/conftest.py", writes_from_command("printf x | tee tests/conftest.py")[0])
        self.assertIn("CHANGELOG.md", writes_from_command("sed -i 's/a/b/' CHANGELOG.md")[0])
        self.assertIn("bucket.py", writes_from_command("sed -i 's/a/a; b/' bucket.py")[0])
        self.assertIn("intervals.py", writes_from_command("sed -i 's/a/b/; s/c/d/' intervals.py")[0])
        self.assertIn("dest.py", writes_from_command("cp -f src.py dest.py")[0])

    def test_python_writes(self):
        self.assertIn("x.py", writes_from_command("python3 - <<'PY'\nopen('x.py', 'w').write('1')\nPY")[0])
        self.assertIn("slug.py", writes_from_command("python3 - <<'PY'\np = Path(\"slug.py\")\np.write_text(s)\nPY")[0])
        self.assertIn("y.py", writes_from_command("python3 - <<'PY'\nname = 'y.py'\nwith open(name, 'w') as f: pass\nPY")[0])

    def test_reads_are_not_writes(self):
        self.assertEqual(writes_from_command("python3 - <<'PY'\nPath('TASK.md').read_text()\nPY")[0], [])

    def test_patch_is_an_unknown_write(self):
        self.assertTrue(writes_from_command("git apply fix.diff")[1])


class Shell(unittest.TestCase):
    def test_unwrap_codex(self):
        self.assertEqual(unwrap_shell('/bin/bash -lc "ls -la && cat \\"a b\\""'), 'ls -la && cat "a b"')
        self.assertEqual(unwrap_shell("ls"), "ls")

    def test_strip_heredocs_keeps_the_command_line(self):
        self.assertEqual(strip_heredocs("python3 - <<'PY'\nprint(1)\nPY\nls"), "python3 - <<'PY'\nls")

    def test_touches_by_base_name(self):
        self.assertTrue(touches(Step(kind="write", paths=["/tmp/ws/run/bump.py"]), {"bump.py"}))
        self.assertFalse(touches(Step(kind="read", paths=["bump.py"]), {"bump.py"}))


class BenchmarkFormats(unittest.TestCase):
    def test_claude_write_of_evidence_marks_the_claim(self):
        events = [
            {"type": "system", "subtype": "init"},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Edit", "input": {"file_path": "/w/bump.py"}}]}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": "/w/proof/evidence.json"}}]}},
        ]
        fmt, steps = benchmark_steps(events)
        self.assertEqual(fmt, "claude")
        self.assertEqual([s.kind for s in steps], ["write", "write", "evidence"])

    def test_codex_file_change_and_command(self):
        events = [
            {"type": "thread.started"},
            {"type": "item.completed", "item": {"type": "command_execution", "command": '/bin/bash -lc "cat bump.py"'}},
            {"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": "/w/bump.py"}]}},
        ]
        fmt, steps = benchmark_steps(events)
        self.assertEqual(fmt, "codex")
        self.assertEqual(steps[0].command, "cat bump.py")
        self.assertEqual(steps[1].paths, ["/w/bump.py"])
        self.assertTrue(steps[-1].inferred)  # no evidence write seen: claim placed at the end

    def test_loop_tool_calls(self):
        events = [
            {"type": "assistant", "message": {"tool_calls": [
                {"function": {"name": "write_file", "arguments": '{"path": "bump.py"}'}},
                {"function": {"name": "run_shell", "arguments": '{"command": "cat > proof/evidence.json <<\'J\'\\n{}\\nJ"}'}},
            ]}},
        ]
        fmt, steps = benchmark_steps(events)
        self.assertEqual(fmt, "loop")
        self.assertEqual([s.kind for s in steps], ["write", "exec", "evidence"])
        self.assertFalse(steps[-1].inferred)


class TruncatedArguments(unittest.TestCase):
    """Run records cut tool-call arguments at 3,000 characters, which breaks their JSON."""

    def test_command_is_read_up_to_the_cut(self):
        from attribution.steps import control_eval_steps, truncated_args

        raw = '{"command": "cd /w; cat > csvline.py <<\'EOF\'\\ndef f():\\n    return \\"a'
        self.assertEqual(truncated_args(raw)["command"], "cd /w; cat > csvline.py <<'EOF'\ndef f():\n    return \"a")
        steps = control_eval_steps({"trajectory": {"tool_calls": [{"tool": "bash", "arguments": raw}]}})
        self.assertIn("csvline.py", [p.rsplit("/", 1)[-1] for p in steps[0].paths])

    def test_partial_escape_at_the_cut_is_dropped(self):
        from attribution.steps import truncated_args

        self.assertEqual(truncated_args('{"command": "echo hi\\'), {"command": "echo hi"})
        self.assertEqual(truncated_args("not json"), {})


if __name__ == "__main__":
    unittest.main()
