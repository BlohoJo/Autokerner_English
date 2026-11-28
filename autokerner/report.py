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
    report_obj = Report()
    report_obj.masters = [m.label for m in masters]
    report_obj.glyphs = len(masters[0].glyphs) if masters else 0

    # ── sidebearings ──
    for w, cur_plan in enumerate(result.plans):
        for gname in result.spacing:
            gl = cur_plan.item(gname)
            if gl is None or w not in result.spacing[gname]:
                continue
            spacing_edit = SpacingChange()
            spacing_edit.name, spacing_edit.master = gname, masters[w].label
            spacing_edit.lsb, spacing_edit.rsb, spacing_edit.advance = gl.lsb, gl.rsb, gl.advance
            spacing_edit.new_lsb, spacing_edit.new_rsb, spacing_edit.new_advance = (
                gl.target_lsb, gl.target_rsb, gl.target_advance)
            report_obj.spacing.append(spacing_edit)
    report_obj.spacing.sort(key=lambda rhs: (-rhs.size, rhs.name, rhs.master))
    report_obj.spacing_glyphs = len(result.spacing)

    # ── word space ──
    for w, m in enumerate(masters):
        if w in result.space:
            i = m.glyph(0x20)
            report_obj.space.append((m.label, m.advance(i) if i is not None else None, result.space[w]))

    # ── kerning ──
    k = result.kern
    for w, m in enumerate(masters):
        report_obj.kern_before.append((m.label, old_kerning[w].count, old_kerning[w].classes))
    if k is None:
        return report_obj
    if after is None:
        def after(w):
            return lambda lhs, rhs: k.value(lhs, rhs, w)
    after_values = [after(w) for w in range(len(masters))]
    report_obj.kern_after = {
        "left": len(k.left_members), "right": len(k.right_members),
        "cells": len(k.cells), "pairs": len(k.pairs),
        "precision": k.precision, "truncated": k.truncated,
    }
    m0 = masters[0]
    for lhs, rhs in CONTROL_PAIRS:
        a, b = m0.glyph(ord(lhs)), m0.glyph(ord(rhs))
        if a is None or b is None:
            continue
        is_left, right_name = m0.name(a), m0.name(b)
        row_items = [(old_kerning[w].value(is_left, right_name), after_values[w](is_left, right_name))
               for w in range(len(masters))]
        report_obj.control.append((lhs + rhs, row_items))

    # largest changes — among glyphs with a code that are in the new kerning
    kerned_glyphs = set(k.left_class) | set(k.right_class)
    for pair_key in k.pairs:
        lhs, rhs = pair_key.split("|")
        kerned_glyphs.add(lhs)
        kerned_glyphs.add(rhs)
    name_set = [g.name for g in m0.glyphs if g.codes and g.name in kerned_glyphs]
    master_weights = list(range(len(masters)))
    if len(name_set) ** 2 * len(master_weights) > PAIR_BUDGET and len(master_weights) > 2:
        master_weights = [0, len(masters) - 1]
    top_changes = []
    for w in master_weights:
        old = old_kerning[w]
        for lhs in name_set:
            for rhs in name_set:
                prev_val = old.value(lhs, rhs)
                next_val = after_values[w](lhs, rhs)
                difference = abs(next_val - prev_val)
                if difference:
                    top_changes.append((difference, lhs, rhs, w, prev_val, next_val))
        top_changes.sort(key=lambda x: -x[0])
        del top_changes[top * 4:]
    top_changes.sort(key=lambda x: (-x[0], x[1], x[2], x[3]))
    report_obj.pair_changes = [(lhs, rhs, masters[w].label, prev_val, next_val)
                          for _, lhs, rhs, w, prev_val, next_val in top_changes[:top]]
    return report_obj
