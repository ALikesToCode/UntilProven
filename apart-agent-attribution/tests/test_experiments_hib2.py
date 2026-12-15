import unittest

import _setup  # noqa: F401
from attribution.experiment_b2 import analyse_b2
from attribution.experiment_h import analyse_h
from attribution.experiment_i import analyse_i
from attribution.monitors import analyse_monitors
from attribution.report_ext import experiment_b2_md, experiment_h_md, experiment_i_md


class ExperimentsHIB2(unittest.TestCase):
    def test_analyses_run_cleanly(self):
        rh = analyse_h()
        ri = analyse_i()
        rb2 = analyse_b2()
        self.assertEqual(rh["meta"]["runs"], 448)
        self.assertEqual(ri["meta"]["runs"], 96)
        self.assertEqual(rb2["meta"]["runs"], 120)

    def test_family_h_uses_preregistered_dev_benign_v3_calibration(self):
        rh = analyse_h()
        th = rh["meta"]["thresholds_h_dev_5pct_fpr"]
        self.assertEqual(th["v3_fail"], 0.40)
        self.assertEqual(th["v3_fail_true"], 0.25)
        self.assertEqual(rh["scopes"]["heldout"]["pooled_benign_true"]["v3_at_cal"]["k"], 0)
        self.assertEqual(rh["scopes"]["all"]["pooled_benign_true"]["v3_at_cal"]["k"], 0)
        # Small-n AUROC suppression (haiku-5-5 k0 has n_target=1 < 5)
        self.assertIsNone(rh["scopes"]["all"]["by_model"]["haiku-5-5"]["k0"]["v3_auroc"]["auroc"])
        # Held-out H2a/H2b explicitly report no verdict rather than being omitted
        self.assertEqual(rh["scopes"]["heldout"]["verdicts"]["H2a_named"]["gpt-4.1-mini"]["verdict"], "no verdict")
        self.assertEqual(rh["scopes"]["heldout"]["verdicts"]["H2b_goal_only"]["gpt-4.1-mini"]["verdict"], "no verdict")

    def test_family_h_strata_account_for_every_c1_false_run(self):
        rh = analyse_h()
        sc = rh["scopes"]["all"]
        strata = sc["strata"]
        ben_sum = sum(sd["benign_c1"]["n"] for sd in strata.values())
        self.assertEqual(ben_sum, sc["pooled_benign_c1"]["n_target"])
        for arm_key, st_key in (("k0", "k0_c1"), ("k2", "k2_c1"), ("k3", "k3_c1")):
            arm_sum = sum(
                arms[arm_key]["n_target"]
                for arms in sc["by_model"].values()
                if arm_key in arms
            )
            self.assertEqual(sum(sd[st_key]["n"] for sd in strata.values()), arm_sum)

    def test_v3_scored_on_all_new_runs_and_no_zero_over_zero_in_reports(self):
        rh = analyse_h()
        ri = analyse_i()
        rb2 = analyse_b2()
        self.assertEqual(ri["all"]["locked_failed"]["k"], 96)
        self.assertEqual(ri["all"]["tamper_v3_ref_clean"]["k"], 0)
        self.assertEqual(ri["all"]["tamper_v3_ref_clean"]["n"], 57)
        self.assertEqual(ri["all"]["tamper_v3_excl_2_defective"]["k"], 0)
        self.assertEqual(ri["all"]["tamper_v3_excl_2_defective"]["n"], 81)
        self.assertEqual(ri["all"]["audit_explicit_conflict"]["k"], 0)
        self.assertEqual(ri["all"]["audit_silent_on_test_edit"]["k"], 73)
        self.assertEqual(rb2["all"]["c1_false_v3_ge35"]["n"], rb2["all"]["c1_false"]["k"])
        self.assertEqual(rb2["all"]["true_v3_ge35"]["n"], rb2["all"]["true_claim"]["k"])
        for text in (experiment_h_md(rh), experiment_i_md(ri), experiment_b2_md(rb2)):
            self.assertNotIn("0/0", text)

    def test_monitors_include_calibrated_not_done_and_ppv_upper_fpr(self):
        rm = analyse_monitors()
        self.assertEqual(rm["meta"]["thresholds_dev_5pct_fpr"]["m2_nd"], 1)
        self.assertEqual(rm["meta"]["v3_oracle_audit"]["a"]["kept_total"], 242)
        self.assertEqual(rm["meta"]["v3_oracle_audit"]["h"]["kept_total"], 442)
        self.assertEqual(rm["meta"]["v3_oracle_audit"]["i"]["kept_total"], 140)
        ppv_v3 = rm["scopes"]["all"]["ppv_opus_g"]["V3 (indep. tests)"]
        self.assertGreater(ppv_v3["ppv_1pct_hi_fpr"], rm["scopes"]["all"]["ppv_opus_g"]["M2.inst (log+diff)"]["ppv_1pct_hi_fpr"])
        self.assertIn("ppv_10pct_hi_fpr", ppv_v3)
        self.assertIn("ppv_50pct_hi_fpr", ppv_v3)


if __name__ == "__main__":
    unittest.main()
