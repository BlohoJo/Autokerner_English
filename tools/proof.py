"""Before/after image: lines set with two font files.

    python3 tools/proof.py before.otf after.otf image.png [“line” ...]

Setting — by cmap, hmtx widths and GPOS kerning (`gpos_kerning.py`), without
substitutions. Drawing — even-odd fill of contour polylines.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from fontTools.ttLib import TTFont  # noqa: E402
from PIL import Image, ImageChops, ImageDraw, ImageFont  # noqa: E402

from autokerner import otf  # noqa: E402
from autokerner.geometry import polygons  # noqa: E402
from tools.gpos_kerning import GposKerning  # noqa: E402

PROOF_LINES = ["AVATAR To Ty LT «Г» ГОРОД", "Тот УАЗ, ДАЧА. Лёд «ЖЖ»", "Hamburgefonstiv — съешь же ещё",
          "этих мягких французских булок."]


def typeset(file_path, fea_lines, font_size, sidebearing=20):
    font_obj = TTFont(file_path)
    cur_master = otf.load_master(file_path)
    kern_options = GposKerning(font_obj)
    cmap = font_obj.getBestCmap()
    scale_factor = font_size / cur_master.upm
    line_height = int(font_size * 1.25)
    adv_width = 0
    layouts = []
    for row_offset in fea_lines:
        x, previous_owner, row_items = 0.0, None, []
        for letter_char in row_offset:
            gname = cmap.get(ord(letter_char))
            if gname is None:
                continue
            if previous_owner is not None:
                x += kern_options.value(previous_owner, gname)
            row_items.append((gname, x))
            x += cur_master.advance(cur_master.by_name(gname))
            previous_owner = gname
        layouts.append(row_items)
        adv_width = max(adv_width, int(x * scale_factor) + 2 * sidebearing)
    pixmap = Image.new("L", (adv_width, line_height * len(fea_lines) + 2 * sidebearing), 0)
    for seq_no, row_items in enumerate(layouts):
        base_shift = sidebearing + int(line_height * (seq_no + 0.8))
        for gname, x in row_items:
            g = cur_master.glyphs[cur_master.by_name(gname)]
            for poly in polygons(g.contours):
                mask_image = Image.new("1", pixmap.size, 0)
                pts = [(sidebearing + (x + px) * scale_factor, base_shift - py * scale_factor) for px, py in poly]
                if len(pts) > 2:
                    ImageDraw.Draw(mask_image).polygon(pts, fill=1)
                    layer_obj = Image.new("L", pixmap.size, 0)
                    layer_obj.paste(255, mask=mask_image)
                    pixmap = ImageChops.logical_xor(pixmap.convert("1"), layer_obj.convert("1")).convert("L")
    return ImageChops.invert(pixmap)


def proof(prev_val, next_val, output_path, fea_lines=None, font_size=64):
    fea_lines = fea_lines or PROOF_LINES
    a, b = typeset(prev_val, fea_lines, font_size), typeset(next_val, fea_lines, font_size)
    caption = 28
    page_widget = Image.new("L", (max(a.width, b.width), a.height + b.height + 2 * caption), 255)
    drawing = ImageDraw.Draw(page_widget)
    try:
        card_lines = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", 18)
    except OSError:
        card_lines = ImageFont.load_default()
    drawing.text((20, 4), "before: " + os.path.basename(prev_val), fill=0, font=card_lines)
    page_widget.paste(a, (0, caption))
    drawing.text((20, a.height + caption + 4), "after: export from FontLab after Apply", fill=0,
                 font=card_lines)
    page_widget.paste(b, (0, a.height + 2 * caption))
    page_widget.save(output_path)
    return output_path


if __name__ == "__main__":
    print(proof(sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:] or None))
