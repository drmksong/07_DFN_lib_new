"""Input model checks."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, Severity
from rockblocks.domain.geometry import EllipseRegion
from rockblocks.domain.source import SourceModel
from rockblocks.domain.verification import CheckResult
from rockblocks.geometry._exact_predicates import (
    point_in_polygon_exact,
    segment_intersect_exact,
)
from rockblocks.geometry._triangulation import _triangulate_polygon_3d

_UNIT_SCALES: dict[str, float] = {
    "m": 1.0,
    "mm": 1e-3,
    "cm": 1e-2,
}


def _signed_area_2d(loop: np.ndarray) -> float:
    x = loop[:, 0]
    y = loop[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _point_segment_distance_2d(
    point: np.ndarray,
    start: np.ndarray,
    end: np.ndarray,
) -> float:
    segment = end - start
    length_sq = float(np.dot(segment, segment))
    if length_sq == 0.0:
        return float(np.linalg.norm(point - start))
    t = min(max(float(np.dot(point - start, segment)) / length_sq, 0.0), 1.0)
    return float(np.linalg.norm(point - (start + t * segment)))


def _segments_intersect_2d(
    a0: np.ndarray,
    a1: np.ndarray,
    b0: np.ndarray,
    b1: np.ndarray,
    tol: float,
) -> bool:
    if (
        max(float(a0[0]), float(a1[0])) + tol < min(float(b0[0]), float(b1[0]))
        or max(float(b0[0]), float(b1[0])) + tol < min(float(a0[0]), float(a1[0]))
        or max(float(a0[1]), float(a1[1])) + tol < min(float(b0[1]), float(b1[1]))
        or max(float(b0[1]), float(b1[1])) + tol < min(float(a0[1]), float(a1[1]))
    ):
        return False
    if (
        _point_segment_distance_2d(a0, b0, b1) <= tol
        or _point_segment_distance_2d(a1, b0, b1) <= tol
        or _point_segment_distance_2d(b0, a0, a1) <= tol
        or _point_segment_distance_2d(b1, a0, a1) <= tol
    ):
        return True

    def _orient(p: np.ndarray, q: np.ndarray, r: np.ndarray) -> float:
        return float((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))

    o1 = _orient(a0, a1, b0)
    o2 = _orient(a0, a1, b1)
    o3 = _orient(b0, b1, a0)
    o4 = _orient(b0, b1, a1)
    return ((o1 > 0.0 and o2 < 0.0) or (o1 < 0.0 and o2 > 0.0)) and (
        (o3 > 0.0 and o4 < 0.0) or (o3 < 0.0 and o4 > 0.0)
    )


def _distinct_point_count_2d(loop: np.ndarray, tol: float) -> int:
    clusters: list[np.ndarray] = []
    for point in loop:
        if not any(float(np.linalg.norm(point - existing)) <= tol for existing in clusters):
            clusters.append(point)
    return len(clusters)


def check_source_model(
    source: SourceModel,
    context: RunContext | None = None,
) -> CheckResult:
    if context is not None and context.cancellation.is_cancelled:
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.INDETERMINATE,
            method="cancellation check",
            diagnostics=(
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.input_checks",
                    message="Input model check cancelled",
                ),
            ),
        )

    pos_tol = (
        context.config.tolerances.position_residual_m
        if context is not None
        else 1e-10
    )
    angle_tol = (
        context.config.tolerances.angle_rad
        if context is not None
        else 1e-10
    )
    area_tol = (
        context.config.tolerances.degenerate_area_m2
        if context is not None
        else 1e-14
    )
    vol_tol = (
        context.config.tolerances.degenerate_volume_m3
        if context is not None
        else 1e-14
    )
    allow_concave = (
        context.config.requested_capabilities.concave_polygons
        if context is not None
        else False
    )
    allow_holes = (
        context.config.requested_capabilities.faces_with_holes
        if context is not None
        else False
    )
    allow_nonmanifold = (
        context.config.requested_capabilities.nonmanifold_contacts
        if context is not None
        else False
    )
    allow_origin_shift = (
        context.config.normalization_policy.allow_origin_shift
        if context is not None
        else False
    )

    unit_scale = _UNIT_SCALES.get(source.length_unit)
    if unit_scale is None:
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="supported length unit validation",
            diagnostics=(
                Diagnostic(
                    code="INPUT_INVALID_UNIT",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message=f"Unsupported unit: {source.length_unit}",
                ),
            ),
        )

    source_objects = [*source.solid.boundary_faces, *source.joints]
    source_ids = [item.source_id for item in source_objects]
    if len(set(source_ids)) != len(source_ids):
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="source identifier uniqueness",
            diagnostics=(
                Diagnostic(
                    code="INPUT_DUPLICATE_SOURCE_ID",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message="Source IDs must be unique",
                ),
            ),
        )

    work_origin: np.ndarray | None = None
    if allow_origin_shift and source.solid.boundary_faces:
        boundary_points: list[np.ndarray] = []
        for boundary in source.solid.boundary_faces:
            region = boundary.region
            origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
            basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
            outer_uv = np.asarray(region.outer_loop_uv, dtype=np.float64)
            if (
                np.all(np.isfinite(origin))
                and np.all(np.isfinite(basis))
                and np.all(np.isfinite(outer_uv))
                and basis.shape == (3, 3)
            ):
                global_points = (
                    outer_uv * unit_scale
                ) @ basis[:, :2].T + origin * unit_scale
                if np.all(np.isfinite(global_points)):
                    boundary_points.append(global_points)

        if boundary_points:
            all_boundary_points = np.vstack(boundary_points)
            if float(np.max(np.abs(all_boundary_points))) > 1.0e4:
                minimum = np.min(all_boundary_points, axis=0)
                maximum = np.max(all_boundary_points, axis=0)
                work_origin = 0.5 * (minimum + maximum)

    boundary_polygons_3d: list[tuple[list[np.ndarray], np.ndarray, np.ndarray]] = []
    boundary_count = len(source.solid.boundary_faces)

    for index, item in enumerate(source_objects):
        region = item.region
        if isinstance(region, EllipseRegion):
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.INDETERMINATE,
                method="P0 polygon-only input profile",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="verification.input_checks",
                        message="Analytic ellipse regions are outside P0",
                    ),
                ),
            )
        if region.hole_loops_uv and (not allow_holes or index < boundary_count):
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.INDETERMINATE,
                method="no-holes input profile",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="verification.input_checks",
                        message=(
                            "Solid boundary faces with holes are outside P2"
                            if index < boundary_count
                            else "Faces with holes are outside P0"
                        ),
                    ),
                ),
            )

        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
        basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
        outer_uv = np.asarray(region.outer_loop_uv, dtype=np.float64)
        if (
            not np.all(np.isfinite(origin))
            or not np.all(np.isfinite(basis))
            or not np.all(np.isfinite(outer_uv))
        ):
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="finite input coordinate validation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_NONFINITE_COORDINATE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Input geometry contains non-finite coordinates",
                    ),
                ),
            )

        if (
            basis.shape != (3, 3)
            or not np.allclose(basis.T @ basis, np.eye(3), rtol=1e-9, atol=1e-12)
            or abs(float(np.linalg.det(basis)) - 1.0) > 1e-9
        ):
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="local frame validation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Polygon local frame must be orthonormal and right-handed",
                    ),
                ),
            )

        origin_m = origin * unit_scale
        loop_m = outer_uv * unit_scale
        global_points_m = loop_m @ basis[:, :2].T + origin_m
        if not np.all(np.isfinite(global_points_m)):
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="finite global coordinate validation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_NONFINITE_COORDINATE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Global coordinates overflow or are non-finite",
                    ),
                ),
            )
        if work_origin is not None:
            relative_points_m = global_points_m - work_origin
            coordinate_range_exceeded = (
                float(np.max(np.abs(relative_points_m))) > 1.0e4
            )
            coordinate_method = "P1 origin-shift coordinate-range validation"
            coordinate_message = (
                "After the P1 AABB work-origin shift, input coordinates "
                "exceed the supported relative-coordinate bound of 1e4 m"
            )
        else:
            coordinate_range_exceeded = (
                float(np.max(np.abs(global_points_m))) > 1.0e4
            )
            coordinate_method = "P0 coordinate-range validation"
            coordinate_message = (
                "Input coordinates exceed the P0 supported "
                "absolute-coordinate bound of 1e4 m"
            )

        if coordinate_range_exceeded:
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.INDETERMINATE,
                method=coordinate_method,
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_COORDINATE_RANGE",
                        severity=Severity.WARNING,
                        stage="verification.input_checks",
                        message=coordinate_message,
                    ),
                ),
            )

        if loop_m.ndim != 2 or loop_m.shape[0] < 3 or loop_m.shape[1] != 2:
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="polygon vertex validation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Polygon outer loop must have at least three 2D vertices",
                    ),
                ),
            )

        edge_lengths = np.linalg.norm(loop_m - np.roll(loop_m, -1, axis=0), axis=1)
        if np.any(edge_lengths <= pos_tol):
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="polygon edge length validation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Polygon loop has a zero or degenerate edge",
                    ),
                ),
            )

        if _distinct_point_count_2d(loop_m, pos_tol) < 3:
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="polygon distinct vertex validation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Polygon outer loop has fewer than three distinct vertices",
                    ),
                ),
            )

        signed_area = _signed_area_2d(loop_m)
        if abs(signed_area) <= area_tol:
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="polygon area validation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Polygon outer loop has zero or degenerate area",
                    ),
                ),
            )

        ccw_loop = loop_m[::-1].copy() if signed_area < 0.0 else loop_m
        vertex_count = ccw_loop.shape[0]
        for first in range(vertex_count):
            a0 = ccw_loop[first]
            a1 = ccw_loop[(first + 1) % vertex_count]
            for second in range(first + 2, vertex_count):
                if first == 0 and second == vertex_count - 1:
                    continue
                b0 = ccw_loop[second]
                b1 = ccw_loop[(second + 1) % vertex_count]
                if _segments_intersect_2d(a0, a1, b0, b1, pos_tol):
                    return CheckResult(
                        check_id="input.source_model",
                        status=CheckStatus.FAIL,
                        method="polygon 2D self-intersection validation",
                        diagnostics=(
                            Diagnostic(
                                code="INPUT_SELF_INTERSECTION",
                                severity=Severity.ERROR,
                                stage="verification.input_checks",
                                message="Polygon outer loop is self-intersecting",
                            ),
                        ),
                    )

        if not allow_concave or index < boundary_count:
            for v_idx in range(vertex_count):
                prev_pt = ccw_loop[(v_idx - 1) % vertex_count]
                curr_pt = ccw_loop[v_idx]
                next_pt = ccw_loop[(v_idx + 1) % vertex_count]
                e_prev = curr_pt - prev_pt
                e_next = next_pt - curr_pt
                denom = float(np.linalg.norm(e_prev) * np.linalg.norm(e_next))
                cross_z = float(e_prev[0] * e_next[1] - e_prev[1] * e_next[0])
                if cross_z / denom < -angle_tol:
                    return CheckResult(
                        check_id="input.source_model",
                        status=CheckStatus.INDETERMINATE,
                        method="polygon convexity validation",
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_GEOMETRY",
                                severity=Severity.WARNING,
                                stage="verification.input_checks",
                                message=(
                                    "Concave solid boundary faces are outside P2"
                                    if index < boundary_count
                                    else "Concave polygons are outside P0"
                                ),
                            ),
                        ),
                    )

        if region.hole_loops_uv:
            outer_tuples = tuple(tuple(float(v) for v in pt) for pt in ccw_loop)
            normalized_holes: list[np.ndarray] = []
            for hole_raw in region.hole_loops_uv:
                hole_uv = np.asarray(hole_raw, dtype=np.float64)
                if not np.all(np.isfinite(hole_uv)):
                    return CheckResult(
                        check_id="input.source_model",
                        status=CheckStatus.FAIL,
                        method="hole finite coordinate validation",
                        diagnostics=(
                            Diagnostic(
                                code="INPUT_NONFINITE_COORDINATE",
                                severity=Severity.ERROR,
                                stage="verification.input_checks",
                                message="Hole loop contains non-finite coordinates",
                            ),
                        ),
                    )
                hole_m = hole_uv * unit_scale
                if hole_m.ndim != 2 or hole_m.shape[0] < 3 or hole_m.shape[1] != 2:
                    return CheckResult(
                        check_id="input.source_model",
                        status=CheckStatus.FAIL,
                        method="hole vertex count validation",
                        diagnostics=(
                            Diagnostic(
                                code="INPUT_DEGENERATE_FACE",
                                severity=Severity.ERROR,
                                stage="verification.input_checks",
                                message="Hole loop must have at least three 2D vertices",
                            ),
                        ),
                    )
                h_edges = np.linalg.norm(hole_m - np.roll(hole_m, -1, axis=0), axis=1)
                if np.any(h_edges <= pos_tol) or _distinct_point_count_2d(hole_m, pos_tol) < 3:
                    return CheckResult(
                        check_id="input.source_model",
                        status=CheckStatus.FAIL,
                        method="hole edge validation",
                        diagnostics=(
                            Diagnostic(
                                code="INPUT_DEGENERATE_FACE",
                                severity=Severity.ERROR,
                                stage="verification.input_checks",
                                message="Hole loop has degenerate edges or vertices",
                            ),
                        ),
                    )
                h_area = _signed_area_2d(hole_m)
                if abs(h_area) <= area_tol:
                    return CheckResult(
                        check_id="input.source_model",
                        status=CheckStatus.FAIL,
                        method="hole area validation",
                        diagnostics=(
                            Diagnostic(
                                code="INPUT_DEGENERATE_FACE",
                                severity=Severity.ERROR,
                                stage="verification.input_checks",
                                message="Hole loop has zero or degenerate area",
                            ),
                        ),
                    )
                cw_hole = hole_m[::-1].copy() if h_area > 0.0 else hole_m
                h_count = cw_hole.shape[0]
                for first in range(h_count):
                    a0, a1 = cw_hole[first], cw_hole[(first + 1) % h_count]
                    for second in range(first + 2, h_count):
                        if first == 0 and second == h_count - 1:
                            continue
                        b0, b1 = cw_hole[second], cw_hole[(second + 1) % h_count]
                        if _segments_intersect_2d(a0, a1, b0, b1, pos_tol):
                            return CheckResult(
                                check_id="input.source_model",
                                status=CheckStatus.FAIL,
                                method="hole self-intersection validation",
                                diagnostics=(
                                    Diagnostic(
                                        code="INPUT_SELF_INTERSECTION",
                                        severity=Severity.ERROR,
                                        stage="verification.input_checks",
                                        message="Hole loop is self-intersecting",
                                    ),
                                ),
                            )
                # Strict containment inside outer loop (edge-sharing -> FAILED, pinch -> nonmanifold).
                for pt in cw_hole:
                    loc = point_in_polygon_exact((float(pt[0]), float(pt[1])), outer_tuples)
                    if loc < 0:
                        return CheckResult(
                            check_id="input.source_model",
                            status=CheckStatus.FAIL,
                            method="hole containment validation",
                            diagnostics=(
                                Diagnostic(
                                    code="INPUT_SELF_INTERSECTION",
                                    severity=Severity.ERROR,
                                    stage="verification.input_checks",
                                    message="Hole loop extends outside outer polygon loop",
                                ),
                            ),
                        )
                    if loc == 0 and not allow_nonmanifold:
                        return CheckResult(
                            check_id="input.source_model",
                            status=CheckStatus.FAIL,
                            method="hole boundary contact validation",
                            diagnostics=(
                                Diagnostic(
                                    code="INPUT_SELF_INTERSECTION",
                                    severity=Severity.ERROR,
                                    stage="verification.input_checks",
                                    message="Hole loop touches outer loop boundary",
                                ),
                            ),
                        )
                for h_idx in range(h_count):
                    ha, hb = cw_hole[h_idx], cw_hole[(h_idx + 1) % h_count]
                    for o_idx in range(vertex_count):
                        oa, ob = ccw_loop[o_idx], ccw_loop[(o_idx + 1) % vertex_count]
                        if segment_intersect_exact(tuple(ha), tuple(hb), tuple(oa), tuple(ob)):
                            # Shared edge or crossing -> always FAIL (Q2-B).
                            mid = 0.5 * (ha + hb)
                            if point_in_polygon_exact((float(mid[0]), float(mid[1])), outer_tuples) <= 0:
                                return CheckResult(
                                    check_id="input.source_model",
                                    status=CheckStatus.FAIL,
                                    method="hole-outer boundary intersection validation",
                                    diagnostics=(
                                        Diagnostic(
                                            code="INPUT_SELF_INTERSECTION",
                                            severity=Severity.ERROR,
                                            stage="verification.input_checks",
                                            message="Hole edge intersects or shares outer boundary",
                                        ),
                                    ),
                                )
                            if not allow_nonmanifold:
                                return CheckResult(
                                    check_id="input.source_model",
                                    status=CheckStatus.FAIL,
                                    method="hole-outer contact validation",
                                    diagnostics=(
                                        Diagnostic(
                                            code="INPUT_SELF_INTERSECTION",
                                            severity=Severity.ERROR,
                                            stage="verification.input_checks",
                                            message="Hole touches outer boundary",
                                        ),
                                    ),
                                )
                for prev_hole in normalized_holes:
                    prev_tuples = tuple(tuple(float(v) for v in pt) for pt in prev_hole)
                    if any(
                        point_in_polygon_exact((float(pt[0]), float(pt[1])), prev_tuples) > 0
                        for pt in cw_hole
                    ) or any(
                        point_in_polygon_exact(
                            (float(pt[0]), float(pt[1])),
                            tuple(tuple(float(v) for v in p) for p in cw_hole),
                        ) > 0
                        for pt in prev_hole
                    ):
                        return CheckResult(
                            check_id="input.source_model",
                            status=CheckStatus.FAIL,
                            method="hole disjointness validation",
                            diagnostics=(
                                Diagnostic(
                                    code="INPUT_SELF_INTERSECTION",
                                    severity=Severity.ERROR,
                                    stage="verification.input_checks",
                                    message="Hole loops must not overlap or nest",
                                ),
                            ),
                        )
                    p_count = prev_hole.shape[0]
                    for h_idx in range(h_count):
                        ha, hb = cw_hole[h_idx], cw_hole[(h_idx + 1) % h_count]
                        for p_idx in range(p_count):
                            pa, pb = prev_hole[p_idx], prev_hole[(p_idx + 1) % p_count]
                            if segment_intersect_exact(tuple(ha), tuple(hb), tuple(pa), tuple(pb)):
                                return CheckResult(
                                    check_id="input.source_model",
                                    status=CheckStatus.FAIL,
                                    method="hole-hole intersection validation",
                                    diagnostics=(
                                        Diagnostic(
                                            code="INPUT_SELF_INTERSECTION",
                                            severity=Severity.ERROR,
                                            stage="verification.input_checks",
                                            message="Hole loops must not intersect",
                                        ),
                                    ),
                                )
                normalized_holes.append(cw_hole)

        if index < boundary_count:
            pts_3d = [
                ccw_loop[v_idx, 0] * basis[:, 0]
                + ccw_loop[v_idx, 1] * basis[:, 1]
                + origin_m
                for v_idx in range(vertex_count)
            ]
            centroid_3d = np.mean(np.vstack(pts_3d), axis=0)
            boundary_polygons_3d.append((pts_3d, basis[:, 2].copy(), centroid_3d))

    if boundary_count < 4:
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="rock solid boundary closure",
            diagnostics=(
                Diagnostic(
                    code="INPUT_OPEN_BOUNDARY",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message="Source solid requires at least four boundary faces to enclose a volume",
                ),
            ),
        )

    cluster_tol = max(10.0 * pos_tol, 1e-12)
    canonical_vertices: list[np.ndarray] = []

    def _vertex_index(point: np.ndarray) -> int:
        for idx, existing in enumerate(canonical_vertices):
            if float(np.linalg.norm(point - existing)) <= cluster_tol:
                return idx
        canonical_vertices.append(point)
        return len(canonical_vertices) - 1

    edge_uses: dict[tuple[int, int], int] = {}
    edge_balance: dict[tuple[int, int], int] = {}
    all_triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []

    for pts_3d, _normal, _centroid in boundary_polygons_3d:
        face_v_indices = [_vertex_index(pt) for pt in pts_3d]
        for i in range(len(face_v_indices)):
            u = face_v_indices[i]
            v = face_v_indices[(i + 1) % len(face_v_indices)]
            if u == v:
                return CheckResult(
                    check_id="input.source_model",
                    status=CheckStatus.FAIL,
                    method="rock solid boundary edge validation",
                    diagnostics=(
                        Diagnostic(
                            code="INPUT_DEGENERATE_FACE",
                            severity=Severity.ERROR,
                            stage="verification.input_checks",
                            message="Boundary face collapses to a degenerate edge",
                        ),
                    ),
                )
            key = (u, v) if u < v else (v, u)
            edge_uses[key] = edge_uses.get(key, 0) + 1
            edge_balance[key] = edge_balance.get(key, 0) + (1 if u < v else -1)
        tris = _triangulate_polygon_3d(pts_3d, area_tol=area_tol)
        if not tris:
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.FAIL,
                method="rock solid boundary triangulation",
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="verification.input_checks",
                        message="Boundary face could not be triangulated cleanly",
                    ),
                ),
            )
        all_triangles.extend(tris)

    if (
        not edge_uses
        or any(count != 2 for count in edge_uses.values())
        or any(balance != 0 for balance in edge_balance.values())
    ):
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="rock solid boundary closure and orientation consistency",
            diagnostics=(
                Diagnostic(
                    code="INPUT_OPEN_BOUNDARY",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message="Source solid boundary faces do not form a closed oriented manifold shell",
                ),
            ),
        )

    vol_ref = all_triangles[0][0]
    signed_volume = 0.0
    for first, second, third in all_triangles:
        signed_volume += (
            float(
                np.dot(
                    first - vol_ref,
                    np.cross(second - vol_ref, third - vol_ref),
                )
            )
            / 6.0
        )
    if abs(signed_volume) <= vol_tol:
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="rock solid volume validation",
            diagnostics=(
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message="Source solid encloses zero or degenerate volume",
                ),
            ),
        )

    if not allow_concave:
        norm_sign = 1.0 if signed_volume > 0.0 else -1.0
        stacked_verts = np.vstack(canonical_vertices)
        bbox_extent = float(np.max(np.ptp(stacked_verts, axis=0)))
        conv_tol = max(10.0 * pos_tol, 1e-12 * max(bbox_extent, 1.0))
        for _pts, raw_normal, face_centroid in boundary_polygons_3d:
            outward = norm_sign * raw_normal
            for vertex_xyz in canonical_vertices:
                if float(np.dot(outward, vertex_xyz - face_centroid)) > conv_tol:
                    return CheckResult(
                        check_id="input.source_model",
                        status=CheckStatus.INDETERMINATE,
                        method="P0 rock solid convexity validation",
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_GEOMETRY",
                                severity=Severity.WARNING,
                                stage="verification.input_checks",
                                message="Concave source solids are outside P0",
                            ),
                        ),
                    )

    return CheckResult(
        check_id="input.source_model",
        status=CheckStatus.PASS,
        method="P0 source unit, identifier, polygon, closure, convexity, and volume checks",
    )
