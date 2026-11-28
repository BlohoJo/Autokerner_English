"""Check against the original program's calculations — on fonts not in the repository.

Fonts are in `test-fonts/`, references in `reference/root-NAME/` (both folders
outside git). If missing, the test is skipped. A variable font
is measured by weight slices the original program left next to the reference.
Fonts over 600 glyphs take minutes — only with
`AUTOKERNER_REFERENCE=all`.
"""

import glob
import os
import sys
import unittest

TEST_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, TEST_ROOT)

from tools.compare_reference import compare  # noqa: E402


def find_references():
    res = []
    for reference_glyph in sorted(glob.glob(os.path.join(TEST_ROOT, "reference", "root-*", "Finishing", "*", "*.json"))):
        gname = os.path.basename(reference_glyph.split(os.sep + "Finishing" + os.sep)[0])[len("root-"):]
        slices_dir = os.path.join(os.path.dirname(reference_glyph), "срезы")
        if os.path.isdir(slices_dir):
            res.append((gname, slices_dir, reference_glyph))
            continue
        for extension in (".otf", ".ttf"):
            font_obj = os.path.join(TEST_ROOT, "test-fonts", gname + extension)
            if os.path.exists(font_obj):
                res.append((gname, font_obj, reference_glyph))
    return res


class ReferenceTest(unittest.TestCase):
    def test_matches_reference(self):
        found_fonts = find_references()
        if not found_fonts:
            self.skipTest("no reference calculations (reference/) — check is local only")
        all_fonts = os.environ.get("AUTOKERNER_REFERENCE") == "all"
        for gname, font_obj, reference_glyph in found_fonts:
            if not all_fonts and not os.path.isdir(font_obj):
                from fontTools.ttLib import TTFont
                if TTFont(font_obj)["maxp"].numGlyphs > 600:
                    continue
            with self.subTest(font_obj=gname):
                self.assertEqual(compare(font_obj, reference_glyph, verbose=False), 0)


if __name__ == "__main__":
    unittest.main()
