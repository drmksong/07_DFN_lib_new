"""Exact geometric predicates for P1 float64 inputs.

The predicates use binary rational values from the float64 coordinates. They
resolve exact orientation, segment incidence, and plane-side relationships
without introducing snapping or a coordinate-space rewrite.
"""

from fractions import Fraction
import math
from typing import Iterable, Sequence


Point2 = tuple[float, float] | Sequence[float]
Point3 = tuple[float, float, float] | Sequence[float]


def _fraction(value: float | int) -> Fraction:
    return Fraction.from_float(float(value))


def _cross_2d_fraction(
    start: Point2,
    end: Point2,
    point: Point2,
) -> Fraction:
    ab_x = _fraction(end[0]) - _fraction(start[0])
    ab_y = _fraction(end[1]) - _fraction(start[1])
    ap_x = _fraction(point[0]) - _fraction(start[0])
    ap_y = _fraction(point[1]) - _fraction(start[1])
    return ab_x * ap_y - ab_y * ap_x


def ccw_exact(a: Point2, b: Point2, c: Point2) -> int:
    """Return -1/0/+1 for clockwise/collinear/counterclockwise C."""
    value = _cross_2d_fraction(a, b, c)
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0


def ccw_hybrid(a: Point2, b: Point2, c: Point2, epsilon: float) -> int:
    """Use float64 sign when clear, otherwise promote to exact Fraction CCW."""
    if not all(
        math.isfinite(float(value))
        for point in (a, b, c)
        for value in point
    ):
        return 0

    ab_x = float(b[0]) - float(a[0])
    ab_y = float(b[1]) - float(a[1])
    ac_x = float(c[0]) - float(a[0])
    ac_y = float(c[1]) - float(a[1])
    float_value = ab_x * ac_y - ab_y * ac_x
    coordinate_scale = max(
        1.0,
        *(abs(float(value)) for point in (a, b, c) for value in point),
    )
    cross_term_scale = max(
        abs(ab_x * ac_y) + abs(ab_y * ac_x),
        1.0,
    )
    error_bound = (
        float(epsilon) * cross_term_scale
        + 32.0 * 2.220446049250313e-16 * coordinate_scale * coordinate_scale
    )
    if abs(float_value) > error_bound:
        return 1 if float_value > 0.0 else -1
    return ccw_exact(a, b, c)


def _point_on_segment_exact(a: Point2, b: Point2, point: Point2) -> bool:
    if ccw_exact(a, b, point) != 0:
        return False
    point_x = _fraction(point[0])
    point_y = _fraction(point[1])
    a_x = _fraction(a[0])
    a_y = _fraction(a[1])
    b_x = _fraction(b[0])
    b_y = _fraction(b[1])
    return (
        min(a_x, b_x) <= point_x <= max(a_x, b_x)
        and min(a_y, b_y) <= point_y <= max(a_y, b_y)
    )


def segment_intersect_exact(a: Point2, b: Point2, c: Point2, d: Point2) -> bool:
    """Return True when two closed 2D segments share a point."""
    ab_c = ccw_exact(a, b, c)
    ab_d = ccw_exact(a, b, d)
    cd_a = ccw_exact(c, d, a)
    cd_b = ccw_exact(c, d, b)

    if ab_c == 0 and _point_on_segment_exact(a, b, c):
        return True
    if ab_d == 0 and _point_on_segment_exact(a, b, d):
        return True
    if cd_a == 0 and _point_on_segment_exact(c, d, a):
        return True
    if cd_b == 0 and _point_on_segment_exact(c, d, b):
        return True

    return ab_c * ab_d < 0 and cd_a * cd_b < 0


def point_in_polygon_exact(point: Point2, polygon: Iterable[Point2] | Sequence[Point2]) -> int:
    """Return 1 for interior, 0 for boundary, and -1 for exterior."""
    vertices = tuple(polygon)
    if len(vertices) < 3:
        return -1

    point_x = _fraction(point[0])
    point_y = _fraction(point[1])
    inside = False
    for index, start in enumerate(vertices):
        end = vertices[(index + 1) % len(vertices)]
        if _point_on_segment_exact(start, end, point):
            return 0

        start_y = _fraction(start[1])
        end_y = _fraction(end[1])
        if (start_y > point_y) == (end_y > point_y):
            continue

        start_x = _fraction(start[0])
        end_x = _fraction(end[0])
        x_cross = (
            start_x * (end_y - point_y)
            + end_x * (point_y - start_y)
        ) / (end_y - start_y)
        if x_cross > point_x:
            inside = not inside

    return 1 if inside else -1


def plane_sign_exact(point: Point3, origin: Point3, normal: Point3) -> int:
    """Return -1/0/+1 for point below/on/above the oriented plane."""
    value = Fraction(0, 1)
    for axis in range(3):
        value += (
            _fraction(point[axis]) - _fraction(origin[axis])
        ) * _fraction(normal[axis])
    if value > 0:
        return 1
    if value < 0:
        return -1
    return 0
