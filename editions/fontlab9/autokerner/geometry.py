"""Contour geometry: bounds, polylines, ink profile.

Port of the original program (Swift). Numbers from here go into sidebearings and
kerning, so the order of operations is repeated verbatim: a different order gives
different last bits, and at the threshold boundary — a different decision.

Contour — list of pen calls as fontTools:
    (“moveTo”, (x, y)), (“lineTo”, (x, y)), (“curveTo”, p1, p2, p3),
    (“qCurveTo”, [off...], end or None), (“closePath”,), (“endPath”,)
"""

import math
import struct

INF = float("inf")


# ── rounding as in Swift ──

def rnd(x):
    """`Double.rounded()` Swift: half — away from zero (Python `round` — to even)"""
    if x != x or x in (INF, -INF):
        return x
    if x < 0:
        return -rnd(-x)
    f = math.floor(x)
    return f + 1 if x - f >= 0.5 else f


def irnd(x):
    """`Int(x.rounded())`"""
    return int(rnd(x))


def f32(x):
    """`Float(x)`: double precision to single, to nearest"""
    return struct.unpack("f", struct.pack("f", x))[0]


def clamp16(x):
    """`Int16(clamping:)`"""
    return -32768 if x < -32768 else (32767 if x > 32767 else int(x))


INT16_MAX = 32767


def median(values):
    """Median: for an even series — average of the two middle values"""
    if not values:
        return 0.0
    row_items = sorted(values)
    middle_index = len(row_items) // 2
    if len(row_items) % 2 == 1:
        return row_items[middle_index]
    return (row_items[middle_index - 1] + row_items[middle_index]) / 2


# ── bounds: mirror of BoundsPen (fontTools.misc.bezierTools) ──

EPSILON = 1e-10


def _solve_quadratic(a, b, c):
    if abs(a) < EPSILON:
        return [] if abs(b) < EPSILON else [-c / b]
    DD = b * b - 4.0 * a * c
    if not DD >= 0.0:
        return []
    rDD = math.sqrt(DD)
    return [(-b + rDD) / 2.0 / a, (-b - rDD) / 2.0 / a]


def _bounds_of(points):
    if not points:
        return (0.0, 0.0, 0.0, 0.0)
    x0, y0 = points[0]
    xMin, yMin, xMax, yMax = x0, y0, x0, y0
    for x, y in points[1:]:
        xMin = min(xMin, x)
        yMin = min(yMin, y)
        xMax = max(xMax, x)
        yMax = max(yMax, y)
    return (xMin, yMin, xMax, yMax)


def _cubic_bounds(p1, p2, p3, p4):
    dx, dy = p1
    cx = (p2[0] - dx) * 3.0
    cy = (p2[1] - dy) * 3.0
    bx = (p3[0] - p2[0]) * 3.0 - cx
    by = (p3[1] - p2[1]) * 3.0 - cy
    ax = p4[0] - dx - cx - bx
    ay = p4[1] - dy - cy - by
    xRoots = [t for t in _solve_quadratic(ax * 3.0, bx * 2.0, cx) if 0 <= t < 1]
    yRoots = [t for t in _solve_quadratic(ay * 3.0, by * 2.0, cy) if 0 <= t < 1]
    pts = [(ax * t * t * t + bx * t * t + cx * t + dx,
              ay * t * t * t + by * t * t + cy * t + dy) for t in xRoots + yRoots]
    pts.append(p1)
    pts.append(p4)
    return _bounds_of(pts)


def _quadratic_bounds(p1, p2, p3):
    cx, cy = p1
    bx = (p2[0] - cx) * 2.0
    by = (p2[1] - cy) * 2.0
    ax = p3[0] - cx - bx
    ay = p3[1] - cy - by
    roots = []
    if ax * 2.0 != 0:
        roots.append(-bx / (ax * 2.0))
    if ay * 2.0 != 0:
        roots.append(-by / (ay * 2.0))
    pts = [(ax * t * t + bx * t + cx, ay * t * t + by * t + cy)
             for t in roots if 0 <= t < 1]
    pts.append(p1)
    pts.append(p3)
    return _bounds_of(pts)


def _contains(r, p):
    return r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3]


def _union(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _updated(r, p):
    return (min(r[0], p[0]), min(r[1], p[1]), max(r[2], p[0]), max(r[3], p[1]))


def _unfold_quad(off_curve, curve_end, pen):
    """Collapsed series of off-curve points — into separate quadratic segments"""
    if not off_curve:
        return []
    line_segments = []
    for i in range(len(off_curve) - 1):
        a, b = off_curve[i], off_curve[i + 1]
        line_segments.append((a, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)))
    line_segments.append((off_curve[-1], curve_end if curve_end is not None else pen))
    return line_segments


def command_points(command):
    kind_code = command[0]
    if kind_code in ("moveTo", "lineTo"):
        return [command[1]]
    if kind_code == "curveTo":
        return [command[1], command[2], command[3]]
    if kind_code == "qCurveTo":
        return list(command[1]) + ([command[2]] if command[2] is not None else [])
    return []


def contour_bounds(commands):
    """Contour bounds: start enters lazily,
    curve edges are calculated only if a control point went outside the box"""
    bbox_rect = None
    start_time = None
    pen = (0.0, 0.0)

    for command in commands:
        kind_code = command[0]
        if kind_code == "moveTo":
            start_time = command[1]
            pen = command[1]
        elif kind_code == "lineTo":
            if start_time is not None:
                bbox_rect = _updated(bbox_rect, start_time) if bbox_rect else (start_time[0], start_time[1], start_time[0], start_time[1])
                start_time = None
            p = command[1]
            bbox_rect = _updated(bbox_rect, p) if bbox_rect else (p[0], p[1], p[0], p[1])
            pen = p
        elif kind_code == "curveTo":
            if start_time is not None:
                bbox_rect = _updated(bbox_rect, start_time) if bbox_rect else (start_time[0], start_time[1], start_time[0], start_time[1])
                start_time = None
            b1, b2, p = command[1], command[2], command[3]
            bbox_rect = _updated(bbox_rect, p) if bbox_rect else (p[0], p[1], p[0], p[1])
            if bbox_rect is not None and (not _contains(bbox_rect, b1) or not _contains(bbox_rect, b2)):
                bbox_rect = _union(bbox_rect, _cubic_bounds(pen, b1, b2, p))
            pen = p
        elif kind_code == "qCurveTo":
            if start_time is not None:
                bbox_rect = _updated(bbox_rect, start_time) if bbox_rect else (start_time[0], start_time[1], start_time[0], start_time[1])
                start_time = None
            for b, p in _unfold_quad(command[1], command[2], pen):
                bbox_rect = _updated(bbox_rect, p) if bbox_rect else (p[0], p[1], p[0], p[1])
                if bbox_rect is not None and not _contains(bbox_rect, b):
                    bbox_rect = _union(bbox_rect, _quadratic_bounds(pen, b, p))
                pen = p
    if bbox_rect is None:
        pts = [tok for elem in commands for tok in command_points(elem)]
        return _bounds_of(pts)
    return bbox_rect


class Contour:
    """Contour with bounds: `xMin, yMin, xMax, yMax`"""
    __slots__ = ("commands", "rect")

    def __init__(self, commands, rect=None):
        self.commands = commands
        self.rect = rect if rect is not None else contour_bounds(commands)

    @property
    def top(self):
        return self.rect[3]


def _closed_offcurve(current_segment):
    """TrueType contour of only off-curve points (round point, “o”)
    comes as a single qCurveTo without start and end. Start — midpoint between
    last and first points; without it the contour would start from (0, 0) and
    the glyph's sidebearing would be measured to the origin"""
    if not current_segment or current_segment[0][0] != "qCurveTo" or current_segment[0][2] is not None or len(current_segment[0][1]) < 2:
        return current_segment
    off_curve = current_segment[0][1]
    start_point = ((off_curve[-1][0] + off_curve[0][0]) / 2, (off_curve[-1][1] + off_curve[0][1]) / 2)
    return [("moveTo", start_point), ("qCurveTo", list(off_curve), start_point)] + current_segment[1:]


def split_contours(commands):
    """Stream of pen calls — into contours: by
    closePath / endPath; tail without a closing command is discarded"""
    res = []
    current_segment = []
    for command in commands:
        current_segment.append(command)
        if command[0] in ("closePath", "endPath"):
            if any(command_points(elem) for elem in current_segment):
                res.append(Contour(_closed_offcurve(current_segment)))
            current_segment = []
    return res


def contours_rect(contours):
    """Bounds of all contours; empty — None"""
    if not contours:
        return None
    r = contours[0].rect
    for c in contours[1:]:
        r = _union(r, c.rect)
    return r


def shift_commands(commands, dx):
    """Pen calls shifted by x"""
    def tok(p):
        return (p[0] + dx, p[1])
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


def shift_contours(contours, dx):
    if dx == 0:
        return contours
    return [Contour(shift_commands(c.commands, dx)) for c in contours]


def ot_round(v):
    """`fontTools.misc.roundTools.otRound`: half — up"""
    return int(math.floor(v + 0.5))


def round_contours(contours, dx):
    """Contours shifted by x and with points on integers — as redrawn by
    `T2CharStringPen(roundTolerance=0.5)` over `TransformPen`"""
    def tok(p):
        return (float(ot_round(p[0] + dx)), float(ot_round(p[1])))
    res = []
    for c in contours:
        pen_commands = []
        for elem in c.commands:
            kind_code = elem[0]
            if kind_code in ("moveTo", "lineTo"):
                pen_commands.append((kind_code, tok(elem[1])))
            elif kind_code == "curveTo":
                pen_commands.append((kind_code, tok(elem[1]), tok(elem[2]), tok(elem[3])))
            elif kind_code == "qCurveTo":
                pen_commands.append((kind_code, [tok(p) for p in elem[1]], tok(elem[2]) if elem[2] is not None else None))
            else:
                pen_commands.append(elem)
        res.append(Contour(pen_commands))
    return res


# ── polylines: curves by 16 steps ──

def polygons(contours):
    res = []
    for contour_obj in contours:
        pts = []
        pen = None
        start_point = None

        def cubic_segment(p0, a, b, c):
            for sixteenth in range(1, 17):
                t = sixteenth / 16
                u = 1 - t
                pts.append((
                    u * u * u * p0[0] + 3 * u * u * t * a[0] + 3 * u * t * t * b[0] + t * t * t * c[0],
                    u * u * u * p0[1] + 3 * u * u * t * a[1] + 3 * u * t * t * b[1] + t * t * t * c[1]))

        for command in contour_obj.commands:
            kind_code = command[0]
            if kind_code == "moveTo":
                p = command[1]
                pts.append(p)
                pen = p
                start_point = p
            elif kind_code == "lineTo":
                p = command[1]
                pts.append(p)
                pen = p
            elif kind_code == "curveTo":
                if pen is not None:
                    cubic_segment(pen, command[1], command[2], command[3])
                pen = command[3]
            elif kind_code == "qCurveTo":
                off_curve, curve_end = command[1], command[2]
                p0 = pen if pen is not None else (start_point if start_point is not None else (0.0, 0.0))
                line_segments = []
                for idx, ctrl in enumerate(off_curve):
                    if idx == len(off_curve) - 1:
                        end_point = curve_end if curve_end is not None else start_point
                    else:
                        end_point = ((ctrl[0] + off_curve[idx + 1][0]) / 2, (ctrl[1] + off_curve[idx + 1][1]) / 2)
                    if end_point is not None:
                        line_segments.append((ctrl, end_point))
                for ctrl, end_point in line_segments:
                    cubic_segment(p0,
                          (p0[0] + 2.0 / 3 * (ctrl[0] - p0[0]), p0[1] + 2.0 / 3 * (ctrl[1] - p0[1])),
                          (end_point[0] + 2.0 / 3 * (ctrl[0] - end_point[0]), end_point[1] + 2.0 / 3 * (ctrl[1] - end_point[1])),
                          end_point)
                    p0 = end_point
                pen = p0
            elif kind_code in ("closePath", "endPath"):
                if pts:
                    res.append(pts)
                    pts = []
        if pts:
            res.append(pts)
    return res


def polygon_edges(polys):
    """Polyline edges with non-empty vertical span: (low, high, ax, ay, bx, by).
    No polylines at all — None: such a glyph has no profile"""
    if not polys:
        return None
    edges_list = []
    for poly in polys:
        n = len(poly)
        for i in range(n):
            a = poly[i]
            b = poly[(i + 1) % n]
            if a[1] == b[1]:
                continue
            edges_list.append((min(a[1], b[1]), max(a[1], b[1]), a[0], a[1], b[0], b[1]))
    return edges_list


class InkProfile:
    """Ink profile: on each grid row — extreme x of the outline;
    None — no ink at this height"""
    __slots__ = ("low", "step", "left", "right")

    def __init__(self, low, step, left, right):
        self.low = low
        self.step = step
        self.left = left
        self.right = right

    @property
    def count(self):
        return len(self.left)


def ink_profile(edges, low, high, step):
    """Extract profile in the band `[low, high]`. Same answer as row-by-row
    traversal of all edges in Swift, but traversal goes by edges: row y crosses
    an edge if low ≤ y < high (same condition `(a.y <= y) != (b.y <= y)`)"""
    if not (step > 0 and high > low) or edges is None:
        return None
    num_rows = max(1, int(math.ceil((high - low) / step)))
    left_xs = [None] * num_rows
    right_xs = [None] * num_rows
    for bottom_layout, top_y, ax, ay, bx, by in edges:
        # first row whose height is not below the edge's low
        r = int(math.floor((bottom_layout - low) / step - 0.5))
        if r < 0:
            r = 0
        while r < num_rows and low + (r + 0.5) * step < bottom_layout:
            r += 1
        while r > 0 and low + (r - 1 + 0.5) * step >= bottom_layout:
            r -= 1
        while r < num_rows:
            y = low + (r + 0.5) * step
            if y >= top_y:
                break
            t = (y - ay) / (by - ay)
            x = ax + (bx - ax) * t
            lhs = left_xs[r]
            if lhs is None:
                left_xs[r] = x
                right_xs[r] = x
            else:
                if x < lhs:
                    left_xs[r] = x
                if x > right_xs[r]:
                    right_xs[r] = x
            r += 1
    return InkProfile(low, step, left_xs, right_xs)


def slant_of(italic_angle):
    """Shift in x per unit of height for italic: tangent of the rightward slant"""
    if not italic_angle:
        return 0.0
    return math.tan(math.radians(-float(italic_angle)))


def deskewed(prof, skew_offset, y0=0.0):
    """Italic profile, deskewed by the slant angle: a row at height y
    is shifted by −(y − y0)·shift. The gap between two glyphs on the same row
    does not change, the extreme points and shadows do — as in an upright outline"""
    if prof is None or not skew_offset:
        return prof
    left_xs, right_xs = [], []
    for i, (lhs, rhs) in enumerate(zip(prof.left, prof.right)):
        dx = (prof.low + (i + 0.5) * prof.step - y0) * skew_offset
        left_xs.append(None if lhs is None else lhs - dx)
        right_xs.append(None if rhs is None else rhs - dx)
    return InkProfile(prof.low, prof.step, left_xs, right_xs)
