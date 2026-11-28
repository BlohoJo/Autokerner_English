"""What ends up in the font: kerning write modes, no-break space,
live preview and saving to file"""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from autokerner import auto, export, kerning, outcome, report  # noqa: E402
from autokerner.fontlab_bridge import OldKerning  # noqa: E402
from autokerner.geometry import contours_rect  # noqa: E402
from autokerner.model import Glyph, Master  # noqa: E402
from autokerner.options import MERGE, Options  # noqa: E402
from tests.synthetic import cur_master, rect_contour  # noqa: E402


def master_list(nbsp=None):
    res = []
    for stem_weight, weight_value in ((60, 300.0), (140, 700.0)):
        m = cur_master(stem_weight=stem_weight, weight=weight_value)
        if nbsp is not None:
            m = Master(m.upm, m.glyphs + [Glyph("nbspace", [0xA0], nbsp, [])], m.x_height,
                       m.cap_height, m.label, m.weight)
        res.append(m)
    return res


EMPTY = OldKerning([], {})


class WriteModeTest(unittest.TestCase):
    def test_merge_into_empty_writes_whole(self):
        own_shift = OldKerning([("T", False, "o", False, -20.0)], {})
        self.assertEqual(outcome.write_mode(Options(kern_mode=MERGE), [EMPTY, EMPTY]), outcome.WHOLE)
        self.assertEqual(outcome.write_mode(Options(kern_mode=MERGE), [own_shift, EMPTY]), outcome.MISSING)
        self.assertEqual(outcome.write_mode(Options(), [own_shift]), outcome.WHOLE)
        self.assertEqual(outcome.write_mode(Options(), [own_shift], only={"T"}), outcome.SELECTED)

    def test_after_values_by_mode(self):
        r = auto.run(master_list())
        cur_plan = r.kern
        own_shift = OldKerning([("T", False, "o", False, -20.0), ("H", False, "H", False, 7.0)], {})
        whole_result = outcome.kern_after(cur_plan, own_shift, 0, outcome.WHOLE)
        self.assertEqual(whole_result("T", "o"), cur_plan.value("T", "o", 0))
        write_missing = outcome.kern_after(cur_plan, own_shift, 0, outcome.MISSING)
        self.assertEqual(write_missing("T", "o"), -20.0)
        self.assertEqual(write_missing("T", "period"), cur_plan.value("T", "period", 0))
        selected_kern = outcome.kern_after(cur_plan, own_shift, 0, outcome.SELECTED, only={"T"})
        self.assertEqual(selected_kern("H", "H"), 7.0)
        self.assertEqual(selected_kern("T", "o"), cur_plan.value("T", "o", 0))
        removed_kern = outcome.kern_after(cur_plan, own_shift, 0, outcome.WHOLE, rejected={"T|o"})
        self.assertEqual(removed_kern("T", "o"), -20.0)

    def test_selected_pairs_override_classes_with_zero(self):
        r = auto.run(master_list())
        name_set = [g.name for g in master_list()[0].glyphs]
        codepoints = {g.name: bool(g.codes) for g in master_list()[0].glyphs}
        # existing kerning by classes: the pair T o may have 0 from the calculation —
        # then a zero pair is written, overriding the class
        own_shift = OldKerning([("L_T", True, "R_o", True, -99.0)],
                          {"L_T": (["T"], "KernLeft"), "R_o": (["o", "O"], "KernRight")})
        pair_dict, _ = outcome.pair_writes(r.kern, name_set, codepoints, [own_shift, own_shift], outcome.SELECTED, only={"T"})
        self.assertIn("T|O", pair_dict)
        self.assertEqual(pair_dict["T|O"], [r.kern.value("T", "O", 0), r.kern.value("T", "O", 1)])
        self.assertTrue(all("T" in elem.split("|") for elem in pair_dict))
        write_missing, _ = outcome.pair_writes(r.kern, name_set, codepoints, [own_shift, own_shift], outcome.MISSING,
                                          rejected={"period|T"})
        self.assertNotIn("T|o", write_missing)
        self.assertNotIn("period|T", write_missing)

    def test_changed_pairs(self):
        r = auto.run(master_list())
        name_set = [g.name for g in master_list()[0].glyphs]
        after_master = outcome.kern_after(r.kern, EMPTY, 0, outcome.WHOLE)
        largest = outcome.changed_pairs(name_set, EMPTY.value, after_master, top=3)
        self.assertEqual(len(largest), 3)
        self.assertGreaterEqual(abs(largest[0][3]), abs(largest[-1][3]))
        with_t = outcome.changed_pairs(name_set, EMPTY.value, after_master, glyph="T")
        self.assertTrue(all("T" in (lhs, rhs) for lhs, rhs, _, _ in with_t))


class KeptKerningTest(unittest.TestCase):
    """Glyphs with a color mark: their pairs stay as in the font, in any writing mode"""

    def setUp(self):
        self.cur_plan = auto.run(master_list()).kern
        self.name_set = [g.name for g in master_list()[0].glyphs]
        self.codepoints = {g.name: bool(g.codes) for g in master_list()[0].glyphs}
        class_set = {"L_T": (["T"], "KernLeft"), "R_o": (["o", "O"], "KernRight")}
        # class T|o, zero exception T|O on top of it, glyph pair H|T; values differ per master
        self.own_shift = [OldKerning([("L_T", True, "R_o", True, -80.0), ("T", False, "O", False, 0.0),
                                 ("H", False, "T", False, -15.0)], class_set),
                     OldKerning([("L_T", True, "R_o", True, -90.0), ("T", False, "O", False, 0.0),
                                 ("H", False, "T", False, -20.0)], class_set)]
        self.kept_kern = kerning.keep_pairs(self.cur_plan, {"T"}, self.name_set, self.own_shift)

    def test_pairs_with_kept_glyph_stay_old(self):
        for w in range(2):
            for n in self.name_set:
                self.assertEqual(self.kept_kern.value("T", n, w), self.own_shift[w].value("T", n), ("T", n, w))
                self.assertEqual(self.kept_kern.value(n, "T", w), self.own_shift[w].value(n, "T"), (n, "T", w))
        self.assertEqual(self.kept_kern.kept_pairs, 2)   # T|o and H|T; T|O — zero, the white gives it anyway
        self.assertNotIn("T", self.kept_kern.left_class)
        self.assertNotIn("T", self.kept_kern.right_class)
        self.assertFalse(any("T" in glyph_list for glyph_list in self.kept_kern.left_members.values()))

    def test_other_pairs_as_calculated(self):
        for w in range(2):
            for lhs in self.name_set:
                for rhs in self.name_set:
                    if "T" not in (lhs, rhs):
                        self.assertEqual(self.kept_kern.value(lhs, rhs, w), self.cur_plan.value(lhs, rhs, w), (lhs, rhs, w))

    def test_every_write_mode_keeps_them(self):
        for w in range(2):
            whole_result = outcome.kern_after(self.kept_kern, self.own_shift[w], w, outcome.WHOLE)
            self.assertEqual(whole_result("T", "o"), self.own_shift[w].value("T", "o"))
            self.assertEqual(whole_result("H", "T"), self.own_shift[w].value("H", "T"))
        write_missing, _ = outcome.pair_writes(self.kept_kern, self.name_set, self.codepoints, self.own_shift, outcome.MISSING)
        replace_writes, _ = outcome.pair_writes(self.kept_kern, self.name_set, self.codepoints, self.own_shift, outcome.SELECTED,
                                          only={"T", "H", "o"})
        for pair_dict in (write_missing, replace_writes):
            self.assertFalse([elem for elem in pair_dict if "T" in elem.split("|")])
        self.assertTrue(replace_writes)   # other pairs with selected are written
        after_master = outcome.kern_after(self.kept_kern, self.own_shift[0], 0, outcome.SELECTED, only={"T", "H", "o"},
                                   writes=replace_writes)
        self.assertEqual(after_master("T", "o"), -80.0)

    def test_emptied_class_goes_with_its_cells(self):
        cur_plan = kerning.KernPlanVariable([300.0, 700.0], {"T": 0, "F": 1}, {"o": 0},
                                        {0 << 16 | 0: [-50, -60], 1 << 16 | 0: [-30, -35]},
                                        {"T|a": [-10, -12]}, 1, 0, {0: ["T"], 1: ["F"]}, {0: ["o"]})
        kept_kern = kerning.keep_pairs(cur_plan, {"T"}, ["T", "F", "o", "a"], [EMPTY, EMPTY])
        self.assertEqual(kept_kern.left_members, {1: ["F"]})
        self.assertEqual(list(kept_kern.cells), [1 << 16 | 0])
        self.assertEqual(kept_kern.value("T", "o", 0), 0)
        self.assertEqual(kept_kern.value("F", "o", 1), -35)
        kerning.class_names(kept_kern)   # no code no name

    def test_kept_glyphs_follow_base(self):
        def gl(gname, codepoints, component_bases_list=()):
            return Glyph(gname, codepoints, 600, [rect_contour(50, 0, 550, 700)], component_bases_list)
        m = Master(1000, [gl("A", [0x41]), gl("Aacute", [0xC1]), gl("A.alt", [], ["A"]),
                          gl("B", [0x42]), gl("Bdot", [0x1E02], ["B"])], 500, 700)
        self.assertEqual(outcome.kept_glyphs(m, {"A"}), {"A", "Aacute", "A.alt"})
        self.assertEqual(outcome.kept_glyphs(m, set()), set())


class NbspTest(unittest.TestCase):
    def test_nbsp_follows_space(self):
        r = auto.run(master_list(nbsp=333), options=Options(kerning=False))
        dock_target = [r.space.get(w, 600) for w in range(2)]
        self.assertEqual(r.spacing["nbspace"], {0: (0, dock_target[0]), 1: (0, dock_target[1])})
        # no window settings — the original rule as is
        self.assertNotIn("nbspace", auto.run(master_list(nbsp=333), kern=False).spacing)
        self.assertNotIn("nbspace", auto.run(master_list(nbsp=333), options=Options(
            kerning=False, nbsp_follows_space=False)).spacing)

    def test_fixed_space_is_kept(self):
        m = [cur_master(space_widths=900, weight=300.0), cur_master(space_widths=900, weight=700.0)]
        self.assertTrue(auto.run(m, kern=False).space)
        self.assertEqual(auto.run(m, kern=False, fixed={"space"}).space, {})


def masters_with_figures():
    """Synthetic with overhang seven, four and comma — like “7,4”"""
    res = []
    for stem_weight, weight_value in ((60, 300.0), (140, 700.0)):
        m = cur_master(stem_weight=stem_weight, weight=weight_value)
        added_glyphs = [
            Glyph("seven", [0x37], 560, [rect_contour(40, 700 - stem_weight, 520, 700),
                                         rect_contour(200, 0, 200 + stem_weight, 700 - stem_weight)]),
            Glyph("four", [0x34], 560, [rect_contour(60, 0, 60 + stem_weight, 700), rect_contour(60, 250, 500, 250 + stem_weight)]),
            Glyph("comma", [0x2C], 220, [rect_contour(60, -140, 60 + stem_weight, stem_weight)]),
        ]
        res.append(Master(m.upm, m.glyphs + added_glyphs, m.x_height, m.cap_height, m.label, m.weight))
    return res


class FiguresTest(unittest.TestCase):
    """Figures with comma, period, colon: as in the rule, no collisions, no kerning"""

    def adv_width(self, r, test_masters, gname, w):
        return r.spacing.get(gname, {}).get(w, (0, test_masters[w].advance(test_masters[w].by_name(gname))))[1]

    def test_safe_keeps_figures_apart(self):
        test_masters = masters_with_figures()
        is_digit = ["one", "two", "four", "seven"]
        r = auto.run(test_masters, options=Options(kern_figures="safe", nbsp_follows_space=False))
        for w in range(len(test_masters)):
            for gl in ("comma", "period"):
                for a in is_digit:
                    for b in is_digit:
                        combined_width = self.adv_width(r, test_masters, gl, w) + r.kern.value(a, gl, w) + r.kern.value(gl, b, w)
                        # a class may differ from the measurement by no more than half the clearance
                        self.assertGreaterEqual(combined_width, -13, (a, gl, b, w))
                    # a figure after a glyph is not pulled closer to it
                    self.assertGreaterEqual(r.kern.value(gl, a, w), 0, (gl, a, w))
        self.assertEqual(r.collisions, [])

    def test_off_and_rule(self):
        test_masters = masters_with_figures()
        figures_off = auto.run(test_masters, options=Options(kern_figures="off", nbsp_follows_space=False))
        for a in ("one", "two", "four", "seven"):
            for gl in ("comma", "period"):
                self.assertTrue(abs(figures_off.kern.value(a, gl, 0)) < 10 and abs(figures_off.kern.value(gl, a, 0)) < 10)
        # "as in the rule" with no other corrections — the original rule as is
        self.assertEqual(auto.run(test_masters).to_json(), auto.run(test_masters, options=Options.classic()).to_json())


def masters_with_quote():
    """Synthetic with a quote at the top and a comma at the bottom — they have no common heights"""
    res = []
    for stem_weight, weight_value in ((60, 300.0), (140, 700.0)):
        m = cur_master(stem_weight=stem_weight, weight=weight_value)
        added_glyphs = [
            Glyph("quoteright", [0x2019], 120 + stem_weight, [rect_contour(60, 520, 60 + stem_weight, 700)]),
            Glyph("comma", [0x2C], 120 + stem_weight, [rect_contour(60, -140, 60 + stem_weight, stem_weight)]),
        ]
        res.append(Master(m.upm, m.glyphs + added_glyphs, m.x_height, m.cap_height, m.label, m.weight))
    return res


class MarksApartTest(unittest.TestCase):
    """Quote and comma do not tuck under each other"""

    def counters(self, test_masters, r):
        """(pair, master) → (bounding box gap without kerning, kerning)"""
        res = {}
        for w, m in enumerate(test_masters):
            for lhs, rhs in (("quoteright", "comma"), ("comma", "quoteright")):
                side_values = []
                for gname in (lhs, rhs):
                    i = m.by_name(gname)
                    bbox_rect = contours_rect(m.contours(i))
                    skew_offset, adv_width = r.spacing.get(gname, {}).get(w, (0, m.advance(i)))
                    side_values.append((bbox_rect[0] + skew_offset, adv_width - bbox_rect[2] - skew_offset))
                res[(lhs, rhs, w)] = (side_values[0][1] + side_values[1][0], r.kern.value(lhs, rhs, w))
        return res

    def test_quote_and_comma_stay_side_by_side(self):
        test_masters = masters_with_quote()
        # the original rule pushes the comma under the quote
        prev_val = self.counters(test_masters, auto.run(test_masters, options=Options.classic()))
        self.assertTrue(any(total_white + k < 0 for total_white, k in prev_val.values()), prev_val)
        next_val = self.counters(test_masters, auto.run(test_masters, options=Options(nbsp_follows_space=False)))
        for pair_key, (total_white, k) in next_val.items():
            # no closer than the clearance (with a half-class-precision margin); never loosens
            self.assertGreaterEqual(k, min(0, 25 - total_white) - 13, (pair_key, total_white, k))
            self.assertLessEqual(k, 0, pair_key)


class PreviewTest(unittest.TestCase):
    def test_parse_and_layout(self):
        m = master_list()[0]
        name_set = outcome.parse_text("To/period/space Hя", m)
        self.assertEqual(name_set, ["T", "o", "period", "space", "H"])
        placements, adv_width = outcome.layout(["T", "o"], m, lambda lhs, rhs: -50)
        self.assertEqual(placements, [("T", 0), ("o", 600 - 50)])
        self.assertEqual(adv_width, 600 - 50 + 520)


class ExportTest(unittest.TestCase):
    def test_fea_and_csv(self):
        test_masters = master_list()
        r = auto.run(test_masters)
        report_obj = report.build(test_masters, r, [EMPTY, EMPTY])
        fea = export.kerning_fea(r.kern, 1, "Bold")
        self.assertIn("feature kern {", fea)
        self.assertTrue(fea.rstrip().endswith("} kern;"))
        # glyph pairs — to class pairs
        if r.kern.pairs and r.kern.cells:
            self.assertLess(fea.index("pos " + sorted(r.kern.pairs)[0].replace("|", " ")), fea.index("pos @"))
        with tempfile.TemporaryDirectory() as folder_path:
            file_list = export.save(folder_path, "Test: Sans/Bold", "<p>summary</p>", report_obj, r,
                                [m.label for m in test_masters])
            self.assertTrue(all(os.path.exists(shp) for shp in file_list))
            self.assertTrue(all("/" not in os.path.basename(shp).replace(" — ", "") for shp in file_list))
            self.assertEqual(sum(shp.endswith(".fea") for shp in file_list), 2)


if __name__ == "__main__":
    unittest.main()
