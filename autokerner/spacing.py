"""Spacing rule: how much white a glyph lets into the line with its edge.

Port of the author's own calculation from the Swift version of Publikator. White area
at the glyph's edge is measured in the height band of its group (lowercase, capitals,
small caps), accounting depth is limited, reference — median for this same font.
Punctuation is measured differently — against the stem of an upright letter; an accented
glyph is set by its base; a composite follows the base.
"""

import copy
import math

from .geometry import INF, deskewed, ink_profile, irnd, median, rnd, slant_of
from .unicode_props import base_code, is_letter, is_lowercase, is_number, is_sign, is_uppercase

LOWER, UPPER, SMALLCAP, OTHER = "lower", "upper", "smallCap", "other"

# Small cap markers in glyph names: «a.sc», «a.smcp», «A.c2sc», «iacute_sc»
SMALLCAP_TAGS = {"sc", "smcp", "c2sc"}

DECLARED_HEIGHT_TOLERANCE = 0.06
FALLBACK_CAP_HEIGHT = 0.7
FALLBACK_X_HEIGHT = 0.5


class SpacingRule:
    """Rule numbers.

    depth — depth of white accounting in em shares; overshoot — band extension
    beyond baseline and x-height in x-height shares; threshold — “outlier” threshold per 1000
    units; word_gap — share of median lowercase for space; word_gap_slack —
    how much wider than the rule the space is allowed to be; word_gap_edge — wide
    space narrow only to edge of tolerance, not to middle (window
    correction, outside original rule: for fonts with deliberately wide space
    the rule narrowed it by a third at once — measured 22.10.2026, 285 → 195).

    soft — measure white at edge softly (`white_soft`, window correction, outside
    original rule): plateau — how much white from extreme point weighs
    fully, tail — step at which weight further decreases (em shares);
    shelter_slope — slope of visibility “cone”, shelter_weight — weight of white
    sheltered by overhang above or below; serif_weight — weight of white between
    end of short serif and stem, serif_depth — maximum overhang of such
    serif, serif_flat — tolerance of stem flatness (em shares).

    robust_heights — check x-height and small caps against median of letter tops
    (`by_letters`, window correction, outside original rule).

    slant — measure italic along slant angle (window correction, outside original
    rule): profile is straightened by master's `italic_angle`.

    cursive — for font of cursive structure measure white beyond entry and
    exit of lowercase from side body (`cursive_of`, window correction, outside
    original rule): cursive_entry — entry overhang above body from which
    it counts as entry (em share), cursive_body — share of side height
    where body is sought.

    even_density — looseness (`looseness` in `plan`) moves all glyphs in group
    equally, and threshold only decides whether to adjust glyph (window correction,
    outside original rule). In original rule looseness simply multiplies
    reference, and glyph shifts only if entire shift exceeds threshold: at
    −10 % lowercase move 5–8 units, threshold 12 — and only outlier
    glyphs tighten, even font becomes uneven.

    figures — proportional figures by their group's norm (`figure_items`,
    window correction): tabular are not touched.

    per_side — threshold decides for each side separately (window correction, outside
    original rule): one side is outlier — it is corrected, second stays.
    In original rule a glyph outlier on one side is set by rule
    entirely, and second side drifts from designer by 3–8 units: in check
    for side damage, damaged by 5, after calculation differed by 7.9.
    Off by default: on 14 well-spaced fonts the script with
    this is closer to designer (4.3 → 3.7 per thousand), but 50 uneven fonts
    it evens worse (evenness worse in 21, better in 5; measured 25.10.2026).

    from_zero — spacing from scratch (`zero`, window correction): “auto” — if
    font has no spacing of its own (`zero.unspaced`: sidebearings zero or same
    for all letters), True — always, False — never. Then white reference
    is taken not from font sidebearings (`_zero_targets`): from letters designer
    spaced by hand (`zero.hand_spaced`), otherwise guessed by shape
    (`zero.guess`); side_h — density as number, average white at H side,
    per thousand em (0 — not set); shift limit removed, threshold nearly zero.
    zero_scale — {group: correction} to guessed density that master
    received from another master (`auto._carry_zero`): then neither number nor own
    samples count."""

    def __init__(self, depth=0.07, overshoot=0.0, threshold=12, word_gap=0.47,
                 word_gap_slack=0.25, word_gap_edge=False, soft=False, plateau=0.03, tail=0.07,
                 shelter_slope=1.0, shelter_weight=0.0, serif_weight=0.75, serif_depth=0.08,
                 serif_flat=0.01, robust_heights=False, slant=False, cursive=False,
                 cursive_entry=0.04, cursive_body=0.6, even_density=False, figures=False,
                 per_side=False, from_zero=False, side_h=0.0, zero_scale=None):
        self.depth = depth
        self.overshoot = overshoot
        self.threshold = threshold
        self.word_gap = word_gap
        self.word_gap_slack = word_gap_slack
        self.word_gap_edge = word_gap_edge
        self.soft = soft
        self.plateau = plateau
        self.tail = tail
        self.shelter_slope = shelter_slope
        self.shelter_weight = shelter_weight
        self.serif_weight = serif_weight
        self.serif_depth = serif_depth
        self.serif_flat = serif_flat
        self.robust_heights = robust_heights
        self.slant = slant
        self.cursive = cursive
        self.cursive_entry = cursive_entry
        self.cursive_body = cursive_body
        self.even_density = even_density
        self.figures = figures
        self.per_side = per_side
        self.from_zero = from_zero
        self.side_h = side_h
        self.zero_scale = zero_scale


class SpaceTarget:
    __slots__ = ("advance", "target", "median", "word_gap", "deviating")

    def __init__(self, advance, target, median_, word_gap, deviating):
        self.advance = advance
        self.target = target
        self.median = median_
        self.word_gap = word_gap
        self.deviating = deviating


class SpacingItem:
    """What the rule says about a single glyph. `dense_left`, `dense_right` — part
of the shift from the overall looseness (`even_density`); a glyph with it is changed
even below the threshold (`forced`): looseness affects all glyphs in the group"""
    __slots__ = ("name", "code", "group", "advance", "lsb", "rsb", "white_left", "white_right",
                 "target_lsb", "target_rsb", "target_advance", "derived", "dense_left", "dense_right",
                 "forced")

    def __init__(self, name, code, group, advance, lsb, rsb, white_left, white_right,
                 target_lsb, target_rsb, target_advance, derived=False, dense_left=0, dense_right=0):
        self.name = name
        self.code = code
        self.group = group
        self.advance = advance
        self.lsb = lsb
        self.rsb = rsb
        self.white_left = white_left
        self.white_right = white_right
        self.target_lsb = target_lsb
        self.target_rsb = target_rsb
        self.target_advance = target_advance
        self.derived = derived
        self.dense_left = dense_left
        self.dense_right = dense_right
        self.forced = bool(dense_left or dense_right) and (target_lsb != lsb or target_rsb != rsb)

    @property
    def delta_left(self):
        return self.target_lsb - self.lsb

    @property
    def delta_right(self):
        return self.target_rsb - self.rsb

    @property
    def shift(self):
        return max(abs(self.delta_left), abs(self.delta_right))

    def applied(self, threshold_val):
        """Glyph is changed: off beyond the threshold, came from a changed base,
        or shifted by overall looseness"""
        return self.derived or self.forced or self.shift >= threshold_val

    def copy(self):
        return SpacingItem(self.name, self.code, self.group, self.advance, self.lsb, self.rsb,
                           self.white_left, self.white_right, self.target_lsb, self.target_rsb,
                           self.target_advance, self.derived, self.dense_left, self.dense_right)


class SpacingPlan:
    def __init__(self, items, rule, targets, upm, profiles, zone_height, space):
        self.items = items
        self.rule = rule
        self.targets = targets
        self.upm = upm
        self.profiles = profiles
        self.zone_height = zone_height
        self.space = space
        self.from_zero = False   # spaced from scratch (`SpacingRule.from_zero`)
        self.side_h = None       # white at the H side, 1/1000 em, if from scratch
        self.side_source = None  # where the from-scratch density came from: "set" — number, "hand" — letters, "guess" — shapes,
                                 # "carried" — correction from another master
        self.side_letters = ()   # letters spaced by the designer, if density is from them
        self.zero_scale = {}     # from scratch: group → reference / guessed (this master's correction)
        self.zero_stem = None    # from scratch: stem thickness (share of x-height) — master's position on the weight axis

    @property
    def threshold_units(self):
        return self.rule.threshold * self.upm / 1000

    @property
    def deviating(self):
        """Glyphs off from the rule — worst to best; composites go regardless
        of threshold: they are included only for changed bases"""
        threshold_val = self.threshold_units
        res = [rec for rec in self.items if rec.applied(threshold_val)]
        res.sort(key=lambda rec: (-rec.shift, rec.name))
        return res

    def item(self, name):
        for rec in self.items:
            if rec.name == name:
                return rec
        return None


# ── heights ──

def _letter_height(master, code):
    i = master.glyph(code)
    if i is None:
        return None
    from .geometry import contours_rect
    r = contours_rect(master.contours(i))
    if r is None:
        return None
    return r[3] - r[1]


# letters that sit with their tops at lowercase x-height and cap height
_AT_X_HEIGHT = "xzvwunmrsнпимтшкгв"
_ON_SMALLCAPS = "HINEZTFLKXMНПИТЕШГЖКМ"


def _median_top(master, sample_letters):
    """Median of letter tops; fewer than three letters with outlines — None"""
    from .geometry import contours_rect
    top_coords = []
    for ch in sample_letters:
        i = master.glyph(ord(ch))
        if i is None:
            continue
        r = contours_rect(master.contours(i))
        if r is not None:
            top_coords.append(r[3])
    return median(top_coords) if len(top_coords) >= 3 else None


def by_letters(master, small_caps, xh):
    """Window correction to heights (outside the original rule): a height that
    differs from the median of letter tops by more than the tolerance is
    replaced with the median. The original rule remeasures x-height by the
    bbox of a single «x», but in cursive and display fonts «x» can have
    flourishes up and down: in a Konashevich-style font the «x» bbox is 671
    with x-height 433, and nearly all lowercase were “out of line” and not
    measured (message on TypeDrawers, 23.10.2026). In regular fonts the
    median matches the previous height within tolerance, and nothing changes"""
    tolerance = float(master.upm) * DECLARED_HEIGHT_TOLERANCE
    measured_height = _median_top(master, _ON_SMALLCAPS)
    if measured_height is not None and abs(small_caps - measured_height) > tolerance:
        small_caps = measured_height
    measured_height = _median_top(master, _AT_X_HEIGHT)
    if measured_height is not None and abs(xh - measured_height) > tolerance:
        xh = measured_height
    return small_caps, xh


def heights(master, robust=False):
    """Small caps and x-height: as declared, but re-measured from «H» and «x»
    if they differ from the outline by more than 6% of the em; `robust` — also checked
    against the median of letter tops (`by_letters`).
    Returns — (em size, cap height, x-height)"""
    upm = float(master.upm)
    tolerance = upm * DECLARED_HEIGHT_TOLERANCE
    small_caps = float(master.cap_height) if master.cap_height else None
    xh = float(master.x_height) if master.x_height else None
    measured_height = _letter_height(master, 0x48)
    if measured_height is not None and (small_caps is None or abs(small_caps - measured_height) > tolerance):
        small_caps = measured_height
    measured_height = _letter_height(master, 0x78)
    if measured_height is not None and (xh is None or abs(xh - measured_height) > tolerance):
        xh = measured_height
    small_caps = small_caps if small_caps is not None else upm * FALLBACK_CAP_HEIGHT
    xh = xh if xh is not None else upm * FALLBACK_X_HEIGHT
    if robust:
        small_caps, xh = by_letters(master, small_caps, xh)
    return (upm, small_caps, xh)


# ── selection and groups ──

def _valid_scalar(code):
    return code is not None and 0 <= code <= 0x10FFFF and not (0xD800 <= code <= 0xDFFF)


def skipped(code, contours, advance):
    """Glyphs not judged by white area: no width or outlines, modifiers and
    standalone accents, anything that's not a letter"""
    if advance <= 0:
        return True
    if not contours:
        return True
    if not _valid_scalar(code):
        return True
    if 0x02B0 <= code <= 0x02FF:
        return True
    if code in (0x00A8, 0x00AF, 0x00B4, 0x00B8, 0x00AA, 0x00BA):
        return True
    return not is_letter(code)


def group(code, x_height, cap_height, upm):
    """Glyph's group by case; unicase — one group"""
    if not x_height > 0 or not _valid_scalar(code):
        return OTHER
    if not cap_height - x_height > upm * 0.05:
        return LOWER
    if is_lowercase(code):
        return LOWER
    if is_uppercase(code):
        return UPPER
    return OTHER


def name_bases(name, master, codes):
    """Letters by which a glyph without a code is judged — by name: «R.ss01» — «R»,
    «f_f_i» — «f» on the left and «i» on the right, «a.sc» — small cap.
    Returns — (left code, right code, small cap) or None"""
    reason_parts = name.split(".")
    stem_part = reason_parts[0]
    if not stem_part:
        return None
    chunks = [elem for elem in stem_part.split("_") if elem]
    if not (len(reason_parts) > 1 or len(chunks) > 1):
        return None
    total_count = len(chunks)
    chunks = [elem for elem in chunks if elem.lower() not in SMALLCAP_TAGS]
    small_caps = len(chunks) < total_count or any(qty.lower() in SMALLCAP_TAGS for qty in reason_parts[1:])
    base_codes = []
    for chunk in chunks:
        i = master.by_name(chunk)
        if i is None or i not in codes:
            return None
        base_codes.append(codes[i])
    if not base_codes:
        return None
    return (base_codes[0], base_codes[-1], small_caps)


def body_in_line(edges, top, x_height, upm, rule=None):
    """Glyph body in the line — extreme ink in the group's height band"""
    rule = rule or SpacingRule()
    overshoot_amount = rule.overshoot * x_height
    prof = ink_profile(edges, -overshoot_amount, top + overshoot_amount, upm / 256)
    return _profile_body(prof)


def _profile_body(prof):
    if prof is None:
        return None
    left_cluster = [x for x in prof.left if x is not None]
    right_ordered = [x for x in prof.right if x is not None]
    if not left_cluster or not right_ordered:
        return None
    return (min(left_cluster), max(right_ordered))


def base_body(code, glyph, master, x_height, cap_height, rule=None):
    """Accented glyph whose in-line body is the same as the base:
    «ї» — «і», «й» — «и». Returns — (base index, own body, base body)"""
    rule = rule or SpacingRule()
    upm = float(master.upm)
    base_glyph_code = base_code(code)
    if base_glyph_code is None:
        return None
    base_shift = master.glyph(base_glyph_code)
    if base_shift is None or base_shift == glyph:
        return None
    grp = group(code, x_height, cap_height, upm)
    if grp == OTHER or grp != group(base_glyph_code, x_height, cap_height, upm):
        return None
    top_y = cap_height if grp == UPPER else x_height
    own_rule = body_in_line(master.glyphs[glyph].edges, top_y, x_height, upm, rule)
    if own_rule is None:
        return None
    component_bases_list = body_in_line(master.glyphs[base_shift].edges, top_y, x_height, upm, rule)
    if component_bases_list is None:
        return None
    threshold_val = rule.threshold * upm / 1000
    if not abs((own_rule[1] - own_rule[0]) - (component_bases_list[1] - component_bases_list[0])) <= threshold_val:
        return None
    return (base_shift, own_rule, component_bases_list)


def mark_base(name, code, master, codes, among):
    """Base name of an accented glyph among `among`: by Unicode decomposition,
    for a glyph without a code — by name stem with the same suffix"""
    def glyph_name_of(elem):
        i = master.glyph(elem)
        return master.name(i) if i is not None else None

    if code is not None:
        elem = base_code(code)
        if elem is None:
            return None
        gname = glyph_name_of(elem)
        return gname if gname is not None and gname in among else None
    point = name.find(".")
    if point <= 0:
        return None
    stem_part = name[:point]
    if "_" in stem_part:
        return None
    stem_glyph = master.by_name(stem_part)
    if stem_glyph is None or stem_glyph not in codes:
        return None
    base_glyph_code_val = base_code(codes[stem_glyph])
    if base_glyph_code_val is None:
        return None
    base_name = glyph_name_of(base_glyph_code_val)
    if base_name is None:
        return None
    filename_suffix = name[point:]
    candidate_list = [base_name + filename_suffix]
    label_widget = next((qty for qty in filename_suffix.split(".") if qty and qty.lower() in SMALLCAP_TAGS), None)
    candidate_list.append(base_name + "." + label_widget if label_widget is not None else base_name)
    return next((elem for elem in candidate_list if elem in among), None)


def out_of_line(rect, top):
    """Glyph out of line — superscript or subscript: can't measure by area"""
    if not top > 0:
        return True
    return rect[1] > top * 0.35 or rect[3] < top * 0.68


def white(prof, advance, recursion_depth):
    """White area on the left and right with depth limit; a line without ink
    counts as white exactly to the depth"""
    body_commands = _profile_body(prof)
    if body_commands is None:
        return (0.0, 0.0, 0.0)
    wall_left, wall_right = body_commands
    left_xs = 0.0
    right_xs = 0.0
    height_val = 0.0
    line_step = prof.step
    limit_l = wall_left + recursion_depth
    limit_r = wall_right - recursion_depth
    for lhs, rhs in zip(prof.left, prof.right):
        lhs = min(lhs if lhs is not None else INF, limit_l)
        rhs = max(rhs if rhs is not None else -INF, limit_r)
        left_xs += lhs * line_step
        right_xs += (advance - rhs) * line_step
        height_val += line_step
    return (left_xs, right_xs, height_val)


def white_soft(prof, advance, rule, upm, entry=False):
    """White area on the left and right — soft (window correction, outside the original
    rule; issues #1 and #2 on GitHub).

    `white` counts white from the extreme point inward to `depth` fully, and
    beyond that — not at all. So on open sides (С, Л, л, е, A, V) white disappears
    right past the boundary, and pairs with them remain loose, while white beyond
    the serif bar is counted as space entirely, and serifed letters come closer
    than round ones. Here white from the extreme point weighs fully only at
    `plateau`, beyond that weight decays exponentially with step `tail`; white deeper
    than the “cone” of visibility (from ink of adjacent lines inward with slope
    `shelter_slope`) is sheltered by a protrusion above or below — crossbar,
    serif, overshoot — and weighs `shelter_weight`. If the side is a straight stem
    with a short serif (in the middle band of height ink stands as an even wall
    no farther than `serif_depth` from the serif end), white between the serif end and
    stem weighs `serif_weight`, and depth beyond is measured from the stem: the eye
    sees the stem as the letter's edge, the serif — partly. Numbers are tuned on 11 well-
    spaced serifs and sans-serifs: scatter of white on their sides around the
    font's median — 7.8% vs. 10.7% with hard limit, without bias by
    side types; for five well-spaced slab serifs — 8.8% vs. 9.2%.
    Serif weight 75%, not less: at 50% a narrow slab serif font with short
    serifs aligns the same, but well-spaced fonts
    shift noticeably more (for one serif — 43 glyphs instead of 24; measurements
    23.10.2026). `entry` — lowercase of a cursive structure font
    (`cursive_of`): if there is no serif, but an entry protrudes at top left (at bottom
    right — exit), white between its end and the side's body weighs the same
    as beyond a serif, and depth beyond is measured from the body. A line without ink
    is considered white to the full accounting depth"""
    body_commands = _profile_body(prof)
    if body_commands is None:
        return (0.0, 0.0, 0.0)
    wall_left, wall_right = body_commands
    line_step = prof.step
    plateau_val = rule.plateau * upm
    filename_suffix = rule.tail * upm
    slant_angle = rule.shelter_slope * line_step
    shelter_weighted = rule.shelter_weight
    total_serif = plateau_val + filename_suffix
    serif_weighted = rule.serif_weight
    serif_limit = rule.serif_depth * upm
    flat_val = rule.serif_flat * upm

    def weight_value(d):
        if d == INF:
            return total_serif
        if d <= plateau_val:
            return d
        return plateau_val + filename_suffix * (1.0 - math.exp(-(d - plateau_val) / filename_suffix))

    def serif_val(depths):
        """Depth of the stem beyond a short serif, otherwise 0"""
        if serif_weighted >= 1.0:
            return 0.0
        n = len(depths)
        middle_values = [d for d in depths[int(0.2 * n):int(0.8 * n) + 1] if d != INF]
        if not middle_values:
            return 0.0
        c = min(middle_values)
        if 0 < c <= serif_limit and max(middle_values) - c <= flat_val:
            return c
        return 0.0

    def class_side(depths, from_top):
        c = serif_val(depths)
        if not c and entry:
            c = body_behind_entry(depths, rule.cursive_body, rule.cursive_entry * upm, from_top)
        if c:
            core = [d if d == INF else max(0.0, d - c) for d in depths]
        else:
            core = depths
        envelope_values = list(core)
        n = len(envelope_values)
        if shelter_weighted < 1.0 and slant_angle > 0:
            for i in range(1, n):
                v = envelope_values[i - 1] + slant_angle
                if v < envelope_values[i]:
                    envelope_values[i] = v
            for i in range(n - 2, -1, -1):
                v = envelope_values[i + 1] + slant_angle
                if v < envelope_values[i]:
                    envelope_values[i] = v
        total_weight = 0.0
        for d, dc, e in zip(depths, core, envelope_values):
            we = weight_value(e)
            total_weight += we + shelter_weighted * (weight_value(dc) - we)
            if c:
                total_weight += serif_weighted * min(d, c)
        return total_weight

    left_cluster = [INF if lhs is None else max(0.0, lhs - wall_left) for lhs in prof.left]
    right_ordered = [INF if rhs is None else max(0.0, wall_right - rhs) for rhs in prof.right]
    height_val = len(left_cluster) * line_step
    left_xs = wall_left * height_val + class_side(left_cluster, True) * line_step
    right_xs = (advance - wall_right) * height_val + class_side(right_ordered, False) * line_step
    return (left_xs, right_xs, height_val)


def body_behind_entry(depths, fraction, overhang, from_top):
    """Depth of the side's body past the entry (top, `from_top`) or exit (bottom):
    body — the lower `share` of the side's height (upper at exit), entry — the overhang
    of the rest past the body by at least `overshoot`; otherwise 0"""
    row_items = depths if from_top else depths[::-1]
    boundary_value = int(fraction * len(row_items))
    body_commands = [d for d in row_items[:boundary_value] if d != INF]
    entry_depths = [d for d in row_items[boundary_value:] if d != INF]
    if not body_commands or not entry_depths:
        return 0.0
    c = min(body_commands)
    return c if c - min(entry_depths) >= overhang else 0.0


# Letters with a stem on the left: they reveal the font's structure
_STEM_LETTERS = "nmuirpинпшщцр"


def cursive_of(master, xh, line_step, slant_angle=0.0, rule=None):
    """Script-style font (window correction, outside the original rule):
    in lowercase with a left stem (n, m, u, i, r, p, и, н, п, ш, щ, ц, р)
    the top has a protruding entry — a hook, an arc — and the bottom has no serif. In upright
    serifs top and bottom are the same (difference 0), in sans-serif there are none; in ten
    italics the entry protrudes by 68–112 per 1000 em, in a script-style
    upright font — by 132 (measured 23.10.2026). Decided by the median difference
    “entry − bottom” across letters: not less than `cursive_entry`"""
    rule = rule or SpacingRule()
    upm = float(master.upm)
    differences = []
    for letter_char in _STEM_LETTERS:
        i = master.glyph(ord(letter_char))
        if i is None or master.component_bases(i):
            continue
        prof = deskewed(ink_profile(master.glyphs[i].edges, 0.0, xh, line_step), slant_angle, xh / 2)
        if prof is None:
            continue
        left_cluster = [INF if lhs is None else lhs for lhs in prof.left]
        n = len(left_cluster)
        middle_index = [d for d in left_cluster[int(0.3 * n):int(0.7 * n) + 1] if d != INF]
        if not middle_index:
            continue
        c = median(middle_index)
        top_y = min([d for d in left_cluster[int(0.75 * n):] if d != INF] or [c])
        bottom_layout = min([d for d in left_cluster[:int(0.25 * n) + 1] if d != INF] or [c])
        differences.append((c - top_y) - (c - bottom_layout))
    return bool(differences) and median(differences) >= rule.cursive_entry * upm


def _min_codes(master):
    glyph_code = {}
    for codepoint, i in master.cmap.items():
        if i not in glyph_code or codepoint < glyph_code[i]:
            glyph_code[i] = codepoint
    return glyph_code


class _Measure:
    __slots__ = ("gname", "codepoint", "group_id", "right_group", "advance", "lsb", "rsb",
                 "white_left_side", "white_right_side", "left_height", "height_right", "no_code")


def plan(master, rule=None, looseness=0.0, fixed=frozenset(), component_metrics=False):
    """Measuring and calculating spacing for a master.

    `looseness` — looseness as a share: the white reference for all groups
    is multiplied by 1 + looseness (−0.1 — tighter by a tenth, +0.1 —
    looser); 0 — the original rule as is. `fixed` — glyph names the rule
    doesn't touch: their target is the current sidebearings, and their base
    for accents, composites and punctuation also stays in place"""
    rule = rule or SpacingRule()
    from . import zero
    from_zero_active = rule.from_zero is True or (rule.from_zero == "auto" and zero.unspaced(master))
    explicit_rule = rule
    if from_zero_active:
        # no spacing of its own: every glyph is changed, however little it's off
        rule = copy.copy(rule)
        rule.threshold = 0.5
    upm, small_caps, xh = heights(master, rule.robust_heights)
    small_caps = max(small_caps, xh + 1)
    line_step = upm / 256
    recursion_depth = rule.depth * upm
    overshoot_amount = rule.overshoot * xh
    # italic is measured along the slant (`deskewed`): otherwise its stems give
    # white in triangles, and slanted sides come out uneven
    slant_angle = slant_of(getattr(master, "italic_angle", 0.0)) if rule.slant else 0.0
    # in cursive structure white beyond the lowercase entry — from the side body
    is_cursive = rule.soft and rule.cursive and cursive_of(master, xh, line_step, slant_angle, rule)

    profiles_dict = {}
    zone_max_height = 0.0
    measurements = []

    # loop over glyphs: in unicase one outline sits on two codes
    glyph_code = _min_codes(master)
    traversal = [(i, elem, elem, elem, False) for i, elem in sorted(glyph_code.items(), key=lambda rhs: rhs[1])]
    for i in range(master.num_glyphs):
        if i in master.codes_by_glyph:
            continue
        base_codes = name_bases(master.name(i), master, glyph_code)
        if base_codes is None:
            continue
        traversal.append((i, None, base_codes[0], base_codes[1], base_codes[2]))

    from .geometry import contours_rect
    top_coords = []
    for i, _, _, _, is_cap in traversal:
        if is_cap and not master.component_bases(i):
            r = contours_rect(master.contours(i))
            if r is not None:
                top_coords.append(r[3])
    smallcap_height = median(top_coords) if len(top_coords) >= 3 else xh

    def top_y(grp):
        if grp == UPPER:
            return small_caps
        if grp == SMALLCAP:
            return smallcap_height
        return xh

    composites = []
    for i, codepoint, left_xs, right_xs, is_cap in traversal:
        gl = master.glyphs[i]
        shifted_contours = gl.contours
        advance = gl.advance
        if skipped(left_xs, shifted_contours, advance) or skipped(right_xs, shifted_contours, advance):
            continue
        component_bases_list = master.component_bases(i)
        if component_bases_list and not component_metrics:
            composites.append((i, codepoint, component_bases_list))
            continue
        bbox_rect = contours_rect(shifted_contours)
        if bbox_rect is None:
            continue
        left_group = SMALLCAP if is_cap else group(left_xs, xh, small_caps, upm)
        group_right = SMALLCAP if is_cap else group(right_xs, xh, small_caps, upm)
        if left_group == OTHER or group_right == OTHER \
                or out_of_line(bbox_rect, top_y(left_group)) or out_of_line(bbox_rect, top_y(group_right)):
            continue
        lsb = irnd(bbox_rect[0])
        rsb = advance - irnd(bbox_rect[2])

        def measure_group(grp):
            prof = ink_profile(gl.edges, -overshoot_amount, top_y(grp) + overshoot_amount, line_step)
            if slant_angle:
                prof = deskewed(prof, slant_angle, top_y(grp) / 2)
            if prof is None:
                return None
            if rule.soft:
                lhs, rhs, wht = white_soft(prof, float(advance), rule, upm, is_cursive and grp == LOWER)
            else:
                lhs, rhs, wht = white(prof, float(advance), recursion_depth)
            return (prof, lhs, rhs, wht) if wht > 0 else None

        is_left = measure_group(left_group)
        if is_left is None:
            continue
        right_name = is_left if group_right == left_group else measure_group(group_right)
        if right_name is None:
            continue
        profiles_dict[gl.name] = is_left[0]
        zone_max_height = max(zone_max_height, is_left[3], right_name[3])
        rec = _Measure()
        rec.gname, rec.codepoint, rec.group_id, rec.right_group = gl.name, codepoint, left_group, group_right
        rec.advance, rec.lsb, rec.rsb = advance, lsb, rsb
        rec.white_left_side, rec.white_right_side = is_left[1], right_name[2]
        rec.left_height, rec.height_right = is_left[3], right_name[3]
        # In the FL9 route, measure resolved composite letters independently.
        # Repeated accented forms must not overweight the reference median.
        # This changes only the calculation model, never source components.
        rec.no_code = codepoint is None or (component_metrics and bool(component_bases_list))
        measurements.append(rec)

    # ── reference: median white area by group ──
    reference_values = {}
    for grp in (LOWER, UPPER):
        left_xs = [rec.white_left_side for rec in measurements if not rec.no_code and rec.group_id == grp]
        right_xs = [rec.white_right_side for rec in measurements if not rec.no_code and rec.right_group == grp]
        if not (left_xs + right_xs):
            continue
        reference_values[grp] = median(left_xs + right_xs)
    small_cap_items = [rec for rec in measurements if rec.group_id == SMALLCAP and not (
        component_metrics and master.component_bases(master.by_name(rec.gname)))]
    if len(small_cap_items) >= 8:
        reference_values[SMALLCAP] = median([rec.white_left_side for rec in small_cap_items] + [rec.white_right_side for rec in small_cap_items])
    elif UPPER in reference_values:
        fraction = smallcap_height / small_caps
        reference_values[SMALLCAP] = reference_values[UPPER] * fraction * fraction
    from_zero_result = None
    if from_zero_active:
        reference_measurements = [rec for rec in measurements if not (
            component_metrics and master.component_bases(master.by_name(rec.gname)))]
        from_zero_result = _zero_targets(master, reference_measurements, profiles_dict, rule.side_h * upm / 1000.0, xh, small_caps,
                                     is_cursive, rule.zero_scale)
        if from_zero_result is None:
            # density cannot be set (no sample letters, no shapes to guess from): rule as is
            from_zero_active, rule = False, explicit_rule
        else:
            reference_values.update(from_zero_result.targets)
    # without looseness: they decide if a glyph is off, when looseness is shared
    references_exact = dict(reference_values)
    if looseness:
        for grp in reference_values:
            reference_values[grp] *= 1.0 + looseness
    even = bool(looseness) and rule.even_density
    threshold_val = rule.threshold * upm / 1000

    # ── target sidebearings: at once no farther than half the gap between stems ──
    def half_counter(codepoints, y):
        for elem in codepoints:
            i = master.glyph(elem)
            if i is None:
                continue
            side_values = stem_sides(master, i, y)
            if side_values is None:
                continue
            return (side_values[0] + side_values[1]) / 2
        return None

    lowercase_limit = half_counter([0x6E, 0x43D], xh / 2)
    uppercase_limit = half_counter([0x48, 0x41D], small_caps / 2)
    if uppercase_limit is None:
        uppercase_limit = lowercase_limit

    def clamped_shift(skew_offset, grp):
        if from_zero_active:
            return skew_offset
        row_limit = uppercase_limit if grp == UPPER else lowercase_limit
        if row_limit is None:
            return skew_offset
        return min(max(skew_offset, -row_limit), row_limit)

    items = []
    for rec in measurements:
        target_left = reference_values.get(rec.group_id)
        target_right = reference_values.get(rec.right_group)
        if target_left is None or target_right is None:
            continue
        density_left = density_right = 0
        if even:
            # alignment — against the reference without looseness and only past threshold;
            # looseness — one per group: (target − target without looseness) / height
            shift_left = clamped_shift((references_exact[rec.group_id] - rec.white_left_side) / rec.left_height, rec.group_id)
            shift_right = clamped_shift((references_exact[rec.right_group] - rec.white_right_side) / rec.height_right,
                               rec.right_group)
            correction_left = abs(irnd(float(rec.lsb) + shift_left) - rec.lsb)
            correction_right = abs(irnd(float(rec.rsb) + shift_right) - rec.rsb)
            if rule.per_side:
                shift_left = shift_left if correction_left >= threshold_val else 0.0
                shift_right = shift_right if correction_right >= threshold_val else 0.0
            elif max(correction_left, correction_right) < threshold_val:
                shift_left = shift_right = 0.0
            density_left = irnd((target_left - references_exact[rec.group_id]) / rec.left_height)
            density_right = irnd((target_right - references_exact[rec.right_group]) / rec.height_right)
            new_left = irnd(float(rec.lsb) + shift_left) + density_left
            new_right = irnd(float(rec.rsb) + shift_right) + density_right
        else:
            shift_left = clamped_shift((target_left - rec.white_left_side) / rec.left_height, rec.group_id)
            shift_right = clamped_shift((target_right - rec.white_right_side) / rec.height_right, rec.right_group)
            new_left = irnd(float(rec.lsb) + shift_left)
            new_right = irnd(float(rec.rsb) + shift_right)
            if rule.per_side and max(abs(new_left - rec.lsb), abs(new_right - rec.rsb)) >= threshold_val:
                new_left = new_left if abs(new_left - rec.lsb) >= threshold_val else rec.lsb
                new_right = new_right if abs(new_right - rec.rsb) >= threshold_val else rec.rsb
        if rec.gname in fixed:
            new_left, new_right = rec.lsb, rec.rsb
            density_left = density_right = 0
        ink = rec.advance - rec.lsb - rec.rsb
        items.append(SpacingItem(rec.gname, rec.codepoint, rec.group_id, rec.advance, rec.lsb, rec.rsb,
                                 rec.white_left_side, rec.white_right_side, new_left, new_right,
                                 new_left + ink + new_right, dense_left=density_left, dense_right=density_right))

    # ── accented glyph — by its base ──
    measured = {}
    for rec in items:
        if rec.name not in measured:
            measured[rec.name] = rec.copy()
    for exc, gl in enumerate(items):
        if gl.name in fixed:
            continue
        base_name = mark_base(gl.name, gl.code, master, glyph_code, measured)
        if base_name is None:
            continue
        base_item = measured[base_name]
        if base_item.group != gl.group:
            continue
        own_rule = _profile_body(profiles_dict.get(gl.name))
        component_bases_list = _profile_body(profiles_dict.get(base_item.name))
        if own_rule is None or component_bases_list is None:
            continue
        adv_width = own_rule[1] - own_rule[0]
        base_width = component_bases_list[1] - component_bases_list[0]
        if adv_width > base_width + threshold_val:
            items[exc].target_lsb = gl.lsb + base_item.delta_left
            items[exc].target_rsb = gl.rsb + base_item.delta_right
            items[exc].target_advance = gl.advance + base_item.delta_left + base_item.delta_right
            items[exc].dense_left, items[exc].dense_right = base_item.dense_left, base_item.dense_right
            items[exc].forced = base_item.forced and (base_item.delta_left != 0 or base_item.delta_right != 0)
        elif abs(adv_width - base_width) <= threshold_val:
            base_left = component_bases_list[0] + float(base_item.delta_left)
            base_right = float(base_item.advance) - component_bases_list[1] + float(base_item.delta_right)
            shift_left = irnd(base_left - own_rule[0])
            shift_right = irnd(base_right - (float(gl.advance) - own_rule[1]))
            items[exc].target_lsb = gl.lsb + shift_left
            items[exc].target_rsb = gl.rsb + shift_right
            items[exc].target_advance = gl.advance + shift_left + shift_right
            items[exc].dense_left, items[exc].dense_right = base_item.dense_left, base_item.dense_right
            items[exc].forced = base_item.forced and (shift_left != 0 or shift_right != 0)

    # ── composites inherit the base's metrics ──
    by_name_dict = {rec.name: rec for rec in items}
    for i, codepoint, component_bases_list in composites:
        if master.name(i) in fixed:
            continue
        base_item = next((by_name_dict[master.name(ib)] for ib in component_bases_list if master.name(ib) in by_name_dict), None)
        if base_item is None:
            continue
        if not base_item.applied(threshold_val):
            continue
        advance = master.advance(i)
        difference = base_item.target_advance - base_item.advance
        if difference == 0:
            continue
        bbox_rect = contours_rect(master.contours(i))
        lsb = irnd(bbox_rect[0]) if bbox_rect else 0
        rsb = advance - (irnd(bbox_rect[2]) if bbox_rect else 0)
        items.append(SpacingItem(master.name(i), codepoint, base_item.group, advance, lsb, rsb,
                                 base_item.white_left, base_item.white_right,
                                 lsb + base_item.delta_left, rsb + base_item.delta_right,
                                 advance + difference, derived=True, dense_left=base_item.dense_left,
                                 dense_right=base_item.dense_right))

    # ── figures — after composites: superior and fractional indices from figure
    # components don't follow them ──
    if rule.figures:
        items += figure_items(master, rule, reference_values, references_exact, measurements, line_step, clamped_shift, threshold_val,
                              even, fixed)

    # ── punctuation: its own measure, against the stem of an upright letter ──
    items += [rec for rec in mark_items(master, items, rule.threshold * upm / 1000, xh, small_caps, rule, from_zero_active)
              if rec.name not in fixed]
    advance_widths = {rec.name: rec.target_advance for rec in items if (even or from_zero_active) and rec.applied(threshold_val)}
    cur_plan = SpacingPlan(items, rule, reference_values, master.upm, profiles_dict, zone_max_height,
                       space_target(master, rule, advance_widths))
    cur_plan.from_zero = from_zero_active
    if from_zero_result is not None:
        cur_plan.side_h, cur_plan.side_source = from_zero_result.side_h, from_zero_result.source
        cur_plan.side_letters = from_zero_result.letters
        cur_plan.zero_scale, cur_plan.zero_stem = from_zero_result.scale, from_zero_result.stem
    return cur_plan


class _ZeroTargets:
    """References from scratch: `targets` — group → white; `source` — “set”,
    “hand” or “guess”; `letters` — sample letters; `side_h` — the same as
    white at the H side, 1/1000 em; `scale` — group → reference / guessed;
    `stem` — stem thickness, share of x-height (master position on weight axis)"""
    __slots__ = ("targets", "source", "letters", "side_h", "scale", "stem")


def _zero_targets(master, measurements, profiles_dict, sidebearing, xh, small_caps, is_cursive, scale_factor=None):
    """White area references for a font with no spacing, in order of priority:

    0. `scale` — correction to the value guessed from another master of the same font
       (`auto._carry_zero`): the number and own samples don't count then;
    1. `side` (font units, 0 — none) — number from the window: H is set with the median
       white of the `side` side, other groups — with the same correction to what
       would result without the number;
    2. letters spaced by the designer (`zero.hand_spaced`): the group's reference —
       median white of their sides, the other group — guessed with the same correction.
       Samples are aligned with all: leave them as is — and a letter of the same shape
       (h next to n) would be set differently than the sample;
    3. guessing from the shapes (`zero.guess`): white per line of the stripe, multiplied
       by the stripe height of the group (median across letters).

    White of the soft measure grows linearly with the sidebearing (by stripe height per unit).
    None — reference cannot be set"""
    from . import zero

    def current_sidebearing(rec):
        prof = profiles_dict.get(rec.gname)
        if prof is None:
            return None
        screen_edges = [(lhs + rec.advance - rhs) / 2.0 for lhs, rhs in zip(prof.left, prof.right) if lhs is not None]
        return sum(screen_edges) / len(screen_edges) if screen_edges else None

    # upright letter — measure of the number from the window and its form in the report
    straight_glyph = None
    for elem in (0x48, 0x49, 0x4E, 0x41D):
        rec = next((rec for rec in measurements if rec.codepoint == elem and rec.group_id == rec.right_group), None)
        if rec is not None and current_sidebearing(rec) is not None:
            straight_glyph = rec
            break

    # rule group for capitals and lowercase: in unicase all letters — in one
    group_id = {}
    for letter_case, sample_letters in (("upper", zero.CAPS), ("lower", zero.SMALL)):
        codepoints = {ord(val) for val in sample_letters} | {zero.TWINS[val] for val in sample_letters if val in zero.TWINS}
        own_pairs = [rec.group_id for rec in measurements if rec.codepoint in codepoints]
        if own_pairs and max(set(own_pairs), key=own_pairs.count) not in group_id.values():
            group_id[letter_case] = max(set(own_pairs), key=own_pairs.count)
    band = {}
    for grp in group_id.values():
        height_values = [wht for rec in measurements if rec.codepoint is not None and rec.group_id == grp for wht in (rec.left_height, rec.height_right)]
        if height_values:
            band[grp] = median(height_values)

    guessed_targets = {}
    sample_letters = zero.shapes(master, xh, small_caps)
    shape_list = zero.guess(master, xh, small_caps, is_cursive, sample_letters)
    for letter_case, grp in group_id.items():
        if shape_list.get(letter_case) and grp in band:
            guessed_targets[grp] = shape_list[letter_case] * band[grp]

    res = _ZeroTargets()
    res.targets, res.source, res.letters = dict(guessed_targets), "guess", ()
    stem_values = [shp["штамб"] for shp in (sample_letters["lower"] or sample_letters["upper"]).values()]
    res.stem = median(stem_values) if stem_values else None
    if scale_factor and guessed_targets:
        even = sum(scale_factor.values()) / len(scale_factor)
        res.targets = {grp: tok * scale_factor.get(grp, even) for grp, tok in guessed_targets.items()}
        res.source = "carried"
        sidebearing = 0
    hand_spaced_dict = {} if scale_factor else zero.hand_spaced(master)
    own_rule = {}
    for rec in measurements:
        hand_sides = hand_spaced_dict.get(rec.gname)
        if hand_sides and rec.group_id == rec.right_group:
            own_rule.setdefault(rec.group_id, []).extend(
                ib for ib, has_any in ((rec.white_left_side, hand_sides[0]), (rec.white_right_side, hand_sides[1])) if has_any)
    if own_rule:
        adjustments = []
        for grp, white_values in own_rule.items():
            res.targets[grp] = sum(white_values) / len(white_values)
            if guessed_targets.get(grp, 0) > 0:
                adjustments.append(res.targets[grp] / guessed_targets[grp])
        if adjustments:
            k = sum(adjustments) / len(adjustments)
            for grp in guessed_targets:
                if grp not in own_rule:
                    res.targets[grp] = guessed_targets[grp] * k
        res.source = "hand"
        res.letters = tuple(sorted(hand_spaced_dict))
    if sidebearing and straight_glyph is not None:
        dock_target = (straight_glyph.white_left_side + straight_glyph.white_right_side) / 2.0 + (sidebearing - current_sidebearing(straight_glyph)) * straight_glyph.left_height
        prev_val = res.targets.get(straight_glyph.group_id)
        k = dock_target / prev_val if prev_val and prev_val > 0 else 1.0
        res.targets = {grp: tok * k for grp, tok in res.targets.items()}
        res.targets[straight_glyph.group_id] = dock_target
        res.source = "set"
    if not res.targets:
        return None
    res.scale = {grp: res.targets[grp] / guess_val for grp, guess_val in guessed_targets.items() if guess_val > 0 and grp in res.targets}
    res.side_h = None
    if straight_glyph is not None and straight_glyph.group_id in res.targets:
        white_space = (straight_glyph.white_left_side + straight_glyph.white_right_side) / 2.0
        sidebearing_h = current_sidebearing(straight_glyph) + (res.targets[straight_glyph.group_id] - white_space) / straight_glyph.left_height
        res.side_h = sidebearing_h * 1000.0 / master.upm
    return res


def space_target(master, rule=None, advance_widths=None):
    """Target for word space width — share of the median lowercase; `widths` —
    glyph widths after calculation (with shared looseness lowercase are
    narrower, and space is measured by them)"""
    rule = rule or SpacingRule()
    space_widths = master.glyph(0x20)
    if space_widths is None:
        return None
    adv_width = master.advance(space_widths)
    if adv_width <= 0:
        return None
    median_value = median(lower_widths(master, LOWER, rule.robust_heights, advance_widths))
    if not median_value > 0:
        return None
    dock_target = rnd(median_value * rule.word_gap)
    exceeded = float(adv_width) - dock_target > dock_target * rule.word_gap_slack
    if exceeded and rule.word_gap_edge:
        # to the tolerance edge, one unit inward: a repeated calculation won't touch it
        dock_target = math.floor(dock_target * (1 + rule.word_gap_slack))
    return SpaceTarget(adv_width, int(dock_target), median_value, rule.word_gap, exceeded)


def lower_widths(master, grp, robust=False, advance_widths=None):
    from .geometry import contours_rect
    upm, small_caps, xh = heights(master, robust)
    small_caps = max(small_caps, xh + 1)
    res = []
    for codepoint, i in master.cmap.items():
        gl = master.glyphs[i]
        if skipped(codepoint, gl.contours, gl.advance):
            continue
        if group(codepoint, xh, small_caps, upm) != grp:
            continue
        bbox_rect = contours_rect(gl.contours)
        if bbox_rect is None or out_of_line(bbox_rect, small_caps if grp == UPPER else xh):
            continue
        res.append(float((advance_widths or {}).get(gl.name, gl.advance)))
    return res


# ── punctuation ──

class _Norm:
    __slots__ = ("median", "low", "high")

    def __init__(self, mst, idx, wht):
        self.median = mst
        self.low = idx
        self.high = wht

    def target(self, fraction):
        return min(max(fraction, self.low), self.high)


def _n(*values_per_master):
    return (_Norm(*values_per_master[:3]), _Norm(*values_per_master[3:]))


# left — sidebearing after a letter, right — before a letter; as shares of the gap
# between stems of "nn": median and quartiles from measurements of refined fonts
MARK_NORMS = {
    0x2E: _n(0.86, 0.83, 0.99, 0.92, 0.88, 0.99),     # .
    0x2C: _n(0.77, 0.70, 0.88, 0.91, 0.83, 0.98),     # ,
    0x3A: _n(0.99, 0.87, 1.13, 0.93, 0.88, 1.06),     # :
    0x3B: _n(0.88, 0.73, 1.05, 0.93, 0.83, 1.04),     # ;
    0x21: _n(1.06, 0.89, 1.20, 1.04, 0.93, 1.13),     # !
    0x3F: _n(0.74, 0.72, 0.80, 0.80, 0.78, 0.89),     # ?
    0x2026: _n(0.99, 0.95, 1.08, 1.06, 0.97, 1.13),   # …
    0xAB: _n(0.75, 0.67, 0.80, 0.80, 0.76, 0.83),     # «
    0xBB: _n(0.75, 0.72, 0.79, 0.79, 0.74, 0.84),     # »
    0x2039: _n(0.75, 0.67, 0.86, 0.82, 0.78, 0.91),   # ‹
    0x203A: _n(0.76, 0.72, 0.84, 0.80, 0.76, 0.89),   # ›
    0x201C: _n(0.75, 0.68, 0.87, 0.79, 0.74, 0.90),   # “
    0x201D: _n(0.74, 0.68, 0.90, 0.76, 0.72, 0.93),   # ”
    0x2018: _n(0.75, 0.65, 0.94, 0.82, 0.76, 0.92),   # ‘
    0x2019: _n(0.75, 0.69, 0.94, 0.79, 0.74, 0.93),   # ’
    0x22: _n(0.90, 0.76, 1.10, 0.93, 0.81, 1.03),     # "
    0x27: _n(0.86, 0.72, 1.10, 0.85, 0.79, 0.99),     # '
    0x28: _n(0.90, 0.79, 1.03, 0.70, 0.63, 0.79),     # (
    0x29: _n(0.63, 0.57, 0.71, 1.01, 0.83, 1.11),     # )
    0x5B: _n(1.10, 1.01, 1.19, 0.77, 0.69, 0.84),     # [
    0x5D: _n(0.71, 0.66, 0.75, 1.16, 1.06, 1.23),     # ]
    0x7B: _n(0.86, 0.78, 0.95, 0.83, 0.69, 0.90),     # {
    0x7D: _n(0.80, 0.73, 0.89, 0.88, 0.80, 0.95),     # }
    0x2D: _n(0.86, 0.69, 0.91, 0.87, 0.76, 0.93),     # -
    0x2013: _n(0.50, 0.49, 0.86, 0.55, 0.50, 0.93),   # –
    0x2014: _n(0.72, 0.49, 0.90, 0.78, 0.51, 0.94),   # —
    0x2F: _n(0.49, 0.29, 0.60, 0.64, 0.40, 0.71),     # /
    0x2A: _n(0.77, 0.70, 0.87, 0.84, 0.74, 0.89),     # *
    0x2022: _n(1.00, 0.84, 1.26, 1.02, 0.89, 1.30),   # •
    0xB7: _n(0.87, 0.84, 1.09, 0.92, 0.88, 1.06),     # ·
    0x25: _n(0.75, 0.70, 0.95, 0.79, 0.75, 1.01),     # %
    0x26: _n(0.77, 0.74, 0.83, 0.65, 0.51, 0.71),     # &
    0x40: _n(0.87, 0.78, 0.98, 0.88, 0.80, 1.00),     # @
    0x23: _n(0.67, 0.59, 0.77, 0.77, 0.66, 0.90),     # #
    0xA7: _n(0.79, 0.75, 0.86, 0.85, 0.81, 0.88),     # §
}

# Symbols — only for a font with no spacing of its own (`plan`, from scratch): there
# their current sidebearings mean nothing. Same shares of the "nn" gap, median and quartiles
# from 139 professional styles (measured 25.10.2026). A glyph with a code from
# symbols and punctuation that's neither here nor in `MARK_NORMS`
# is set by the general norm — the median of all glyphs in the tables
SYMBOL_NORMS = {
    0x2B: _n(0.85, 0.75, 1.01, 0.84, 0.76, 1.00),     # +
    0x2212: _n(0.86, 0.75, 1.03, 0.86, 0.76, 1.01),   # −
    0xD7: _n(0.99, 0.85, 1.12, 0.96, 0.87, 1.11),     # ×
    0xF7: _n(0.84, 0.74, 1.01, 0.85, 0.74, 1.00),     # ÷
    0x3D: _n(0.85, 0.75, 1.03, 0.87, 0.77, 1.03),     # =
    0x2260: _n(0.84, 0.70, 1.05, 0.85, 0.72, 1.06),   # ≠
    0x2248: _n(0.85, 0.69, 1.00, 0.90, 0.72, 1.02),   # ≈
    0x3C: _n(0.86, 0.75, 1.02, 0.88, 0.78, 1.00),     # <
    0x3E: _n(0.89, 0.75, 1.02, 0.86, 0.73, 1.01),     # >
    0x2264: _n(0.79, 0.71, 1.03, 0.88, 0.73, 1.02),   # ≤
    0x2265: _n(0.84, 0.73, 1.03, 0.86, 0.72, 1.02),   # ≥
    0xB1: _n(0.83, 0.74, 0.99, 0.85, 0.75, 0.99),     # ±
    0x7E: _n(0.84, 0.72, 0.99, 0.83, 0.71, 0.97),     # ~
    0x5E: _n(0.83, 0.71, 1.02, 0.84, 0.71, 1.00),     # ^
    0x7C: _n(1.11, 0.98, 1.45, 1.13, 0.99, 1.47),     # |
    0xA6: _n(1.10, 0.98, 1.38, 1.11, 0.99, 1.44),     # ¦
    0x5C: _n(0.61, 0.48, 0.90, 0.62, 0.47, 0.84),     # \
    0xAC: _n(0.86, 0.75, 1.00, 0.87, 0.78, 1.01),     # ¬
    0xB0: _n(0.87, 0.72, 1.02, 0.76, 0.64, 0.90),     # °
    0x2032: _n(0.95, 0.81, 1.11, 0.67, 0.44, 0.79),   # ′
    0x2033: _n(0.95, 0.80, 1.12, 0.73, 0.50, 0.83),   # ″
    0x24: _n(0.75, 0.70, 0.85, 0.79, 0.68, 0.89),     # $
    0x20AC: _n(0.58, 0.50, 0.66, 0.64, 0.51, 0.75),   # €
    0xA3: _n(0.66, 0.55, 0.79, 0.68, 0.55, 0.80),     # £
    0xA5: _n(0.58, 0.48, 0.75, 0.51, 0.27, 0.60),     # ¥
    0xA2: _n(0.83, 0.75, 0.95, 0.79, 0.70, 0.94),     # ¢
    0xA4: _n(0.74, 0.65, 0.87, 0.74, 0.66, 0.87),     # ¤
    0x20BD: _n(0.61, 0.54, 0.70, 0.69, 0.60, 0.80),   # ₽
    0xA9: _n(0.75, 0.68, 0.89, 0.75, 0.66, 0.85),     # ©
    0xAE: _n(0.79, 0.67, 0.92, 0.74, 0.63, 0.85),     # ®
    0x2122: _n(0.76, 0.66, 1.05, 0.77, 0.63, 0.97),   # ™
    0xB6: _n(0.74, 0.62, 0.88, 0.73, 0.55, 1.02),     # ¶
    0x2020: _n(0.79, 0.70, 0.93, 0.73, 0.60, 0.84),   # †
    0x2021: _n(0.72, 0.63, 0.83, 0.74, 0.59, 0.85),   # ‡
    0x2030: _n(0.72, 0.63, 0.87, 0.74, 0.65, 0.82),   # ‰
    0x2116: _n(0.78, 0.58, 1.06, 0.76, 0.65, 0.90),   # №
    0xB9: _n(0.86, 0.75, 1.03, 0.87, 0.68, 1.12),     # ¹
    0xB2: _n(0.69, 0.59, 0.83, 0.71, 0.54, 0.77),     # ²
    0xB3: _n(0.71, 0.62, 0.84, 0.70, 0.56, 0.81),     # ³
    0xBD: _n(0.82, 0.72, 0.90, 0.76, 0.68, 0.89),     # ½
    0xBC: _n(0.84, 0.76, 0.90, 0.79, 0.64, 0.90),     # ¼
    0xBE: _n(0.72, 0.63, 0.84, 0.75, 0.64, 0.86),     # ¾
    0xAA: _n(0.73, 0.64, 0.87, 0.64, 0.50, 0.78),     # ª
    0xBA: _n(0.73, 0.63, 0.87, 0.68, 0.57, 0.78),     # º
    0x2190: _n(0.76, 0.64, 1.05, 0.79, 0.71, 1.13),   # ←
    0x2192: _n(0.76, 0.64, 1.10, 0.80, 0.70, 1.07),   # →
    0x2191: _n(0.99, 0.84, 1.10, 1.02, 0.88, 1.16),   # ↑
    0x2193: _n(0.99, 0.89, 1.17, 1.01, 0.88, 1.14),   # ↓
    0x25CA: _n(0.75, 0.66, 0.86, 0.73, 0.66, 0.87),   # ◊
    0x221E: _n(0.76, 0.66, 0.86, 0.78, 0.68, 0.91),   # ∞
    0x2202: _n(0.71, 0.65, 0.82, 0.75, 0.67, 0.84),   # ∂
    0x2211: _n(0.65, 0.59, 0.79, 0.69, 0.61, 0.79),   # ∑
    0x220F: _n(0.74, 0.63, 0.99, 0.75, 0.66, 0.96),   # ∏
    0x221A: _n(0.66, 0.50, 0.78, 0.48, 0.29, 0.58),   # √
    0x222B: _n(0.50, 0.28, 0.68, 0.53, 0.30, 0.68),   # ∫
    0x201A: _n(0.72, 0.57, 0.84, 0.91, 0.80, 1.00),   # ‚
    0x201E: _n(0.70, 0.60, 0.79, 0.86, 0.76, 0.98),   # „
    0xBF: _n(0.70, 0.60, 0.80, 0.81, 0.73, 0.93),     # ¿
    0xA1: _n(0.92, 0.79, 1.06, 1.00, 0.85, 1.13),     # ¡
    0x5F: _n(0.47, 0.43, 0.50, 0.52, 0.49, 0.55),     # _
    0x60: _n(0.96, 0.67, 1.30, 1.02, 0.79, 1.35),     # `
    0xB4: _n(1.22, 0.93, 1.55, 0.79, 0.48, 1.10),     # ´
    0xA8: _n(0.85, 0.62, 1.18, 0.73, 0.48, 0.94),     # ¨
    0xAF: _n(0.80, 0.48, 1.04, 0.58, 0.39, 0.89),     # ¯
    0xB8: _n(0.84, 0.63, 1.28, 1.07, 0.86, 1.39),     # ¸
    0x2DC: _n(0.83, 0.54, 1.09, 0.64, 0.35, 0.94),    # ˜
    0x2D8: _n(0.93, 0.61, 1.25, 0.70, 0.42, 1.01),    # ˘
    0x2D9: _n(1.29, 0.98, 1.63, 1.05, 0.82, 1.46),    # ˙
    0x2DA: _n(1.05, 0.82, 1.35, 0.93, 0.69, 1.17),    # ˚
    0x2DB: _n(0.97, 0.68, 1.28, 1.06, 0.80, 1.41),    # ˛
    0x2DD: _n(0.93, 0.64, 1.21, 0.53, 0.07, 0.86),    # ˝
}
SYMBOL_DEFAULT = _n(0.79, 0.69, 0.89, 0.77, 0.67, 0.87)
# The general norm doesn't apply to glyphs with their own structure: box drawing and blocks
# touch at the edges, vertical and full-width forms — for East Asian
# letters, fraction and division slash overlap figures, separate accents (Sk)
# too widely spaced by the designers
SYMBOL_DEFAULT_SKIP = ((0x2500, 0x259F), (0xFE10, 0xFE1F), (0xFE30, 0xFE4F), (0x3000, 0x303F),
                       (0xFF00, 0xFFEF), (0x2044, 0x2044), (0x2215, 0x2215))


def _default_sign(codepoint):
    """A symbol codepoint that fits the general rule from scratch (`SYMBOL_DEFAULT`)"""
    import unicodedata
    if not is_sign(codepoint) or any(idx <= codepoint <= wht for idx, wht in SYMBOL_DEFAULT_SKIP):
        return False
    return unicodedata.category(chr(codepoint)) != "Sk"


def stem_sides(master, glyph, y):
    """Stem sidebearings at height y: from the glyph start to the ink and from
    the ink to the advance width end"""
    line_step = float(master.upm) / 200
    prof = ink_profile(master.glyphs[glyph].edges, y - line_step / 2, y + line_step / 2, line_step)
    if prof is None:
        return None
    left_xs = prof.left[0]
    right_xs = prof.right[0]
    if left_xs is None or right_xs is None:
        return None
    return (left_xs, float(master.advance(glyph)) - right_xs)


def _protruding_sides(master, glyph, side_values, top_y, rule):
    """Sidebearings of an upright letter for punctuation with overhang (window correction, outside
    the original rule): if the extreme point of the side lies in the middle of the line
    height (20–80%) and protrudes beyond the stem farther than a short serif
    (`serif_depth`), it is considered the edge of the letter. In a script font with an
    incoming arc, the tip of the arc at n is at 70% of x-height and 155 units to the left
    of the stem, and punctuation moved away from words by the stem (measured
    23.10.2026). Serifs (even long ones, 8–10% of em) and incoming strokes
    of italics stand at the baseline and top of the line—this does not apply to them"""
    prof = ink_profile(master.glyphs[glyph].edges, 0, top_y, float(master.upm) / 200)
    if prof is None:
        return side_values
    serif_val = rule.serif_depth * master.upm
    n = len(prof.left)

    def edge(fea_lines, extreme_selector):
        has_any = [(x, i) for i, x in enumerate(fea_lines) if x is not None]
        if not has_any:
            return None
        x, i = extreme_selector(has_any)
        return x if 0.2 * n <= i <= 0.8 * n else None

    left_xs, right_xs = side_values
    left_edge = edge(prof.left, min)
    right_edge = edge(prof.right, max)
    if left_edge is not None and left_xs - left_edge > serif_val:
        left_xs = left_edge
    if right_edge is not None:
        right_edge = float(master.advance(glyph)) - right_edge
        if right_xs - right_edge > serif_val:
            right_xs = right_edge
    return (left_xs, right_xs)


def mark_items(master, letters, threshold_val, xh, small_caps, rule=None, from_zero_active=False):
    """Spacing for punctuation marks — with codepoint and their variants without codepoint
    («parenleft.case» takes the norm of «(» and is measured against «H»).

    `from_scratch` — the font has no spacing of its own: current glyph sidebearings
    mean nothing, so the glyph is placed directly at the norm's median, without tolerance
    or limit; symbols (`SYMBOL_NORMS`) are added to punctuation marks, and
    other glyphs with codepoint are placed by the general norm (`SYMBOL_DEFAULT`)

    With overall looseness (the reference letter has `dense_left`/`dense_right`)
    whether the glyph is out of range is decided against the letter without looseness,
    and the looseness transfers to the glyph with the same share of counter: white area
    «letter + glyph» is compressed the same way as the gap between stems"""
    from .geometry import contours_rect

    def reference_glyph(codepoints, height_val, with_looseness=True):
        for elem in codepoints:
            i = master.glyph(elem)
            if i is None:
                continue
            side_values = stem_sides(master, i, height_val)
            if side_values is None:
                continue
            if rule is not None and rule.soft:
                side_values = _protruding_sides(master, i, side_values, 2 * height_val, rule)
            gname = master.name(i)
            own_letter = next((rec for rec in letters if rec.name == gname and not rec.derived), None)
            if own_letter is not None and own_letter.applied(threshold_val):
                dl, dr = own_letter.delta_left, own_letter.delta_right
                if not with_looseness:
                    dl -= own_letter.dense_left
                    dr -= own_letter.dense_right
                side_values = (side_values[0] + float(dl), side_values[1] + float(dr))
            return side_values
        return None

    lowercase_ref = reference_glyph([0x6E, 0x43D, 0x48, 0x41D], xh / 2, False)
    uppercase_ref = reference_glyph([0x48, 0x41D], small_caps / 2, False)
    if uppercase_ref is None:
        uppercase_ref = lowercase_ref
    if lowercase_ref is None and uppercase_ref is None:
        return []
    lowercase_ref_sb = reference_glyph([0x6E, 0x43D, 0x48, 0x41D], xh / 2)
    cap_reference = reference_glyph([0x48, 0x41D], small_caps / 2)
    if cap_reference is None:
        cap_reference = lowercase_ref_sb

    norms = dict(MARK_NORMS)
    if from_zero_active:
        norms.update(SYMBOL_NORMS)
    already_added = {rec.name for rec in letters}
    base_codes = {}
    for codepoint in sorted(master.cmap):
        if codepoint in norms:
            base_codes.setdefault(master.name(master.cmap[codepoint]), codepoint)
    res = []
    for i in range(master.num_glyphs):
        gname = master.name(i)
        if gname in already_added:
            continue
        codepoints = master.codes_by_glyph.get(i)
        own_code = next((elem for elem in codepoints if elem in norms), None) if codepoints else None
        norm = None
        is_cap_case = False
        if own_code is not None:
            norm = norms[own_code]
        elif codepoints is None and "." in gname:
            point = gname.index(".")
            base_item = gname[:point]
            if base_item in base_codes:
                norm = norms[base_codes[base_item]]
                filename_suffix = gname[point:].lower()
                is_cap_case = "case" in filename_suffix or "cap" in filename_suffix
        elif from_zero_active and codepoints and any(_default_sign(elem) for elem in codepoints):
            own_code = next(elem for elem in codepoints if _default_sign(elem))
            norm = SYMBOL_DEFAULT
        side_values = uppercase_ref if is_cap_case else lowercase_ref
        sidebearings_ref = cap_reference if is_cap_case else lowercase_ref_sb
        if side_values is None:
            side_values = uppercase_ref if uppercase_ref is not None else lowercase_ref
            sidebearings_ref = cap_reference if cap_reference is not None else lowercase_ref_sb
        if norm is None or side_values is None:
            continue
        # composite glyph follows the base; from scratch the base symbol may not be in
        # calculation (½ from .numr and .dnom) — then it is set to the target automatically
        if master.component_bases(i) and not from_zero_active:
            continue
        advance = master.advance(i)
        bbox_rect = contours_rect(master.contours(i))
        if advance <= 0 or bbox_rect is None:
            continue
        lsb = irnd(bbox_rect[0])
        rsb = advance - irnd(bbox_rect[2])
        total_white = side_values[0] + side_values[1]
        if not total_white > 0:
            continue
        left_xs = (side_values[1] + float(lsb)) / total_white
        right_xs = (float(rsb) + side_values[0]) / total_white
        row_limit = total_white / 2

        def sidebearing(fraction, idx, prev_val, stem_value):
            if from_zero_active:
                return prev_val + irnd(idx.median * total_white - stem_value - float(prev_val))
            skew_offset = min(max(idx.target(fraction) * total_white - stem_value - float(prev_val), -row_limit), row_limit)
            return prev_val + irnd(skew_offset)

        new_left = sidebearing(left_xs, norm[0], lsb, side_values[1])
        new_right = sidebearing(right_xs, norm[1], rsb, side_values[0])
        density_left = density_right = 0
        if sidebearings_ref is not None and sidebearings_ref != side_values:
            # looseness: a glyph keeps its share of the counter (new if changed)
            needs_edit = max(abs(new_left - lsb), abs(new_right - rsb)) >= threshold_val
            if not needs_edit:
                new_left, new_right = lsb, rsb
            fraction_l = norm[0].target(left_xs) if needs_edit else left_xs
            fraction_r = norm[1].target(right_xs) if needs_edit else right_xs
            counter_ref = sidebearings_ref[0] + sidebearings_ref[1]
            density_left = irnd(fraction_l * (counter_ref - total_white) - (sidebearings_ref[1] - side_values[1]))
            density_right = irnd(fraction_r * (counter_ref - total_white) - (sidebearings_ref[0] - side_values[0]))
            new_left += density_left
            new_right += density_right
        ink = advance - lsb - rsb
        res.append(SpacingItem(gname, own_code, OTHER, advance, lsb, rsb, 0.0, 0.0,
                                 new_left, new_right, new_left + ink + new_right,
                                 dense_left=density_left, dense_right=density_right))
    return res


def figure_items(master, rule, reference_values, references_exact, measurements, line_step, clamped_shift, threshold_val, even, fixed):
    """Proportional figures 0–9 (window correction, outside the original rule):
    white in the strip from baseline to the median of figure tops, target — white per
    line of the group whose height the figures match: above midpoint between x-height and
    small caps — capitals, below — lowercase (no such group — the other).
    Monospaced figures (tabular) are not touched. In the original rule figures
    are not measured at all, and file kerning is replaced entirely — in fonts where
    figure pairs were kerned, they spread apart (test on 56 fonts 24.10.2026:
    figure evenness 18.7 % vs. 16.0 % in originals; with this and kerning of
    figure pairs — 12.2 %)"""
    from .geometry import contours_rect
    is_digit = []
    for elem in range(0x30, 0x3A):
        i = master.glyph(elem)
        if i is None or master.component_bases(i):
            continue
        bbox_rect = contours_rect(master.contours(i))
        if bbox_rect is None or master.advance(i) <= 0:
            continue
        is_digit.append((elem, i, bbox_rect))
    if len(is_digit) < 10 or len({master.advance(i) for _, i, _ in is_digit}) == 1:
        return []
    top_y = median([rgt[3] for _, _, rgt in is_digit])
    _, small_caps, xh = heights(master, rule.robust_heights)
    grp = UPPER if top_y >= (xh + small_caps) / 2 else LOWER
    if grp not in reference_values:
        grp = LOWER if grp == UPPER else UPPER
    if grp not in reference_values:
        return []
    height_values = [rec.left_height for rec in measurements if rec.group_id == grp]
    if not height_values:
        return []
    height_val = median(height_values)
    per_row = reference_values[grp] / height_val
    per_row_flat = references_exact[grp] / height_val
    upm = float(master.upm)
    res = []
    for elem, i, bbox_rect in is_digit:
        gl = master.glyphs[i]
        if gl.name in fixed:
            continue
        prof = ink_profile(gl.edges, 0.0, top_y, line_step)
        if prof is None:
            continue
        lhs, rhs, wht = white_soft(prof, float(gl.advance), rule, upm) if rule.soft \
            else white(prof, float(gl.advance), rule.depth * upm)
        if not wht > 0:
            continue
        lsb = irnd(bbox_rect[0])
        rsb = gl.advance - irnd(bbox_rect[2])
        density_left = density_right = 0
        if even:
            new_left = irnd(float(lsb) + clamped_shift(per_row_flat - lhs / wht, grp))
            new_right = irnd(float(rsb) + clamped_shift(per_row_flat - rhs / wht, grp))
            if rule.per_side:
                new_left = new_left if abs(new_left - lsb) >= threshold_val else lsb
                new_right = new_right if abs(new_right - rsb) >= threshold_val else rsb
            elif max(abs(new_left - lsb), abs(new_right - rsb)) < threshold_val:
                new_left, new_right = lsb, rsb
            density_left = density_right = irnd(per_row - per_row_flat)
            new_left += density_left
            new_right += density_right
        else:
            new_left = irnd(float(lsb) + clamped_shift(per_row - lhs / wht, grp))
            new_right = irnd(float(rsb) + clamped_shift(per_row - rhs / wht, grp))
            if rule.per_side and max(abs(new_left - lsb), abs(new_right - rsb)) >= threshold_val:
                new_left = new_left if abs(new_left - lsb) >= threshold_val else lsb
                new_right = new_right if abs(new_right - rsb) >= threshold_val else rsb
        ink = gl.advance - lsb - rsb
        res.append(SpacingItem(gl.name, elem, OTHER, gl.advance, lsb, rsb, lhs, rhs,
                                 new_left, new_right, new_left + ink + new_right,
                                 dense_left=density_left, dense_right=density_right))
    return res


def is_digit_name(name):
    """Digit by glyph name: «one.tf», «two.tnum», «uni0033.osf»"""
    chunks = [elem for elem in name.split(".") if elem]
    base_item = chunks[0] if chunks else name
    if base_item in ("zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"):
        return True
    if base_item.startswith("uni003") and len(base_item) == 7 and is_number(ord(base_item[-1])):
        return True
    return False


def is_number_code(code):
    return _valid_scalar(code) and is_number(code)
