"""A small drawn font for testing without external files: rectangles
and octagons instead of letters"""

from autokerner.geometry import Contour
from autokerner.model import Glyph, Master


def rect_contour(x0, y0, x1, y1):
    return Contour([("moveTo", (x0, y0)), ("lineTo", (x1, y0)), ("lineTo", (x1, y1)),
                    ("lineTo", (x0, y1)), ("closePath",)])


def circle(x0, y0, x1, y1, handle_fraction=0.3):
    dx, dy = (x1 - x0) * handle_fraction, (y1 - y0) * handle_fraction
    pts = [(x0 + dx, y0), (x1 - dx, y0), (x1, y0 + dy), (x1, y1 - dy),
             (x1 - dx, y1), (x0 + dx, y1), (x0, y1 - dy), (x0, y0 + dy)]
    pen_commands = [("moveTo", pts[0])] + [("lineTo", p) for p in pts[1:]] + [("closePath",)]
    return Contour(pen_commands)


def cur_master(stem_weight=80, space_widths=600, wide_u=True, weight=400.0):
    s = stem_weight
    glyph_list = [
        Glyph(".notdef", [], 500, [rect_contour(50, 0, 450, 700)]),
        Glyph("space", [0x20], space_widths, []),
        Glyph("n", [0x6E], 500, [rect_contour(50, 0, 50 + s, 500), rect_contour(450 - s, 0, 450, 500),
                                 rect_contour(50, 500 - s, 450, 500)]),
        Glyph("u", [0x75], 600 if wide_u else 500,
              [rect_contour(150 if wide_u else 50, 0, (150 if wide_u else 50) + s, 500),
               rect_contour((550 if wide_u else 450) - s, 0, 550 if wide_u else 450, 500),
               rect_contour(150 if wide_u else 50, 0, 550 if wide_u else 450, s)]),
        Glyph("o", [0x6F], 520, [circle(40, -10, 480, 510)]),
        Glyph("x", [0x78], 480, [rect_contour(30, 0, 450, 500)]),
        Glyph("H", [0x48], 640, [rect_contour(60, 0, 60 + s, 700), rect_contour(580 - s, 0, 580, 700),
                                 rect_contour(60, 320, 580, 320 + s)]),
        Glyph("O", [0x4F], 720, [circle(40, -10, 680, 710)]),
        Glyph("T", [0x54], 600, [rect_contour(10, 700 - s, 590, 700),
                                 rect_contour(300 - s / 2, 0, 300 + s / 2, 700)]),
        Glyph("period", [0x2E], 240, [rect_contour(70, 0, 70 + s + 20, s + 20)]),
        Glyph("one", [0x31], 560, [rect_contour(240, 0, 240 + s, 700)]),
        Glyph("two", [0x32], 560, [rect_contour(60, 0, 500, 700)]),
    ]
    return Master(1000, glyph_list, x_height=500, cap_height=700, label="synthetic %d" % stem_weight,
                  weight=weight)
