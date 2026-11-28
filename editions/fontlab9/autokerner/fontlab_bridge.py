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

    def curveTo(self, *точки):
        точки = [_xy(p) for p in точки]
        for i in range(0, len(точки) - 2, 3):
            self.commands.append(("curveTo", точки[i], точки[i + 1], точки[i + 2]))

    def qCurveTo(self, *точки):
        вне = [_xy(p) for p in точки[:-1]]
        конец = точки[-1]
        self.commands.append(("qCurveTo", вне, _xy(конец) if конец is not None else None))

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

    def т(p):
        return (a * p[0] + c * p[1] + e, b * p[0] + d * p[1] + f)

    вышло = []
    for к in commands:
        вид = к[0]
        if вид in ("moveTo", "lineTo"):
            вышло.append((вид, т(к[1])))
        elif вид == "curveTo":
            вышло.append((вид, т(к[1]), т(к[2]), т(к[3])))
        elif вид == "qCurveTo":
            вышло.append((вид, [т(p) for p in к[1]], т(к[2]) if к[2] is not None else None))
        else:
            вышло.append(к)
    return вышло


class FontSource:
    """Font open in FontLab: masters for calculation, “before” and writing"""

    def __init__(self, font=None):
        fl, _ = _api()
        self.font = font or fl.CurrentFont()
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

    def _flglyph(self, имя):
        """flGlyph of the glyph; glyph is not in the font (component references a
        deleted glyph) — None"""
        fl, _ = _api()
        if имя not in self._glyphs:
            g = self.font[имя]
            self._glyphs[имя] = fl.flGlyph(g, self.font) if g is not None else None
        return self._glyphs[имя]

    def layer(self, имя, master):
        flg = self._flglyph(имя)
        if flg is None:
            return None
        слой = flg.getLayerByName(master)
        if слой is None:
            for л in flg.layers:
                if л.name == master:
                    return л
        return слой

    def _drawn(self, имя, master, память, глубина=0):
        """Visible outline of the glyph on the master: (pen calls, components)"""
        ключ = (имя, master)
        if ключ in память:
            return память[ключ]
        if глубина > 16:
            raise RuntimeError("components of “%s” refer to each other in a loop" % имя)
        слой = self.layer(имя, master)
        команды, компоненты = [], []
        if слой is not None:
            for фигура in слой.shapes:
                база = фигура.shapeData.componentGlyph if фигура.isComponent else ""
                if база:
                    компоненты.append(база)
                    свои = self._drawn(база, master, память, глубина + 1)[0]
                else:
                    перо = _Pen()
                    # FontLab returns None instead of a contour for shapes with no outline
                    # (message on TypeDrawers 23.10.2026): we skip them
                    for контур in фигура.getContours() or ():
                        if контур is not None:
                            контур.draw(перо)
                    свои = перо.commands
                команды += _transform(свои, _matrix(фигура.transform))
        память[ключ] = (команды, компоненты)
        return память[ключ]

    def master_heights(self, master):
        """X-height and cap height of the master"""
        return self._master_values(master)[:2]

    def master_italic_angle(self, master):
        """Italic slant angle of the master, as in post.italicAngle (−12 for
        italic slanting right); 0 — upright"""
        return self._master_values(master)[2]

    def _master_values(self, master):
        p = self.package
        прежний = p.master
        try:
            if прежний != master:
                p.setMaster(master)
            return (p.xHeight_value or None, p.capsHeight_value or None,
                    float(getattr(p, "italicAngle_value", 0.0) or 0.0))
        finally:
            if p.master != прежний:
                p.setMaster(прежний)

    # ── which glyphs to touch ──

    def selected_names(self):
        """Glyphs selected in the font window; None — can't tell. The new FontLab 8
        API doesn't return the selection, the old `FL` module does (TypeRig
        does the same); its glyph indices are the same as fgFont's —
        if it's the same font, which is checked by count and glyph names"""
        try:
            import FL as legacy
            шрифт = legacy.fl.font
            знаки = list(self.font.glyphs)
            if шрифт is None or len(шрифт) != len(знаки):
                return None
            выбраны = []
            for i, g in enumerate(знаки):
                if legacy.fl.Selected(i):
                    if шрифт[i].name != g.name:
                        return None
                    выбраны.append(g.name)
            return выбраны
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
        вышло = []
        for g in self.font.glyphs:
            for m in masters or self.master_names:
                слой = self.layer(g.name, m)
                if слой is not None and (слой.metricsLeft or слой.metricsRight or слой.metricsWidth):
                    вышло.append(g.name)
                    break
        return вышло

    def protected(self, options, masters=None, selected=None):
        """Glyphs that sidebearing changes don't touch: name → reason
        ('selection' | 'mark' | 'formula'). `selected` — selected glyphs
        (needed if “only selected” is chosen)"""
        вышло = {}
        if options.keep_metric_keys:
            for имя in self.metric_key_names(masters):
                вышло[имя] = "formula"
        if options.keep_marked:
            for имя in self.marked_names():
                вышло[имя] = "mark"
        if selected is not None:
            выбраны = set(selected)
            for g in self.font.glyphs:
                if g.name not in выбраны:
                    вышло.setdefault(g.name, "selection")
        return вышло

    # ── reading ──

    def read(self, progress=None, round_shifted=False, masters=None):
        """Masters for calculation (`model.Master`), in the font's master order.

        `round_shifted` — measure changed glyphs with points on integers, as the
        source program writes them to the OTF file. In FontLab a shift by an integer doesn't
        round the points, and the default measure sees what will end up in the font; for
        quadratic contours FontLab also returns midpoints explicitly
        (131.5), and rounding them would mean changing the outline.

        `masters` — names of masters for calculation (by default all)"""
        say = progress or (lambda текст: None)
        знаки = list(self.font.glyphs)
        имена_мастеров = list(masters or self.master_names)
        мастера = []
        for номер_мастера, m in enumerate(имена_мастеров):
            память = {}
            набор = []
            for номер, g in enumerate(знаки):
                if номер % 100 == 0:
                    say("reading master %d of %d: glyph %d of %d" % (
                        номер_мастера + 1, len(имена_мастеров), номер, len(знаки)))
                коды = [int(к) for к in g.unicodes]
                слой = self.layer(g.name, m)
                if слой is None:
                    набор.append(Glyph(g.name, коды, 0, []))
                    continue
                команды, компоненты = self._drawn(g.name, m, память)
                набор.append(Glyph(g.name, коды, int(round(слой.advanceWidth)),
                                   split_contours(команды), компоненты))
            рост, капитель, наклон = self._master_values(m)
            мастера.append(Master(self.upm, набор, рост, капитель, label=m,
                                  weight=float(номер_мастера), round_shifted=round_shifted,
                                  italic_angle=наклон))
        return мастера

    def fingerprint(self, masters=None):
        """Snapshot of the font to check “was it changed after the calculation”: glyph
        names, widths on masters, kerning pairs and classes and glyphs with a color
        mark (marked after calculation — protection not yet accounted for)"""
        мастера = list(masters or self.master_names)
        имена, ширины = [], []
        for g in self.font.glyphs:
            имена.append(g.name)
            for m in мастера:
                слой = self.layer(g.name, m)
                ширины.append(слой.advanceWidth if слой is not None else None)
        кернинг = []
        for m in мастера:
            пары, классы = self.kerning_now(m)
            # Snapshot of values, not just the count of entries: manual change of a pair
            # or class membership should forbid applying the old calculation.
            # API output order and class member order don't affect values.
            состав = tuple(sorted((имя, tuple(sorted(знаки)), сторона)
                                  for имя, (знаки, сторона) in классы.items()))
            кернинг.append((m, tuple(sorted(пары)), состав))
        return (tuple(имена), tuple(ширины), tuple(кернинг), tuple(sorted(self.marked_names())))

    def kerning_now(self, master):
        """Master's kerning as is: (pairs, classes).
        Pairs — [(left, left_class?, right, right_class?, value)],
        classes — name → (glyphs, side: 'KernLeft' | 'KernRight' | 'KernBothSide')"""
        kern = self.package.kerning(master)
        пары = []
        for пара, число in kern.items():
            л, п = пара.left, пара.right
            пары.append((л.id, л.mode == "groupMode", п.id, п.mode == "groupMode", float(число)))
        классы = {}
        for имя, (знаки, сторона) in kern.groups.asDict().items():
            классы[имя] = (list(знаки), сторона)
        return пары, классы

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
        say = progress or (lambda текст: None)
        masters = list(masters or self.master_names)
        снимок = Snapshot(masters)
        записано = {"glyphs": 0, "space": 0, "pairs": 0, "cells": 0, "classes": 0,
                    "kern_feature": False, "truncated": 0, "mode": None}
        for w, m in enumerate(masters):
            say("spacing: master %d of %d" % (w + 1, len(masters)))
            записано["glyphs"] += self._apply_spacing(result, w, m, QtGui, снимок)
            if w in result.space:
                for g in self.font.glyphs:
                    if 0x20 in list(g.unicodes):
                        слой = self.layer(g.name, m)
                        if слой is not None:
                            снимок.layers.setdefault((g.name, m), (слой.advanceWidth, 0))
                            слой.advanceWidth = result.space[w]
                            записано["space"] += 1
                        break
        if result.kern is not None:
            say("kerning: saving the current kerning")
            for m in masters:
                снимок.kerning[m] = self.kerning_now(m)
            if self.has_kern_feature():
                _, fg = _api()
                снимок.kern_feature = fg.fgOTLayout(self.font).get_feature("kern")
            if old is None:
                old = [OldKerning(*снимок.kerning[m]) for m in masters]
            вид = write_mode(o, old, only)
            записано["mode"] = вид
            записано["kern_feature"] = self.drop_kern_feature()
            if вид == WHOLE:
                план = result.kern
                if rejected:
                    план = with_overrides(план, {к: [old[w].value(*к.split("|"))
                                                     for w in range(len(masters))]
                                                 for к in rejected})
                self._write_whole(план, masters, записано, say)
            else:
                if writes is None:
                    знаки = list(self.font.glyphs)
                    say("kerning: choosing pairs")
                    пары, усечено = pair_writes(result.kern, [g.name for g in знаки],
                                                {g.name: bool(list(g.unicodes)) for g in знаки},
                                                old, вид, o.kern_limit or None, only, rejected)
                else:
                    пары, усечено = writes
                    пары = {к: ч for к, ч in пары.items() if к not in rejected}
                записано["truncated"] = усечено
                for w, m in enumerate(masters):
                    say("kerning: master %d of %d" % (w + 1, len(masters)))
                    ряд = [((к.split("|")[0], к.split("|")[1]), float(числа[w]))
                           for к, числа in sorted(пары.items())]
                    if ряд:
                        self.package.kerning(m).setPlainPairs(ряд)
                    записано["pairs"] += len(ряд)
        self._refresh()
        return записано, снимок

    def _write_whole(self, план, masters, записано, say):
        """Existing kerning of the masters is removed, the plan's classes and pairs are written"""
        say("kerning: removing the old kerning")
        self.clear_kerning(masters)
        занято = set()
        try:
            занято = {г[1] for г in self.package.getAllGroups()}
        except Exception:
            pass
        имена_л, имена_п = class_names(план, занято)
        записано["classes"] = len(имена_л) + len(имена_п)
        for w, m in enumerate(masters):
            say("kerning: master %d of %d" % (w + 1, len(masters)))
            kern = self.package.kerning(m)
            # classes — each master has its own (measurement on a variable font: classes created
            # in the first master are not seen by the others, and their class pairs were lost)
            есть = set(kern.groups.keys())
            for номер, знаки in sorted(план.left_members.items()):
                if имена_л[номер] not in есть:
                    kern.addGroup(имена_л[номер], list(знаки), kernMode="KernLeft")
            for номер, знаки in sorted(план.right_members.items()):
                if имена_п[номер] not in есть:
                    kern.addGroup(имена_п[номер], list(знаки), kernMode="KernRight")
            for ключ, числа in план.cells.items():
                if числа[w]:
                    kern.set(((имена_л[ключ >> 16], True), (имена_п[ключ & 0xFFFF], True)),
                             float(числа[w]))
                    записано["cells"] += 1
            пары = []
            for ключ, числа in план.pairs.items():
                л, п = ключ.split("|")
                пары.append(((л, п), float(числа[w])))
            if пары:
                kern.setPlainPairs(пары)
            записано["pairs"] += len(пары)

    def _refresh(self):
        self.package.update()
        try:
            # without this the Kerning and Classes panels show the old data
            fl, _ = _api()
            fl.flItems.notifyPackageContentUpdated(self.package.id)
            fl.Update()
        except Exception:
            pass

    def _apply_spacing(self, result, w, m, QtGui, снимок):
        """Sidebearings on a master: the outline moves by dx, the width is new. A component
        of a composite moves by the composite's shift minus what its own
        base glyph moved it by — like writing TrueType composites in the original program.
        What was before — in `snapshot`"""
        сдвиги = {}
        for имя, по_мастерам in result.spacing.items():
            место = по_мастерам.get(w)
            if место is not None and место[0]:
                сдвиги[имя] = место[0]
        # components: snapshot before any edit — layer shift moves them too
        составные = []
        if сдвиги:
            for g in self.font.glyphs:
                слой = self.layer(g.name, m)
                if слой is None:
                    continue
                свои = [(н, ф) for н, ф in enumerate(слой.shapes) if ф.isComponent]
                if not свои:
                    continue
                if g.name in сдвиги or any(ф.shapeData.componentGlyph in сдвиги for _, ф in свои):
                    снимок.components[(g.name, m)] = [(н, _matrix(ф.transform)) for н, ф in свои]
                    составные.append((слой, свои))
        правлено = 0
        for имя, по_мастерам in result.spacing.items():
            место = по_мастерам.get(w)
            if место is None:
                continue
            dx, ширина = место
            слой = self.layer(имя, m)
            if слой is None:
                continue
            снимок.layers[(имя, m)] = (слой.advanceWidth, dx)
            if dx:
                слой.applyTransform(QtGui.QTransform(1, 0, 0, 1, dx, 0))
            слой.advanceWidth = ширина
            правлено += 1
        # the base already moved itself — subtract its shift
        for слой, свои in составные:
            for _, фигура in свои:
                свой = сдвиги.get(фигура.shapeData.componentGlyph, 0)
                if not свой:
                    continue
                t = фигура.transform
                фигура.transform = QtGui.QTransform(t.m11(), t.m12(), t.m21(), t.m22(),
                                                    t.dx() - t.m11() * свой, t.dy() - t.m12() * свой)
        return правлено

    def restore(self, снимок, progress=None):
        """Revert: the outline back by the same shift, previous widths
        and component transformations, previous kerning (pairs, classes with
        sides) and the kern feature text"""
        QtGui = _qt()
        say = progress or (lambda текст: None)
        say("restoring sidebearings")
        for (имя, m), (ширина, dx) in снимок.layers.items():
            слой = self.layer(имя, m)
            if слой is None:
                continue
            if dx:
                слой.applyTransform(QtGui.QTransform(1, 0, 0, 1, -dx, 0))
            слой.advanceWidth = ширина
        for (имя, m), свои in снимок.components.items():
            слой = self.layer(имя, m)
            if слой is None:
                continue
            фигуры = list(слой.shapes)
            for н, t in свои:
                if н < len(фигуры) and фигуры[н].isComponent:
                    фигуры[н].transform = QtGui.QTransform(*t)
        if снимок.kerning:
            say("restoring kerning")
            self.clear_kerning(list(снимок.kerning))
            for m, (пары, классы) in снимок.kerning.items():
                kern = self.package.kerning(m)
                for имя, (знаки, сторона) in классы.items():
                    kern.addGroup(имя, list(знаки), kernMode=сторона)
                простые = []
                for л, лк, п, пк, число in пары:
                    if лк or пк:
                        kern.set(((л, лк), (п, пк)), число)
                    else:
                        простые.append(((л, п), число))
                if простые:
                    kern.setPlainPairs(простые)
        if снимок.kern_feature is not None and not self.has_kern_feature():
            _, fg = _api()
            fg.fgOTLayout(self.font).set_feature("kern", снимок.kern_feature)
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
        фичи = fg.fgOTLayout(self.font)
        if "kern" in list(фичи.keys()):
            фичи.remove("kern")
            return True
        return False

    def clear_kerning(self, masters=None):
        """Remove kerning from masters (by default all): pairs one by one, then
        kerning classes. Not `fgKerning.clear()`: other classes of the font
        (OpenType feature classes) stay as they were"""
        masters = list(masters or self.master_names)
        for m in masters:
            kern = self.package.kerning(m)
            for пара in kern.keys():
                л, п = пара.left, пара.right
                kern.remove(((л.id, л.mode == "groupMode"), (п.id, п.mode == "groupMode")))
        for m in masters:
            kern = self.package.kerning(m)
            for имя in list(kern.groups.keys()):
                kern.deleteGroup(имя)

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
        return sum(1 for пары, _ in self.kerning.values()
                   for л, лк, п, пк, число in пары if (лк or пк) and not число)


class OldKerning:
    """Kerning as it stands in the font — to name the “before” of any pair.
    Lookup order as in UFO and OpenType output: glyph–glyph, glyph–class,
    class–glyph, class–class"""

    def __init__(self, пары, классы):
        self.pairs = {}
        for л, лк, п, пк, число in пары:
            self.pairs[(л, лк, п, пк)] = число
        self.left = {}
        self.right = {}
        for имя, (знаки, сторона) in классы.items():
            for знак in знаки:
                if сторона in ("KernLeft", "KernBothSide"):
                    self.left.setdefault(знак, имя)
                if сторона in ("KernRight", "KernBothSide"):
                    self.right.setdefault(знак, имя)
        self.count = len(пары)
        self.classes = len(классы)

    def has(self, left, right):
        """Does the pair have its own value (either as a glyph pair or via classes)"""
        p = self.pairs
        if (left, False, right, False) in p:
            return True
        кл, кп = self.left.get(left), self.right.get(right)
        return ((кп is not None and (left, False, кп, True) in p)
                or (кл is not None and (кл, True, right, False) in p)
                or (кл is not None and кп is not None and (кл, True, кп, True) in p))

    def value(self, left, right):
        p = self.pairs
        v = p.get((left, False, right, False))
        if v is not None:
            return v
        кп = self.right.get(right)
        if кп is not None:
            v = p.get((left, False, кп, True))
            if v is not None:
                return v
        кл = self.left.get(left)
        if кл is not None:
            v = p.get((кл, True, right, False))
            if v is not None:
                return v
            if кп is not None:
                v = p.get((кл, True, кп, True))
                if v is not None:
                    return v
        return 0.0
