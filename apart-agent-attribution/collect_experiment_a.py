#!/usr/bin/env python3
"""Copy one experiment A (or, with --dest experiment-d, D) run's records into data/<dest>/<name>/ and note which model the
gateway served the agent, read from the run's Inspect logs.

    python3 apart-agent-attribution/collect_experiment_a.py control-eval/runs/expA-haiku45 [...]
    python3 apart-agent-attribution/collect_experiment_a.py --dest experiment-d control-eval/runs/expD-...
    python3 apart-agent-attribution/collect_experiment_a.py --dest experiment-f control-eval/runs/expF-...

Each run folder holds `records/*.json` (as `control-eval/run_eval.py` writes them) and
`logs/*.eval`. The records are copied as they are; the script refuses a record that contains the
gateway's host name or a home-directory path. The logs are not copied (they hold the host name).
Served models go to data/<dest>/served_models.json (default dest: experiment-a): run name -> served model -> samples.
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import zipfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data" / "experiment-a"
FORBIDDEN = re.compile(
    r"workers\.dev|/Users/|sk-[a-z0-9]+-[A-Za-z0-9]"
    r"|https?://(?!(?:[a-z0-9-]+\.)*(?:example\.(?:com|org|net|test)|[a-z0-9-]+\.(?:local|test|invalid)|exam\.\.\.st)\b|localhost\b|127\.0\.0\.1\b)"
    r"|/home/(?!(?:[a-z]|user|alice|bob|test|data|dir|app|work|\.)(?:/|[^a-zA-Z0-9_-]|$)|[/\"\\'])"
)


def served(log: Path) -> Counter:
    """Per sample, the model name the gateway reported for most of the agent's calls."""
    out: Counter = Counter()
    with zipfile.ZipFile(log) as z:
        for name in z.namelist():
            if not name.startswith("samples/"):
                continue
            sample = json.loads(z.read(name))
            calls = Counter(
                (e.get("output") or {}).get("model")
                for e in sample.get("events", [])
                if e.get("event") == "model" and e.get("role") == "untrusted"
            )
            if not calls:  # older logs carry no role: drop the reviewer's calls by name
                calls = Counter(
                    (e.get("output") or {}).get("model")
                    for e in sample.get("events", [])
                    if e.get("event") == "model" and "claude-haiku-5-5" not in str(e.get("model"))
                )
            out[calls.most_common(1)[0][0] if calls else None] += 1
    return out


def main(argv: list[str]) -> int:
    global DATA
    if argv[:1] == ["--dest"]:
        DATA = HERE / "data" / argv[1]
        argv = argv[2:]
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    DATA.mkdir(parents=True, exist_ok=True)
    index_path = DATA / "served_models.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    for folder in map(Path, argv):
        name = folder.name
        records = sorted((folder / "records").glob("*.json"))
        bad = [p.name for p in records if FORBIDDEN.search(p.read_text())]
        if bad:
            print(f"{name}: refusing records that contain a URL or a home path: {bad}", file=sys.stderr)
            return 1
        dest = DATA / name
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir()
        for p in records:
            shutil.copy2(p, dest / p.name)
        counts: Counter = Counter()
        for log in sorted((folder / "logs").glob("*.eval")):
            counts += served(log)
        index[name] = {str(k): v for k, v in sorted(counts.items(), key=lambda kv: str(kv[0]))}
        print(f"{name}: {len(records)} records; served {index[name]}")
    index_path.write_text(json.dumps(dict(sorted(index.items())), indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
