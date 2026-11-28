"""Font on one master — what the calculation needs to know about it.

The calculation doesn't know where the font came from: from a file (fontTools, `otf.py`) or
from one open in FontLab (`fontlab_bridge.py`). Both fill the same thing:
glyphs in font order, codes, widths, contours (by pen calls) and references to
components.
"""

from .geometry import Contour, contours_rect, polygon_edges, polygons, round_contours, shift_contours


class Glyph:
    """Master glyph.

    `contours` — the entire drawing, composites expanded (`Contour`);
    `components` — names of glyphs the composite is built from, in order;
    empty for a simple glyph. A composite is not judged by the spacing rule: it moves
    with the base (like TrueType composites in the original program)."""
    __slots__ = ("name", "codes", "advance", "contours", "components", "_edges")

    def __init__(self, name, codes, advance, contours, components=()):
        self.name = name
        self.codes = sorted(codes)
        self.advance = int(advance)
        self.contours = contours
        self.components = list(components)
        self._edges = False

    @property
    def edges(self):
        """Edges of the drawing's polylines — shared by all measurements of the glyph"""
        if self._edges is False:
            self._edges = polygon_edges(polygons(self.contours))
        return self._edges

    @property
    def rect(self):
        return contours_rect(self.contours)


class Master:
    """Font master: glyphs in font order and shared numbers.

    `x_height` and `cap_height` — declared heights (OS/2 or master fields);
    None — not set. `weight` — the number under which the master goes in the result
    (OS/2 weight or master number), `label` — master name for the report.
    `round_shifted` — a changed glyph lands with points on integers (`with_metrics`).
    `italic_angle` — italic slant angle in degrees, as in post.italicAngle
    (negative — slant to the right); 0 — upright."""

    def __init__(self, upm, glyphs, x_height=None, cap_height=None, label="", weight=0.0,
                 round_shifted=True, italic_angle=0.0):
        self.upm = int(upm)
        self.glyphs = list(glyphs)
        self.x_height = x_height or None
        self.cap_height = cap_height or None
        self.label = label
        self.weight = weight
        self.round_shifted = round_shifted
        self.italic_angle = float(italic_angle or 0.0)
        self.index = {}
        for i, g in enumerate(self.glyphs):
            self.index.setdefault(g.name, i)
        # code → glyph number; code at two glyphs — goes to the first, as in cmap
        self.cmap = {}
        for i, g in enumerate(self.glyphs):
            for код in g.codes:
                self.cmap.setdefault(код, i)
        коды = {}
        for код, i in self.cmap.items():
            коды.setdefault(i, []).append(код)
        self.codes_by_glyph = {i: sorted(к) for i, к in коды.items()}

    @property
    def num_glyphs(self):
        return len(self.glyphs)

    def glyph(self, code):
        """Glyph number by code; None — none"""
        return self.cmap.get(code)

    def name(self, i):
        return self.glyphs[i].name

    def by_name(self, name):
        return self.index.get(name)

    def contours(self, i):
        return self.glyphs[i].contours

    def advance(self, i):
        return self.glyphs[i].advance

    def component_bases(self, i):
        """Numbers of component glyphs of a composite; empty — simple"""
        вышло = []
        for имя in self.glyphs[i].components:
            j = self.index.get(имя)
            if j is not None:
                вышло.append(j)
        return вышло

    def with_metrics(self, changes, round_points=None):
        """Master rewritten with new sidebearings: `changes` — name →
        (drawing shift, width). The drawing moves by the shift as a whole — that's how
        the original program's writing rewrites it, and that's how kerning measures it.

        `round_points` — points of a changed glyph land on integers, as in
        the original program: it redraws a CFF glyph with a fontTools pen with
        `roundTolerance=0.5` (shift or new width), and the kerning measure
        sees the already rounded drawing. Without this, pairs with changed glyphs
        differed from the reference by one unit (measured 22.10.2026). TrueType
        points are already integers, and a composite moves by references — no rounding.
        None — as set for the master"""
        if not changes:
            return self
        if round_points is None:
            round_points = self.round_shifted
        знаки = []
        for g in self.glyphs:
            правка = changes.get(g.name)
            if правка is None:
                знаки.append(g)
                continue
            dx, ширина = правка
            if round_points and (dx != 0 or ширина != g.advance):
                контуры = round_contours(g.contours, dx)
            else:
                контуры = shift_contours(g.contours, dx)
            знаки.append(Glyph(g.name, g.codes, ширина, контуры, g.components))
        return Master(self.upm, знаки, self.x_height, self.cap_height, self.label, self.weight,
                      self.round_shifted, self.italic_angle)


__all__ = ["Contour", "Glyph", "Master"]
