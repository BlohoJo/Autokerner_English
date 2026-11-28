"""Window settings: the default rule doesn't change, the rest does its thing"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from autokerner import auto, kerning  # noqa: E402
from autokerner.fontlab_bridge import OldKerning  # noqa: E402
from autokerner.options import MERGE, Options, preset  # noqa: E402
from tests.synthetic import cur_master  # noqa: E402


def master_list():
    return [cur_master(stem_weight=60, weight=300.0), cur_master(stem_weight=140, weight=700.0)]


class OptionsTest(unittest.TestCase):
    def test_classic_options_equal_plain_run(self):
        # the original rule without the window's corrections — the result of calculation without settings
        self.assertEqual(auto.run(master_list()).to_json(), auto.run(master_list(), options=Options.classic()).to_json())
        self.assertTrue(Options().is_default_rule())

    def test_json_roundtrip_tolerates_unknown(self):
        o = preset("display")
        o.kern_mode = MERGE
        o2 = Options.from_json(o.to_json().replace("{", '{"other": 1, ', 1))
        self.assertEqual(o2.to_dict(), o.to_dict())
        self.assertEqual(Options.from_json("not json").to_dict(), Options().to_dict())

    def test_what_to_calculate(self):
        r = auto.run(master_list(), options=Options(spacing=False, space=False))
        self.assertEqual(r.spacing, {})
        self.assertEqual(r.space, {})
        self.assertIsNotNone(r.kern)
        self.assertIsNone(auto.run(master_list(), options=Options(kerning=False)).kern)

    def test_looseness_moves_sidebearings(self):
        tight = auto.run(master_list(), options=Options(looseness=-15, kerning=False))
        loose_result = auto.run(master_list(), options=Options(looseness=15, kerning=False))
        a, b = tight.plans[0].item("n"), loose_result.plans[0].item("n")
        self.assertLess(a.target_lsb, b.target_lsb)

    def test_fixed_glyph_keeps_its_fields(self):
        r = auto.run(master_list(), fixed={"u"})
        self.assertNotIn("u", r.spacing)
        self.assertIn("u", auto.run(master_list()).spacing)

    def test_strength_scales_kerning(self):
        weak_strength = auto.run(master_list(), options=Options(kern_strength=50))
        strong_strength = auto.run(master_list(), options=Options(kern_strength=150))
        self.assertGreater(weak_strength.kern.value("T", "o", 0), strong_strength.kern.value("T", "o", 0))


class CorrectionsTest(unittest.TestCase):
    """Window corrections to the source rule"""

    def test_wide_space_goes_to_edge_and_stays(self):
        m = [cur_master(space_widths=900, weight=300.0), cur_master(space_widths=900, weight=700.0)]
        original_spacing = auto.run(m, kern=False).space[0]
        soft_space = auto.run(m, options=Options(kerning=False)).space[0]
        self.assertGreater(soft_space, original_spacing)
        self.assertLess(soft_space, 900)
        # recalculating with an already corrected space leaves it unchanged
        m2 = [cur_master(space_widths=soft_space, weight=300.0), cur_master(space_widths=soft_space, weight=700.0)]
        self.assertEqual(auto.run(m2, options=Options(kerning=False)).space, {})

    def test_wide_space_to_target_as_in_rule(self):
        """Choosing “narrow to the target” in the window — space as in the original rule; the preset returns the default"""
        m = [cur_master(space_widths=900, weight=300.0), cur_master(space_widths=900, weight=700.0)]
        before_preset = Options(kerning=False, space_edge=False)
        self.assertEqual(auto.run(m, options=before_preset).space, auto.run(m, kern=False).space)
        # with tighter spacing the lowercase is narrower — and the space target is smaller, from their new widths
        tight = auto.run(m, options=Options(kerning=False, space_edge=False, looseness=-10)).space[0]
        self.assertLess(tight, auto.run(m, kern=False).space[0])
        self.assertFalse(Options.from_dict(before_preset.to_dict()).space_edge)
        self.assertTrue(preset("display", before_preset).space_edge)

    def test_median_neutral_pocket_never_above_max(self):
        from autokerner.kerning import Grid, make_context, make_shape, x_height_of
        m = cur_master()
        grid, xh = Grid(m.upm), x_height_of(m)

        def glyph_shape_fn(i, law):
            return make_shape(m.glyphs[i].edges, m.advance(i), grid, xh, law)
        a = make_context(m, grid, xh, Options.classic().kern_law(), lambda i: glyph_shape_fn(i, Options().kern_law()))
        b = make_context(m, grid, xh, Options().kern_law(), lambda i: glyph_shape_fn(i, Options().kern_law()))
        self.assertLessEqual(b.neutral_pocket, a.neutral_pocket)


class KernValuesTest(unittest.TestCase):
    def test_round_toward_looser_and_cap(self):
        m = kerning.KernMatrix(["a"], [True], [False], [-13, 13, -200, 0])
        kerning.adjust_values(m, round_to=5, max_tight=120)
        self.assertEqual(m.values, [-10, 15, -120, 0])

    def test_loose_cap_zeroes_slack(self):
        m = kerning.KernMatrix(["a"], [True], [False], [533, 120, -60, 0], slack=[0, 7, 9, 0])
        kerning.adjust_values(m, max_loose=150)
        self.assertEqual(m.values, [150, 120, -60, 0])
        self.assertEqual(m.slack, [0, 7, 9, 0])
        m = kerning.KernMatrix(["a"], [True], [False], [533, 0, 0, 0], slack=[40, 0, 0, 0])
        kerning.adjust_values(m, max_loose=150)
        self.assertEqual(m.slack[0], 0)
        self.assertEqual(Options.classic().kern_max_loose, 0)

    def test_nontext_glyphs_are_not_kerned(self):
        from autokerner.model import Glyph, Master
        from tests.synthetic import rect_contour
        m = cur_master()
        glyph_list = list(m.glyphs) + [
            Glyph("underscore", [0x5F], 500, [rect_contour(0, -120, 500, -60)]),
            Glyph("caron", [0x2C7], 300, [rect_contour(60, 560, 240, 640)]),
            Glyph("acutecomb", [0x301], 0, [rect_contour(-180, 560, -60, 680)]),
            Glyph("acutecomb.case", [], 0, [rect_contour(-180, 760, -60, 880)]),
            Glyph("degree", [0xB0], 300, [rect_contour(60, 500, 240, 700)]),
        ]
        m = Master(1000, glyph_list, x_height=500, cap_height=700, label="with marks")
        off_curve = kerning.nontext_glyphs(m)
        self.assertEqual(off_curve, {"underscore", "caron", "acutecomb", "acutecomb.case"})
        val = kerning.matrix_names(m, Options().kern_law())
        without = kerning.matrix_names(m, Options.classic().kern_law())
        self.assertNotIn("caron", val)
        self.assertIn("degree", val)
        self.assertIn("caron", without)

    def test_unlimited_and_fine_precision(self):
        r = kerning.KernRule(visible=5, exception_limit=0)
        self.assertEqual(r.steps()[0][0], 5)
        self.assertGreater(r.limit, 10 ** 9)
        self.assertEqual(kerning.KernRule().steps(), kerning.PRECISION_STEPS)

    def test_merge_keeps_own_pairs(self):
        r = auto.run(master_list())
        name_set = [g.name for g in master_list()[0].glyphs]
        codepoints = {g.name: bool(g.codes) for g in master_list()[0].glyphs}
        own_shift = OldKerning([("T", False, "o", False, -20.0)], {})
        pair_dict, _ = kerning.merge_pairs(r.kern, name_set, codepoints, own_shift.has)
        self.assertNotIn("T|o", pair_dict)
        self.assertTrue(pair_dict)
        only_period, _ = kerning.merge_pairs(r.kern, name_set, codepoints, own_shift.has, only={"period"})
        self.assertTrue(all("period" in pair_key.split("|") for pair_key in only_period))

    def test_overrides_win(self):
        r = auto.run(master_list())
        cur_plan = kerning.with_overrides(r.kern, {"T|o": [-5, -6]})
        self.assertEqual([cur_plan.value("T", "o", 0), cur_plan.value("T", "o", 1)], [-5, -6])
        self.assertNotEqual(r.kern.value("T", "o", 0), -5)


if __name__ == "__main__":
    unittest.main()


class OpticalSpacingTest(unittest.TestCase):
    """Soft white measurement at the edge (`white_soft`, tasks #1, #2)"""

    def white_space(self, shifted_contours, adv_width):
        from autokerner.geometry import ink_profile
        from autokerner.model import Glyph
        from autokerner.spacing import SpacingRule, white, white_soft
        prof = ink_profile(Glyph("a", [], adv_width, shifted_contours).edges, 0, 700, 1000 / 256)
        return white(prof, adv_width, 70)[1], white_soft(prof, adv_width, SpacingRule(soft=True), 1000)[1]

    def test_plain_stem_same_as_hard(self):
        from tests.synthetic import rect_contour
        hard_white, soft_white = self.white_space([rect_contour(50, -20, 130, 720)], 180)
        self.assertAlmostEqual(hard_white, soft_white, places=6)

    def test_white_behind_serif_counts_less(self):
        from tests.synthetic import rect_contour
        I = [rect_contour(110, 0, 190, 700), rect_contour(50, 0, 250, 40), rect_contour(50, 660, 250, 700)]
        hard_white, soft_white = self.white_space(I, 300)
        self.assertLess(soft_white, hard_white)

    def test_deep_open_side_counts_more(self):
        from tests.synthetic import rect_contour
        bracket_contours = [rect_contour(50, 0, 130, 700), rect_contour(50, 0, 400, 60), rect_contour(50, 640, 400, 700)]
        hard_white, soft_white = self.white_space(bracket_contours, 450)
        self.assertGreater(soft_white, hard_white)

    def soft_white(self, shifted_contours, adv_width, weight_value):
        from autokerner.geometry import ink_profile
        from autokerner.model import Glyph
        from autokerner.spacing import SpacingRule, white_soft
        prof = ink_profile(Glyph("a", [], adv_width, shifted_contours).edges, 0, 700, 1000 / 256)
        return white_soft(prof, adv_width, SpacingRule(soft=True, serif_weight=weight_value), 1000)

    def test_short_serif_weighs_less(self):
        from tests.synthetic import rect_contour
        I = [rect_contour(110, 0, 190, 700), rect_contour(50, 0, 250, 40), rect_contour(50, 660, 250, 700)]
        self.assertLess(self.soft_white(I, 300, 0.75)[1], self.soft_white(I, 300, 1.0)[1])

    def test_diagonal_and_long_arm_are_not_serifs(self):
        from autokerner.geometry import Contour
        from tests.synthetic import rect_contour
        diagonal_contours = [Contour([("moveTo", (50, 0)), ("lineTo", (130, 0)), ("lineTo", (330, 700)),
                               ("lineTo", (250, 700)), ("closePath",)])]
        T = [rect_contour(260, 0, 340, 700), rect_contour(10, 640, 590, 700)]
        for shifted_contours, adv_width in ((diagonal_contours, 380), (T, 600)):
            self.assertEqual(self.soft_white(shifted_contours, adv_width, 0.75), self.soft_white(shifted_contours, adv_width, 1.0))

    def test_heights_by_letters(self):
        from autokerner.model import Glyph, Master
        from autokerner.spacing import heights
        from tests.synthetic import rect_contour
        m = cur_master()
        # «x» with ascenders and descenders: bounding box larger than x-height
        glyph_list = [g for g in m.glyphs if g.name != "x"] + [
            Glyph("x", [0x78], 480, [rect_contour(30, -150, 450, 700)]),
            Glyph("z", [0x7A], 480, [rect_contour(30, 0, 450, 500)]),
            Glyph("v", [0x76], 480, [rect_contour(30, 0, 450, 500)])]
        m = Master(1000, glyph_list, x_height=500, cap_height=700, label="swashes")
        self.assertEqual(heights(m)[2], 850)
        self.assertEqual(heights(m, True)[2], 500)
        self.assertFalse(Options.classic().spacing_rule().robust_heights)

    def test_punctuation_edge_at_mid_protrusion(self):
        from autokerner.model import Glyph, Master
        from autokerner.spacing import SpacingRule, _protruding_sides, stem_sides
        from tests.synthetic import rect_contour
        m = cur_master()
        arc_glyph = Glyph("n", [0x6E], 500, [rect_contour(150, 0, 230, 500), rect_contour(20, 330, 150, 360),
                                         rect_contour(370, 0, 450, 500)])
        serifs_glyph = Glyph("H", [0x48], 640, [rect_contour(160, 0, 240, 700), rect_contour(60, 0, 340, 30),
                                            rect_contour(400, 0, 480, 700)])
        m = Master(1000, [g for g in m.glyphs if g.name not in ("n", "H")] + [arc_glyph, serifs_glyph], x_height=500,
                   cap_height=700, label="overshoots")
        rule = SpacingRule(soft=True)
        i = m.glyph(0x6E)
        # overshoot 70% of the height past the serif — it counts as the edge
        self.assertEqual(_protruding_sides(m, i, stem_sides(m, i, 250), 500, rule)[0], 20)
        # long serif at the baseline — the stem remains the edge
        i = m.glyph(0x48)
        side_values = stem_sides(m, i, 350)
        self.assertEqual(_protruding_sides(m, i, side_values, 700, rule), side_values)

    def test_classic_keeps_hard_rule(self):
        self.assertFalse(Options.classic().spacing_rule().soft)
        self.assertTrue(Options().spacing_rule().soft)


class ItalicTest(unittest.TestCase):
    """Italic along the slant (`deskewed`) and cursive structure (`cursive_of`)"""

    def test_slanted_stem_is_straight_after_deskew(self):
        import math
        from autokerner.geometry import Contour, deskewed, ink_profile, slant_of
        from autokerner.model import Glyph
        self.assertEqual(slant_of(0), 0.0)
        t = slant_of(-12)
        self.assertAlmostEqual(t, math.tan(math.radians(12)))
        stem_value = Contour([("moveTo", (100, 0)), ("lineTo", (180, 0)), ("lineTo", (180 + 500 * t, 500)),
                         ("lineTo", (100 + 500 * t, 500)), ("closePath",)])
        prof = ink_profile(Glyph("l", [], 300, [stem_value]).edges, 0, 500, 1000 / 256)
        left_cluster = [x for x in deskewed(prof, t).left if x is not None]
        self.assertLess(max(left_cluster) - min(left_cluster), 1.0)
        self.assertGreater(max(prof.left) - min(prof.left), 90)

    def glyph_with_entry(self, gname, codepoint, serif_below=False):
        from autokerner.model import Glyph
        from tests.synthetic import rect_contour
        # stem and entry hook at top left, 110 beyond the stem
        shifted_contours = [rect_contour(150, 0, 230, 500), rect_contour(40, 380, 150, 420),
                   rect_contour(370, 0, 450, 500)]
        if serif_below:
            shifted_contours.append(rect_contour(40, 0, 150, 40))
        return Glyph(gname, [codepoint], 500, shifted_contours)

    def cur_master(self, serif_below=False):
        from autokerner.model import Master
        m = cur_master()
        sample_letters = {ord(ch): ch for ch in "nmuirp"}
        own_pairs = [g for g in m.glyphs if not set(g.codes) & set(sample_letters)]
        return Master(1000, own_pairs + [self.glyph_with_entry(ch, elem, serif_below) for elem, ch in sample_letters.items()],
                      x_height=500, cap_height=700, label="input")

    def test_cursive_structure(self):
        from autokerner.spacing import cursive_of
        self.assertTrue(cursive_of(self.cur_master(), 500, 1000 / 256))
        # overshoot both top and bottom — serifs of an upright font
        self.assertFalse(cursive_of(self.cur_master(serif_below=True), 500, 1000 / 256))
        self.assertFalse(cursive_of(cur_master(), 500, 1000 / 256))

    def test_white_behind_entry_counts_from_body(self):
        from autokerner.geometry import ink_profile
        from autokerner.spacing import SpacingRule, white_soft
        from tests.synthetic import rect_contour
        from autokerner.model import Glyph
        rule = SpacingRule(soft=True, cursive=True)
        n = self.glyph_with_entry("n", 0x6E)
        prof = ink_profile(n.edges, 0, 500, 1000 / 256)
        without, with_serif = white_soft(prof, 500.0, rule, 1000), white_soft(prof, 500.0, rule, 1000, True)
        self.assertGreater(with_serif[0], without[0])
        self.assertEqual(with_serif[1], without[1])
        stem_value = ink_profile(Glyph("l", [], 300, [rect_contour(100, 0, 180, 500)]).edges, 0, 500, 1000 / 256)
        self.assertEqual(white_soft(stem_value, 300.0, rule, 1000), white_soft(stem_value, 300.0, rule, 1000, True))

    def test_options(self):
        self.assertTrue(Options().spacing_rule().cursive)
        self.assertTrue(Options().spacing_rule().slant)
        self.assertFalse(Options.classic().spacing_rule().cursive)
        self.assertFalse(Options.classic().spacing_rule().slant)


class LowerOverhangTest(unittest.TestCase):
    """A lowercase tail over lowercase does not form a pocket (issue #3)"""

    def master_with_f(self):
        from autokerner.model import Glyph, Master
        from tests.synthetic import rect_contour
        m = cur_master()
        f = Glyph("f", [0x66], 380, [rect_contour(60, 0, 140, 760), rect_contour(60, 700, 360, 760),
                                      rect_contour(20, 440, 170, 500)])
        f_alt = Glyph("f.ss01", [], 380, list(f.contours))
        # «д» with a curl to the left high above its neighbor
        d = Glyph("d", [0x64], 480, [rect_contour(60, 0, 420, 500), rect_contour(-200, 760, 300, 820),
                                      rect_contour(260, 500, 320, 820)])
        return Master(1000, list(m.glyphs) + [f, f_alt, d], x_height=500, cap_height=700, label="with f")

    def val_at(self, m, law, a, b):
        matrix_obj = kerning.make_matrix(m, law)
        i, j = matrix_obj.names.index(a), matrix_obj.names.index(b)
        return matrix_obj.values[i * matrix_obj.n + j]

    def test_hook_over_lowercase_is_not_kerned(self):
        m = self.master_with_f()
        self.assertLess(self.val_at(m, Options.classic().kern_law(), "f", "o"), 0)
        self.assertEqual(self.val_at(m, Options().kern_law(), "f", "o"), 0)
        self.assertEqual(self.val_at(m, Options().kern_law(), "f.ss01", "o"), 0)
        # capital over lowercase — as before
        self.assertEqual(self.val_at(m, Options().kern_law(), "T", "o"),
                         self.val_at(m, Options.classic().kern_law(), "T", "o"))

    def test_letters_collide_above_the_line_without_push(self):
        m = self.master_with_f()
        # the tails of two d's meet above the baseline: the base rule spaces them apart, the correction doesn't
        self.assertGreater(self.val_at(m, Options.classic().kern_law(), "d", "d"), 0)
        self.assertEqual(self.val_at(m, Options().kern_law(), "d", "d"), 0)

    def test_curl_of_right_letter_over_lowercase_is_not_kerned(self):
        m = self.master_with_f()
        self.assertLess(self.val_at(m, Options.classic().kern_law(), "u", "d"), 0)
        self.assertEqual(self.val_at(m, Options().kern_law(), "u", "d"), 0)

    def test_fast_loop_matches_kernel(self):
        m = self.master_with_f()
        law = Options().kern_law()
        matrix_obj = kerning.make_matrix(m, law)
        grid, xh = kerning.Grid(m.upm), kerning.x_height_of(m)
        shape_list = {}
        for gname in matrix_obj.names:
            i = m.by_name(gname)
            shp = kerning.make_shape(m.glyphs[i].edges, m.advance(i), grid, xh, law)
            codepoints = m.codes_by_glyph.get(i)
            codepoint = min(codepoints) if codepoints else kerning.MAXCODE
            shp.lower = kerning._lower_letter(m, codepoint, gname)
            letter_case = kerning._letter_case(m, codepoint, gname)
            if letter_case is not None:
                _, is_cap, x_height_val = kerning.heights(m, True)
                shp.body_lo = kerning._row(grid, -kerning.BODY_MARGIN * m.upm)
                shp.body_hi = kerning._row(grid, (x_height_val if letter_case == "lower" else is_cap) + kerning.BODY_MARGIN * m.upm)
            shape_list[gname] = shp
        ctx = kerning.make_context(m, grid, xh, law, lambda i: shape_list[m.name(i)])
        for a in ("f", "f.ss01", "n", "o", "T", "u", "d"):
            for b in ("o", "n", "u", "x", "f", "d"):
                lhs, rhs = shape_list[a], shape_list[b]
                kind_code = kerning.pair_kind(lhs.kind, rhs.kind)
                law_part = law.part(kind_code)
                k, _ = kerning.kernel(lhs, rhs, law_part, law.slopes.index(law_part.slope),
                                      kerning.floor_of(kind_code, ctx.neutral_pocket), law, m.upm, ctx.usual_gap)
                self.assertEqual(matrix_obj.values[matrix_obj.names.index(a) * matrix_obj.n + matrix_obj.names.index(b)], k, a + b)


def with_figures(stem_weight=80, proportional=True):
    """Synthetic with ten figures: varying widths (proportional) or uniform"""
    from autokerner.model import Glyph, Master
    from tests.synthetic import rect_contour
    mst = cur_master(stem_weight=stem_weight)
    glyph_list = [g for g in mst.glyphs if g.name not in ("one", "two")]
    for elem in range(10):
        adv_width = (420 + 30 * elem) if proportional else 560
        x0 = 60 + 4 * elem
        if elem == 7:
            # "7" with a crossbar at the top: pocket below, pairs with it are kerned
            shifted_contours = [rect_contour(x0, 620, adv_width - 60, 700),
                       rect_contour((x0 + adv_width - 60) / 2 - 40, 0, (x0 + adv_width - 60) / 2 + 40, 700)]
        else:
            # "4" is lower than the rest: goes under the crossbar of "7"
            shifted_contours = [rect_contour(x0, 0, adv_width - 60, 500 if elem == 4 else 700)]
        glyph_list.append(Glyph("d%d" % elem, [0x30 + elem], adv_width, shifted_contours))
    glyph_list.append(Glyph("hyphen", [0x2D], 330, [rect_contour(40, 230, 290, 300)]))
    return Master(1000, glyph_list, x_height=500, cap_height=700, label="figures", weight=400.0)


class DensityTest(unittest.TestCase):
    """Looseness −10%: all glyphs in the group at once, no threshold; by default each keeps its own density"""

    def test_every_letter_moves_alike(self):
        m = [cur_master(stem_weight=80)]
        flat_val = auto.run(m, options=Options(kerning=False)).plans[0]
        tight = auto.run(m, options=Options(kerning=False, looseness=-10)).plans[0]
        x_shifts = set()
        for gname in ("n", "u", "o", "x"):
            ia, ib = flat_val.item(gname), tight.item(gname)
            # alignment same as without density (only beyond threshold)
            spacing_edit = (ia.delta_left, ia.delta_right) if ia.shift >= flat_val.threshold_units else (0, 0)
            x_shifts.add((ib.delta_left - spacing_edit[0], ib.delta_right - spacing_edit[1]))
            self.assertTrue(ib.applied(tight.threshold_units))
        # density shift one per group: −10% white per line
        self.assertEqual(len(x_shifts), 1)
        dl, dr = x_shifts.pop()
        self.assertLess(dl, 0)
        self.assertEqual(dl, dr)

    def test_classic_rule_untouched(self):
        self.assertEqual(Options.classic().total_looseness(), 0.0)
        self.assertEqual(Options().total_looseness(), 0.0)
        self.assertAlmostEqual(Options(looseness=-10).total_looseness(), -0.1)
        self.assertAlmostEqual(Options(spacing_density=-10, looseness=10).total_looseness(), -0.01)

    def test_default_keeps_font_colour(self):
        """By default, lowercase sidebearings are as in the source rule (no overall density shift)"""
        m = [cur_master(stem_weight=80)]
        dialog = auto.run(m, options=Options(kerning=False)).plans[0]
        rule_copy = auto.run(m, kern=False).plans[0]
        for gname in ("n", "u", "o", "x"):
            self.assertEqual((dialog.item(gname).target_lsb, dialog.item(gname).target_rsb),
                             (rule_copy.item(gname).target_lsb, rule_copy.item(gname).target_rsb))

    def test_punctuation_follows_letters(self):
        m = [cur_master(stem_weight=80)]
        flat_val = auto.run(m, options=Options(kerning=False)).plans[0].item("period")
        tight = auto.run(m, options=Options(kerning=False, looseness=-10)).plans[0].item("period")
        self.assertLess(tight.target_lsb + tight.target_rsb, flat_val.target_lsb + flat_val.target_rsb)


class FiguresTest(unittest.TestCase):
    def test_proportional_figures_spaced_tabular_not(self):
        r = auto.run([with_figures()], options=Options(kerning=False)).plans[0]
        self.assertIsNotNone(r.item("d1"))
        r = auto.run([with_figures(proportional=False)], options=Options(kerning=False)).plans[0]
        self.assertIsNone(r.item("d1"))
        r = auto.run([with_figures()], options=Options.classic(kerning=False)).plans[0]
        self.assertIsNone(r.item("d1"))

    def test_figure_pairs_kerned_only_when_proportional(self):
        from autokerner.kerning import make_matrix
        kern_law_obj = Options().kern_law()
        for proportional, has_any in ((True, True), (False, False)):
            mst = with_figures(proportional=proportional)
            matrix_obj = make_matrix(mst, kern_law_obj)
            is_digit = [i for i, gname in enumerate(matrix_obj.names) if gname.startswith("d")]
            n = len(matrix_obj.names)
            nonzero_count = sum(1 for a in is_digit for b in is_digit if matrix_obj.values[a * n + b])
            self.assertEqual(nonzero_count > 0, has_any)


class EnclosureTest(unittest.TestCase):
    def test_hyphen_not_clamped_in_fork(self):
        from autokerner.kerning import ENCLOSURE_GAP, Grid, KernShape, make_shape, stop_enclosure, _row
        from autokerner.geometry import Contour
        from autokerner.model import Glyph, Master

        def polyline(*pts):
            return Contour([("moveTo", pts[0])] + [("lineTo", p) for p in pts[1:]] + [("closePath",)])
        # k with a fork on the right: arm at top, leg at bottom, middle empty
        k = Glyph("k", [0x6B], 520, [polyline((40, 0), (120, 0), (120, 700), (40, 700)),
                                     polyline((120, 230), (480, 500), (400, 500), (120, 290)),
                                     polyline((120, 210), (400, 0), (480, 0), (120, 270))])
        hyphen_glyph = Glyph("hyphen", [0x2D], 330, [polyline((40, 230), (290, 230), (290, 300), (40, 300))])
        mst = Master(1000, [k, hyphen_glyph], x_height=500, cap_height=700, label="coverage", weight=400.0)
        kern_law_obj = Options().kern_law()
        grid = Grid(1000)
        shp = [make_shape(g.edges, g.advance, grid, 500, kern_law_obj) for g in mst.glyphs]
        value_rows = [0, -200, 0, 0]       # k|hyphen pushed deep into the fork
        slack_values = [32767] * 4
        stop_enclosure(value_rows, slack_values, 2, shp, _row(grid, 0), _row(grid, 700), 1000, 10)
        self.assertGreater(value_rows[1], -200)
        self.assertLessEqual(value_rows[1], 0)
        # exact threshold: 1% denser and the hyphen would be squeezed
        self.assertLess(value_rows[1], 0)


class PerSideTest(unittest.TestCase):
    def test_only_the_side_that_stands_out_moves(self):
        """One side is off — it's changed, the other stays as the designer set it"""
        from autokerner.model import Glyph, Master
        from tests.synthetic import rect_contour
        mst = cur_master(stem_weight=80)
        # n left sidebearing 60 wider, right unchanged: the rule moves the right by 10
        n = Glyph("n", [0x6E], 560, [rect_contour(110, 0, 190, 500), rect_contour(430, 0, 510, 500),
                                     rect_contour(110, 420, 510, 500)])
        master2 = Master(1000, [g if g.name != "n" else n for g in mst.glyphs], x_height=500, cap_height=700,
                    label="n is shifted", weight=400.0)
        per_side_result = auto.run([master2], options=Options(kerning=False, spacing_density=0,
                                                      spacing_per_side=True)).plans[0].item("n")
        whole_result = auto.run([master2], options=Options(kerning=False, spacing_density=0,
                                                  spacing_per_side=False)).plans[0].item("n")
        self.assertEqual(per_side_result.delta_left, whole_result.delta_left)
        self.assertLess(per_side_result.delta_left, -12)
        self.assertEqual(whole_result.delta_right, 10)
        self.assertEqual(per_side_result.delta_right, 0)


class BelowCutTest(unittest.TestCase):
    def test_hook_under_neighbour_makes_no_pocket(self):
        """The hook of j extending far left under its neighbor does not form a pocket"""
        from autokerner.geometry import Contour
        from autokerner.kerning import make_matrix
        from autokerner.model import Glyph, Master
        from tests.synthetic import rect_contour

        def polyline(*pts):
            return Contour([("moveTo", pts[0])] + [("lineTo", p) for p in pts[1:]] + [("closePath",)])
        n = Glyph("n", [0x6E], 500, [rect_contour(50, 0, 130, 500), rect_contour(370, 0, 450, 500),
                                     rect_contour(50, 420, 450, 500)])
        # j: stem and hook below the baseline, extending 160 to the left of the stem
        j = Glyph("j", [0x6A], 230, [rect_contour(100, -150, 180, 500), rect_contour(-60, -230, 180, -150)])
        mst = Master(1000, [n, j], x_height=500, cap_height=700, label="nj", weight=400.0)
        for cut, has_any in ((False, True), (True, False)):
            matrix_obj = make_matrix(mst, Options(kern_below_cut=cut).kern_law())
            i, k = matrix_obj.names.index("n"), matrix_obj.names.index("j")
            self.assertEqual(matrix_obj.values[i * matrix_obj.n + k] < 0, has_any)


def unspaced_master(sidebearing=0, stem_weight=80):
    """Synthetic with no spacing: all glyphs have sidebearing `side`, more than ten letters; `bold` — stem"""
    from autokerner.geometry import contours_rect, shift_contours
    from autokerner.model import Glyph, Master
    mst = cur_master(stem_weight=stem_weight)
    glyph_list, sample_letters = [], {}
    for g in mst.glyphs:
        bbox_rect = contours_rect(g.contours) if g.contours else None
        if bbox_rect is None:
            glyph_list.append(g)
            continue
        shifted_contours = shift_contours(g.contours, sidebearing - bbox_rect[0])
        glyph_list.append(Glyph(g.name, list(g.codes), int(bbox_rect[2] - bbox_rect[0]) + 2 * sidebearing, shifted_contours))
        sample_letters[g.name] = glyph_list[-1]
    # more letters so the check sees the whole font: copies of H, O, n
    for gname, codepoint, sample_shape in (("A", 0x41, "H"), ("B", 0x42, "H"), ("C", 0x43, "O"), ("D", 0x44, "O"),
                              ("E", 0x45, "H"), ("h", 0x68, "n"), ("m", 0x6D, "n"), ("a", 0x61, "o")):
        ob = sample_letters[sample_shape]
        glyph_list.append(Glyph(gname, [codepoint], ob.advance, ob.contours))
    return Master(1000, glyph_list, x_height=500, cap_height=700, label="no spacing", weight=400.0)


def with_sidebearings(mst, side_values):
    """A copy of the master where glyphs' `sidebearings` (name → (left, right)) are set by hand"""
    from autokerner.geometry import contours_rect, shift_contours
    from autokerner.model import Glyph, Master
    glyph_list = []
    for g in mst.glyphs:
        if g.name in side_values and g.contours:
            bbox_rect = contours_rect(g.contours)
            lhs, rhs = side_values[g.name]
            g = Glyph(g.name, list(g.codes), int(bbox_rect[2] - bbox_rect[0]) + lhs + rhs, shift_contours(g.contours, lhs - bbox_rect[0]))
        glyph_list.append(g)
    return Master(mst.upm, glyph_list, x_height=mst.x_height, cap_height=mst.cap_height, label=mst.label, weight=mst.weight)


class FromZeroTest(unittest.TestCase):
    """Spacing from scratch: a font with no sidebearings"""

    def test_detects_unspaced_only(self):
        from autokerner import zero
        self.assertTrue(zero.unspaced(unspaced_master(0)))
        self.assertTrue(zero.unspaced(unspaced_master(50)))      # same sidebearings as in the editor
        self.assertFalse(zero.unspaced(cur_master()))

    def test_spaces_from_zero(self):
        mst = unspaced_master(0)
        cur_plan = auto.run([mst], options=Options(kerning=False)).plans[0]
        self.assertTrue(cur_plan.from_zero)
        self.assertGreater(cur_plan.side_h, 20)
        for gname in ("H", "n", "o", "O", "x"):
            rec = cur_plan.item(gname)
            self.assertGreater(rec.target_lsb, 0, gname)
            self.assertGreater(rec.target_rsb, 0, gname)

    def test_side_h_by_hand(self):
        """H — rectangles without serifs: the mean white at the side is the sidebearing"""
        cur_plan = auto.run([unspaced_master(0)], options=Options(kerning=False, spacing_side_h=120)).plans[0]
        rec = cur_plan.item("H")
        self.assertEqual((rec.target_lsb, rec.target_rsb), (120, 120))
        self.assertEqual(cur_plan.side_h, 120)

    def test_guess_both_groups(self):
        from autokerner import spacing, zero
        mst = unspaced_master(0)
        _upm, is_cap, xh = spacing.heights(mst, True)
        guessed_targets = zero.guess(mst, xh, is_cap)
        self.assertEqual(set(guessed_targets), {"upper", "lower"})
        self.assertTrue(all(10 < v < 300 for v in guessed_targets.values()), guessed_targets)

    def test_hand_spaced_letters_lead(self):
        """n and o spaced by eye: the density is their average white, all lowercase glyphs follow it (including
        the samples themselves), capitals follow with the same correction to the guess"""
        mst = with_sidebearings(unspaced_master(0), {"n": (70, 70), "o": (60, 60)})
        cur_plan = auto.run([mst], options=Options(kerning=False)).plans[0]
        self.assertTrue(cur_plan.from_zero)
        self.assertEqual((cur_plan.side_source, cur_plan.side_letters), ("hand", ("n", "o")))
        n = cur_plan.item("n")
        self.assertTrue(60 <= n.target_lsb <= 90, n.target_lsb)
        # h and m are copies of n: spaced the same as n
        for gname in ("h", "m"):
            rec = cur_plan.item(gname)
            self.assertEqual((rec.target_lsb, rec.target_rsb), (n.target_lsb, n.target_rsb), gname)
        looser_spacing = with_sidebearings(unspaced_master(0), {"n": (110, 110), "o": (95, 95)})
        plan2 = auto.run([looser_spacing], options=Options(kerning=False)).plans[0]
        self.assertGreater(plan2.item("H").target_lsb, cur_plan.item("H").target_lsb)
        self.assertGreater(plan2.side_h, cur_plan.side_h)

    def test_number_wins_over_samples(self):
        mst = with_sidebearings(unspaced_master(0), {"n": (70, 70), "o": (60, 60)})
        cur_plan = auto.run([mst], options=Options(kerning=False, spacing_side_h=120)).plans[0]
        self.assertEqual(cur_plan.side_source, "set")
        self.assertEqual((cur_plan.item("H").target_lsb, cur_plan.item("H").target_rsb), (120, 120))

    def master_weights(self):
        """three weights with no sidebearings: light, regular, bold"""
        return [unspaced_master(0, stem_weight=wgt) for wgt in (40, 80, 140)]

    def test_samples_lead_all_masters(self):
        """n and o are spaced only in the medium weight: it keeps their density, the rest take the same
        correction to their guessed value — the weight order is preserved, the medium doesn't stand out"""
        master_weights = self.master_weights()
        master_weights[1] = with_sidebearings(master_weights[1], {"n": (95, 95), "o": (85, 85)})
        plan_list = auto.run(master_weights, options=Options(kerning=False)).plans
        self.assertEqual([rhs.side_source for rhs in plan_list], ["carried", "hand", "carried"])
        guessed_targets = auto.run(self.master_weights(), options=Options(kerning=False)).plans
        correction_scale = plan_list[1].zero_scale
        for w in (0, 2):
            for grp, k in correction_scale.items():
                self.assertAlmostEqual(plan_list[w].zero_scale[grp], k, places=6)
            self.assertNotEqual(plan_list[w].side_h, guessed_targets[w].side_h)
        self.assertGreater(plan_list[0].side_h, plan_list[1].side_h)
        self.assertGreater(plan_list[1].side_h, plan_list[2].side_h)

    def test_number_sets_middle_weight(self):
        """the number from the window sets the medium-weight master, the others follow with the same correction
        (previously all weights got the same H sidebearing)"""
        plan_list = auto.run(self.master_weights(), options=Options(kerning=False, spacing_side_h=120)).plans
        self.assertEqual([rhs.side_source for rhs in plan_list], ["carried", "set", "carried"])
        self.assertEqual((plan_list[1].item("H").target_lsb, plan_list[1].item("H").target_rsb), (120, 120))
        self.assertGreater(plan_list[0].side_h, 120)
        self.assertLess(plan_list[2].side_h, 120)

    def test_one_master_unchanged(self):
        """one master has nowhere to transfer: as before"""
        mst = with_sidebearings(unspaced_master(0), {"n": (70, 70), "o": (60, 60)})
        self.assertEqual(auto.run([mst], options=Options(kerning=False)).plans[0].side_source, "hand")

    def test_stray_letter_is_no_sample(self):
        """x sidebearing (not from reference letters) — not a reference: density is guessed"""
        from autokerner import zero
        mst = with_sidebearings(unspaced_master(0), {"x": (80, 80)})
        self.assertEqual(zero.hand_spaced(mst), {})
        cur_plan = auto.run([mst], options=Options(kerning=False)).plans[0]
        self.assertEqual((cur_plan.side_source, cur_plan.side_letters), ("guess", ()))

    def test_symbols_from_zero(self):
        """from scratch symbols are placed by the rules (+ — own, ≡ — shared), box drawing stays; in
        a spaced font symbols are not touched"""
        from autokerner.model import Glyph, Master
        from tests.synthetic import rect_contour

        def with_symbols(mst, sidebearing):
            glyph_list = list(mst.glyphs) + [
                Glyph("plus", [0x2B], 300 + 2 * sidebearing, [rect_contour(sidebearing, 220, sidebearing + 300, 280),
                                                      rect_contour(sidebearing + 120, 100, sidebearing + 180, 400)]),
                Glyph("uni2261", [0x2261], 300 + 2 * sidebearing, [rect_contour(sidebearing, 150 + 100 * k, sidebearing + 300, 190 + 100 * k)
                                                           for k in range(3)]),
                Glyph("uni2500", [0x2500], 600, [rect_contour(0, 230, 600, 270)])]
            return Master(mst.upm, glyph_list, x_height=mst.x_height, cap_height=mst.cap_height, label=mst.label, weight=mst.weight)

        cur_plan = auto.run([with_symbols(unspaced_master(0), 0)], options=Options(kerning=False)).plans[0]
        self.assertTrue(cur_plan.from_zero)
        for gname in ("plus", "uni2261"):
            rec = cur_plan.item(gname)
            self.assertGreater(rec.target_lsb, 0, gname)
            self.assertGreater(rec.target_rsb, 0, gname)
        rec = cur_plan.item("uni2500")
        self.assertTrue(rec is None or (rec.target_lsb, rec.target_rsb) == (0, 0))
        result_obj = auto.run([with_symbols(cur_master(), 40)], options=Options(kerning=False))
        self.assertFalse(result_obj.plans[0].from_zero)
        self.assertNotIn("plus", result_obj.spacing)
        self.assertNotIn("uni2261", result_obj.spacing)

    def test_off_and_classic_keep_rule(self):
        for o in (Options(kerning=False, spacing_from_zero=False), Options.classic(kerning=False)):
            self.assertFalse(auto.run([unspaced_master(0)], options=o).plans[0].from_zero)
        self.assertFalse(auto.run([cur_master()], options=Options(kerning=False)).plans[0].from_zero)
