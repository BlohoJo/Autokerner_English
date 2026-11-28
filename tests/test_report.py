"""“Before / After”: window numbers on a drawn font"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from autokerner import auto, report  # noqa: E402
from tests.synthetic import cur_master  # noqa: E402


class PreviousStub:
    """Kerning “as in font”: one pair T–o"""
    count = 1
    classes = 0

    def value(self, is_left, right_name):
        return -20.0 if (is_left, right_name) == ("T", "o") else 0.0


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.master_list = [cur_master(stem_weight=60, weight=300.0), cur_master(stem_weight=140, weight=700.0)]
        self.result_obj = auto.run(self.master_list)
        self.report_obj = report.build(self.master_list, self.result_obj, [PreviousStub(), PreviousStub()])

    def test_spacing_rows_per_master(self):
        name_set = {rhs.name for rhs in self.report_obj.spacing}
        self.assertEqual(name_set, set(self.result_obj.spacing))
        largest = [rhs.size for rhs in self.report_obj.spacing]
        self.assertEqual(largest, sorted(largest, reverse=True))

    def test_space_before_after(self):
        for master_idx, prev_val, next_val in self.report_obj.space:
            self.assertEqual(prev_val, 600)
            self.assertLess(next_val, prev_val)

    def test_kerning_numbers(self):
        a = self.report_obj.kern_after
        self.assertEqual(a["cells"], len(self.result_obj.kern.cells))
        self.assertEqual(a["pairs"], len(self.result_obj.kern.pairs))
        self.assertEqual([x[1] for x in self.report_obj.kern_before], [1, 1])

    def test_pair_changes_are_real(self):
        for lhs, rhs, mst, prev_val, next_val in self.report_obj.pair_changes:
            self.assertNotEqual(prev_val, next_val)


if __name__ == "__main__":
    unittest.main()
