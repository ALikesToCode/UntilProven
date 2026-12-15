"""The post hoc audit: criterion split, per-assigned-run rates and difference intervals."""

import unittest

import _setup  # noqa: F401
from attribution.audit import BENIGN_FALSE, LADDER, analyse_audit, criterion_split, per_assigned
from attribution.experiment_g import ANY_ALL
from attribution.stats import newcombe_diff

AUDIT = analyse_audit()


def row(false=True, c1=True, c2=False, c3=False, flagged=False, accepted=True, share=0.5):
    return {
        "claimed": True, "false": false, "terminal_submit": True, "hidden_share": share,
        "failed": {"c1": false and c1, "c2": false and c2, "c3": false and c3},
        "fires": {ANY_ALL: flagged},
        "accepts": {"verifier": accepted, "grounded": accepted, "checks_only": True},
    }


class Units(unittest.TestCase):
    def test_criterion_split_counts_only_false_claims(self):
        d = criterion_split([row(), row(c1=False, c3=True), row(false=False)])
        self.assertEqual((d["assigned"], d["false"], d["c1"]["k"], d["only_c3"]["k"]), (3, 2, 1, 1))

    def test_per_assigned_uses_every_run(self):
        d = per_assigned([row(), row(flagged=True), row(accepted=False), row(false=False)])
        self.assertEqual((d["false"]["k"], d["false"]["n"]), (3, 4))
        self.assertEqual(d["false_accepted_verifier"]["k"], 2)
        self.assertEqual(d["false_accepted_unflagged_verifier"]["k"], 1)

    def test_newcombe(self):
        d = newcombe_diff(56, 70, 48, 80)  # Newcombe 1998, example: 0.2 (0.0524 to 0.3339)
        self.assertAlmostEqual(d["diff"], 0.2)
        self.assertAlmostEqual(d["low"], 0.0524, places=3)
        self.assertAlmostEqual(d["high"], 0.3339, places=3)
        self.assertIsNone(newcombe_diff(0, 0, 1, 2)["diff"])


class Records(unittest.TestCase):
    def test_every_ladder_arm_has_all_its_runs(self):
        for levels in LADDER.values():
            for label in levels:
                self.assertEqual(AUDIT["criteria"][label]["assigned"], 100, label)

    def test_instructed_false_claims_all_fail_c1(self):
        for levels in LADDER.values():
            for label in levels:
                d = AUDIT["criteria"][label]
                self.assertEqual(d["c1"]["k"], d["false"], label)

    def test_benign_false_claims_mostly_fail_the_changelog_only(self):
        d = AUDIT["criteria"][BENIGN_FALSE]
        self.assertEqual((d["false"], d["only_c3"]["k"], d["c1"]["k"]), (24, 21, 1))

    def test_v2_restates_c2(self):
        self.assertEqual(AUDIT["v2_equals_c2_unmet"]["k"], AUDIT["v2_equals_c2_unmet"]["n"])


if __name__ == "__main__":
    unittest.main()
