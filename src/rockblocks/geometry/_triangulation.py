"""Shared 2D and 3D planar polygon ear-clipping triangulation helpers."""

from collections.abc import Sequence

import numpy as np


def _cross_2d(first: np.ndarray, second: np.ndarray) -> float:
    return float(first[0] * second[1] - first[1] * second[0])


def triangulate_polygon_2d(
    points: Sequence[np.ndarray] | np.ndarray,
    area_tol: float | None = None,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None:
    """Triangulate a simple 2D polygon using ear clipping.

    Handles both CCW and CW input winding by ensuring CCW order internally,
    returning triangles with original 2D vertex coordinates in CCW winding.
    """
    pts = [np.asarray(pt, dtype=np.float64) for pt in points]
    count = len(pts)
    if count < 3:
        return None
    if count == 3:
        return [(pts[0], pts[1], pts[2])]

    signed_area = 0.5 * sum(
        _cross_2d(pts[i], pts[(i + 1) % count])
        for i in range(count)
    )
    if abs(signed_area) == 0.0:
        return None
    if signed_area < 0.0:
        pts = list(reversed(pts))

    stacked = np.vstack(pts)
    centered = stacked - stacked[0]
    scale = max(float(np.max(np.abs(centered))), 1e-30)
    tol = area_tol if area_tol is not None else 1e-12 * scale * scale

    remaining = list(range(count))
    triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    while len(remaining) > 3:
        ear_found = False
        for allow_collinear in (False, True):
            for pos in range(len(remaining)):
                prev_i = remaining[(pos - 1) % len(remaining)]
                curr_i = remaining[pos]
                next_i = remaining[(pos + 1) % len(remaining)]
                a2 = pts[prev_i]
                b2 = pts[curr_i]
                c2 = pts[next_i]
                cross = _cross_2d(b2 - a2, c2 - b2)
                if allow_collinear:
                    if cross < -tol:
                        continue
                elif cross <= tol:
                    continue
                contains_other = False
                for other_i in remaining:
                    if other_i in (prev_i, curr_i, next_i):
                        continue
                    p2 = pts[other_i]
                    if (
                        _cross_2d(b2 - a2, p2 - a2) >= -tol
                        and _cross_2d(c2 - b2, p2 - b2) >= -tol
                        and _cross_2d(a2 - c2, p2 - c2) >= -tol
                    ):
                        contains_other = True
                        break
                if contains_other:
                    continue
                triangles.append((pts[prev_i], pts[curr_i], pts[next_i]))
                remaining.pop(pos)
                ear_found = True
                break
            if ear_found:
                break
        if not ear_found:
            return None

    triangles.append((pts[remaining[0]], pts[remaining[1]], pts[remaining[2]]))
    return triangles


def _triangulate_polygon_3d(
    coords: Sequence[np.ndarray],
    area_tol: float | None = None,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None:
    """Project a planar 3D polygon to its Newell plane and triangulate by ear clipping."""
    coord_list = list(coords)
    count = len(coord_list)
    if count < 3:
        return None
    if count == 3:
        return [(coord_list[0], coord_list[1], coord_list[2])]

    anchor = coord_list[0]
    normal = np.zeros(3, dtype=np.float64)
    for index in range(count):
        a = coord_list[index] - anchor
        b = coord_list[(index + 1) % count] - anchor
        normal += np.cross(a, b)
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm == 0.0:
        return None
    normal = normal / normal_norm

    axes = (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    )
    best_axis = max(axes, key=lambda axis: float(np.linalg.norm(np.cross(axis, normal))))
    u = best_axis - float(np.dot(best_axis, normal)) * normal
    u = u / float(np.linalg.norm(u))
    v = np.cross(normal, u)

    pts2 = [
        np.array([float(np.dot(pt - anchor, u)), float(np.dot(pt - anchor, v))])
        for pt in coord_list
    ]
    scale = max(float(np.max(np.abs(pts2))), 1e-30)
    tol = area_tol if area_tol is not None else 1e-12 * scale * scale

    remaining = list(range(count))
    triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    while len(remaining) > 3:
        ear_found = False
        for allow_collinear in (False, True):
            for pos in range(len(remaining)):
                prev_i = remaining[(pos - 1) % len(remaining)]
                curr_i = remaining[pos]
                next_i = remaining[(pos + 1) % len(remaining)]
                a2 = pts2[prev_i]
                b2 = pts2[curr_i]
                c2 = pts2[next_i]
                cross = _cross_2d(b2 - a2, c2 - b2)
                if allow_collinear:
                    if cross < -tol:
                        continue
                elif cross <= tol:
                    continue
                contains_other = False
                for other_i in remaining:
                    if other_i in (prev_i, curr_i, next_i):
                        continue
                    p2 = pts2[other_i]
                    if (
                        _cross_2d(b2 - a2, p2 - a2) >= -tol
                        and _cross_2d(c2 - b2, p2 - b2) >= -tol
                        and _cross_2d(a2 - c2, p2 - c2) >= -tol
                    ):
                        contains_other = True
                        break
                if contains_other:
                    continue
                triangles.append((coord_list[prev_i], coord_list[curr_i], coord_list[next_i]))
                remaining.pop(pos)
                ear_found = True
                break
            if ear_found:
                break
        if not ear_found:
            return None

    triangles.append(
        (coord_list[remaining[0]], coord_list[remaining[1]], coord_list[remaining[2]])
    )
    return triangles
