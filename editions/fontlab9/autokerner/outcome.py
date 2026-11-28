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
    marked_set = set(marked)
    res = set(marked_set)
    if not marked_set:
        return res
    by_code = {codepoint: master.name(i) for codepoint, i in master.cmap.items()}
    for i, gl in enumerate(master.glyphs):
        if gl.name in res:
            continue
        if any(by_code.get(base_code(codepoint)) in marked_set for codepoint in gl.codes):
            res.add(gl.name)
            continue
        component_bases_list = master.component_bases(i)
        if component_bases_list and master.name(component_bases_list[0]) in marked_set:
            res.add(gl.name)
    return res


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
    def value(is_left, right_name):
        pair_key = is_left + "|" + right_name
        if rejected and pair_key in rejected:
            return old.value(is_left, right_name)
        if writes is not None:
            values_per_master = writes.get(pair_key)
            return values_per_master[w] if values_per_master is not None else old.value(is_left, right_name)
        if only and is_left not in only and right_name not in only:
            return old.value(is_left, right_name)
        if mode == MISSING and old.has(is_left, right_name):
            return old.value(is_left, right_name)
        return plan.value(is_left, right_name, w)
    return value


def pair_writes(plan, names, coded, old, mode, limit=None, only=None, rejected=()):
    """Glyph pairs to be written in `MISSING` and `SELECTED` modes:
    ({“left|right”: [values by masters]}, how many exceeded the limit).
    `names` and `coded` — font glyphs in order and whether they have a code;
    `old` — previous kerning by masters"""
    only = set(only) if only else None
    if mode == MISSING:
        pair_dict, truncated_count = merge_pairs(plan, names, coded, lambda lhs, rhs: any(k.has(lhs, rhs) for k in old),
                                    limit, only)
    else:
        pair_dict, truncated_count = replace_pairs(plan, names, coded, lambda lhs, rhs, w: old[w].value(lhs, rhs),
                                      only, limit)
    for elem in rejected:
        pair_dict.pop(elem, None)
    return pair_dict, truncated_count


def size_estimate(plan, mode, pairs=None):
    """Roughly how much the written kerning of one master will take, bytes"""
    if mode == WHOLE:
        return estimate_size(plan)
    return 3 * len(pairs or ())


def changed_pairs(names, before, after, top=300, glyph=None):
    """Pairs whose value changes: [(left, right, was, will be)] from
    large changes. `glyph` — only pairs with this glyph (all, no
    limit); otherwise — `top` largest among `names`"""
    res = []
    if glyph is not None:
        pair_keys_iter = [(glyph, rhs) for rhs in names] + [(lhs, glyph) for lhs in names if lhs != glyph]
    else:
        pair_keys_iter = ((lhs, rhs) for lhs in names for rhs in names)
    for lhs, rhs in pair_keys_iter:
        prev_val, next_val = before(lhs, rhs), after(lhs, rhs)
        if prev_val != next_val:
            res.append((-abs(next_val - prev_val), lhs, rhs, prev_val, next_val))
            if glyph is None and len(res) > top * 8:
                res.sort()
                del res[top:]
    res.sort()
    if glyph is None:
        del res[top:]
    return [(lhs, rhs, prev_val, next_val) for _, lhs, rhs, prev_val, next_val in res]


def parse_text(text, master):
    """String — into glyph names of the master. “/name” — glyph by name (up to space
    or next “/”), “//” — the slash itself; a character with no glyph is skipped"""
    name_set = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "/" and i + 1 < n and text[i + 1] != "/" and not text[i + 1].isspace():
            j = i + 1
            while j < n and text[j] != "/" and not text[j].isspace():
                j += 1
            gname = text[i + 1:j]
            if master.by_name(gname) is not None:
                name_set.append(gname)
            i = j + 1 if j < n and text[j].isspace() else j
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            i += 1
        k = master.glyph(ord(c))
        if k is not None:
            name_set.append(master.name(k))
        i += 1
    return name_set


def layout(names, master, kern=None):
    """Positions of string glyphs: [(name, x)] and string width. `kern(l, r)` —
    pair kerning (None — no kerning)"""
    placements = []
    x = 0
    previous_owner = None
    for gname in names:
        i = master.by_name(gname)
        if i is None:
            continue
        if previous_owner is not None and kern is not None:
            x += kern(previous_owner, gname)
        placements.append((gname, x))
        x += master.advance(i)
        previous_owner = gname
    return placements, x


def spacing_after(result, w, rejected=()):
    """Sidebearing edits of master w after writing: name → (shift, width), without
    glyphs removed in the window"""
    res = {}
    for gname, per_master_dict in result.spacing.items():
        placement_val = per_master_dict.get(w)
        if placement_val is not None and gname not in rejected:
            res[gname] = placement_val
    return res


__all__ = ["WHOLE", "MISSING", "SELECTED", "REPLACE", "MERGE", "DEFAULT_TEXT", "write_mode",
           "kern_after", "pair_writes", "size_estimate", "changed_pairs", "parse_text", "layout",
           "spacing_after"]
