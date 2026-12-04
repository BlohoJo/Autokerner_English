#FLM: Autokerner current-font check
# -*- coding: utf-8 -*-
"""Which font does each FontLab API hand to a script right now?

Run it from FontLab with a font open, once right after opening the font and once
after opening and closing Font Info. It prints, for every way of asking:
family name, glyph count, package id. Autokerner uses the "workspace" row first
and falls back to CurrentFont(). Pure ASCII on purpose.
"""
import fontlab as fl

lines = []


def describe(label, font):
    if font is None:
        lines.append("%-34s None" % label)
        return
    try:
        name = font.info.familyName or ""
    except Exception:
        name = "?"
    try:
        count = len(list(font.glyphs))
    except Exception:
        count = "?"
    try:
        package = fl.flPackage(font)
        pid = package.fgId
        masters = list(package.masters)
    except Exception as e:
        pid, masters = "? (%s)" % e, "?"
    lines.append("%-34s name=%r glyphs=%s fgId=%s masters=%s" % (label, name, count, pid, masters))


try:
    describe("fl.CurrentFont()", fl.CurrentFont())
except Exception as e:
    lines.append("fl.CurrentFont() failed: %s" % e)

try:
    ws = fl.flWorkspace.instance()
    package = ws.currentPackage
    if package is None:
        lines.append("%-34s None" % "workspace.currentPackage")
    else:
        describe("workspace.currentPackage.fgPackage", package.fgPackage)
except Exception as e:
    lines.append("workspace.currentPackage failed: %s" % e)

try:
    ws = fl.flWorkspace.instance()
    for i, package in enumerate(list(ws.packages())):
        describe("workspace.packages()[%d].fgPackage" % i, package.fgPackage)
except Exception as e:
    lines.append("workspace.packages() failed: %s" % e)

try:
    for i, font in enumerate(list(fl.AllFonts())):
        describe("fl.AllFonts()[%d]" % i, font)
except Exception as e:
    lines.append("fl.AllFonts() failed: %s" % e)

print("\n".join(lines))
try:
    from PythonQt import QtGui
    QtGui.QMessageBox.information(None, "Autokerner current-font check", "\n".join(lines))
except Exception:
    pass
