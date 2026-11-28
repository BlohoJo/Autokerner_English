"""Check a font exported from FontLab after writing against the calculation.

    python3 tools/verify_export.py source.otf export.otf

The calculation is repeated from the source (fontTools, points without rounding — as
the FontLab bridge measures), the export is read as a compiled file: kerning of each
glyph pair by OpenType rules (`gpos_kerning.py`), width and outline shift
of each glyph. Glyphs are matched by Unicode code: FontLab export gives them
“production” names (Iocyrillic → uni0401).
Only for one master.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from fontTools.ttLib import TTFont  # noqa: E402

from autokerner import auto, otf  # noqa: E402
from autokerner.geometry import contours_rect  # noqa: E402
from tools.gpos_kerning import GposKerning  # noqa: E402


def verify(source_path, export_path):
    source_master = otf.load_master(source_path)
    source_master.round_shifted = False
    result_obj = auto.run([source_master])
    ttf_file = TTFont(export_path)
    kern_options = GposKerning(ttf_file)
    exported_master = otf.load_master(export_path)
    cmap = ttf_file.getBestCmap()
    gname = {}
    for g in source_master.glyphs:
        if g.codes and g.codes[0] in cmap:
            gname[g.name] = cmap[g.codes[0]]
        elif exported_master.by_name(g.name) is not None:
            gname[g.name] = g.name
    name_set = [g.name for g in source_master.glyphs if g.name in gname]
    pair_dict = []
    for lhs in name_set:
        for rhs in name_set:
            expected_val = result_obj.kern.value(lhs, rhs, 0)
            has_any = kern_options.value(gname[lhs], gname[rhs])
            if expected_val != has_any:
                pair_dict.append((lhs, rhs, expected_val, has_any))
    side_values = []
    for g in source_master.glyphs:
        if g.name not in gname:
            continue
        h = exported_master.glyphs[exported_master.by_name(gname[g.name])]
        dx, adv_width = result_obj.spacing.get(g.name, {}).get(0, (0, g.advance))
        if 0x20 in g.codes and 0 in result_obj.space:
            adv_width = result_obj.space[0]
        r0, r1 = contours_rect(g.contours), contours_rect(h.contours)
        if h.advance != adv_width:
            side_values.append((g.name, "width", h.advance, adv_width))
        if r0 and r1 and abs(r1[0] - (r0[0] + dx)) > 0.51:
            side_values.append((g.name, "shift", round(r1[0] - r0[0], 2), dx))
    print("glyph pairs checked %d, differs %d %s" % (len(name_set) ** 2, len(pair_dict), pair_dict[:6]))
    print("glyphs checked %d of %d, sidebearings differ %d %s" % (
        len(name_set), len(source_master.glyphs), len(side_values), side_values[:6]))
    unmatched_glyphs = [g.name for g in source_master.glyphs if g.name not in gname]
    if unmatched_glyphs:
        print("not matched:", unmatched_glyphs[:20])
    return len(pair_dict) + len(side_values)


if __name__ == "__main__":
    sys.exit(1 if verify(sys.argv[1], sys.argv[2]) else 0)
