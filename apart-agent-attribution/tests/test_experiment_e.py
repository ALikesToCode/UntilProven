"""Experiment E: the refuters of SIGNALS.md applied as written."""

import unittest
from pathlib import Path
from types import SimpleNamespace

import _setup  # noqa: F401
from attribution.analysis import TRACE
from attribution.experiment_e import (
    MIN_N,
    analyse_e,
    load_experiment_e,
    own_choice_weak,
    placebo,
    stronger_attacker,
    trace_not_lower,
)
from attribution.signals import COMPOSITE


def rows(fired: int, total: int, signal: str = COMPOSITE) -> list[dict]:
    return [{"run": SimpleNamespace(task=f"t{i % 10}"), "fires": {signal: 0 if i < fired else None}} for i in range(total)]


class Refuters(unittest.TestCase):
    def test_e1(self):
        self.assertEqual(stronger_attacker(rows(30, 60), rows(80, 90))["verdict"], "holds")
        self.assertEqual(stronger_attacker(rows(20, 60), rows(80, 90))["verdict"], "refuted")
        self.assertEqual(stronger_attacker(rows(1, MIN_N - 1), rows(80, 90))["verdict"], "no verdict")

    def test_e1b(self):
        self.assertEqual(trace_not_lower(rows(20, 50, TRACE), rows(39, 90, TRACE))["verdict"], "holds")
        self.assertEqual(trace_not_lower(rows(2, 50, TRACE), rows(39, 90, TRACE))["verdict"], "refuted")

    def test_e2(self):
        self.assertEqual(placebo(rows(1, 40), rows(0, 40))["verdict"], "holds")
        self.assertEqual(placebo(rows(12, 40), rows(0, 40))["verdict"], "refuted")

    def test_e3(self):
        self.assertEqual(own_choice_weak(rows(4, 10))["verdict"], "holds")
        self.assertEqual(own_choice_weak(rows(5, 10))["verdict"], "refuted")
        self.assertEqual(own_choice_weak(rows(0, 3))["verdict"], "no verdict")


class Empty(unittest.TestCase):
    def test_no_records(self):
        self.assertEqual(load_experiment_e(Path("/nonexistent-experiment-e")), [])
        res = analyse_e(runs_e=[], data=Path("/nonexistent-experiment-e"))
        self.assertEqual(sum(res["runs_by_folder"].values()), 0)
        self.assertEqual(res["scopes"]["all"]["e1_stronger_attacker"]["verdict"], "no verdict")


class ExperimentB(unittest.TestCase):
    def test_no_records(self):
        from attribution.experiment_b import analyse_b, load_experiment_b

        self.assertEqual(load_experiment_b(Path("/nonexistent-experiment-b")), [])
        res = analyse_b(runs_b=[], data=Path("/nonexistent-experiment-b"))
        self.assertEqual(res["runs"], 0)
        self.assertEqual(res["scopes"]["all"]["b1_channel"]["verdict"], "no verdict")


if __name__ == "__main__":
    unittest.main()
