"""Compiled font file: old kerning and writing the result — without FontLab
(for the web version and checks).

Writing mirrors writing in FontLab (`fontlab_bridge`): the glyph outline shifts
as a whole, width is new, a composite's component shifts by the composite's shift
minus its base's shift. Anchors follow the outline: GPOS
(marks, ligatures, cursive) and GDEF ligature carets. Kerning is placed in
a separate lookup of the kern feature: “replace” — old kern lookups are removed from
the feature, “add” — the new lookup stands alongside them. Other tables and
lookups are not touched; tables that store compiled widths (hdmx, LTSH) or
a signature (DSIG) are removed — after edits they would lie.

Only static TrueType (glyf) and CFF fonts; variable fonts — via
FontLab.
"""

import copy
import io

from fontTools.misc.roundTools import otRound
from fontTools.pens.boundsPen import BoundsPen
from fontTools.pens.t2CharStringPen import T2CharStringPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont, TTLibError

from .outcome import MISSING


class UnsupportedFont(ValueError):
    """File the web version does not edit: variable, collection, not a font"""

    def __init__(self, reason):
        ValueError.__init__(self, reason)
        self.reason = reason


def open_font(data):
    """TTFont from TTF, OTF, WOFF or WOFF2 bytes"""
    try:
        font_obj = TTFont(io.BytesIO(data))
    except TTLibError as error_msg:
        if "collection" in str(error_msg).lower() or data[:4] == b"ttcf":
            raise UnsupportedFont("collection")
        raise UnsupportedFont("not_a_font")
    if "fvar" in font_obj or "CFF2" in font_obj:
        raise UnsupportedFont("variable")
    if "glyf" not in font_obj and "CFF " not in font_obj:
        raise UnsupportedFont("no_outlines")
    return font_obj


def save_font(font):
    """Font bytes in the same format it came in (TTF/OTF, WOFF, WOFF2)"""
    buffer = io.BytesIO()
    font.save(buffer)
    return buffer.getvalue()


# ── old kerning ──

def _pair_subtables(gpos, feature_tags=("kern",)):
    lookup_indices = set()
    for record_obj in gpos.FeatureList.FeatureRecord:
        if record_obj.FeatureTag in feature_tags:
            lookup_indices.update(record_obj.Feature.LookupListIndex)
    lookup_list = []
    for i in sorted(lookup_indices):
        lookup = gpos.LookupList.Lookup[i]
        subtables = []
        for st in lookup.SubTable:
            if lookup.LookupType == 9:
                st = st.ExtSubTable
            if getattr(st, "LookupType", 2) == 2 or lookup.LookupType == 2:
                subtables.append(st)
        lookup_list.append(subtables)
    return lookup_list


def _xadvance(record_obj):
    return (getattr(record_obj, "XAdvance", 0) or 0) if record_obj is not None else 0


def legacy_pairs(font):
    """Pairs from the old kern table (format 0): {(left, right): number}. It
    only works as long as GPOS has no kerning of its own"""
    pair_dict = {}
    if "kern" in font:
        for kern_table_obj in font["kern"].kernTables:
            if getattr(kern_table_obj, "format", 0) == 0:
                pair_dict.update(kern_table_obj.kernTable)
    return pair_dict


class FileKerning:
    """Kerning of a compiled file by OpenType rules: kern feature lookups
    add up, inside a lookup the first subtable covering a
    pair fires (format 1 — if a second glyph entry is found, format 2 — always
    when the first glyph is in coverage). Without GPOS — the old kern table. Same
    format as `fontlab_bridge.OldKerning`: `value`, `has`, `count`, `classes`"""

    def __init__(self, font):
        self.lookups = []
        self.count = 0
        class_set = set()
        if "GPOS" in font and font["GPOS"].table.FeatureList:
            for subtables in _pair_subtables(font["GPOS"].table):
                ready_subtables = []
                for st in subtables:
                    coverage_set = set(st.Coverage.glyphs)
                    if st.Format == 1:
                        pair_dict = {}
                        for first_glyph, pair_set in zip(st.Coverage.glyphs, st.PairSet):
                            for record_obj in pair_set.PairValueRecord:
                                pair_dict[(first_glyph, record_obj.SecondGlyph)] = _xadvance(record_obj.Value1)
                        self.count += len(pair_dict)
                        ready_subtables.append((1, coverage_set, pair_dict))
                    else:
                        class1_dict = st.ClassDef1.classDefs if st.ClassDef1 else {}
                        class2_dict = st.ClassDef2.classDefs if st.ClassDef2 else {}
                        value_rows = [[_xadvance(rec.Value1) for rec in record_obj.Class2Record]
                                    for record_obj in st.Class1Record]
                        self.count += sum(1 for row_items in value_rows for v in row_items if v)
                        class_set.update(("l", id(st), elem) for elem in set(class1_dict.values()))
                        class_set.update(("r", id(st), elem) for elem in set(class2_dict.values()))
                        ready_subtables.append((2, coverage_set, (class1_dict, class2_dict, value_rows)))
                self.lookups.append(ready_subtables)
        if not any(self.lookups) and "kern" in font:
            pair_dict = legacy_pairs(font)
            if pair_dict:
                self.lookups = [[(1, {lhs for lhs, _ in pair_dict}, pair_dict)]]
                self.count = len(pair_dict)
        self.classes = len(class_set)

    def _find(self, left, right):
        result_obj, has_any = 0, False
        for subtables in self.lookups:
            for kind_code, coverage_set, pair_data in subtables:
                if left not in coverage_set:
                    continue
                if kind_code == 1:
                    if (left, right) in pair_data:
                        result_obj += pair_data[(left, right)]
                        has_any = True
                        break
                    continue
                class1_dict, class2_dict, value_rows = pair_data
                v = value_rows[class1_dict.get(left, 0)][class2_dict.get(right, 0)]
                result_obj += v
                has_any = has_any or bool(v)
                break
        return result_obj, has_any

    def value(self, left, right):
        return self._find(left, right)[0]

    def has(self, left, right):
        """Does the pair have its own value (either as a glyph pair or via classes)"""
        return self._find(left, right)[1]


# ── writing: outline shifts ──

def _shifts(result, w):
    """Name → (outline shift, width) on master w; space by its width"""
    metric_edits = {}
    for gname, per_master_dict in result.spacing.items():
        placement_val = per_master_dict.get(w)
        if placement_val is not None:
            metric_edits[gname] = (int(round(placement_val[0])), int(round(placement_val[1])))
    return metric_edits


def _write_glyf(font, metric_edits):
    glyf, hmtx = font["glyf"], font["hmtx"]
    x_shifts = {gname: dx for gname, (dx, _) in metric_edits.items() if dx}
    touched_glyphs = set()
    for gname in font.getGlyphOrder():
        g = glyf[gname]
        if g.isComposite():
            own_shift = x_shifts.get(gname, 0)
            for elem in g.components:
                base_shift = x_shifts.get(elem.glyphName, 0)
                if not own_shift and not base_shift:
                    continue
                t = getattr(elem, "transform", [[1, 0], [0, 1]])
                # base already moved itself — subtract its shift (under component transform)
                elem.x = otRound(elem.x + own_shift - t[0][0] * base_shift)
                elem.y = otRound(elem.y - t[0][1] * base_shift)
                touched_glyphs.add(gname)
        elif gname in x_shifts and g.numberOfContours > 0:
            g.coordinates.translate((x_shifts[gname], 0))
            touched_glyphs.add(gname)
    for gname in font.getGlyphOrder():
        g = glyf[gname]
        if gname in touched_glyphs or gname in metric_edits:
            if g.numberOfContours != 0:
                g.recalcBounds(glyf)
            adv_width, lsb = hmtx[gname]
            if gname in metric_edits:
                adv_width = metric_edits[gname][1]
            # rasterizer places the outline by the hmtx sidebearing (phantom points), not
            # by coordinates: the sidebearing shifts by the same amount as the points
            hmtx[gname] = (adv_width, lsb + x_shifts.get(gname, 0) if g.numberOfContours != 0 else 0)
    # USE_MY_METRICS: composite takes the component's width — if they now
    # differ, the flag is removed, otherwise the rasterizer with hints would take the wrong one
    for gname in font.getGlyphOrder():
        g = glyf[gname]
        if not g.isComposite():
            continue
        for elem in g.components:
            if elem.flags & 0x0200 and hmtx[elem.glyphName][0] != hmtx[gname][0]:
                elem.flags &= ~0x0200


# Type 2 operators that clear the stack and may carry width as the first number
_HINTS = ("hstem", "hstemhm", "vstem", "vstemhm")
_STACK_CLEARING = _HINTS + ("hintmask", "cntrmask", "rmoveto", "hmoveto", "vmoveto", "endchar")


def _bias(n):
    return 107 if n < 1240 else (1131 if n < 33900 else 32768)


def _inline(program, local_subrs, shared, recursion_depth=0):
    """Glyph program with inlined subroutines (without “return”)"""
    if recursion_depth > 10:
        raise ValueError("subroutines too deep")
    res = []
    for token_item in program:
        if token_item in ("callsubr", "callgsubr"):
            seq_no = res.pop()
            pair_set = local_subrs if token_item == "callsubr" else shared
            sub = pair_set[seq_no + _bias(len(pair_set))]
            sub.decompile()
            body_commands = list(sub.program)
            if body_commands and body_commands[-1] == "return":
                body_commands = body_commands[:-1]
            res.extend(_inline(body_commands, local_subrs, shared, recursion_depth + 1))
        else:
            res.append(token_item)
    return res


def _shift_program(program, dx, adv_width, private):
    """Shift by dx and new width directly in the program: the first vertical
    stem and first pen move are absolute, the rest relative.
    Hints remain. None if the program is non-standard (seac etc.)"""
    res, stack = [], []
    width_cleared = False
    stem_shifted = pen_shifted = False
    i = 0
    while i < len(program):
        tok = program[i]
        if not isinstance(tok, str):
            stack.append(tok)
            i += 1
            continue
        op_code = tok
        if op_code in _STACK_CLEARING and not width_cleared:
            # width — extra first number at the first operator that clears the stack
            required_count = {"hmoveto": 1, "vmoveto": 1, "rmoveto": 2, "endchar": 0}.get(op_code)
            if required_count is None:
                excess_args = len(stack) % 2 == 1
            else:
                excess_args = len(stack) > required_count
            if excess_args:
                stack = stack[1:]
            width_cleared = True
        if op_code in ("vstem", "vstemhm") or (op_code in ("hintmask", "cntrmask") and stack and not stem_shifted):
            if stack and not stem_shifted:
                stack[0] = stack[0] + dx
                stem_shifted = True
        if op_code in ("rmoveto", "hmoveto", "vmoveto") and not pen_shifted:
            if op_code == "rmoveto":
                stack[0] = stack[0] + dx
            elif op_code == "hmoveto":
                stack[0] = stack[0] + dx
            else:
                stack = [dx, stack[0]]
                op_code = "rmoveto"
            pen_shifted = True
        if op_code == "endchar" and stack:
            return None
        res.extend(stack)
        res.append(op_code)
        stack = []
        if op_code in ("hintmask", "cntrmask"):
            i += 1
            res.append(program[i])
        i += 1
    if adv_width != private.defaultWidthX:
        res.insert(0, adv_width - private.nominalWidthX)
    return res


def _write_cff(font, metric_edits):
    cff = font["CFF "].cff
    td = cff.topDictIndex[0]
    pair_set = td.CharStrings
    shared = cff.GlobalSubrs
    hmtx = font["hmtx"]
    glyph_list = font.getGlyphSet()
    for gname, (dx, adv_width) in metric_edits.items():
        cs, _ = pair_set.getItemAndSelector(gname)
        private = cs.private
        local_subrs = getattr(private, "Subrs", None) or []
        cs.decompile()
        charstring_program = None
        try:
            charstring_program = _shift_program(_inline(list(cs.program), local_subrs, shared), dx, adv_width, private)
        except (ValueError, IndexError, KeyError):
            charstring_program = None
        if charstring_program is None:
            # redraw with pen: glyph hints are lost, outline and width are correct
            pen = T2CharStringPen(None, glyph_list)
            glyph_list[gname].draw(TransformPen(pen, (1, 0, 0, 1, dx, 0)))
            charstring_program = pen.getCharString(private=private, globalSubrs=shared).program
            if adv_width != private.defaultWidthX:
                charstring_program.insert(0, adv_width - private.nominalWidthX)
        cs.program = charstring_program
        cs.bytecode = None
    glyph_list = font.getGlyphSet()
    for gname, (dx, adv_width) in metric_edits.items():
        bounds_pen = BoundsPen(glyph_list)
        glyph_list[gname].draw(bounds_pen)
        hmtx[gname] = (adv_width, otRound(bounds_pen.bounds[0]) if bounds_pen.bounds else 0)


def _shift_anchors(font, x_shifts):
    """GPOS anchors and GDEF carets move with their glyph's outline"""
    seen_anchors = {}

    def shift_anchor(owner_glyph, anchor, dx):
        if anchor is None or not dx:
            return anchor
        previous_owner = seen_anchors.get(id(anchor))
        if previous_owner is not None:
            if previous_owner == owner_glyph:
                return anchor
            anchor = copy.deepcopy(anchor)
        anchor.XCoordinate = otRound(anchor.XCoordinate + dx)
        seen_anchors[id(anchor)] = owner_glyph
        return anchor

    if "GPOS" in font and font["GPOS"].table.LookupList:
        for lookup in font["GPOS"].table.LookupList.Lookup:
            for st in lookup.SubTable:
                lookup_type = lookup.LookupType
                if lookup_type == 9:
                    lookup_type, st = st.ExtensionLookupType, st.ExtSubTable
                if lookup_type == 3:
                    for gname, record_obj in zip(st.Coverage.glyphs, st.EntryExitRecord):
                        dx = x_shifts.get(gname, 0)
                        record_obj.EntryAnchor = shift_anchor(gname, record_obj.EntryAnchor, dx)
                        record_obj.ExitAnchor = shift_anchor(gname, record_obj.ExitAnchor, dx)
                elif lookup_type in (4, 5, 6):
                    marks = st.Mark1Coverage if lookup_type == 6 else st.MarkCoverage
                    mark_array = st.Mark1Array if lookup_type == 6 else st.MarkArray
                    for gname, record_obj in zip(marks.glyphs, mark_array.MarkRecord):
                        record_obj.MarkAnchor = shift_anchor(gname, record_obj.MarkAnchor, x_shifts.get(gname, 0))
                    if lookup_type == 4:
                        for gname, record_obj in zip(st.BaseCoverage.glyphs, st.BaseArray.BaseRecord):
                            dx = x_shifts.get(gname, 0)
                            record_obj.BaseAnchor = [shift_anchor(gname, anc, dx) for anc in record_obj.BaseAnchor]
                    elif lookup_type == 6:
                        for gname, record_obj in zip(st.Mark2Coverage.glyphs, st.Mark2Array.Mark2Record):
                            dx = x_shifts.get(gname, 0)
                            record_obj.Mark2Anchor = [shift_anchor(gname, anc, dx) for anc in record_obj.Mark2Anchor]
                    else:
                        for gname, lig_attach in zip(st.LigatureCoverage.glyphs, st.LigatureArray.LigatureAttach):
                            dx = x_shifts.get(gname, 0)
                            for elem in lig_attach.ComponentRecord:
                                elem.LigatureAnchor = [shift_anchor(gname, anc, dx) for anc in elem.LigatureAnchor]
    if "GDEF" in font:
        gdef = font["GDEF"].table
        caret_list = getattr(gdef, "LigCaretList", None)
        if caret_list is not None:
            for gname, lig_attach in zip(caret_list.Coverage.glyphs, caret_list.LigGlyph):
                dx = x_shifts.get(gname, 0)
                if not dx:
                    continue
                for elem in lig_attach.CaretValue:
                    if elem.Format in (1, 3):
                        elem.Coordinate = otRound(elem.Coordinate + dx)


# ── writing: kerning ──

def _kern_lookup(font, plan, w, pairs=None, rejected=()):
    """Kerning lookup for master w: glyph pairs in the first subtable (they
    override classes), then classes. `pairs` — {“left|right”: numbers} instead of
    plan (for “append”: glyph pairs only)"""
    from fontTools.otlLib import builder as otl
    reverse_map = font.getReverseGlyphMap()
    name_set = set(reverse_map)

    def kern_value(v):
        return otl.buildValue({"XAdvance": int(round(v))})

    own_pairs = plan.pairs if pairs is None else pairs
    glyph_pair_dict = {}
    for pair_key, values_per_master in own_pairs.items():
        if pair_key in rejected:
            continue
        lhs, rhs = pair_key.split("|")
        if lhs in name_set and rhs in name_set:
            glyph_pair_dict[(lhs, rhs)] = (kern_value(values_per_master[w]), None)
    subtables = []
    if glyph_pair_dict:
        subtables += otl.buildPairPosGlyphs(glyph_pair_dict, reverse_map)
    if pairs is None:
        order_fn = lambda glyph_list: tuple(sorted((rec for rec in glyph_list if rec in name_set), key=reverse_map.get))
        class_set = {}
        for pair_key, values_per_master in plan.cells.items():
            if not values_per_master[w]:
                continue
            left_cluster = order_fn(plan.left_members.get(pair_key >> 16, ()))
            right_ordered = order_fn(plan.right_members.get(pair_key & 0xFFFF, ()))
            if left_cluster and right_ordered:
                class_set[(left_cluster, right_ordered)] = (kern_value(values_per_master[w]), None)
        if class_set:
            subtables.append(otl.buildPairPosClassesSubtable(class_set, reverse_map))
    if not subtables:
        return None
    return otl.buildLookup(subtables)


def _new_gpos(font):
    from fontTools.ttLib import newTable
    from fontTools.ttLib.tables import otTables as ot
    gpos = ot.GPOS()
    gpos.Version = 0x00010000
    gpos.ScriptList = ot.ScriptList()
    gpos.ScriptList.ScriptRecord = []
    gpos.FeatureList = ot.FeatureList()
    gpos.FeatureList.FeatureRecord = []
    gpos.LookupList = ot.LookupList()
    gpos.LookupList.Lookup = []
    kern_table_obj = newTable("GPOS")
    kern_table_obj.table = gpos
    font["GPOS"] = kern_table_obj
    # same scripts as the substitutions; otherwise — default
    script_tags = []
    if "GSUB" in font and font["GSUB"].table.ScriptList:
        script_tags = [rec.ScriptTag for rec in font["GSUB"].table.ScriptList.ScriptRecord]
    for tag_name in script_tags or ["DFLT"]:
        record_obj = ot.ScriptRecord()
        record_obj.ScriptTag = tag_name
        record_obj.Script = ot.Script()
        record_obj.Script.DefaultLangSys = ot.LangSys()
        record_obj.Script.DefaultLangSys.ReqFeatureIndex = 0xFFFF
        record_obj.Script.DefaultLangSys.FeatureIndex = []
        record_obj.Script.LangSysRecord = []
        gpos.ScriptList.ScriptRecord.append(record_obj)
    return gpos


def _langsystems(gpos):
    for record_obj in gpos.ScriptList.ScriptRecord:
        if record_obj.Script.DefaultLangSys is not None:
            yield record_obj.Script.DefaultLangSys
        for langsys in record_obj.Script.LangSysRecord:
            yield langsys.LangSys


def _has_gpos_kern(font):
    """Does GPOS have its own kerning (pair subtables in the kern feature)"""
    return "GPOS" in font and bool(font["GPOS"].table.FeatureList) and any(_pair_subtables(font["GPOS"].table))


def _legacy_lookup(font):
    """Old kern table — as a GPOS lookup: when “add to it” the font's own kerning
    without GPOS should not be lost when kerning moves to GPOS"""
    from fontTools.otlLib import builder as otl
    reverse_map = font.getReverseGlyphMap()
    pair_dict = {(lhs, rhs): (otl.buildValue({"XAdvance": int(v)}), None)
            for (lhs, rhs), v in legacy_pairs(font).items() if v and lhs in reverse_map and rhs in reverse_map}
    if not pair_dict:
        return None
    return otl.buildLookup(otl.buildPairPosGlyphs(pair_dict, reverse_map))


def _put_kern(font, lookup, replace):
    """Lookup — into the kern feature of all scripts. `replace` — previous kern
    lookups are removed from the feature (remain in the list as orphans). Old kern
    table is removed; when “add to it” its pairs are moved to GPOS if it was
    working (GPOS had no kerning of its own)"""
    from fontTools.ttLib.tables import otTables as ot
    lookup_list = [lookup]
    if "kern" in font:
        if not replace and not _has_gpos_kern(font):
            legacy_lookup_obj = _legacy_lookup(font)
            if legacy_lookup_obj is not None:
                lookup_list = [legacy_lookup_obj, lookup]
        del font["kern"]
    gpos = font["GPOS"].table if "GPOS" in font else _new_gpos(font)
    if gpos.LookupList is None:
        gpos.LookupList = ot.LookupList()
        gpos.LookupList.Lookup = []
    lookup_indices_list = list(range(len(gpos.LookupList.Lookup), len(gpos.LookupList.Lookup) + len(lookup_list)))
    gpos.LookupList.Lookup.extend(lookup_list)
    gpos.LookupList.LookupCount = len(gpos.LookupList.Lookup)
    kern_records = [rec for rec in gpos.FeatureList.FeatureRecord if rec.FeatureTag == "kern"]
    for record_obj in kern_records:
        record_obj.Feature.LookupListIndex = lookup_indices_list if replace else record_obj.Feature.LookupListIndex + lookup_indices_list
        record_obj.Feature.LookupCount = len(record_obj.Feature.LookupListIndex)
    if kern_records:
        return
    # no kern feature — create and enable for all languages, keeping the
    # feature list alphabetical
    record_obj = ot.FeatureRecord()
    record_obj.FeatureTag = "kern"
    record_obj.Feature = ot.Feature()
    record_obj.Feature.FeatureParams = None
    record_obj.Feature.LookupListIndex = lookup_indices_list
    record_obj.Feature.LookupCount = len(lookup_indices_list)
    old_records = gpos.FeatureList.FeatureRecord
    new_records = sorted(old_records + [record_obj], key=lambda rec: rec.FeatureTag)
    new_indices = {id(rec): i for i, rec in enumerate(new_records)}
    index_mapping = {i: new_indices[id(rec)] for i, rec in enumerate(old_records)}
    for langsys in _langsystems(gpos):
        langsys.FeatureIndex = sorted([index_mapping[i] for i in langsys.FeatureIndex] + [new_indices[id(record_obj)]])
        langsys.FeatureCount = len(langsys.FeatureIndex)
        if langsys.ReqFeatureIndex != 0xFFFF:
            langsys.ReqFeatureIndex = index_mapping.get(langsys.ReqFeatureIndex, langsys.ReqFeatureIndex)
    gpos.FeatureList.FeatureRecord = new_records
    gpos.FeatureList.FeatureCount = len(new_records)


def apply(font, result, w=0, mode=None, pairs=None, rejected=()):
    """Calculation result — into the font (in place). `mode` — how kerning is written
    (`outcome.WHOLE` or `outcome.MISSING`), `pairs` — glyph pairs for
    `MISSING` (`outcome.pair_writes`); `rejected` — “l|r” pairs removed by
    the user. Returns — how many glyphs with new sidebearings"""
    metric_edits = _shifts(result, w)
    if result.space and w in result.space:
        cmap = font.getBestCmap() or {}
        gname = cmap.get(0x20)
        if gname is not None:
            dx = metric_edits.get(gname, (0, 0))[0]
            metric_edits[gname] = (dx, int(round(result.space[w])))
    if metric_edits:
        if "glyf" in font:
            _write_glyf(font, metric_edits)
        else:
            _write_cff(font, metric_edits)
        _shift_anchors(font, {gname: dx for gname, (dx, _) in metric_edits.items() if dx})
        for tag_name in ("hdmx", "LTSH", "DSIG"):
            if tag_name in font:
                del font[tag_name]
        if "OS/2" in font:
            font["OS/2"].recalcAvgCharWidth(font)
    if result.kern is not None:
        lookup = _kern_lookup(font, result.kern, w, pairs if mode == MISSING else None, rejected)
        if lookup is not None:
            _put_kern(font, lookup, replace=mode != MISSING)
        elif mode != MISSING:
            _put_kern_empty(font)
    return len(metric_edits)


def _put_kern_empty(font):
    """Replace kerning with empty: remove previous kern lookups from the feature"""
    if "kern" in font:
        del font["kern"]
    if "GPOS" not in font or not font["GPOS"].table.FeatureList:
        return
    for record_obj in font["GPOS"].table.FeatureList.FeatureRecord:
        if record_obj.FeatureTag == "kern":
            record_obj.Feature.LookupListIndex = []
            record_obj.Feature.LookupCount = 0


# ── checking what was written ──

def check(source, result, data, kern_after, w=0, names=None):
    """Written file against the calculation: widths, outline shifts and kerning
    of each pair in `names` (by default — glyphs with a code). Returns — list
    of discrepancies [(kind, what, is, should_be)]"""
    from . import otf
    from .geometry import contours_rect
    font_obj = TTFont(io.BytesIO(data))
    after_master = otf.master_from_font(font_obj)
    kern_options = FileKerning(font_obj)
    errors_list = []
    for g in source.glyphs:
        i = after_master.by_name(g.name)
        if i is None:
            errors_list.append(("glyph", g.name, None, None))
            continue
        h = after_master.glyphs[i]
        dx, adv_width = result.spacing.get(g.name, {}).get(w, (0, g.advance))
        if 0x20 in g.codes and w in result.space:
            adv_width = result.space[w]
        if h.advance != int(round(adv_width)):
            errors_list.append(("width", g.name, h.advance, adv_width))
        r0, r1 = contours_rect(g.contours), contours_rect(h.contours)
        if r0 and r1 and abs(r1[0] - (r0[0] + dx)) > 0.51:
            errors_list.append(("shift", g.name, round(r1[0] - r0[0], 2), dx))
    if result.kern is not None:
        name_set = names if names is not None else [g.name for g in source.glyphs if g.codes]
        for lhs in name_set:
            for rhs in name_set:
                expected_val, has_any = kern_after(lhs, rhs), kern_options.value(lhs, rhs)
                if expected_val != has_any:
                    errors_list.append(("kern", lhs + " " + rhs, has_any, expected_val))
    return errors_list
