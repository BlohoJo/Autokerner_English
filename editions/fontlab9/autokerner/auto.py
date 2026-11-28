"""Auto-calculation for all masters: spacing and word space, then kerning.

Port of the original rule to Python. Spacing — each master by its own
calculation; a glyph is changed on all masters if it's off on at least one
(otherwise there would be a kink along the axis). A font with no spacing
is spaced from scratch, and the correction to the guessed density is shared
per axis (`_carry_zero`). Kerning is measured on masters
rewritten with the new sidebearings, classes are shared by all masters, values
per master.
"""

import copy
import math

from .kerning import KernLaw, KernRule, adjust_values, make_matrix, matrix_names, plan_variable
from .spacing import SpacingRule, plan as spacing_plan
from .geometry import contours_rect, irnd


class AutoResult:
    """Calculation result.

    `spacing` — name → {master number: (outline shift, width)};
    `space` — {master number: space width}, if space is edited;
    `kern` — `KernPlanVariable`; `plans` — spacing plans by masters (for
    the “before / after” window)."""

    def __init__(self, weights, spacing, space, kern, plans):
        self.weights = weights
        self.spacing = spacing
        self.space = space
        self.kern = kern
        self.plans = plans
        # figures that meet via comma, period, colon (see kerning.number_separators)
        self.collisions = []

    def to_json(self):
        """Same format as the check file `авторасчёт.json`"""
        spacing = {}
        for gname, per_master_dict in self.spacing.items():
            row_items = []
            for w, (dx, adv_width) in sorted(per_master_dict.items()):
                row_items += [self.weights[w], {"dx": dx, "advance": adv_width}]
            spacing[gname] = row_items
        space = []
        for w, adv_width in sorted(self.space.items()):
            space += [self.weights[w], adv_width]
        k = self.kern
        return {
            "spacing": spacing,
            "space": space,
            "kern": {
                "weights": list(k.weights),
                "leftClass": dict(k.left_class),
                "rightClass": dict(k.right_class),
                "cells": {str(pair_key): values_per_master for pair_key, values_per_master in k.cells.items()},
                "pairs": dict(k.pairs),
                "precision": k.precision,
                "truncated": k.truncated,
            },
        }


def _along_stem(stem_value, stem_anchors):
    """Adjustment of master with stem `stem` by anchors [(stem, {group:
    adjustment})]: between anchors — logarithmic by stem thickness, beyond
    the extremes — same as at the extreme"""
    stem_anchors = sorted(stem_anchors, key=lambda ob: ob[0])
    if stem_value <= stem_anchors[0][0]:
        return dict(stem_anchors[0][1])
    if stem_value >= stem_anchors[-1][0]:
        return dict(stem_anchors[-1][1])
    for (w1, preset1), (stem2, preset2) in zip(stem_anchors, stem_anchors[1:]):
        if w1 <= stem_value <= stem2:
            t = (stem_value - w1) / (stem2 - w1) if stem2 > w1 else 0.0
            return {grp: math.exp(math.log(preset1.get(grp, preset2.get(grp))) * (1 - t) + math.log(preset2.get(grp, preset1.get(grp))) * t)
                    for grp in set(preset1) | set(preset2)}
    return dict(stem_anchors[-1][1])


def _carry_zero(masters, plan_list, rule_copy, looseness, fixed, component_metrics=False):
    """From scratch with multiple masters: correction to the guessed density — from
    sample letters or a number from the window — shared per axis. The master with
    samples (with a number — the median by stem thickness) keeps its density, the
    rest take its correction to their guessed one; between multiple anchors
    the correction goes by stem thickness. Otherwise the weight with samples would
    stand out, and a number would give all weights the same H sidebearing (measured 26.10.2026)"""
    zero_masters = [w for w, rhs in enumerate(plan_list) if rhs.from_zero and rhs.zero_scale and rhs.zero_stem]
    if len(zero_masters) < 2:
        return plan_list
    if rule_copy.side_h:
        by_stem = sorted(zero_masters, key=lambda w: plan_list[w].zero_stem)
        stem_anchors = [by_stem[(len(by_stem) - 1) // 2]]
    else:
        stem_anchors = [w for w in zero_masters if plan_list[w].side_source == "hand"]
    if not stem_anchors:
        return plan_list
    res = list(plan_list)
    for w in zero_masters:
        if w in stem_anchors:
            continue
        own_rule = copy.copy(rule_copy)
        own_rule.side_h = 0.0
        own_rule.zero_scale = _along_stem(plan_list[w].zero_stem, [(plan_list[ob].zero_stem, plan_list[ob].zero_scale)
                                                           for ob in stem_anchors])
        res[w] = spacing_plan(masters[w], own_rule, looseness, fixed,
                                component_metrics=component_metrics)
    return res


def _nbsp(masters, space_widths, fixed):
    """Edits to no-break space (U+00A0): width as the space of the same
    master (the new one, if the space is changed). Empty — already equal, glyph missing or
    one glyph at both codes"""
    m0 = masters[0]
    i, j = m0.glyph(0x20), m0.glyph(0xA0)
    if i is None or j is None or i == j or m0.name(j) in fixed:
        return {}
    gname = m0.name(j)
    per_master_dict = {}
    for w, cur_master in enumerate(masters):
        a, b = cur_master.glyph(0x20), cur_master.by_name(gname)
        if a is None or b is None or cur_master.contours(b):
            return {}
        per_master_dict[w] = (0, space_widths.get(w, cur_master.advance(a)))
    if all(masters[w].advance(masters[w].by_name(gname)) == adv_width
           for w, (_, adv_width) in per_master_dict.items()):
        return {}
    return {gname: per_master_dict}


def run(masters, spacing_rule=None, kern_rule=None, progress=None, kern=True, options=None,
        fixed=(), component_metrics=False):
    """Auto-calculation. `masters` — masters of one font (`model.Master`) with one
    set of glyph names; `progress(text)` — progress messages (throws
    an exception — calculation stops).

    `options` — window settings (`options.Options`): what to calculate, rule and
    writing; without them — the original rule. `fixed` — glyphs whose sidebearings
    are not touched (user choice: not selected, with a mark, with a metrics
    formula, unchecked in the edits window)"""
    looseness, round_to, max_tight, max_loose = 0.0, 1, 0, 0
    do_spacing = do_space = True
    kern_law_obj = None
    if options is not None:
        spacing_rule = options.spacing_rule()
        kern_rule = options.kern_rule()
        kern_law_obj = options.kern_law()
        looseness = options.total_looseness()
        do_spacing, do_space, kern = options.spacing, options.space, options.kerning
        round_to, max_tight, max_loose = options.kern_round, options.kern_max_tight, options.kern_max_loose
    rule_copy = spacing_rule or SpacingRule()
    kern_options = kern_rule or KernRule()
    say = progress or (lambda text_str: None)
    master_weights = [m.weight for m in masters]
    fixed = frozenset(fixed)

    # ── spacing on each master ──
    plan_list = []
    for seq_no, cur_master in enumerate(masters):
        say("spacing: master %d of %d" % (seq_no + 1, len(masters)))
        plan_list.append(spacing_plan(cur_master, rule_copy, looseness, fixed,
                                  component_metrics=component_metrics))
    plan_list = _carry_zero(masters, plan_list, rule_copy, looseness, fixed,
                        component_metrics=component_metrics)
    edited_names = set()
    if do_spacing:
        for cur_plan in plan_list:
            for gl in cur_plan.deviating:
                edited_names.add(gl.name)
    placements = {}
    for gname in sorted(edited_names):
        per_master_dict = {}
        for w, cur_plan in enumerate(plan_list):
            gl = cur_plan.item(gname)
            if gl is None:
                continue
            per_master_dict[w] = (gl.delta_left, gl.target_advance)
        placements[gname] = per_master_dict

    # ── word space: changed on all masters if off on at least one ──
    space_widths = {}
    i = masters[0].glyph(0x20) if masters else None
    if i is not None and masters[0].name(i) in fixed:
        do_space = False
    if do_space and any(rhs.space is not None and rhs.space.deviating for rhs in plan_list):
        for w, cur_plan in enumerate(plan_list):
            if cur_plan.space is not None:
                space_widths[w] = cur_plan.space.target

    # ── no-break space as wide as the space (outside the original rule:
    # different widths are a common error, caught by FontBakery checks) ──
    if options is not None and options.space and options.nbsp_follows_space:
        placements.update(_nbsp(masters, space_widths, fixed))

    if not kern:
        return AutoResult(master_weights, placements, space_widths, None, plan_list)

    # ── kerning by aligned sidebearings ──
    if kern_law_obj is None:
        kern_law_obj = KernLaw(threshold=kern_options.threshold)
    matrix_list = []
    shared = None
    for w, cur_master in enumerate(masters):
        metric_edits = {}
        for gname, per_master_dict in placements.items():
            placement_val = per_master_dict.get(w)
            i = cur_master.by_name(gname)
            if placement_val is None or i is None or contours_rect(cur_master.contours(i)) is None:
                continue
            metric_edits[gname] = placement_val
        if w in space_widths:
            i = cur_master.glyph(0x20)
            if i is not None:
                metric_edits[cur_master.name(i)] = (0, space_widths[w])
        aligned_master = cur_master.with_metrics(metric_edits)
        if shared is None:
            shared = matrix_names(aligned_master, kern_law_obj)

        def step_fn(lhs, n, w=w):
            say("kerning: master %d of %d, glyph %d of %d" % (w + 1, len(masters), lhs + 1, n))

        kern_matrix = make_matrix(aligned_master, kern_law_obj, shared, step_fn)
        matrix_list.append(adjust_values(kern_matrix, round_to, irnd(max_tight * cur_master.upm / 1000.0),
                                     irnd(max_loose * cur_master.upm / 1000.0)))
    say("kerning: classes for all masters")
    cur_plan = plan_variable(matrix_list, master_weights, masters[0].upm, kern_options, progress=progress)
    result_obj = AutoResult(master_weights, placements, space_widths, cur_plan, plan_list)
    # figures that meet via comma, period, colon — worst across masters
    worst_depths = {}
    for kern_matrix in matrix_list:
        for lhs, rgt, rhs, recursion_depth in kern_matrix.collisions:
            worst_depths[(lhs, rgt, rhs)] = max(recursion_depth, worst_depths.get((lhs, rgt, rhs), 0))
    result_obj.collisions = sorted(((elem[0], elem[1], elem[2], grp) for elem, grp in worst_depths.items()), key=lambda val: -val[3])
    return result_obj
