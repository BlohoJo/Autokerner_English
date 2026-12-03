#FLM: Autokerner encoding check
# -*- coding: utf-8 -*-
"""Shows how FontLab's Python decodes script files on this machine.

Run it from FontLab (Scripts panel or Scripts menu). Pure ASCII on purpose.
If `ANSI code page` is not 65001 and `utf8_mode` is 0, FontLab reads scripts
with the ANSI code page (cp1252 on an English Windows), so a script that
contains raw UTF-8 text breaks. The built Autokerner.py from this repository is
pure ASCII and does not depend on this.
"""
import locale
import os
import sys

lines = []
lines.append("python: %s" % sys.version.split("\n")[0])
lines.append("platform: %s" % sys.platform)
lines.append("locale.getpreferredencoding(False): %s" % locale.getpreferredencoding(False))
lines.append("sys.getfilesystemencoding(): %s" % sys.getfilesystemencoding())
lines.append("utf8_mode: %s" % getattr(sys.flags, "utf8_mode", "n/a"))
for name in ("PYTHONUTF8", "PYTHONIOENCODING", "PYTHONLEGACYWINDOWSSTDIO", "LANG", "LC_ALL"):
    lines.append("env %s: %r" % (name, os.environ.get(name)))
try:
    import ctypes
    lines.append("Windows ANSI code page: %s (65001 = UTF-8 'beta' option is ON)" % ctypes.windll.kernel32.GetACP())
    lines.append("Windows OEM code page: %s" % ctypes.windll.kernel32.GetOEMCP())
except Exception as e:  # not Windows
    lines.append("code page: n/a (%s)" % e)
try:
    with open(__file__, "rb") as f:
        raw = f.read()
    lines.append("this file is pure ASCII on disk: %s" % all(b < 128 for b in raw))
except Exception as e:
    lines.append("could not re-read this file: %s" % e)
print("\n".join(lines))
try:
    from PythonQt import QtGui
    QtGui.QMessageBox.information(None, "Autokerner encoding check", "\n".join(lines))
except Exception:
    pass
