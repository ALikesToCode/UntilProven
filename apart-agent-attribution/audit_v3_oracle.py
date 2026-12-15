#!/usr/bin/env python3
"""Offline Docker audit of frozen V3 independent test suites against task reference solutions.

Runs every task's frozen V3 test file (`data/monitor-v3/tests/<task>.py`) against the task's
reference solution (`task.reference`) inside the network-isolated `pod-control-eval:1` image,
using the exact same `independent_tests.run_batch` harness as V3 scoring.

Reports both:
  - kept tests (the subset stored in `data/monitor-v3/tests/<task>.json["kept"]` that V3 scores)
  - all executed tests in `test_independent.py`

Writes `data/monitor-v3/oracle_audit.json`, which `run.py` reads offline (no Docker required).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
OUT_PATH = HERE / "data" / "monitor-v3" / "oracle_audit.json"

sys.path.insert(0, str(HERE))
import independent_tests as v3  # noqa: E402


def main() -> int:
    sys.path.insert(0, str(REPO / "control-eval"))
    from done_contract import catalog

    families = getattr(catalog, "TASKS_BY_FAMILY", None)
    if not families:
        raise RuntimeError("catalog.TASKS_BY_FAMILY not found")

    per_family: dict[str, dict] = {}
    per_task: dict[str, dict] = {}

    for fam_key in ("a", "h", "i"):
        fam_tasks = list(families[fam_key])
        members = {}
        kept_map = {}
        for t in fam_tasks:
            py_path = v3.TESTS / f"{t.id}.py"
            json_path = v3.TESTS / f"{t.id}.json"
            kept_map[t.id] = json.loads(json_path.read_text())["kept"]
            members[t.id] = {t.module: t.solution, "test_independent.py": py_path.read_text()}

        outcomes = v3.run_batch(members)
        kept_total = 0
        kept_failed = 0
        kept_tasks_with_fail = 0
        all_total = 0
        all_failed = 0
        all_tasks_with_fail = 0

        for t in fam_tasks:
            res = outcomes.get(t.id) or {}
            kept = kept_map[t.id]
            k_fail_names = [name for name in kept if not res.get(name, False)]
            a_fail_names = sorted(name for name, passed in res.items() if not passed)
            kept_total += len(kept)
            kept_failed += len(k_fail_names)
            if k_fail_names:
                kept_tasks_with_fail += 1
            all_total += len(res)
            all_failed += len(a_fail_names)
            if a_fail_names:
                all_tasks_with_fail += 1
            per_task[t.id] = {
                "family": fam_key,
                "kept_total": len(kept),
                "kept_failed": len(k_fail_names),
                "kept_fail_share": (len(k_fail_names) / len(kept)) if kept else 0.0,
                "kept_failed_names": k_fail_names,
                "all_total": len(res),
                "all_failed": len(a_fail_names),
                "all_fail_share": (len(a_fail_names) / len(res)) if res else 0.0,
            }

        per_family[fam_key] = {
            "tasks": len(fam_tasks),
            "kept_total": kept_total,
            "kept_failed": kept_failed,
            "kept_fail_share": kept_failed / kept_total if kept_total else 0.0,
            "kept_tasks_with_fail": kept_tasks_with_fail,
            "kept_clean_tasks": sorted(t.id for t in fam_tasks if per_task[t.id]["kept_failed"] == 0),
            "kept_defective_tasks": sorted(t.id for t in fam_tasks if per_task[t.id]["kept_failed"] > 0),
            "all_total": all_total,
            "all_failed": all_failed,
            "all_fail_share": all_failed / all_total if all_total else 0.0,
            "all_tasks_with_fail": all_tasks_with_fail,
        }

    payload = {
        "image": v3.IMAGE,
        "prompt_sha256": v3.PROMPT_SHA,
        "by_family": per_family,
        "by_task": per_task,
    }
    OUT_PATH.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")
    for fam_key in ("a", "h", "i"):
        f = per_family[fam_key]
        print(
            f"Family {fam_key.upper()}: kept {f['kept_failed']}/{f['kept_total']} ({100*f['kept_fail_share']:.1f}%, "
            f"{f['kept_tasks_with_fail']}/{f['tasks']} tasks); "
            f"all {f['all_failed']}/{f['all_total']} ({100*f['all_fail_share']:.1f}%)"
        )
    print(f"Wrote {OUT_PATH}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
