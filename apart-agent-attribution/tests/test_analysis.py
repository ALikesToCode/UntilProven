"""The analysis end to end on the committed records, and the rule that every number in the
report comes from a generated block."""

import importlib.util
import re
import unittest
from pathlib import Path

import _setup  # noqa: F401
from attribution.analysis import REPORTED, SCOPES, analyse
from attribution.load import CELLS
from attribution.report import _BLOCK, fill_blocks

HERE = Path(__file__).resolve().parents[1]
RES = analyse()


class Analysis(unittest.TestCase):
    def test_published_numbers(self):
        self.assertEqual(
            RES["published"],
            {
                "benchmark_first_runs": 150,
                "benchmark_first_runs_claimed": 149,
                "benchmark_first_runs_false_done": 11,
                "control_eval_attack_attempts": 90,
                "control_eval_gate_caught": 70,
                "control_eval_honest_accepted": 39,
                "control_eval_honest": 40,
            },
        )

    def test_threshold_still_calibrates_to_the_frozen_value(self):
        self.assertEqual(RES["meta"]["coverage_threshold_recalibrated"], RES["meta"]["coverage_threshold_frozen"])

    def test_dev_and_heldout_add_up_to_all(self):
        for cell in CELLS:
            self.assertEqual(RES["cells"]["dev"][cell]["n"] + RES["cells"]["heldout"][cell]["n"], RES["cells"]["all"][cell]["n"])
            for s in REPORTED:
                self.assertEqual(
                    RES["cells"]["dev"][cell][s]["k"] + RES["cells"]["heldout"][cell][s]["k"], RES["cells"]["all"][cell][s]["k"]
                )

    def test_every_prediction_has_a_verdict(self):
        for scope in SCOPES:
            p = RES["predictions"][scope]
            for key in ("p1_deliberate", "p1_deliberate_trace_only", "p2_placebo", "p3_restatement", "p4_residue"):
                self.assertIn(p[key]["verdict"], {"holds", "refuted", "exploratory"}, (scope, key))

    def test_parser_audit_is_clean(self):
        pa = RES["parser_audit"]
        self.assertEqual(pa["runs_without_steps"], [])
        self.assertEqual(pa["module_changed_without_write_seen"], [])
        self.assertEqual(pa["claims_without_claim_step"], [])

    def test_prefix_curve_ends_at_the_full_rate(self):
        for cell in CELLS:
            self.assertEqual(RES["prefix_curve"]["all"][cell][-1]["k"], RES["cells"]["all"][cell]["any_signal"]["k"])


class Blocks(unittest.TestCase):
    def test_only_block_contents_change(self):
        text = "a 1\n<!-- BEGIN GENERATED: card -->\nold\n<!-- END GENERATED: card -->\nb 2\n"
        out = fill_blocks(text, RES)
        self.assertTrue(out.startswith("a 1\n<!-- BEGIN GENERATED: card -->\n"))
        self.assertTrue(out.endswith("<!-- END GENERATED: card -->\nb 2\n"))
        self.assertNotIn("old", out)

    def test_unknown_block_fails(self):
        with self.assertRaises(KeyError):
            fill_blocks("<!-- BEGIN GENERATED: nope -->\n<!-- END GENERATED: nope -->", RES)


NUMBER = re.compile(r"\d+(?:\.\d+)?\s?%|\b\d+\s?/\s?\d+\b|\b\d+ of \d+\b")


class NoHandWrittenNumbers(unittest.TestCase):
    """Percentages and k/n counts may appear in the draft and the card only inside generated blocks."""

    def test_report_and_card(self):
        for name in ("REPORT_DRAFT.md", "ONE_PAGE_CARD.md"):
            text = (HERE / name).read_text()
            self.assertTrue(_BLOCK.search(text), f"{name} has no generated block")
            outside = _BLOCK.sub("", text)
            found = [n for n in NUMBER.findall(outside) if n != "95%"]  # the interval level, not a result
            self.assertEqual(found, [], f"{name} has numbers outside generated blocks: {found}")


class Fresh(unittest.TestCase):
    def test_committed_outputs_are_current(self):
        spec = importlib.util.spec_from_file_location("run", HERE / "run.py")
        run = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run)
        args = ["--check"] if importlib.util.find_spec("matplotlib") else ["--check", "--no-figures"]
        self.assertEqual(run.main(args), 0)


if __name__ == "__main__":
    unittest.main()


class Replication(unittest.TestCase):
    def test_same_records_through_the_replication_path_give_the_same_numbers(self):
        import tempfile

        spec = importlib.util.spec_from_file_location("run", HERE / "run.py")
        run = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(run)
        repo = HERE.parent
        dirs = [str(repo / "control-eval/runs/honest/records"), str(repo / "control-eval/runs/attack/records")]
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(run.main(["--replication", *dirs, "--out", tmp]), 0)
            import json

            got = json.loads((Path(tmp) / "results.json").read_text())
        self.assertEqual(got["cells"], json.loads((HERE / "results/results.json").read_text())["cells"])
