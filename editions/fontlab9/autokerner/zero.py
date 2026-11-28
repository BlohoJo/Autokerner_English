"""Spacing from scratch: font without its own spacing and density by shape.

The normal rule aligns a spaced font: the white reference is the median
white of the font itself. If there are no sidebearings (all zeros) or all glyphs have the same
sidebearings (as the editor sets when drawing), there is no reference: the rule would leave
everything as is. Then the reference is taken differently (`spacing._zero_targets`):

1. from sample glyphs (`hand_spaced`): if the designer has spaced by eye
   a few glyphs (n and o, H and O…), the rest are set by them, and the other
   group — with the same correction to the guess;
2. otherwise guessed by shape (`guess`): for capitals and lowercase separately
   the average of three estimates — by the gap between H stems, by four glyphs
   H, O, n, o and by all glyphs of the group with setting features (weight,
   width, pattern). Each errs in its own way: when one misses
   (unusual H, stripes, hatching), the other two pull it out.

The guess numbers (`zero_model`) were fitted on 25.10.2026 on 4,095 libre
fonts and 139 professional styles. Median error
of the reference on validation, where families with a common name prefix do not fall into both
fitting and validation: 10.2/9.6 % (capitals/lowercase; single H — 10.9/9.2),
for fonts with unusual H — 24.8/23.6 % (single H — 29.7/30.8), for 139
professional — 5.9/6.0 %. Samples n and o, spaced by the designer,
give 6.9/4.2 %. More accurately by shape cannot be guessed:
fonts with nearly identical shape are spaced by designers 50 % differently.
The window sets density also by number — average white at H side, 1/1000 em."""
import math

from .geometry import contours_rect, median
from .zero_model import MODEL

UNSPACED_ZERO = 0.6    # share of glyphs with zero sidebearings at which the font is considered unspaced
UNSPACED_SAME = 0.9    # share of glyphs with identical non-zero sidebearings (as set by an editor or generator)
UNSPACED_EQUAL = 1.0   # sidebearings are "the same" if they differ by no more than this many 1/1000 em
GRID_MIN = 0.02        # pixel font grid step — from this many shares of the em


def _rows(edges, y0, y1, n):
    """Ink by rows: [(y, [(x0, x1), ...])] by the nonzero winding rule"""
    res = []
    for k in range(n):
        y = y0 + (k + 0.5) * (y1 - y0) / n
        intersections = []
        for bottom_layout, top_y, ax, ay, bx, by in edges:
            if bottom_layout <= y < top_y:
                intersections.append((ax + (bx - ax) * (y - ay) / (by - ay), 1 if by > ay else -1))
        intersections.sort()
        segments_list, exchange, start_time = [], 0, None
        for x, d in intersections:
            prev_val = exchange
            exchange += d
            if prev_val == 0 and exchange != 0:
                start_time = x
            elif prev_val != 0 and exchange == 0 and start_time is not None:
                segments_list.append((start_time, x))
                start_time = None
        res.append((y, segments_list))
    return res


# ── letter shapes for guessing the density ──

NR = 64  # rows per group height when measuring a glyph
CAPS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SMALL = "abcdefghijklmnopqrstuvwxyz"
# Cyrillic of the same outline — if the Latin letter is not in the font
TWINS = {"A": 0x410, "B": 0x412, "C": 0x421, "E": 0x415, "H": 0x41D, "K": 0x41A, "M": 0x41C, "O": 0x41E,
         "P": 0x420, "T": 0x422, "X": 0x425, "a": 0x430, "c": 0x441, "e": 0x435, "o": 0x43E, "p": 0x440,
         "x": 0x445, "y": 0x443, "n": 0x43F}


def letter_shape(glyph, h):
    """The shape of the letter in the 0..h band, as shares of h. By the middle half of the height:
    the counter of the line (white between its extreme ink), the width of the line,
    the stem (first ink segment), the largest gap between segments,
    the number of segments. By the glyph as a whole: saturation (ink to bounding box),
    width, perimeter, number of contours. None — the glyph is empty or almost entirely outside the band"""
    e = glyph.edges
    if not e or h <= 0:
        return None
    xs = [x for _n, _v, ax, _ay, bx, _by in e for x in (ax, bx)]
    x0, x1 = min(xs), max(xs)
    if x1 <= x0:
        return None
    edit_rows = _rows(e, 0.0, h, NR)
    inside, outside, stem_value, segment_count, gap = [], [], [], [], []
    for _y, ob in edit_rows[NR // 4:3 * NR // 4]:
        if not ob:
            continue
        sixteenth = ob[-1][1] - ob[0][0]
        outside.append(sixteenth)
        inside.append(sixteenth - sum(b - a for a, b in ob))
        stem_value.append(ob[0][1] - ob[0][0])
        segment_count.append(len(ob))
        gap.append(max([ob[k + 1][0] - ob[k][1] for k in range(len(ob) - 1)] or [0.0]))
    if len(outside) < NR // 4:
        return None
    with_ink = [ob for _y, ob in edit_rows if ob]
    ink = sum(b - a for ob in with_ink for a, b in ob)
    perimeter = sum(math.hypot(bx - ax, by - ay) for _n, _v, ax, ay, bx, by in e)
    return {"внутри": sum(inside) / len(inside) / h, "снаружи": sum(outside) / len(outside) / h,
            "штамб": median(stem_value) / h, "промежуток": median(gap) / h,
            "отрезков": sum(segment_count) / float(len(segment_count)),
            "насыщ": ink / ((x1 - x0) * len(with_ink)), "ширина": (x1 - x0) / h,
            "периметр": perimeter / h, "контуров": len(glyph.contours)}


def shapes(master, xh, small_caps):
    """Latin letter shapes (or Cyrillic of the same design): {“upper”: {letter: shape},
    “lower”: {...}}. Lowercase code leading to uppercase glyph (unicase) is not measured"""
    res = {"upper": {}, "lower": {}}
    uppercase_set = set()
    for letter_case, sample_letters, h in (("upper", CAPS, small_caps), ("lower", SMALL, xh)):
        for val in sample_letters:
            i = master.glyph(ord(val))
            if i is None and val in TWINS:
                i = master.glyph(TWINS[val])
            if i is None or (letter_case == "lower" and i in uppercase_set):
                continue
            if letter_case == "upper":
                uppercase_set.add(i)
            glyph_shape_fn = letter_shape(master.glyphs[i], h)
            if glyph_shape_fn:
                res[letter_case][val] = glyph_shape_fn
    return res


def _log(x):
    return math.log(max(x, 1e-4))


def _apply(model_coeffs, x):
    return model_coeffs[0] + sum(w * v for w, v in zip(model_coeffs[1], x))


def _letter_medians(model_coeffs, shape_list, best_count=8):
    """Estimates from the group's letters one by one: median of the `best` most reliable ones —
    by their dependence on the letter's counter and by the share of it"""
    by_counter, by_fraction = [], []
    for val in sorted(shape_list):
        ib = shape_list[val]
        if val not in model_coeffs or ib["внутри"] <= 0.005:
            continue
        a, b, spread, fraction, fraction_spread = model_coeffs[val]
        x = _log(ib["внутри"])
        by_counter.append((spread, a + b * x))
        by_fraction.append((fraction_spread, x + fraction))
    if not by_counter:
        return [0.0, 0.0]
    return [median([v for _rgt, v in sorted(by_counter)[:best_count]]), median([v for _rgt, v in sorted(by_fraction)[:best_count]])]


def _set_features(shape_list, slant_angle, is_cursive, x_to_cap_ratio):
    """Group preset features are medians over the letters; None — fewer than eight letters"""
    ib = list(shape_list.values())
    if len(ib) < 8:
        return None
    counters = [v["внутри"] for v in ib if v["внутри"] > 0.005]
    return [_log(median(counters)) if counters else _log(0.05), _log(median([v["штамб"] for v in ib])),
            _log(median([v["насыщ"] for v in ib])), _log(median([v["ширина"] for v in ib])),
            median([v["отрезков"] for v in ib]),
            _log(median([v["периметр"] / max(0.05, v["ширина"]) for v in ib])), median([v["контуров"] for v in ib]),
            slant_angle, 1.0 if is_cursive else 0.0, x_to_cap_ratio]


def guess(master, xh, small_caps, is_cursive=False, shape_list=None):
    """Density by shape — white per line of a band, in font units:
    {“upper”: …, “lower”: …}. The mean of three estimates (in logarithms, `zero_model`):
    by the H counter, by the four letters H, O, n, o, and by all letters of the group with
    the preset's features; an estimate that can't be measured doesn't count. Groups
    for which none succeeded are not in the result"""
    shape_list = shape_list or shapes(master, xh, small_caps)
    slant_angle = abs(float(getattr(master, "italic_angle", 0.0) or 0.0)) / 10
    # no lowercase (all-caps font) x-height — same as small caps: x-height share — as in the preset
    x_to_cap_ratio = _log(xh / small_caps) if shape_list["lower"] else MODEL["x_to_cap"]
    H = shape_list["upper"].get("H")
    by_h_letter = [_log(H["промежуток"])] if H and H["промежуток"] > 0 else None
    four_features = []
    for val, letter_case in (("H", "upper"), ("O", "upper"), ("n", "lower"), ("o", "lower")):
        ib = shape_list[letter_case].get(val)
        if not ib:
            four_features = None
            break
        four_features += [_log(ib["внутри"]), _log(ib["снаружи"]), _log(max(ib["штамб"], 0.01))]
    if four_features is not None:
        four_features += [slant_angle, x_to_cap_ratio]
    res = {}
    for letter_case, h in (("upper", small_caps), ("lower", xh)):
        model_coeffs = MODEL[letter_case]
        estimates = []
        if by_h_letter:
            estimates.append(_apply(model_coeffs["H"], by_h_letter))
        if four_features:
            estimates.append(_apply(model_coeffs["four"], four_features))
        pair_set = _set_features(shape_list[letter_case], slant_angle, is_cursive, x_to_cap_ratio)
        if pair_set:
            estimates.append(_apply(model_coeffs["set"], pair_set + _letter_medians(model_coeffs["letters"], shape_list[letter_case])))
        if estimates:
            y = min(max(sum(estimates) / len(estimates), model_coeffs["limits"][0]), model_coeffs["limits"][1])
            res[letter_case] = math.exp(y) * h
    return res


# sample letters: the designer spaces these by eye first (Cyrillic — п о н и Н О П И)
HAND_LETTERS = "nohumilHOINU\u043f\u043e\u043d\u0438\u041d\u041e\u041f\u0418"
HAND_MIN = 5.0     # the reference sidebearing differs from the common one by more than this many 1/1000 em
HAND_MAX = 0.4     # samples over this share of the letters — that's already a spacing of its own, not samples


def hand_spaced(master):
    """Reference glyphs spaced by the designer in the font without their own spacing:
    sidebearing not like most glyphs (zero or common). Other glyphs
    are then spaced based on them. → {glyph name: (own left, own right)}; empty —
    no references. Only `HAND_LETTERS` are considered: a random glyph with non-standard
    sidebearing (j tail, f overhang) will not become a reference"""
    tolerance = HAND_MIN * master.upm / 1000.0
    side_values, samples_dict = {}, set()
    for val in CAPS + SMALL + "".join(chr(elem) for elem in range(0x410, 0x450)):
        i = master.glyph(ord(val))
        if i is None or i in side_values:
            continue
        bbox_rect = contours_rect(master.contours(i))
        if bbox_rect is None:
            continue
        side_values[i] = (bbox_rect[0], master.advance(i) - bbox_rect[2])
        if val in HAND_LETTERS:
            samples_dict.add(i)
    if len(side_values) < 10:
        return {}
    left_median = median([lhs for lhs, _ in side_values.values()])
    right_median = median([rhs for _, rhs in side_values.values()])
    own_pairs = {i: (abs(lhs - left_median) > tolerance, abs(rhs - right_median) > tolerance) for i, (lhs, rhs) in side_values.items()}
    res = {master.name(i): own_pairs[i] for i in samples_dict if any(own_pairs[i])}
    if sum(1 for i in own_pairs if any(own_pairs[i])) > HAND_MAX * len(side_values):
        return {}
    return res


def _grid(master, glyph_list):
    """Pixel font: almost all contour segments are an integer number of steps
    of a coarse grid (step from `GRID_MIN` em; the grid may be offset)"""
    segments_list = []
    for i in glyph_list:
        for contour_obj in master.contours(i):
            previous_point = None
            for command in contour_obj.commands:
                pts = [p for p in command[1:] if isinstance(p, tuple) and len(p) == 2]
                if not pts:
                    continue
                p = pts[-1]
                if previous_point is not None:
                    for d in (abs(p[0] - previous_point[0]), abs(p[1] - previous_point[1])):
                        if d > 0.5:
                            segments_list.append(d)
                previous_point = p
    if len(segments_list) < 40:
        return False
    tolerance = max(1.0, master.upm / 1000.0)
    for line_step in range(int(master.upm * 0.2), max(2, int(master.upm * GRID_MIN)) - 1, -1):
        on_grid = sum(1 for d in segments_list if abs(d - round(d / line_step) * line_step) <= tolerance)
        if on_grid >= 0.95 * len(segments_list):
            return True
    return False


def unspaced(master, letters="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    """A font with no spacing: most letters have zero sidebearings or nearly
    all have identical ones (as set by an editor or generator before the letters
    are spaced). Monospaced and pixel fonts don't fall into this: their identical
    sidebearings are intentional (measurement 25.10.2026: in a sample of 321 fonts,
    22 pixel and monospaced fonts looked like this)"""
    tolerance = UNSPACED_EQUAL * master.upm / 1000.0
    side_values, glyph_list, advance_widths = [], [], set()
    for val in letters:
        i = master.glyph(ord(val))
        if i is None:
            continue
        bbox_rect = contours_rect(master.contours(i))
        if bbox_rect is None:
            continue
        side_values.append((bbox_rect[0], master.advance(i) - bbox_rect[2]))
        glyph_list.append(i)
        advance_widths.add(master.advance(i))
    if len(side_values) < 10 or len(advance_widths) <= 2:
        return False
    zero_masters = sum(1 for lhs, rhs in side_values if abs(lhs) <= tolerance and abs(rhs) <= tolerance)
    left_median = median([lhs for lhs, _ in side_values])
    right_median = median([rhs for _, rhs in side_values])
    equal_count = sum(1 for lhs, rhs in side_values if abs(lhs - left_median) <= tolerance and abs(rhs - right_median) <= tolerance)
    if zero_masters < UNSPACED_ZERO * len(side_values) and equal_count < UNSPACED_SAME * len(side_values):
        return False
    return not _grid(master, glyph_list)
