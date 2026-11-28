"""Master from a ready OTF/TTF file — via fontTools (checking outside FontLab).

A static file — one master. Contours — with the same pen calls the source
program sees: it reads the file with its own parsing that mirrors fontTools.
"""

from fontTools.pens.recordingPen import DecomposingRecordingPen
from fontTools.ttLib import TTFont

from .geometry import split_contours
from .model import Glyph, Master


def _pen_commands(record_obj):
    res = []
    for kind_code, pts in record_obj:
        if kind_code in ("moveTo", "lineTo"):
            res.append((kind_code, tuple(map(float, pts[0]))))
        elif kind_code == "curveTo":
            # a long curveTo run fontTools draws three points at a time
            for i in range(0, len(pts), 3):
                res.append((kind_code,) + tuple(tuple(map(float, p)) for p in pts[i:i + 3]))
        elif kind_code == "qCurveTo":
            off_curve = [tuple(map(float, p)) for p in pts[:-1]]
            curve_end = pts[-1]
            res.append((kind_code, off_curve, tuple(map(float, curve_end)) if curve_end is not None else None))
        elif kind_code in ("closePath", "endPath"):
            res.append((kind_code,))
    return res


def load_master(path, weight=None):
    """Master from a file. `weight` — the master's number in the result; by default the
    OS/2 weight (usWeightClass), as in the source program"""
    return master_from_font(TTFont(path), str(path), weight)


def master_from_font(font_obj, label="", weight=None):
    """Master from an open `TTFont` (the web version reads the file from memory)"""
    order_fn = font_obj.getGlyphOrder()
    pair_set = font_obj.getGlyphSet()
    cmap = font_obj.getBestCmap() or {}
    codepoints = {}
    for codepoint, gname in cmap.items():
        codepoints.setdefault(gname, []).append(codepoint)
    advance_widths = font_obj["hmtx"].metrics
    composites = {}
    if "glyf" in font_obj:
        glyf = font_obj["glyf"]
        for gname in order_fn:
            g = glyf[gname]
            if g.isComposite():
                composites[gname] = [elem.glyphName for elem in g.components]
    glyph_list = []
    for gname in order_fn:
        pen = DecomposingRecordingPen(pair_set)
        pair_set[gname].draw(pen)
        shifted_contours = split_contours(_pen_commands(pen.value))
        glyph_list.append(Glyph(gname, codepoints.get(gname, []), advance_widths[gname][0], shifted_contours, composites.get(gname, [])))
    os2 = font_obj["OS/2"] if "OS/2" in font_obj else None
    xh = small_caps = None
    if os2 is not None and os2.version >= 2:
        xh = getattr(os2, "sxHeight", 0) or None
        small_caps = getattr(os2, "sCapHeight", 0) or None
    if weight is None:
        weight = float(os2.usWeightClass) if os2 is not None else 400.0
    slant_angle = float(getattr(font_obj["post"], "italicAngle", 0.0) or 0.0) if "post" in font_obj else 0.0
    return Master(font_obj["head"].unitsPerEm, glyph_list, xh, small_caps, label=label, weight=weight,
                  round_shifted="glyf" not in font_obj, italic_angle=slant_angle)
