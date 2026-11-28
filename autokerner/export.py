"""Save to file: calculation result as a sidebearings table (CSV) and kerning in
OpenType feature syntax (.fea, one file per master). Without FontLab.

The table opens in Excel / Numbers / Google Sheets; .fea can be
pasted into the Features panel of another font or read by eye.
"""

import csv
import io
import os
import re

from .kerning import class_names

_SAFE = re.compile(r"[^0-9A-Za-zА-Яа-яЁё._-]+")


def safe_name(text):
    """File name: no slashes, colons or anything else that breaks a path"""
    return _SAFE.sub("_", text).strip("._") or "font"


def spacing_csv(report):
    """Sidebearing edits (`report.Report.spacing`) — CSV with separator “;”
    (Russian Excel opens it without questions)"""
    buffer = io.StringIO()
    w = csv.writer(buffer, delimiter=";", lineterminator="\n")
    w.writerow(["glyph", "master", "lsb", "rsb", "width", "new_lsb", "new_rsb", "new_width"])
    for rhs in sorted(report.spacing, key=lambda rhs: (rhs.name, rhs.master)):
        w.writerow([rhs.name, rhs.master, rhs.lsb, rhs.rsb, rhs.advance, rhs.new_lsb, rhs.new_rsb, rhs.new_advance])
    return buffer.getvalue()


def kerning_fea(plan, w, master="", pairs=None):
    """Kerning of master w in feature syntax: classes, glyph pairs, then class
    pairs (glyph pairs go first — so they override classes).

    `pairs` — {“left|right”: [numbers]} instead of plan pairs (for “append to own”:
    then only they are written, without classes)"""
    fea_lines = ["# Autokerner — %s" % master if master else "# Autokerner",
              "", "feature kern {"]
    if pairs is None:
        left_names, right_names = class_names(plan)
        for seq_no, glyph_list in sorted(plan.left_members.items()):
            fea_lines.append("    @%s = [%s];" % (left_names[seq_no], " ".join(glyph_list)))
        for seq_no, glyph_list in sorted(plan.right_members.items()):
            fea_lines.append("    @%s = [%s];" % (right_names[seq_no], " ".join(glyph_list)))
        fea_lines.append("")
        own_pairs = plan.pairs
    else:
        own_pairs = pairs
    for pair_key in sorted(own_pairs):
        lhs, rhs = pair_key.split("|")
        fea_lines.append("    pos %s %s %d;" % (lhs, rhs, int(round(own_pairs[pair_key][w]))))
    if pairs is None:
        for pair_key in sorted(plan.cells):
            kern_value = plan.cells[pair_key][w]
            if kern_value:
                fea_lines.append("    pos @%s @%s %d;" % (left_names[pair_key >> 16], right_names[pair_key & 0xFFFF], int(round(kern_value))))
    fea_lines += ["} kern;", ""]
    return "\n".join(fea_lines)


def save(folder, font_name, report_html, report, result, masters, pairs=None):
    """Write to folder: report (HTML), sidebearings (CSV), kerning per master
    (.fea). Returns a list of written files"""
    base_item = safe_name(font_name)
    file_list = []

    def write_file(gname, text_str):
        file_path = os.path.join(folder, gname)
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(text_str)
        file_list.append(file_path)

    write_file(base_item + " — report.html",
             "<!doctype html><meta charset='utf-8'><title>%s</title>%s" % (base_item, report_html))
    if report.spacing:
        write_file(base_item + " — spacing.csv", spacing_csv(report))
    if result.kern is not None:
        for w, m in enumerate(masters):
            filename_suffix = (" — " + safe_name(m)) if len(masters) > 1 else ""
            write_file("%s — kern%s.fea" % (base_item, filename_suffix), kerning_fea(result.kern, w, m, pairs))
    return file_list
