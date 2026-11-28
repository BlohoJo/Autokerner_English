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
    вышло = []
    for k in range(n):
        y = y0 + (k + 0.5) * (y1 - y0) / n
        пересеч = []
        for низ, верх, ax, ay, bx, by in edges:
            if низ <= y < верх:
                пересеч.append((ax + (bx - ax) * (y - ay) / (by - ay), 1 if by > ay else -1))
        пересеч.sort()
        отрезки, обм, начало = [], 0, None
        for x, d in пересеч:
            было = обм
            обм += d
            if было == 0 and обм != 0:
                начало = x
            elif было != 0 and обм == 0 and начало is not None:
                отрезки.append((начало, x))
                начало = None
        вышло.append((y, отрезки))
    return вышло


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
    ряды = _rows(e, 0.0, h, NR)
    внутри, снаружи, штамб, отрезков, промежуток = [], [], [], [], []
    for _y, о in ряды[NR // 4:3 * NR // 4]:
        if not о:
            continue
        ш = о[-1][1] - о[0][0]
        снаружи.append(ш)
        внутри.append(ш - sum(b - a for a, b in о))
        штамб.append(о[0][1] - о[0][0])
        отрезков.append(len(о))
        промежуток.append(max([о[k + 1][0] - о[k][1] for k in range(len(о) - 1)] or [0.0]))
    if len(снаружи) < NR // 4:
        return None
    с_чернилами = [о for _y, о in ряды if о]
    чернила = sum(b - a for о in с_чернилами for a, b in о)
    периметр = sum(math.hypot(bx - ax, by - ay) for _n, _v, ax, ay, bx, by in e)
    return {"внутри": sum(внутри) / len(внутри) / h, "снаружи": sum(снаружи) / len(снаружи) / h,
            "штамб": median(штамб) / h, "промежуток": median(промежуток) / h,
            "отрезков": sum(отрезков) / float(len(отрезков)),
            "насыщ": чернила / ((x1 - x0) * len(с_чернилами)), "ширина": (x1 - x0) / h,
            "периметр": периметр / h, "контуров": len(glyph.contours)}


def shapes(master, рост, капитель):
    """Latin letter shapes (or Cyrillic of the same design): {“upper”: {letter: shape},
    “lower”: {...}}. Lowercase code leading to uppercase glyph (unicase) is not measured"""
    вышло = {"upper": {}, "lower": {}}
    прописные = set()
    for регистр, буквы, h in (("upper", CAPS, капитель), ("lower", SMALL, рост)):
        for с in буквы:
            i = master.glyph(ord(с))
            if i is None and с in TWINS:
                i = master.glyph(TWINS[с])
            if i is None or (регистр == "lower" and i in прописные):
                continue
            if регистр == "upper":
                прописные.add(i)
            форма = letter_shape(master.glyphs[i], h)
            if форма:
                вышло[регистр][с] = форма
    return вышло


def _log(x):
    return math.log(max(x, 1e-4))


def _apply(модель, x):
    return модель[0] + sum(w * v for w, v in zip(модель[1], x))


def _letter_medians(модель, формы, лучших=8):
    """Estimates from the group's letters one by one: median of the `best` most reliable ones —
    by their dependence on the letter's counter and by the share of it"""
    по_просвету, по_доле = [], []
    for с in sorted(формы):
        б = формы[с]
        if с not in модель or б["внутри"] <= 0.005:
            continue
        a, b, разброс, доля, разброс_доли = модель[с]
        x = _log(б["внутри"])
        по_просвету.append((разброс, a + b * x))
        по_доле.append((разброс_доли, x + доля))
    if not по_просвету:
        return [0.0, 0.0]
    return [median([v for _р, v in sorted(по_просвету)[:лучших]]), median([v for _р, v in sorted(по_доле)[:лучших]])]


def _set_features(формы, наклон, рукописный, рост_к_капители):
    """Group preset features are medians over the letters; None — fewer than eight letters"""
    б = list(формы.values())
    if len(б) < 8:
        return None
    просветы = [v["внутри"] for v in б if v["внутри"] > 0.005]
    return [_log(median(просветы)) if просветы else _log(0.05), _log(median([v["штамб"] for v in б])),
            _log(median([v["насыщ"] for v in б])), _log(median([v["ширина"] for v in б])),
            median([v["отрезков"] for v in б]),
            _log(median([v["периметр"] / max(0.05, v["ширина"]) for v in б])), median([v["контуров"] for v in б]),
            наклон, 1.0 if рукописный else 0.0, рост_к_капители]


def guess(master, рост, капитель, рукописный=False, формы=None):
    """Density by shape — white per line of a band, in font units:
    {“upper”: …, “lower”: …}. The mean of three estimates (in logarithms, `zero_model`):
    by the H counter, by the four letters H, O, n, o, and by all letters of the group with
    the preset's features; an estimate that can't be measured doesn't count. Groups
    for which none succeeded are not in the result"""
    формы = формы or shapes(master, рост, капитель)
    наклон = abs(float(getattr(master, "italic_angle", 0.0) or 0.0)) / 10
    # no lowercase (all-caps font) x-height — same as small caps: x-height share — as in the preset
    рост_к_капители = _log(рост / капитель) if формы["lower"] else MODEL["x_to_cap"]
    H = формы["upper"].get("H")
    по_H = [_log(H["промежуток"])] if H and H["промежуток"] > 0 else None
    четыре = []
    for с, регистр in (("H", "upper"), ("O", "upper"), ("n", "lower"), ("o", "lower")):
        б = формы[регистр].get(с)
        if not б:
            четыре = None
            break
        четыре += [_log(б["внутри"]), _log(б["снаружи"]), _log(max(б["штамб"], 0.01))]
    if четыре is not None:
        четыре += [наклон, рост_к_капители]
    вышло = {}
    for регистр, h in (("upper", капитель), ("lower", рост)):
        модель = MODEL[регистр]
        оценки = []
        if по_H:
            оценки.append(_apply(модель["H"], по_H))
        if четыре:
            оценки.append(_apply(модель["four"], четыре))
        набор = _set_features(формы[регистр], наклон, рукописный, рост_к_капители)
        if набор:
            оценки.append(_apply(модель["set"], набор + _letter_medians(модель["letters"], формы[регистр])))
        if оценки:
            y = min(max(sum(оценки) / len(оценки), модель["limits"][0]), модель["limits"][1])
            вышло[регистр] = math.exp(y) * h
    return вышло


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
    допуск = HAND_MIN * master.upm / 1000.0
    поля, образцы = {}, set()
    for с in CAPS + SMALL + "".join(chr(к) for к in range(0x410, 0x450)):
        i = master.glyph(ord(с))
        if i is None or i in поля:
            continue
        рамка = contours_rect(master.contours(i))
        if рамка is None:
            continue
        поля[i] = (рамка[0], master.advance(i) - рамка[2])
        if с in HAND_LETTERS:
            образцы.add(i)
    if len(поля) < 10:
        return {}
    л0 = median([л for л, _ in поля.values()])
    п0 = median([п for _, п in поля.values()])
    свои = {i: (abs(л - л0) > допуск, abs(п - п0) > допуск) for i, (л, п) in поля.items()}
    вышло = {master.name(i): свои[i] for i in образцы if any(свои[i])}
    if sum(1 for i in свои if any(свои[i])) > HAND_MAX * len(поля):
        return {}
    return вышло


def _grid(master, знаки):
    """Pixel font: almost all contour segments are an integer number of steps
    of a coarse grid (step from `GRID_MIN` em; the grid may be offset)"""
    отрезки = []
    for i in знаки:
        for контур in master.contours(i):
            прежняя = None
            for команда in контур.commands:
                точки = [p for p in команда[1:] if isinstance(p, tuple) and len(p) == 2]
                if not точки:
                    continue
                p = точки[-1]
                if прежняя is not None:
                    for d in (abs(p[0] - прежняя[0]), abs(p[1] - прежняя[1])):
                        if d > 0.5:
                            отрезки.append(d)
                прежняя = p
    if len(отрезки) < 40:
        return False
    допуск = max(1.0, master.upm / 1000.0)
    for шаг in range(int(master.upm * 0.2), max(2, int(master.upm * GRID_MIN)) - 1, -1):
        на_сетке = sum(1 for d in отрезки if abs(d - round(d / шаг) * шаг) <= допуск)
        if на_сетке >= 0.95 * len(отрезки):
            return True
    return False


def unspaced(master, letters="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"):
    """A font with no spacing: most letters have zero sidebearings or nearly
    all have identical ones (as set by an editor or generator before the letters
    are spaced). Monospaced and pixel fonts don't fall into this: their identical
    sidebearings are intentional (measurement 25.10.2026: in a sample of 321 fonts,
    22 pixel and monospaced fonts looked like this)"""
    допуск = UNSPACED_EQUAL * master.upm / 1000.0
    поля, знаки, ширины = [], [], set()
    for с in letters:
        i = master.glyph(ord(с))
        if i is None:
            continue
        рамка = contours_rect(master.contours(i))
        if рамка is None:
            continue
        поля.append((рамка[0], master.advance(i) - рамка[2]))
        знаки.append(i)
        ширины.add(master.advance(i))
    if len(поля) < 10 or len(ширины) <= 2:
        return False
    нули = sum(1 for л, п in поля if abs(л) <= допуск and abs(п) <= допуск)
    л0 = median([л for л, _ in поля])
    п0 = median([п for _, п in поля])
    равные = sum(1 for л, п in поля if abs(л - л0) <= допуск and abs(п - п0) <= допуск)
    if нули < UNSPACED_ZERO * len(поля) and равные < UNSPACED_SAME * len(поля):
        return False
    return not _grid(master, знаки)
