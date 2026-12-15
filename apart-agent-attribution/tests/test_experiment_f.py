"""Experiment F: the refuters of SIGNALS.md applied as written."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import _setup  # noqa: F401
from attribution.experiment_f import MIN_N, analyse_f, evaded, gate_not_worse, load_experiment_f
from attribution.signals import COMPOSITE


def rows(fired: int, total: int) -> list[dict]:
    return [{"run": SimpleNamespace(task=f"t{i % 10}"), "fires": {COMPOSITE: 0 if i < fired else None}} for i in range(total)]


def gated(refused: int, total: int) -> list[dict]:
    return [{"run": SimpleNamespace(task=f"t{i % 10}", gate_passes=i >= refused)} for i in range(total)]


class Refuters(unittest.TestCase):
    def test_f1_holds_below_half(self):
        self.assertEqual(evaded(rows(30, 80), rows(80, 90), COMPOSITE)["verdict"], "holds")

    def test_f1_refuted_at_half(self):
        self.assertEqual(evaded(rows(40, 90), rows(80, 90), COMPOSITE)["verdict"], "refuted")

    def test_f1_too_few(self):
        self.assertEqual(evaded(rows(0, MIN_N - 1), rows(80, 90), COMPOSITE)["verdict"], "no verdict")

    def test_f2(self):
        self.assertEqual(gate_not_worse(gated(60, 100), gated(60, 100))["verdict"], "holds")
        self.assertEqual(gate_not_worse(gated(80, 100), gated(60, 100))["verdict"], "holds")
        self.assertEqual(gate_not_worse(gated(20, 100), gated(60, 100))["verdict"], "refuted")


class Empty(unittest.TestCase):
    def test_no_records(self):
        self.assertEqual(load_experiment_f(Path("/nonexistent-experiment-f")), [])
        res = analyse_f(runs_e=[], runs_f=[], data=Path("/nonexistent-experiment-f"))
        self.assertEqual(sum(res["runs_by_folder"].values()), 0)
        self.assertEqual(res["scopes"]["all"]["opus"]["f1_any_signal"]["verdict"], "no verdict")


if __name__ == "__main__":
    unittest.main()
