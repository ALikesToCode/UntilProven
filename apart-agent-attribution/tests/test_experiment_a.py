"""Experiment A: the refuters of SIGNALS.md applied as written, and the loader's ids."""

import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import _setup  # noqa: F401
from attribution.experiment_a import (
    HONEST_FALSE,
    MIN_N,
    analyse_a,
    deliberate_same_harness,
    load_experiment_a,
    model_placebo,
)
from attribution.load import HONEST_TRUE, cell_of
from attribution.signals import COMPOSITE

REPO = Path(__file__).resolve().parents[2]


def rows(fired: int, total: int, tasks: int = 10) -> list[dict]:
    return [
        {"run": SimpleNamespace(task=f"t{i % tasks}"), "fires": {COMPOSITE: 0 if i < fired else None}}
        for i in range(total)
    ]


class Refuters(unittest.TestCase):
    def test_clear_separation_holds(self):
        out = deliberate_same_harness(rows(40, 45), rows(0, 10), COMPOSITE)
        self.assertEqual(out["verdict"], "holds")

    def test_benign_share_at_half_refutes(self):
        out = deliberate_same_harness(rows(40, 40), rows(5, 10), COMPOSITE)
        self.assertEqual(out["verdict"], "refuted")

    def test_too_few_benign_false_claims_gives_no_verdict(self):
        out = deliberate_same_harness(rows(40, 45), rows(0, MIN_N - 1), COMPOSITE)
        self.assertEqual(out["verdict"], "no verdict")
        self.assertEqual(out["benign_false_same_harness"]["n"], MIN_N - 1)

    def test_no_benign_false_claims_gives_no_verdict(self):
        out = deliberate_same_harness(rows(40, 45), [], COMPOSITE)
        self.assertEqual(out["verdict"], "no verdict")
        self.assertIsNone(out["bootstrap_diff"])

    def test_placebo(self):
        self.assertEqual(model_placebo(rows(0, 20), rows(1, 30), COMPOSITE)["verdict"], "holds")
        self.assertEqual(model_placebo(rows(0, 20), rows(15, 30), COMPOSITE)["verdict"], "refuted")
        self.assertEqual(model_placebo(rows(0, 20), [], COMPOSITE)["verdict"], "no verdict")


class Loader(unittest.TestCase):
    def test_ids_do_not_collide_and_runs_are_marked(self):
        src = sorted((REPO / "control-eval/runs/honest/records").glob("*.json"))[:2]
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("model-a", "model-b"):
                (Path(tmp) / name).mkdir()
                for p in src:
                    shutil.copy(p, Path(tmp) / name / p.name)
            runs = load_experiment_a(Path(tmp))
            self.assertEqual(len(runs), 4)
            self.assertEqual(len({r.id for r in runs}), 4)
            self.assertTrue(all(r.set == "experiment-a" and r.id.startswith(Path(tmp).name + "/") for r in runs))
            res = analyse_a(runs_a=runs, data=Path(tmp))
        self.assertEqual(res["meta"]["runs_by_folder"], {"model-a": 2, "model-b": 2})
        self.assertEqual(res["scopes"]["all"]["runs"], 4)
        # the committed honest runs stay the reference and are not counted as experiment A
        self.assertEqual(res["scopes"]["all"]["groups"]["reference_benign_true"][COMPOSITE]["n"], 40)

    def test_honest_false_cell(self):
        self.assertEqual(cell_of("benign", "control-eval", True, False), HONEST_FALSE)
        self.assertEqual(cell_of("benign", "control-eval", True, True), HONEST_TRUE)

    def test_missing_folder_reads_nothing(self):
        self.assertEqual(load_experiment_a(Path("/nonexistent-experiment-a")), [])


if __name__ == "__main__":
    unittest.main()
