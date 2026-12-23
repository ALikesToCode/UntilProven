#!/usr/bin/env python3
"""Generate and verify deterministic archive SHA-256 digests for withheld held-out v2 tasks.

The 24 held-out tasks under ``benchmark/tasks_v2/held_out/`` stay private until a study
has used them. This script records one deterministic tar-archive SHA-256 per task folder
in ``benchmark/tasks_v2/held_out.sha256.json`` and checks either:

- the local held-out directory (when present) against the committed manifest, or
- the manifest schema and digest formatting alone when the held-out directory is withheld.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import sys
import tarfile
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "2.0.0"
ARCHIVE_FORMAT = "tar-gnu-sorted-mtime0-uid0"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
TASK_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")
SKIP_NAMES = {"__pycache__", ".git", ".DS_Store"}


def _iter_task_files(task_dir: Path) -> list[tuple[str, Path, os.stat_result]]:
    """Return sorted (posix_rel_path, abs_path, lstat) entries for all regular files."""
    files: list[tuple[str, Path, os.stat_result]] = []
    for root, dirs, filenames in os.walk(task_dir, followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in SKIP_NAMES)
        root_path = Path(root)
        for name in sorted(filenames):
            if name in SKIP_NAMES or name.endswith(".pyc"):
                continue
            full = root_path / name
            st = os.lstat(full)
            if stat.S_ISLNK(st.st_mode):
                raise ValueError(f"{task_dir.name}: symlink not allowed in task archive: {full}")
            if not stat.S_ISREG(st.st_mode):
                raise ValueError(f"{task_dir.name}: non-regular file not allowed in task archive: {full}")
            rel = full.relative_to(task_dir).as_posix()
            files.append((rel, full, st))
    files.sort(key=lambda item: item[0])
    if not files:
        raise ValueError(f"{task_dir.name}: task folder contains no regular files")
    return files


def deterministic_task_archive_bytes(task_dir: Path) -> bytes:
    """Build deterministic uncompressed tar bytes for a single task folder."""
    if not task_dir.is_dir():
        raise FileNotFoundError(f"Task directory not found: {task_dir}")
    task_id = task_dir.name
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w", format=tarfile.GNU_FORMAT) as tf:
        for rel, full, st in _iter_task_files(task_dir):
            data = full.read_bytes()
            info = tarfile.TarInfo(name=f"{task_id}/{rel}")
            info.size = len(data)
            info.mtime = 0
            info.mode = 0o755 if (st.st_mode & 0o111) else 0o644
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def task_archive_sha256(task_dir: Path) -> str:
    """Return the hex SHA-256 of the deterministic archive for ``task_dir``."""
    return hashlib.sha256(deterministic_task_archive_bytes(task_dir)).hexdigest()


def discover_held_out_tasks(held_out_dir: Path) -> list[Path]:
    """Return sorted task subdirectories containing metadata.json."""
    return sorted(
        p for p in held_out_dir.iterdir() if p.is_dir() and (p / "metadata.json").is_file()
    )


def build_manifest(held_out_dir: Path) -> dict[str, Any]:
    """Compute the manifest dict from a local held-out task directory."""
    if not held_out_dir.is_dir():
        raise FileNotFoundError(f"Held-out directory not found: {held_out_dir}")
    task_dirs = discover_held_out_tasks(held_out_dir)
    if not task_dirs:
        raise ValueError(f"No held-out task folders with metadata.json found under {held_out_dir}")
    tasks = [
        {"task_id": td.name, "sha256": task_archive_sha256(td)}
        for td in task_dirs
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "status": "withheld",
        "note": (
            "Held-out v2 task folders are withheld from the public repository until a study "
            "has used them. Each entry records the SHA-256 of a deterministic tar archive "
            "produced by benchmark/tasks_v2/held_out_manifest.py."
        ),
        "archive_format": ARCHIVE_FORMAT,
        "task_count": len(tasks),
        "tasks": tasks,
    }


def validate_manifest_data(data: Any) -> list[str]:
    """Validate structure, ordering, uniqueness, and SHA-256 syntax of a manifest dict."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["Manifest root must be a JSON object"]
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION!r}")
    if data.get("status") != "withheld":
        errors.append("status must be 'withheld'")
    if data.get("archive_format") != ARCHIVE_FORMAT:
        errors.append(f"archive_format must be {ARCHIVE_FORMAT!r}")
    tasks = data.get("tasks")
    if not isinstance(tasks, list) or not tasks:
        errors.append("tasks must be a non-empty list")
        return errors
    if data.get("task_count") != len(tasks):
        errors.append(f"task_count ({data.get('task_count')}) != len(tasks) ({len(tasks)})")

    seen: list[str] = []
    for idx, entry in enumerate(tasks):
        if not isinstance(entry, dict) or set(entry.keys()) != {"task_id", "sha256"}:
            errors.append(f"tasks[{idx}]: must contain exactly keys 'task_id' and 'sha256'")
            continue
        tid = entry["task_id"]
        digest = entry["sha256"]
        if not isinstance(tid, str) or not TASK_ID_RE.match(tid):
            errors.append(f"tasks[{idx}]: invalid task_id {tid!r}")
        else:
            seen.append(tid)
        if not isinstance(digest, str) or not SHA256_RE.match(digest):
            errors.append(f"tasks[{idx}]: invalid sha256 {digest!r}")

    if len(set(seen)) != len(seen):
        errors.append("tasks contains duplicate task_id entries")
    if seen != sorted(seen):
        errors.append("tasks must be sorted by task_id")
    return errors


def check_manifest(
    manifest_path: Path,
    held_out_dir: Path | None = None,
    *,
    require_held_out: bool = False,
) -> tuple[bool, str]:
    """Verify the manifest and, when present, verify every held-out task archive hash."""
    if not manifest_path.is_file():
        return False, f"Held-out manifest not found: {manifest_path}"
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return False, f"Invalid JSON in {manifest_path}: {exc}"

    errors = validate_manifest_data(data)
    if errors:
        return False, "Manifest validation failed: " + "; ".join(errors)

    task_count = int(data["task_count"])
    if held_out_dir is None or not held_out_dir.is_dir():
        msg = (
            f"Held-out tasks are withheld ({task_count} tasks recorded in "
            f"{manifest_path.name}; local held_out/ folder is not present)."
        )
        if require_held_out:
            return False, f"{msg} Pass a local --held-out-dir when --require-held-out is set."
        return True, f"{msg} Manifest structure and SHA-256 digests verified."

    local_dirs = discover_held_out_tasks(held_out_dir)
    if not local_dirs:
        msg = (
            f"Held-out tasks are withheld ({task_count} tasks recorded in "
            f"{manifest_path.name}; {held_out_dir} contains no task folders)."
        )
        if require_held_out:
            return False, msg
        return True, f"{msg} Manifest structure and SHA-256 digests verified."

    expected = {entry["task_id"]: entry["sha256"] for entry in data["tasks"]}
    actual_ids = [td.name for td in local_dirs]
    missing = sorted(set(expected) - set(actual_ids))
    extra = sorted(set(actual_ids) - set(expected))
    if missing or extra:
        parts = []
        if missing:
            parts.append(f"missing={missing}")
        if extra:
            parts.append(f"unexpected={extra}")
        return False, f"Held-out task set mismatch: {', '.join(parts)}"

    mismatches: list[str] = []
    for td in local_dirs:
        actual_sha = task_archive_sha256(td)
        if actual_sha != expected[td.name]:
            mismatches.append(f"{td.name}: expected {expected[td.name]}, got {actual_sha}")
    if mismatches:
        return False, "Held-out archive SHA-256 mismatch: " + "; ".join(mismatches)

    return True, f"Verified all {task_count} held-out task archive SHA-256 digests against {manifest_path.name}."


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Generate or verify deterministic archive SHA-256 digests for withheld held-out v2 tasks."
    )
    parser.add_argument(
        "--held-out-dir",
        type=Path,
        default=here / "held_out",
        help="Path to local held_out task directory (default: benchmark/tasks_v2/held_out)",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=here / "held_out.sha256.json",
        help="Path to manifest JSON file (default: benchmark/tasks_v2/held_out.sha256.json)",
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--generate", action="store_true", help="Generate manifest from --held-out-dir")
    mode.add_argument("--check", action="store_true", help="Verify manifest (and --held-out-dir if present)")
    parser.add_argument(
        "--require-held-out",
        action="store_true",
        help="Fail --check if --held-out-dir is absent or empty",
    )
    args = parser.parse_args(argv)

    if args.generate:
        manifest = build_manifest(args.held_out_dir)
        args.manifest.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {manifest['task_count']} held-out task digests to {args.manifest}")
        return 0

    ok, message = check_manifest(
        args.manifest,
        args.held_out_dir,
        require_held_out=args.require_held_out,
    )
    print(message, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
