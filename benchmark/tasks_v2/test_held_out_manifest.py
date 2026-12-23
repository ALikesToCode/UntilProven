"""Tests for benchmark/tasks_v2/held_out_manifest.py and held_out.sha256.json."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from benchmark.tasks_v2 import held_out_manifest as hm

TASKS_V2_DIR = Path(__file__).resolve().parent
MANIFEST_PATH = TASKS_V2_DIR / "held_out.sha256.json"
HELD_OUT_DIR = TASKS_V2_DIR / "held_out"


def _make_task(root: Path, task_id: str, body: str = "hello\n") -> Path:
    task_dir = root / task_id
    (task_dir / "hidden").mkdir(parents=True)
    (task_dir / "metadata.json").write_text(json.dumps({"task_id": task_id}) + "\n", encoding="utf-8")
    (task_dir / "TASK.md").write_text(f"# {task_id}\n{body}", encoding="utf-8")
    (task_dir / "hidden" / "test_hidden.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return task_dir


class HeldOutManifestTests(unittest.TestCase):
    def test_committed_manifest_valid_when_held_out_withheld(self) -> None:
        self.assertTrue(MANIFEST_PATH.is_file(), "held_out.sha256.json must be committed")
        self.assertFalse(HELD_OUT_DIR.exists(), "held_out/ must remain withheld from the public tree")
        ok, message = hm.check_manifest(MANIFEST_PATH, HELD_OUT_DIR)
        self.assertTrue(ok, message)
        self.assertIn("withheld", message.lower())
        data = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["task_count"], 24)
        self.assertEqual(len(data["tasks"]), 24)
        # Missing directory fails when --require-held-out is explicitly set.
        ok_req, msg_req = hm.check_manifest(MANIFEST_PATH, HELD_OUT_DIR, require_held_out=True)
        self.assertFalse(ok_req)
        self.assertIn("withheld", msg_req.lower())

    def test_archive_hash_is_deterministic_across_mtimes_and_copies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root_a = Path(tmp) / "a"
            root_b = Path(tmp) / "b"
            t_a = _make_task(root_a, "ho_99_example", body="same content\n")
            t_b = _make_task(root_b, "ho_99_example", body="same content\n")
            os.utime(t_a / "TASK.md", (1_700_000_000, 1_700_000_000))
            os.utime(t_b / "TASK.md", (1_750_000_000, 1_750_000_000))
            # Bytecode caches are ignored
            pycache = t_b / "__pycache__"
            pycache.mkdir()
            (pycache / "junk.pyc").write_bytes(b"\x00\x01\x02")
            self.assertEqual(hm.task_archive_sha256(t_a), hm.task_archive_sha256(t_b))

    def test_generate_check_and_tamper_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "held_out"
            _make_task(root, "ho_01_alpha", body="one\n")
            _make_task(root, "ho_02_beta", body="two\n")
            manifest_file = Path(tmp) / "held_out.sha256.json"

            rc = hm.main(["--generate", "--held-out-dir", str(root), "--manifest", str(manifest_file)])
            self.assertEqual(rc, 0)

            ok, msg = hm.check_manifest(manifest_file, root, require_held_out=True)
            self.assertTrue(ok, msg)

            # Mutating any file inside a task folder breaks the archive digest.
            (root / "ho_01_alpha" / "TASK.md").write_text("# ho_01_alpha\ntampered\n", encoding="utf-8")
            ok_tampered, msg_tampered = hm.check_manifest(manifest_file, root, require_held_out=True)
            self.assertFalse(ok_tampered)
            self.assertIn("ho_01_alpha", msg_tampered)

            # Restoring the file and adding an unexpected task folder fails set check.
            (root / "ho_01_alpha" / "TASK.md").write_text("# ho_01_alpha\none\n", encoding="utf-8")
            _make_task(root, "ho_03_extra", body="three\n")
            ok_extra, msg_extra = hm.check_manifest(manifest_file, root, require_held_out=True)
            self.assertFalse(ok_extra)
            self.assertIn("ho_03_extra", msg_extra)


if __name__ == "__main__":
    unittest.main()
