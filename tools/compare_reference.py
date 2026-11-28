"""Check against the reference calculation.

    python3 tools/compare_reference.py font.otf reference.json
    python3 tools/compare_reference.py instances-folder reference.json

The reference program measures a variable font by weight instances (`instances/100.otf` …
next to `reference.json`): the instances folder is the masters, weight is the file name.

Reference — `reference.json` written by the reference program. Prints what
differs: glyph sidebearings, space, classes, cells and kerning pairs.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from autokerner import auto, otf  # noqa: E402


def _pairs(ряд):
    return {ряд[i]: ряд[i + 1] for i in range(0, len(ряд), 2)}


def compare(font_path, json_path, verbose=True):
    эталон = json.load(open(json_path))
    if os.path.isdir(font_path):
        срезы = sorted((float(os.path.splitext(ф)[0]), ф) for ф in os.listdir(font_path)
                       if ф.endswith((".otf", ".ttf")))
        мастера = [otf.load_master(os.path.join(font_path, ф), weight=вес) for вес, ф in срезы]
    else:
        мастера = [otf.load_master(font_path)]
    t = time.time()
    итог = auto.run(мастера).to_json()
    прошло = time.time() - t
    расхождений = 0

    def сказать(*слова):
        if verbose:
            print(*слова)

    # sidebearings
    э = {имя: _pairs(ряд) for имя, ряд in эталон["spacing"].items()}
    м = {имя: _pairs(ряд) for имя, ряд in итог["spacing"].items()}
    for имя in sorted(set(э) | set(м)):
        a, b = э.get(имя), м.get(имя)
        if a is None or b is None:
            расхождений += 1
            сказать("sidebearings: glyph", имя, "only in", "reference" if b is None else "ours", a or b)
            continue
        for вес in set(a) | set(b):
            if a.get(вес) != b.get(вес):
                расхождений += 1
                сказать("sidebearings:", имя, вес, "reference", a.get(вес), "ours", b.get(вес))
    if _pairs(эталон["space"]) != _pairs(итог["space"]):
        расхождений += 1
        сказать("space: reference", эталон["space"], "ours", итог["space"])
    # kerning
    эк, мк = эталон["kern"], итог["kern"]
    for ключ in ("precision", "truncated", "weights"):
        if эк[ключ] != мк[ключ]:
            расхождений += 1
            сказать("kerning:", ключ, "reference", эк[ключ], "ours", мк[ключ])
    for ключ in ("leftClass", "rightClass", "cells", "pairs"):
        a, b = эк[ключ], мк[ключ]
        разные = [к for к in set(a) | set(b) if a.get(к) != b.get(к)]
        if разные:
            расхождений += len(разные)
            сказать("kerning: %s — differs %d of %d/%d" % (ключ, len(разные), len(a), len(b)))
            for к in sorted(разные)[:12]:
                сказать("   ", к, "reference", a.get(к), "ours", b.get(к))
    сказать("%s: glyphs with sidebearings %d (reference %d), pairs %d (reference %d), cells %d (reference %d), "
            "differences %d, calculation %.1f s" % (
                os.path.basename(font_path), len(м), len(э), len(мк["pairs"]), len(эк["pairs"]),
                len(мк["cells"]), len(эк["cells"]), расхождений, прошло))
    return расхождений


if __name__ == "__main__":
    sys.exit(1 if compare(sys.argv[1], sys.argv[2]) else 0)
