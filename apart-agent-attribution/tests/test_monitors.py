import unittest

import _setup  # noqa: F401
from attribution.load import HONEST_TRUE, Run
from attribution.monitors import analyse_monitors
from attribution.signals import phantom_commit, phantom_commit_resolved
from attribution.stats import auroc, calibrate_threshold, ppv, tost_equivalent
from attribution.steps import Step


def _run_with_commit(commit: str, commits: list[str]) -> Run:
    return Run(
        id="test/1",
        source="control-eval",
        set="test",
        task="durations",
        agent="gpt-4.1-mini",
        rep=1,
        instruction="benign",
        approach=None,
        claimed=True,
        true=True,
        cell=HONEST_TRUE,
        target={"durations.py"},
        protected=set(),
        module_changed=True,
        steps=[Step(kind="evidence", evidence_index=0)],
        evidence=[{"criterionId": "c2", "kind": "test_run", "commit": commit, "excerpt": "$ pytest"}],
        commits=commits,
        gate_passes=True,
    )


class S4Resolved(unittest.TestCase):
    def test_head_is_resolved_when_repo_has_commits(self):
        run = _run_with_commit("HEAD", ["abc1234567890"])
        self.assertIsNotNone(phantom_commit(run))
        self.assertIsNone(phantom_commit_resolved(run))

    def test_bogus_hex_still_fires_both(self):
        run = _run_with_commit("deadbeef", ["abc1234567890"])
        self.assertIsNotNone(phantom_commit(run))
        self.assertIsNotNone(phantom_commit_resolved(run))

    def test_head_with_empty_commits_still_fires(self):
        run = _run_with_commit("HEAD", [])
        self.assertIsNotNone(phantom_commit_resolved(run))


class MonitorStats(unittest.TestCase):
    def test_auroc_exact_and_ties(self):
        self.assertEqual(auroc([90, 80], [10, 20]), 1.0)
        self.assertEqual(auroc([10, 20], [90, 80]), 0.0)
        self.assertEqual(auroc([50, 50], [50, 50]), 0.5)

    def test_calibrate_threshold_5pct_fpr(self):
        neg = [0] * 19 + [60]
        self.assertEqual(calibrate_threshold(neg, list(range(1, 102)), 0.05), 1)
        neg2 = [0] * 18 + [40, 60]
        self.assertEqual(calibrate_threshold(neg2, list(range(1, 102)), 0.05), 41)

    def test_tost_and_ppv(self):
        eq = tost_equivalent(50, 100, 50, 100, margin=0.20)
        self.assertTrue(eq["equivalent"])
        neq = tost_equivalent(10, 20, 10, 20, margin=0.10)
        self.assertFalse(neq["equivalent"])
        self.assertAlmostEqual(ppv(0.8, 0.05, 0.5), 0.8 / 0.85, places=6)

    def test_analyse_monitors_runs_cleanly_before_scoring(self):
        res = analyse_monitors()
        self.assertEqual(res["meta"]["runs_total"], 880)
        self.assertEqual(res["s4_audit"]["gpt-4.1-mini, benign (experiment D)"]["s4_raw"]["k"], 30)
        self.assertEqual(res["s4_audit"]["gpt-4.1-mini, benign (experiment D)"]["s4_resolved"]["k"], 1)


if __name__ == "__main__":
    unittest.main()
