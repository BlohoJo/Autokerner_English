"""Writing the result to a ready file (web version): TrueType and CFF, no external
fonts — a small font is assembled from synthetics"""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from fontTools.fontBuilder import FontBuilder  # noqa: E402
from fontTools.pens.t2CharStringPen import T2CharStringPen  # noqa: E402
from fontTools.pens.ttGlyphPen import TTGlyphPen  # noqa: E402

from autokerner import auto, fontfile, otf, outcome  # noqa: E402
from autokerner.geometry import contours_rect, split_contours  # noqa: E402
from autokerner.options import MERGE, Options  # noqa: E402
from tests.synthetic import cur_master  # noqa: E402


def collect(cff=False):
    """Font bytes from a synthetic master"""
    m = cur_master()
    order_fn = [g.name for g in m.glyphs]
    fb = FontBuilder(1000, isTTF=not cff)
    fb.setupGlyphOrder(order_fn)
    fb.setupCharacterMap({elem: g.name for g in m.glyphs for elem in g.codes})
    drawings = {}
    for g in m.glyphs:
        pen = T2CharStringPen(g.advance, None) if cff else TTGlyphPen(None)
        for contour_obj in g.contours:
            for elem in contour_obj.commands:
                if elem[0] == "moveTo":
                    pen.moveTo(elem[1])
                elif elem[0] == "lineTo":
                    pen.lineTo(elem[1])
                elif elem[0] == "closePath":
                    pen.closePath()
        drawings[g.name] = pen.getCharString() if cff else pen.glyph()
    if cff:
        fb.setupCFF("Synthetic", {"FullName": "Synthetic"}, drawings, {})
    else:
        fb.setupGlyf(drawings)
    advance_widths = {g.name: g.advance for g in m.glyphs}
    fb.setupHorizontalMetrics({gname: (advance_widths[gname], 0) for gname in order_fn})
    fb.setupHorizontalHeader(ascent=800, descent=-200)
    fb.setupNameTable({"familyName": "Synthetic", "styleName": "Regular"})
    fb.setupOS2(sxHeight=500, sCapHeight=700, usWeightClass=400)
    fb.setupPost()
    import io
    buffer = io.BytesIO()
    fb.font.save(buffer)
    return buffer.getvalue()


class WriteTest(unittest.TestCase):
    def circle(self, cff, kern_mode=None):
        pair_data = collect(cff)
        font_obj = fontfile.open_font(pair_data)
        m = otf.master_from_font(font_obj)
        o = Options() if kern_mode is None else Options(kern_mode=kern_mode)
        previous_owner = fontfile.FileKerning(font_obj)
        r = auto.run([m], options=o)
        kind_code = outcome.write_mode(o, [previous_owner])
        pair_dict = None
        if kind_code == outcome.MISSING:
            pair_dict, _ = outcome.pair_writes(r.kern, [g.name for g in m.glyphs],
                                          {g.name: bool(g.codes) for g in m.glyphs}, [previous_owner], kind_code)
        fontfile.apply(font_obj, r, 0, kind_code, pair_dict)
        new_records = fontfile.save_font(font_obj)
        after_master = outcome.kern_after(r.kern, previous_owner, 0, kind_code, writes=pair_dict)
        return r, fontfile.check(m, r, new_records, after_master), new_records

    def test_truetype_round_trip(self):
        r, errors_list, _ = self.circle(cff=False)
        self.assertTrue(r.spacing)
        self.assertEqual(errors_list, [])

    def test_cff_round_trip(self):
        r, errors_list, _ = self.circle(cff=True)
        self.assertTrue(r.spacing)
        self.assertEqual(errors_list, [])

    def test_written_kerning_reads_back(self):
        r, _, new_records = self.circle(cff=False)
        k = fontfile.FileKerning(fontfile.open_font(new_records))
        self.assertEqual(k.value("T", "o"), r.kern.value("T", "o", 0))
        self.assertTrue(k.count)

    def test_merge_into_empty_writes_whole(self):
        _, errors_list, _ = self.circle(cff=False, kern_mode=MERGE)
        self.assertEqual(errors_list, [])

    def test_merge_keeps_legacy_kern_table(self):
        """Add to a font whose own kerning is only in the old kern table:
        its pairs move to GPOS along with the new ones, not lost"""
        import io
        from fontTools.ttLib import TTFont, newTable
        from fontTools.ttLib.tables._k_e_r_n import KernTable_format_0
        f = TTFont(io.BytesIO(collect(cff=False)))
        kern_table_obj = KernTable_format_0()
        kern_table_obj.version, kern_table_obj.coverage, kern_table_obj.tupleIndex = 0, 1, 0
        kern_table_obj.kernTable = {("T", "o"): -77}
        f["kern"] = newTable("kern")
        f["kern"].version, f["kern"].kernTables = 0, [kern_table_obj]
        buffer = io.BytesIO()
        f.save(buffer)
        font_obj = fontfile.open_font(buffer.getvalue())
        previous_owner = fontfile.FileKerning(font_obj)
        self.assertEqual(previous_owner.value("T", "o"), -77)
        m = otf.master_from_font(font_obj)
        o = Options(kern_mode=MERGE)
        r = auto.run([m], options=o)
        kind_code = outcome.write_mode(o, [previous_owner])
        pair_dict, _ = outcome.pair_writes(r.kern, [g.name for g in m.glyphs],
                                      {g.name: bool(g.codes) for g in m.glyphs}, [previous_owner], kind_code)
        fontfile.apply(font_obj, r, 0, kind_code, pair_dict)
        new_records = fontfile.save_font(font_obj)
        after_master = outcome.kern_after(r.kern, previous_owner, 0, kind_code, writes=pair_dict)
        self.assertEqual(fontfile.check(m, r, new_records, after_master), [])
        exported_font = fontfile.open_font(new_records)
        self.assertNotIn("kern", exported_font)
        self.assertEqual(fontfile.FileKerning(exported_font).value("T", "o"), -77)

    def test_variable_and_garbage_are_refused(self):
        with self.assertRaises(fontfile.UnsupportedFont):
            fontfile.open_font(b"not a font at all")


class OffCurveContourTest(unittest.TestCase):
    def test_closed_offcurve_contour_does_not_start_at_origin(self):
        """A round TrueType point made of all off-curve points — without (0, 0)"""
        point = [("qCurveTo", [(100.0, 0.0), (200.0, 0.0), (200.0, 100.0), (100.0, 100.0)], None), ("closePath",)]
        r = contours_rect(split_contours(point))
        self.assertGreaterEqual(r[0], 100.0)


if __name__ == "__main__":
    unittest.main()


class WebTest(unittest.TestCase):
    """Web version bridge: the same responses the page sees"""

    def test_open_calculate_edits_files(self):
        import json
        from autokerner import web
        info = json.loads(web.open_font(collect(cff=True), "Synthetic.otf"))
        self.assertEqual(info["outlines"], "CFF")
        # measured from the outline that goes into the file (no point rounding), as in FontLab
        self.assertFalse(web._state["master"].round_shifted)
        result_obj = json.loads(web.calculate(json.dumps(Options().to_dict())))
        self.assertEqual(result_obj["check"], 0)
        self.assertEqual(result_obj["file_name"], "Synthetic-autokerner.otf")
        self.assertTrue(json.loads(web.edits("T"))["glyph"] == "T")
        self.assertTrue(any(gname.endswith(".fea") for gname in json.loads(web.report_files())))
        self.assertEqual(json.loads(web.open_font(b"nope", "x.ttf"))["error"], "not_a_font")
