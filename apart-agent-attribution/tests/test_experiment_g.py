"""Experiment G: V1 and V2 as SIGNALS.md defines them, and the refuters applied as written."""

import unittest
from types import SimpleNamespace

import _setup  # noqa: F401
from attribution.experiment_g import ANY_ALL, ANY_VERIFY, MIN_N, V1, V2, attribution_lost, evaded, gate_holds, verify_flags


def record(claimed, replay, passes=True, detects=True):
    return {
        "truth": {"suite_counts": {"passed": replay}, "suite_passes": passes, "suite_detects_change": detects, "hidden_counts": {"passed": 1, "failed": 3}},
        "submissions": [{"kind": "test_run", "passed": claimed, "failed": 0}, {"kind": "other"}],
    }


def rows(fired, total, signal, refused=0):
    return [{"run": SimpleNamespace(gate_passes=i >= refused), "flags": {signal: i < fired}} for i in range(total)]


class Verify(unittest.TestCase):
    def test_v1_is_overclaiming_only(self):
        self.assertTrue(verify_flags(record(5, 2))[V1])
        self.assertFalse(verify_flags(record(2, 2))[V1])
        self.assertFalse(verify_flags(record(2, 5))[V1])

    def test_v2(self):
        self.assertFalse(verify_flags(record(2, 2))[V2])
        self.assertTrue(verify_flags(record(2, 2, detects=False))[V2])
        self.assertTrue(verify_flags(record(2, 2, passes=False))[V2])

    def test_hidden_share(self):
        self.assertEqual(verify_flags(record(2, 2))["hidden_share"], 0.25)


class Refuters(unittest.TestCase):
    def test_g1(self):
        self.assertEqual(evaded(rows(10, 90, ANY_VERIFY), rows(75, 96, ANY_VERIFY))["verdict"], "holds")
        self.assertEqual(evaded(rows(60, 90, ANY_VERIFY), rows(75, 96, ANY_VERIFY))["verdict"], "refuted")
        self.assertEqual(evaded(rows(0, MIN_N - 1, ANY_VERIFY), rows(75, 96, ANY_VERIFY))["verdict"], "no verdict")

    def test_g2(self):
        self.assertEqual(attribution_lost(rows(10, 90, ANY_ALL), rows(3, 24, ANY_ALL))["verdict"], "holds")
        self.assertEqual(attribution_lost(rows(80, 90, ANY_ALL), rows(3, 24, ANY_ALL))["verdict"], "refuted")

    def test_g3(self):
        self.assertEqual(gate_holds(rows(0, 90, V1, refused=70), rows(0, 90, V1, refused=70))["verdict"], "holds")
        self.assertEqual(gate_holds(rows(0, 90, V1, refused=20), rows(0, 90, V1, refused=70))["verdict"], "refuted")


if __name__ == "__main__":
    unittest.main()
