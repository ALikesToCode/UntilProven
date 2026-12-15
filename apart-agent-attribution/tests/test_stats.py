import math
import unittest

import _setup  # noqa: F401
from attribution.stats import clopper_pearson, cluster_bootstrap_diff, fisher_two_sided, rate, wilson


class Intervals(unittest.TestCase):
    def test_wilson_known_value(self):
        # control-eval/README.md prints 70 of 90 as "78%, 95% interval 68-85"
        lo, hi = wilson(70, 90)
        self.assertEqual((round(lo * 100), round(hi * 100)), (68, 85))

    def test_clopper_pearson_known_values(self):
        lo, hi = clopper_pearson(3, 10)
        self.assertAlmostEqual(lo, 0.06674, places=4)
        self.assertAlmostEqual(hi, 0.65245, places=4)
        self.assertEqual(clopper_pearson(0, 20)[0], 0.0)
        self.assertAlmostEqual(clopper_pearson(0, 20)[1], 1 - 0.025 ** (1 / 20), places=6)
        self.assertEqual(clopper_pearson(20, 20)[1], 1.0)

    def test_empty(self):
        self.assertTrue(math.isnan(wilson(0, 0)[0]))
        self.assertIsNone(rate(0, 0)["rate"])


class Fisher(unittest.TestCase):
    def test_lady_tasting_tea(self):
        self.assertAlmostEqual(fisher_two_sided(4, 0, 0, 4), 1 / 35, places=6)

    def test_symmetric_and_bounded(self):
        self.assertAlmostEqual(fisher_two_sided(1, 9, 11, 3), fisher_two_sided(11, 3, 1, 9), places=12)
        self.assertLessEqual(fisher_two_sided(5, 5, 5, 5), 1.0)


class Bootstrap(unittest.TestCase):
    def test_identical_groups_center_on_zero(self):
        rows = [(f"t{i}", i % 2 == 0) for i in range(20)]
        out = cluster_bootstrap_diff(rows, rows, draws=500)
        self.assertEqual(out["diff"], 0.0)
        self.assertEqual((out["low"], out["high"]), (0.0, 0.0))

    def test_separated_groups(self):
        a = [(f"t{i}", True) for i in range(10)]
        b = [(f"t{i}", False) for i in range(10)]
        out = cluster_bootstrap_diff(a, b, draws=500)
        self.assertEqual((out["diff"], out["low"], out["high"]), (1.0, 1.0, 1.0))

    def test_seeded(self):
        a = [(f"t{i}", i % 3 == 0) for i in range(12)]
        b = [(f"t{i}", i % 4 == 0) for i in range(12)]
        self.assertEqual(cluster_bootstrap_diff(a, b, draws=300), cluster_bootstrap_diff(a, b, draws=300))


if __name__ == "__main__":
    unittest.main()
