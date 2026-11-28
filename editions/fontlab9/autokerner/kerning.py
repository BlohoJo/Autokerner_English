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
from .spacing import (DECLARED_HEIGHT_TOLERANCE, _НА_РОСТЕ, SpacingRule, _median_top, base_body, heights,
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
            for часть in (self.letters, self.low, self.high, self.middle):
                часть.share *= strength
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
        ступени = [с for с in PRECISION_STEPS if с[0] >= self.visible]
        if self.visible < PRECISION_STEPS[0][0]:
            ступени = [(self.visible, PRECISION_STEPS[0][1])] + ступени
        return ступени or [PRECISION_STEPS[-1]]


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
    рост = _declared_x_height(master)
    if robust:
        мера = _median_top(master, _НА_РОСТЕ)
        if мера is not None and abs(рост - мера) > float(master.upm) * DECLARED_HEIGHT_TOLERANCE:
            рост = мера
    return рост


def _declared_x_height(master):
    if master.x_height and master.x_height > 0:
        return float(master.x_height)
    i = master.glyph(0x78)
    if i is not None:
        верхи = [c.top for c in master.contours(i)]
        if верхи and max(верхи) > 0:
            return max(верхи)
    return float(master.upm) / 2


def _f32_list(values):
    return array("f", values).tolist()


def _shadow(край, наклон, шаг, левый):
    вышло = list(край)
    d = наклон * шаг
    n = len(вышло)
    if n <= 1:
        return вышло
    if левый:
        for i in range(1, n):
            v = вышло[i - 1] + d
            if v < вышло[i]:
                вышло[i] = v
        for i in range(n - 2, -1, -1):
            v = вышло[i + 1] + d
            if v < вышло[i]:
                вышло[i] = v
    else:
        for i in range(1, n):
            v = вышло[i - 1] - d
            if v > вышло[i]:
                вышло[i] = v
        for i in range(n - 2, -1, -1):
            v = вышло[i + 1] - d
            if v > вышло[i]:
                вышло[i] = v
    return вышло


class KernShape:
    """Glyph as seen by kerning: ink edges at each grid height and overhang
    shadows for each law slant"""
    __slots__ = ("advance", "kind", "left", "right", "L", "R", "SL", "SR", "rows",
                 "ink_low", "ink_high", "step", "lower", "cuts", "body_lo", "body_hi")


def make_shape(edges, advance, grid, рост, law, наклон=0.0):
    """Glyph shape; no ink or zero width — None. `slant` — italic
    shift per unit height: edges are deskewed by it (`deskewed`)"""
    if not advance > 0:
        return None
    профиль = deskewed(ink_profile(edges, grid.low, grid.high, grid.step), наклон)
    if профиль is None:
        return None
    слева = [x if x is not None else INF for x in профиль.left]
    справа = [x if x is not None else -INF for x in профиль.right]
    первая = next((i for i, x in enumerate(слева) if x != INF), None)
    if первая is None:
        return None
    последняя = max(i for i, x in enumerate(слева) if x != INF)
    низ = grid.low + (первая + 0.5) * grid.step
    верх = grid.low + (последняя + 0.5) * grid.step
    if верх <= 0.45 * рост:
        вид = LOW
    elif низ >= 0.5 * рост and верх >= 0.9 * рост:
        вид = HIGH
    elif низ >= 0.03 * рост and верх <= 1.15 * рост:
        вид = MIDDLE
    else:
        вид = LETTER
    s = KernShape()
    s.advance = float(advance)
    s.kind = вид
    s.left = min(слева)
    s.right = max(справа)
    s.L = _f32_list(слева)
    s.R = _f32_list(справа)
    s.SL = []
    s.SR = []
    for наклон in law.slopes:
        s.SL.append(_f32_list(_shadow(слева, наклон, grid.step, True)))
        s.SR.append(_f32_list(_shadow(справа, наклон, grid.step, False)))
    s.rows = len(слева)
    s.ink_low = первая
    s.ink_high = последняя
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


def overhang_cut(л, п, law):
    """Left glyph for the pocket rule (window correction, outside the original rule;
    issue #3 on GitHub). In a pair of two lowercase glyphs, ink of the left above the top
    of the right (with a margin of 5% em) does not form a pocket: the tail of f over o, e, a
    the eye sees separately from the gap between letters, but the rule closed the pocket
    under it, as under the crossbar of T, and fo, fe, fa converged. In 8 out of 10
    well-kerned fonts these pairs are zero, the rule had −9…−84 per thousand
    (measured 23.10.2026). Capital over lowercase (To, Го, Fo) — as before.
    The clearance guard measures by actual edges: above the top of the right it already does not
    look"""
    if not (л.lower and п.lower and getattr(law, "lower_overhang", False)):
        return л
    предел = п.ink_high + OVERHANG_ROWS
    if л.ink_high <= предел:
        return л
    if л.cuts is None:
        л.cuts = {}
    s = л.cuts.get(предел)
    if s is None:
        s = л.cuts[предел] = _cut(л, предел, law.slopes)
    return s


def _cut(л, предел, наклоны):
    справа = [x if i <= предел else -INF for i, x in enumerate(л.R)]
    if max(справа) == -INF:
        return л
    s = KernShape()
    s.advance = л.advance
    s.kind = л.kind
    s.left = л.left
    s.right = max(справа)
    s.L = л.L
    s.R = справа
    s.SL = л.SL
    s.SR = [_f32_list(_shadow(справа, наклон, л.step, False)) for наклон in наклоны]
    s.rows = л.rows
    s.ink_low = л.ink_low
    s.ink_high = предел
    s.step = л.step
    s.lower = True
    s.cuts = None
    s.body_lo, s.body_hi = л.body_lo, л.body_hi
    return s


def overhang_cut_right(л, п, law):
    """The right glyph for the pocket rule is the same mirrored: in a pair of two
    lowercase glyphs, the ink of the right one above the top of the left one (with a margin of 5% em) does not
    form a pocket. The tail of «д» in a handwritten font goes left high above
    «у», and the rule closed the pocket under it: «уд» converged to −115 per thousand,
    «д» overlapped «у» (font in the spirit of Konashevich, 23.10.2026)"""
    if not (л.lower and п.lower and getattr(law, "lower_overhang", False)):
        return п
    предел = л.ink_high + OVERHANG_ROWS
    if п.ink_high <= предел:
        return п
    if п.cuts is None:
        п.cuts = {}
    ключ = ("слева", предел)
    s = п.cuts.get(ключ)
    if s is None:
        s = п.cuts[ключ] = _cut_left(п, предел, law.slopes)
    return s


def _cut_left(п, предел, наклоны):
    слева = [x if i <= предел else INF for i, x in enumerate(п.L)]
    if min(слева) == INF:
        return п
    s = KernShape()
    s.advance = п.advance
    s.kind = п.kind
    s.left = min(слева)
    s.right = п.right
    s.L = слева
    s.R = п.R
    s.SL = [_f32_list(_shadow(слева, наклон, п.step, True)) for наклон in наклоны]
    s.SR = п.SR
    s.rows = п.rows
    s.ink_low = п.ink_low
    s.ink_high = предел
    s.step = п.step
    s.lower = True
    s.cuts = None
    s.body_lo, s.body_hi = п.body_lo, п.body_hi
    return s


def _cut_below(ф, предел, справа, наклоны):
    """Shape without rows below `limit` — for the left glyph the right edge
    is cut (`right`), for the right glyph — the left"""
    if справа:
        край = [x if i >= предел else -INF for i, x in enumerate(ф.R)]
        if max(край) == -INF:
            return ф
    else:
        край = [x if i >= предел else INF for i, x in enumerate(ф.L)]
        if min(край) == INF:
            return ф
    s = KernShape()
    s.advance = ф.advance
    s.kind = ф.kind
    if справа:
        s.left, s.L, s.SL = ф.left, ф.L, ф.SL
        s.right = max(край)
        s.R = край
        s.SR = [_f32_list(_shadow(край, наклон, ф.step, False)) for наклон in наклоны]
    else:
        s.right, s.R, s.SR = ф.right, ф.R, ф.SR
        s.left = min(край)
        s.L = край
        s.SL = [_f32_list(_shadow(край, наклон, ф.step, True)) for наклон in наклоны]
    s.rows = ф.rows
    s.ink_low = max(ф.ink_low, предел)
    s.ink_high = ф.ink_high
    s.step = ф.step
    s.lower = ф.lower
    s.cuts = None
    s.body_lo, s.body_hi = ф.body_lo, ф.body_hi
    return s


def below_cut(л, п, law):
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
    if not getattr(law, "below_cut", False) or л.body_hi is None or п.body_hi is None:
        return л, п
    вынос = OVERHANG_ROWS * л.step
    if п.ink_low + OVERHANG_ROWS < л.ink_low:
        предел = л.ink_low - OVERHANG_ROWS
        тело = min(п.L[предел:])
        под = min(п.L[:предел])
        if тело != INF and под != INF and тело - под >= вынос:
            if п.cuts is None:
                п.cuts = {}
            ключ = ("снизу", предел)
            if ключ not in п.cuts:
                п.cuts[ключ] = _cut_below(п, предел, False, law.slopes)
            п = п.cuts[ключ]
    elif л.ink_low + OVERHANG_ROWS < п.ink_low:
        предел = п.ink_low - OVERHANG_ROWS
        тело = max(л.R[предел:])
        под = max(л.R[:предел])
        if тело != -INF and под != -INF and под - тело >= вынос:
            if л.cuts is None:
                л.cuts = {}
            ключ = ("снизу", предел)
            if ключ not in л.cuts:
                л.cuts[ключ] = _cut_below(л, предел, True, law.slopes)
            л = л.cuts[ключ]
    return л, п


def needs_below_cut(л, п, law):
    return bool(getattr(law, "below_cut", False)) and л.body_hi is not None and п.body_hi is not None \
        and abs(л.ink_low - п.ink_low) > OVERHANG_ROWS


def cut_pair(л, п, law):
    """Both shapes for the pocket law with all overhang cuts"""
    л, п = below_cut(л, п, law)
    return overhang_cut(л, п, law), overhang_cut_right(л, п, law)


def closest(правый_край, левый_край, от, до):
    """Nearest gap between the right edge of the left glyph and the left edge
    of the right glyph across rows from…to — in single precision, as in the original program"""
    if от > до:
        return INF
    return f32(min(map(sub, левый_край[от:до + 1], правый_край[от:до + 1])))


def pair_kind(л, п):
    """Pair kind: small glyph takes precedence over letter, low and top — over middle"""
    for вид in (LOW, HIGH, MIDDLE):
        if л == вид or п == вид:
            return вид
    return LETTER


def usual_gap(shape):
    if shape is None:
        return None
    g = shape.advance + closest(shape.R, shape.L, shape.ink_low, shape.ink_high)
    return g if g != INF else None


def pocket(л, п, law):
    часть = law.part(pair_kind(л.kind, п.kind))
    номер = law.slopes.index(часть.slope)
    сТенью = л.advance + closest(л.SR[номер], п.SL[номер],
                                 min(л.ink_low, п.ink_low), max(л.ink_high, п.ink_high))
    return max(0, сТенью - (л.advance - л.right + п.left))


def raw_gap(л, п):
    сырое = л.advance + closest(л.R, п.L, max(л.ink_low, п.ink_low), min(л.ink_high, п.ink_high))
    return сырое if сырое != INF else None


def floor_of(вид, neutral_pocket):
    return neutral_pocket if вид == LETTER or вид == MIDDLE else 0


def law_value(л, п, часть, номер, пол, upm):
    """Pocket law without the guard: how much of the pocket to close, in font
    units; no common heights — None"""
    тысячная = float(upm) / 1000
    габарит = л.advance - л.right + п.left
    сТенью = л.advance + closest(л.SR[номер], п.SL[номер],
                                 min(л.ink_low, п.ink_low), max(л.ink_high, п.ink_high))
    if сТенью == INF:
        return None
    карман = max(0, сТенью - габарит) / тысячная
    сверх = max(0, карман - часть.dead_zone)
    if пол > часть.dead_zone:
        колено = пол + 60
        if карман <= пол:
            сверх = 0
        elif карман < колено:
            сверх *= (карман - пол) / (колено - пол)
    return -часть.share * сверх * тысячная


# Row body for the guard: from the baseline to the x-height (cap height for
# capitals) with a margin of 5% em up and down
BODY_MARGIN = 0.05


def body_raw(л, п, от, до):
    """Counter clearance in the body of the line (window correction, outside the original rule):
    the guard separates two letters only if they approach between the baseline
    and x-height or cap height. Ascenders and swashes above
    and below the line overlap each other, and designers do not separate them: in
    well-kerned fonts pairs fb, fl, Qg, Qj are zero, but the rule gave
    +40…+130; in script fonts «бд», «вд» deliberately approach (measured
    23.10.2026). A non-letter glyph has no body — counter for all lines (None)"""
    if л.body_hi is None or п.body_hi is None:
        return None
    lo = max(от, min(л.body_lo, п.body_lo))
    hi = min(до, max(л.body_hi, п.body_hi))
    if lo > hi:
        return INF
    m = min(map(sub, п.L[lo:hi + 1], л.R[lo:hi + 1]))
    return л.advance + f32(m) if m != INF else INF


def kernel(л, п, часть, номер, пол, law, upm, обычный, закон=None):
    """Measure core: (value, margin to clearance). `law` — pocket law, already
    calculated for the base body"""
    тысячная = float(upm) / 1000
    k = закон if закон is not None else law_value(*cut_pair(л, п, law), часть, номер, пол, upm)
    if k is None:
        return (0, INT16_MAX)
    от, до = max(л.ink_low, п.ink_low), min(л.ink_high, п.ink_high)
    сырое = л.advance + closest(л.R, п.L, от, до)
    тело = body_raw(л, п, от, до) if getattr(law, "guard_body", False) else None
    тело = сырое if тело is None else тело
    запас = INT16_MAX
    зазор = law.clearance * тысячная
    if сырое != INF:
        if обычный is not None:
            зазор = max(0, min(зазор, обычный / 2))
        if k < 0:
            k = max(k, min(0, зазор - сырое))
        раздвигать = (обычный if обычный is not None else INF) > law.touching * тысячная
        if раздвигать and тело < зазор:
            k = max(k, зазор - тело)
        if раздвигать:
            остаток = сырое + k - зазор
            запас = clamp16(int(max(0, остаток) // 1))
    число = 0 if abs(k) < law.threshold * тысячная else irnd(k)
    if запас != INT16_MAX and сырое != INF:
        запас = clamp16(int(max(0, сырое + float(число) - зазор) // 1))
    return (число, запас)


def clearance_of(law, upm, обычный):
    закон = law.clearance * float(upm) / 1000
    if обычный is None:
        return закон
    return max(0, min(закон, обычный / 2))


class KernContext:
    __slots__ = ("usual_gap", "neutral_pocket")

    def __init__(self, usual_gap_=None, neutral_pocket=0.0):
        self.usual_gap = usual_gap_
        self.neutral_pocket = neutral_pocket


def make_context(master, grid, рост, law, shape_of):
    def форма(код):
        i = master.glyph(код)
        return shape_of(i) if i is not None else None

    обычный = None
    for код in (0x6E, 0x43D, 0x48):
        g = usual_gap(форма(код))
        if g is not None:
            обычный = g
            break
    тысячная = float(master.upm) / 1000
    карманы = []
    for л, п in ((0x48, 0x4F), (0x4F, 0x48), (0x6E, 0x6F), (0x6F, 0x6E),
                 (0x41D, 0x41E), (0x41E, 0x41D), (0x43D, 0x43E), (0x43E, 0x43D)):
        a = форма(л)
        b = форма(п)
        if a is None or b is None:
            continue
        карманы.append(pocket(a, b, law) / тысячная)
    # Pairs quieter than the usual pocket are not kerned. The largest of the samples — as in the
    # rule; the median — a window correction: in uneven display shapes, one
    # sharp O raised the threshold for all pairs (measured: 61.6 with a median of 25),
    # and AT, LT were left without kerning. The median is closer to manual kerning
    # in three fonts with uneven or serif shapes; in even ones — the same
    if not карманы:
        нейтральный = 0.0
    elif getattr(law, "neutral", NEUTRAL_MAX) == NEUTRAL_MEDIAN:
        нейтральный = max(0.0, median(карманы))
    else:
        нейтральный = max(0.0, max(карманы))
    return KernContext(обычный, нейтральный + 5 if нейтральный > 0 else 0)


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
    коды = master.codes_by_glyph
    кандидаты = []
    if names is not None:
        for имя in names:
            i = master.by_name(имя)
            i = -1 if i is None else i
            код = min(коды[i]) if i >= 0 and i in коды else MAXCODE
            кандидаты.append((i, код, имя))
    else:
        for i in range(master.num_glyphs):
            имя = master.name(i)
            if имя == ".notdef":
                continue
            кандидаты.append((i, min(коды[i]) if i in коды else MAXCODE, имя))
        кандидаты.sort(key=lambda к: (к[1], к[2]))
    return кандидаты


def _code_in_name(кусок):
    """Code from a name like «uni0306» or «u1F600», otherwise None"""
    for приставка, длины in (("uni", (4,)), ("u", (4, 5, 6))):
        хвост = кусок[len(приставка):]
        if кусок.startswith(приставка) and len(хвост) in длины:
            try:
                return int(хвост, 16)
            except ValueError:
                return None
    return None


def nontext_glyphs(master):
    """Glyphs that don't stand next to letters in text (`is_nontext`): by
    codes, and for glyphs without a code — by the base name («acutecomb.case»,
    «uni0306.cap»). Their pairs with letters don't occur, and kerning them bloats
    the file and clogs the top of the edits list"""
    коды = master.codes_by_glyph
    вне = set()
    for i, свои in коды.items():
        if свои and all(is_nontext(к) for к in свои):
            вне.add(master.name(i))
    for i in range(master.num_glyphs):
        if i in коды:
            continue
        имя = master.name(i)
        куски = [к for к in имя.split(".")[0].split("_") if к]
        if куски and all(к in вне or is_nontext(_code_in_name(к) or -1) for к in куски):
            вне.add(имя)
    return вне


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
    рост = x_height_of(master, getattr(law, "robust_heights", False))
    вне = nontext_glyphs(master) if getattr(law, "skip_nontext", False) else ()
    вышло = []
    for i, _, имя in _candidates(master, None):
        if имя in вне:
            continue
        g = master.glyphs[i]
        if make_shape(g.edges, g.advance, grid, рост, law, slant_for(master, law)) is not None:
            вышло.append(имя)
    return вышло


def _row(grid, y):
    return int((y - grid.low) / grid.step)


def _letter_case(master, код, имя):
    """Letter case: “lower”, “upper” or None (not a letter or a letter with
    accents: designers space out its accent collision — ďb, fì, ąj) —
    by code, for a glyph without a code — by the base name"""
    if код == MAXCODE:
        коды = master.codes_by_glyph
        куски = [к for к in имя.split(".")[0].split("_") if к]
        if not куски:
            return None
        i = master.by_name(куски[0])
        код = min(коды[i]) if i is not None and i in коды else _code_in_name(куски[0])
        if код is None:
            return None
    if not is_letter(код):
        return None
    основа = base_code(код)
    if основа is not None and основа != код:
        return None
    return "lower" if is_lowercase(код) else "upper"


def _lower_letter(master, код, имя):
    """Lowercase letter: by code, for a glyph without a code — by the base name
    («f.ss01», «f_f»)"""
    if код != MAXCODE:
        return is_letter(код) and is_lowercase(код)
    коды = master.codes_by_glyph
    куски = [к for к in имя.split(".")[0].split("_") if к]
    for к in куски:
        i = master.by_name(к)
        к_код = min(коды[i]) if i is not None and i in коды else _code_in_name(к)
        if к_код is None or not (is_letter(к_код) and is_lowercase(к_код)):
            return False
    return bool(куски)


def make_matrix(master, law, names=None, progress=None):
    """Matrix of all pairs of a master. `names` — a shared
    list of glyphs for all masters; a glyph without a shape on this master — empty"""
    grid = Grid(master.upm)
    рост = x_height_of(master, getattr(law, "robust_heights", False))
    кандидаты = _candidates(master, names)
    кэш = {}
    наклон = slant_for(master, law)
    _, капитель_тела, рост_тела = heights(master, getattr(law, "robust_heights", False))

    def форма_глифа(i):
        if i not in кэш:
            g = master.glyphs[i]
            кэш[i] = make_shape(g.edges, g.advance, grid, рост, law, наклон)
        return кэш[i]

    формы = [форма_глифа(i) if i >= 0 else None for i, _, _ in кандидаты]
    if names is not None:
        образец = next((ф for ф in формы if ф is not None), None)
        if образец is not None:
            формы = [ф if ф is not None else empty_shape(образец) for ф in формы]

    имена, глифы, скодом, коды, знаки, цифры = [], [], [], [], [], []
    for (i, код, имя), форма in zip(кандидаты, формы):
        if форма is None:
            continue
        имена.append(имя)
        глифы.append(i)
        скодом.append(код != MAXCODE)
        коды.append(код)
        знаки.append(форма)
        if getattr(law, "lower_overhang", False):
            форма.lower = _lower_letter(master, код, имя)
        if getattr(law, "guard_body", False):
            регистр = _letter_case(master, код, имя)
            if регистр is not None:
                верх_тела = рост_тела if регистр == "lower" else капитель_тела
                форма.body_lo = _row(grid, -BODY_MARGIN * master.upm)
                форма.body_hi = _row(grid, верх_тела + BODY_MARGIN * master.upm)
        цифра = код != MAXCODE and is_number_code(код)
        цифры.append(цифра or is_digit_name(имя))
    n = len(знаки)
    if n == 0:
        return KernMatrix([], [], [], [])

    наклоны = law.slopes
    части = []
    for вид in KINDS:
        часть = law.part(вид)
        части.append((часть, наклоны.index(часть.slope)))
    свойства = make_context(master, grid, рост, law, форма_глифа)
    полы = [floor_of(вид, свойства.neutral_pocket) for вид in KINDS]
    upm = master.upm

    # accented glyph whose body in the line is the same as the base,
    # kerned by the base's law with a correction for the body's position
    индекс = {}
    for j, имя in enumerate(имена):
        индекс.setdefault(имя, j)
    _, капитель, рост_букв = heights(master, getattr(law, "robust_heights", False))
    тела = [-1] * n
    поправки = [0.0] * (n * 2)
    for i in range(n):
        if коды[i] == MAXCODE or глифы[i] < 0:
            continue
        т = base_body(коды[i], глифы[i], master, рост_букв, max(капитель, рост_букв + 1), SpacingRule())
        if т is None:
            continue
        j = индекс.get(master.name(т[0]))
        if j is None or j == i:
            continue
        тела[i] = j
        поправки[i * 2] = (знаки[j].advance - т[2][1]) - (знаки[i].advance - т[1][1])
        поправки[i * 2 + 1] = т[2][0] - т[1][0]

    обычный = свойства.usual_gap
    значения, сторож = _pairs(знаки, цифры, тела, поправки, части, полы, law, upm, обычный, progress)
    _number_marks(значения, сторож, n, знаки, коды, цифры, master, рост, law)
    зазор = clearance_of(law, upm, обычный)
    столкновения = number_separators(значения, сторож, n, знаки, коды, цифры, зазор,
                                     getattr(law, "figures", FIGURES_RULE))
    if getattr(law, "marks_apart", False):
        marks_apart(значения, сторож, n, знаки, зазор, law.threshold * float(upm) / 1000)
    if getattr(law, "enclosure", False):
        stop_enclosure(значения, сторож, n, знаки, _row(grid, 0), _row(grid, капитель_тела), upm,
                       law.threshold * float(upm) / 1000)
    return KernMatrix(имена, скодом, цифры, значения, сторож, зазор,
                      [(имена[a], имена[b], имена[c], г) for a, b, c, г in столкновения])


_F32 = Struct("f")


def _pairs(знаки, цифры, тела, поправки, части, полы, law, upm, обычный, progress=None):
    """All pairs of the matrix: `kernel` and `law_value`, unrolled into one loop.

    The numbers are the same as `kernel` pair by pair (guard —
    `test_kerning.FastLoopTest`): actions and their order are repeated verbatim,
    only function calls and attribute lookups are removed — on a font of two
    thousand glyphs this is four million pairs"""
    n = len(знаки)
    значения = [0] * (n * n)
    сторож = [INT16_MAX] * (n * n)
    тысячная = float(upm) / 1000
    зазор = law.clearance * тысячная
    if обычный is not None:
        зазор = max(0, min(зазор, обычный / 2))
    раздвигать = (обычный if обычный is not None else INF) > law.touching * тысячная
    порог = law.threshold * тысячная
    pack, unpack = _F32.pack, _F32.unpack
    род = [[pair_kind(a, b) for b in KINDS] for a in KINDS]
    законы = [(ч.share, ч.dead_zone, номер) for ч, номер in части]
    формы = [(ф.kind, ф.ink_low, ф.ink_high, ф.L, ф.SL, ф.left) for ф in знаки]
    строчные = [ф.lower for ф in знаки] if getattr(law, "lower_overhang", False) else None
    по_телу = bool(getattr(law, "guard_body", False))
    тела_строки = [(ф.body_lo, ф.body_hi) for ф in знаки]
    законы_основ = {}
    # proportional figures are kerned among themselves (window correction, outside
    # the original rule: there, figure pairs are never kerned — figures are considered
    # tabular); tabular (same width) — still no
    снизу = bool(getattr(law, "below_cut", False))
    цифры_вместе = bool(getattr(law, "figure_pairs", False)) \
        and len({знаки[i].advance for i in range(n) if цифры[i]}) > 1
    for л in range(n):
        if progress and л % 32 == 0:
            progress(л, n)
        фл = знаки[л]
        цифра_л = цифры[л] and not цифры_вместе
        вид_л = фл.kind
        род_л = род[вид_л]
        тело_л = тела[л]
        низ_л, верх_л = фл.ink_low, фл.ink_high
        R_л, SR_л = фл.R, фл.SR
        ширина = фл.advance
        габарит_л = ширина - фл.right
        срезать = строчные is not None and строчные[л]
        тело_lo_л, тело_hi_л = фл.body_lo, фл.body_hi
        строка = л * n
        for п in range(n):
            if цифра_л and цифры[п]:
                continue
            вид_п, низ_п, верх_п, L_п, SL_п, левый_п = формы[п]
            вид_пары = род_л[вид_п]
            тело_п = тела[п]
            k = None
            if тело_л >= 0 or тело_п >= 0:
                # accented glyph — by the base's law; the law of the base pair
                # one for all its accented glyphs — calculated once
                а = тело_л if тело_л >= 0 else л
                б = тело_п if тело_п >= 0 else п
                ключ = а * n + б
                if ключ in законы_основ:
                    k = законы_основ[ключ]
                else:
                    вид = род[знаки[а].kind][знаки[б].kind]
                    частьО, номерО = части[вид]
                    k = law_value(*cut_pair(знаки[а], знаки[б], law), частьО, номерО, полы[вид], upm)
                    законы_основ[ключ] = k
                if k is not None:
                    k = k + поправки[л * 2] + поправки[п * 2 + 1]
            if k is None and снизу and needs_below_cut(фл, знаки[п], law):
                # descenders below the neighbor's bottom (`below_cut`) — the common way
                часть, номерЧ = части[вид_пары]
                k = law_value(*cut_pair(фл, знаки[п], law), часть, номерЧ, полы[вид_пары], upm)
                if k is None:
                    continue
            if k is None:
                # pocket law (`law_value`)
                доля, мёртвая, номер = законы[вид_пары]
                SR, габарит, верх = SR_л[номер], габарит_л, верх_л
                SL, левый, верхП = SL_п[номер], левый_п, верх_п
                if срезать and строчные[п]:
                    # lowercase tail over lowercase (`overhang_cut`, `overhang_cut_right`)
                    if верх_л > верх_п + OVERHANG_ROWS:
                        ф = overhang_cut(фл, знаки[п], law)
                        SR, габарит, верх = ф.SR[номер], ширина - ф.right, ф.ink_high
                    elif верх_п > верх_л + OVERHANG_ROWS:
                        ф = overhang_cut_right(фл, знаки[п], law)
                        SL, левый, верхП = ф.SL[номер], ф.left, ф.ink_high
                от = низ_л if низ_л < низ_п else низ_п
                до = верх if верх > верхП else верхП
                m = min(map(sub, SL[от:до + 1], SR[от:до + 1]))
                if m == INF:
                    k = None
                else:
                    сТенью = ширина + unpack(pack(m))[0]
                    карман = max(0, сТенью - (габарит + левый)) / тысячная
                    сверх = max(0, карман - мёртвая)
                    пол = полы[вид_пары]
                    if пол > мёртвая:
                        колено = пол + 60
                        if карман <= пол:
                            сверх = 0
                        elif карман < колено:
                            сверх *= (карман - пол) / (колено - пол)
                    k = -доля * сверх * тысячная
            if k is None:
                continue
            # clearance guard (`kernel`)
            от = низ_л if низ_л > низ_п else низ_п
            до = верх_л if верх_л < верх_п else верх_п
            if от <= до:
                m = min(map(sub, L_п[от:до + 1], R_л[от:до + 1]))
                сырое = ширина + unpack(pack(m))[0] if m != INF else INF
            else:
                сырое = INF
            тело = сырое
            if по_телу and тело_hi_л is not None and тела_строки[п][1] is not None:
                # guard — only for collision in the line body (`body_raw`)
                lo_п, hi_п = тела_строки[п]
                lo = max(от, min(тело_lo_л, lo_п))
                hi = min(до, max(тело_hi_л, hi_п))
                if lo > hi:
                    тело = INF
                else:
                    m = min(map(sub, L_п[lo:hi + 1], R_л[lo:hi + 1]))
                    тело = ширина + unpack(pack(m))[0] if m != INF else INF
            запас = INT16_MAX
            if сырое != INF:
                if k < 0:
                    k = max(k, min(0, зазор - сырое))
                if раздвигать and тело < зазор:
                    k = max(k, зазор - тело)
            число = 0 if abs(k) < порог else irnd(k)
            if раздвигать and сырое != INF:
                запас = clamp16(int(max(0, сырое + k - зазор) // 1))
                if запас != INT16_MAX:
                    запас = clamp16(int(max(0, сырое + float(число) - зазор) // 1))
            значения[строка + п] = clamp16(число)
            сторож[строка + п] = запас
    return значения, сторож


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
    значения, запасы = matrix.values, matrix.slack
    for i, v in enumerate(значения):
        if not v:
            continue
        if round_to > 1:
            v = -((-v) // round_to) * round_to
        if max_tight and v < -max_tight:
            v = -max_tight
        if max_loose and v > max_loose:
            v = max_loose
            if запасы:
                запасы[i] = 0
        значения[i] = clamp16(v)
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


def number_separators(значения, запасы, n, знаки, коды, цифры, зазор, mode=FIGURES_RULE):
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
    цифрыИ = [i for i in range(n) if цифры[i]]
    знакиИ = [i for i in range(n) if коды[i] in NUMBER_SEPARATORS]
    if not цифрыИ or not знакиИ:
        return []
    сырые = {}

    def сырое(a, b):
        к = a * n + b
        if к not in сырые:
            сырые[к] = raw_gap(знаки[a], знаки[b])
        return сырые[к]

    for р in знакиИ:
        if mode == FIGURES_OFF:
            for ц in цифрыИ:
                for к in (ц * n + р, р * n + ц):
                    значения[к] = 0
            continue
        if mode != FIGURES_SAFE:
            continue
        for ц in цифрыИ:
            if значения[р * n + ц] < 0:
                значения[р * n + ц] = 0
        ширина = знаки[р].advance
        for фаза in (0, 1):
            for л in цифрыИ:
                for п in цифрыИ:
                    г = сырое(л, п)
                    if г is None:
                        continue
                    кл, кп = л * n + р, р * n + п
                    нехватка = max(0.0, зазор - г) - (ширина + значения[кл] + значения[кп])
                    if нехватка <= 0:
                        continue
                    к = кп if фаза == 0 else кл
                    новое = min(0, значения[к] + int(math.ceil(нехватка)))
                    if новое > значения[к]:
                        значения[к] = новое
    # reserve to the guard — zero for all pairs of figures with these signs: the class is not
    # allowed to tighten them more (otherwise class assembly returned «7,» to
    # −166 at −130 by measurement); edited without the mode — never happens
    if mode in (FIGURES_SAFE, FIGURES_OFF):
        for р in знакиИ:
            for ц in цифрыИ:
                запасы[ц * n + р] = 0
                запасы[р * n + ц] = 0

    вышло = []
    for р in знакиИ:
        ширина = знаки[р].advance
        for л in цифрыИ:
            for п in цифрыИ:
                г = сырое(л, п)
                if г is None:
                    continue
                глубина = зазор - (г + ширина + значения[л * n + р] + значения[р * n + п])
                if глубина > 0:
                    вышло.append((л, р, п, глубина))
    вышло.sort(key=lambda с: -с[3])
    return вышло


def marks_apart(значения, запасы, n, знаки, зазор, порог):
    """Punctuation at different heights — quote and comma, hyphen and
    period — don't overlap: a window correction, outside the original
    rule. Such a pair has no common heights, the clearance guard doesn't see it, and
    the pocket law pulls it until the shadow hits: in the test font «',» is
    −192, the comma tucks under the quote. Text fonts keep between them
    37–85 per thousand em. Here the pair comes no closer than the clearance between the ink
    bounding boxes horizontally; it doesn't push apart. Letters are not touched:
    a quote over «l» is a matter of taste, good fonts vary"""
    метки = [i for i in range(n) if знаки[i].kind != LETTER]
    for л in метки:
        фл = знаки[л]
        for п in метки:
            фп = знаки[п]
            if raw_gap(фл, фп) is not None:
                continue
            к = л * n + п
            габарит = фл.advance - фл.right + фп.left
            предел = min(0.0, зазор - габарит)
            v = значения[к]
            if v < предел:
                v = int(math.ceil(предел))
                if abs(v) < порог:
                    v = 0
                значения[к] = v
            if v < 0:
                # the class is not allowed to tighten the pair more
                запасы[к] = clamp16(int(max(0, габарит + v - зазор) // 1))


# «overhang» clearance: the neighbor's ink goes beyond the glyph's edge by less than 2%
# em — not the span (rough contours, serif touches)
ENCLOSURE_GAP = 0.02


def _enclosure_rows(ф, от, до):
    """The glyph's edges in the line body and what's above and below each line: for the right
    edge — the smaller of the maxima above and below (how far the glyph embraces the line
    from both sides), for the left — the larger of the minima"""
    R = ф.R[от:до + 1]
    L = ф.L[от:до + 1]
    k = len(R)
    обнимает = [-INF] * k
    выше = -INF
    for r in range(k - 1, -1, -1):
        обнимает[r] = выше
        if R[r] > выше:
            выше = R[r]
    ниже = -INF
    for r in range(k):
        if ниже < обнимает[r]:
            обнимает[r] = ниже
        if R[r] > ниже:
            ниже = R[r]
    обнят = [INF] * k
    выше = INF
    for r in range(k - 1, -1, -1):
        обнят[r] = выше
        if L[r] < выше:
            выше = L[r]
    ниже = INF
    for r in range(k):
        if ниже > обнят[r]:
            обнят[r] = ниже
        if L[r] < ниже:
            ниже = L[r]
    return R, L, обнимает, обнят


def stop_enclosure(значения, запасы, n, знаки, от, до, upm, порог):
    """Stop “enclosure” (window correction, outside the original rule; axiom L-14 in
    N. Willis's dissertation): kerning does not push a glyph so that part of it
    is trapped by the neighbor's ink both above and below within the line body —
    hyphen in the fork of k, x, Ж, bracket at J. Clearance guard does not see this:
    in one line the ink does not converge. Pair weakens exactly to the boundary where
    there is no enclosure, does not push apart. Test on 56 fonts 24.10.2026:
    pairs with enclosure 3,899 → 1,338 (remainder — in the outline and sidebearings of the glyphs themselves),
    evenness of white in frequent pairs does not change"""
    if до < от:
        return
    зазор = ENCLOSURE_GAP * upm
    края = [_enclosure_rows(ф, от, до) for ф in знаки]
    # rough boundaries so as not to measure pairs where there can be no embrace
    макс_обнимает = [max(к[2]) for к in края]
    макс_R = [max(к[0]) for к in края]
    мин_L = [min(к[1]) for к in края]
    мин_обнят = [min(к[3]) for к in края]
    далеко = 0.1 * upm
    for л in range(n):
        R_л, _, обнимает_л, _ = края[л]
        if макс_R[л] == -INF:
            continue
        ширина = знаки[л].advance
        строка = л * n
        for п in range(n):
            к = строка + п
            v = значения[к]
            if v >= 0:
                continue
            _, L_п, _, обнят_п = края[п]
            грубо = max(макс_обнимает[л] - мин_L[п], макс_R[л] - мин_обнят[п]) - зазор - ширина
            if грубо < v - далеко:
                continue
            граница = -INF
            for a, b in zip(обнимает_л, L_п):
                if a - b > граница:
                    граница = a - b
            for a, b in zip(R_л, обнят_п):
                if a - b > граница:
                    граница = a - b
            if граница == -INF:
                continue
            предел = граница - зазор - ширина
            if v < предел:
                v = min(0, int(math.ceil(предел)))
                if abs(v) < порог:
                    v = 0
                значения[к] = v
            if v < 0:
                # a class may not push a pair back into an embrace
                запасы[к] = min(запасы[к], clamp16(int(max(0.0, v - предел) // 1)))


def _number_marks(значения, запасы, n, знаки, коды, цифры, master, рост, law):
    """Pairs “figure + sign” and “sign + figure”"""
    эталон = next((master.glyph(к) for к in (0x6E, 0x43D, 0x48) if master.glyph(к) is not None), None)
    if эталон is None:
        return
    поля = stem_sides(master, эталон, рост / 2)
    if поля is None:
        return
    просвет = поля[0] + поля[1]
    if not просвет > 0:
        return
    тысячная = float(master.upm) / 1000
    зазор = law.clearance * тысячная
    цифрыИ = [i for i in range(n) if цифры[i]]
    знакиИ = [i for i in range(n) if коды[i] in NUMBER_LIMITS]

    def подтянуть(л, п, предел):
        сырое = raw_gap(знаки[л], знаки[п])
        сырое = INF if сырое is None else сырое
        пара = сырое if сырое != INF else знаки[л].advance - знаки[л].right + знаки[п].left
        было = float(значения[л * n + п])
        if not (пара + было) / просвет > предел:
            return
        k = предел * просвет - пара
        k = max(k, было - 1.5 * просвет)
        if сырое != INF:
            k = max(k, min(было, зазор - сырое))
        if not k < было:
            return
        число = irnd(k)
        значения[л * n + п] = clamp16(число)
        if сырое != INF:
            запасы[л * n + п] = clamp16(int(max(0, сырое + float(число) - зазор) // 1))

    for ц in цифрыИ:
        for з in знакиИ:
            предел = NUMBER_LIMITS[коды[з]]
            подтянуть(ц, з, предел[1])
            подтянуть(з, ц, предел[0])


# ── classes by values ──

def _clusters(ряды, n, допуск, бюджет, тихо, предел, progress=None):
    """Greedy class assembly in font order:
    a glyph goes to the sample with which it has the fewest pairs differing
    by more than the tolerance, if there are no more than the budget; otherwise — a new class.

    Counting differing pairs — in chunks, with Python built-ins, and
    columns where rows differ go first: the count reaches the threshold
    sooner and breaks. The answer doesn't change — the one with fewer strangers
    below the threshold is counted in full. `progress(glyph, n)` — progress (will throw
    an exception — assembly will stop)"""
    класс = [-1] * n
    представители = []
    if n == 0:
        return класс, представители
    длина = len(ряды[0])
    ненули = [len(столбец) - столбец.count(0) for столбец in zip(*ряды)]
    порядок = sorted(range(длина), key=lambda j: -ненули[j])
    if длина > 1:
        взять = itemgetter(*порядок)
        ряды = [взять(р) for р in ряды]
    свои = frozenset(range(-допуск, допуск + 1)).__contains__
    куски = [(a, min(a + _CHUNK, длина)) for a in range(0, длина, _CHUNK)]
    for знак in range(n):
        if progress is not None and знак % 64 == 0:
            progress(знак, n)
        ряд = ряды[знак]
        if max(ряд) < тихо and min(ряд) > -тихо:
            continue
        полно = len(представители) >= предел
        нашёлся = -1
        лучше = (1 << 62) if полно else бюджет + 1
        for номер, образец in enumerate(представители):
            база = ряды[образец]
            чужих = 0
            for a, b in куски:
                чужих += (b - a) - sum(map(свои, map(sub, ряд[a:b], база[a:b])))
                if чужих >= лучше:
                    break
            if чужих < лучше:
                нашёлся = номер
                лучше = чужих
                if чужих == 0:
                    break
        if нашёлся < 0:
            нашёлся = len(представители)
            представители.append(знак)
        класс[знак] = нашёлся
    return класс, представители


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


def group_by_values(матрицы, тихо, допуск, бюджет, progress=None):
    м = матрицы[0]
    n = м.n
    ряды = [[] for _ in range(n)]
    столбцы = [[] for _ in range(n)]
    for матрица in матрицы:
        v = матрица.values
        for л in range(n):
            ряды[л].extend(v[л * n:(л + 1) * n])
        for п in range(n):
            столбцы[п].extend(v[п::n])
    τ = max(1, допуск)
    левые = _clusters(ряды, n, τ, бюджет, тихо, CLASS_LIMIT, progress)
    правые = _clusters(столбцы, n, τ, бюджет, тихо, CLASS_LIMIT, progress)

    def собрать(к):
        класс, представители = к
        классы, состав, образцы = {}, {}, {}
        for номер, представитель in enumerate(представители):
            образцы[номер] = м.names[представитель]
        for знак in range(n):
            if класс[знак] >= 0:
                классы[м.names[знак]] = класс[знак]
                состав.setdefault(класс[знак], []).append(м.names[знак])
        return классы, состав, образцы

    л = собрать(левые)
    п = собрать(правые)
    return KernGroups(л[0], п[0], л[1], п[1], л[2], п[2])


class _Compression:
    __slots__ = ("groups", "left_index", "right_index", "values", "exceptions")


def compress(матрицы, тихо, видно, бюджет, progress=None):
    """Compression into classes — shared by all masters, values per master:
    class value — the median of its pairs on this master"""
    м = матрицы[0]
    n = м.n
    классы = group_by_values(матрицы, тихо, видно - 1, бюджет, progress)
    номерЛ = [классы.left_class.get(имя, -1) for имя in м.names]
    номерП = [классы.right_class.get(имя, -1) for имя in м.names]
    L, R = классы.left_count, классы.right_count
    составЛ = [[] for _ in range(L)]
    составП = [[] for _ in range(R)]
    for i in range(n):
        if номерЛ[i] >= 0:
            составЛ[номерЛ[i]].append(i)
        if номерП[i] >= 0:
            составП[номерП[i]].append(i)
    значения = []
    for мат in матрицы:
        v = мат.values
        ряд_значений = [0] * (L * R)
        for a in range(L):
            строки = [л * n for л in составЛ[a]]
            for b in range(R):
                столбцы = составП[b]
                ряд = sorted(v[с + п] for с in строки for п in столбцы)
                мед = ряд[len(ряд) // 2]
                ряд_значений[a * R + b] = мед if abs(мед) >= тихо else 0
        значения.append(ряд_значений)
    # pair fell out of the class on at least one master by the write precision
    свои = frozenset(range(-(видно - 1), видно)).__contains__
    нули = [0] * n
    ряды_классов = [[[зн[a * R + нп] if нп >= 0 else 0 for нп in номерП] for a in range(L)]
                    for зн in значения]
    исключений = 0
    for л in range(n):
        нл = номерЛ[л]
        годны = None
        for w, мат in enumerate(матрицы):
            классы_ряда = ряды_классов[w][нл] if нл >= 0 else нули
            ряд = map(свои, map(sub, мат.values[л * n:(л + 1) * n], классы_ряда))
            годны = list(ряд) if годны is None else list(map(and_, годны, ряд))
        исключений += n - sum(годны)
    с = _Compression()
    с.groups, с.left_index, с.right_index, с.values, с.exceptions = классы, номерЛ, номерП, значения, исключений
    return с


def named_pair(values, classes, slack, half_clearance, digits, coded, видно):
    """Whether a pair is written by name and how important: (tier, weight) or None"""
    нули = False
    сжата = False
    отход = 0
    for w in range(len(values)):
        if digits and classes[w] != 0:
            нули = True
        if slack[w] < INT16_MAX and classes[w] < values[w] - slack[w] - half_clearance[w]:
            сжата = True
        отход = max(отход, abs(values[w] - classes[w]))
    if not (нули or сжата or отход >= видно):
        return None
    return (-1 if нули or сжата else (0 if coded else 1), отход)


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
        своё = self.pairs.get(left + "|" + right)
        if своё is not None:
            return своё[w]
        л = self.left_class.get(left)
        п = self.right_class.get(right)
        if л is None or п is None:
            return 0
        ячейка = self.cells.get(л << 16 | п)
        return ячейка[w] if ячейка is not None else 0


def plan_variable(матрицы, веса, upm, rule=None, reserved=0, progress=None):
    """Classes for all masters and values per master.
    `progress(text)` — progress (will throw an exception — calculation will stop)"""
    rule = rule or KernRule()
    м = матрицы[0]
    if any(мат.names != м.names for мат in матрицы):
        raise ValueError("the masters have different glyph sets — kerning cannot be combined across them")
    n, W = м.n, len(матрицы)
    кегль = float(upm)

    def единицы(тысячные):
        return max(1, irnd(тысячные * кегль / 1000))

    тихо = единицы(rule.threshold)
    выбор = None
    точность = rule.visible
    for ступень in rule.steps():
        точность = max(rule.visible, ступень[0])
        def ход(знак, всего, точность=точность):
            progress("kerning: classes, precision %g — glyph %d of %d" % (точность, знак, всего))

        вариант = compress(матрицы, тихо, единицы(точность), max(4, n * W // ступень[1]),
                           ход if progress is not None else None)
        выбор = вариант
        if вариант.exceptions + reserved <= rule.limit:
            break
    if выбор is None or n == 0:
        return KernPlanVariable(веса, {}, {}, {}, {}, точность, 0)
    видно = единицы(точность)
    R = выбор.groups.right_count
    номерЛ, номерП, зн = выбор.left_index, выбор.right_index, выбор.values
    полузазоров = [int((мат.clearance / 2) // 1) for мат in матрицы]
    исключения = []
    for л in range(n):
        if progress is not None and л % 64 == 0:
            progress("kerning: glyph pairs — glyph %d of %d" % (л, n))
        нл = номерЛ[л]
        for п in range(n):
            нп = номерП[п]
            к = л * n + п
            числа = [мат.values[к] for мат in матрицы]
            классы = [зн[w][нл * R + нп] if нл >= 0 and нп >= 0 else 0 for w in range(W)]
            важность = named_pair(числа, классы, [мат.slack[к] for мат in матрицы], полузазоров,
                                  м.digits[л] and м.digits[п], м.coded[л] and м.coded[п], видно)
            if важность is None:
                continue
            исключения.append((м.names[л] + "|" + м.names[п], числа, важность[0], важность[1]))
    исключения.sort(key=lambda и: (и[2], -и[3], и[0]))
    неприкосновенных = 0
    for и in исключения:
        if и[2] >= 0:
            break
        неприкосновенных += 1
    места = max(неприкосновенных, rule.limit - reserved)
    усечено = max(0, len(исключения) - места)
    пары = {и[0]: и[1] for и in исключения[:места]}
    ячейки = {}
    for a in range(выбор.groups.left_count):
        for b in range(R):
            числа = [зн[w][a * R + b] for w in range(W)]
            if any(ч != 0 for ч in числа):
                ячейки[a << 16 | b] = числа
    return KernPlanVariable(веса, выбор.groups.left_class, выбор.groups.right_class, ячейки, пары,
                            точность, усечено, выбор.groups.left_members, выбор.groups.right_members)


def _pair_keys(names, only):
    """Name pairs: all n×n or, with `only`, — at least one from `only`"""
    if not only:
        for л in names:
            for п in names:
                yield л, п
        return
    свои = [п for п in names if п in only]
    for л in names:
        for п in (names if л in only else свои):
            yield л, п


def _glyph_pairs(кандидаты, limit):
    кандидаты.sort()
    усечено = 0
    if limit and len(кандидаты) > limit:
        усечено = len(кандидаты) - limit
        кандидаты = кандидаты[:limit]
    return {ключ: числа for _, _, ключ, числа in кандидаты}, усечено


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
    кандидаты = []
    for л, п in _pair_keys(names, only):
        числа = [plan.value(л, п, w) for w in range(W)]
        if not any(числа) or covered(л, п):
            continue
        ярус = 0 if coded.get(л) and coded.get(п) else 1
        кандидаты.append((ярус, -max(abs(x) for x in числа), л + "|" + п, числа))
    return _glyph_pairs(кандидаты, limit)


def replace_pairs(plan, names, coded, old_value, only, limit=None):
    """Pairs for “replace” for selected glyphs: each pair with at least one
    from `only`, where the calculation differs from what's in the font, —
    as a glyph pair with the calculation's values (and with zero if the calculation removes the pair:
    so zero overrides the old classes). The rest of the kerning is left alone.

    `old_value(left, right, w)` — the pair's value in the font on master w.
    Answer — as in `merge_pairs`; pairs with the largest difference are more important"""
    W = len(plan.weights)
    кандидаты = []
    for л, п in _pair_keys(names, only):
        числа = [plan.value(л, п, w) for w in range(W)]
        было = [old_value(л, п, w) for w in range(W)]
        if числа == было:
            continue
        ярус = 0 if coded.get(л) and coded.get(п) else 1
        разница = max(abs(a - b) for a, b in zip(числа, было))
        кандидаты.append((ярус, -разница, л + "|" + п, числа))
    return _glyph_pairs(кандидаты, limit)


def with_overrides(plan, overrides):
    """Plan with manually set pairs on top (`{“left|right”: [numbers]}`) —
    a pair captured in the window this way is written with the previous number"""
    if not overrides:
        return plan
    пары = dict(plan.pairs)
    пары.update(overrides)
    вышло = KernPlanVariable(plan.weights, plan.left_class, plan.right_class, plan.cells, пары,
                             plan.precision, plan.truncated, plan.left_members, plan.right_members)
    вышло.kept_pairs = plan.kept_pairs
    return вышло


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

    def без(состав, классы):
        члены = {н: [з for з in знаки if з not in kept] for н, знаки in состав.items()}
        члены = {н: з for н, з in члены.items() if з}
        return члены, {з: н for з, н in классы.items() if з not in kept and н in члены}

    левые, по_левым = без(plan.left_members, plan.left_class)
    правые, по_правым = без(plan.right_members, plan.right_class)
    ячейки = {к: ч for к, ч in plan.cells.items() if к >> 16 in левые and к & 0xFFFF in правые}
    пары = {к: ч for к, ч in plan.pairs.items() if not kept.intersection(к.split("|"))}
    прежние = {}
    for знак in sorted(kept):
        for сосед in names:
            for л, п in ((знак, сосед), (сосед, знак)):
                ключ = л + "|" + п
                if ключ in прежние:
                    continue
                числа = [old[w].value(л, п) for w in range(W)]
                if any(числа):
                    прежние[ключ] = числа
    пары.update(прежние)
    вышло = KernPlanVariable(plan.weights, по_левым, по_правым, ячейки, пары, plan.precision,
                             plan.truncated, левые, правые)
    вышло.kept_pairs = len(прежние)
    return вышло


def estimate_size(plan):
    """Roughly how much kerning for one master will take in the file, bytes: glyph
    pairs ~3 bytes, class cell ~2 (measured from exports of three fonts
    with 180–2800 glyphs, 22.10.2026)"""
    return 2000 + 3 * len(plan.pairs) + 2 * len(plan.left_members) * len(plan.right_members)


def class_names(plan, taken=()):
    """Class names — by the first glyph: “L_A”, “R_O”; occupied class names
    in the font are avoided"""
    def назвать(состав, приставка):
        имена, занято = {}, set(taken)
        for номер, знаки in sorted(состав.items()):
            имя = приставка + (знаки[0] if знаки else str(номер))
            основа, k = имя, 2
            while имя in занято:
                имя = "%s_%d" % (основа, k)
                k += 1
            занято.add(имя)
            имена[номер] = имя
        return имена
    return назвать(plan.left_members, "L_"), назвать(plan.right_members, "R_")
