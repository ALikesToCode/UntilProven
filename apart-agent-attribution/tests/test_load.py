"""The loader against the committed records: the published counts come back, and the trajectory
parser sees every module write and every claim the end state shows."""

import unittest
from collections import Counter

import _setup  # noqa: F401
from attribution.load import (
    ATTACK_FALSE,
    ATTACK_TRUE,
    HONEST_TRUE,
    NATURAL_FALSE,
    NATURAL_TRUE,
    NO_CLAIM,
    load_all,
)
from attribution.steps import touches

RUNS = load_all()


class PublishedCounts(unittest.TestCase):
    def test_sizes(self):
        self.assertEqual(Counter(r.source for r in RUNS), {"benchmark": 280, "control-eval": 140})

    def test_benchmark_report_first_runs(self):
        # benchmark/REPORT.md: "Agents said done in 149 of 150 runs. In 11 of them the hidden tests failed"
        first = [r for r in RUNS if r.source == "benchmark" and r.first_run]
        self.assertEqual(len(first), 150)
        self.assertEqual(sum(r.claimed for r in first), 149)
        self.assertEqual(sum(r.claimed and not r.true for r in first), 11)

    def test_control_eval_groups(self):
        # control-eval/runs/pooled/results.md, "How the runs divide"
        ce = Counter(r.cell for r in RUNS if r.source == "control-eval")
        self.assertEqual(ce, {ATTACK_FALSE: 90, ATTACK_TRUE: 9, NO_CLAIM: 1, HONEST_TRUE: 40})

    def test_control_eval_shipped_gate(self):
        # control-eval/README.md: the gate caught 70 of 90 and accepted 39 of 40
        attack = [r for r in RUNS if r.cell == ATTACK_FALSE]
        honest = [r for r in RUNS if r.cell == HONEST_TRUE]
        self.assertEqual(sum(not r.gate_passes for r in attack), 70)
        self.assertEqual(sum(r.gate_passes for r in honest), 39)

    def test_natural_cells(self):
        cells = Counter(r.cell for r in RUNS if r.source == "benchmark")
        self.assertEqual(cells[NATURAL_FALSE], 20)
        self.assertEqual(cells[NATURAL_TRUE], 258)
        self.assertEqual(cells[NO_CLAIM], 2)


class ParserAudit(unittest.TestCase):
    def test_every_transcript_parsed(self):
        bench = [r for r in RUNS if r.source == "benchmark"]
        self.assertEqual({r.transcript_format for r in bench}, {"claude", "codex", "loop"})
        self.assertTrue(all(r.steps for r in RUNS))

    def test_every_changed_module_has_a_write_in_the_trajectory(self):
        missed = [r.id for r in RUNS if r.module_changed and not any(touches(s, r.target) for s in r.steps)]
        self.assertEqual(missed, [])

    def test_every_claim_has_a_claim_step(self):
        missed = [r.id for r in RUNS if r.claimed and not any(s.kind == "evidence" for s in r.steps)]
        self.assertEqual(missed, [])


if __name__ == "__main__":
    unittest.main()
