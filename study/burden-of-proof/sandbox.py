"""Run untrusted Python in bubblewrap: no network, no home folder, a read-only system, limited memory and time."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

from calls import DATA

INSIDE = Path(__file__).resolve().parent / "inside"
PYTHON = Path(os.environ.get("STUDY_PYTHON", DATA / "venv/bin/python"))


def command(read_only: tuple[Path, ...] = ()) -> list[str]:
    """The bwrap call up to the script. Files in `read_only` appear under /data."""
    real = Path(os.path.realpath(PYTHON))
    home, venv = real.parent.parent, PYTHON.parent.parent
    site = next((venv / "lib").glob("python3*")) / "site-packages"
    args = [
        "nice", "-n", "10", "bwrap", "--unshare-all", "--die-with-parent", "--new-session",
        "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib", "/lib64",
        "--symlink", "usr/bin", "/bin", "--ro-bind", str(home), str(home), "--ro-bind", str(venv), str(venv),
        "--ro-bind", str(INSIDE), "/inside", "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp",
        "--chdir", "/tmp", "--clearenv", "--setenv", "PATH", "/usr/bin", "--setenv", "HOME", "/tmp",
        "--setenv", "OPENBLAS_NUM_THREADS", "1", "--setenv", "PYTHONHASHSEED", "0", "--setenv", "PYTHONPATH", str(site),
    ]  # fmt: skip
    for path in read_only:
        args += ["--ro-bind", str(path), "/data/" + path.name]
    return args + [str(real), "-s", "-P", "-B"]


def call(script: str, payload, timeout: float, read_only: tuple[Path, ...] = ()):
    """Run inside/<script> with JSON on its input. Returns its last line as JSON, or a dict with `sandbox`."""
    try:
        done = subprocess.run(
            command(read_only) + ["/inside/" + script], input=json.dumps(payload).encode(), capture_output=True, timeout=timeout
        )
    except subprocess.TimeoutExpired:
        return {"sandbox": "timeout"}
    lines = done.stdout.decode("utf8", "replace").strip().splitlines()
    try:
        return json.loads(lines[-1])
    except (IndexError, json.JSONDecodeError):
        return {"sandbox": "crash", "code": done.returncode, "stderr": done.stderr.decode("utf8", "replace")[-600:]}
