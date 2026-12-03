"""Building the FontLab script into a single file.

    python3 tools/build_fontlab_script.py

Writes `dist/Autokerner.py`: the `autokerner` package modules are embedded
as text and loaded as real modules at startup, then the window is called.
A single file is easiest to install in FontLab — just drop it in the scripts folder.
The code inside is the same that the tests check, byte for byte.

The output file is pure ASCII: the module sources are embedded with `ascii()`, so
every non-ASCII character (em dashes, German text, Cyrillic test glyphs, the
Greek `τ` in kerning.py) is a backslash-u escape inside the string literal. FontLab
reads a script with the Windows ANSI code page and ignores the coding line, so
raw UTF-8 would be mangled into mojibake and the script would not even compile.
The decoded module text is identical either way.
"""

import os
import sys

TEST_ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
PACKAGE = os.path.join(TEST_ROOT, "autokerner")
# fontTools is not in FontLab: reading files (otf.py) is only needed for checks outside it
MODULES_LIST = ["__init__", "unicode_props", "geometry", "model", "zero_model", "zero", "spacing", "kerning", "options", "auto",
          "report", "outcome", "export", "fontlab_bridge", "fontlab_ui"]

HEADER = '''#FLM: Autokerner
# -*- coding: utf-8 -*-
"""Autokerner {version} for FontLab 8: spacing and kerning for all masters in one run.
Autokerner for FontLab 8: spacing and kerning with one button on all masters.

{copyright}. MIT License, see LICENSE in the project repository.

Built from the autokerner package by tools/build_fontlab_script.py; do not edit
this file, changes are lost on the next build.
Built from the autokerner package; make changes in the sources, not here.
"""

import sys as _sys
import types as _types

_MODULES = {{
'''

FOOTER = '''}}


def _install():
    for _name in {order!r}:
        _full = "autokerner" if _name == "__init__" else "autokerner." + _name
        _module = _types.ModuleType(_full)
        _module.__file__ = __file__ if "__file__" in globals() else "<Autokerner>"
        if _name == "__init__":
            _module.__path__ = []
        _module.__package__ = "autokerner"
        _sys.modules[_full] = _module
        exec(compile(_MODULES[_name], "autokerner/" + _name + ".py", "exec"), _module.__dict__)
        if _name != "__init__":
            setattr(_sys.modules["autokerner"], _name, _module)


_install()
from autokerner.fontlab_ui import main  # noqa: E402

main()
'''


def build(out_path=None):
    sys.path.insert(0, TEST_ROOT)
    import autokerner
    out_path = out_path or os.path.join(TEST_ROOT, "dist", "Autokerner.py")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    # the header is a docstring, so the copyright sign is written as "(c)" to keep the file ASCII
    reason_parts = [HEADER.format(version=autokerner.__version__,
                                  copyright=autokerner.__copyright__.replace("\u00a9", "(c)"))]
    for gname in MODULES_LIST:
        text_str = open(os.path.join(PACKAGE, gname + ".py"), encoding="utf-8").read()
        # ascii(): backslash-u escapes instead of raw UTF-8, see the module docstring
        reason_parts.append("%r: %s,\n" % (gname, ascii(text_str)))
    reason_parts.append(FOOTER.format(order=MODULES_LIST))
    text_out = "".join(reason_parts)
    text_out.encode("ascii")  # guard: the built script must stay ASCII-only
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(text_out)
    return out_path


if __name__ == "__main__":
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
