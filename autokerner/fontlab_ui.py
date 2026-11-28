"""Script window in FontLab 8.

The layout follows the user's work: on the left — what to do and how
(at the top the main things: what to calculate, then which glyphs and masters, below the rule;
fine-tuning is collapsed), on the right — what will come out (summary in numbers, live
preview, edits with checkboxes), at the bottom — progress and buttons. The font is changed
only by Apply; Revert rolls back the last write.

The window is non-modal: while it's open, you can select glyphs in the font window.
Calculation runs in the main thread — FontLab otherwise doesn't let you touch the font — and
the window responds between steps (`processEvents`); Stop interrupts the calculation.
Buttons don't respond to Enter: Enter in the search field shouldn't write the
font.
"""

import html
import os
import re
import sys
import time
import traceback

from . import EMAIL, SITE_URL, SUPPORT_URL, __version__, export
from .auto import run
from .fontlab_bridge import FontSource, OldKerning
from .geometry import contours_rect, irnd
from .options import (ALL, FIGURES, MERGE, PRESET_NOTES, PRESET_TITLES, PRESETS, REPLACE, SELECTED, Options,
                      preset)
from .kerning import keep_pairs
from .outcome import (DEFAULT_TEXT, MISSING, WHOLE, changed_pairs, kept_glyphs, kern_after, layout,
                      pair_writes, parse_text, size_estimate, spacing_after, write_mode)
from .outcome import SELECTED as SELECTED_PAIRS
from .report import build

_TEXT = {
    "title": ("Autokerner", "Autokerner"),
    "masters_n": ("masters: %d", "masters: %d"),
    "glyphs_n": ("glyphs: %d", "glyphs: %d"),
    "no_font": ("Open a font in FontLab and run the script again.",
                "Open a font in FontLab and run the script again."),
    # ── left: what to do ──
    "sec_what": ("What to do", "What to do"),
    "do_spacing": ("Spacing — sidebearings", "Spacing — sidebearings"),
    "do_spacing_tip": ("Left and right sidebearings of every glyph by white area, on all masters. Accented and "
                       "composite glyphs follow their base.",
                       "Left and right sidebearings of every glyph by white area, on all masters. "
                       "Accented and composite glyphs follow their base."),
    "do_space": ("Word space width", "Word space width"),
    "do_space_tip": ("Space width as a share of the median lowercase width (see Fine-tuning). Changed only if the "
                     "space is clearly wider than the rule.",
                     "Space width as a share of the median lowercase width (see Fine-tuning). "
                     "Changed only if the space is clearly wider than the rule."),
    "do_kerning": ("Kerning — classes and pairs", "Kerning — classes and pairs"),
    "do_kerning_tip": ("Kerning is measured with the new sidebearings: classes shared by all masters, values per "
                       "master.", "Kerning is measured with the new sidebearings: classes shared by all "
                       "masters, values per master."),
    "mode_label": ("The font's own kerning:", "The font's own kerning:"),
    "mode_replace": ("Replace entirely", "Replace entirely"),
    "mode_merge": ("Add to it", "Add to it"),
    "mode_replace_note": ("Existing kerning pairs and classes are removed, the new ones are written.",
                          "Existing kerning pairs and classes are removed, the new ones are written."),
    "mode_merge_note": ("Your pairs and classes stay as they are; only pairs you don't have are added (as glyph "
                        "pairs). An empty kerning is written entirely.",
                        "Your pairs and classes stay as they are; only pairs you don't have are added "
                        "(as glyph pairs). An empty kerning is written entirely."),
    "sec_where": ("Which glyphs", "Which glyphs"),
    "glyphs_all": ("All glyphs", "All glyphs"),
    "glyphs_sel": ("Only those selected in the font window", "Only those selected in the font window"),
    "glyphs_sel_n": ("Only those selected in the font window (now: %d)",
                     "Only those selected in the font window (now: %d)"),
    "glyphs_sel_tip": ("Only the selected glyphs are respaced; kerning is written as glyph pairs with them, the rest "
                       "is left alone. The selection is read when you press Calculate.",
                       "Only the selected glyphs are respaced; kerning is written as glyph pairs with them, "
                       "the rest is left alone. The selection is read when you press Calculate."),
    "keep_formula": ("Keep glyphs with metrics formulas", "Keep glyphs with metrics formulas"),
    "keep_formula_tip": ("Glyphs whose sidebearing or width is a FontLab formula (=H, =n+10): a change would override "
                         "it.",
                         "Glyphs whose sidebearing or width is a FontLab formula (=H, =n+10): "
                         "a change would override it."),
    "keep_marked": ("Keep glyphs with a color mark", "Keep glyphs with a color mark"),
    "keep_marked_tip": ("Flag hand-tuned glyphs with a color (Glyph → Flag) — the calculation leaves both their "
                        "sidebearings and their kerning alone: pairs with them stay as they were, and so do those of "
                        "accented letters built on them. If a neighbour gets new sidebearings, these pairs keep their "
                        "numbers but the gap may look different.",
                        "Flag hand-tuned glyphs with a color (Glyph → Flag) — the calculation leaves both their "
                        "sidebearings and their kerning alone: pairs with them stay as they were, and so do "
                        "those of accented letters built on them. If a neighbour gets new sidebearings, these "
                        "pairs keep their numbers but the gap may look different."),
    "nbsp": ("No-break space as wide as the space", "No-break space as wide as the space"),
    "nbsp_tip": ("Different widths of space and no-break space are a common error (FontBakery checks it).",
                 "Different widths of space and no-break space are a common error (FontBakery checks it)."),
    "sec_masters": ("Masters", "Masters"),
    "sec_rule": ("Rule", "Rule"),
    "preset": ("Preset:", "Preset:"),
    "custom": ("Custom", "Custom"),
    "custom_note": ("Numbers changed by hand.", "Numbers changed by hand."),
    "fine": ("Fine-tuning", "Fine-tuning"),
    "sub_spacing": ("Spacing", "Spacing"),
    "looseness": ("Looseness", "Looseness"),
    "looseness_tip": ("Tighter (−) or looser (+) overall: the white-area target is scaled by 1 + share. 0 keeps the "
                      "font's own colour. All glyphs of a group move alike.",
                      "Tighter (−) or looser (+) overall: the white-area target is scaled by 1 + share. "
                      "0 keeps the font's own colour. All glyphs of a group move alike."),
    "threshold": ("Sensitivity", "Sensitivity"),
    "threshold_tip": ("A glyph is changed if a sidebearing is off by more than this many 1/1000 em. Smaller — more "
                      "changes.",
                      "A glyph is changed if a sidebearing is off by more than this many 1/1000 em. "
                      "Smaller — more changes."),
    "word_gap": ("Space — share of lowercase", "Space — share of lowercase"),
    "word_gap_tip": ("Target space width — this share of the median lowercase width.",
                     "Target space width — this share of the median lowercase width."),
    "space_fit": ("Wide word space", "Wide word space"),
    "space_fit_items": ("narrow to the tolerance edge|narrow to the target", "narrow to the tolerance edge|narrow to the target"),
    "space_fit_tip": ("A word space more than a quarter wider than the target is narrowed. “To the tolerance edge” is "
                      "cautious: the space stays at the upper edge of the tolerance. “To the target” goes all the way, "
                      "as in the original rule: tighter setting, good for condensed and display faces.",
                      "A word space more than a quarter wider than the target is narrowed. “To the tolerance edge” is "
                      "cautious: the space stays at the upper edge of the tolerance. “To the target” goes all the way, "
                      "as in the original rule: tighter setting, good for condensed and display faces."),
    "sub_kerning": ("Kerning", "Kerning"),
    "strength": ("Strength", "Strength"),
    "strength_tip": ("How much of the white pocket between glyphs to close: 100% — the rule, more — stronger pairs.", "How much of the white pocket between glyphs to close: "
                     "100% — the rule, more — stronger pairs."),
    "kthreshold": ("Skip pairs below", "Skip pairs below"),
    "kthreshold_tip": ("Pairs smaller than this (1/1000 em) are not written.",
                       "Pairs smaller than this (1/1000 em) are not written."),
    "clearance": ("Clearance", "Clearance"),
    "clearance_tip": ("The ink of a pair never comes closer than this (1/1000 em).",
                      "The ink of a pair never comes closer than this (1/1000 em)."),
    "precision": ("Class precision", "Class precision"),
    "precision_tip": ("How far a class pair may differ from the exact value. Finer — more classes and pairs, a bigger "
                      "file.", "How far a class pair may differ from the exact value. "
                      "Finer — more classes and pairs, a bigger file."),
    "limit": ("Glyph pair limit", "Glyph pair limit"),
    "limit_tip": ("How many glyph pairs (class exceptions) to write. All pairs are always measured; the limit only "
                  "matters for big fonts (hundreds of glyphs): then the most visible are written and class precision "
                  "coarsens.",
                  "How many glyph pairs (class exceptions) to write. All pairs are always measured; "
                  "the limit only matters for big fonts (hundreds of glyphs): then the most visible are "
                  "written and class precision coarsens."),
    "round": ("Rounding", "Rounding"),
    "round_tip": ("Values are multiples of the step (rounded toward looser).",
                  "Values are multiples of the step (rounded toward looser)."),
    "max_tight": ("Never tighter than", "Never tighter than"),
    "max_tight_tip": ("The strongest pair is capped at this (1/1000 em); 0 — no cap.",
                      "The strongest pair is capped at this (1/1000 em); 0 — no cap."),
    "max_loose": ("Never looser than", "Never looser than"),
    "max_loose_tip": ("A pair is never pushed apart by more than this (1/1000 em), even if the ink comes closer than "
                      "the clearance: otherwise a Q tail or a fraction slash can push a pair half an em apart; 0 — no "
                      "cap.",
                      "A pair is never pushed apart by more than this (1/1000 em), even if the ink comes "
                      "closer than the clearance: otherwise a Q tail or a fraction slash can push a pair "
                      "half an em apart; 0 — no cap."),
    "no_limit": ("no limit", "no limit"),
    "figures": ("Figures with , . :", "Figures with , . :"),
    "figures_items": ("as in the rule|no collisions (7,4 · 3.5 · 12:30)|no kerning",
                      "as in the rule|no collisions (7,4 · 3.5 · 12:30)|no kerning"),
    "figures_tip": ("The rule pulls comma, period and colon to a figure pair by pair, so in numbers like 7,4 the "
                    "figures may run into each other across the mark. “No collisions”: the figure on the right is "
                    "never pulled to the mark or over it, and across the mark the figures are never closer than they "
                    "would be side by side — the figure + mark pair is loosened for that (the comma stays with the "
                    "figure on its left: “1917,”). “No kerning” leaves these pairs unkerned.",
                    "The rule pulls comma, period and colon to a figure pair by pair, so in numbers like 7,4 the "
                    "figures may run into each other across the mark. “No collisions”: the figure on the right is "
                    "never pulled to the mark or over it, and across the mark the figures are never closer than they "
                    "would be side by side — the figure + mark pair is loosened for that (the comma stays with the "
                    "figure on its left: “1917,”). “No kerning” leaves these pairs unkerned."),
    "per_mille": (" /1000", " /1000"),
    "side_h": ("From zero: H side", "From zero: H side"),
    "side_h_tip": ("If the font has no spacing of its own (zero sidebearings, or the same ones on every letter), the "
                   "script spaces it from scratch. It takes the colour from sample letters if you have spaced some of "
                   "n o h u m i l H O I N U by eye: the rest follow them (the samples are evened out along with the "
                   "others). Otherwise the colour is guessed from the letter shapes. Here you can set it as a number: "
                   "the average white beside H, in thousandths of the em; “auto” leaves it unset. In a multi-master "
                   "font the number sets the master of middle weight, and samples set the master where they are "
                   "spaced; the other masters follow it with the same correction and keep the difference between "
                   "weights. For a spaced font this field does nothing.",
                   "If the font has no spacing of its own (zero sidebearings, or the same ones on every letter), "
                   "the script spaces it from scratch. It takes the colour from sample letters if you have "
                   "spaced some of n o h u m i l H O I N U by eye: the rest follow them (the samples are "
                   "evened out along with the others). Otherwise the colour is guessed from the letter shapes. "
                   "Here you can set it as "
                   "a number: the average white beside H, in thousandths of the em; “auto” leaves it unset. "
                   "In a multi-master font the number sets the master of middle weight, and samples set the master "
                   "where they are spaced; the other masters follow it with the same correction and keep the "
                   "difference between weights. For a spaced font this field does nothing."),
    "auto": ("auto", "auto"),
    "from_zero_on": ("Space a font with no spacing from scratch", "Space a font with no spacing from scratch"),
    "from_zero_on_tip": ("A font with no spacing: zero sidebearings, or the same ones on nearly every letter. "
                         "Monospaced and pixel fonts are left alone. Untick if your equal sidebearings are on purpose.",
                         "A font with no spacing: zero sidebearings, or the same ones on nearly every letter. "
                         "Monospaced and pixel fonts are left alone. Untick if your equal sidebearings are on purpose."),
    "from_zero": ("The font has no spacing of its own, so it was spaced from scratch. White beside H: %s thousandths "
                  "of the em (%s). Tighter or looser: Fine-tuning → “From zero: H side” or “Looseness”.",
                  "The font has no spacing of its own, so it was spaced from scratch. White beside H: %s "
                  "thousandths of the em (%s). Tighter or looser: Fine-tuning → “From zero: H side” or "
                  "“Looseness”."),
    "side_guessed": ("guessed from the shapes; for more accuracy, space n and o by eye and run again",
                     "guessed from the shapes; for more accuracy, space n and o by eye and run again"),
    "side_set": ("set as a number", "set as a number"),
    "side_hand": ("from the letters spaced by hand: %s", "from the letters spaced by hand: %s"),
    "side_carried": ("; the other masters follow with the same correction", "; the other masters follow with the same correction"),
    "reset": ("Reset settings", "Reset settings"),
    # ── right ──
    "tab_settings": ("Settings", "Settings"),
    "tab_summary": ("Summary", "Summary"),
    "to_panel": ("As panel", "As panel"),
    "to_window": ("As window", "As window"),
    "to_panel_tip": ("A narrow panel at the edge of the FontLab window. You can also drag the window by its title bar "
                     "to the edge of the font window, FontLab's panels or the screen — it snaps and becomes a panel.",
                     "A narrow panel at the edge of the FontLab window. You can also drag the window by its "
                     "title bar to the edge of the font window, FontLab's panels or the screen — it snaps "
                     "and becomes a panel."),
    "to_window_tip": ("A wide window. You can also drag the panel away from the edge by its title bar.",
                      "A wide window. You can also drag the panel away from the edge by its title bar."),
    "tab_preview": ("Preview", "Preview"),
    "tab_edits": ("Edits", "Edits"),
    "empty": ("<h2>How it works</h2><ol><li>On the left, choose what to calculate and for which "
              "glyphs.</li><li><b>Calculate</b> — the font is not touched.</li><li>Check the summary, the before/after "
              "preview and the edits: untick what you don't want.</li><li><b>Apply</b> — writes to the font, on every "
              "chosen master.</li><li><b>Revert</b> — undoes the write while the window is open.</li></ol><p>You can "
              "keep the window open: select glyphs in the font window and calculate again.</p>",
              "<h2>How it works</h2><ol>"
              "<li>On the left, choose what to calculate and for which glyphs.</li>"
              "<li><b>Calculate</b> — the font is not touched.</li>"
              "<li>Check the summary, the before/after preview and the edits: untick what you don't want.</li>"
              "<li><b>Apply</b> — writes to the font, on every chosen master.</li>"
              "<li><b>Revert</b> — undoes the write while the window is open.</li></ol>"
              "<p>You can keep the window open: select glyphs in the font window and calculate again.</p>"),
    "what_changes": ("What changes", "What changes"),
    "spacing": ("Spacing", "Spacing"),
    "space": ("Word space", "Word space"),
    "kerning": ("Kerning", "Kerning"),
    "not_calc": ("not calculated", "not calculated"),
    "spacing_cap": ("glyphs with new sidebearings of %d", "glyphs with new sidebearings of %d"),
    "spacing_none": ("all sidebearings fit the rule", "all sidebearings fit the rule"),
    "space_cap": ("units, %s", "units, %s"),
    "space_none": ("fits the rule — unchanged", "fits the rule — unchanged"),
    "kern_pairs": ("pairs", "pairs"),
    "kern_whole": ("replace entirely", "replace entirely"),
    "kern_whole_n": ("classes %d + %d · class pairs %s · glyph pairs %s",
                     "classes %d + %d · class pairs %s · glyph pairs %s"),
    "kern_missing": ("add: %s glyph pairs the font doesn't have",
                     "add: %s glyph pairs the font doesn't have"),
    "kern_selected": ("replace for selected: %s glyph pairs", "replace for selected: %s glyph pairs"),
    "kern_size": ("≈ %s KB per master in the file", "≈ %s KB per master in the file"),
    "notes": ("Please note", "Please note"),
    "protected": ("Sidebearings are kept for %s.", "Sidebearings are kept for %s."),
    "pr_formula": ("%d with metrics formulas", "%d with metrics formulas"),
    "pr_mark": ("%d with a mark", "%d with a mark"),
    "kept_kern": ("Kerning is kept for %s glyphs with a mark and their accented forms: %s old pairs kept.",
                  "Kerning is kept for %s glyphs with a mark and their accented forms: %s old pairs kept."),
    "pr_selection": ("%d not selected", "%d not selected"),
    "pr_rejected": ("%d you unticked", "%d you unticked"),
    "truncated": ("Glyph pairs over the limit: %s (the weakest). The limit is in Fine-tuning.",
                  "Glyph pairs over the limit: %s (the weakest). The limit is in Fine-tuning."),
    "kern_feature_will": ("The font's feature code (Features panel) has a kern feature with the old kerning — FontLab "
                          "exports it instead of the kerning. Apply removes it (Revert brings it back).",
                          "The font's feature code (Features panel) has a kern feature with the old "
                          "kerning — FontLab exports it instead of the kerning. Apply removes it "
                          "(Revert brings it back)."),
    "subset": ("Kerning is written to %d of %d masters: their classes will differ from the others. For a variable "
               "font, calculating all masters at once is safer.",
               "Kerning is written to %d of %d masters: their classes will differ from the others. "
               "For a variable font, calculating all masters at once is safer."),
    "collisions": ("In numbers the figures run into each other across a comma, period or colon: %s (%d combinations). "
                   "Fix: Fine-tuning → “Figures with , . :” → “no collisions”.",
                   "In numbers the figures run into each other across a comma, period or colon: %s "
                   "(%d combinations). Fix: Fine-tuning → “Figures with , . :” → “no collisions”."),
    "tip_save": ("Revert works while the window is open; saving the font before applying is safer.",
                 "Revert works while the window is open; saving the font before applying is safer."),
    "control": ("Control pairs", "Control pairs"),
    "biggest": ("Largest sidebearing changes", "Largest sidebearing changes"),
    "changes": ("Largest pair changes", "Largest pair changes"),
    "glyph": ("Glyph", "Glyph"),
    "master": ("Master", "Master"),
    "lsb": ("Left", "Left"),
    "rsb": ("Right", "Right"),
    "width": ("Width", "Width"),
    "pair": ("Pair", "Pair"),
    "before": ("Before", "Before"),
    "after": ("After", "After"),
    "now": ("Now", "Now"),
    "applied_banner": ("✓ Written to the font: glyphs %d, class pairs %s, glyph pairs %s. Check: %s.",
                       "✓ Written to the font: glyphs %d, class pairs %s, glyph pairs %s. Check: %s."),
    "reverted_banner": ("↺ Reverted. The result below can be applied again.",
                        "↺ Reverted. The result below can be applied again."),
    "cancel": ("Cancel", "Cancel"),
    # preview
    "preview_empty": ("Press Calculate — the before/after line will appear here.",
                      "Press Calculate — the before/after line will appear here."),
    "preview_kern": ("with kerning", "with kerning"),
    "preview_hint": ("Top — now, bottom — after; blue — glyphs with new sidebearings. “/name” — a glyph by name: "
                     "/A/V/period.",
                     "Top — now, bottom — after; blue — glyphs with new sidebearings. "
                     "“/name” — a glyph by name: /A/V/period."),
    # edits
    "search": ("Find a glyph: character or name", "Find a glyph: character or name"),
    "edits_glyphs": ("Sidebearings: %d", "Sidebearings: %d"),
    "edits_pairs_top": ("Kerning pairs: %d largest changes", "Kerning pairs: %d largest changes"),
    "edits_pairs_glyph": ("Kerning pairs with “%s”: %d", "Kerning pairs with “%s”: %d"),
    "edits_pairs_none": ("Glyph “%s” not found", "Glyph “%s” not found"),
    "edits_hint": ("An unticked pair stays as in the font. An unticked glyph is not respaced — press Calculate to take "
                   "it into account (kerning is re-measured).",
                   "An unticked pair stays as in the font. An unticked glyph is not respaced — "
                   "press Calculate to take it into account (kerning is re-measured)."),
    "kept": ("kept", "kept"),
    "counting_pairs": ("finding the master's pairs…", "finding the master's pairs…"),
    # buttons and progress
    "calc": ("Calculate", "Calculate"),
    "stop": ("Stop", "Stop"),
    "apply": ("Apply", "Apply"),
    "revert": ("Revert", "Revert"),
    "save": ("Save report…", "Save report…"),
    "close": ("Close", "Close"),
    "ready": ("Choose what to calculate and press Calculate. The font is not touched until Apply.",
              "Choose what to calculate and press Calculate. The font is not touched until Apply."),
    "progress": ("Calculating…", "Calculating…"),
    "stopped": ("Stopped. The font was not changed.", "Stopped. The font was not changed."),
    "stopped_kept": ("Stopped. The font was not changed; the previous result still stands.",
                     "Stopped. The font was not changed; the previous result still stands."),
    "nothing": ("Nothing chosen: tick spacing, word space or kerning.",
                "Nothing chosen: tick spacing, word space or kerning."),
    "no_masters": ("No master chosen.", "No master chosen."),
    "sel_unknown": ("Could not read the font window selection.", "Could not read the font window selection."),
    "sel_empty": ("Nothing is selected in the font window.", "Nothing is selected in the font window."),
    "done_calc": ("Calculated in %.0f s. Check the summary and press Apply.",
                  "Calculated in %.0f s. Check the summary and press Apply."),
    "stale": ("Settings changed — press Calculate to update the result.",
              "Settings changed — press Calculate to update the result."),
    "stale_glyphs": ("Unticked glyphs take effect after Calculate.", "Unticked glyphs take effect after Calculate."),
    "font_changed": ("The font changed after the calculation — calculate again.",
                     "The font changed after the calculation — calculate again."),
    "applying": ("Writing…", "Writing…"),
    "done_apply": ("Written: glyphs %d, class pairs %s, glyph pairs %s. Check: %s.",
                   "Written: glyphs %d, class pairs %s, glyph pairs %s. Check: %s."),
    "check_ok": ("all matches", "all matches"),
    "check_bad": ("%d differences — first: %s", "%d differences — first: %s"),
    "panels": ("The Kerning, Classes and Features panels don't refresh by themselves — reopen them.",
               "The Kerning, Classes and Features panels don't refresh by themselves — reopen them."),
    "revert_q": ("Revert the font to its state before the last write? Kerning edits made by hand after it will be lost.", "Revert the font to its state before the last write? "
                 "Kerning edits made by hand after it will be lost."),
    "reverting": ("Reverting…", "Reverting…"),
    "done_revert": ("Reverted. Check: %s.", "Reverted. Check: %s."),
    "lost_zero": (" Class pairs with zero (%d) are not kept by FontLab — they were not restored.",
                  " Class pairs with zero (%d) are not kept by FontLab — they were not restored."),
    "save_title": ("Folder for the report", "Folder for the report"),
    "saved": ("Saved %d files to “%s”.", "Saved %d files to “%s”."),
    "error": ("Error", "Error"),
    "report_bug": ("Report a bug", "Report a bug"),
    "report_bug_tip": ("Copy the author's address: %s", "Copy the author's address: %s"),
    "email_copied": ("The address %s is copied.\n\nPlease describe what happened: which font (attach it if you can), "
                     "what you pressed and what you saw. A screenshot helps a lot.",
                     "The address %s is copied.\n\nPlease describe what happened: which font (attach it if you "
                     "can), what you pressed and what you saw. A screenshot helps a lot."),
    "site_tip": ("The author's site: %s", "The author's site: %s"),
    "free": ("Free and open source ·", "Free and open source ·"),
    "support": ("Support the author ♥", "Support the author ♥"),
    "support_tip": ("The script is free and will stay free. Support is voluntary: it helps to find time for fixes and "
                    "new features.",
                    "The script is free and will stay free. Support is voluntary: it helps to find time for "
                    "fixes and new features."),
    "support_after": ("If the script saved you time, you can support the author — if you wish.",
                      "If the script saved you time, you can support the author — if you wish."),
    "diff_width": ("%s/%s: width %d instead of %d", "%s/%s: width %d instead of %d"),
    "diff_shift": ("%s/%s: outline moved by %.2f instead of %d", "%s/%s: outline moved by %.2f instead of %d"),
    "diff_kern": ("%s %s/%s: kerning %s instead of %s", "%s %s/%s: kerning %s instead of %s"),
    "diff_offset": ("%s/%s: outline off by %.2f", "%s/%s: outline off by %.2f"),
    "diff_pairs": ("%s: %d kerning pairs differ", "%s: %d kerning pairs differ"),
    "diff_classes": ("%s: kerning classes differ", "%s: kerning classes differ"),
    "choosing_pairs": ("kerning: choosing pairs", "kerning: choosing pairs"),
}

# Window in German: a separate dictionary so _TEXT pairs go to the web version as is
_TEXT_DE = {
    "title": "Autokerner",
    "masters_n": "Master: %d",
    "glyphs_n": "Glyphen: %d",
    "no_font": "Öffnen Sie eine Schrift in FontLab und starten Sie das Skript erneut.",
    # ── left: what to do ──
    "sec_what": "Was ändern",
    "do_spacing": "Zurichtung – Vor- und Nachbreiten",
    "do_spacing_tip": "Vor- und Nachbreite jeder Glyphe nach der Weißfläche, auf allen Mastern. "
                      "Akzentbuchstaben und zusammengesetzte Glyphen folgen ihrer Grundform.",
    "do_space": "Wortabstand – Breite des Leerzeichens",
    "do_space_tip": "Breite des Leerzeichens als Anteil am Median der Kleinbuchstabenbreiten (siehe "
                    "„Feineinstellung“). Geändert nur, wenn das Leerzeichen deutlich breiter ist als die Regel.",
    "do_kerning": "Kerning – Klassen und Paare",
    "do_kerning_tip": "Das Kerning wird mit den neuen Vor- und Nachbreiten gemessen: Klassen gemeinsam für "
                      "alle Master, Werte je Master.",
    "mode_label": "Eigenes Kerning der Schrift:",
    "mode_replace": "Ganz ersetzen",
    "mode_merge": "Ergänzen",
    "mode_replace_note": "Bisherige Kerningpaare und -klassen werden entfernt, die neuen geschrieben.",
    "mode_merge_note": "Ihre Paare und Klassen bleiben, wie sie sind; nur fehlende Paare kommen hinzu "
                       "(als Glyphenpaare). Ein leeres Kerning wird vollständig geschrieben.",
    "sec_where": "Welche Glyphen",
    "glyphs_all": "Alle Glyphen",
    "glyphs_sel": "Nur die im Schriftfenster ausgewählten",
    "glyphs_sel_n": "Nur die im Schriftfenster ausgewählten (jetzt: %d)",
    "glyphs_sel_tip": "Nur die ausgewählten Glyphen werden zugerichtet; das Kerning wird als Glyphenpaare mit "
                      "ihnen geschrieben, das übrige bleibt unberührt. Die Auswahl wird beim Klick auf "
                      "„Berechnen“ gelesen.",
    "keep_formula": "Glyphen mit Metrikformeln nicht ändern",
    "keep_formula_tip": "Glyphen, deren Vorbreite, Nachbreite oder Breite eine FontLab-Formel ist (=H, =n+10): "
                        "Eine Änderung würde die Formel überschreiben.",
    "keep_marked": "Glyphen mit Farbmarkierung nicht ändern",
    "keep_marked_tip": "Markieren Sie von Hand abgestimmte Glyphen farbig (Glyph → Flag) – die Berechnung lässt "
                       "dann ihre Vor- und Nachbreiten und ihr Kerning unberührt: Paare mit ihnen bleiben, wie sie "
                       "waren, ebenso die der Akzentbuchstaben auf ihrer Grundlage. Bekommt ein Nachbar neue Vor- "
                       "und Nachbreiten, behalten diese Paare ihre Werte, der Abstand kann aber anders wirken.",
    "nbsp": "Geschütztes Leerzeichen wie Wortabstand",
    "nbsp_tip": "Unterschiedliche Breiten von Leerzeichen und geschütztem Leerzeichen sind ein häufiger Fehler "
                "(FontBakery prüft das).",
    "sec_masters": "Master",
    "sec_rule": "Regel",
    "preset": "Vorgabe:",
    "custom": "Eigene",
    "custom_note": "Werte von Hand geändert.",
    "fine": "Feineinstellung",
    "sub_spacing": "Zurichtung",
    "looseness": "Laufweite",
    "looseness_tip": "Insgesamt enger (−) oder weiter (+): Der Zielwert der Weißfläche wird mit 1 + Anteil "
                     "multipliziert. 0 behält den Grauwert der Schrift. Alle Glyphen einer Gruppe verschieben "
                     "sich gleich.",
    "threshold": "Empfindlichkeit",
    "threshold_tip": "Eine Glyphe wird geändert, wenn eine Vor- oder Nachbreite um mehr als so viele "
                     "Tausendstel Geviert von der Regel abweicht. Kleiner – mehr Änderungen.",
    "word_gap": "Wortabstand – Anteil",
    "word_gap_tip": "Zielbreite des Leerzeichens – dieser Anteil am Median der Kleinbuchstabenbreiten.",
    "space_fit": "Breiter Wortabstand",
    "space_fit_items": "bis zum Toleranzrand|bis zum Zielwert",
    "space_fit_tip": "Ein Leerzeichen, das um mehr als ein Viertel breiter ist als der Zielwert, wird verengt. "
                     "„Bis zum Toleranzrand“ ist vorsichtig: Das Leerzeichen bleibt am oberen Rand der "
                     "Toleranz. „Bis zum Zielwert“ geht ganz bis zur Zielbreite, wie in der ursprünglichen "
                     "Regel: ein dichterer Satz, gut für schmale Schriften und Akzidenzschriften.",
    "sub_kerning": "Kerning",
    "strength": "Stärke",
    "strength_tip": "Wie viel der weißen „Tasche“ zwischen den Glyphen geschlossen wird: 100 % – die Regel, "
                    "mehr – stärkere Paare.",
    "kthreshold": "Paare erst ab",
    "kthreshold_tip": "Paare unter diesem Wert (Tausendstel Geviert) werden nicht geschrieben.",
    "clearance": "Mindestabstand",
    "clearance_tip": "Die Formen eines Paares kommen sich nie näher als dieser Wert (Tausendstel Geviert).",
    "precision": "Klassengenauigkeit",
    "precision_tip": "Wie weit ein Klassenpaar vom genauen Wert abweichen darf. Feiner – mehr Klassen und "
                     "Paare, größere Datei.",
    "limit": "Höchstzahl Glyphenpaare",
    "limit_tip": "Wie viele Glyphenpaare (Ausnahmen von den Klassen) geschrieben werden. Gemessen werden immer "
                 "alle Paare; die Grenze greift nur bei großen Schriften (Hunderte Glyphen und mehr): Dann "
                 "werden die auffälligsten geschrieben, und die Klassengenauigkeit wird gröber.",
    "round": "Rundung",
    "round_tip": "Werte sind Vielfache der Schrittweite (gerundet in Richtung weiter).",
    "max_tight": "Nie enger als",
    "max_tight_tip": "Das stärkste Paar wird auf diesen Wert begrenzt (Tausendstel Geviert); 0 – ohne Grenze.",
    "max_loose": "Nie weiter als",
    "max_loose_tip": "Ein Paar wird nie um mehr als diesen Wert (Tausendstel Geviert) auseinandergerückt, auch "
                     "wenn sich die Formen näher kommen als der Mindestabstand: Sonst könnten der Schwanz des Q "
                     "oder ein Bruchstrich ein Paar um ein halbes Geviert auseinanderschieben; 0 – ohne Grenze.",
    "no_limit": "ohne Grenze",
    "figures": "Ziffern mit , . :",
    "figures_items": "wie in der Regel|ohne Kollision (7,4 · 3.5 · 12:30)|ohne Kerning",
    "figures_tip": "Die Regel zieht Komma, Punkt und Doppelpunkt paarweise an eine Ziffer heran, sodass in "
                   "Zahlen wie 7,4 die Ziffern über das Zeichen hinweg ineinanderlaufen können. „Ohne "
                   "Kollision“: Die rechte Ziffer wird nie an das Zeichen oder darüber gezogen, und über "
                   "das Zeichen hinweg stehen die Ziffern nie enger als direkt nebeneinander – dafür wird das "
                   "Paar Ziffer + Zeichen gelockert (das Komma bleibt bei der Ziffer links: „1917,“). „Ohne "
                   "Kerning“ lässt diese Paare ungekernt.",
    "per_mille": " /1000",
    "side_h": "Von Grund auf: H-Seite",
    "side_h_tip": "Hat die Schrift keine eigene Zurichtung (Vor- und Nachbreiten null oder bei allen "
                  "Buchstaben gleich), richtet das Skript sie von Grund auf zu. Den Grauwert nimmt es von "
                  "Musterbuchstaben, wenn Sie einige von n o h u m i l H O I N U nach Augenmaß zugerichtet "
                  "haben: Die übrigen folgen ihnen (die Muster werden mit den anderen ausgeglichen). Sonst wird "
                  "der Grauwert aus den Buchstabenformen geschätzt. Hier lässt er sich als Zahl setzen: das "
                  "mittlere Weiß neben H, in Tausendstel Geviert; „auto“ – nicht gesetzt. Bei mehreren Mastern "
                  "bestimmt die Zahl den Master mittlerer Stärke und die Musterbuchstaben den Master, in dem sie "
                  "zugerichtet sind; die übrigen Master folgen mit derselben Korrektur und behalten den Unterschied "
                  "der Stärken. Bei einer zugerichteten Schrift hat dieses Feld keine Wirkung.",
    "auto": "auto",
    "from_zero_on": "Schrift ohne Zurichtung von Grund auf zurichten",
    "from_zero_on_tip": "Eine Schrift ohne Zurichtung: Vor- und Nachbreiten null oder bei fast allen "
                        "Buchstaben gleich. Dicktengleiche und Pixelschriften bleiben unberührt. Entfernen Sie "
                        "das Häkchen, wenn Ihre gleichen Vor- und Nachbreiten Absicht sind.",
    "from_zero": "Die Schrift hat keine eigene Zurichtung, deshalb wurde sie von Grund auf zugerichtet. Weiß "
                 "neben H: %s Tausendstel Geviert (%s). Enger oder weiter: „Feineinstellung“ → „Von Grund "
                 "auf: H-Seite“ oder „Laufweite“.",
    "side_guessed": "aus den Formen geschätzt; genauer, wenn Sie n und o nach Augenmaß zurichten und neu "
                    "berechnen",
    "side_set": "als Zahl gesetzt",
    "side_hand": "nach den von Hand zugerichteten Buchstaben: %s",
    "side_carried": "; die übrigen Master folgen mit derselben Korrektur",
    "reset": "Einstellungen zurücksetzen",
    # ── right ──
    "tab_settings": "Einstellungen",
    "tab_summary": "Übersicht",
    "to_panel": "Als Panel",
    "to_window": "Als Fenster",
    "to_panel_tip": "Als schmales Panel am Rand des FontLab-Fensters. Sie können das Fenster auch an der "
                    "Titelleiste an den Rand des Schriftfensters, der FontLab-Panels oder des Bildschirms "
                    "ziehen – es rastet ein und wird zum Panel.",
    "to_window_tip": "Als breites Fenster. Sie können das Panel auch an der Titelleiste vom Rand wegziehen.",
    "tab_preview": "Vorschau",
    "tab_edits": "Änderungen",
    "empty": "<h2>So funktioniert es</h2><ol>"
             "<li>Wählen Sie links, was berechnet werden soll und für welche Glyphen.</li>"
             "<li><b>Berechnen</b> – die Schrift bleibt unverändert.</li>"
             "<li>Prüfen Sie die Übersicht, die Vorschau „jetzt / nachher“ und die Änderungen: Was Sie nicht "
             "wollen, wählen Sie ab.</li>"
             "<li><b>Anwenden</b> – schreibt in die Schrift, auf allen gewählten Mastern.</li>"
             "<li><b>Rückgängig</b> – nimmt das Schreiben zurück, solange das Fenster offen ist.</li></ol>"
             "<p>Das Fenster kann offen bleiben: Wählen Sie Glyphen im Schriftfenster aus und berechnen Sie "
             "neu.</p>",
    "what_changes": "Was sich ändert",
    "spacing": "Zurichtung",
    "space": "Wortabstand",
    "kerning": "Kerning",
    "not_calc": "nicht berechnet",
    "spacing_cap": "Glyphen mit neuen Vor- und Nachbreiten von %d",
    "spacing_none": "alle Vor- und Nachbreiten passen zur Regel",
    "space_cap": "Einheiten, %s",
    "space_none": "passt zur Regel – unverändert",
    "kern_pairs": "Paare",
    "kern_whole": "ganz ersetzen",
    "kern_whole_n": "Klassen %d + %d · Klassenpaare %s · Glyphenpaare %s",
    "kern_missing": "ergänzen: %s Glyphenpaare, die der Schrift fehlen",
    "kern_selected": "für Ausgewählte ersetzen: %s Glyphenpaare",
    "kern_size": "≈ %s KB je Master in der Datei",
    "notes": "Bitte beachten",
    "protected": "Vor- und Nachbreiten bleiben unverändert bei %s.",
    "pr_formula": "%d mit Metrikformeln",
    "pr_mark": "%d mit Markierung",
    "kept_kern": "Kerning unverändert bei %s markierten Glyphen und ihren Akzentformen: %s bisherige Paare "
                 "erhalten.",
    "pr_selection": "%d nicht ausgewählten",
    "pr_rejected": "%d von Ihnen abgewählten",
    "truncated": "Glyphenpaare über der Grenze: %s (die schwächsten). Die Grenze steht in der "
                 "„Feineinstellung“.",
    "kern_feature_will": "Der Feature-Code der Schrift (Panel Features) enthält ein kern-Feature mit dem "
                         "bisherigen Kerning – FontLab exportiert es anstelle des Kernings. „Anwenden“ entfernt "
                         "es („Rückgängig“ stellt es wieder her).",
    "subset": "Das Kerning wird auf %d von %d Mastern geschrieben; deren Klassen weichen dann von den übrigen "
              "ab. Bei einer variablen Schrift ist es sicherer, alle Master auf einmal zu berechnen.",
    "collisions": "In Zahlen laufen die Ziffern über Komma, Punkt oder Doppelpunkt ineinander: %s "
                  "(%d Kombinationen). Abhilfe: „Feineinstellung“ → „Ziffern mit , . :“ → „ohne Kollision“.",
    "tip_save": "„Rückgängig“ wirkt, solange das Fenster offen ist; sicherer ist es, die Schrift vor dem "
                "Anwenden zu speichern.",
    "control": "Kontrollpaare",
    "biggest": "Größte Änderungen der Vor- und Nachbreiten",
    "changes": "Größte Paaränderungen",
    "glyph": "Glyphe",
    "master": "Master",
    "lsb": "Vorbreite",
    "rsb": "Nachbreite",
    "width": "Breite",
    "pair": "Paar",
    "before": "Vorher",
    "after": "Nachher",
    "now": "Jetzt",
    "applied_banner": "✓ In die Schrift geschrieben: Glyphen %d, Klassenpaare %s, Glyphenpaare %s. Prüfung: %s.",
    "reverted_banner": "↺ Rückgängig gemacht. Das Ergebnis unten kann erneut angewendet werden.",
    "cancel": "Abbrechen",
    # preview
    "preview_empty": "Klicken Sie auf „Berechnen“ – hier erscheint die Zeile „jetzt / nachher“.",
    "preview_kern": "mit Kerning",
    "preview_hint": "Oben – jetzt, unten – nachher; blau – Glyphen mit neuen Vor- und Nachbreiten. "
                    "„/name“ – eine Glyphe nach Namen: /A/V/period.",
    # edits
    "search": "Glyphe suchen: Zeichen oder Name",
    "edits_glyphs": "Vor- und Nachbreiten: %d",
    "edits_pairs_top": "Kerningpaare: %d größte Änderungen",
    "edits_pairs_glyph": "Kerningpaare mit „%s“: %d",
    "edits_pairs_none": "Glyphe „%s“ nicht gefunden",
    "edits_hint": "Ein abgewähltes Paar bleibt, wie es in der Schrift ist. Eine abgewählte Glyphe wird nicht "
                  "zugerichtet – klicken Sie auf „Berechnen“, um das zu berücksichtigen (das Kerning wird neu "
                  "gemessen).",
    "kept": "unverändert",
    "counting_pairs": "Paare des Masters werden gesucht…",
    # buttons and progress
    "calc": "Berechnen",
    "stop": "Stopp",
    "apply": "Anwenden",
    "revert": "Rückgängig",
    "save": "Bericht speichern…",
    "close": "Schließen",
    "ready": "Wählen Sie, was berechnet werden soll, und klicken Sie auf „Berechnen“. Die Schrift bleibt bis "
             "„Anwenden“ unverändert.",
    "progress": "Wird berechnet…",
    "stopped": "Angehalten. Die Schrift wurde nicht geändert.",
    "stopped_kept": "Angehalten. Die Schrift wurde nicht geändert; das vorige Ergebnis gilt weiter.",
    "nothing": "Nichts gewählt: Haken Sie Zurichtung, Wortabstand oder Kerning an.",
    "no_masters": "Kein Master gewählt.",
    "sel_unknown": "Die Auswahl im Schriftfenster konnte nicht gelesen werden.",
    "sel_empty": "Im Schriftfenster ist nichts ausgewählt.",
    "done_calc": "Berechnet in %.0f s. Prüfen Sie die Übersicht und klicken Sie auf „Anwenden“.",
    "stale": "Einstellungen geändert – klicken Sie auf „Berechnen“, um das Ergebnis zu aktualisieren.",
    "stale_glyphs": "Abgewählte Glyphen wirken nach „Berechnen“.",
    "font_changed": "Die Schrift hat sich nach der Berechnung geändert – bitte neu berechnen.",
    "applying": "Wird geschrieben…",
    "done_apply": "Geschrieben: Glyphen %d, Klassenpaare %s, Glyphenpaare %s. Prüfung: %s.",
    "check_ok": "alles stimmt",
    "check_bad": "%d Abweichungen – die ersten: %s",
    "panels": "Die Panels Kerning, Classes und Features aktualisieren sich nicht von selbst – schließen und "
              "öffnen Sie sie neu.",
    "revert_q": "Die Schrift auf den Stand vor dem letzten Schreiben zurücksetzen? Danach von Hand "
                "vorgenommene Kerningänderungen gehen verloren.",
    "reverting": "Wird zurückgesetzt…",
    "done_revert": "Rückgängig gemacht. Prüfung: %s.",
    "lost_zero": " Klassenpaare mit null (%d) speichert FontLab nicht – sie wurden nicht wiederhergestellt.",
    "save_title": "Ordner für den Bericht",
    "saved": "%d Dateien in „%s“ gespeichert.",
    "error": "Fehler",
    "report_bug": "Fehler melden",
    "report_bug_tip": "Adresse des Autors kopieren: %s",
    "email_copied": "Die Adresse %s ist kopiert.\n\nBitte beschreiben Sie, was passiert ist: welche Schrift "
                    "(hängen Sie sie wenn möglich an), was Sie geklickt und was Sie gesehen haben. Ein "
                    "Bildschirmfoto hilft sehr.",
    "site_tip": "Website des Autors: %s",
    "free": "Kostenlos und quelloffen ·",
    "support": "Den Autor unterstützen ♥",
    "support_tip": "Das Skript ist kostenlos und bleibt es. Unterstützung ist freiwillig: Sie hilft, Zeit für "
                   "Korrekturen und neue Funktionen zu finden.",
    "support_after": "Wenn Ihnen das Skript Zeit gespart hat, können Sie den Autor unterstützen – freiwillig.",
    "diff_width": "%s/%s: Breite %d statt %d",
    "diff_shift": "%s/%s: Kontur um %.2f statt %d verschoben",
    "diff_kern": "%s %s/%s: Kerning %s statt %s",
    "diff_offset": "%s/%s: Kontur um %.2f versetzt",
    "diff_pairs": "%s: %d Kerningpaare weichen ab",
    "diff_classes": "%s: Kerningklassen weichen ab",
    "choosing_pairs": "Kerning: Paare werden ausgewählt",
}

# Rule presets in German: (name, description)
_PRESET_DE = {
    "default": ("Text – Standardregel", "Für Fließtext und die meisten Schriften."),
    "display": ("Display – enger, stärkeres Kerning",
                "Für große Schriftgrade: Laufweite −8 %, stärkeres Kerning, kleinerer Mindestabstand, feinere "
                "Klassen, Paare ohne Grenze – größere Datei."),
    "light": ("Leichtes Kerning – kleine Datei",
              "Nur sichtbare Paare, Werte in Fünferschritten, bis zu 3 000 Glyphenpaare – für das Web und "
              "kleine Dateien."),
}

_LANGS = ("ru", "en", "de")


def _lang():
    """Window language — by the system interface language: Russian — in Russian,
    German — in German, any other — in English.
    AUTOKERNER_LANG=ru|en|de — for testing"""
    own_shift = os.environ.get("AUTOKERNER_LANG", "").lower()
    if own_shift in _LANGS:
        return _LANGS.index(own_shift)
    try:
        from PythonQt import QtCore
        locale = QtCore.QLocale.system()
        ui_languages = locale.uiLanguages
        if callable(ui_languages):
            ui_languages = ui_languages()
        first_glyph = (str(ui_languages[0]) if ui_languages else str(locale.name())).lower()
        return 0 if first_glyph.startswith("ru") else 2 if first_glyph.startswith("de") else 1
    except Exception:
        return 1


LANG = _lang()


def t(key):
    return _TEXT_DE[key] if LANG == 2 else _TEXT[key][LANG]


def preset_title(key):
    return _PRESET_DE[key][0] if LANG == 2 else PRESET_TITLES[key][LANG]


def preset_note(key):
    return _PRESET_DE[key][1] if LANG == 2 else PRESET_NOTES[key][LANG]


def support_url():
    """Script page with the Support button — in the window's language (the site
    has no German page — English)"""
    return SUPPORT_URL + ("" if LANG == 0 else "?lang=en")


# Progress messages and errors come from the calculation and bridge in Russian; the window in
# English and German translates them here
_TR_EN = [(re.compile(pattern_re), replacement) for pattern_re, replacement in (
    (r"^reading master (\d+) of (\d+): glyph (\d+) of (\d+)$", r"reading master \1 of \2: glyph \3 of \4"),
    (r"^spacing: master (\d+) of (\d+)$", r"spacing: master \1 of \2"),
    (r"^kerning: master (\d+) of (\d+), glyph (\d+) of (\d+)$", r"kerning: master \1 of \2, glyph \3 of \4"),
    (r"^kerning: master (\d+) of (\d+)$", r"kerning: master \1 of \2"),
    (r"^kerning: classes for all masters$", r"kerning: classes for all masters"),
    (r"^kerning: classes, precision ([\d.]+) — glyph (\d+) of (\d+)$",
     r"kerning: classes, precision \1 — glyph \2 of \3"),
    (r"^kerning: glyph pairs — glyph (\d+) of (\d+)$", r"kerning: glyph pairs — glyph \1 of \2"),
    (r"^kerning: saving the current kerning$", r"kerning: saving the current kerning"),
    (r"^kerning: choosing pairs$", r"kerning: choosing pairs"),
    (r"^kerning: removing the old kerning$", r"kerning: removing the old kerning"),
    (r"^restoring sidebearings$", r"restoring sidebearings"),
    (r"^restoring kerning$", r"restoring kerning"),
    (r"^No font is open$", r"No font is open"),
    (r"^components of “(.+)” refer to each other in a loop$", r"components of “\1” refer to each other in a loop"),
    (r"^the masters have different glyph sets — kerning cannot be combined across them$",
     r"the masters have different glyph sets — kerning cannot be combined across them"),
)]

_TR_DE = [(re.compile(pattern_re), replacement) for pattern_re, replacement in (
    (r"^reading master (\d+) of (\d+): glyph (\d+) of (\d+)$", r"Master \1 von \2 wird gelesen: Glyphe \3 von \4"),
    (r"^spacing: master (\d+) of (\d+)$", r"Zurichtung: Master \1 von \2"),
    (r"^kerning: master (\d+) of (\d+), glyph (\d+) of (\d+)$", r"Kerning: Master \1 von \2, Glyphe \3 von \4"),
    (r"^kerning: master (\d+) of (\d+)$", r"Kerning: Master \1 von \2"),
    (r"^kerning: classes for all masters$", r"Kerning: Klassen für alle Master"),
    (r"^kerning: classes, precision ([\d.]+) — glyph (\d+) of (\d+)$",
     r"Kerning: Klassen, Genauigkeit \1 – Glyphe \2 von \3"),
    (r"^kerning: glyph pairs — glyph (\d+) of (\d+)$", r"Kerning: Glyphenpaare – Glyphe \1 von \2"),
    (r"^kerning: saving the current kerning$", r"Kerning: bisheriges Kerning wird gesichert"),
    (r"^kerning: choosing pairs$", r"Kerning: Paare werden ausgewählt"),
    (r"^kerning: removing the old kerning$", r"Kerning: bisheriges Kerning wird entfernt"),
    (r"^restoring sidebearings$", r"Vor- und Nachbreiten werden wiederhergestellt"),
    (r"^restoring kerning$", r"Kerning wird wiederhergestellt"),
    (r"^No font is open$", r"Keine Schrift geöffnet"),
    (r"^components of “(.+)” refer to each other in a loop$", r"Die Komponenten von „\1“ verweisen im Kreis aufeinander"),
    (r"^the masters have different glyph sets — kerning cannot be combined across them$",
     r"Die Master haben unterschiedliche Glyphensätze – das Kerning lässt sich nicht über alle Master "
     r"zusammenführen"),
)]


def _tr(text_str):
    """Calculation message in the window's language"""
    text_str = str(text_str)
    if LANG == 0:
        return text_str
    for pattern_re, replacement in (_TR_DE if LANG == 2 else _TR_EN):
        if pattern_re.match(text_str):
            return pattern_re.sub(replacement, text_str)
    return text_str


def _e(x):
    return html.escape(str(x))


def _num(x):
    return ("%d" % x) if float(x).is_integer() else ("%.1f" % x)


def _n(x):
    """Number with digit grouping: 12 000 / 12,000"""
    text_str = "{:,}".format(int(x))
    return text_str if LANG == 1 else text_str.replace(",", " ")


def _table(head, rows):
    h = ["<table cellspacing=0 cellpadding=4 border=1 width='100%'><tr>"]
    h += ["<th align=left>%s</th>" % _e(x) for x in head]
    h.append("</tr>")
    for row_items in rows:
        h.append("<tr>" + "".join("<td>%s</td>" % x for x in row_items) + "</tr>")
    h.append("</table>")
    return "".join(h)


def _was(prev_val, next_val):
    if prev_val == next_val:
        return _num(next_val)
    return "%s → <b>%s</b>" % (_num(prev_val), _num(next_val))


def _card(card_title, card_main, *card_lines):
    return ("<td valign=top><small>%s</small><br>"
            "<span style='font-size:17pt; font-weight:600'>%s</span><br><small>%s</small></td>"
            % (_e(card_title), card_main, "<br>".join(_e(rhs) for rhs in card_lines)))


def report_html(report, info):
    """Summary for the Summary tab: at the top three cards “what changes”
    (spacing, word space, kerning), below them — what's important to know, lower — tables
    for those who want details"""
    h = []
    if info.get("banner"):
        h.append("<p><b>%s</b></p><hr>" % info["banner"])
    h.append("<h2>%s</h2>" % _e(t("what_changes")))
    cards = []
    if not info["spacing"]:
        cards.append(_card(t("spacing"), "—", t("not_calc")))
    elif report.spacing_glyphs:
        cards.append(_card(t("spacing"), _n(report.spacing_glyphs), t("spacing_cap") % report.glyphs))
    else:
        cards.append(_card(t("spacing"), "0", t("spacing_none")))
    if not info["space"]:
        cards.append(_card(t("space"), "—", t("not_calc")))
    elif report.space:
        m, prev_val, next_val = report.space[0]
        cards.append(_card(t("space"), _was(prev_val, next_val),
                       t("space_cap") % (m + (" …" if len(report.space) > 1 else ""))))
    else:
        cards.append(_card(t("space"), "—", t("space_none")))
    a = report.kern_after
    if not a:
        cards.append(_card(t("kerning"), "—", t("not_calc")))
    else:
        prev_val = report.kern_before[0][1] if report.kern_before else 0
        kind_code = info["mode"]
        size_text = t("kern_size") % _n(max(1, info["size"] // 1000))
        if kind_code == WHOLE:
            card_main = "%s → <b>%s</b> %s" % (_n(prev_val), _n(a["cells"] + a["pairs"]), _e(t("kern_pairs")))
            cards.append(_card(t("kerning"), card_main, t("kern_whole"), t("kern_whole_n") % (
                a["left"], a["right"], _n(a["cells"]), _n(a["pairs"])), size_text))
        elif kind_code == MISSING:
            card_main = "%s → <b>%s</b> %s" % (_n(prev_val), _n(prev_val + info["writes"]), _e(t("kern_pairs")))
            cards.append(_card(t("kerning"), card_main, t("kern_missing") % _n(info["writes"]), size_text))
        else:
            cards.append(_card(t("kerning"), _n(info["writes"]), t("kern_selected") % _n(info["writes"]),
                           size_text))
    # in a wide window cards in a row, in a narrow panel — stacked
    if info.get("narrow"):
        h.append("<table width='100%%' cellpadding=6>%s</table>" % "".join(
            "<tr>%s</tr>" % elem for elem in cards))
    else:
        h.append("<table width='100%%' cellpadding=6><tr>%s</tr></table>" % "".join(
            elem.replace("<td ", "<td width='33%' ", 1) for elem in cards))

    notes_list = []
    if info.get("from_zero"):
        side_values = " · ".join(("%s %s" % (gname, _n(round(sidebearing)) if sidebearing is not None else "—")
                           if len(info["from_zero"]) > 1 else (_n(round(sidebearing)) if sidebearing is not None else "—"))
                          for gname, sidebearing, _from_source, _letters in info["from_zero"])
        # density source — at the reference master (a number or samples), the rest carry its correction
        zero_sources = [source_type for _glyph_name, _sidebearing, source_type, _letters in info["from_zero"]]
        source_type = "set" if "set" in zero_sources else "hand" if "hand" in zero_sources else "guess"
        sample_letters = next((ib for _glyph_name, _sidebearing, ob, ib in info["from_zero"] if ob == "hand"), ())
        source_description = (t("side_set") if source_type == "set" else t("side_hand") % " ".join(sample_letters) if source_type == "hand" else
               t("side_guessed"))
        if "carried" in zero_sources:
            source_description += t("side_carried")
        notes_list.append(_e(t("from_zero") % (side_values, source_description)))
    if info.get("collisions"):
        examples, total_count = info["collisions"]
        notes_list.append(_e(t("collisions") % (" · ".join(examples), total_count)))
    pr = info.get("protected") or {}
    reason_parts = [t(pair_key) % pr[reason_key] for reason_key, pair_key in (
        ("formula", "pr_formula"), ("mark", "pr_mark"), ("selection", "pr_selection"),
        ("rejected", "pr_rejected")) if pr.get(reason_key)]
    if reason_parts:
        notes_list.append(_e(t("protected") % ", ".join(reason_parts)))
    if info.get("kept"):
        notes_list.append(_e(t("kept_kern") % (_n(info["kept"][0]), _n(info["kept"][1]))))
    if info.get("truncated"):
        notes_list.append(_e(t("truncated") % _n(info["truncated"])))
    if info.get("kern_feature"):
        notes_list.append(_e(t("kern_feature_will")))
    if info.get("subset") and info["mode"] == WHOLE:
        notes_list.append(_e(t("subset") % info["subset"]))
    notes_list.append("<i>%s</i>" % _e(t("tip_save")))
    h.append("<h3>%s</h3><ul>%s</ul>" % (_e(t("notes")), "".join("<li>%s</li>" % rec for rec in notes_list)))

    if report.control:
        h.append("<h3>%s</h3>" % _e(t("control")))
        h.append(_table([t("pair")] + report.masters,
                        [[_e(text_str)] + [_was(ib, val) for ib, val in row_items] for text_str, row_items in report.control]))
    if report.spacing:
        h.append("<h3>%s</h3>" % _e(t("biggest")))
        h.append(_table([t("glyph"), t("master"), t("lsb"), t("rsb"), t("width")],
                        [[_e(rhs.name), _e(rhs.master), _was(rhs.lsb, rhs.new_lsb), _was(rhs.rsb, rhs.new_rsb),
                          _was(rhs.advance, rhs.new_advance)] for rhs in report.spacing[:20]]))
    if report.pair_changes:
        h.append("<h3>%s</h3>" % _e(t("changes")))
        h.append(_table([t("pair"), t("master"), t("before"), t("after")],
                        [[_e(lhs + " " + rhs), _e(m), _num(prev_val), "<b>%s</b>" % _num(next_val)]
                         for lhs, rhs, m, prev_val, next_val in report.pair_changes]))
    return "".join(h)


def check(source, result, before, masters, after):
    """Check of what was written by reading back: sidebearings, space and every glyph
    pair on every master against `after[w](l, r)`. The answer — discrepancies
    as text"""
    after_master = source.read(masters=masters)
    errors_list = []
    for w, (upto, next_val) in enumerate(zip(before, after_master)):
        for g in upto.glyphs:
            i = next_val.by_name(g.name)
            if i is None:
                continue
            h = next_val.glyphs[i]
            placement_val = result.spacing.get(g.name, {}).get(w)
            dx, adv_width = placement_val if placement_val is not None else (0, g.advance)
            if g.codes and 0x20 in g.codes and w in result.space:
                adv_width = result.space[w]
            if h.advance != adv_width:
                errors_list.append(t("diff_width") % (g.name, upto.label, h.advance, adv_width))
            r0, r1 = contours_rect(g.contours), contours_rect(h.contours)
            if r0 is not None and r1 is not None and abs(r1[0] - (r0[0] + dx)) > 0.01:
                errors_list.append(t("diff_shift") % (g.name, upto.label, r1[0] - r0[0], dx))
        if result.kern is None:
            continue
        current_state = OldKerning(*source.kerning_now(masters[w]))
        name_set = [g.name for g in next_val.glyphs]
        for lhs in name_set:
            for rhs in name_set:
                expected_val = after[w](lhs, rhs)
                has_any = current_state.value(lhs, rhs)
                if has_any != expected_val:
                    errors_list.append(t("diff_kern") % (lhs, rhs, upto.label, _num(has_any), _num(expected_val)))
    return errors_list


def check_restored(source, snapshot_obj, before, masters):
    """Check after Revert: widths and outline position as before
    writing, kerning — the same pairs and classes"""
    after_master = source.read(masters=masters)
    errors_list = []
    for upto, next_val in zip(before, after_master):
        for g in upto.glyphs:
            i = next_val.by_name(g.name)
            if i is None:
                continue
            h = next_val.glyphs[i]
            if h.advance != g.advance:
                errors_list.append(t("diff_width") % (g.name, upto.label, h.advance, g.advance))
            r0, r1 = contours_rect(g.contours), contours_rect(h.contours)
            if r0 is not None and r1 is not None and abs(r1[0] - r0[0]) > 0.01:
                errors_list.append(t("diff_offset") % (g.name, upto.label, r1[0] - r0[0]))
    for m, (pair_dict, class_set) in snapshot_obj.kerning.items():
        existing_pairs, existing_classes = source.kerning_now(m)
        expected_pairs = {(lhs, left_is_class, rhs, right_is_class, float(qty)) for lhs, left_is_class, rhs, right_is_class, qty in pair_dict if not ((left_is_class or right_is_class) and not qty)}
        has_any = {(lhs, left_is_class, rhs, right_is_class, float(qty)) for lhs, left_is_class, rhs, right_is_class, qty in existing_pairs}
        if expected_pairs != has_any:
            errors_list.append(t("diff_pairs") % (m, len(expected_pairs ^ has_any)))
        if {elem: (sorted(rec), val) for elem, (rec, val) in class_set.items()} != \
                {elem: (sorted(rec), val) for elem, (rec, val) in existing_classes.items()}:
            errors_list.append(t("diff_classes") % m)
    return errors_list


class _Stop(Exception):
    pass


# Choice lists: value → label
_PRECISION = [5, 10, 20, 30, 45]
_LIMITS = [3000, 12000, 30000, 100000, 0]
_ROUNDS = [1, 5, 10]
_PRESET_KEYS = ["default", "display", "light", "custom"]
_RULE_FIELDS = ("looseness", "spacing_threshold", "word_gap", "space_edge", "kern_strength", "kern_threshold",
                "kern_clearance", "kern_precision", "kern_limit", "kern_round", "kern_max_tight",
                "kern_max_loose", "kern_figures")
WINDOW, PANEL = "window", "panel"
_SNAP = 24              # closer than this to the edge — the window snaps and becomes a panel
_PANEL_WIDTH = 400


class Window:
    def __init__(self, source):
        from PythonQt import QtCore, QtGui
        self.QtCore, self.QtGui = QtCore, QtGui
        self.source = source
        self.settings = QtCore.QSettings("Autokerner", "Autokerner")
        self.options = Options.from_json(self._setting("options", ""))
        self.busy = False
        self.stop = False
        self.filling = False
        self.stale = False
        self.applied = False
        self.result = None
        self.rejected_glyphs = set()
        self.calc_rejected = set()
        self.rejected_pairs = set()
        self.snapshots = []
        self._top_pairs = {}
        self._after_masters = {}
        self._banner = None
        # window format and position: wide window or narrow panel at the edge
        # (`self.mode` — different: how kerning is written)
        self.form = WINDOW
        self._panel_width = self._int_setting("panel_width", _PANEL_WIDTH)
        self._window_geo = None
        self._ignore_until = 0.0
        self._last = self._settled_geo = None
        self._pending = False
        self._stable = 0
        self._build()
        self._fill(self.options)
        self._update_selection()
        self.summary.setHtml(t("empty"))
        self._status(t("ready"))
        self._update_buttons()
        # number of selected in the font window — live while the window is open
        self.timer = QtCore.QTimer()
        self.timer.setInterval(1500)
        self.timer.connect("timeout()", self._tick)
        self.timer.start()
        # snapping to edges: track where the window was dragged
        self.geo_timer = QtCore.QTimer()
        self.geo_timer.setInterval(250)
        self.geo_timer.connect("timeout()", self._watch)
        self.geo_timer.start()

    # ── settings between runs ──

    def _setting(self, pair_key, fallback):
        try:
            v = self.settings.value(pair_key)
        except Exception:
            v = None
        return fallback if v is None or v == "" else v

    def _int_setting(self, pair_key, fallback):
        try:
            return int(self._setting(pair_key, fallback))
        except (TypeError, ValueError):
            return fallback

    def _save_settings(self, o=None):
        try:
            self.settings.setValue("options", (o or self._read_options()).to_json())
            self.settings.setValue("text", self.preview_text.text)
            self.settings.setValue("mode", self.form)
            self.settings.setValue("panel_width", str(self._panel_width))
            if self.form == WINDOW:
                self._window_geo = self._frame()
            if self._window_geo:
                self.settings.setValue("window_geo", ",".join(str(int(v)) for v in self._window_geo))
            self.settings.sync()
        except Exception:
            pass

    # ── window assembly ──

    def _build(self):
        QtCore, QtGui = self.QtCore, self.QtGui
        dialog = self.window = QtGui.QDialog()
        dialog.setWindowTitle("%s %s — %s" % (t("title"), __version__, self.source.name))
        # floats above FontLab windows like its panels: clicking in the font window
        # (selecting glyphs) doesn't hide it under the main window
        dialog.setWindowFlags(dialog.windowFlags() | QtCore.Qt.Tool)
        dialog.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        try:
            screen_rect_available = QtGui.QApplication.desktop().availableGeometry(dialog)
            dialog.resize(min(1180, int(screen_rect_available.width() * 0.85)), min(820, int(screen_rect_available.height() * 0.85)))
        except Exception:
            dialog.resize(1100, 760)
        main_layout = QtGui.QVBoxLayout(dialog)

        # title bar: font name large, below it — number of masters and glyphs; on the right —
        # format: wide window or narrow panel at the edge
        glyph_count = len(list(self.source.font.glyphs))
        row_items = QtGui.QHBoxLayout()
        header_label = QtGui.QLabel("<span style='font-size:16pt; font-weight:600'>%s</span><br>"
                             "<span style='color:gray'>%s · %s</span>" % (
                                 _e(self.source.name), _e(t("masters_n") % len(self.source.master_names)),
                                 _e(t("glyphs_n") % glyph_count)))
        row_items.addWidget(header_label, 1)
        # format — icon without label (label in tooltip)
        self.btn_mode = self._button("", self._toggle_mode)
        self.btn_mode.setIconSize(QtCore.QSize(16, 16))
        row_items.addWidget(self.btn_mode, 0, QtCore.Qt.AlignTop)
        main_layout.addLayout(row_items)

        self.main_split = QtGui.QSplitter(QtCore.Qt.Horizontal)
        self.settings_area = self._build_settings()
        self.main_split.addWidget(self.settings_area)
        self.main_split.addWidget(self._build_results())
        self.main_split.setStretchFactor(0, 0)
        self.main_split.setStretchFactor(1, 1)
        self.main_split.setSizes([380, 800])
        main_layout.addWidget(self.main_split, 1)

        # progress and buttons
        self.status = QtGui.QLabel("")
        self.status.setWordWrap(True)
        # always HTML: progress lines are escaped (_e), otherwise in plain text
        # you'd see &#x27; instead of an apostrophe
        self.status.setTextFormat(QtCore.Qt.RichText)
        main_layout.addWidget(self.status)
        self.bar = QtGui.QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setMaximumHeight(8)
        self.bar.setTextVisible(False)
        self.bar.hide()
        main_layout.addWidget(self.bar)
        self.button_grid = QtGui.QGridLayout()
        self.btn_save = self._button(t("save"), self._save)
        self.btn_revert = self._button(t("revert"), self._revert)
        self.btn_stop = self._button(t("stop"), self._stop_clicked)
        self.btn_calc = self._button(t("calc"), self._calculate)
        self.btn_apply = self._button(t("apply"), self._apply)
        self.btn_close = self._button(t("close"), lambda *_: dialog.close())
        self.btn_stop.hide()
        main_layout.addLayout(self.button_grid)

        # the quietest — at the bottom: contact with the author and version
        bottom_layout = QtGui.QHBoxLayout()
        bottom_layout.setSpacing(2)
        bottom_layout.addWidget(self._link(self._icon("globe"), "", self._open_site,
                                 t("site_tip") % SITE_URL.split("//")[-1]))
        bottom_layout.addWidget(self._link(self._icon("mail"), t("report_bug"), self._copy_email,
                                 t("report_bug_tip") % EMAIL))
        bottom_layout.addStretch(1)
        bottom_layout.addWidget(self._note(t("free")))
        bottom_layout.addWidget(self._link(None, t("support"), self._open_support, t("support_tip")))
        main_layout.addLayout(bottom_layout)
        self._narrow = None
        self._relayout(False)
        dialog.connect("finished(int)", self._closed)

    def _button(self, text_str, action):
        button_obj = self.QtGui.QPushButton(text_str)
        button_obj.setAutoDefault(False)
        button_obj.setDefault(False)
        button_obj.clicked.connect(lambda *_: action())
        return button_obj

    def _link(self, icon, text_str, action, tooltip=None):
        """Quiet link button: gray small text, icon, pointer cursor"""
        QtCore, QtGui = self.QtCore, self.QtGui
        button_obj = QtGui.QPushButton(text_str)
        button_obj.setFlat(True)
        button_obj.setAutoDefault(False)
        button_obj.setDefault(False)
        button_obj.setCursor(QtGui.QCursor(QtCore.Qt.PointingHandCursor))
        button_obj.setStyleSheet("QPushButton { color: gray; font-size: 11px; border: none; padding: 2px 4px; "
                             "text-align: left; } QPushButton:hover { color: palette(link); }")
        if icon is not None:
            button_obj.setIcon(icon)
            button_obj.setIconSize(QtCore.QSize(14, 14))
        if tooltip:
            button_obj.setToolTip(tooltip)
        button_obj.clicked.connect(lambda *_: action())
        return button_obj

    def _icon(self, kind_code):
        """Icon drawn right here (no files): envelope, globe, panel or window"""
        QtCore, QtGui = self.QtCore, self.QtGui
        pixmap = QtGui.QPixmap(28, 28)
        pixmap.fill(QtGui.QColor(0, 0, 0, 0))
        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        pen = QtGui.QPen(QtGui.QColor(140, 140, 140))
        pen.setWidthF(2.2)
        painter.setPen(pen)
        if kind_code == "mail":
            painter.drawRoundedRect(QtCore.QRectF(3, 6, 22, 16), 2.5, 2.5)
            painter.drawLine(QtCore.QPointF(4, 8), QtCore.QPointF(14, 15.5))
            painter.drawLine(QtCore.QPointF(14, 15.5), QtCore.QPointF(24, 8))
        elif kind_code == "panel":
            # window with narrow column on the right — 'make panel'
            painter.drawRoundedRect(QtCore.QRectF(3, 5, 22, 18), 2.5, 2.5)
            painter.fillRect(QtCore.QRectF(17, 5, 8, 18), QtGui.QColor(140, 140, 140))
        elif kind_code == "window":
            # wide window with title bar — 'make window'
            painter.drawRoundedRect(QtCore.QRectF(3, 5, 22, 18), 2.5, 2.5)
            painter.drawLine(QtCore.QPointF(3, 10), QtCore.QPointF(25, 10))
        else:
            painter.drawEllipse(QtCore.QRectF(3.5, 3.5, 21, 21))
            painter.drawEllipse(QtCore.QRectF(9.5, 3.5, 9, 21))
            painter.drawLine(QtCore.QPointF(4, 14), QtCore.QPointF(24, 14))
            painter.drawLine(QtCore.QPointF(6, 9), QtCore.QPointF(22, 9))
            painter.drawLine(QtCore.QPointF(6, 19), QtCore.QPointF(22, 19))
        painter.end()
        return QtGui.QIcon(pixmap)

    def _copy_email(self):
        QtGui = self.QtGui
        QtGui.QApplication.clipboard().setText(EMAIL)
        dialog = QtGui.QMessageBox(self.window)
        dialog.setWindowTitle(t("report_bug"))
        dialog.setText(t("email_copied") % EMAIL)
        dialog.exec_()

    def _open_url(self, url):
        self.QtGui.QDesktopServices.openUrl(self.QtCore.QUrl(url))

    def _open_site(self):
        self._open_url(SITE_URL)

    def _open_support(self):
        self._open_url(support_url())

    def _note(self, text_str):
        """Gray small caption in one line (for the bottom line of the window)"""
        label_widget = self.QtGui.QLabel(text_str)
        label_widget.setStyleSheet("color: gray; font-size: 11px;")
        return label_widget

    def _hint(self, text_str):
        label_widget = self.QtGui.QLabel(text_str)
        label_widget.setWordWrap(True)
        label_widget.setStyleSheet("color: gray; font-size: 11px;")
        return label_widget

    def _check(self, text_str, tooltip=None):
        checkbox = self.QtGui.QCheckBox(text_str)
        if tooltip:
            checkbox.setToolTip(tooltip)
        checkbox.connect("toggled(bool)", self._changed)
        return checkbox

    def _radio(self, text_str, tooltip=None):
        button_obj = self.QtGui.QRadioButton(text_str)
        if tooltip:
            button_obj.setToolTip(tooltip)
        button_obj.connect("toggled(bool)", self._changed)
        return button_obj

    def _spin(self, lo, hi, suffix_text, tooltip, special_text=None):
        sidebearing = self.QtGui.QSpinBox()
        sidebearing.setRange(lo, hi)
        sidebearing.setSuffix(suffix_text)
        sidebearing.setToolTip(tooltip)
        if special_text:
            sidebearing.setSpecialValueText(special_text)
        sidebearing.connect("valueChanged(int)", self._changed)
        return sidebearing

    def _combo(self, card_lines, tooltip):
        combo_box = self.QtGui.QComboBox()
        combo_box.addItems(card_lines)
        combo_box.setToolTip(tooltip)
        combo_box.connect("currentIndexChanged(int)", self._changed)
        return combo_box

    def _build_settings(self):
        QtCore, QtGui = self.QtCore, self.QtGui
        page_widget = QtGui.QWidget()
        column_layout = QtGui.QVBoxLayout(page_widget)

        # 1. what to do — the main choice
        group_box = QtGui.QGroupBox(t("sec_what"))
        val = QtGui.QVBoxLayout(group_box)
        self.cb_spacing = self._check(t("do_spacing"), t("do_spacing_tip"))
        self.cb_space = self._check(t("do_space"), t("do_space_tip"))
        self.cb_kerning = self._check(t("do_kerning"), t("do_kerning_tip"))
        for checkbox in (self.cb_spacing, self.cb_space, self.cb_kerning):
            val.addWidget(checkbox)
        self.mode_box = QtGui.QWidget()
        rgt = QtGui.QVBoxLayout(self.mode_box)
        rgt.setContentsMargins(22, 2, 0, 0)
        rgt.addWidget(QtGui.QLabel(t("mode_label")))
        self.rb_replace = self._radio(t("mode_replace"))
        self.rb_merge = self._radio(t("mode_merge"))
        rgt.addWidget(self.rb_replace)
        rgt.addWidget(self.rb_merge)
        self.mode_note = self._hint(t("mode_merge_note"))
        # height — for a long tooltip: when switching modes the blocks below don't jump
        self.mode_note.setMinimumHeight(self.mode_note.sizeHint.height() + 4)
        self.mode_note.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        rgt.addWidget(self.mode_note)
        val.addWidget(self.mode_box)
        column_layout.addWidget(group_box)

        # 2. which glyphs
        group_box = QtGui.QGroupBox(t("sec_where"))
        val = QtGui.QVBoxLayout(group_box)
        self.rb_all = self._radio(t("glyphs_all"))
        self.rb_sel = self._radio(t("glyphs_sel"), t("glyphs_sel_tip"))
        val.addWidget(self.rb_all)
        val.addWidget(self.rb_sel)
        self.cb_formula = self._check(t("keep_formula"), t("keep_formula_tip"))
        self.cb_marked = self._check(t("keep_marked"), t("keep_marked_tip"))
        self.cb_nbsp = self._check(t("nbsp"), t("nbsp_tip"))
        for checkbox in (self.cb_formula, self.cb_marked, self.cb_nbsp):
            val.addWidget(checkbox)
        column_layout.addWidget(group_box)

        # 3. masters — only if there's more than one; checkboxes in two columns
        # (clicking the name also checks the box, unlike a list)
        self.master_checks = []
        if len(self.source.master_names) > 1:
            group_box = QtGui.QGroupBox(t("sec_masters"))
            grid_layout = QtGui.QGridLayout(group_box)
            half_count = (len(self.source.master_names) + 1) // 2
            for n, gname in enumerate(self.source.master_names):
                checkbox = self._check(gname)
                grid_layout.addWidget(checkbox, n % half_count, n // half_count)
                self.master_checks.append(checkbox)
            column_layout.addWidget(group_box)

        # 4. rule: preset at the top, fine-tuning collapsed
        group_box = QtGui.QGroupBox(t("sec_rule"))
        val = QtGui.QVBoxLayout(group_box)
        row_items = QtGui.QHBoxLayout()
        row_items.addWidget(QtGui.QLabel(t("preset")))
        self.preset = QtGui.QComboBox()
        self.preset.addItems([preset_title(elem) for elem in _PRESET_KEYS[:-1]] + [t("custom")])
        self.preset.connect("currentIndexChanged(int)", self._preset_chosen)
        row_items.addWidget(self.preset, 1)
        val.addLayout(row_items)
        self.preset_note = self._hint("")
        val.addWidget(self.preset_note)
        self.fine_button = QtGui.QPushButton("▸ " + t("fine"))
        self.fine_button.setFlat(True)
        self.fine_button.setAutoDefault(False)
        self.fine_button.setStyleSheet("text-align: left; font-weight: 600;")
        self.fine_button.clicked.connect(lambda *_: self._toggle_fine())
        val.addWidget(self.fine_button)
        self.fine = QtGui.QWidget()
        fine_layout = QtGui.QVBoxLayout(self.fine)
        fine_layout.setContentsMargins(8, 0, 0, 0)
        fine_layout.addWidget(self._subtitle(t("sub_spacing")))
        shp = QtGui.QFormLayout()
        self.sp_looseness = self._spin(-30, 30, " %", t("looseness_tip"))
        self.sp_threshold = self._spin(2, 60, t("per_mille"), t("threshold_tip"))
        self.sp_word_gap = self._spin(25, 80, " %", t("word_gap_tip"))
        self.co_space_fit = self._combo(t("space_fit_items").split("|"), t("space_fit_tip"))
        self.sp_side_h = self._spin(0, 300, t("per_mille"), t("side_h_tip"), t("auto"))
        self.cb_from_zero = self._check(t("from_zero_on"), t("from_zero_on_tip"))
        shp.addRow(t("looseness"), self.sp_looseness)
        shp.addRow(t("threshold"), self.sp_threshold)
        shp.addRow(t("word_gap"), self.sp_word_gap)
        shp.addRow(t("space_fit"), self.co_space_fit)
        shp.addRow(t("side_h"), self.sp_side_h)
        fine_layout.addLayout(shp)
        fine_layout.addWidget(self.cb_from_zero)
        fine_layout.addWidget(self._subtitle(t("sub_kerning")))
        shp = QtGui.QFormLayout()
        self.sp_strength = self._spin(30, 200, " %", t("strength_tip"))
        self.sp_kthreshold = self._spin(1, 40, t("per_mille"), t("kthreshold_tip"))
        self.sp_clearance = self._spin(0, 80, t("per_mille"), t("clearance_tip"))
        self.co_precision = self._combo(["%d%s" % (x, t("per_mille")) for x in _PRECISION], t("precision_tip"))
        self.co_limit = self._combo([_n(x) if x else t("no_limit") for x in _LIMITS], t("limit_tip"))
        self.co_round = self._combo(["%d" % x for x in _ROUNDS], t("round_tip"))
        self.co_figures = self._combo(t("figures_items").split("|"), t("figures_tip"))
        self.sp_max_tight = self._spin(0, 400, t("per_mille"), t("max_tight_tip"), t("no_limit"))
        self.sp_max_loose = self._spin(0, 400, t("per_mille"), t("max_loose_tip"), t("no_limit"))
        shp.addRow(t("strength"), self.sp_strength)
        shp.addRow(t("kthreshold"), self.sp_kthreshold)
        shp.addRow(t("clearance"), self.sp_clearance)
        shp.addRow(t("figures"), self.co_figures)
        shp.addRow(t("precision"), self.co_precision)
        shp.addRow(t("limit"), self.co_limit)
        shp.addRow(t("round"), self.co_round)
        shp.addRow(t("max_tight"), self.sp_max_tight)
        shp.addRow(t("max_loose"), self.sp_max_loose)
        fine_layout.addLayout(shp)
        reset_btn = self._button(t("reset"), self._reset)
        fine_layout.addWidget(reset_btn)
        val.addWidget(self.fine)
        self.fine.hide()
        column_layout.addWidget(group_box)
        column_layout.addStretch(1)

        scroll_area = QtGui.QScrollArea()
        scroll_area.setWidget(page_widget)
        scroll_area.setWidgetResizable(True)
        scroll_area.setMinimumWidth(350)
        return scroll_area

    def _subtitle(self, text_str):
        label_widget = self.QtGui.QLabel(text_str)
        label_widget.setStyleSheet("font-weight: 600; margin-top: 6px;")
        return label_widget

    def _build_results(self):
        QtCore, QtGui = self.QtCore, self.QtGui
        self.tabs = QtGui.QTabWidget()

        # summary
        self.summary = QtGui.QTextBrowser()
        self.summary.setOpenExternalLinks(True)
        self.tabs.addTab(self.summary, t("tab_summary"))

        # live preview
        page_widget = self.page_preview = QtGui.QWidget()
        val = QtGui.QVBoxLayout(page_widget)
        self.preview_grid = QtGui.QGridLayout()
        self.preview_text = QtGui.QLineEdit(self._setting("text", DEFAULT_TEXT))
        self.preview_text.connect("textChanged(QString)", lambda *_: self._draw_preview())
        self.preview_master = QtGui.QComboBox()
        self.preview_master.hide()
        self.preview_master.connect("currentIndexChanged(int)", lambda *_: self._draw_preview())
        self.preview_size = QtGui.QSpinBox()
        self.preview_size.setRange(16, 200)
        self.preview_size.setValue(48)
        self.preview_size.setSuffix(" px")
        self.preview_size.connect("valueChanged(int)", lambda *_: self._draw_preview())
        self.preview_kern = QtGui.QCheckBox(t("preview_kern"))
        self.preview_kern.setChecked(True)
        self.preview_kern.connect("toggled(bool)", lambda *_: self._draw_preview())
        val.addLayout(self.preview_grid)
        self.preview_area = QtGui.QScrollArea()
        self.preview_label = QtGui.QLabel(t("preview_empty"))
        self.preview_label.setAlignment(QtCore.Qt.AlignLeft | QtCore.Qt.AlignTop)
        self.preview_label.setMargin(12)
        self.preview_area.setWidget(self.preview_label)
        self.preview_area.setWidgetResizable(True)
        val.addWidget(self.preview_area, 1)
        val.addWidget(self._hint(t("preview_hint")))
        self.tabs.addTab(page_widget, t("tab_preview"))

        # edits
        page_widget = self.page_edits = QtGui.QWidget()
        val = QtGui.QVBoxLayout(page_widget)
        row_items = QtGui.QHBoxLayout()
        self.search = QtGui.QLineEdit()
        self.search.setPlaceholderText(t("search"))
        self.search.connect("textChanged(QString)", lambda *_: self._fill_edits())
        row_items.addWidget(self.search, 1)
        self.edits_master = QtGui.QComboBox()
        self.edits_master.hide()
        self.edits_master.connect("currentIndexChanged(int)", lambda *_: self._fill_edits())
        row_items.addWidget(self.edits_master)
        val.addLayout(row_items)
        splitter = self.edits_split = QtGui.QSplitter(QtCore.Qt.Horizontal)
        left_widget = QtGui.QWidget()
        lhs = QtGui.QVBoxLayout(left_widget)
        lhs.setContentsMargins(0, 0, 0, 0)
        self.glyphs_title = self._subtitle("")
        lhs.addWidget(self.glyphs_title)
        self.glyphs_table = self._table([" ", t("glyph"), t("lsb"), t("rsb"), t("width")])
        self.glyphs_table.connect("itemChanged(QTableWidgetItem*)", self._glyph_ticked)
        lhs.addWidget(self.glyphs_table)
        right_widget = QtGui.QWidget()
        rhs = QtGui.QVBoxLayout(right_widget)
        rhs.setContentsMargins(0, 0, 0, 0)
        self.pairs_title = self._subtitle("")
        rhs.addWidget(self.pairs_title)
        self.pairs_table = self._table([" ", t("pair"), t("now"), t("after")])
        self.pairs_table.connect("itemChanged(QTableWidgetItem*)", self._pair_ticked)
        rhs.addWidget(self.pairs_table)
        splitter.addWidget(left_widget)
        splitter.addWidget(right_widget)
        splitter.setSizes([400, 400])
        val.addWidget(splitter, 1)
        val.addWidget(self._hint(t("edits_hint")))
        self.tabs.addTab(page_widget, t("tab_edits"))
        self.tabs.connect("currentChanged(int)", lambda *_: self._tab_shown())
        self._glyph_rows = []
        self._pair_rows = []
        return self.tabs

    def _table(self, headers):
        QtGui = self.QtGui
        kern_table_obj = QtGui.QTableWidget()
        kern_table_obj.setColumnCount(len(headers))
        kern_table_obj.setHorizontalHeaderLabels(headers)
        kern_table_obj.verticalHeader().hide()
        kern_table_obj.setEditTriggers(QtGui.QAbstractItemView.NoEditTriggers)
        kern_table_obj.setSelectionMode(QtGui.QAbstractItemView.NoSelection)
        kern_table_obj.horizontalHeader().setStretchLastSection(True)
        return kern_table_obj

    # ── settings ⇄ window ──

    def _fill(self, o):
        self.filling = True
        try:
            self.cb_spacing.setChecked(bool(o.spacing))
            self.cb_space.setChecked(bool(o.space))
            self.cb_kerning.setChecked(bool(o.kerning))
            self.rb_merge.setChecked(o.kern_mode == MERGE)
            self.rb_replace.setChecked(o.kern_mode != MERGE)
            self.rb_sel.setChecked(o.glyphs == SELECTED)
            self.rb_all.setChecked(o.glyphs != SELECTED)
            self.cb_formula.setChecked(bool(o.keep_metric_keys))
            self.cb_marked.setChecked(bool(o.keep_marked))
            self.cb_nbsp.setChecked(bool(o.nbsp_follows_space))
            selected_list = set(o.masters or []) & set(self.source.master_names)
            for checkbox, gname in zip(self.master_checks, self.source.master_names):
                checkbox.setChecked(not selected_list or gname in selected_list)
            self.sp_looseness.setValue(int(o.looseness))
            self.sp_threshold.setValue(int(o.spacing_threshold))
            self.sp_word_gap.setValue(int(o.word_gap))
            self.co_space_fit.setCurrentIndex(0 if o.space_edge else 1)
            self.sp_side_h.setValue(int(o.spacing_side_h or 0))
            self.cb_from_zero.setChecked(bool(o.spacing_from_zero))
            self.sp_strength.setValue(int(o.kern_strength))
            self.sp_kthreshold.setValue(int(o.kern_threshold))
            self.sp_clearance.setValue(int(o.kern_clearance))
            self.co_precision.setCurrentIndex(self._index(_PRECISION, o.kern_precision, 1))
            self.co_limit.setCurrentIndex(self._index(_LIMITS, o.kern_limit, 1))
            self.co_round.setCurrentIndex(self._index(_ROUNDS, o.kern_round, 0))
            self.sp_max_tight.setValue(int(o.kern_max_tight))
            self.sp_max_loose.setValue(int(o.kern_max_loose))
            self.co_figures.setCurrentIndex(self._index(list(FIGURES), o.kern_figures, 0))
            self.preset.setCurrentIndex(_PRESET_KEYS.index(self._preset_of(o)))
        finally:
            self.filling = False
        self._sync_enabled()

    @staticmethod
    def _index(value_rows, val_at, fallback):
        return value_rows.index(val_at) if val_at in value_rows else fallback

    def _read_options(self):
        o = Options()
        o.spacing = self.cb_spacing.isChecked()
        o.space = self.cb_space.isChecked()
        o.kerning = self.cb_kerning.isChecked()
        o.kern_mode = MERGE if self.rb_merge.isChecked() else REPLACE
        o.glyphs = SELECTED if self.rb_sel.isChecked() else ALL
        o.keep_metric_keys = self.cb_formula.isChecked()
        o.keep_marked = self.cb_marked.isChecked()
        o.nbsp_follows_space = self.cb_nbsp.isChecked()
        selected_list = [gname for checkbox, gname in zip(self.master_checks, self.source.master_names)
                   if checkbox.isChecked()]
        o.masters = None if not self.master_checks or len(selected_list) == len(self.source.master_names) \
            else selected_list
        o.looseness = self.sp_looseness.value
        o.spacing_threshold = self.sp_threshold.value
        o.word_gap = self.sp_word_gap.value
        o.space_edge = self.co_space_fit.currentIndex != 1
        o.spacing_side_h = self.sp_side_h.value
        o.spacing_from_zero = self.cb_from_zero.isChecked()
        o.kern_strength = self.sp_strength.value
        o.kern_threshold = self.sp_kthreshold.value
        o.kern_clearance = self.sp_clearance.value
        o.kern_precision = _PRECISION[max(0, self.co_precision.currentIndex)]
        o.kern_limit = _LIMITS[max(0, self.co_limit.currentIndex)]
        o.kern_round = _ROUNDS[max(0, self.co_round.currentIndex)]
        o.kern_max_tight = self.sp_max_tight.value
        o.kern_max_loose = self.sp_max_loose.value
        o.kern_figures = FIGURES[max(0, self.co_figures.currentIndex)]
        return o

    @staticmethod
    def _preset_of(o):
        for pair_key in PRESETS:
            if all(getattr(preset(pair_key, o), sidebearing) == getattr(o, sidebearing) for sidebearing in _RULE_FIELDS):
                return pair_key
        return "custom"

    def _sync_enabled(self):
        """Dependent settings are disabled together with their main item;
        tooltips under mode and preset — for the selected one"""
        spacing_enabled, space_widths, kern_options = (self.cb_spacing.isChecked(), self.cb_space.isChecked(),
                                   self.cb_kerning.isChecked())
        self.mode_box.setEnabled(kern_options)
        self.mode_note.setText(t("mode_merge_note") if self.rb_merge.isChecked() else t("mode_replace_note"))
        self.cb_nbsp.setEnabled(space_widths)
        for sidebearing in (self.sp_looseness, self.sp_threshold, self.sp_side_h, self.cb_from_zero):
            sidebearing.setEnabled(spacing_enabled)
        self.sp_word_gap.setEnabled(space_widths)
        self.co_space_fit.setEnabled(space_widths)
        for sidebearing in (self.sp_strength, self.sp_kthreshold, self.sp_clearance, self.co_figures,
                     self.co_precision, self.co_limit, self.co_round, self.sp_max_tight, self.sp_max_loose):
            sidebearing.setEnabled(kern_options)
        pair_key = _PRESET_KEYS[max(0, self.preset.currentIndex)]
        self.preset_note.setText(preset_note(pair_key) if pair_key in PRESET_NOTES else t("custom_note"))

    def _changed(self, *_):
        if self.filling:
            return
        self.filling = True
        try:
            self.preset.setCurrentIndex(_PRESET_KEYS.index(self._preset_of(self._read_options())))
        finally:
            self.filling = False
        self._sync_enabled()
        if self.rb_sel.isChecked():
            self._update_selection()
        self._mark_stale()

    def _preset_chosen(self, *_):
        if self.filling:
            return
        pair_key = _PRESET_KEYS[max(0, self.preset.currentIndex)]
        if pair_key != "custom":
            self._fill(preset(pair_key, self._read_options()))
        self._sync_enabled()
        self._mark_stale()

    def _reset(self):
        self._fill(Options())
        self._mark_stale()

    def _toggle_fine(self):
        visible_state = not self.fine.isVisible()
        self.fine.setVisible(visible_state)
        self.fine_button.setText(("▾ " if visible_state else "▸ ") + t("fine"))

    def _update_selection(self):
        selected_list = self.source.selected_names()
        self.rb_sel.setText(t("glyphs_sel_n") % len(selected_list) if selected_list is not None else t("glyphs_sel"))

    def _tick(self):
        """Every one and a half seconds: number of selected glyphs and line wrapping
        for the new window width"""
        if not self.busy and self.window.isVisible():
            try:
                self._update_selection()
                if self._on(self.page_preview) and self.result is not None and \
                        self.preview_area.viewport().width != getattr(self, "_preview_width", None):
                    self._draw_preview()
            except Exception:
                self.timer.stop()

    def _mark_stale(self):
        if self.result is not None and not self.applied and not self.stale:
            self.stale = True
            self._status(t("stale"))
        self._update_buttons()

    # ── window and panel ──

    def _relayout(self, narrow):
        """Layout for the format. In the window — settings on the left, summary on the right,
        buttons in a row; in the narrow panel — everything in one column: settings
        as the first tab, edit tables one below the other, buttons in two rows"""
        QtCore = self.QtCore
        if narrow == self._narrow:
            return
        self._narrow = narrow
        if narrow:
            self.tabs.insertTab(0, self.settings_area, t("tab_settings"))
            if self.result is None:
                self.tabs.setCurrentIndex(0)
            self.edits_split.setOrientation(QtCore.Qt.Vertical)
        else:
            i = self.tabs.indexOf(self.settings_area)
            if i >= 0:
                self.tabs.removeTab(i)
            self.main_split.insertWidget(0, self.settings_area)
            self.settings_area.show()
            self.main_split.setSizes([380, 800])
            self.edits_split.setOrientation(QtCore.Qt.Horizontal)
        self._grid(self.preview_grid, [
            (self.preview_text, 0, 0, 1, 4), (self.preview_size, 1, 0, 1, 1),
            (self.preview_kern, 1, 1, 1, 1), (self.preview_master, 1, 2, 1, 1)] if narrow else [
            (self.preview_text, 0, 0, 1, 1), (self.preview_master, 0, 1, 1, 1),
            (self.preview_size, 0, 2, 1, 1), (self.preview_kern, 0, 3, 1, 1)],
            [3] if narrow else [0])
        # next step button — next to Stop; in the panel Close is not needed:
        # the panel has a close button in the title bar
        self._grid(self.button_grid, [
            (self.btn_stop, 0, 0, 1, 1), (self.btn_calc, 0, 1, 1, 1), (self.btn_apply, 0, 2, 1, 1),
            (self.btn_save, 1, 1, 1, 1), (self.btn_revert, 1, 2, 1, 1)] if narrow else [
            (self.btn_save, 0, 0, 1, 1), (self.btn_revert, 0, 1, 1, 1), (self.btn_stop, 0, 3, 1, 1),
            (self.btn_calc, 0, 4, 1, 1), (self.btn_apply, 0, 5, 1, 1), (self.btn_close, 0, 6, 1, 1)],
            [1, 2] if narrow else [2])
        self.btn_close.setVisible(not narrow)
        self.btn_mode.setIcon(self._icon("window" if narrow else "panel"))
        self.btn_mode.setAccessibleName(t("to_window") if narrow else t("to_panel"))
        self.btn_mode.setToolTip(t("to_window_tip") if narrow else t("to_panel_tip"))
        if self.result is not None and getattr(self, "report", None) is not None:
            self._show_summary(self._banner)
        self._tab_shown()

    @staticmethod
    def _grid(grid_layout, placements, stretch_cols):
        for widget_item, *_ in placements:
            grid_layout.removeWidget(widget_item)
        for c in range(8):
            grid_layout.setColumnStretch(c, 0)
        for widget_item, r, c, rs, cs in placements:
            grid_layout.addWidget(widget_item, r, c, rs, cs)
        for c in stretch_cols:
            grid_layout.setColumnStretch(c, 1)

    def _frame(self):
        g = self.window.frameGeometry
        return (g.x(), g.y(), g.width(), g.height())

    def _title_height(self):
        return max(0, self.window.frameGeometry.height() - self.window.geometry.height())

    def _edges(self):
        """Edges the panel snaps to: (x, side, top, height).
        Side 'left' — panel goes to the right of the edge, 'right' — to the left.
        Edges of the screen, font windows, and FontLab panel columns"""
        QtGui = self.QtGui
        screen_edges = []
        try:
            screen_rect = QtGui.QApplication.desktop().availableGeometry(self.window)
            screen_edges += [(screen_rect.x(), "left", screen_rect.y(), screen_rect.height()), (screen_rect.x() + screen_rect.width(), "right", screen_rect.y(), screen_rect.height())]
        except Exception:
            pass
        for w in QtGui.QApplication.topLevelWidgets():
            try:
                if not w.isVisible() or type(w).__name__ not in ("YFrameWindow", "YDock", "ToolbarPanel"):
                    continue
                g = w.frameGeometry
                screen_edges += [(g.x() + g.width(), "left", g.y(), g.height()), (g.x(), "right", g.y(), g.height())]
            except Exception:
                continue
        return [elem for elem in screen_edges if elem[3] >= 300]

    def _snap_target(self, x, y, w, h):
        best_snap = None
        for edge, class_side, top_y, height_val in self._edges():
            if min(y + h, top_y + height_val) - max(y, top_y) < min(h, height_val) / 2:
                continue
            d = abs(x - edge) if class_side == "left" else abs(x + w - edge)
            if d <= _SNAP and (best_snap is None or d < best_snap[0]):
                best_snap = (d, edge, class_side, top_y, height_val)
        return best_snap[1:] if best_snap else None

    def _default_dock(self):
        """Where the panel goes by button: to the left of the right FontLab panel
        column, otherwise at the right edge of the font window, otherwise at the screen edge"""
        QtGui = self.QtGui
        column_rects, windows = [], []
        for w in QtGui.QApplication.topLevelWidgets():
            try:
                if not w.isVisible():
                    continue
                g = w.frameGeometry
                if type(w).__name__ == "YDock" and g.height() >= 300:
                    column_rects.append((g.x(), "right", g.y(), g.height()))
                elif type(w).__name__ == "YFrameWindow":
                    windows.append((g.width() * g.height(), (g.x() + g.width(), "right", g.y(), g.height())))
            except Exception:
                continue
        if column_rects:
            return max(column_rects)
        if windows:
            return max(windows)[1]
        screen_edges = [elem for elem in self._edges() if elem[1] == "right"]
        return screen_edges[0] if screen_edges else None

    def _place(self, x, y, w, height_val):
        """Position the window: frame from (x, y), height — full, with title bar.
        Layout is recalculated first: otherwise Qt keeps the minimum of the previous
        (the wide window has a larger one, and the panel would come out wider)"""
        self._ignore_until = time.time() + 0.8
        try:
            self.window.layout().activate()
        except Exception:
            pass
        self.window.resize(int(w), int(max(300, height_val - self._title_height())))
        self.window.move(int(x), int(y))

    def _dock(self, dock_target):
        if dock_target is None:
            return
        edge, class_side, top_y, height_val = dock_target
        w = self._panel_width
        self._place(edge if class_side == "left" else edge - w, top_y, w, height_val)

    def _set_mode(self, mode, dock_target=None, in_place=False):
        """Change format. Panel goes to `target` (by default — at the right
        FontLab column); window — to the previous place or, if it was dragged
        away from the edge, where it was released"""
        if mode == PANEL and self.form == WINDOW:
            self._window_geo = self._frame()
        x, y = self._frame()[:2]
        self.form = mode
        self._relayout(mode == PANEL)
        if mode == PANEL:
            self._dock(dock_target or self._default_dock())
        else:
            geo = self._window_geo or (x, y, 1100, 760)
            if in_place:
                geo = (x, y, geo[2], geo[3])
            try:
                screen_rect = self.QtGui.QApplication.desktop().availableGeometry(self.window)
                w, h = min(geo[2], screen_rect.width()), min(geo[3], screen_rect.height())
                x = max(screen_rect.x(), min(geo[0], screen_rect.x() + screen_rect.width() - w))
                y = max(screen_rect.y(), min(geo[1], screen_rect.y() + screen_rect.height() - h))
                self._place(x, y, w, h)
            except Exception:
                self._place(geo[0], geo[1], geo[2], geo[3])
        self._save_settings()

    def _toggle_mode(self):
        if not self.busy:
            self._set_mode(WINDOW if self.form == PANEL else PANEL)

    def _watch(self):
        """Every quarter second: was the window dragged and released? At the edge —
        snap as panel; panel dragged away from the edge — back to window.
        Size changed by hand is remembered"""
        try:
            if self.busy or not self.window.isVisible():
                return
            current_state = self._frame()
            if time.time() < self._ignore_until:
                self._last = self._settled_geo = current_state
                return
            if current_state != self._last:
                self._last, self._pending, self._stable = current_state, True, 0
                return
            if not self._pending:
                return
            # released — window stands for three ticks (¾ s). Can't ask the mouse button:
            # after dragging by the title bar Qt considers it pressed until a click
            self._stable += 1
            if self._stable < 3:
                return
            self._pending = False
            previous_owner, self._settled_geo = self._settled_geo, current_state
            if previous_owner is None:
                return
            if current_state[2:] != previous_owner[2:]:
                if self.form == PANEL:
                    self._panel_width = current_state[2]
                return
            dock_target = self._snap_target(*current_state)
            if dock_target is not None:
                if self.form == WINDOW:
                    self._set_mode(PANEL, dock_target)
                else:
                    self._dock(dock_target)
            elif self.form == PANEL:
                self._set_mode(WINDOW, in_place=True)
        except Exception:
            self.geo_timer.stop()

    def restore_place(self):
        """After showing: previous format and place (if it was a window — on screen).
        Format is read first: changing the place overwrites it"""
        window_mode = self._setting("mode", WINDOW)
        try:
            g = [int(v) for v in str(self._setting("window_geo", "")).split(",")]
            if len(g) == 4:
                self._window_geo = tuple(g)
                self._set_mode(WINDOW, in_place=False)
        except (TypeError, ValueError):
            pass
        if window_mode == PANEL:
            self._set_mode(PANEL)

    # ── buttons and progress ──

    def _status(self, text_str):
        self.status.setText(text_str)

    def _update_buttons(self):
        has_any = self.result is not None
        is_fresh = has_any and not self.stale and not self.applied and self.rejected_glyphs == self.calc_rejected
        self.btn_calc.setEnabled(not self.busy)
        self.btn_apply.setEnabled(not self.busy and is_fresh)
        # next step is highlighted: before calculation — Calculate, after — Apply
        for button_obj, is_primary in ((self.btn_calc, not is_fresh), (self.btn_apply, is_fresh)):
            font_obj = button_obj.font
            font_obj.setBold(is_primary)
            button_obj.setFont(font_obj)
        self.btn_save.setEnabled(not self.busy and has_any)
        self.btn_revert.setEnabled(not self.busy and bool(self.snapshots))
        self.btn_close.setEnabled(not self.busy)
        self.btn_mode.setEnabled(not self.busy)

    def _begin(self, text_str, can_stop_progress):
        self.busy = True
        self.stop = False
        self.bar.show()
        self.btn_stop.setVisible(can_stop_progress)
        self.btn_stop.setEnabled(can_stop_progress)
        self._status(text_str)
        self._update_buttons()
        self.QtGui.QApplication.processEvents()

    def _end(self):
        self.busy = False
        self.bar.hide()
        self.btn_stop.hide()
        self._update_buttons()

    def _progress(self, text_str):
        if self.stop:
            raise _Stop()
        self._status(_e(_tr(text_str)))
        self.QtGui.QApplication.processEvents()

    def _quiet(self, text_str):
        """Write progress: without Stop — writing cannot be interrupted midway"""
        self._status(_e(_tr(text_str)))
        self.QtGui.QApplication.processEvents()

    def _stop_clicked(self):
        self.stop = True

    def _closed(self, *_):
        self.stop = True
        self.timer.stop()
        self.geo_timer.stop()
        self._save_settings()

    def _error(self, error_msg):
        self._status("<b>%s:</b> %s" % (_e(t("error")), _e(_tr(error_msg))))
        traceback.print_exc()

    # ── calculation ──

    def _calculate(self):
        if self.busy:
            return
        o = self._read_options()
        if not (o.spacing or o.space or o.kerning):
            return self._status(t("nothing"))
        names = [m for m in self.source.master_names if not o.masters or m in o.masters]
        if not names:
            return self._status(t("no_masters"))
        selected_list = None
        if o.glyphs == SELECTED:
            selected_list = self.source.selected_names()
            if selected_list is None:
                return self._status(t("sel_unknown"))
            if not selected_list:
                return self._status(t("sel_empty"))
            self.rb_sel.setText(t("glyphs_sel_n") % len(selected_list))
        self._save_settings(o)
        self._begin(t("progress"), True)
        try:
            start_time = time.time()
            protected_dict = self.source.protected(o, names, selected_list)
            fixed = set(protected_dict) | self.rejected_glyphs
            master_list = self.source.read(progress=self._progress, masters=names)
            fingerprint_value = self.source.fingerprint(names)
            result_obj = run(master_list, options=o, fixed=fixed, progress=self._progress)
            self._progress(t("progress"))
            old = [OldKerning(*self.source.kerning_now(m)) for m in names]
            # kerning of marked glyphs (and their accents) stays unchanged
            own_pairs = kept_glyphs(master_list[0], self.source.marked_names()) if o.keep_marked else set()
            if own_pairs and result_obj.kern is not None:
                result_obj.kern = keep_pairs(result_obj.kern, own_pairs, [g.name for g in master_list[0].glyphs], old)
            only = set(selected_list) if selected_list else None
            kind_code = write_mode(o, old, only) if result_obj.kern is not None else None
            writes = None
            if kind_code in (MISSING, SELECTED_PAIRS):
                self._progress(t("choosing_pairs"))
                writes = pair_writes(result_obj.kern, [g.name for g in master_list[0].glyphs],
                                     {g.name: bool(g.codes) for g in master_list[0].glyphs},
                                     old, kind_code, o.kern_limit or None, only)
            # result is ready — only now it replaces the previous one
            self.result, self.masters, self.names, self.old = result_obj, master_list, names, old
            self.calc_options, self.only, self.mode, self.writes = o, only, kind_code, writes
            self.fingerprint_ = fingerprint_value
            self.calc_rejected = set(self.rejected_glyphs)
            self.stale = self.applied = False
            self._top_pairs, self._after_masters = {}, {}
            reasons = {}
            for reason_key in protected_dict.values():
                reasons[reason_key] = reasons.get(reason_key, 0) + 1
            reasons["rejected"] = len(self.rejected_glyphs - set(protected_dict))
            self.info = {
                "spacing": o.spacing, "space": o.space, "mode": kind_code, "protected": reasons,
                "kept": (len(own_pairs), result_obj.kern.kept_pairs) if own_pairs and result_obj.kern is not None else None,
                "writes": len(writes[0]) if writes else 0,
                "truncated": writes[1] if writes else (result_obj.kern.truncated if result_obj.kern else 0),
                "size": size_estimate(result_obj.kern, kind_code, writes[0] if writes else None) if result_obj.kern else 0,
                "kern_feature": result_obj.kern is not None and self.source.has_kern_feature(),
                "subset": (len(names), len(self.source.master_names))
                if len(names) < len(self.source.master_names) else None,
                "collisions": self._collisions(result_obj, master_list[0]),
                "from_zero": [(names[k], cur_plan.side_h, cur_plan.side_source, cur_plan.side_letters)
                              for k, cur_plan in enumerate(result_obj.plans or [])
                              if getattr(cur_plan, "from_zero", False) and k < len(names)],
            }
            self.report = build(master_list, result_obj, old, after=self._after)
            self._show_summary()
            for combo_box in (self.preview_master, self.edits_master):
                combo_box.blockSignals(True)
                combo_box.clear()
                combo_box.addItems(names)
                combo_box.setVisible(len(names) > 1)
                combo_box.blockSignals(False)
            self._status(t("done_calc") % (time.time() - start_time))
            self._tab_shown(reset_btn=True)
        except _Stop:
            self._status(t("stopped_kept") if self.result is not None and not self.applied
                         else t("stopped"))
        except Exception as error_msg:
            self._error(error_msg)
        finally:
            self._end()

    @staticmethod
    def _collisions(result_obj, cur_master):
        """Figures that meet through a sign: (examples “7,4”, total) or None"""
        if not result_obj.collisions:
            return None

        def symbol_fn(gname):
            i = cur_master.by_name(gname)
            codepoints = cur_master.glyphs[i].codes if i is not None else []
            return chr(codepoints[0]) if codepoints else "/" + gname

        examples = []
        for lhs, rgt, rhs, _ in result_obj.collisions:
            text_str = symbol_fn(lhs) + symbol_fn(rgt) + symbol_fn(rhs)
            if text_str not in examples:
                examples.append(text_str)
            if len(examples) == 4:
                break
        return examples, len(result_obj.collisions)

    def _show_summary(self, banner=None):
        self._banner = banner
        info = dict(self.info)
        info["banner"] = banner
        info["narrow"] = self._narrow
        self.summary_html = report_html(self.report, info)
        self.summary.setHtml(self.summary_html)

    def _after(self, w, rejected=True):
        """Pair value after writing on master w"""
        if self.result.kern is None:
            return self.old[w].value
        return kern_after(self.result.kern, self.old[w], w, self.mode, self.only,
                          self.rejected_pairs if rejected else (), self.writes[0] if self.writes else None)

    def _after_master(self, w):
        m = self._after_masters.get(w)
        if m is None:
            metric_edits = spacing_after(self.result, w)
            cur_master = self.masters[w]
            i = cur_master.glyph(0x20)
            if w in self.result.space and i is not None:
                metric_edits[cur_master.name(i)] = (0, self.result.space[w])
            m = self._after_masters[w] = cur_master.with_metrics(metric_edits, round_points=False)
        return m

    # ── live preview ──

    def _on(self, page_tab):
        return self.tabs.currentIndex == self.tabs.indexOf(page_tab)

    def _tab_shown(self, reset_btn=False):
        if reset_btn and self._on(self.settings_area):
            # in the panel after calculation — straight to the summary
            self.tabs.setCurrentIndex(self.tabs.indexOf(self.summary))
        if self._on(self.page_preview):
            self._draw_preview()
        elif self._on(self.page_edits):
            self._fill_edits()
        if reset_btn and self._on(self.summary):
            self.summary.verticalScrollBar().setValue(0)

    def _path(self, path, glyph, x0, base, scale):
        QtCore = self.QtCore

        def P(p):
            return QtCore.QPointF(x0 + p[0] * scale, base - p[1] * scale)

        for contour_obj in glyph.contours:
            for elem in contour_obj.commands:
                kind_code = elem[0]
                if kind_code == "moveTo":
                    path.moveTo(P(elem[1]))
                elif kind_code == "lineTo":
                    path.lineTo(P(elem[1]))
                elif kind_code == "curveTo":
                    path.cubicTo(P(elem[1]), P(elem[2]), P(elem[3]))
                elif kind_code == "qCurveTo":
                    off_curve, curve_end = elem[1], elem[2]
                    if curve_end is None:
                        # contour of only off-curve points: start — midpoint of last and first
                        curve_end = ((off_curve[-1][0] + off_curve[0][0]) / 2, (off_curve[-1][1] + off_curve[0][1]) / 2)
                        path.moveTo(P(curve_end))
                    for n, point in enumerate(off_curve):
                        next_point = curve_end if n == len(off_curve) - 1 else (
                            (point[0] + off_curve[n + 1][0]) / 2, (point[1] + off_curve[n + 1][1]) / 2)
                        path.quadTo(P(point), P(next_point))
                elif kind_code == "closePath":
                    path.closeSubpath()

    def _draw_preview(self):
        """Preview “now / will be”: text wraps by words to fit the tab width,
        and each chunk has two lines — as now and as will be,
        one under the other, to compare by eye"""
        if not self._on(self.page_preview):
            return
        QtCore, QtGui = self.QtCore, self.QtGui
        if self.result is None:
            self.preview_label.setPixmap(QtGui.QPixmap())
            self.preview_label.setText(t("preview_empty"))
            return
        w = max(0, self.preview_master.currentIndex)
        upto, after_master = self.masters[w], self._after_master(w)
        name_set = parse_text(self.preview_text.text, upto)
        with_kerning = self.preview_kern.isChecked()
        fea_lines = [(t("now"), upto, self.old[w].value if with_kerning else None, False),
                  (t("after"), after_master, self._after(w) if with_kerning else None, True)]
        font_size = self.preview_size.value
        scale_factor = font_size / float(upto.upm)
        caption_margin, margin = 70, 16
        self._preview_width = self.preview_area.viewport().width
        available_width = max(200, self._preview_width - caption_margin - 2 * margin - 8)

        # words — by space; chunk grows while both lines fit
        i = upto.glyph(0x20)
        space_widths = upto.name(i) if i is not None else None
        words, word = [], []
        for gname in name_set:
            word.append(gname)
            if gname == space_widths:
                words.append(word)
                word = []
        if word:
            words.append(word)

        def adv_width(chunk):
            return max(layout(chunk, mst, elem)[1] for _, mst, elem, _ in fea_lines) * scale_factor

        chunks, chunk = [], []
        for word in words:
            if chunk and adv_width(chunk + word) > available_width:
                chunks.append(chunk)
                chunk = []
            chunk = chunk + word
        if chunk or not chunks:
            chunks.append(chunk)

        line_step = int(font_size * 1.35)
        gap = int(font_size * 0.6)
        height_val = 2 * margin + len(chunks) * (2 * line_step + gap)
        full_width = int(max([adv_width(elem) for elem in chunks] + [available_width])) + caption_margin + 2 * margin
        pixmap = QtGui.QPixmap(min(full_width, 16000), min(height_val, 16000))
        pixmap.fill(QtGui.QColor(255, 255, 255))
        painter = QtGui.QPainter(pixmap)
        painter.setRenderHint(QtGui.QPainter.Antialiasing)
        edited_glyphs = set(spacing_after(self.result, w))
        if w in self.result.space and space_widths is not None:
            edited_glyphs.add(space_widths)
        top_y = margin
        for chunk in chunks:
            for n, (caption, mst, kern_options, highlight) in enumerate(fea_lines):
                base_shift = top_y + n * line_step + font_size * 0.95
                painter.setPen(QtGui.QColor(150, 150, 150))
                painter.drawText(QtCore.QPointF(margin, base_shift), caption)
                regular_path, own_pairs = QtGui.QPainterPath(), QtGui.QPainterPath()
                for file_path in (regular_path, own_pairs):
                    file_path.setFillRule(QtCore.Qt.WindingFill)
                for gname, x in layout(chunk, mst, kern_options)[0]:
                    gl = mst.glyphs[mst.by_name(gname)]
                    self._path(own_pairs if highlight and gname in edited_glyphs else regular_path, gl,
                               margin + caption_margin + x * scale_factor, base_shift, scale_factor)
                painter.fillPath(regular_path, QtGui.QBrush(QtGui.QColor(20, 20, 20)))
                painter.fillPath(own_pairs, QtGui.QBrush(QtGui.QColor(30, 90, 200)))
            top_y += 2 * line_step + gap
            painter.setPen(QtGui.QColor(225, 225, 225))
            painter.drawLine(margin, top_y - gap // 2, pixmap.width() - margin, top_y - gap // 2)
        painter.end()
        self.preview_label.setText("")
        self.preview_label.setPixmap(pixmap)

    # ── edits ──

    def _find_glyph(self, query_string):
        m = self.masters[0]
        if m.by_name(query_string) is not None:
            return query_string
        if len(query_string) == 1 and m.glyph(ord(query_string)) is not None:
            return m.name(m.glyph(ord(query_string)))
        return None

    def _fill_edits(self):
        if not self._on(self.page_edits) or self.result is None:
            return
        w = max(0, self.edits_master.currentIndex)
        query_string = self.search.text.strip()
        gl = self._find_glyph(query_string) if query_string else None
        self._fill_glyphs(w, query_string, gl)
        self._fill_pairs(w, query_string, gl)

    def _row(self, kern_table_obj, r, checkbox, cell_texts):
        QtCore, QtGui = self.QtCore, self.QtGui
        table_item = QtGui.QTableWidgetItem("")
        table_item.setFlags(QtCore.Qt.ItemIsUserCheckable | QtCore.Qt.ItemIsEnabled)
        table_item.setCheckState(QtCore.Qt.Checked if checkbox else QtCore.Qt.Unchecked)
        kern_table_obj.setItem(r, 0, table_item)
        for c, text_str in enumerate(cell_texts):
            kern_table_obj.setItem(r, c + 1, QtGui.QTableWidgetItem(text_str))

    def _label(self, gname):
        """Glyph for the table: character if there's a code, and name"""
        g = self.masters[0].glyphs[self.masters[0].by_name(gname)]
        codepoint = g.codes[0] if g.codes else None
        if codepoint is None or codepoint <= 0x20 or 0x7F <= codepoint < 0xA0 or codepoint == 0xA0:
            return gname
        return "%s  %s" % (chr(codepoint), gname)

    def _pair_label(self, lhs, rhs):
        """Pair for the table: “To   T o” — as characters, then names"""
        m = self.masters[0]
        chars = []
        for gname in (lhs, rhs):
            g = m.glyphs[m.by_name(gname)]
            codepoint = g.codes[0] if g.codes else None
            chars.append(chr(codepoint) if codepoint is not None and codepoint > 0x20 and not 0x7F <= codepoint <= 0xA0 else "/" + gname)
        return "%s    %s %s" % ("".join(chars), lhs, rhs)

    def _fill_glyphs(self, w, query_string, gl):
        mst = self.masters[w]
        edit_rows = []
        for gname, per_master_dict in self.result.spacing.items():
            placement_val = per_master_dict.get(w)
            i = mst.by_name(gname)
            if placement_val is None or i is None:
                continue
            dx, adv_width = placement_val
            prev_val = mst.advance(i)
            r = contours_rect(mst.contours(i))
            if r is None:
                # empty glyph (spaces): no sidebearings, only width
                edit_rows.append((abs(adv_width - prev_val), gname, True, None, None, (prev_val, adv_width)))
                continue
            left_sb, right_sb = irnd(r[0]), prev_val - irnd(r[2])
            edit_rows.append((max(abs(dx), abs(adv_width - prev_val - dx)), gname, True,
                         (left_sb, left_sb + dx), (right_sb, right_sb + adv_width - prev_val - dx), (prev_val, adv_width)))
        edit_rows.sort(key=lambda rgt: (-rgt[0], rgt[1]))
        rejected_rows = [(0, gname, False, None, None, None) for gname in sorted(self.rejected_glyphs)
                  if gname not in self.result.spacing]
        edit_rows = rejected_rows + edit_rows
        if query_string:
            edit_rows = [rgt for rgt in edit_rows if rgt[1] == gl or query_string.lower() in rgt[1].lower()]
        kern_table_obj = self.glyphs_table
        kern_table_obj.blockSignals(True)
        kern_table_obj.setRowCount(len(edit_rows))
        self._glyph_rows = []
        for n, (_, gname, _, left_sb, right_sb, width_val) in enumerate(edit_rows):
            if width_val is None:
                cell_texts = [self._label(gname), t("kept"), "", ""]
            else:
                cell_texts = [self._label(gname)] + ["—" if kern_pair is None else (
                    "%s → %s" % (_num(kern_pair[0]), _num(kern_pair[1])) if kern_pair[0] != kern_pair[1] else _num(kern_pair[0]))
                    for kern_pair in (left_sb, right_sb, width_val)]
            self._row(kern_table_obj, n, gname not in self.rejected_glyphs, cell_texts)
            self._glyph_rows.append(gname)
        kern_table_obj.resizeColumnsToContents()
        kern_table_obj.blockSignals(False)
        self.glyphs_title.setText(t("edits_glyphs") % len(edit_rows))

    def _fill_pairs(self, w, query_string, gl):
        upto = self.old[w].value
        after_master = self._after(w, rejected=False)
        if query_string and gl is None:
            edit_rows = []
            card_title = t("edits_pairs_none") % query_string
        elif gl is not None:
            edit_rows = changed_pairs([g.name for g in self.masters[0].glyphs], upto, after_master, glyph=gl)
            card_title = t("edits_pairs_glyph") % (gl, len(edit_rows))
        else:
            edit_rows = self._top_pairs.get(w)
            if edit_rows is None:
                previous_owner = self.status.text
                self._quiet(t("counting_pairs"))
                encoded_glyphs = [g.name for g in self.masters[0].glyphs if g.codes]
                edit_rows = self._top_pairs[w] = changed_pairs(encoded_glyphs, upto, after_master, top=300)
                self._status(previous_owner)
            card_title = t("edits_pairs_top") % len(edit_rows)
        kern_table_obj = self.pairs_table
        kern_table_obj.blockSignals(True)
        kern_table_obj.setRowCount(len(edit_rows))
        self._pair_rows = []
        for n, (lhs, rhs, prev_val, next_val) in enumerate(edit_rows):
            pair_key = lhs + "|" + rhs
            self._row(kern_table_obj, n, pair_key not in self.rejected_pairs,
                      [self._pair_label(lhs, rhs), _num(prev_val), _num(next_val)])
            self._pair_rows.append(pair_key)
        kern_table_obj.resizeColumnsToContents()
        kern_table_obj.blockSignals(False)
        self.pairs_title.setText(card_title)

    def _glyph_ticked(self, table_item):
        if table_item.column() != 0 or table_item.row() >= len(self._glyph_rows):
            return
        gname = self._glyph_rows[table_item.row()]
        if table_item.checkState() == self.QtCore.Qt.Checked:
            self.rejected_glyphs.discard(gname)
        else:
            self.rejected_glyphs.add(gname)
        if self.rejected_glyphs != self.calc_rejected and not self.applied:
            self._status(t("stale_glyphs"))
        self._update_buttons()

    def _pair_ticked(self, table_item):
        if table_item.column() != 0 or table_item.row() >= len(self._pair_rows):
            return
        pair_key = self._pair_rows[table_item.row()]
        if table_item.checkState() == self.QtCore.Qt.Checked:
            self.rejected_pairs.discard(pair_key)
        else:
            self.rejected_pairs.add(pair_key)

    # ── writing, revert, saving ──

    def _apply(self):
        if self.busy or self.result is None or self.stale or self.applied:
            return
        if self.source.fingerprint(self.names) != self.fingerprint_:
            self.stale = True
            self._update_buttons()
            return self._status(t("font_changed"))
        self._begin(t("applying"), False)
        try:
            after_master = [self._after(w) for w in range(len(self.names))]
            written_counts, snapshot_obj = self.source.apply(
                self.result, self.calc_options, self._quiet, masters=self.names, only=self.only,
                rejected=set(self.rejected_pairs), old=self.old, writes=self.writes)
            self.snapshots.append((snapshot_obj, self.masters, self.names))
            self.applied = True
            self._quiet(t("applying"))
            errors_list = check(FontSource(self.source.font), self.result, self.masters, self.names, after_master)
            verification = t("check_ok") if not errors_list else t("check_bad") % (len(errors_list), "; ".join(errors_list[:3]))
            text_str = t("done_apply") % (written_counts["glyphs"], _n(written_counts["cells"]), _n(written_counts["pairs"]),
                                       verification)
            self._status(_e(text_str + " " + t("panels")))
            self.info["kern_feature"] = False
            # after a successful write — one quiet line about support, no windows
            self._show_summary(_e(t("applied_banner") % (
                written_counts["glyphs"], _n(written_counts["cells"]), _n(written_counts["pairs"]), verification))
                + "<br><small><a href='%s'>%s</a></small>" % (_e(support_url()), _e(t("support_after"))))
        except Exception as error_msg:
            self._error(error_msg)
        finally:
            self._end()

    def _revert(self):
        if self.busy or not self.snapshots:
            return
        QtGui = self.QtGui
        dialog_box = QtGui.QMessageBox(self.window)
        dialog_box.setWindowTitle(t("revert"))
        dialog_box.setText(t("revert_q"))
        yes_button = dialog_box.addButton(t("revert"), QtGui.QMessageBox.AcceptRole)
        no_button = dialog_box.addButton(t("cancel"), QtGui.QMessageBox.RejectRole)
        dialog_box.setDefaultButton(no_button)
        dialog_box.exec_()
        if dialog_box.clickedButton() != yes_button:
            return
        snapshot_obj, upto, names = self.snapshots.pop()
        self._begin(t("reverting"), False)
        try:
            self.source.restore(snapshot_obj, self._quiet)
            errors_list = check_restored(FontSource(self.source.font), snapshot_obj, upto, names)
            verification = t("check_ok") if not errors_list else t("check_bad") % (len(errors_list), "; ".join(errors_list[:3]))
            text_str = t("done_revert") % verification
            if snapshot_obj.lost_zero_pairs:
                text_str += t("lost_zero") % snapshot_obj.lost_zero_pairs
            self._status(_e(text_str + " " + t("panels")))
            # calculation result referred to the font before writing — it's valid again
            if self.result is not None and self.masters is upto:
                self.applied = False
                self.info["kern_feature"] = snapshot_obj.kern_feature is not None
                self._show_summary(_e(t("reverted_banner")))
        except Exception as error_msg:
            self._error(error_msg)
        finally:
            self._end()

    def _save(self):
        if self.busy or self.result is None:
            return
        try:
            folder_path = os.path.dirname(self.source.font.path or "") or os.path.expanduser("~/Desktop")
        except Exception:
            folder_path = os.path.expanduser("~/Desktop")
        folder_path = self.QtGui.QFileDialog.getExistingDirectory(self.window, t("save_title"), folder_path)
        if not folder_path:
            return
        try:
            file_list = export.save(folder_path, self.source.name or "font", self.summary_html, self.report,
                                self.result, self.names, self.writes[0] if self.writes else None)
            self._status(_e(t("saved") % (len(file_list), folder_path)))
        except Exception as error_msg:
            self._error(error_msg)


def main():
    from PythonQt import QtGui
    try:
        source = FontSource()
    except Exception:
        QtGui.QMessageBox.information(None, t("title"), t("no_font"))
        return
    # previous script window — close; keep the new one while open
    previous_window = getattr(sys, "_autokerner_window", None)
    if previous_window is not None:
        try:
            previous_window.window.close()
        except Exception:
            pass
    dialog = Window(source)
    sys._autokerner_window = dialog
    dialog.window.show()
    QtGui.QApplication.processEvents()
    dialog.restore_place()
    dialog.window.raise_()
