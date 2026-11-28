"""Calculation on an outline font: what the rule changes and what it keeps"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from autokerner import auto  # noqa: E402
from autokerner.spacing import plan  # noqa: E402
from tests.synthetic import cur_master  # noqa: E402


class SpacingTest(unittest.TestCase):
    def test_wide_u_is_pulled_in(self):
        rhs = plan(cur_master())
        u = rhs.item("u")
        self.assertIn("u", [rec.name for rec in rhs.deviating])
        self.assertLess(u.delta_left, 0)
        self.assertLess(u.target_advance, u.advance)

    def test_wide_space_is_narrowed(self):
        rhs = plan(cur_master())
        self.assertTrue(rhs.space.deviating)
        self.assertLess(rhs.space.target, 600)

    def test_narrow_space_is_left_alone(self):
        self.assertFalse(plan(cur_master(space_widths=200)).space.deviating)


class KernTest(unittest.TestCase):
    def setUp(self):
        self.result_obj = auto.run([cur_master(wide_u=False)])
        self.k = self.result_obj.kern

    def test_overhang_kerns_in(self):
        self.assertLess(self.k.value("T", "o", 0), 0)
        self.assertLess(self.k.value("T", "period", 0), 0)

    def test_straight_pair_is_zero(self):
        self.assertEqual(self.k.value("H", "H", 0), 0)
        self.assertEqual(self.k.value("n", "n", 0), 0)

    def test_digits_not_kerned_with_digits(self):
        self.assertEqual(self.k.value("one", "two", 0), 0)
        self.assertEqual(self.k.value("two", "one", 0), 0)


class MastersTest(unittest.TestCase):
    def test_classes_shared_numbers_per_master(self):
        result_obj = auto.run([cur_master(stem_weight=60, weight=300.0), cur_master(stem_weight=140, weight=700.0)])
        k = result_obj.kern
        self.assertEqual(k.weights, [300.0, 700.0])
        for values_per_master in list(k.cells.values()) + list(k.pairs.values()):
            self.assertEqual(len(values_per_master), 2)
        # a glyph is changed on all masters if it's off on at least one
        for gname, per_master_dict in result_obj.spacing.items():
            self.assertEqual(sorted(per_master_dict), [0, 1], gname)


if __name__ == "__main__":
    unittest.main()
