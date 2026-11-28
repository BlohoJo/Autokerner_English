"""Contour measurement: Swift rounding, bounding box as in BoundsPen, ink profile"""

import os
import random
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from autokerner.geometry import (Contour, f32, ink_profile, polygon_edges, polygons,  # noqa: E402
                                    rnd, split_contours)


def profile_by_rows(polygons_list, low, high, step):
    """Profile verbatim as in the source program: each line — all edges"""
    import math
    num_rows = max(1, int(math.ceil((high - low) / step)))
    left_xs, right_xs = [None] * num_rows, [None] * num_rows
    for r in range(num_rows):
        y = low + (r + 0.5) * step
        intersections_x = []
        for rhs in polygons_list:
            for i in range(len(rhs)):
                a, b = rhs[i], rhs[(i + 1) % len(rhs)]
                if (a[1] <= y) == (b[1] <= y):
                    continue
                t = (y - a[1]) / (b[1] - a[1])
                intersections_x.append(a[0] + (b[0] - a[0]) * t)
        if intersections_x:
            left_xs[r], right_xs[r] = min(intersections_x), max(intersections_x)
    return left_xs, right_xs


def random_contour(rng):
    pts = [(rng.uniform(-50, 600), rng.uniform(-200, 900)) for _ in range(rng.randint(3, 7))]
    pen_commands = [("moveTo", pts[0])]
    for p in pts[1:]:
        if rng.random() < 0.5:
            pen_commands.append(("lineTo", p))
        else:
            pen_commands.append(("curveTo", (rng.uniform(-80, 650), rng.uniform(-250, 950)),
                            (rng.uniform(-80, 650), rng.uniform(-250, 950)), p))
    pen_commands.append(("closePath",))
    return pen_commands


class RoundingTest(unittest.TestCase):
    def test_half_away_from_zero(self):
        self.assertEqual(rnd(2.5), 3)
        self.assertEqual(rnd(-2.5), -3)
        self.assertEqual(rnd(0.49999999999999994), 0)
        self.assertEqual(rnd(-0.5), -1)
        self.assertEqual(rnd(1.4999), 1)

    def test_single_precision(self):
        self.assertEqual(f32(0.1), 0.10000000149011612)
        self.assertEqual(f32(float("inf")), float("inf"))


class BoundsTest(unittest.TestCase):
    def test_bounds_match_fonttools(self):
        try:
            from fontTools.pens.boundsPen import BoundsPen
        except ImportError:
            self.skipTest("no fontTools")
        rng = random.Random(7)
        for _ in range(300):
            pen_commands = random_contour(rng)
            pen = BoundsPen(None)
            for elem in pen_commands:
                getattr(pen, elem[0])(*elem[1:])
            self.assertEqual(Contour(pen_commands).rect, pen.bounds)

    def test_split_drops_open_tail(self):
        pen_commands = [("moveTo", (0, 0)), ("lineTo", (10, 0)), ("lineTo", (10, 10)), ("closePath",),
                   ("moveTo", (20, 0)), ("lineTo", (30, 0))]
        self.assertEqual(len(split_contours(pen_commands)), 1)


class ProfileTest(unittest.TestCase):
    def test_profile_equals_row_by_row(self):
        rng = random.Random(11)
        for _ in range(60):
            shifted_contours = [Contour(random_contour(rng)) for _ in range(rng.randint(1, 3))]
            polygons_list = polygons(shifted_contours)
            for low, high, step in ((-600.0, 1500.0, 5.0), (-0.0, 700.0, 1000 / 256),
                                    (347.5, 352.5, 5.0)):
                rhs = ink_profile(polygon_edges(polygons_list), low, high, step)
                left_xs, right_xs = profile_by_rows(polygons_list, low, high, step)
                self.assertEqual(rhs.left, left_xs)
                self.assertEqual(rhs.right, right_xs)


if __name__ == "__main__":
    unittest.main()
