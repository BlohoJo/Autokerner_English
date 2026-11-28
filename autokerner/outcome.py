"""What will end up in the font after writing — for the live preview, edit tables, and
the writing itself. Without FontLab: input — calculation result, masters, and old
kerning (`fontlab_bridge.OldKerning` or any object with `value`, `has`,
`count`).
"""

from .kerning import estimate_size, merge_pairs, replace_pairs
from .options import MERGE, REPLACE

# How kerning is written
WHOLE = "whole"          # the old is removed, classes and pairs from the calculation are written
MISSING = "missing"      # add: pairs from the calculation that have no value of their own in the font
SELECTED = "selected"    # replace pairs with selected glyphs, leave the rest alone

DEFAULT_TEXT = "AVATAR Type, Tokyo LTV «Ау» Wavy ТАУ ГОРА Учёт: Тётя «Гугл» 7,4 rv."


def kept_glyphs(master, marked):
    """Glyphs whose kerning is not touched: those with a color mark and those that follow
    a marked base — a letter with accents by Unicode (Á after A) and a composite
    glyph whose first component is marked. This is the accepted way to kern accents —
    in one class with the base; their sidebearings already follow the base"""
    from .unicode_props import base_code
    помечены = set(marked)
    вышло = set(помечены)
    if not помечены:
        return вышло
    по_коду = {код: master.name(i) for код, i in master.cmap.items()}
    for i, знак in enumerate(master.glyphs):
        if знак.name in вышло:
            continue
        if any(по_коду.get(base_code(код)) in помечены for код in знак.codes):
            вышло.add(знак.name)
            continue
        базы = master.component_bases(i)
        if базы and master.name(базы[0]) in помечены:
            вышло.add(знак.name)
    return вышло


def write_mode(options, old, only=None):
    """How kerning is written: `WHOLE`, `MISSING`, or `SELECTED`.

    Nothing to add to if there's no kerning on any master — then it's
    written entirely (as classes, not thousands of glyph pairs)"""
    if only:
        return MISSING if options.kern_mode == MERGE else SELECTED
    if options.kern_mode == MERGE and any(k.count for k in old):
        return MISSING
    return WHOLE


def kern_after(plan, old, w, mode, only=None, rejected=(), writes=None):
    """Pair value after writing on master w: `value(left, right)`.
    `old` — old kerning of this master; `rejected` — pairs “l|r” removed
    in the window (stay as they were); `writes` — pairs that will be written in
    `MISSING` and `SELECTED` modes (`pair_writes`): with them the answer is exact even
    when some pairs didn't fit the limit"""
    def value(левый, правый):
        ключ = левый + "|" + правый
        if rejected and ключ in rejected:
            return old.value(левый, правый)
        if writes is not None:
            числа = writes.get(ключ)
            return числа[w] if числа is not None else old.value(левый, правый)
        if only and левый not in only and правый not in only:
            return old.value(левый, правый)
        if mode == MISSING and old.has(левый, правый):
            return old.value(левый, правый)
        return plan.value(левый, правый, w)
    return value


def pair_writes(plan, names, coded, old, mode, limit=None, only=None, rejected=()):
    """Glyph pairs to be written in `MISSING` and `SELECTED` modes:
    ({“left|right”: [values by masters]}, how many exceeded the limit).
    `names` and `coded` — font glyphs in order and whether they have a code;
    `old` — previous kerning by masters"""
    only = set(only) if only else None
    if mode == MISSING:
        пары, усечено = merge_pairs(plan, names, coded, lambda л, п: any(k.has(л, п) for k in old),
                                    limit, only)
    else:
        пары, усечено = replace_pairs(plan, names, coded, lambda л, п, w: old[w].value(л, п),
                                      only, limit)
    for к in rejected:
        пары.pop(к, None)
    return пары, усечено


def size_estimate(plan, mode, pairs=None):
    """Roughly how much the written kerning of one master will take, bytes"""
    if mode == WHOLE:
        return estimate_size(plan)
    return 3 * len(pairs or ())


def changed_pairs(names, before, after, top=300, glyph=None):
    """Pairs whose value changes: [(left, right, was, will be)] from
    large changes. `glyph` — only pairs with this glyph (all, no
    limit); otherwise — `top` largest among `names`"""
    вышло = []
    if glyph is not None:
        ключи = [(glyph, п) for п in names] + [(л, glyph) for л in names if л != glyph]
    else:
        ключи = ((л, п) for л in names for п in names)
    for л, п in ключи:
        было, стало = before(л, п), after(л, п)
        if было != стало:
            вышло.append((-abs(стало - было), л, п, было, стало))
            if glyph is None and len(вышло) > top * 8:
                вышло.sort()
                del вышло[top:]
    вышло.sort()
    if glyph is None:
        del вышло[top:]
    return [(л, п, было, стало) for _, л, п, было, стало in вышло]


def parse_text(text, master):
    """String — into glyph names of the master. “/name” — glyph by name (up to space
    or next “/”), “//” — the slash itself; a character with no glyph is skipped"""
    имена = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] != "/" and not text[i + 1].isspace():
            j = i + 1
            while j < n and text[j] != "/" and not text[j].isspace():
                j += 1
            имя = text[i + 1:j]
            if master.by_name(имя) is not None:
                имена.append(имя)
            i = j + 1 if j < n and text[j].isspace() else j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 1
        k = master.glyph(ord(c))
        if k is not None:
            имена.append(master.name(k))
        i += 1
    return имена


def layout(names, master, kern=None):
    """Positions of string glyphs: [(name, x)] and string width. `kern(l, r)` —
    pair kerning (None — no kerning)"""
    места = []
    x = 0
    прежний = None
    for имя in names:
        i = master.by_name(имя)
        if i is None:
            continue
        if прежний is not None and kern is not None:
            x += kern(прежний, имя)
        места.append((имя, x))
        x += master.advance(i)
        прежний = имя
    return места, x


def spacing_after(result, w, rejected=()):
    """Sidebearing edits of master w after writing: name → (shift, width), without
    glyphs removed in the window"""
    вышло = {}
    for имя, по_мастерам in result.spacing.items():
        место = по_мастерам.get(w)
        if место is not None and имя not in rejected:
            вышло[имя] = место
    return вышло


__all__ = ["WHOLE", "MISSING", "SELECTED", "REPLACE", "MERGE", "DEFAULT_TEXT", "write_mode",
           "kern_after", "pair_writes", "size_estimate", "changed_pairs", "parse_text", "layout",
           "spacing_after"]
