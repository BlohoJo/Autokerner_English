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


def _pairs(row_items):
    return {row_items[i]: row_items[i + 1] for i in range(0, len(row_items), 2)}


def compare(font_path, json_path, verbose=True):
    reference_glyph = json.load(open(json_path))
    if os.path.isdir(font_path):
        slices_dir = sorted((float(os.path.splitext(shp)[0]), shp) for shp in os.listdir(font_path)
                       if shp.endswith((".otf", ".ttf")))
        master_list = [otf.load_master(os.path.join(font_path, shp), weight=weight_value) for weight_value, shp in slices_dir]
    else:
        master_list = [otf.load_master(font_path)]
    t = time.time()
    result_obj = auto.run(master_list).to_json()
    elapsed_time = time.time() - t
    discrepancy_count = 0

    def report_diff(*words):
        if verbose:
            print(*words)

    # sidebearings
    screen_rect = {gname: _pairs(row_items) for gname, row_items in reference_glyph["spacing"].items()}
    mst = {gname: _pairs(row_items) for gname, row_items in result_obj["spacing"].items()}
    for gname in sorted(set(screen_rect) | set(mst)):
        a, b = screen_rect.get(gname), mst.get(gname)
        if a is None or b is None:
            discrepancy_count += 1
            report_diff("sidebearings: glyph", gname, "only in", "reference" if b is None else "ours", a or b)
            continue
        for weight_value in set(a) | set(b):
            if a.get(weight_value) != b.get(weight_value):
                discrepancy_count += 1
                report_diff("sidebearings:", gname, weight_value, "reference", a.get(weight_value), "ours", b.get(weight_value))
    if _pairs(reference_glyph["space"]) != _pairs(result_obj["space"]):
        discrepancy_count += 1
        report_diff("space: reference", reference_glyph["space"], "ours", result_obj["space"])
    # kerning
    ref_kern, our_kern = reference_glyph["kern"], result_obj["kern"]
    for pair_key in ("precision", "truncated", "weights"):
        if ref_kern[pair_key] != our_kern[pair_key]:
            discrepancy_count += 1
            report_diff("kerning:", pair_key, "reference", ref_kern[pair_key], "ours", our_kern[pair_key])
    for pair_key in ("leftClass", "rightClass", "cells", "pairs"):
        a, b = ref_kern[pair_key], our_kern[pair_key]
        differing = [elem for elem in set(a) | set(b) if a.get(elem) != b.get(elem)]
        if differing:
            discrepancy_count += len(differing)
            report_diff("kerning: %s — differs %d of %d/%d" % (pair_key, len(differing), len(a), len(b)))
            for elem in sorted(differing)[:12]:
                report_diff("   ", elem, "reference", a.get(elem), "ours", b.get(elem))
    report_diff("%s: glyphs with sidebearings %d (reference %d), pairs %d (reference %d), cells %d (reference %d), "
            "differences %d, calculation %.1f s" % (
                os.path.basename(font_path), len(mst), len(screen_rect), len(our_kern["pairs"]), len(ref_kern["pairs"]),
                len(our_kern["cells"]), len(ref_kern["cells"]), discrepancy_count, elapsed_time))
    return discrepancy_count


if __name__ == "__main__":
    sys.exit(1 if compare(sys.argv[1], sys.argv[2]) else 0)
