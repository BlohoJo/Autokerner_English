"""Calculation and writing settings — what the user chooses in the window.

Rule numbers by default — the original rule as is; on top of it the window
by default enables corrections: the space is narrowed only to the tolerance
edge, figures with comma and period don't collide, the font's usual pocket is
taken by the median, punctuation at different heights (quote and
comma) don't go under each other, marks, separate accents and “_” are not
kerned, a pair is not pushed apart more than 150 1/1000 em; from 0.4 —
proportional figures are set and kerned, a glyph is not squeezed by a neighbor
above and below, the Looseness slider moves all glyphs in a group at once.
Density by default — the font's own density, as in the original rule
(in 0.4.0–0.4.1 it was 10% higher; from 0.5.0 again its own); a font with no
spacing is set from scratch (`zero`).
`Options.classic()` — the original rule without corrections:
with it the result matches the original calculation to the unit. Presets (“Text”,
“Display”, “Light kerning”) — starting points, after choosing any
slider can be moved.
"""

import json

from .kerning import (FIGURES_OFF, FIGURES_RULE, FIGURES_SAFE, NEUTRAL_MAX, NEUTRAL_MEDIAN, KernLaw,
                      KernRule)
from .spacing import SpacingRule

REPLACE, MERGE = "replace", "merge"
# figures with comma, period, colon: as in the rule, no collisions, no kerning
FIGURES = (FIGURES_RULE, FIGURES_SAFE, FIGURES_OFF)
ALL, SELECTED = "all", "selected"


class Options:
    # what to calculate
    spacing = True
    space = True
    kerning = True
    # which glyphs and masters
    glyphs = ALL                 # ALL | SELECTED (selected in the font window)
    keep_marked = False          # keep glyphs with a color mark
    keep_metric_keys = True      # keep glyphs with FontLab metrics formulas
    nbsp_follows_space = True    # no-break space as wide as the space
    masters = None               # master names; None — all
    # spacing rule
    looseness = 0                # looseness, %: −20 tighter … +20 looser
    spacing_threshold = 12       # change a glyph if a sidebearing is off by this much (1/1000 em)
    word_gap = 47                # space — share of median lowercase, %
    space_edge = True            # wide word space — to tolerance edge (True) or to target (False)
    # kerning rule
    kern_strength = 100          # strength: what share of the pocket to close, %
    kern_threshold = 8           # pairs smaller than this are not written (1/1000)
    kern_clearance = 25          # the ink of a pair never comes closer than this (1/1000)
    kern_precision = 10          # class precision (1/1000)
    kern_limit = 12000           # glyph pair limit; 0 — no limit
    kern_round = 1               # rounding step for values, units
    kern_max_tight = 0           # never tighter than (1/1000); 0 — no cap
    kern_max_loose = 150         # never looser than (1/1000); 0 — no limit
    kern_figures = FIGURES_SAFE  # figures with , . : — as in the rule, no collisions, no kerning
    # corrections to the base rule (not shown in the window; see classic)
    kern_neutral = NEUTRAL_MEDIAN  # the font's typical pocket — median of reference pairs
    kern_marks_apart = True      # quote and comma do not tuck under each other
    kern_skip_nontext = True     # marks, separate accents and '_' are not kerned
    spacing_optical = True       # white at the edge — soft, with shelter (tasks #1, #2)
    kern_lower_overhang = True   # f tail over lowercase is not kerned (task #3)
    heights_by_letters = True    # x-height and small caps checked against median letter tops
    kern_guard_body = True       # letters are loosened only for collision in the text line body
    italic_slant = True          # italic is measured along the slant angle
    spacing_cursive = True       # for script structure, white after entry — from the body
    spacing_density = 0          # overall window density, %: the Looseness slider is counted from it
    spacing_even_density = True  # looseness moves all glyphs in a group, threshold — only alignment
    spacing_figures = True       # proportional figures — by their group's rule
    kern_figure_pairs = True     # proportional figures are kerned with each other
    kern_enclosure = True        # a glyph is not squeezed by a neighbor's ink from above or below
    spacing_per_side = False     # threshold — per side (experience: closer to a good font designer,
                                 # but aligns uneven fonts worse — 21 of 50 measured 25.10.2026)
    kern_below_cut = True        # descenders below the neighbor's baseline form no pocket (j, y, Q)
    spacing_from_zero = True     # font with no spacing — space from scratch (`zero`)
    spacing_side_h = 0           # from zero: white at H side, 1/1000 em; 0 — from sample letters or by shape
    kern_mode = REPLACE          # REPLACE — replace entirely; MERGE — add to it

    FIELDS = ("spacing", "space", "kerning", "glyphs", "keep_marked", "keep_metric_keys",
              "nbsp_follows_space", "masters", "looseness", "spacing_threshold", "word_gap",
              "kern_strength", "kern_threshold", "kern_clearance", "kern_precision", "kern_limit",
              "kern_round", "kern_max_tight", "kern_figures", "kern_mode", "space_edge",
              "kern_neutral", "kern_marks_apart", "kern_max_loose", "kern_skip_nontext",
              "spacing_optical", "kern_lower_overhang", "heights_by_letters",
              "kern_guard_body", "italic_slant", "spacing_cursive", "spacing_density",
              "spacing_even_density", "spacing_figures", "kern_figure_pairs", "kern_enclosure",
              "spacing_per_side", "kern_below_cut", "spacing_from_zero", "spacing_side_h")

    def __init__(self, **kw):
        for k, v in kw.items():
            if k not in self.FIELDS:
                raise KeyError(k)
            setattr(self, k, v)

    def to_dict(self):
        return {k: getattr(self, k) for k in self.FIELDS}

    @classmethod
    def from_dict(cls, d):
        """Tolerant of old and foreign entries: unknown items are skipped"""
        o = cls()
        for k in cls.FIELDS:
            if k in d:
                setattr(o, k, d[k])
        return o

    def to_json(self):
        return json.dumps(self.to_dict(), ensure_ascii=False)

    @classmethod
    def from_json(cls, text):
        try:
            return cls.from_dict(json.loads(text))
        except (ValueError, TypeError):
            return cls()

    # ── into calculation rules ──

    @classmethod
    def classic(cls, **kw):
        """Source rule without window adjustments — for checking against the source calculation"""
        o = cls(kern_figures=FIGURES_RULE, space_edge=False, kern_neutral=NEUTRAL_MAX,
                nbsp_follows_space=False, kern_marks_apart=False, kern_max_loose=0,
                kern_skip_nontext=False, spacing_optical=False, kern_lower_overhang=False,
                heights_by_letters=False, kern_guard_body=False, italic_slant=False,
                spacing_cursive=False, spacing_density=0, spacing_even_density=False,
                spacing_figures=False, kern_figure_pairs=False, kern_enclosure=False,
                spacing_per_side=False, kern_below_cut=False, spacing_from_zero=False)
        for k, v in kw.items():
            setattr(o, k, v)
        return o

    def spacing_rule(self):
        return SpacingRule(threshold=self.spacing_threshold, word_gap=self.word_gap / 100.0,
                           word_gap_edge=bool(self.space_edge), soft=bool(self.spacing_optical),
                           robust_heights=bool(self.heights_by_letters), slant=bool(self.italic_slant),
                           cursive=bool(self.spacing_cursive), even_density=bool(self.spacing_even_density),
                           figures=bool(self.spacing_figures), per_side=bool(self.spacing_per_side),
                           from_zero="auto" if self.spacing_from_zero else False,
                           side_h=float(self.spacing_side_h or 0))

    def kern_rule(self):
        return KernRule(threshold=self.kern_threshold, visible=self.kern_precision,
                        exception_limit=self.kern_limit or None)

    def kern_law(self):
        return KernLaw(threshold=self.kern_threshold, strength=self.kern_strength / 100.0,
                       clearance=self.kern_clearance, figures=self.kern_figures,
                       neutral=self.kern_neutral, marks_apart=bool(self.kern_marks_apart),
                       skip_nontext=bool(self.kern_skip_nontext),
                       lower_overhang=bool(self.kern_lower_overhang),
                       robust_heights=bool(self.heights_by_letters),
                       guard_body=bool(self.kern_guard_body), slant=bool(self.italic_slant),
                       figure_pairs=bool(self.kern_figure_pairs), enclosure=bool(self.kern_enclosure),
                       below_cut=bool(self.kern_below_cut))

    def total_looseness(self):
        """Calculation looseness as a share: the window's overall density and the slider together
        (density 0 and slider −10 → −0.1; density −10 and slider +10 → −0.01)"""
        return (1.0 + self.spacing_density / 100.0) * (1.0 + self.looseness / 100.0) - 1.0

    def is_default_rule(self):
        """Rule numbers — as by default (window adjustments not counted)"""
        d = Options()
        return all(getattr(self, k) == getattr(d, k) for k in (
            "looseness", "spacing_threshold", "word_gap", "space_edge", "kern_strength", "kern_threshold",
            "kern_clearance", "kern_precision", "kern_limit", "kern_round", "kern_max_tight",
            "kern_max_loose", "kern_figures"))


# Presets: name → rule fields
PRESETS = {
    "default": {},
    "display": {"looseness": -8, "kern_strength": 120, "kern_clearance": 15, "kern_threshold": 5,
                "kern_precision": 5, "kern_limit": 0},
    "light": {"kern_strength": 80, "kern_threshold": 15, "kern_precision": 20, "kern_limit": 3000,
              "kern_round": 5},
}

PRESET_TITLES = {
    "default": ("Text — default rule", "Text — default rule"),
    "display": ("Display — tighter, stronger kerning", "Display — tighter, stronger kerning"),
    "light": ("Light kerning — small file", "Light kerning — small file"),
}

PRESET_NOTES = {
    "default": ("For running text and most fonts.",
                "For running text and most fonts."),
    "display": ("For large sizes: spacing −8%, stronger kerning, smaller clearance, finer classes, unlimited pairs — a "
                "bigger file.",
                "For large sizes: spacing −8%, stronger kerning, smaller clearance, finer classes, "
                "unlimited pairs — a bigger file."),
    "light": ("Only visible pairs, values in steps of 5, up to 3,000 glyph pairs — for the web and small files.",
              "Only visible pairs, values in steps of 5, up to 3,000 glyph pairs — for the web and small files."),
}


def preset(name, base=None):
    """Preset settings on top of `base` (what to calculate, glyphs and masters unchanged)"""
    o = Options.from_dict(base.to_dict()) if base is not None else Options()
    d = Options()
    for k in ("looseness", "spacing_threshold", "word_gap", "space_edge", "kern_strength", "kern_threshold",
              "kern_clearance", "kern_precision", "kern_limit", "kern_round", "kern_max_tight",
              "kern_max_loose", "kern_figures"):
        setattr(o, k, getattr(d, k))
    for k, v in PRESETS.get(name, {}).items():
        setattr(o, k, v)
    return o
