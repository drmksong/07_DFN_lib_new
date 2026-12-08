"""Shared 2D and 3D planar polygon ear-clipping triangulation helpers.

Uses P1 exact predicates (``fractions.Fraction`` via ``_exact_predicates``) for
deterministic ear convexity and point-in-triangle tests, and supports
polygons with interior hole loops via rightmost-hole bridging.
"""

from collections.abc import Sequence
import math

import numpy as np

from rockblocks.geometry._exact_predicates import (
    ccw_exact,
    ccw_hybrid,
    segment_intersect_exact,
)


def _cross_2d(first: np.ndarray, second: np.ndarray) -> float:
    return float(first[0] * second[1] - first[1] * second[0])


def _signed_area_2d(pts: Sequence[np.ndarray]) -> float:
    count = len(pts)
    return 0.5 * sum(
        _cross_2d(pts[i], pts[(i + 1) % count])
        for i in range(count)
    )


def _same_xy(first: np.ndarray, second: np.ndarray) -> bool:
    return float(first[0]) == float(second[0]) and float(first[1]) == float(second[1])


def _ear_clip_indices(
    pts: Sequence[np.ndarray],
    loop_indices: list[int],
    area_tol: float | None = None,
    *,
    allow_bridge_duplicates: bool = False,
) -> list[tuple[int, int, int]] | None:
    """Ear-clip a CCW 2D polygon defined by ``loop_indices`` into ``pts``."""
    count = len(loop_indices)
    if count < 3:
        return None
    if count == 3:
        return [(loop_indices[0], loop_indices[1], loop_indices[2])]

    stacked = np.vstack([pts[i] for i in loop_indices])
    centered = stacked - stacked[0]
    scale = max(float(np.max(np.abs(centered))), 1e-30)
    tol = area_tol if area_tol is not None else 1e-12 * scale * scale

    remaining = list(loop_indices)
    triangles: list[tuple[int, int, int]] = []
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
                turn = ccw_hybrid(a2, b2, c2, tol)
                if allow_collinear:
                    if turn < 0:
                        continue
                elif turn <= 0:
                    continue

                contains_other = False
                for other_i in remaining:
                    if other_i in (prev_i, curr_i, next_i):
                        continue
                    p2 = pts[other_i]
                    if allow_bridge_duplicates and (
                        _same_xy(p2, a2) or _same_xy(p2, b2) or _same_xy(p2, c2)
                    ):
                        continue
                    if (
                        ccw_exact(a2, b2, p2) >= 0
                        and ccw_exact(b2, c2, p2) >= 0
                        and ccw_exact(c2, a2, p2) >= 0
                    ):
                        contains_other = True
                        break
                if contains_other:
                    continue
                triangles.append((prev_i, curr_i, next_i))
                remaining.pop(pos)
                ear_found = True
                break
            if ear_found:
                break
        if not ear_found:
            return None

    triangles.append((remaining[0], remaining[1], remaining[2]))
    return triangles


def triangulate_polygon_2d(
    points: Sequence[np.ndarray] | np.ndarray,
    area_tol: float | None = None,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None:
    """Triangulate a simple 2D polygon using exact-predicate ear clipping.

    Handles both CCW and CW input winding by ensuring CCW order internally,
    returning triangles with original 2D vertex coordinates in CCW winding.
    """
    pts = [np.asarray(pt, dtype=np.float64) for pt in points]
    count = len(pts)
    if count < 3:
        return None
    if count == 3:
        return [(pts[0], pts[1], pts[2])]

    signed_area = _signed_area_2d(pts)
    if abs(signed_area) == 0.0:
        return None
    if signed_area < 0.0:
        pts = list(reversed(pts))

    tri_indices = _ear_clip_indices(pts, list(range(count)), area_tol=area_tol)
    if tri_indices is None:
        return None
    return [(pts[i], pts[j], pts[k]) for i, j, k in tri_indices]


def _bridge_holes_2d(
    outer_pts: Sequence[np.ndarray],
    hole_loops: Sequence[Sequence[np.ndarray]],
) -> tuple[list[np.ndarray], list[int]] | None:
    """Splice CW hole loops into a CCW outer loop via mutually visible bridges."""
    outer = [np.asarray(pt, dtype=np.float64) for pt in outer_pts]
    if len(outer) < 3:
        return None
    if _signed_area_2d(outer) < 0.0:
        outer = list(reversed(outer))

    all_pts: list[np.ndarray] = list(outer)
    merged: list[int] = list(range(len(outer)))

    prepared_holes: list[list[int]] = []
    for hole in hole_loops:
        h_pts = [np.asarray(pt, dtype=np.float64) for pt in hole]
        if len(h_pts) < 3:
            return None
        if _signed_area_2d(h_pts) > 0.0:
            h_pts = list(reversed(h_pts))
        start_idx = len(all_pts)
        all_pts.extend(h_pts)
        prepared_holes.append(list(range(start_idx, start_idx + len(h_pts))))

    # Process holes from rightmost maximum-x vertex to leftmost (Eberly rule).
    def _hole_max_key(h_indices: list[int]) -> tuple[float, float]:
        best_pos = max(
            range(len(h_indices)),
            key=lambda pos: (float(all_pts[h_indices[pos]][0]), float(all_pts[h_indices[pos]][1])),
        )
        pt = all_pts[h_indices[best_pos]]
        return (float(pt[0]), float(pt[1]))

    prepared_holes.sort(key=_hole_max_key, reverse=True)

    for h_indices in prepared_holes:
        m_pos = max(
            range(len(h_indices)),
            key=lambda pos: (float(all_pts[h_indices[pos]][0]), float(all_pts[h_indices[pos]][1])),
        )
        m_idx = h_indices[m_pos]
        m_pt = all_pts[m_idx]
        mx, my = float(m_pt[0]), float(m_pt[1])

        best_t = float("inf")
        best_edge_pos = -1
        best_ix = mx
        for e_pos in range(len(merged)):
            p_idx = merged[e_pos]
            q_idx = merged[(e_pos + 1) % len(merged)]
            px, py = float(all_pts[p_idx][0]), float(all_pts[p_idx][1])
            qx, qy = float(all_pts[q_idx][0]), float(all_pts[q_idx][1])
            # Horizontal ray +x from (mx, my): edge must straddle or hit my.
            if (py > my) == (qy > my) and py != my and qy != my:
                continue
            if py == qy:
                if py != my:
                    continue
                cand_x = min(px, qx)
                if cand_x < mx:
                    cand_x = max(px, qx)
                if cand_x >= mx and (cand_x - mx) < best_t:
                    best_t = cand_x - mx
                    best_edge_pos = e_pos
                    best_ix = cand_x
                continue
            if (py <= my < qy) or (qy <= my < py):
                x_hit = px + (my - py) * (qx - px) / (qy - py)
                if x_hit >= mx - 1e-12 and (x_hit - mx) < best_t:
                    best_t = x_hit - mx
                    best_edge_pos = e_pos
                    best_ix = x_hit

        if best_edge_pos < 0:
            return None

        p_idx = merged[best_edge_pos]
        q_idx = merged[(best_edge_pos + 1) % len(merged)]
        p_pt = all_pts[p_idx]
        q_pt = all_pts[q_idx]
        v_pos = best_edge_pos if float(p_pt[0]) >= float(q_pt[0]) else (best_edge_pos + 1) % len(merged)
        v_idx = merged[v_pos]
        v_pt = all_pts[v_idx]

        # If any reflex vertex R of merged lies inside triangle (M, I, V), pick R
        # minimizing angle with +x axis (guaranteed mutually visible to M).
        i_pt = np.array([best_ix, my], dtype=np.float64)
        reflex_candidates: list[tuple[float, float, int]] = []
        if not _same_xy(i_pt, v_pt):
            tri_pts = [m_pt, i_pt, v_pt]
            if _signed_area_2d(tri_pts) < 0.0:
                tri_a, tri_b, tri_c = m_pt, v_pt, i_pt
            else:
                tri_a, tri_b, tri_c = m_pt, i_pt, v_pt
            for r_pos, r_idx in enumerate(merged):
                if r_pos == v_pos:
                    continue
                r_pt = all_pts[r_idx]
                if _same_xy(r_pt, m_pt) or _same_xy(r_pt, v_pt):
                    continue
                if (
                    ccw_exact(tri_a, tri_b, r_pt) >= 0
                    and ccw_exact(tri_b, tri_c, r_pt) >= 0
                    and ccw_exact(tri_c, tri_a, r_pt) >= 0
                ):
                    dx = float(r_pt[0]) - mx
                    dy = float(r_pt[1]) - my
                    dist2 = dx * dx + dy * dy
                    if dist2 > 0.0:
                        angle = abs(math.atan2(dy, dx))
                        reflex_candidates.append((angle, dist2, r_pos))
        if reflex_candidates:
            reflex_candidates.sort()
            v_pos = reflex_candidates[0][2]
            v_idx = merged[v_pos]
            v_pt = all_pts[v_idx]

        # Fallback visibility check across merged edges if v_pt still blocked.
        def _is_visible(cand_pos: int) -> bool:
            cand_pt = all_pts[merged[cand_pos]]
            if _same_xy(cand_pt, m_pt):
                return False
            for e_pos in range(len(merged)):
                a_i = merged[e_pos]
                b_i = merged[(e_pos + 1) % len(merged)]
                if e_pos == cand_pos or (e_pos + 1) % len(merged) == cand_pos:
                    continue
                a_p, b_p = all_pts[a_i], all_pts[b_i]
                if _same_xy(a_p, m_pt) or _same_xy(b_p, m_pt):
                    continue
                if _same_xy(a_p, cand_pt) or _same_xy(b_p, cand_pt):
                    continue
                if segment_intersect_exact(m_pt, cand_pt, a_p, b_p):
                    return False
            return True

        if not _is_visible(v_pos):
            visible_positions = sorted(
                (pos for pos in range(len(merged)) if _is_visible(pos)),
                key=lambda pos: (
                    float(np.linalg.norm(all_pts[merged[pos]] - m_pt)),
                    pos,
                ),
            )
            if not visible_positions:
                return None
            v_pos = visible_positions[0]
            v_idx = merged[v_pos]

        rotated_hole = h_indices[m_pos:] + h_indices[:m_pos]
        # Splice: ... -> V -> M -> rotated_hole[1:] -> M -> V -> ...
        splice = [v_idx, *rotated_hole, m_idx, v_idx]
        merged = merged[:v_pos] + splice + merged[v_pos + 1 :]

    return all_pts, merged


def triangulate_polygon_with_holes_2d(
    outer_points: Sequence[np.ndarray] | np.ndarray,
    hole_loops: Sequence[Sequence[np.ndarray] | np.ndarray] = (),
    area_tol: float | None = None,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None:
    """Triangulate a 2D polygon with optional interior hole loops."""
    if not hole_loops:
        return triangulate_polygon_2d(outer_points, area_tol=area_tol)

    bridged = _bridge_holes_2d(outer_points, hole_loops)
    if bridged is None:
        return None
    all_pts, merged = bridged
    tri_indices = _ear_clip_indices(
        all_pts,
        merged,
        area_tol=area_tol,
        allow_bridge_duplicates=True,
    )
    if tri_indices is None:
        return None
    return [(all_pts[i], all_pts[j], all_pts[k]) for i, j, k in tri_indices]


def _project_plane_basis(
    coord_list: Sequence[np.ndarray],
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    count = len(coord_list)
    if count < 3:
        return None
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
    return anchor, u, v


def _triangulate_polygon_3d(
    coords: Sequence[np.ndarray],
    area_tol: float | None = None,
    hole_coords_list: Sequence[Sequence[np.ndarray]] = (),
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None:
    """Project a planar 3D polygon (with optional holes) and triangulate by ear clipping."""
    coord_list = list(coords)
    count = len(coord_list)
    if count < 3:
        return None
    if count == 3 and not hole_coords_list:
        return [(coord_list[0], coord_list[1], coord_list[2])]

    basis = _project_plane_basis(coord_list)
    if basis is None:
        return None
    anchor, u, v = basis

    def _to_2d(pts3: Sequence[np.ndarray]) -> list[np.ndarray]:
        return [
            np.array(
                [float(np.dot(pt - anchor, u)), float(np.dot(pt - anchor, v))],
                dtype=np.float64,
            )
            for pt in pts3
        ]

    outer_2d = _to_2d(coord_list)
    if not hole_coords_list:
        tri_indices = _ear_clip_indices(outer_2d, list(range(count)), area_tol=area_tol)
        if tri_indices is None:
            return None
        return [(coord_list[i], coord_list[j], coord_list[k]) for i, j, k in tri_indices]

    holes_2d = [_to_2d(h) for h in hole_coords_list]
    bridged = _bridge_holes_2d(outer_2d, holes_2d)
    if bridged is None:
        return None
    all_pts_2d, merged = bridged
    all_coords_3d: list[np.ndarray] = list(coord_list)
    for h in hole_coords_list:
        all_coords_3d.extend(h)
    tri_indices = _ear_clip_indices(
        all_pts_2d,
        merged,
        area_tol=area_tol,
        allow_bridge_duplicates=True,
    )
    if tri_indices is None:
        return None
    return [
        (all_coords_3d[i], all_coords_3d[j], all_coords_3d[k])
        for i, j, k in tri_indices
    ]
