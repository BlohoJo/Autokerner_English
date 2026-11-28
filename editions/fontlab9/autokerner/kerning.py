"""Kerning: pair measure, matrix of all pairs, classes and writing.

Port of the kerning rule from the original program (Swift).

A pair's pocket — how much wider the nearest gap between ink (with overhang
shadows) is than the bounding box. The law closes a share of the pocket,
different for each kind of pair (letters, low glyphs, top, middle). The
clearance guard keeps ink from coming closer than 25/1000 em. Classes are
built from the pair values themselves — shared by all masters, values per master.

Glyph edges are stored in single precision, as in the original program (`Float`):
the measure compares them the same way, and the numbers come out the same to the unit.
"""

import math
from array import array
from operator import and_, itemgetter, sub
from struct import Struct

from .geometry import INF, INT16_MAX, clamp16, contours_rect, deskewed, f32, ink_profile, irnd, median, slant_of
from .spacing import (DECLARED_HEIGHT_TOLERANCE, _AT_X_HEIGHT, SpacingRule, _median_top, base_body, heights,
                      is_digit_name, is_number_code, stem_sides)
from .unicode_props import base_code, is_letter, is_lowercase, is_nontext

LETTER, LOW, HIGH, MIDDLE = 0, 1, 2, 3
KINDS = (LETTER, LOW, HIGH, MIDDLE)


class LawPart:
    __slots__ = ("share", "dead_zone", "slope")

    def __init__(self, share, dead_zone, slope):
        self.share = share
        self.dead_zone = dead_zone
        self.slope = slope


# Figures with separators inside numbers: as in the rule, no collisions, no kerning
FIGURES_RULE, FIGURES_SAFE, FIGURES_OFF = "rule", "safe", "off"
# Typical pocket of the font: the largest of the reference pairs (as in the rule) or the median
NEUTRAL_MAX, NEUTRAL_MEDIAN = "max", "median"


class KernLaw:
    """Kerning law: pocket share, dead zone and
    shadow slant by pair kinds; clearance, touch threshold and write threshold — in
    1/1000 em"""

    def __init__(self, threshold=10, strength=1.0, clearance=25, figures=FIGURES_RULE,
                 neutral=NEUTRAL_MAX, marks_apart=False, skip_nontext=False, lower_overhang=False,
                 robust_heights=False, guard_body=False, slant=False, figure_pairs=False,
                 enclosure=False, below_cut=False):
        self.letters = LawPart(0.45, 40, 3)
        self.low = LawPart(0.40, 0, 1)
        self.high = LawPart(0.48, 0, 1)
        self.middle = LawPart(0.32, 20, 1)
        if strength != 1.0:
            # kerning strength: what share of the pocket to close — for all kinds at once
            for law_part in (self.letters, self.low, self.high, self.middle):
                law_part.share *= strength
        self.clearance = clearance
        self.touching = 5
        self.threshold = threshold
        # figures with comma, period and colon (`number_separators`)
        self.figures = figures
        # typical pocket of the font — the largest of pairs HO, no… or their median
        # (`make_context`)
        self.neutral = neutral
        # punctuation at different heights does not tuck under each other
        # (`marks_apart`)
        self.marks_apart = marks_apart
        # marks, standalone accents and `_` are not kerned (`nontext_glyphs`)
        self.skip_nontext = skip_nontext
        # lowercase tail over lowercase forms no pocket (`overhang_cut`)
        self.lower_overhang = lower_overhang
        # x-height checked against the median of letter tops (`x_height_of`)
        self.robust_heights = robust_heights
        # the guard pushes letters apart only for collision in the body row (`body_raw`)
        self.guard_body = guard_body
        # italic is measured along the slant (`slant_for`)
        self.slant = slant
        # figure + figure pairs are kerned if figures have different widths (`_pairs`)
        self.figure_pairs = figure_pairs
        # a glyph is not squeezed by a neighbor's ink from above and below (`stop_enclosure`)
        self.enclosure = enclosure
        # descenders below the neighbor's bottom form no pocket (`below_cut`)
        self.below_cut = below_cut

    def part(self, kind):
        return (self.letters, self.low, self.high, self.middle)[kind]

    @property
    def slopes(self):
        return sorted({self.letters.slope, self.low.slope, self.high.slope, self.middle.slope})


class KernRule:
    """Write rule: pair threshold and class precision —
    1/1000 em, glyph pair limit (0 or None — no limit: all pairs
    that differ from the class are written, and precision is not coarsened)"""

    def __init__(self, threshold=8, visible=10, exception_limit=12000):
        self.threshold = threshold
        self.visible = visible
        self.exception_limit = exception_limit

    @property
    def limit(self):
        return self.exception_limit if self.exception_limit else 1 << 62

    def steps(self):
        """Write precision steps: from the given, then coarser"""
        precision_levels = [val for val in PRECISION_STEPS if val[0] >= self.visible]
        if self.visible < PRECISION_STEPS[0][0]:
            precision_levels = [(self.visible, PRECISION_STEPS[0][1])] + precision_levels
        return precision_levels or [PRECISION_STEPS[-1]]


# Write steps: precision in 1/1000 and the share of glyphs by which a glyph
# is allowed to differ from the class
PRECISION_STEPS = [(10, 10), (10, 30), (20, 30), (20, 100), (30, 30), (30, 100), (45, 100)]

CLASS_LIMIT = 200


class Grid:
    """Height grid: from −0.6 to 1.5 em, step — 1/200"""
    __slots__ = ("low", "high", "step")

    def __init__(self, upm):
        u = float(upm)
        self.low = -0.6 * u
        self.high = 1.5 * u
        self.step = u / 200


def x_height_of(master, robust=False):
    """X-height for kerning: declared, otherwise top of `x`, otherwise
    half the em; `robust` — also checked against the median of letter tops
    (window correction, `spacing.by_letters`)"""
    xh = _declared_x_height(master)
    if robust:
        measured_height = _median_top(master, _AT_X_HEIGHT)
        if measured_height is not None and abs(xh - measured_height) > float(master.upm) * DECLARED_HEIGHT_TOLERANCE:
            xh = measured_height
    return xh


def _declared_x_height(master):
    if master.x_height and master.x_height > 0:
        return float(master.x_height)
    i = master.glyph(0x78)
    if i is not None:
        top_coords = [c.top for c in master.contours(i)]
        if top_coords and max(top_coords) > 0:
            return max(top_coords)
    return float(master.upm) / 2


def _f32_list(values):
    return array("f", values).tolist()


def _shadow(edge, slant_angle, line_step, is_left):
    res = list(edge)
    d = slant_angle * line_step
    n = len(res)
    if n <= 1:
        return res
    if is_left:
        for i in range(1, n):
            v = res[i - 1] + d
            if v < res[i]:
                res[i] = v
        for i in range(n - 2, -1, -1):
            v = res[i + 1] + d
            if v < res[i]:
                res[i] = v
    else:
        for i in range(1, n):
            v = res[i - 1] - d
            if v > res[i]:
                res[i] = v
        for i in range(n - 2, -1, -1):
            v = res[i + 1] - d
            if v > res[i]:
                res[i] = v
    return res


class KernShape:
    """Glyph as seen by kerning: ink edges at each grid height and overhang
    shadows for each law slant"""
    __slots__ = ("advance", "kind", "left", "right", "L", "R", "SL", "SR", "rows",
                 "ink_low", "ink_high", "step", "lower", "cuts", "body_lo", "body_hi")


def make_shape(edges, advance, grid, xh, law, slant_angle=0.0):
    """Glyph shape; no ink or zero width — None. `slant` — italic
    shift per unit height: edges are deskewed by it (`deskewed`)"""
    if not advance > 0:
        return None
    prof = deskewed(ink_profile(edges, grid.low, grid.high, grid.step), slant_angle)
    if prof is None:
        return None
    left_xs = [x if x is not None else INF for x in prof.left]
    right_xs = [x if x is not None else -INF for x in prof.right]
    first_row = next((i for i, x in enumerate(left_xs) if x != INF), None)
    if first_row is None:
        return None
    last_index = max(i for i, x in enumerate(left_xs) if x != INF)
    bottom_layout = grid.low + (first_row + 0.5) * grid.step
    top_y = grid.low + (last_index + 0.5) * grid.step
    if top_y <= 0.45 * xh:
        kind_code = LOW
    elif bottom_layout >= 0.5 * xh and top_y >= 0.9 * xh:
        kind_code = HIGH
    elif bottom_layout >= 0.03 * xh and top_y <= 1.15 * xh:
        kind_code = MIDDLE
    else:
        kind_code = LETTER
    s = KernShape()
    s.advance = float(advance)
    s.kind = kind_code
    s.left = min(left_xs)
    s.right = max(right_xs)
    s.L = _f32_list(left_xs)
    s.R = _f32_list(right_xs)
    s.SL = []
    s.SR = []
    for slant_angle in law.slopes:
        s.SL.append(_f32_list(_shadow(left_xs, slant_angle, grid.step, True)))
        s.SR.append(_f32_list(_shadow(right_xs, slant_angle, grid.step, False)))
    s.rows = len(left_xs)
    s.ink_low = first_row
    s.ink_high = last_index
    s.step = grid.step
    s.lower = False
    s.cuts = None
    s.body_lo = s.body_hi = None
    return s


def empty_shape(like):
    """Glyph with no ink on the same grid: pairs with it — zero"""
    s = KernShape()
    s.advance = like.advance
    s.kind = LETTER
    s.left = 0.0
    s.right = 0.0
    s.rows = like.rows
    s.L = [INF] * like.rows
    s.R = [-INF] * like.rows
    s.SL = [[INF] * like.rows for _ in like.SL]
    s.SR = [[-INF] * like.rows for _ in like.SR]
    s.ink_low = 0
    s.ink_high = like.rows - 1
    s.step = like.step
    s.lower = False
    s.cuts = None
    s.body_lo = s.body_hi = None
    return s


# Margin above the top of the right lowercase, above which the left glyph's ink forms
# form: 5% of the em on a 1/200 grid
OVERHANG_ROWS = 10


def overhang_cut(lhs, rhs, law):
    """Left glyph for the pocket rule (window correction, outside the original rule;
    issue #3 on GitHub). In a pair of two lowercase glyphs, ink of the left above the top
    of the right (with a margin of 5% em) does not form a pocket: the tail of f over o, e, a
    the eye sees separately from the gap between letters, but the rule closed the pocket
    under it, as under the crossbar of T, and fo, fe, fa converged. In 8 out of 10
    well-kerned fonts these pairs are zero, the rule had −9…−84 per thousand
    (measured 23.10.2026). Capital over lowercase (To, Го, Fo) — as before.
    The clearance guard measures by actual edges: above the top of the right it already does not
    look"""
    if not (lhs.lower and rhs.lower and getattr(law, "lower_overhang", False)):
        return lhs
    row_limit = rhs.ink_high + OVERHANG_ROWS
    if lhs.ink_high <= row_limit:
        return lhs
    if lhs.cuts is None:
        lhs.cuts = {}
    s = lhs.cuts.get(row_limit)
    if s is None:
        s = lhs.cuts[row_limit] = _cut(lhs, row_limit, law.slopes)
    return s


def _cut(lhs, row_limit, slants):
    right_xs = [x if i <= row_limit else -INF for i, x in enumerate(lhs.R)]
    if max(right_xs) == -INF:
        return lhs
    s = KernShape()
    s.advance = lhs.advance
    s.kind = lhs.kind
    s.left = lhs.left
    s.right = max(right_xs)
    s.L = lhs.L
    s.R = right_xs
    s.SL = lhs.SL
    s.SR = [_f32_list(_shadow(right_xs, slant_angle, lhs.step, False)) for slant_angle in slants]
    s.rows = lhs.rows
    s.ink_low = lhs.ink_low
    s.ink_high = row_limit
    s.step = lhs.step
    s.lower = True
    s.cuts = None
    s.body_lo, s.body_hi = lhs.body_lo, lhs.body_hi
    return s


def overhang_cut_right(lhs, rhs, law):
    """The right glyph for the pocket rule is the same mirrored: in a pair of two
    lowercase glyphs, the ink of the right one above the top of the left one (with a margin of 5% em) does not
    form a pocket. The tail of «д» in a handwritten font goes left high above
    «у», and the rule closed the pocket under it: «уд» converged to −115 per thousand,
    «д» overlapped «у» (font in the spirit of Konashevich, 23.10.2026)"""
    if not (lhs.lower and rhs.lower and getattr(law, "lower_overhang", False)):
        return rhs
    row_limit = lhs.ink_high + OVERHANG_ROWS
    if rhs.ink_high <= row_limit:
        return rhs
    if rhs.cuts is None:
        rhs.cuts = {}
    pair_key = ("слева", row_limit)
    s = rhs.cuts.get(pair_key)
    if s is None:
        s = rhs.cuts[pair_key] = _cut_left(rhs, row_limit, law.slopes)
    return s


def _cut_left(rhs, row_limit, slants):
    left_xs = [x if i <= row_limit else INF for i, x in enumerate(rhs.L)]
    if min(left_xs) == INF:
        return rhs
    s = KernShape()
    s.advance = rhs.advance
    s.kind = rhs.kind
    s.left = min(left_xs)
    s.right = rhs.right
    s.L = left_xs
    s.R = rhs.R
    s.SL = [_f32_list(_shadow(left_xs, slant_angle, rhs.step, True)) for slant_angle in slants]
    s.SR = rhs.SR
    s.rows = rhs.rows
    s.ink_low = rhs.ink_low
    s.ink_high = row_limit
    s.step = rhs.step
    s.lower = True
    s.cuts = None
    s.body_lo, s.body_hi = rhs.body_lo, rhs.body_hi
    return s


def _cut_below(shp, row_limit, right_xs, slants):
    """Shape without rows below `limit` — for the left glyph the right edge
    is cut (`right`), for the right glyph — the left"""
    if right_xs:
        edge = [x if i >= row_limit else -INF for i, x in enumerate(shp.R)]
        if max(edge) == -INF:
            return shp
    else:
        edge = [x if i >= row_limit else INF for i, x in enumerate(shp.L)]
        if min(edge) == INF:
            return shp
    s = KernShape()
    s.advance = shp.advance
    s.kind = shp.kind
    if right_xs:
        s.left, s.L, s.SL = shp.left, shp.L, shp.SL
        s.right = max(edge)
        s.R = edge
        s.SR = [_f32_list(_shadow(edge, slant_angle, shp.step, False)) for slant_angle in slants]
    else:
        s.right, s.R, s.SR = shp.right, shp.R, shp.SR
        s.left = min(edge)
        s.L = edge
        s.SL = [_f32_list(_shadow(edge, slant_angle, shp.step, True)) for slant_angle in slants]
    s.rows = shp.rows
    s.ink_low = max(shp.ink_low, row_limit)
    s.ink_high = shp.ink_high
    s.step = shp.step
    s.lower = shp.lower
    s.cuts = None
    s.body_lo, s.body_hi = shp.body_lo, shp.body_hi
    return s


def below_cut(lhs, rhs, law):
    """Forms for the pocket law without hooks under neighbor (window correction, outside
    the original rule): for two letters, the descender of one that went below the bottom
    of the other (with a margin of 5% em) and toward it beyond its own letter's body by
    5% em does not form a pocket. The hook of j goes under the neighbor, and the pair's
    bounding box was calculated by it: in nj, Pj, oj the pocket came out wider than it is, and
    the law tightened the pair by 20–76 per thousand, although for designers these pairs are
    zero, the left sidebearing of j is already negative (Typedesigner on TypeDrawers,
    24.10.2026; on nine references the deviation of pairs with j from the designer 24.8 → 4.6).
    The tails of g and y go left no farther than 4%—their pairs as before: designers
    kern Tg like To, by the upper part. Clearance guard—by actual edges"""
    if not getattr(law, "below_cut", False) or lhs.body_hi is None or rhs.body_hi is None:
        return lhs, rhs
    overhang = OVERHANG_ROWS * lhs.step
    if rhs.ink_low + OVERHANG_ROWS < lhs.ink_low:
        row_limit = lhs.ink_low - OVERHANG_ROWS
        body_commands = min(rhs.L[row_limit:])
        below_body = min(rhs.L[:row_limit])
        if body_commands != INF and below_body != INF and body_commands - below_body >= overhang:
            if rhs.cuts is None:
                rhs.cuts = {}
            pair_key = ("снизу", row_limit)
            if pair_key not in rhs.cuts:
                rhs.cuts[pair_key] = _cut_below(rhs, row_limit, False, law.slopes)
            rhs = rhs.cuts[pair_key]
    elif lhs.ink_low + OVERHANG_ROWS < rhs.ink_low:
        row_limit = rhs.ink_low - OVERHANG_ROWS
        body_commands = max(lhs.R[row_limit:])
        below_body = max(lhs.R[:row_limit])
        if body_commands != -INF and below_body != -INF and below_body - body_commands >= overhang:
            if lhs.cuts is None:
                lhs.cuts = {}
            pair_key = ("снизу", row_limit)
            if pair_key not in lhs.cuts:
                lhs.cuts[pair_key] = _cut_below(lhs, row_limit, True, law.slopes)
            lhs = lhs.cuts[pair_key]
    return lhs, rhs


def needs_below_cut(lhs, rhs, law):
    return bool(getattr(law, "below_cut", False)) and lhs.body_hi is not None and rhs.body_hi is not None \
        and abs(lhs.ink_low - rhs.ink_low) > OVERHANG_ROWS


def cut_pair(lhs, rhs, law):
    """Both shapes for the pocket law with all overhang cuts"""
    lhs, rhs = below_cut(lhs, rhs, law)
    return overhang_cut(lhs, rhs, law), overhang_cut_right(lhs, rhs, law)


def closest(right_edge_coords, left_edge_coords, y_min, upto):
    """Nearest gap between the right edge of the left glyph and the left edge
    of the right glyph across rows from…to — in single precision, as in the original program"""
    if y_min > upto:
        return INF
    return f32(min(map(sub, left_edge_coords[y_min:upto + 1], right_edge_coords[y_min:upto + 1])))


def pair_kind(lhs, rhs):
    """Pair kind: small glyph takes precedence over letter, low and top — over middle"""
    for kind_code in (LOW, HIGH, MIDDLE):
        if lhs == kind_code or rhs == kind_code:
            return kind_code
    return LETTER


def usual_gap(shape):
    if shape is None:
        return None
    g = shape.advance + closest(shape.R, shape.L, shape.ink_low, shape.ink_high)
    return g if g != INF else None


def pocket(lhs, rhs, law):
    law_part = law.part(pair_kind(lhs.kind, rhs.kind))
    seq_no = law.slopes.index(law_part.slope)
    with_shadow = lhs.advance + closest(lhs.SR[seq_no], rhs.SL[seq_no],
                                 min(lhs.ink_low, rhs.ink_low), max(lhs.ink_high, rhs.ink_high))
    return max(0, with_shadow - (lhs.advance - lhs.right + rhs.left))


def raw_gap(lhs, rhs):
    raw_gap_val = lhs.advance + closest(lhs.R, rhs.L, max(lhs.ink_low, rhs.ink_low), min(lhs.ink_high, rhs.ink_high))
    return raw_gap_val if raw_gap_val != INF else None


def floor_of(kind_code, neutral_pocket):
    return neutral_pocket if kind_code == LETTER or kind_code == MIDDLE else 0


def law_value(lhs, rhs, law_part, seq_no, floor_value, upm):
    """Pocket law without the guard: how much of the pocket to close, in font
    units; no common heights — None"""
    unit_scale = float(upm) / 1000
    width_span = lhs.advance - lhs.right + rhs.left
    with_shadow = lhs.advance + closest(lhs.SR[seq_no], rhs.SL[seq_no],
                                 min(lhs.ink_low, rhs.ink_low), max(lhs.ink_high, rhs.ink_high))
    if with_shadow == INF:
        return None
    pocket_size = max(0, with_shadow - width_span) / unit_scale
    excess = max(0, pocket_size - law_part.dead_zone)
    if floor_value > law_part.dead_zone:
        knee_threshold = floor_value + 60
        if pocket_size <= floor_value:
            excess = 0
        elif pocket_size < knee_threshold:
            excess *= (pocket_size - floor_value) / (knee_threshold - floor_value)
    return -law_part.share * excess * unit_scale


# Row body for the guard: from the baseline to the x-height (cap height for
# capitals) with a margin of 5% em up and down
BODY_MARGIN = 0.05


def body_raw(lhs, rhs, y_min, upto):
    """Counter clearance in the body of the line (window correction, outside the original rule):
    the guard separates two letters only if they approach between the baseline
    and x-height or cap height. Ascenders and swashes above
    and below the line overlap each other, and designers do not separate them: in
    well-kerned fonts pairs fb, fl, Qg, Qj are zero, but the rule gave
    +40…+130; in script fonts «бд», «вд» deliberately approach (measured
    23.10.2026). A non-letter glyph has no body — counter for all lines (None)"""
    if lhs.body_hi is None or rhs.body_hi is None:
        return None
    lo = max(y_min, min(lhs.body_lo, rhs.body_lo))
    hi = min(upto, max(lhs.body_hi, rhs.body_hi))
    if lo > hi:
        return INF
    m = min(map(sub, rhs.L[lo:hi + 1], lhs.R[lo:hi + 1]))
    return lhs.advance + f32(m) if m != INF else INF


def kernel(lhs, rhs, law_part, seq_no, floor_value, law, upm, usual_clearance, kern_law_obj=None):
    """Measure core: (value, margin to clearance). `law` — pocket law, already
    calculated for the base body"""
    unit_scale = float(upm) / 1000
    k = kern_law_obj if kern_law_obj is not None else law_value(*cut_pair(lhs, rhs, law), law_part, seq_no, floor_value, upm)
    if k is None:
        return (0, INT16_MAX)
    y_min, upto = max(lhs.ink_low, rhs.ink_low), min(lhs.ink_high, rhs.ink_high)
    raw_gap_val = lhs.advance + closest(lhs.R, rhs.L, y_min, upto)
    body_commands = body_raw(lhs, rhs, y_min, upto) if getattr(law, "guard_body", False) else None
    body_commands = raw_gap_val if body_commands is None else body_commands
    reserve_value = INT16_MAX
    clearance_val = law.clearance * unit_scale
    if raw_gap_val != INF:
        if usual_clearance is not None:
            clearance_val = max(0, min(clearance_val, usual_clearance / 2))
        if k < 0:
            k = max(k, min(0, clearance_val - raw_gap_val))
        should_push = (usual_clearance if usual_clearance is not None else INF) > law.touching * unit_scale
        if should_push and body_commands < clearance_val:
            k = max(k, clearance_val - body_commands)
        if should_push:
            remainder = raw_gap_val + k - clearance_val
            reserve_value = clamp16(int(max(0, remainder) // 1))
    kern_value = 0 if abs(k) < law.threshold * unit_scale else irnd(k)
    if reserve_value != INT16_MAX and raw_gap_val != INF:
        reserve_value = clamp16(int(max(0, raw_gap_val + float(kern_value) - clearance_val) // 1))
    return (kern_value, reserve_value)


def clearance_of(law, upm, usual_clearance):
    kern_law_obj = law.clearance * float(upm) / 1000
    if usual_clearance is None:
        return kern_law_obj
    return max(0, min(kern_law_obj, usual_clearance / 2))


class KernContext:
    __slots__ = ("usual_gap", "neutral_pocket")

    def __init__(self, usual_gap_=None, neutral_pocket=0.0):
        self.usual_gap = usual_gap_
        self.neutral_pocket = neutral_pocket


def make_context(master, grid, xh, law, shape_of):
    def glyph_shape_fn(codepoint):
        i = master.glyph(codepoint)
        return shape_of(i) if i is not None else None

    usual_clearance = None
    for codepoint in (0x6E, 0x43D, 0x48):
        g = usual_gap(glyph_shape_fn(codepoint))
        if g is not None:
            usual_clearance = g
            break
    unit_scale = float(master.upm) / 1000
    pockets = []
    for lhs, rhs in ((0x48, 0x4F), (0x4F, 0x48), (0x6E, 0x6F), (0x6F, 0x6E),
                 (0x41D, 0x41E), (0x41E, 0x41D), (0x43D, 0x43E), (0x43E, 0x43D)):
        a = glyph_shape_fn(lhs)
        b = glyph_shape_fn(rhs)
        if a is None or b is None:
            continue
        pockets.append(pocket(a, b, law) / unit_scale)
    # Pairs quieter than the usual pocket are not kerned. The largest of the samples — as in the
    # rule; the median — a window correction: in uneven display shapes, one
    # sharp O raised the threshold for all pairs (measured: 61.6 with a median of 25),
    # and AT, LT were left without kerning. The median is closer to manual kerning
    # in three fonts with uneven or serif shapes; in even ones — the same
    if not pockets:
        neutral_value = 0.0
    elif getattr(law, "neutral", NEUTRAL_MAX) == NEUTRAL_MEDIAN:
        neutral_value = max(0.0, median(pockets))
    else:
        neutral_value = max(0.0, max(pockets))
    return KernContext(usual_clearance, neutral_value + 5 if neutral_value > 0 else 0)


class KernMatrix:
    """Kerning of all pairs of a master: row — left glyph of the pair"""

    def __init__(self, names, coded, digits, values, slack=None, clearance=0.0, collisions=None):
        self.names = names
        self.coded = coded
        self.digits = digits
        self.values = values
        self.slack = slack or []
        self.clearance = clearance
        # figures that come together through comma, period, colon:
        # [(figure, sign, figure, how much closer than clearance)] from the worst
        self.collisions = collisions or []

    @property
    def n(self):
        return len(self.names)


MAXCODE = 1 << 62


def _candidates(master, names):
    codepoints = master.codes_by_glyph
    candidate_list = []
    if names is not None:
        for gname in names:
            i = master.by_name(gname)
            i = -1 if i is None else i
            codepoint = min(codepoints[i]) if i >= 0 and i in codepoints else MAXCODE
            candidate_list.append((i, codepoint, gname))
    else:
        for i in range(master.num_glyphs):
            gname = master.name(i)
            if gname == ".notdef":
                continue
            candidate_list.append((i, min(codepoints[i]) if i in codepoints else MAXCODE, gname))
        candidate_list.sort(key=lambda elem: (elem[1], elem[2]))
    return candidate_list


def _code_in_name(chunk):
    """Code from a name like «uni0306» or «u1F600», otherwise None"""
    for prefix_str, lengths in (("uni", (4,)), ("u", (4, 5, 6))):
        filename_suffix = chunk[len(prefix_str):]
        if chunk.startswith(prefix_str) and len(filename_suffix) in lengths:
            try:
                return int(filename_suffix, 16)
            except ValueError:
                return None
    return None


def nontext_glyphs(master):
    """Glyphs that don't stand next to letters in text (`is_nontext`): by
    codes, and for glyphs without a code — by the base name («acutecomb.case»,
    «uni0306.cap»). Their pairs with letters don't occur, and kerning them bloats
    the file and clogs the top of the edits list"""
    codepoints = master.codes_by_glyph
    off_curve = set()
    for i, own_pairs in codepoints.items():
        if own_pairs and all(is_nontext(elem) for elem in own_pairs):
            off_curve.add(master.name(i))
    for i in range(master.num_glyphs):
        if i in codepoints:
            continue
        gname = master.name(i)
        chunks = [elem for elem in gname.split(".")[0].split("_") if elem]
        if chunks and all(elem in off_curve or is_nontext(_code_in_name(elem) or -1) for elem in chunks):
            off_curve.add(gname)
    return off_curve


def slant_for(master, law):
    """Shift per unit of height for italic (window correction, outside the original
    rule): pocket and shadows are measured along the slant. Horizontal measure
    inflated italic pockets in one direction: in ten well-kerned
    italics AV, AW, AY came out 60–90 thousandths tighter than the designer's,
    and VA, WA, YA — almost like his (measured 23.10.2026). The counter in the line
    doesn't change from straightening; in an upright font — zero"""
    return slant_of(getattr(master, "italic_angle", 0.0)) if getattr(law, "slant", False) else 0.0


def matrix_names(master, law):
    """Glyphs that can be kerned: with ink and width, by code, then
    by name; with `law.skip_nontext` — without marks, separate accents and «_»"""
    grid = Grid(master.upm)
    xh = x_height_of(master, getattr(law, "robust_heights", False))
    off_curve = nontext_glyphs(master) if getattr(law, "skip_nontext", False) else ()
    res = []
    for i, _, gname in _candidates(master, None):
        if gname in off_curve:
            continue
        g = master.glyphs[i]
        if make_shape(g.edges, g.advance, grid, xh, law, slant_for(master, law)) is not None:
            res.append(gname)
    return res


def _row(grid, y):
    return int((y - grid.low) / grid.step)


def _letter_case(master, codepoint, gname):
    """Letter case: “lower”, “upper” or None (not a letter or a letter with
    accents: designers space out its accent collision — ďb, fì, ąj) —
    by code, for a glyph without a code — by the base name"""
    if codepoint == MAXCODE:
        codepoints = master.codes_by_glyph
        chunks = [elem for elem in gname.split(".")[0].split("_") if elem]
        if not chunks:
            return None
        i = master.by_name(chunks[0])
        codepoint = min(codepoints[i]) if i is not None and i in codepoints else _code_in_name(chunks[0])
        if codepoint is None:
            return None
    if not is_letter(codepoint):
        return None
    base_item = base_code(codepoint)
    if base_item is not None and base_item != codepoint:
        return None
    return "lower" if is_lowercase(codepoint) else "upper"


def _lower_letter(master, codepoint, gname):
    """Lowercase letter: by code, for a glyph without a code — by the base name
    («f.ss01», «f_f»)"""
    if codepoint != MAXCODE:
        return is_letter(codepoint) and is_lowercase(codepoint)
    codepoints = master.codes_by_glyph
    chunks = [elem for elem in gname.split(".")[0].split("_") if elem]
    for elem in chunks:
        i = master.by_name(elem)
        neighbor_code = min(codepoints[i]) if i is not None and i in codepoints else _code_in_name(elem)
        if neighbor_code is None or not (is_letter(neighbor_code) and is_lowercase(neighbor_code)):
            return False
    return bool(chunks)


def make_matrix(master, law, names=None, progress=None):
    """Matrix of all pairs of a master. `names` — a shared
    list of glyphs for all masters; a glyph without a shape on this master — empty"""
    grid = Grid(master.upm)
    xh = x_height_of(master, getattr(law, "robust_heights", False))
    candidate_list = _candidates(master, names)
    shape_cache = {}
    slant_angle = slant_for(master, law)
    _, body_cap_height, body_height = heights(master, getattr(law, "robust_heights", False))

    def glyph_shape_fn_local(i):
        if i not in shape_cache:
            g = master.glyphs[i]
            shape_cache[i] = make_shape(g.edges, g.advance, grid, xh, law, slant_angle)
        return shape_cache[i]

    shape_list = [glyph_shape_fn_local(i) if i >= 0 else None for i, _, _ in candidate_list]
    if names is not None:
        sample_shape = next((shp for shp in shape_list if shp is not None), None)
        if sample_shape is not None:
            shape_list = [shp if shp is not None else empty_shape(sample_shape) for shp in shape_list]

    name_set, glyph_indices, with_code, codepoints, glyph_list, is_digit = [], [], [], [], [], []
    for (i, codepoint, gname), glyph_shape_fn in zip(candidate_list, shape_list):
        if glyph_shape_fn is None:
            continue
        name_set.append(gname)
        glyph_indices.append(i)
        with_code.append(codepoint != MAXCODE)
        codepoints.append(codepoint)
        glyph_list.append(glyph_shape_fn)
        if getattr(law, "lower_overhang", False):
            glyph_shape_fn.lower = _lower_letter(master, codepoint, gname)
        if getattr(law, "guard_body", False):
            letter_case = _letter_case(master, codepoint, gname)
            if letter_case is not None:
                body_top = body_height if letter_case == "lower" else body_cap_height
                glyph_shape_fn.body_lo = _row(grid, -BODY_MARGIN * master.upm)
                glyph_shape_fn.body_hi = _row(grid, body_top + BODY_MARGIN * master.upm)
        is_figure = codepoint != MAXCODE and is_number_code(codepoint)
        is_digit.append(is_figure or is_digit_name(gname))
    n = len(glyph_list)
    if n == 0:
        return KernMatrix([], [], [], [])

    slants = law.slopes
    reason_parts = []
    for kind_code in KINDS:
        law_part = law.part(kind_code)
        reason_parts.append((law_part, slants.index(law_part.slope)))
    context = make_context(master, grid, xh, law, glyph_shape_fn_local)
    floors = [floor_of(kind_code, context.neutral_pocket) for kind_code in KINDS]
    upm = master.upm

    # accented glyph whose body in the line is the same as the base,
    # kerned by the base's law with a correction for the body's position
    name_index = {}
    for j, gname in enumerate(name_set):
        name_index.setdefault(gname, j)
    _, small_caps, letter_x_height = heights(master, getattr(law, "robust_heights", False))
    body_indices = [-1] * n
    adjustments = [0.0] * (n * 2)
    for i in range(n):
        if codepoints[i] == MAXCODE or glyph_indices[i] < 0:
            continue
        tok = base_body(codepoints[i], glyph_indices[i], master, letter_x_height, max(small_caps, letter_x_height + 1), SpacingRule())
        if tok is None:
            continue
        j = name_index.get(master.name(tok[0]))
        if j is None or j == i:
            continue
        body_indices[i] = j
        adjustments[i * 2] = (glyph_list[j].advance - tok[2][1]) - (glyph_list[i].advance - tok[1][1])
        adjustments[i * 2 + 1] = tok[2][0] - tok[1][0]

    usual_clearance = context.usual_gap
    value_rows, guard_dict = _pairs(glyph_list, is_digit, body_indices, adjustments, reason_parts, floors, law, upm, usual_clearance, progress)
    _number_marks(value_rows, guard_dict, n, glyph_list, codepoints, is_digit, master, xh, law)
    clearance_val = clearance_of(law, upm, usual_clearance)
    collisions_list = number_separators(value_rows, guard_dict, n, glyph_list, codepoints, is_digit, clearance_val,
                                     getattr(law, "figures", FIGURES_RULE))
    if getattr(law, "marks_apart", False):
        marks_apart(value_rows, guard_dict, n, glyph_list, clearance_val, law.threshold * float(upm) / 1000)
    if getattr(law, "enclosure", False):
        stop_enclosure(value_rows, guard_dict, n, glyph_list, _row(grid, 0), _row(grid, body_cap_height), upm,
                       law.threshold * float(upm) / 1000)
    return KernMatrix(name_set, with_code, is_digit, value_rows, guard_dict, clearance_val,
                      [(name_set[a], name_set[b], name_set[c], grp) for a, b, c, grp in collisions_list])


_F32 = Struct("f")


def _pairs(glyph_list, is_digit, body_indices, adjustments, reason_parts, floors, law, upm, usual_clearance, progress=None):
    """All pairs of the matrix: `kernel` and `law_value`, unrolled into one loop.

    The numbers are the same as `kernel` pair by pair (guard —
    `test_kerning.FastLoopTest`): actions and their order are repeated verbatim,
    only function calls and attribute lookups are removed — on a font of two
    thousand glyphs this is four million pairs"""
    n = len(glyph_list)
    value_rows = [0] * (n * n)
    guard_dict = [INT16_MAX] * (n * n)
    unit_scale = float(upm) / 1000
    clearance_val = law.clearance * unit_scale
    if usual_clearance is not None:
        clearance_val = max(0, min(clearance_val, usual_clearance / 2))
    should_push = (usual_clearance if usual_clearance is not None else INF) > law.touching * unit_scale
    threshold_val = law.threshold * unit_scale
    pack, unpack = _F32.pack, _F32.unpack
    kind_matrix = [[pair_kind(a, b) for b in KINDS] for a in KINDS]
    law_parts = [(qty.share, qty.dead_zone, seq_no) for qty, seq_no in reason_parts]
    shape_list = [(shp.kind, shp.ink_low, shp.ink_high, shp.L, shp.SL, shp.left) for shp in glyph_list]
    lowercase_flags = [shp.lower for shp in glyph_list] if getattr(law, "lower_overhang", False) else None
    guard_by_body = bool(getattr(law, "guard_body", False))
    row_bodies = [(shp.body_lo, shp.body_hi) for shp in glyph_list]
    base_laws = {}
    # proportional figures are kerned among themselves (window correction, outside
    # the original rule: there, figure pairs are never kerned — figures are considered
    # tabular); tabular (same width) — still no
    cut_below = bool(getattr(law, "below_cut", False))
    figures_together = bool(getattr(law, "figure_pairs", False)) \
        and len({glyph_list[i].advance for i in range(n) if is_digit[i]}) > 1
    for lhs in range(n):
        if progress and lhs % 32 == 0:
            progress(lhs, n)
        left_glyph_data = glyph_list[lhs]
        left_is_figure = is_digit[lhs] and not figures_together
        left_kind = left_glyph_data.kind
        left_genus = kind_matrix[left_kind]
        body_left = body_indices[lhs]
        low_left, top_left = left_glyph_data.ink_low, left_glyph_data.ink_high
        R_left, left_SR = left_glyph_data.R, left_glyph_data.SR
        adv_width = left_glyph_data.advance
        left_extent = adv_width - left_glyph_data.right
        trim_lowercase = lowercase_flags is not None and lowercase_flags[lhs]
        left_body_lo, body_hi_left = left_glyph_data.body_lo, left_glyph_data.body_hi
        row_offset = lhs * n
        for rhs in range(n):
            if left_is_figure and is_digit[rhs]:
                continue
            right_kind, low_right, top_right, L_right, right_SL, right_left_edges = shape_list[rhs]
            pair_kind_val = left_genus[right_kind]
            body_right = body_indices[rhs]
            k = None
            if body_left >= 0 or body_right >= 0:
                # accented glyph — by the base's law; the law of the base pair
                # one for all its accented glyphs — calculated once
                ia = body_left if body_left >= 0 else lhs
                ib = body_right if body_right >= 0 else rhs
                pair_key = ia * n + ib
                if pair_key in base_laws:
                    k = base_laws[pair_key]
                else:
                    kind_code = kind_matrix[glyph_list[ia].kind][glyph_list[ib].kind]
                    part_O, part_index_o = reason_parts[kind_code]
                    k = law_value(*cut_pair(glyph_list[ia], glyph_list[ib], law), part_O, part_index_o, floors[kind_code], upm)
                    base_laws[pair_key] = k
                if k is not None:
                    k = k + adjustments[lhs * 2] + adjustments[rhs * 2 + 1]
            if k is None and cut_below and needs_below_cut(left_glyph_data, glyph_list[rhs], law):
                # descenders below the neighbor's bottom (`below_cut`) — the common way
                law_part, part_index_ch = reason_parts[pair_kind_val]
                k = law_value(*cut_pair(left_glyph_data, glyph_list[rhs], law), law_part, part_index_ch, floors[pair_kind_val], upm)
                if k is None:
                    continue
            if k is None:
                # pocket law (`law_value`)
                fraction, dead_zone_val, seq_no = law_parts[pair_kind_val]
                SR, width_span, top_y = left_SR[seq_no], left_extent, top_left
                SL, is_left, high_right = right_SL[seq_no], right_left_edges, top_right
                if trim_lowercase and lowercase_flags[rhs]:
                    # lowercase tail over lowercase (`overhang_cut`, `overhang_cut_right`)
                    if top_left > top_right + OVERHANG_ROWS:
                        shp = overhang_cut(left_glyph_data, glyph_list[rhs], law)
                        SR, width_span, top_y = shp.SR[seq_no], adv_width - shp.right, shp.ink_high
                    elif top_right > top_left + OVERHANG_ROWS:
                        shp = overhang_cut_right(left_glyph_data, glyph_list[rhs], law)
                        SL, is_left, high_right = shp.SL[seq_no], shp.left, shp.ink_high
                y_min = low_left if low_left < low_right else low_right
                upto = top_y if top_y > high_right else high_right
                m = min(map(sub, SL[y_min:upto + 1], SR[y_min:upto + 1]))
                if m == INF:
                    k = None
                else:
                    with_shadow = adv_width + unpack(pack(m))[0]
                    pocket_size = max(0, with_shadow - (width_span + is_left)) / unit_scale
                    excess = max(0, pocket_size - dead_zone_val)
                    floor_value = floors[pair_kind_val]
                    if floor_value > dead_zone_val:
                        knee_threshold = floor_value + 60
                        if pocket_size <= floor_value:
                            excess = 0
                        elif pocket_size < knee_threshold:
                            excess *= (pocket_size - floor_value) / (knee_threshold - floor_value)
                    k = -fraction * excess * unit_scale
            if k is None:
                continue
            # clearance guard (`kernel`)
            y_min = low_left if low_left > low_right else low_right
            upto = top_left if top_left < top_right else top_right
            if y_min <= upto:
                m = min(map(sub, L_right[y_min:upto + 1], R_left[y_min:upto + 1]))
                raw_gap_val = adv_width + unpack(pack(m))[0] if m != INF else INF
            else:
                raw_gap_val = INF
            body_commands = raw_gap_val
            if guard_by_body and body_hi_left is not None and row_bodies[rhs][1] is not None:
                # guard — only for collision in the line body (`body_raw`)
                lo_r, hi_r = row_bodies[rhs]
                lo = max(y_min, min(left_body_lo, lo_r))
                hi = min(upto, max(body_hi_left, hi_r))
                if lo > hi:
                    body_commands = INF
                else:
                    m = min(map(sub, L_right[lo:hi + 1], R_left[lo:hi + 1]))
                    body_commands = adv_width + unpack(pack(m))[0] if m != INF else INF
            reserve_value = INT16_MAX
            if raw_gap_val != INF:
                if k < 0:
                    k = max(k, min(0, clearance_val - raw_gap_val))
                if should_push and body_commands < clearance_val:
                    k = max(k, clearance_val - body_commands)
            kern_value = 0 if abs(k) < threshold_val else irnd(k)
            if should_push and raw_gap_val != INF:
                reserve_value = clamp16(int(max(0, raw_gap_val + k - clearance_val) // 1))
                if reserve_value != INT16_MAX:
                    reserve_value = clamp16(int(max(0, raw_gap_val + float(kern_value) - clearance_val) // 1))
            value_rows[row_offset + rhs] = clamp16(kern_value)
            guard_dict[row_offset + rhs] = reserve_value
    return value_rows, guard_dict


def adjust_values(matrix, round_to=1, max_tight=None, max_loose=None):
    """Pair values by user choice, before building classes.

    `round_to` — step: the value snaps to a multiple of the step toward looser
    (−13 at step 5 becomes −10, +13 becomes +15), so rounding doesn't tighten a pair
    closer than the clearance guard. `max_tight` — a pair is never tightened more than this
    (in font units). `max_loose` — the clearance guard never loosens a pair
    more than this: the tail of Q over a descender of Cyrillic D in the test font gave
    +533. The ink of such a pair comes closer than the clearance — the pair's reserve is zero, and
    classes don't tighten it"""
    if round_to <= 1 and not max_tight and not max_loose:
        return matrix
    value_rows, slack_values = matrix.values, matrix.slack
    for i, v in enumerate(value_rows):
        if not v:
            continue
        if round_to > 1:
            v = -((-v) // round_to) * round_to
        if max_tight and v < -max_tight:
            v = -max_tight
        if max_loose and v > max_loose:
            v = max_loose
            if slack_values:
                slack_values[i] = 0
        value_rows[i] = clamp16(v)
    return matrix


# Thresholds for figures with signs: pair counter (with kerning) as a share of the counter
# between the stems of «nn», upper quartile by measurements of refined fonts:
# sign → figure, figure → sign
NUMBER_LIMITS = {
    0x2E: (1.25, 1.27), 0x2C: (1.18, 1.30), 0x3A: (1.13, 1.28), 0x3B: (1.13, 1.28),
    0x2D: (1.83, 1.26), 0x2013: (1.76, 1.13), 0x2014: (1.82, 1.28), 0x2F: (1.07, 1.17),
    0x25: (1.12, 1.18), 0x28: (1.29, 1.08), 0x29: (1.06, 1.29),
}


# Signs inside numbers: 7,4 · 3.5 · 12:30
NUMBER_SEPARATORS = (0x2C, 0x2E, 0x3A)


def number_separators(value_rows, slack_values, n, glyph_list, codepoints, is_digit, clearance_val, mode=FIGURES_RULE):
    """Figures with comma, period and colon — user choice, outside
    the original rule. The rule pulls such pairs one by one (in
    the test font «7,» — −362), and in the number «7,4» the figures through the comma collide
    with each other.

    `FIGURES_SAFE` — «sign + figure» is not kerned negative: the figure on the right doesn't
    overhang the sign (in the test font «,4» was −98, and the four
    covered the comma; text fonts don't kern this pair — between comma
    and figure they have 65–88 thousandths). Then «figure + sign» is weakened exactly
    enough so that figures through the sign stand no closer than they would stand side by side
    without the sign (the sign doesn't take space from the number), and no closer than clearance, —
    no looser than zero: the punctuation mark holds onto the figure on the left («1917,» remains
    pulled). Clearance alone is not enough — measured: «7,4» with it comes out stuck together.
    `FIGURES_OFF` — these pairs are not kerned.

    Answer — remaining collisions [(figure, sign, figure, depth)] by
    glyph numbers, from the worst (depth — how many units closer than clearance)"""
    figure_indices = [i for i in range(n) if is_digit[i]]
    separator_indices = [i for i in range(n) if codepoints[i] in NUMBER_SEPARATORS]
    if not figure_indices or not separator_indices:
        return []
    raw_gaps = {}

    def raw_gap_val(a, b):
        elem = a * n + b
        if elem not in raw_gaps:
            raw_gaps[elem] = raw_gap(glyph_list[a], glyph_list[b])
        return raw_gaps[elem]

    for rgt in separator_indices:
        if mode == FIGURES_OFF:
            for dgt in figure_indices:
                for elem in (dgt * n + rgt, rgt * n + dgt):
                    value_rows[elem] = 0
            continue
        if mode != FIGURES_SAFE:
            continue
        for dgt in figure_indices:
            if value_rows[rgt * n + dgt] < 0:
                value_rows[rgt * n + dgt] = 0
        adv_width = glyph_list[rgt].advance
        for phase in (0, 1):
            for lhs in figure_indices:
                for rhs in figure_indices:
                    grp = raw_gap_val(lhs, rhs)
                    if grp is None:
                        continue
                    left_class_id, right_class_id = lhs * n + rgt, rgt * n + rhs
                    shortage = max(0.0, clearance_val - grp) - (adv_width + value_rows[left_class_id] + value_rows[right_class_id])
                    if shortage <= 0:
                        continue
                    elem = right_class_id if phase == 0 else left_class_id
                    new_value = min(0, value_rows[elem] + int(math.ceil(shortage)))
                    if new_value > value_rows[elem]:
                        value_rows[elem] = new_value
    # reserve to the guard — zero for all pairs of figures with these signs: the class is not
    # allowed to tighten them more (otherwise class assembly returned «7,» to
    # −166 at −130 by measurement); edited without the mode — never happens
    if mode in (FIGURES_SAFE, FIGURES_OFF):
        for rgt in separator_indices:
            for dgt in figure_indices:
                slack_values[dgt * n + rgt] = 0
                slack_values[rgt * n + dgt] = 0

    res = []
    for rgt in separator_indices:
        adv_width = glyph_list[rgt].advance
        for lhs in figure_indices:
            for rhs in figure_indices:
                grp = raw_gap_val(lhs, rhs)
                if grp is None:
                    continue
                recursion_depth = clearance_val - (grp + adv_width + value_rows[lhs * n + rgt] + value_rows[rgt * n + rhs])
                if recursion_depth > 0:
                    res.append((lhs, rgt, rhs, recursion_depth))
    res.sort(key=lambda val: -val[3])
    return res


def marks_apart(value_rows, slack_values, n, glyph_list, clearance_val, threshold_val):
    """Punctuation at different heights — quote and comma, hyphen and
    period — don't overlap: a window correction, outside the original
    rule. Such a pair has no common heights, the clearance guard doesn't see it, and
    the pocket law pulls it until the shadow hits: in the test font «',» is
    −192, the comma tucks under the quote. Text fonts keep between them
    37–85 per thousand em. Here the pair comes no closer than the clearance between the ink
    bounding boxes horizontally; it doesn't push apart. Letters are not touched:
    a quote over «l» is a matter of taste, good fonts vary"""
    marks = [i for i in range(n) if glyph_list[i].kind != LETTER]
    for lhs in marks:
        left_glyph_data = glyph_list[lhs]
        for rhs in marks:
            shape_right = glyph_list[rhs]
            if raw_gap(left_glyph_data, shape_right) is not None:
                continue
            elem = lhs * n + rhs
            width_span = left_glyph_data.advance - left_glyph_data.right + shape_right.left
            row_limit = min(0.0, clearance_val - width_span)
            v = value_rows[elem]
            if v < row_limit:
                v = int(math.ceil(row_limit))
                if abs(v) < threshold_val:
                    v = 0
                value_rows[elem] = v
            if v < 0:
                # the class is not allowed to tighten the pair more
                slack_values[elem] = clamp16(int(max(0, width_span + v - clearance_val) // 1))


# «overhang» clearance: the neighbor's ink goes beyond the glyph's edge by less than 2%
# em — not the span (rough contours, serif touches)
ENCLOSURE_GAP = 0.02


def _enclosure_rows(shp, y_min, upto):
    """The glyph's edges in the line body and what's above and below each line: for the right
    edge — the smaller of the maxima above and below (how far the glyph embraces the line
    from both sides), for the left — the larger of the minima"""
    R = shp.R[y_min:upto + 1]
    L = shp.L[y_min:upto + 1]
    k = len(R)
    encloses = [-INF] * k
    above = -INF
    for r in range(k - 1, -1, -1):
        encloses[r] = above
        if R[r] > above:
            above = R[r]
    below_threshold = -INF
    for r in range(k):
        if below_threshold < encloses[r]:
            encloses[r] = below_threshold
        if R[r] > below_threshold:
            below_threshold = R[r]
    enclosed = [INF] * k
    above = INF
    for r in range(k - 1, -1, -1):
        enclosed[r] = above
        if L[r] < above:
            above = L[r]
    below_threshold = INF
    for r in range(k):
        if below_threshold > enclosed[r]:
            enclosed[r] = below_threshold
        if L[r] < below_threshold:
            below_threshold = L[r]
    return R, L, encloses, enclosed


def stop_enclosure(value_rows, slack_values, n, glyph_list, y_min, upto, upm, threshold_val):
    """Stop “enclosure” (window correction, outside the original rule; axiom L-14 in
    N. Willis's dissertation): kerning does not push a glyph so that part of it
    is trapped by the neighbor's ink both above and below within the line body —
    hyphen in the fork of k, x, Ж, bracket at J. Clearance guard does not see this:
    in one line the ink does not converge. Pair weakens exactly to the boundary where
    there is no enclosure, does not push apart. Test on 56 fonts 24.10.2026:
    pairs with enclosure 3,899 → 1,338 (remainder — in the outline and sidebearings of the glyphs themselves),
    evenness of white in frequent pairs does not change"""
    if upto < y_min:
        return
    clearance_val = ENCLOSURE_GAP * upm
    screen_edges = [_enclosure_rows(shp, y_min, upto) for shp in glyph_list]
    # rough boundaries so as not to measure pairs where there can be no embrace
    max_enclosures = [max(elem[2]) for elem in screen_edges]
    max_right = [max(elem[0]) for elem in screen_edges]
    min_left = [min(elem[1]) for elem in screen_edges]
    min_enclosed = [min(elem[3]) for elem in screen_edges]
    far_threshold = 0.1 * upm
    for lhs in range(n):
        R_left, _, enclosures_l, _ = screen_edges[lhs]
        if max_right[lhs] == -INF:
            continue
        adv_width = glyph_list[lhs].advance
        row_offset = lhs * n
        for rhs in range(n):
            elem = row_offset + rhs
            v = value_rows[elem]
            if v >= 0:
                continue
            _, L_right, _, enclosed_r = screen_edges[rhs]
            rough_estimate = max(max_enclosures[lhs] - min_left[rhs], max_right[lhs] - min_enclosed[rhs]) - clearance_val - adv_width
            if rough_estimate < v - far_threshold:
                continue
            boundary_value = -INF
            for a, b in zip(enclosures_l, L_right):
                if a - b > boundary_value:
                    boundary_value = a - b
            for a, b in zip(R_left, enclosed_r):
                if a - b > boundary_value:
                    boundary_value = a - b
            if boundary_value == -INF:
                continue
            row_limit = boundary_value - clearance_val - adv_width
            if v < row_limit:
                v = min(0, int(math.ceil(row_limit)))
                if abs(v) < threshold_val:
                    v = 0
                value_rows[elem] = v
            if v < 0:
                # a class may not push a pair back into an embrace
                slack_values[elem] = min(slack_values[elem], clamp16(int(max(0.0, v - row_limit) // 1)))


def _number_marks(value_rows, slack_values, n, glyph_list, codepoints, is_digit, master, xh, law):
    """Pairs “figure + sign” and “sign + figure”"""
    reference_glyph = next((master.glyph(elem) for elem in (0x6E, 0x43D, 0x48) if master.glyph(elem) is not None), None)
    if reference_glyph is None:
        return
    side_values = stem_sides(master, reference_glyph, xh / 2)
    if side_values is None:
        return
    total_white = side_values[0] + side_values[1]
    if not total_white > 0:
        return
    unit_scale = float(master.upm) / 1000
    clearance_val = law.clearance * unit_scale
    figure_indices = [i for i in range(n) if is_digit[i]]
    separator_indices = [i for i in range(n) if codepoints[i] in NUMBER_LIMITS]

    def pull_in(lhs, rhs, row_limit):
        raw_gap_val = raw_gap(glyph_list[lhs], glyph_list[rhs])
        raw_gap_val = INF if raw_gap_val is None else raw_gap_val
        kern_pair = raw_gap_val if raw_gap_val != INF else glyph_list[lhs].advance - glyph_list[lhs].right + glyph_list[rhs].left
        prev_val = float(value_rows[lhs * n + rhs])
        if not (kern_pair + prev_val) / total_white > row_limit:
            return
        k = row_limit * total_white - kern_pair
        k = max(k, prev_val - 1.5 * total_white)
        if raw_gap_val != INF:
            k = max(k, min(prev_val, clearance_val - raw_gap_val))
        if not k < prev_val:
            return
        kern_value = irnd(k)
        value_rows[lhs * n + rhs] = clamp16(kern_value)
        if raw_gap_val != INF:
            slack_values[lhs * n + rhs] = clamp16(int(max(0, raw_gap_val + float(kern_value) - clearance_val) // 1))

    for dgt in figure_indices:
        for rec in separator_indices:
            row_limit = NUMBER_LIMITS[codepoints[rec]]
            pull_in(dgt, rec, row_limit[1])
            pull_in(rec, dgt, row_limit[0])


# ── classes by values ──

def _clusters(edit_rows, n, tolerance, budget, quiet_threshold, row_limit, progress=None):
    """Greedy class assembly in font order:
    a glyph goes to the sample with which it has the fewest pairs differing
    by more than the tolerance, if there are no more than the budget; otherwise — a new class.

    Counting differing pairs — in chunks, with Python built-ins, and
    columns where rows differ go first: the count reaches the threshold
    sooner and breaks. The answer doesn't change — the one with fewer strangers
    below the threshold is counted in full. `progress(glyph, n)` — progress (will throw
    an exception — assembly will stop)"""
    class_id = [-1] * n
    representatives = []
    if n == 0:
        return class_id, representatives
    length = len(edit_rows[0])
    nonzero_counts = [len(column_layout) - column_layout.count(0) for column_layout in zip(*edit_rows)]
    order_fn = sorted(range(length), key=lambda j: -nonzero_counts[j])
    if length > 1:
        take_columns = itemgetter(*order_fn)
        edit_rows = [take_columns(rgt) for rgt in edit_rows]
    own_pairs = frozenset(range(-tolerance, tolerance + 1)).__contains__
    chunks = [(a, min(a + _CHUNK, length)) for a in range(0, length, _CHUNK)]
    for gl in range(n):
        if progress is not None and gl % 64 == 0:
            progress(gl, n)
        row_items = edit_rows[gl]
        if max(row_items) < quiet_threshold and min(row_items) > -quiet_threshold:
            continue
        full_budget = len(representatives) >= row_limit
        found_index = -1
        best_score = (1 << 62) if full_budget else budget + 1
        for seq_no, sample_shape in enumerate(representatives):
            base_shift = edit_rows[sample_shape]
            foreign_count = 0
            for a, b in chunks:
                foreign_count += (b - a) - sum(map(own_pairs, map(sub, row_items[a:b], base_shift[a:b])))
                if foreign_count >= best_score:
                    break
            if foreign_count < best_score:
                found_index = seq_no
                best_score = foreign_count
                if foreign_count == 0:
                    break
        if found_index < 0:
            found_index = len(representatives)
            representatives.append(gl)
        class_id[gl] = found_index
    return class_id, representatives


_CHUNK = 64


class KernGroups:
    def __init__(self, left_class, right_class, left_members, right_members, left_sample, right_sample):
        self.left_class = left_class
        self.right_class = right_class
        self.left_members = left_members
        self.right_members = right_members
        self.left_sample = left_sample
        self.right_sample = right_sample

    @property
    def left_count(self):
        return len(self.left_members)

    @property
    def right_count(self):
        return len(self.right_members)


def group_by_values(matrix_list, quiet_threshold, tolerance, budget, progress=None):
    mst = matrix_list[0]
    n = mst.n
    edit_rows = [[] for _ in range(n)]
    columns = [[] for _ in range(n)]
    for kern_matrix in matrix_list:
        v = kern_matrix.values
        for lhs in range(n):
            edit_rows[lhs].extend(v[lhs * n:(lhs + 1) * n])
        for rhs in range(n):
            columns[rhs].extend(v[rhs::n])
    τ = max(1, tolerance)
    left_cluster = _clusters(edit_rows, n, τ, budget, quiet_threshold, CLASS_LIMIT, progress)
    right_ordered = _clusters(columns, n, τ, budget, quiet_threshold, CLASS_LIMIT, progress)

    def collect(elem):
        class_id, representatives = elem
        class_set, composition, samples_dict = {}, {}, {}
        for seq_no, representative in enumerate(representatives):
            samples_dict[seq_no] = mst.names[representative]
        for gl in range(n):
            if class_id[gl] >= 0:
                class_set[mst.names[gl]] = class_id[gl]
                composition.setdefault(class_id[gl], []).append(mst.names[gl])
        return class_set, composition, samples_dict

    lhs = collect(left_cluster)
    rhs = collect(right_ordered)
    return KernGroups(lhs[0], rhs[0], lhs[1], rhs[1], lhs[2], rhs[2])


class _Compression:
    __slots__ = ("groups", "left_index", "right_index", "values", "exceptions")


def compress(matrix_list, quiet_threshold, visible_state, budget, progress=None):
    """Compression into classes — shared by all masters, values per master:
    class value — the median of its pairs on this master"""
    mst = matrix_list[0]
    n = mst.n
    class_set = group_by_values(matrix_list, quiet_threshold, visible_state - 1, budget, progress)
    left_class_nums = [class_set.left_class.get(gname, -1) for gname in mst.names]
    right_class_nums = [class_set.right_class.get(gname, -1) for gname in mst.names]
    L, R = class_set.left_count, class_set.right_count
    left_composition = [[] for _ in range(L)]
    right_composition = [[] for _ in range(R)]
    for i in range(n):
        if left_class_nums[i] >= 0:
            left_composition[left_class_nums[i]].append(i)
        if right_class_nums[i] >= 0:
            right_composition[right_class_nums[i]].append(i)
    value_rows = []
    for matrix_obj in matrix_list:
        v = matrix_obj.values
        value_row = [0] * (L * R)
        for a in range(L):
            fea_lines = [lhs * n for lhs in left_composition[a]]
            for b in range(R):
                columns = right_composition[b]
                row_items = sorted(v[val + rhs] for val in fea_lines for rhs in columns)
                median_value = row_items[len(row_items) // 2]
                value_row[a * R + b] = median_value if abs(median_value) >= quiet_threshold else 0
        value_rows.append(value_row)
    # pair fell out of the class on at least one master by the write precision
    own_pairs = frozenset(range(-(visible_state - 1), visible_state)).__contains__
    zero_masters = [0] * n
    class_rows = [[[vals[a * R + right_class_num] if right_class_num >= 0 else 0 for right_class_num in right_class_nums] for a in range(L)]
                    for vals in value_rows]
    exception_count = 0
    for lhs in range(n):
        left_class_num = left_class_nums[lhs]
        valid_mask = None
        for w, matrix_obj in enumerate(matrix_list):
            row_classes = class_rows[w][left_class_num] if left_class_num >= 0 else zero_masters
            row_items = map(own_pairs, map(sub, matrix_obj.values[lhs * n:(lhs + 1) * n], row_classes))
            valid_mask = list(row_items) if valid_mask is None else list(map(and_, valid_mask, row_items))
        exception_count += n - sum(valid_mask)
    val = _Compression()
    val.groups, val.left_index, val.right_index, val.values, val.exceptions = class_set, left_class_nums, right_class_nums, value_rows, exception_count
    return val


def named_pair(values, classes, slack, half_clearance, digits, coded, visible_state):
    """Whether a pair is written by name and how important: (tier, weight) or None"""
    zero_masters = False
    compressed = False
    deviation = 0
    for w in range(len(values)):
        if digits and classes[w] != 0:
            zero_masters = True
        if slack[w] < INT16_MAX and classes[w] < values[w] - slack[w] - half_clearance[w]:
            compressed = True
        deviation = max(deviation, abs(values[w] - classes[w]))
    if not (zero_masters or compressed or deviation >= visible_state):
        return None
    return (-1 if zero_masters or compressed else (0 if coded else 1), deviation)


class KernPlanVariable:
    """Kerning for all masters: classes shared, values per master.
    `cells` — key left·65536 + right → values per master;
    `pairs` — “left|right” → values per master"""

    def __init__(self, weights, left_class, right_class, cells, pairs, precision, truncated,
                 left_members=None, right_members=None):
        self.weights = weights
        self.left_class = left_class
        self.right_class = right_class
        self.cells = cells
        self.pairs = pairs
        self.precision = precision
        self.truncated = truncated
        self.left_members = left_members or {}
        self.right_members = right_members or {}
        self.kept_pairs = 0   # glyph pairs with a mark, left as they were (`keep_pairs`)

    def value(self, left, right, w):
        own_rule = self.pairs.get(left + "|" + right)
        if own_rule is not None:
            return own_rule[w]
        lhs = self.left_class.get(left)
        rhs = self.right_class.get(right)
        if lhs is None or rhs is None:
            return 0
        cell_val = self.cells.get(lhs << 16 | rhs)
        return cell_val[w] if cell_val is not None else 0


def plan_variable(matrix_list, master_weights, upm, rule=None, reserved=0, progress=None):
    """Classes for all masters and values per master.
    `progress(text)` — progress (will throw an exception — calculation will stop)"""
    rule = rule or KernRule()
    mst = matrix_list[0]
    if any(matrix_obj.names != mst.names for matrix_obj in matrix_list):
        raise ValueError("the masters have different glyph sets — kerning cannot be combined across them")
    n, W = mst.n, len(matrix_list)
    font_size = float(upm)

    def units(thousandths):
        return max(1, irnd(thousandths * font_size / 1000))

    quiet_threshold = units(rule.threshold)
    chosen_variant = None
    precision_val = rule.visible
    for precision_step in rule.steps():
        precision_val = max(rule.visible, precision_step[0])
        def step_fn(gl, total_count, precision_val=precision_val):
            progress("kerning: classes, precision %g — glyph %d of %d" % (precision_val, gl, total_count))

        candidate_plan = compress(matrix_list, quiet_threshold, units(precision_val), max(4, n * W // precision_step[1]),
                           step_fn if progress is not None else None)
        chosen_variant = candidate_plan
        if candidate_plan.exceptions + reserved <= rule.limit:
            break
    if chosen_variant is None or n == 0:
        return KernPlanVariable(master_weights, {}, {}, {}, {}, precision_val, 0)
    visible_state = units(precision_val)
    R = chosen_variant.groups.right_count
    left_class_nums, right_class_nums, vals = chosen_variant.left_index, chosen_variant.right_index, chosen_variant.values
    half_clearances = [int((matrix_obj.clearance / 2) // 1) for matrix_obj in matrix_list]
    exceptions_list = []
    for lhs in range(n):
        if progress is not None and lhs % 64 == 0:
            progress("kerning: glyph pairs — glyph %d of %d" % (lhs, n))
        left_class_num = left_class_nums[lhs]
        for rhs in range(n):
            right_class_num = right_class_nums[rhs]
            elem = lhs * n + rhs
            values_per_master = [matrix_obj.values[elem] for matrix_obj in matrix_list]
            class_set = [vals[w][left_class_num * R + right_class_num] if left_class_num >= 0 and right_class_num >= 0 else 0 for w in range(W)]
            importance = named_pair(values_per_master, class_set, [matrix_obj.slack[elem] for matrix_obj in matrix_list], half_clearances,
                                  mst.digits[lhs] and mst.digits[rhs], mst.coded[lhs] and mst.coded[rhs], visible_state)
            if importance is None:
                continue
            exceptions_list.append((mst.names[lhs] + "|" + mst.names[rhs], values_per_master, importance[0], importance[1]))
    exceptions_list.sort(key=lambda exc: (exc[2], -exc[3], exc[0]))
    protected_count = 0
    for exc in exceptions_list:
        if exc[2] >= 0:
            break
        protected_count += 1
    placements = max(protected_count, rule.limit - reserved)
    truncated_count = max(0, len(exceptions_list) - placements)
    pair_dict = {exc[0]: exc[1] for exc in exceptions_list[:placements]}
    cell_texts = {}
    for a in range(chosen_variant.groups.left_count):
        for b in range(R):
            values_per_master = [vals[w][a * R + b] for w in range(W)]
            if any(qty != 0 for qty in values_per_master):
                cell_texts[a << 16 | b] = values_per_master
    return KernPlanVariable(master_weights, chosen_variant.groups.left_class, chosen_variant.groups.right_class, cell_texts, pair_dict,
                            precision_val, truncated_count, chosen_variant.groups.left_members, chosen_variant.groups.right_members)


def _pair_keys(names, only):
    """Name pairs: all n×n or, with `only`, — at least one from `only`"""
    if not only:
        for lhs in names:
            for rhs in names:
                yield lhs, rhs
        return
    own_pairs = [rhs for rhs in names if rhs in only]
    for lhs in names:
        for rhs in (names if lhs in only else own_pairs):
            yield lhs, rhs


def _glyph_pairs(candidate_list, limit):
    candidate_list.sort()
    truncated_count = 0
    if limit and len(candidate_list) > limit:
        truncated_count = len(candidate_list) - limit
        candidate_list = candidate_list[:limit]
    return {pair_key: values_per_master for _, _, pair_key, values_per_master in candidate_list}, truncated_count


def merge_pairs(plan, names, coded, covered, limit=None, only=None):
    """Pairs for “add to existing”: from calculation — only those that have
    no value in the font on any master (neither as glyph pairs nor as
    classes); existing kerning remains as it was. Written as glyph pairs.

    `covered(left, right)` — does the pair have its own value; `coded` — name →
    does the glyph have a code; `only` — set of names: pairs with at least one of them.
    Result — ({«left|right»: [values by masters]}, how many didn't fit the
    limit). Order of importance — as in writing: glyph pairs with code, then
    by largest value"""
    W = len(plan.weights)
    candidate_list = []
    for lhs, rhs in _pair_keys(names, only):
        values_per_master = [plan.value(lhs, rhs, w) for w in range(W)]
        if not any(values_per_master) or covered(lhs, rhs):
            continue
        tier = 0 if coded.get(lhs) and coded.get(rhs) else 1
        candidate_list.append((tier, -max(abs(x) for x in values_per_master), lhs + "|" + rhs, values_per_master))
    return _glyph_pairs(candidate_list, limit)


def replace_pairs(plan, names, coded, old_value, only, limit=None):
    """Pairs for “replace” for selected glyphs: each pair with at least one
    from `only`, where the calculation differs from what's in the font, —
    as a glyph pair with the calculation's values (and with zero if the calculation removes the pair:
    so zero overrides the old classes). The rest of the kerning is left alone.

    `old_value(left, right, w)` — the pair's value in the font on master w.
    Answer — as in `merge_pairs`; pairs with the largest difference are more important"""
    W = len(plan.weights)
    candidate_list = []
    for lhs, rhs in _pair_keys(names, only):
        values_per_master = [plan.value(lhs, rhs, w) for w in range(W)]
        prev_val = [old_value(lhs, rhs, w) for w in range(W)]
        if values_per_master == prev_val:
            continue
        tier = 0 if coded.get(lhs) and coded.get(rhs) else 1
        difference = max(abs(a - b) for a, b in zip(values_per_master, prev_val))
        candidate_list.append((tier, -difference, lhs + "|" + rhs, values_per_master))
    return _glyph_pairs(candidate_list, limit)


def with_overrides(plan, overrides):
    """Plan with manually set pairs on top (`{“left|right”: [numbers]}`) —
    a pair captured in the window this way is written with the previous number"""
    if not overrides:
        return plan
    pair_dict = dict(plan.pairs)
    pair_dict.update(overrides)
    res = KernPlanVariable(plan.weights, plan.left_class, plan.right_class, plan.cells, pair_dict,
                             plan.precision, plan.truncated, plan.left_members, plan.right_members)
    res.kept_pairs = plan.kept_pairs
    return res


def keep_pairs(plan, kept, names, old):
    """Plan in which the kerning of `kept` glyphs stays as in the font: they
    leave the classes (an emptied class goes away with its cells),
    their calculated pairs are removed, and the old values are set as glyph pairs where
    at least one master is non-zero — a glyph outside classes and pairs gives
    zero anyway. `names` — all glyphs in the font, `old` — old kerning per master
    (objects with `value`). The calculation for the rest doesn't change: `kept` glyphs
    participate in it (in the reference pairs HO, no — too). These pairs are mandatory,
    the pair limit doesn't cut them; how many there are — `kept_pairs` in the answer"""
    kept = set(kept)
    if not kept:
        return plan
    W = len(plan.weights)

    def without(composition, class_set):
        members = {idx: [rec for rec in glyph_list if rec not in kept] for idx, glyph_list in composition.items()}
        members = {idx: rec for idx, rec in members.items() if rec}
        return members, {rec: idx for rec, idx in class_set.items() if rec not in kept and idx in members}

    left_cluster, by_left = without(plan.left_members, plan.left_class)
    right_ordered, by_right = without(plan.right_members, plan.right_class)
    cell_texts = {elem: qty for elem, qty in plan.cells.items() if elem >> 16 in left_cluster and elem & 0xFFFF in right_ordered}
    pair_dict = {elem: qty for elem, qty in plan.pairs.items() if not kept.intersection(elem.split("|"))}
    previous_pairs = {}
    for gl in sorted(kept):
        for neighbor in names:
            for lhs, rhs in ((gl, neighbor), (neighbor, gl)):
                pair_key = lhs + "|" + rhs
                if pair_key in previous_pairs:
                    continue
                values_per_master = [old[w].value(lhs, rhs) for w in range(W)]
                if any(values_per_master):
                    previous_pairs[pair_key] = values_per_master
    pair_dict.update(previous_pairs)
    res = KernPlanVariable(plan.weights, by_left, by_right, cell_texts, pair_dict, plan.precision,
                             plan.truncated, left_cluster, right_ordered)
    res.kept_pairs = len(previous_pairs)
    return res


def estimate_size(plan):
    """Roughly how much kerning for one master will take in the file, bytes: glyph
    pairs ~3 bytes, class cell ~2 (measured from exports of three fonts
    with 180–2800 glyphs, 22.10.2026)"""
    return 2000 + 3 * len(plan.pairs) + 2 * len(plan.left_members) * len(plan.right_members)


def class_names(plan, taken=()):
    """Class names — by the first glyph: “L_A”, “R_O”; occupied class names
    in the font are avoided"""
    def name_group(composition, prefix_str):
        name_set, taken_names = {}, set(taken)
        for seq_no, glyph_list in sorted(composition.items()):
            gname = prefix_str + (glyph_list[0] if glyph_list else str(seq_no))
            base_item, k = gname, 2
            while gname in taken_names:
                gname = "%s_%d" % (base_item, k)
                k += 1
            taken_names.add(gname)
            name_set[seq_no] = gname
        return name_set
    return name_group(plan.left_members, "L_"), name_group(plan.right_members, "R_")
