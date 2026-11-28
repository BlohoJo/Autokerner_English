"""Web version: calculation for a browser page (Pyodide).

The font comes in as bytes and goes nowhere; the result is a new font file,
a summary, edits, and report files. The rule and numbers are the same as in the FontLab window:
`auto.run` per master, writing is `fontfile`. Responses are JSON strings
so the page can read them without Pyodide wrappers.
"""

import json

from . import __version__, auto, export, fontfile, otf, outcome, report
from .options import Options

_state = {}

# How many glyphs with a codepoint to check pairwise after writing: beyond that — only
# Latin, Cyrillic and punctuation (for two thousand glyphs the check
# would take a minute)
CHECK_LIMIT = 700


def _dumps(x):
    return json.dumps(x, ensure_ascii=False)


def _name_record(font_obj, *ids):
    if "name" not in font_obj:
        return ""
    for i in ids:
        record_obj = font_obj["name"].getDebugName(i)
        if record_obj:
            return record_obj
    return ""


def open_font(data, file_name=""):
    """Read the font. Response — information about it or {“error”: reason}"""
    _state.clear()
    data = data.to_bytes() if hasattr(data, "to_bytes") else bytes(data)
    try:
        font_obj = fontfile.open_font(data)
    except fontfile.UnsupportedFont as unsupported_error:
        return _dumps({"error": unsupported_error.reason})
    cur_master = otf.master_from_font(font_obj, file_name)
    # writing shifts CFF outlines precisely, without rounding points (unlike
    # source code) — and you must measure what will end up in the file, as FontLab measures it
    cur_master.round_shifted = False
    previous_owner = fontfile.FileKerning(font_obj)
    _state.update(data=data, file_name=file_name, master=cur_master, old=previous_owner,
                  flavor=font_obj.flavor, cff="CFF " in font_obj)
    return _dumps({
        "family": _name_record(font_obj, 16, 1),
        "style": _name_record(font_obj, 17, 2),
        "glyphs": len(cur_master.glyphs),
        "coded": sum(1 for g in cur_master.glyphs if g.codes),
        "upm": cur_master.upm,
        "outlines": "CFF" if "CFF " in font_obj else "TrueType",
        "flavor": font_obj.flavor or "",
        "kern_pairs": previous_owner.count,
        "kern_classes": previous_owner.classes,
        "version": __version__,
    })


def _check_names(cur_master):
    codepoints = [(min(g.codes), g.name) for g in cur_master.glyphs if g.codes]
    if len(codepoints) > CHECK_LIMIT:
        codepoints = [elem for elem in codepoints if elem[0] < 0x0530 or 0x2000 <= elem[0] < 0x2070]
    return [gname for _, gname in sorted(codepoints)[:CHECK_LIMIT]]


def calculate(options_json, progress=None):
    """Calculate, write a new file, check. The result is a summary"""
    cur_master, previous_owner = _state["master"], _state["old"]
    o = Options.from_dict(json.loads(options_json))
    # the file has no selection, metrics formulas, or FontLab color marks
    o.glyphs, o.keep_marked, o.keep_metric_keys, o.masters = "all", False, False, None
    say = progress or (lambda text_str: None)
    result_obj = auto.run([cur_master], options=o, progress=say)
    kind_code = outcome.write_mode(o, [previous_owner]) if result_obj.kern is not None else None
    pair_dict, truncated_count = None, 0
    if kind_code == outcome.MISSING:
        name_set = [g.name for g in cur_master.glyphs]
        with_code = {g.name: bool(g.codes) for g in cur_master.glyphs}
        say("kerning: choosing pairs")
        pair_dict, truncated_count = outcome.pair_writes(result_obj.kern, name_set, with_code, [previous_owner], kind_code, o.kern_limit or None)
    say("writing")
    font_obj = fontfile.open_font(_state["data"])
    fontfile.apply(font_obj, result_obj, 0, kind_code, pair_dict)
    new_font_bytes = fontfile.save_font(font_obj)
    if result_obj.kern is not None:
        after_master = outcome.kern_after(result_obj.kern, previous_owner, 0, kind_code, writes=pair_dict)
    else:
        after_master = previous_owner.value
    say("checking")
    errors_list = fontfile.check(cur_master, result_obj, new_font_bytes, after_master, names=_check_names(cur_master))
    report_obj = report.build([cur_master], result_obj, [previous_owner], top=25, after=lambda w: after_master)
    _state.update(result=result_obj, new=new_font_bytes, after=after_master, mode=kind_code, pairs=pair_dict, report=report_obj)

    k = result_obj.kern
    kern_options = None
    if k is not None:
        written_counts = len(pair_dict) if pair_dict is not None else sum(1 for v in k.cells.values() if v[0]) + len(k.pairs)
        kern_options = {
            "before": previous_owner.count, "before_classes": previous_owner.classes,
            "mode": "add" if kind_code == outcome.MISSING else "replace",
            "left": len(k.left_members), "right": len(k.right_members),
            "cells": sum(1 for v in k.cells.values() if v[0]), "pairs": len(k.pairs),
            "written": written_counts, "truncated": bool(k.truncated or truncated_count),
            "size": outcome.size_estimate(k, kind_code, pair_dict),
        }
    m = cur_master
    changed_chars = sorted({chr(elem) for gname in result_obj.spacing for elem in m.glyphs[m.by_name(gname)].codes
                       if m.by_name(gname) is not None and elem >= 0x20})
    return _dumps({
        "spacing": {"changed": len(result_obj.spacing), "of": len(m.glyphs)} if o.spacing else None,
        "space": [report_obj.space[0][1], report_obj.space[0][2]] if report_obj.space else None,
        "space_on": bool(o.space),
        "kerning": kern_options,
        "control": [[text_str, row_items[0][0], row_items[0][1]] for text_str, row_items in report_obj.control],
        "collisions": [[lhs, rec, rhs, grp] for lhs, rec, rhs, grp in result_obj.collisions[:8]],
        "check": len(errors_list),
        "check_first": [[check_kind, check_what, has_any, expected_val] for check_kind, check_what, has_any, expected_val in errors_list[:3]],
        "changed_chars": "".join(changed_chars),
        "new_size": len(new_font_bytes),
        "file_name": out_name(),
    })


def out_name():
    gname = _state.get("file_name") or "font.ttf"
    base_item, point, extension = gname.rpartition(".")
    if not point:
        base_item, extension = gname, ("otf" if _state.get("cff") else "ttf")
    return "%s-autokerner.%s" % (base_item, extension)


def new_font():
    """New file bytes"""
    return _state["new"]


def _glyph_of(query_string):
    m = _state["master"]
    if m.by_name(query_string) is not None:
        return query_string
    if len(query_string) == 1 and m.glyph(ord(query_string)) is not None:
        return m.name(m.glyph(ord(query_string)))
    return None


def _char_of(gname):
    m = _state["master"]
    i = m.by_name(gname)
    if i is None or not m.glyphs[i].codes:
        return ""
    elem = m.glyphs[i].codes[0]
    return chr(elem) if elem >= 0x20 else ""


def edits(query=""):
    """Edits: glyph sidebearings and kerning pairs — largest or for one glyph"""
    m, report_obj = _state["master"], _state["report"]
    gl = _glyph_of(query.strip()) if query.strip() else None
    side_values = [rhs for rhs in report_obj.spacing if gl is None or rhs.name == gl][:400]
    name_set = [g.name for g in m.glyphs if g.codes]
    pair_dict = []
    if _state["result"].kern is not None:
        pair_dict = outcome.changed_pairs(name_set, _state["old"].value, _state["after"], top=300, glyph=gl)
    return _dumps({
        "glyph": gl,
        "not_found": bool(query.strip()) and gl is None,
        "spacing_total": len(report_obj.spacing),
        "spacing": [[_char_of(rhs.name), rhs.name, rhs.lsb, rhs.new_lsb, rhs.rsb, rhs.new_rsb, rhs.advance, rhs.new_advance]
                    for rhs in side_values],
        "pairs": [[_char_of(lhs) + _char_of(rhs), lhs, rhs, prev_val, next_val] for lhs, rhs, prev_val, next_val in pair_dict],
    })


def report_files():
    """Report files: kerning in feature syntax and sidebearing edits as a table"""
    result_obj, report_obj = _state["result"], _state["report"]
    base_item = out_name().rpartition(".")[0]
    file_list = {}
    if result_obj.kern is not None:
        file_list[base_item + "-kern.fea"] = export.kerning_fea(result_obj.kern, 0, _state["file_name"], _state["pairs"])
    if report_obj.spacing:
        file_list[base_item + "-spacing.csv"] = export.spacing_csv(report_obj)
    return _dumps(file_list)
