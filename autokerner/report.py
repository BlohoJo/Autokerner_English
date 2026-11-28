"""“Was / will be”: what the calculation will change in the font — in numbers and tables.

Without FontLab: input — calculation result (`auto.AutoResult`) and old kerning
of masters (any object with `value(left, right)`, `count`, `classes`).
"""

# Pairs by which kerning is judged by eye (control pairs of the source program)
CONTROL_PAIRS = [
    ("A", "V"), ("A", "W"), ("A", "T"), ("A", "Y"), ("F", "a"), ("L", "T"),
    ("P", "a"), ("T", "a"), ("T", "o"), ("V", "a"), ("W", "a"), ("Y", "o"),
    ("r", "."), ("y", ","), ("f", ")"), ("L", "V"), ("к", "о"),
    ("Г", "а"), ("Г", "у"), ("У", "ж"), ("Т", "а"), ("Т", "о"),
    ("Л", "о"), ("Р", "."), ("У", ","), ("А", "У"), ("Д", "А"),
    ("Ь", "Т"), ("ъ", "е"), ("«", "А"), ("У", "»"), ("7", ","),
    ("Г", "."), ("L", "’"), ("!", "»"),
]

# How many pairs to iterate for "largest changes" — beyond that a sample of masters
PAIR_BUDGET = 4000000


class SpacingChange:
    __slots__ = ("name", "master", "lsb", "rsb", "advance", "new_lsb", "new_rsb", "new_advance")

    @property
    def size(self):
        return max(abs(self.new_lsb - self.lsb), abs(self.new_rsb - self.rsb))


class Report:
    """Numbers of the “was / will be” window.

    `spacing` — sidebearing edits (`SpacingChange`) of all masters, from large;
    `space` — [(master, was, will be)]; `kern_before` — [(master, pairs,
    classes)]; `kern_after` — numbers of the new writing; `control` —
    control pairs [(text, [(was, will be) by masters])]; `pair_changes` —
    largest pair changes [(left, right, master, was, will be)]."""

    def __init__(self):
        self.masters = []
        self.glyphs = 0
        self.spacing = []
        self.spacing_glyphs = 0
        self.space = []
        self.kern_before = []
        self.kern_after = {}
        self.control = []
        self.pair_changes = []


def build(masters, result, old_kerning, top=25, after=None):
    """`masters` — calculation masters; `old_kerning` — by masters, objects
    with `value`, `count`, `classes`; `after(w)` — pair value after writing on
    master w, `value(left, right)` (by default — calculation plan: as
    when writing entirely)"""
    отчёт = Report()
    отчёт.masters = [m.label for m in masters]
    отчёт.glyphs = len(masters[0].glyphs) if masters else 0

    # ── sidebearings ──
    for w, план in enumerate(result.plans):
        for имя in result.spacing:
            знак = план.item(имя)
            if знак is None or w not in result.spacing[имя]:
                continue
            правка = SpacingChange()
            правка.name, правка.master = имя, masters[w].label
            правка.lsb, правка.rsb, правка.advance = знак.lsb, знак.rsb, знак.advance
            правка.new_lsb, правка.new_rsb, правка.new_advance = (
                знак.target_lsb, знак.target_rsb, знак.target_advance)
            отчёт.spacing.append(правка)
    отчёт.spacing.sort(key=lambda п: (-п.size, п.name, п.master))
    отчёт.spacing_glyphs = len(result.spacing)

    # ── word space ──
    for w, m in enumerate(masters):
        if w in result.space:
            i = m.glyph(0x20)
            отчёт.space.append((m.label, m.advance(i) if i is not None else None, result.space[w]))

    # ── kerning ──
    k = result.kern
    for w, m in enumerate(masters):
        отчёт.kern_before.append((m.label, old_kerning[w].count, old_kerning[w].classes))
    if k is None:
        return отчёт
    if after is None:
        def after(w):
            return lambda л, п: k.value(л, п, w)
    станет = [after(w) for w in range(len(masters))]
    отчёт.kern_after = {
        "left": len(k.left_members), "right": len(k.right_members),
        "cells": len(k.cells), "pairs": len(k.pairs),
        "precision": k.precision, "truncated": k.truncated,
    }
    m0 = masters[0]
    for л, п in CONTROL_PAIRS:
        a, b = m0.glyph(ord(л)), m0.glyph(ord(п))
        if a is None or b is None:
            continue
        левый, правый = m0.name(a), m0.name(b)
        ряд = [(old_kerning[w].value(левый, правый), станет[w](левый, правый))
               for w in range(len(masters))]
        отчёт.control.append((л + п, ряд))

    # largest changes — among glyphs with a code that are in the new kerning
    кернятся = set(k.left_class) | set(k.right_class)
    for ключ in k.pairs:
        л, п = ключ.split("|")
        кернятся.add(л)
        кернятся.add(п)
    имена = [g.name for g in m0.glyphs if g.codes and g.name in кернятся]
    веса = list(range(len(masters)))
    if len(имена) ** 2 * len(веса) > PAIR_BUDGET and len(веса) > 2:
        веса = [0, len(masters) - 1]
    лучшие = []
    for w in веса:
        old = old_kerning[w]
        for л in имена:
            for п in имена:
                было = old.value(л, п)
                стало = станет[w](л, п)
                разница = abs(стало - было)
                if разница:
                    лучшие.append((разница, л, п, w, было, стало))
        лучшие.sort(key=lambda x: -x[0])
        del лучшие[top * 4:]
    лучшие.sort(key=lambda x: (-x[0], x[1], x[2], x[3]))
    отчёт.pair_changes = [(л, п, masters[w].label, было, стало)
                          for _, л, п, w, было, стало in лучшие[:top]]
    return отчёт
