"""Bridge to FontLab 8: masters of the open font — into the calculation, result — back.

Reading: glyphs in font order, codes, on each master — width, outline
and components. Writing: outline shift and width per master, space, kerning
(previous is removed entirely, classes and pairs from the calculation are written). After writing —
check by reading back.

Only this module knows the FontLab API (`fontlab`, `fontgate`, PythonQt);
the calculation knows nothing about FontLab. What was found by measuring in FontLab 8.4.3:

- `flLayer.getContours()` returns shape contours without their transforms: in
  a composite the accent comes at the base glyph's position, and the shift of the overall
  shape lives in `flShape.transform`, not in the points. The visible outline —
  layer shapes, each under its own transform; a component
  (`shapeData.componentGlyph`) — the visible outline of the base glyph of the same
  master under the component's transform;
- `flLayer.applyTransform` moves the entire layer: points (or the transform
  of the overall shape), components and anchors;
- a kerning class with a side is created only by
  `fgKerning.addGroup(name, glyphs, kernMode='KernLeft'|'KernRight')`, and
  each master has its own classes — create in each master's kerning;
  assigning groups (as in TypeRig) doesn't work in 8.4.3, and writing
  `fgGlyph.kerningLeft` and replacing `fgKerning.groups` entirely crash FontLab;
- glyph pairs with zero are kept only by `setPlainPairs` (`set` with zero doesn't
  create a pair), class pairs — `set(((name, True), (name, True)), value)`;
- `fgKerning.clear()` removes the master's pairs and kerning classes (not
  called here: we remove one by one so as not to touch other classes);
- `fgFont.kerning` and printing `fgLayer` hang FontLab (infinite recursion
  inside it) — don't touch;
- export takes kerning from the kern feature in the feature text if it exists (FontLab
  puts the previous kerning there when opening OTF/TTF) — writing removes it;
- Kerning, Classes and Features panels don't refresh themselves — after writing
  they must be closed and reopened (Window → Panels).
"""

from .geometry import split_contours
from .kerning import class_names, with_overrides
from .model import Glyph, Master
from .options import Options


def _api():
    import fontlab
    import fontgate
    return fontlab, fontgate


def _qt():
    from PythonQt import QtGui
    return QtGui


def _xy(p):
    if hasattr(p, "x") and callable(p.x):
        return (float(p.x()), float(p.y()))
    return (float(p[0]), float(p[1]))


class _Pen:
    """Pen collecting calls in fontTools format"""

    def __init__(self):
        self.commands = []

    def moveTo(self, p):
        self.commands.append(("moveTo", _xy(p)))

    def lineTo(self, p):
        self.commands.append(("lineTo", _xy(p)))

    def curveTo(self, *pts):
        pts = [_xy(p) for p in pts]
        for i in range(0, len(pts) - 2, 3):
            self.commands.append(("curveTo", pts[i], pts[i + 1], pts[i + 2]))

    def qCurveTo(self, *pts):
        off_curve = [_xy(p) for p in pts[:-1]]
        curve_end = pts[-1]
        self.commands.append(("qCurveTo", off_curve, _xy(curve_end) if curve_end is not None else None))

    def closePath(self):
        self.commands.append(("closePath",))

    def endPath(self):
        self.commands.append(("endPath",))

    def addComponent(self, name, transform):
        pass


def _matrix(t):
    return (t.m11(), t.m12(), t.m21(), t.m22(), t.dx(), t.dy())


def _transform(commands, m):
    """Pen calls under a transform (m11, m12, m21, m22, dx, dy)"""
    if m == (1.0, 0.0, 0.0, 1.0, 0.0, 0.0):
        return list(commands)
    a, b, c, d, e, f = m

    def tok(p):
        return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)

    res = []
    for elem in commands:
        kind_code = elem[0]
        if kind_code in ("moveTo", "lineTo"):
            res.append((kind_code, tok(elem[1])))
        elif kind_code == "curveTo":
            res.append((kind_code, tok(elem[1]), tok(elem[2]), tok(elem[3])))
        elif kind_code == "qCurveTo":
            res.append((kind_code, [tok(p) for p in elem[1]], tok(elem[2]) if elem[2] is not None else None))
        else:
            res.append(elem)
    return res


def current_font():
    """fgFont of the font the user is working in, and where it came from.

    `fl.CurrentFont()` can lag behind the window: in FontLab 8.4.3 it returned a
    font with no name and one glyph while the open font had 233 (seen 2026-12-03);
    opening and closing Font Info made it catch up. The workspace knows its active
    package directly (`flWorkspace.instance().currentPackage`, its `fgPackage` is
    the fgFont), so that is asked first and `CurrentFont()` is the fallback.

    Returns (font, origin): origin is "workspace" or "CurrentFont"; font is None if
    nothing is open."""
    fl, _ = _api()
    try:
        package = fl.flWorkspace.instance().currentPackage
        font = package.fgPackage if package is not None else None
    except Exception:
        font = None
    if font is not None:
        return font, "workspace"
    return fl.CurrentFont(), "CurrentFont"


class FontSource:
    """Font open in FontLab: masters for calculation, “before” and writing"""

    def __init__(self, font=None):
        fl, _ = _api()
        self.origin = "given"
        self.font = font
        if self.font is None:
            self.font, self.origin = current_font()
        if self.font is None:
            raise RuntimeError("No font is open")
        self.package = fl.flPackage(self.font)
        self.master_names = list(self.package.masters)
        self.upm = int(round(self.package.upm))
        self._glyphs = {}

    @property
    def name(self):
        try:
            return self.font.info.familyName or ""
        except Exception:
            return ""

    # ── layers ──

    def _flglyph(self, gname):
        """flGlyph of the glyph; glyph is not in the font (component references a
        deleted glyph) — None"""
        fl, _ = _api()
        if gname not in self._glyphs:
            g = self.font[gname]
            self._glyphs[gname] = fl.flGlyph(g, self.font) if g is not None else None
        return self._glyphs[gname]

    def layer(self, gname, master):
        flg = self._flglyph(gname)
        if flg is None:
            return None
        layer_obj = flg.getLayerByName(master)
        if layer_obj is None:
            for lhs in flg.layers:
                if lhs.name == master:
                    return lhs
        return layer_obj

    def _drawn(self, gname, master, cache_dict, recursion_depth=0):
        """Visible outline of the glyph on the master: (pen calls, components)"""
        pair_key = (gname, master)
        if pair_key in cache_dict:
            return cache_dict[pair_key]
        if recursion_depth > 16:
            raise RuntimeError("components of “%s” refer to each other in a loop" % gname)
        layer_obj = self.layer(gname, master)
        pen_commands, component_list = [], []
        if layer_obj is not None:
            for shape_obj in layer_obj.shapes:
                base_shift = shape_obj.shapeData.componentGlyph if shape_obj.isComponent else ""
                if base_shift:
                    component_list.append(base_shift)
                    own_pairs = self._drawn(base_shift, master, cache_dict, recursion_depth + 1)[0]
                else:
                    pen = _Pen()
                    # FontLab returns None instead of a contour for shapes with no outline
                    # (message on TypeDrawers 23.10.2026): we skip them
                    for contour_obj in shape_obj.getContours() or ():
                        if contour_obj is not None:
                            contour_obj.draw(pen)
                    own_pairs = pen.commands
                pen_commands += _transform(own_pairs, _matrix(shape_obj.transform))
        cache_dict[pair_key] = (pen_commands, component_list)
        return cache_dict[pair_key]

    def master_heights(self, master):
        """X-height and cap height of the master"""
        return self._master_values(master)[:2]

    def master_italic_angle(self, master):
        """Italic slant angle of the master, as in post.italicAngle (−12 for
        italic slanting right); 0 — upright"""
        return self._master_values(master)[2]

    def _master_values(self, master):
        p = self.package
        previous_owner = p.master
        try:
            if previous_owner != master:
                p.setMaster(master)
            return (p.xHeight_value or None, p.capsHeight_value or None,
                    float(getattr(p, "italicAngle_value", 0.0) or 0.0))
        finally:
            if p.master != previous_owner:
                p.setMaster(previous_owner)

    # ── which glyphs to touch ──

    def selected_names(self):
        """Glyphs selected in the font window; None — can't tell. The new FontLab 8
        API doesn't return the selection, the old `FL` module does (TypeRig
        does the same); its glyph indices are the same as fgFont's —
        if it's the same font, which is checked by count and glyph names"""
        try:
            import FL as legacy
            font_obj = legacy.fl.font
            glyph_list = list(self.font.glyphs)
            if font_obj is None or len(font_obj) != len(glyph_list):
                return None
            selected_list = []
            for i, g in enumerate(glyph_list):
                if legacy.fl.Selected(i):
                    if font_obj[i].name != g.name:
                        return None
                    selected_list.append(g.name)
            return selected_list
        except Exception:
            return None

    def marked_names(self):
        """Glyphs with a color mark (`flGlyph.mark` not zero). In FontLab 8.4.3
        the mark is the flag hue plus one (Glyph → Flag: Red 1, Green 121,
        Cyan 181, Blue 241, Magenta 301; no flag 0, measured 25.10.2026)"""
        return [g.name for g in self.font.glyphs if self._flglyph(g.name).mark]

    def metric_key_names(self, masters=None):
        """Glyphs with a FontLab metrics formula (“=H”, “=n+10”) on at least one
        master: their sidebearings are driven by the formula, a change would override it"""
        res = []
        for g in self.font.glyphs:
            for m in masters or self.master_names:
                layer_obj = self.layer(g.name, m)
                if layer_obj is not None and (layer_obj.metricsLeft or layer_obj.metricsRight or layer_obj.metricsWidth):
                    res.append(g.name)
                    break
        return res

    def protected(self, options, masters=None, selected=None):
        """Glyphs that sidebearing changes don't touch: name → reason
        ('selection' | 'mark' | 'formula'). `selected` — selected glyphs
        (needed if “only selected” is chosen)"""
        res = {}
        if options.keep_metric_keys:
            for gname in self.metric_key_names(masters):
                res[gname] = "formula"
        if options.keep_marked:
            for gname in self.marked_names():
                res[gname] = "mark"
        if selected is not None:
            selected_list = set(selected)
            for g in self.font.glyphs:
                if g.name not in selected_list:
                    res.setdefault(g.name, "selection")
        return res

    # ── reading ──

    def read(self, progress=None, round_shifted=False, masters=None):
        """Masters for calculation (`model.Master`), in the font's master order.

        `round_shifted` — measure changed glyphs with points on integers, as the
        source program writes them to the OTF file. In FontLab a shift by an integer doesn't
        round the points, and the default measure sees what will end up in the font; for
        quadratic contours FontLab also returns midpoints explicitly
        (131.5), and rounding them would mean changing the outline.

        `masters` — names of masters for calculation (by default all)"""
        say = progress or (lambda text_str: None)
        glyph_list = list(self.font.glyphs)
        master_name_list = list(masters or self.master_names)
        master_list = []
        for master_number, m in enumerate(master_name_list):
            cache_dict = {}
            pair_set = []
            for seq_no, g in enumerate(glyph_list):
                if seq_no % 100 == 0:
                    say("reading master %d of %d: glyph %d of %d" % (
                        master_number + 1, len(master_name_list), seq_no, len(glyph_list)))
                codepoints = [int(elem) for elem in g.unicodes]
                layer_obj = self.layer(g.name, m)
                if layer_obj is None:
                    pair_set.append(Glyph(g.name, codepoints, 0, []))
                    continue
                pen_commands, component_list = self._drawn(g.name, m, cache_dict)
                pair_set.append(Glyph(g.name, codepoints, int(round(layer_obj.advanceWidth)),
                                   split_contours(pen_commands), component_list))
            xh, small_caps, slant_angle = self._master_values(m)
            master_list.append(Master(self.upm, pair_set, xh, small_caps, label=m,
                                  weight=float(master_number), round_shifted=round_shifted,
                                  italic_angle=slant_angle))
        return master_list

    def fingerprint(self, masters=None):
        """Snapshot of the font to check “was it changed after the calculation”: glyph
        names, widths on masters, kerning pairs and classes and glyphs with a color
        mark (marked after calculation — protection not yet accounted for)"""
        master_list = list(masters or self.master_names)
        name_set, advance_widths = [], []
        for g in self.font.glyphs:
            name_set.append(g.name)
            for m in master_list:
                layer_obj = self.layer(g.name, m)
                advance_widths.append(layer_obj.advanceWidth if layer_obj is not None else None)
        kern_options = []
        for m in master_list:
            pair_dict, class_set = self.kerning_now(m)
            # Snapshot of values, not just the count of entries: manual change of a pair
            # or class membership should forbid applying the old calculation.
            # API output order and class member order don't affect values.
            composition = tuple(sorted((gname, tuple(sorted(glyph_list)), class_side)
                                  for gname, (glyph_list, class_side) in class_set.items()))
            kern_options.append((m, tuple(sorted(pair_dict)), composition))
        return (tuple(name_set), tuple(advance_widths), tuple(kern_options), tuple(sorted(self.marked_names())))

    def kerning_now(self, master):
        """Master's kerning as is: (pairs, classes).
        Pairs — [(left, left_class?, right, right_class?, value)],
        classes — name → (glyphs, side: 'KernLeft' | 'KernRight' | 'KernBothSide')"""
        kern = self.package.kerning(master)
        pair_dict = []
        for kern_pair, kern_value in kern.items():
            lhs, rhs = kern_pair.left, kern_pair.right
            pair_dict.append((lhs.id, lhs.mode == "groupMode", rhs.id, rhs.mode == "groupMode", float(kern_value)))
        class_set = {}
        for gname, (glyph_list, class_side) in kern.groups.asDict().items():
            class_set[gname] = (list(glyph_list), class_side)
        return pair_dict, class_set

    # ── writing ──

    def apply(self, result, options=None, progress=None, masters=None, only=None,
              rejected=(), old=None, writes=None):
        """Write the result into the font.

        `masters` — master names in calculation order (by default all);
        `only` — selected glyphs: kerning is then written as glyph pairs with
        them, the rest is left alone; `rejected` — “l|r” pairs removed in the window
        stay as they were; `old` — previous kerning of masters (`OldKerning`,
        by default read); `writes` — already chosen glyph pairs
        (`outcome.pair_writes`), if kerning is written as pairs.

        Returns — (what was written as numbers, snapshot for Revert)"""
        from .outcome import WHOLE, pair_writes, write_mode
        QtGui = _qt()
        o = options or Options()
        say = progress or (lambda text_str: None)
        masters = list(masters or self.master_names)
        snapshot_obj = Snapshot(masters)
        written_counts = {"glyphs": 0, "space": 0, "pairs": 0, "cells": 0, "classes": 0,
                    "kern_feature": False, "truncated": 0, "mode": None}
        for w, m in enumerate(masters):
            say("spacing: master %d of %d" % (w + 1, len(masters)))
            written_counts["glyphs"] += self._apply_spacing(result, w, m, QtGui, snapshot_obj)
            if w in result.space:
                for g in self.font.glyphs:
                    if 0x20 in list(g.unicodes):
                        layer_obj = self.layer(g.name, m)
                        if layer_obj is not None:
                            snapshot_obj.layers.setdefault((g.name, m), (layer_obj.advanceWidth, 0))
                            layer_obj.advanceWidth = result.space[w]
                            written_counts["space"] += 1
                        break
        if result.kern is not None:
            say("kerning: saving the current kerning")
            for m in masters:
                snapshot_obj.kerning[m] = self.kerning_now(m)
            if self.has_kern_feature():
                _, fg = _api()
                snapshot_obj.kern_feature = fg.fgOTLayout(self.font).get_feature("kern")
            if old is None:
                old = [OldKerning(*snapshot_obj.kerning[m]) for m in masters]
            kind_code = write_mode(o, old, only)
            written_counts["mode"] = kind_code
            written_counts["kern_feature"] = self.drop_kern_feature()
            if kind_code == WHOLE:
                cur_plan = result.kern
                if rejected:
                    cur_plan = with_overrides(cur_plan, {elem: [old[w].value(*elem.split("|"))
                                                     for w in range(len(masters))]
                                                 for elem in rejected})
                self._write_whole(cur_plan, masters, written_counts, say)
            else:
                if writes is None:
                    glyph_list = list(self.font.glyphs)
                    say("kerning: choosing pairs")
                    pair_dict, truncated_count = pair_writes(result.kern, [g.name for g in glyph_list],
                                                {g.name: bool(list(g.unicodes)) for g in glyph_list},
                                                old, kind_code, o.kern_limit or None, only, rejected)
                else:
                    pair_dict, truncated_count = writes
                    pair_dict = {elem: qty for elem, qty in pair_dict.items() if elem not in rejected}
                written_counts["truncated"] = truncated_count
                for w, m in enumerate(masters):
                    say("kerning: master %d of %d" % (w + 1, len(masters)))
                    row_items = [((elem.split("|")[0], elem.split("|")[1]), float(values_per_master[w]))
                           for elem, values_per_master in sorted(pair_dict.items())]
                    if row_items:
                        self.package.kerning(m).setPlainPairs(row_items)
                    written_counts["pairs"] += len(row_items)
        self._refresh()
        return written_counts, snapshot_obj

    def _write_whole(self, cur_plan, masters, written_counts, say):
        """Existing kerning of the masters is removed, the plan's classes and pairs are written"""
        say("kerning: removing the old kerning")
        self.clear_kerning(masters)
        taken_names = set()
        try:
            taken_names = {grp[1] for grp in self.package.getAllGroups()}
        except Exception:
            pass
        left_names, right_names = class_names(cur_plan, taken_names)
        written_counts["classes"] = len(left_names) + len(right_names)
        for w, m in enumerate(masters):
            say("kerning: master %d of %d" % (w + 1, len(masters)))
            kern = self.package.kerning(m)
            # classes — each master has its own (measurement on a variable font: classes created
            # in the first master are not seen by the others, and their class pairs were lost)
            has_any = set(kern.groups.keys())
            for seq_no, glyph_list in sorted(cur_plan.left_members.items()):
                if left_names[seq_no] not in has_any:
                    kern.addGroup(left_names[seq_no], list(glyph_list), kernMode="KernLeft")
            for seq_no, glyph_list in sorted(cur_plan.right_members.items()):
                if right_names[seq_no] not in has_any:
                    kern.addGroup(right_names[seq_no], list(glyph_list), kernMode="KernRight")
            for pair_key, values_per_master in cur_plan.cells.items():
                if values_per_master[w]:
                    kern.set(((left_names[pair_key >> 16], True), (right_names[pair_key & 0xFFFF], True)),
                             float(values_per_master[w]))
                    written_counts["cells"] += 1
            pair_dict = []
            for pair_key, values_per_master in cur_plan.pairs.items():
                lhs, rhs = pair_key.split("|")
                pair_dict.append(((lhs, rhs), float(values_per_master[w])))
            if pair_dict:
                kern.setPlainPairs(pair_dict)
            written_counts["pairs"] += len(pair_dict)

    def _refresh(self):
        self.package.update()
        try:
            # without this the Kerning and Classes panels show the old data
            fl, _ = _api()
            fl.flItems.notifyPackageContentUpdated(self.package.id)
            fl.Update()
        except Exception:
            pass

    def _apply_spacing(self, result, w, m, QtGui, snapshot_obj):
        """Sidebearings on a master: the outline moves by dx, the width is new. A component
        of a composite moves by the composite's shift minus what its own
        base glyph moved it by — like writing TrueType composites in the original program.
        What was before — in `snapshot`"""
        x_shifts = {}
        for gname, per_master_dict in result.spacing.items():
            placement_val = per_master_dict.get(w)
            if placement_val is not None and placement_val[0]:
                x_shifts[gname] = placement_val[0]
        # components: snapshot before any edit — layer shift moves them too
        composites = []
        if x_shifts:
            for g in self.font.glyphs:
                layer_obj = self.layer(g.name, m)
                if layer_obj is None:
                    continue
                own_pairs = [(idx, shp) for idx, shp in enumerate(layer_obj.shapes) if shp.isComponent]
                if not own_pairs:
                    continue
                if g.name in x_shifts or any(shp.shapeData.componentGlyph in x_shifts for _, shp in own_pairs):
                    snapshot_obj.components[(g.name, m)] = [(idx, _matrix(shp.transform)) for idx, shp in own_pairs]
                    composites.append((layer_obj, own_pairs))
        edited_count = 0
        for gname, per_master_dict in result.spacing.items():
            placement_val = per_master_dict.get(w)
            if placement_val is None:
                continue
            dx, adv_width = placement_val
            layer_obj = self.layer(gname, m)
            if layer_obj is None:
                continue
            snapshot_obj.layers[(gname, m)] = (layer_obj.advanceWidth, dx)
            if dx:
                layer_obj.applyTransform(QtGui.QTransform(1, 0, 0, 1, dx, 0))
            layer_obj.advanceWidth = adv_width
            edited_count += 1
        # the base already moved itself — subtract its shift
        for layer_obj, own_pairs in composites:
            for _, shape_obj in own_pairs:
                own_shift = x_shifts.get(shape_obj.shapeData.componentGlyph, 0)
                if not own_shift:
                    continue
                t = shape_obj.transform
                shape_obj.transform = QtGui.QTransform(t.m11(), t.m12(), t.m21(), t.m22(),
                                                    t.dx() - t.m11() * own_shift, t.dy() - t.m12() * own_shift)
        return edited_count

    def restore(self, snapshot_obj, progress=None):
        """Revert: the outline back by the same shift, previous widths
        and component transformations, previous kerning (pairs, classes with
        sides) and the kern feature text"""
        QtGui = _qt()
        say = progress or (lambda text_str: None)
        say("restoring sidebearings")
        for (gname, m), (adv_width, dx) in snapshot_obj.layers.items():
            layer_obj = self.layer(gname, m)
            if layer_obj is None:
                continue
            if dx:
                layer_obj.applyTransform(QtGui.QTransform(1, 0, 0, 1, -dx, 0))
            layer_obj.advanceWidth = adv_width
        for (gname, m), own_pairs in snapshot_obj.components.items():
            layer_obj = self.layer(gname, m)
            if layer_obj is None:
                continue
            layer_shapes = list(layer_obj.shapes)
            for idx, t in own_pairs:
                if idx < len(layer_shapes) and layer_shapes[idx].isComponent:
                    layer_shapes[idx].transform = QtGui.QTransform(*t)
        if snapshot_obj.kerning:
            say("restoring kerning")
            self.clear_kerning(list(snapshot_obj.kerning))
            for m, (pair_dict, class_set) in snapshot_obj.kerning.items():
                kern = self.package.kerning(m)
                for gname, (glyph_list, class_side) in class_set.items():
                    kern.addGroup(gname, list(glyph_list), kernMode=class_side)
                plain_pairs = []
                for lhs, left_is_class, rhs, right_is_class, kern_value in pair_dict:
                    if left_is_class or right_is_class:
                        kern.set(((lhs, left_is_class), (rhs, right_is_class)), kern_value)
                    else:
                        plain_pairs.append(((lhs, rhs), kern_value))
                if plain_pairs:
                    kern.setPlainPairs(plain_pairs)
        if snapshot_obj.kern_feature is not None and not self.has_kern_feature():
            _, fg = _api()
            fg.fgOTLayout(self.font).set_feature("kern", snapshot_obj.kern_feature)
        self._refresh()

    def has_kern_feature(self):
        """Whether there is a kern feature in the font's feature text"""
        _, fg = _api()
        try:
            return "kern" in list(fg.fgOTLayout(self.font).keys())
        except Exception:
            return False

    def drop_kern_feature(self):
        """Remove the kern feature from the font's feature text. FontLab, opening an OTF/TTF,
        puts the old kerning there as text, and export takes it instead of
        the font's kerning: measurement 22.10.2026 — after writing, the exported file
        carried the old kerning in all 35,721 pairs of the test font; without the feature — the new one
        to the unit. Without it FontLab compiles kern from the kerning itself"""
        _, fg = _api()
        ot_layout = fg.fgOTLayout(self.font)
        if "kern" in list(ot_layout.keys()):
            ot_layout.remove("kern")
            return True
        return False

    def clear_kerning(self, masters=None):
        """Remove kerning from masters (by default all): pairs one by one, then
        kerning classes. Not `fgKerning.clear()`: other classes of the font
        (OpenType feature classes) stay as they were"""
        masters = list(masters or self.master_names)
        for m in masters:
            kern = self.package.kerning(m)
            for kern_pair in kern.keys():
                lhs, rhs = kern_pair.left, kern_pair.right
                kern.remove(((lhs.id, lhs.mode == "groupMode"), (rhs.id, rhs.mode == "groupMode")))
        for m in masters:
            kern = self.package.kerning(m)
            for gname in list(kern.groups.keys()):
                kern.deleteGroup(gname)

    class_names = staticmethod(class_names)


class Snapshot:
    """What it was before writing — for Revert.

    `layers` — (glyph, master) → (previous width, outline shift on write);
    `components` — (glyph, master) → [(shape number, transformation)];
    `kerning` — master → (pairs, classes) as `FontSource.kerning_now`;
    `kern_feature` — kern feature text, if it was there"""

    def __init__(self, masters):
        self.masters = list(masters)
        self.layers = {}
        self.components = {}
        self.kerning = {}
        self.kern_feature = None

    @property
    def lost_zero_pairs(self):
        """Pairs with a class and zero: FontLab doesn't create them (`set` with zero doesn't
        set the pair), on revert they will be lost — the number is for a warning"""
        return sum(1 for pair_dict, _ in self.kerning.values()
                   for lhs, left_is_class, rhs, right_is_class, kern_value in pair_dict if (left_is_class or right_is_class) and not kern_value)


class OldKerning:
    """Kerning as it stands in the font — to name the “before” of any pair.
    Lookup order as in UFO and OpenType output: glyph–glyph, glyph–class,
    class–glyph, class–class"""

    def __init__(self, pair_dict, class_set):
        self.pairs = {}
        for lhs, left_is_class, rhs, right_is_class, kern_value in pair_dict:
            self.pairs[(lhs, left_is_class, rhs, right_is_class)] = kern_value
        self.left = {}
        self.right = {}
        for gname, (glyph_list, class_side) in class_set.items():
            for gl in glyph_list:
                if class_side in ("KernLeft", "KernBothSide"):
                    self.left.setdefault(gl, gname)
                if class_side in ("KernRight", "KernBothSide"):
                    self.right.setdefault(gl, gname)
        self.count = len(pair_dict)
        self.classes = len(class_set)

    def has(self, left, right):
        """Does the pair have its own value (either as a glyph pair or via classes)"""
        p = self.pairs
        if (left, False, right, False) in p:
            return True
        left_class_id, right_class_id = self.left.get(left), self.right.get(right)
        return ((right_class_id is not None and (left, False, right_class_id, True) in p)
                or (left_class_id is not None and (left_class_id, True, right, False) in p)
                or (left_class_id is not None and right_class_id is not None and (left_class_id, True, right_class_id, True) in p))

    def value(self, left, right):
        p = self.pairs
        v = p.get((left, False, right, False))
        if v is not None:
            return v
        right_class_id = self.right.get(right)
        if right_class_id is not None:
            v = p.get((left, False, right_class_id, True))
            if v is not None:
                return v
        left_class_id = self.left.get(left)
        if left_class_id is not None:
            v = p.get((left_class_id, True, right, False))
            if v is not None:
                return v
            if right_class_id is not None:
                v = p.get((left_class_id, True, right_class_id, True))
                if v is not None:
                    return v
        return 0.0
