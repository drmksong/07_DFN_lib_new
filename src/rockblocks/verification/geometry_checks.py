"""Geometry checks."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, OperationStatus, Severity
from rockblocks.domain.verification import CheckResult
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry._triangulation import _triangulate_polygon_3d
from rockblocks.geometry.backend.mlx_ops import (
    batch_aabb_overlap_pairs,
    mlx_availability,
)
from rockblocks.geometry.backend.protocol import GeometryBackend


def _point_segment_distance_3d(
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


def _newell_unit_normal(points: list[np.ndarray]) -> np.ndarray | None:
    anchor = points[0]
    normal = np.zeros(3, dtype=np.float64)
    count = len(points)
    for index in range(count):
        a = points[index] - anchor
        b = points[(index + 1) % count] - anchor
        normal += np.cross(a, b)
    norm = float(np.linalg.norm(normal))
    if norm == 0.0:
        return None
    return normal / norm


def _clip_polygon_2d(
    subject: list[np.ndarray],
    clip: list[np.ndarray],
) -> list[np.ndarray]:
    output = list(subject)
    count = len(clip)
    for idx in range(count):
        if not output:
            return []
        a = clip[idx]
        b = clip[(idx + 1) % count]
        edge = b - a

        def _inside(pt: np.ndarray) -> float:
            return float(edge[0] * (pt[1] - a[1]) - edge[1] * (pt[0] - a[0]))

        def _intersect(p: np.ndarray, q: np.ndarray) -> np.ndarray:
            dp = q - p
            denom = float(edge[0] * dp[1] - edge[1] * dp[0])
            if abs(denom) <= 1e-30:
                return q
            t = float(edge[0] * (a[1] - p[1]) - edge[1] * (a[0] - p[0])) / denom
            return p + t * dp

        next_output: list[np.ndarray] = []
        s = output[-1]
        s_val = _inside(s)
        for e in output:
            e_val = _inside(e)
            if e_val >= 0.0:
                if s_val < 0.0:
                    next_output.append(_intersect(s, e))
                next_output.append(e)
            elif s_val >= 0.0:
                next_output.append(_intersect(s, e))
            s = e
            s_val = e_val
        output = next_output
    return output


def _area_2d(pts: list[np.ndarray]) -> float:
    if len(pts) < 3:
        return 0.0
    total = 0.0
    for i in range(len(pts)):
        p = pts[i]
        q = pts[(i + 1) % len(pts)]
        total += float(p[0] * q[1] - q[0] * p[1])
    return 0.5 * total


def _tri_plane_interval(
    tri: tuple[np.ndarray, np.ndarray, np.ndarray],
    other_origin: np.ndarray,
    other_normal: np.ndarray,
    line_origin: np.ndarray,
    line_dir: np.ndarray,
    pos_tol: float,
) -> tuple[float, float] | None:
    dists = [float(np.dot(other_normal, pt - other_origin)) for pt in tri]
    band = 10.0 * pos_tol
    if min(dists) > band or max(dists) < -band:
        return None
    hits: list[np.ndarray] = []
    for i in range(3):
        p = tri[i]
        q = tri[(i + 1) % 3]
        sp = dists[i]
        sq = dists[(i + 1) % 3]
        if abs(sp) <= band:
            hits.append(p)
        if (sp > band and sq < -band) or (sp < -band and sq > band):
            t = sp / (sp - sq)
            hits.append(p + t * (q - p))
        elif abs(sp) <= band and abs(sq) <= band:
            hits.append(q)
        elif (abs(sp) <= band and abs(sq) > band) or (abs(sq) <= band and abs(sp) > band):
            if abs(sq) <= band:
                hits.append(q)
    if not hits:
        return None
    params = [float(np.dot(pt - line_origin, line_dir)) for pt in hits]
    return min(params), max(params)


def _point_on_face_boundary(
    point: np.ndarray,
    face_segments: list[tuple[np.ndarray, np.ndarray]],
    tol: float,
) -> bool:
    return any(
        _point_segment_distance_3d(point, seg_a, seg_b) <= tol
        for seg_a, seg_b in face_segments
    )


def _triangles_intersect_detail(
    first: tuple[np.ndarray, np.ndarray, np.ndarray],
    second: tuple[np.ndarray, np.ndarray, np.ndarray],
    first_segments: list[tuple[np.ndarray, np.ndarray]],
    second_segments: list[tuple[np.ndarray, np.ndarray]],
    *,
    pos_tol: float,
    area_tol: float,
    angle_tol: float,
) -> bool:
    n1_raw = np.cross(first[1] - first[0], first[2] - first[0])
    n2_raw = np.cross(second[1] - second[0], second[2] - second[0])
    n1_norm = float(np.linalg.norm(n1_raw))
    n2_norm = float(np.linalg.norm(n2_raw))
    if n1_norm <= 2.0 * area_tol or n2_norm <= 2.0 * area_tol:
        return False
    n1 = n1_raw / n1_norm
    n2 = n2_raw / n2_norm

    cross = np.cross(n1, n2)
    cross_norm = float(np.linalg.norm(cross))
    coplanar_angle_tol = max(angle_tol, 1e-9)

    if cross_norm <= coplanar_angle_tol:
        max_plane_dist = max(
            abs(float(np.dot(n1, pt - first[0]))) for pt in second
        )
        if max_plane_dist > 10.0 * pos_tol:
            return False
        axes = (
            np.array([1.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0]),
            np.array([0.0, 0.0, 1.0]),
        )
        best_axis = max(axes, key=lambda ax: float(np.linalg.norm(np.cross(ax, n1))))
        u = best_axis - float(np.dot(best_axis, n1)) * n1
        u /= float(np.linalg.norm(u))
        v = np.cross(n1, u)
        origin = first[0]
        tri1_2d = [
            np.array([float(np.dot(pt - origin, u)), float(np.dot(pt - origin, v))])
            for pt in first
        ]
        tri2_2d = [
            np.array([float(np.dot(pt - origin, u)), float(np.dot(pt - origin, v))])
            for pt in second
        ]
        if _area_2d(tri1_2d) < 0.0:
            tri1_2d.reverse()
        if _area_2d(tri2_2d) < 0.0:
            tri2_2d.reverse()
        clipped = _clip_polygon_2d(tri1_2d, tri2_2d)
        return abs(_area_2d(clipped)) > area_tol

    line_dir = cross / cross_norm
    # Solve point on intersection line L nearest origin of first triangle
    mat = np.vstack((n1, n2, line_dir))
    rhs = np.array(
        [
            float(np.dot(n1, first[0])),
            float(np.dot(n2, second[0])),
            float(np.dot(line_dir, first[0])),
        ],
        dtype=float,
    )
    try:
        line_origin = np.linalg.solve(mat, rhs)
    except np.linalg.LinAlgError:
        return False

    iv1 = _tri_plane_interval(first, second[0], n2, line_origin, line_dir, pos_tol)
    if iv1 is None:
        return False
    iv2 = _tri_plane_interval(second, first[0], n1, line_origin, line_dir, pos_tol)
    if iv2 is None:
        return False

    lo = max(iv1[0], iv2[0])
    hi = min(iv1[1], iv2[1])
    if hi - lo <= 10.0 * pos_tol:
        return False

    # Allow intersections ONLY when the entire segment lies on a shared boundary edge of BOTH faces
    edge_band = max(10.0 * pos_tol, 1e-12)
    for frac in (0.25, 0.5, 0.75):
        sample_pt = line_origin + (lo + frac * (hi - lo)) * line_dir
        on_first = _point_on_face_boundary(sample_pt, first_segments, edge_band)
        on_second = _point_on_face_boundary(sample_pt, second_segments, edge_band)
        if not (on_first and on_second):
            return True
    return False


def check_geometric_incidence(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return CheckResult(
            check_id="geometry.incidence",
            status=CheckStatus.INDETERMINATE,
            method="cancellation check",
            diagnostics=(
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.geometry_checks",
                    message="Geometric incidence check cancelled",
                ),
            ),
        )
    if (
        system.model_revision != working.model_revision
        or system.arrangement.model_revision != system.model_revision
        or system.arrangement.network.model_revision != system.model_revision
        or system.arrangement.network.vertices.model_revision != system.model_revision
    ):
        return CheckResult(
            check_id="geometry.incidence",
            status=CheckStatus.FAIL,
            method="revision consistency",
            diagnostics=(
                Diagnostic(
                    code="REVISION_MISMATCH",
                    severity=Severity.ERROR,
                    stage="verification.geometry_checks",
                    message="Candidate, arrangement, network, or working revisions differ",
                ),
            ),
        )

    pos_tol = context.config.tolerances.position_residual_m
    area_tol = context.config.tolerances.degenerate_area_m2
    vertices: dict = {}
    for vertex in system.arrangement.network.vertices.vertices:
        if not np.all(np.isfinite(vertex.xyz)):
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.FAIL,
                method="vertex coordinate validation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Vertex contains non-finite coordinates",
                    ),
                ),
            )
        vertices[vertex.vertex_id] = vertex.xyz

    edge_by_id = {}
    for edge in system.arrangement.network.edges:
        edge_by_id[edge.edge_id] = edge
        if (
            edge.start_vertex_id == edge.end_vertex_id
            or edge.start_vertex_id not in vertices
            or edge.end_vertex_id not in vertices
            or float(
                np.linalg.norm(
                    vertices[edge.end_vertex_id] - vertices[edge.start_vertex_id]
                )
            ) <= pos_tol
        ):
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.FAIL,
                method="edge endpoint and length validation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Edge has invalid or degenerate endpoint references",
                    ),
                ),
            )

    working_surfaces = {
        int(surface.surface_id): surface
        for surface in working.surfaces
    }

    for face in system.arrangement.faces:
        if face.inner_loops and not context.config.requested_capabilities.faces_with_holes:
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.INDETERMINATE,
                method="P0 no-holes face loop check",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="verification.geometry_checks",
                        message="Face inner hole loops are outside P0",
                    ),
                ),
            )

        edge_ids = face.outer_loop.edge_ids
        if len(edge_ids) < 3:
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.FAIL,
                method="face edge reference validation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face has fewer than three boundary edges",
                    ),
                ),
            )

        loop_edges = []
        for edge_id in edge_ids:
            edge = edge_by_id.get(edge_id)
            if edge is None:
                return CheckResult(
                    check_id="geometry.incidence",
                    status=CheckStatus.FAIL,
                    method="face edge existence check",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message=f"Face references unknown EdgeId {int(edge_id)}",
                        ),
                    ),
                )
            loop_edges.append(edge)

        for idx in range(len(loop_edges)):
            next_idx = (idx + 1) % len(loop_edges)
            if loop_edges[idx].end_vertex_id != loop_edges[next_idx].start_vertex_id:
                return CheckResult(
                    check_id="geometry.incidence",
                    status=CheckStatus.FAIL,
                    method="face boundary loop chaining",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message=f"Face {int(face.face_id)} boundary loop is not chained",
                        ),
                    ),
                )

        polygon = [vertices[edge.start_vertex_id] for edge in loop_edges]
        face_normal = _newell_unit_normal(polygon)
        if face_normal is None:
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.FAIL,
                method="face coplanarity check",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message=f"Face {int(face.face_id)} has degenerate area/normal",
                    ),
                ),
            )

        anchor = polygon[0]
        if any(abs(float(np.dot(pt - anchor, face_normal))) > 10.0 * pos_tol for pt in polygon):
            return CheckResult(
                check_id="geometry.incidence",
                status=CheckStatus.FAIL,
                method="face coplanarity residual check",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message=f"Face {int(face.face_id)} vertices deviate from a single plane",
                    ),
                ),
            )

        for inner_loop in face.inner_loops:
            if len(inner_loop.edge_ids) < 3:
                return CheckResult(
                    check_id="geometry.incidence",
                    status=CheckStatus.FAIL,
                    method="inner hole loop edge count check",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message=f"Face {int(face.face_id)} inner loop has fewer than three edges",
                        ),
                    ),
                )
            inner_edges = []
            for eid in inner_loop.edge_ids:
                edge = edge_by_id.get(eid)
                if edge is None:
                    return CheckResult(
                        check_id="geometry.incidence",
                        status=CheckStatus.FAIL,
                        method="inner hole loop edge existence check",
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="verification.geometry_checks",
                                message=f"Face {int(face.face_id)} inner loop references unknown EdgeId {int(eid)}",
                            ),
                        ),
                    )
                inner_edges.append(edge)
            for idx in range(len(inner_edges)):
                next_idx = (idx + 1) % len(inner_edges)
                if inner_edges[idx].end_vertex_id != inner_edges[next_idx].start_vertex_id:
                    return CheckResult(
                        check_id="geometry.incidence",
                        status=CheckStatus.FAIL,
                        method="inner hole loop chaining",
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="verification.geometry_checks",
                                message=f"Face {int(face.face_id)} inner loop is not chained",
                            ),
                        ),
                    )
            if any(
                abs(float(np.dot(vertices[e.start_vertex_id] - anchor, face_normal)))
                > 10.0 * pos_tol
                for e in inner_edges
            ):
                return CheckResult(
                    check_id="geometry.incidence",
                    status=CheckStatus.FAIL,
                    method="inner hole loop coplanarity check",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message=f"Face {int(face.face_id)} inner loop deviates from face plane",
                        ),
                    ),
                )

        if working_surfaces:
            if not face.support_surface_ids:
                return CheckResult(
                    check_id="geometry.incidence",
                    status=CheckStatus.FAIL,
                    method="face support surface linkage",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message=f"Face {int(face.face_id)} lacks support_surface_ids",
                        ),
                    ),
                )
            for sid in face.support_surface_ids:
                surface = working_surfaces.get(int(sid))
                if surface is None:
                    return CheckResult(
                        check_id="geometry.incidence",
                        status=CheckStatus.FAIL,
                        method="face support surface lookup",
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="verification.geometry_checks",
                                message=f"Face references unknown cutting surface {int(sid)}",
                            ),
                        ),
                    )
                surf_origin = surface.region.frame.origin_xyz
                surf_normal = surface.region.frame.basis_xyz[:, 2]
                for pt in polygon:
                    if abs(float(np.dot(pt - surf_origin, surf_normal))) > 10.0 * pos_tol:
                        return CheckResult(
                            check_id="geometry.incidence",
                            status=CheckStatus.FAIL,
                            method="vertex-to-support-plane residual",
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="verification.geometry_checks",
                                    message=(
                                        f"Vertex of face {int(face.face_id)} lies off "
                                        f"support surface {int(sid)}"
                                    ),
                                ),
                            ),
                        )
                    in_surf = backend.point_in_surface(pt, surface.region)
                    if in_surf.status in (OperationStatus.UNCERTAIN, OperationStatus.UNSUPPORTED):
                        return CheckResult(
                            check_id="geometry.incidence",
                            status=CheckStatus.INDETERMINATE,
                            method="point_in_surface support region check",
                            diagnostics=in_surf.diagnostics,
                        )
                    if not in_surf.is_success or in_surf.value is None or in_surf.value < 0:
                        return CheckResult(
                            check_id="geometry.incidence",
                            status=CheckStatus.FAIL,
                            method="face vertex containment in finite support polygon",
                            diagnostics=(
                                in_surf.diagnostics
                                or (
                                    Diagnostic(
                                        code="INVALID_EDGE_INCIDENCE",
                                        severity=Severity.ERROR,
                                        stage="verification.geometry_checks",
                                        message=(
                                            f"Vertex of face {int(face.face_id)} falls "
                                            f"outside finite support surface {int(sid)}"
                                        ),
                                    ),
                                )
                            ),
                        )

        _ = area_tol

    return CheckResult(
        check_id="geometry.incidence",
        status=CheckStatus.PASS,
        method="P0 loop chaining, coplanarity, vertex-to-plane, and finite support containment",
    )


def check_self_intersections(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    del backend
    if context.cancellation.is_cancelled:
        return CheckResult(
            check_id="geometry.self_intersections",
            status=CheckStatus.INDETERMINATE,
            method="cancellation check",
            diagnostics=(
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.geometry_checks",
                    message="Self-intersection check cancelled",
                ),
            ),
        )

    pos_tol = context.config.tolerances.position_residual_m
    area_tol = context.config.tolerances.degenerate_area_m2
    angle_tol = context.config.tolerances.angle_rad

    vertices = {
        vertex.vertex_id: vertex.xyz
        for vertex in system.arrangement.network.vertices.vertices
    }
    edges = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }

    triangles_by_face: dict[int, list[tuple[np.ndarray, np.ndarray, np.ndarray]]] = {}
    tri_bounds_by_face: dict[
        int,
        list[tuple[np.ndarray, np.ndarray]],
    ] = {}
    segments_by_face: dict[int, list[tuple[np.ndarray, np.ndarray]]] = {}
    bounds_by_face: dict[int, tuple[np.ndarray, np.ndarray]] = {}

    for face in system.arrangement.faces:
        edge_ids = list(face.outer_loop.edge_ids)
        if len(edge_ids) < 3:
            return CheckResult(
                check_id="geometry.self_intersections",
                status=CheckStatus.FAIL,
                method="face loop length check",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face loop has fewer than three edges",
                    ),
                ),
            )
        if len(set(edge_ids)) != len(edge_ids):
            return CheckResult(
                check_id="geometry.self_intersections",
                status=CheckStatus.FAIL,
                method="face loop repeated-edge detection",
                diagnostics=(
                    Diagnostic(
                        code="SELF_INTERSECTION",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face loop repeats an edge",
                    ),
                ),
            )

        edge_id_set = set(edge_ids)
        polygon: list[np.ndarray] = []
        face_segments: list[tuple[np.ndarray, np.ndarray]] = []
        start_vids = []
        loop_edges = []
        for edge_id in edge_ids:
            edge = edges.get(edge_id)
            if edge is None:
                return CheckResult(
                    check_id="geometry.self_intersections",
                    status=CheckStatus.FAIL,
                    method="face edge existence check",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message=f"Face references unknown EdgeId {int(edge_id)}",
                        ),
                    ),
                )
            if edge.reverse_edge_id in edge_id_set:
                return CheckResult(
                    check_id="geometry.self_intersections",
                    status=CheckStatus.FAIL,
                    method="face slit edge detection",
                    diagnostics=(
                        Diagnostic(
                            code="SELF_INTERSECTION",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message="Face loop contains both an edge and its reverse",
                        ),
                    ),
                )
            start_pt = vertices.get(edge.start_vertex_id)
            end_pt = vertices.get(edge.end_vertex_id)
            if start_pt is None or end_pt is None:
                return CheckResult(
                    check_id="geometry.self_intersections",
                    status=CheckStatus.FAIL,
                    method="face vertex existence check",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message="Edge references unknown vertex",
                        ),
                    ),
                )
            loop_edges.append(edge)
            polygon.append(start_pt)
            face_segments.append((start_pt, end_pt))
            start_vids.append(int(edge.start_vertex_id))

        for idx in range(len(loop_edges)):
            if loop_edges[idx].end_vertex_id != loop_edges[(idx + 1) % len(loop_edges)].start_vertex_id:
                return CheckResult(
                    check_id="geometry.self_intersections",
                    status=CheckStatus.FAIL,
                    method="face boundary chaining",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.geometry_checks",
                            message="Face boundary edges are not chained",
                        ),
                    ),
                )

        if len(set(start_vids)) != len(start_vids):
            return CheckResult(
                check_id="geometry.self_intersections",
                status=CheckStatus.FAIL,
                method="face loop repeated-vertex detection",
                diagnostics=(
                    Diagnostic(
                        code="SELF_INTERSECTION",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face loop visits a vertex more than once",
                    ),
                ),
            )

        normal = _newell_unit_normal(polygon)
        if normal is None:
            return CheckResult(
                check_id="geometry.self_intersections",
                status=CheckStatus.FAIL,
                method="face non-zero normal check",
                diagnostics=(
                    Diagnostic(
                        code="SELF_INTERSECTION",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face loop has zero normal / degenerate area",
                    ),
                ),
            )
        axes = (
            np.array([1.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0]),
            np.array([0.0, 0.0, 1.0]),
        )
        best_axis = max(axes, key=lambda ax: float(np.linalg.norm(np.cross(ax, normal))))
        u = best_axis - float(np.dot(best_axis, normal)) * normal
        u /= float(np.linalg.norm(u))
        v = np.cross(normal, u)
        anchor = polygon[0]
        pts2 = [
            np.array([float(np.dot(pt - anchor, u)), float(np.dot(pt - anchor, v))])
            for pt in polygon
        ]
        n_pts = len(pts2)
        for first in range(n_pts):
            for second in range(first + 2, n_pts):
                if first == 0 and second == n_pts - 1:
                    continue
                if _segments_intersect_2d(
                    pts2[first],
                    pts2[(first + 1) % n_pts],
                    pts2[second],
                    pts2[(second + 1) % n_pts],
                    pos_tol,
                ):
                    return CheckResult(
                        check_id="geometry.self_intersections",
                        status=CheckStatus.FAIL,
                        method="2D single-face loop self-intersection check",
                        diagnostics=(
                            Diagnostic(
                                code="SELF_INTERSECTION",
                                severity=Severity.ERROR,
                                stage="verification.geometry_checks",
                                message="Face outer loop has self-intersecting edges",
                            ),
                        ),
                    )

        holes: list[list[np.ndarray]] = []
        for inner_loop in face.inner_loops:
            hole_pts: list[np.ndarray] = []
            for edge_id in inner_loop.edge_ids:
                edge = edges.get(edge_id)
                if edge is None:
                    continue
                start_pt = vertices.get(edge.start_vertex_id)
                end_pt = vertices.get(edge.end_vertex_id)
                if start_pt is None or end_pt is None:
                    continue
                hole_pts.append(start_pt)
                face_segments.append((start_pt, end_pt))
            if len(hole_pts) >= 3:
                holes.append(hole_pts)

        triangles = _triangulate_polygon_3d(
            polygon,
            hole_coords_list=holes,
            area_tol=area_tol,
        )
        if not triangles:
            return CheckResult(
                check_id="geometry.self_intersections",
                status=CheckStatus.FAIL,
                method="face ear-clipping triangulation",
                diagnostics=(
                    Diagnostic(
                        code="SELF_INTERSECTION",
                        severity=Severity.ERROR,
                        stage="verification.geometry_checks",
                        message="Face loop could not be triangulated cleanly",
                    ),
                ),
            )
        fid = int(face.face_id)
        triangles_by_face[fid] = triangles
        tri_bounds_by_face[fid] = [
            (
                np.min(np.vstack(triangle), axis=0),
                np.max(np.vstack(triangle), axis=0),
            )
            for triangle in triangles
        ]
        segments_by_face[fid] = face_segments
        stacked = np.vstack(polygon)
        bounds_by_face[fid] = (np.min(stacked, axis=0), np.max(stacked, axis=0))

    margin = max(10.0 * pos_tol, 1e-12)
    face_ids = sorted(
        triangles_by_face,
        key=lambda fid: float(bounds_by_face[fid][0][0]),
    )
    face_pair_ids: list[tuple[int, int]]
    if mlx_availability():
        face_mins = np.vstack([bounds_by_face[fid][0] for fid in face_ids])
        face_maxs = np.vstack([bounds_by_face[fid][1] for fid in face_ids])
        face_pair_indices = batch_aabb_overlap_pairs(
            face_mins,
            face_maxs,
            margin=max(1e-4, margin),
        )
        face_pair_ids = [
            (face_ids[first], face_ids[second])
            for first, second in face_pair_indices
        ]
    else:
        face_pair_ids = []
        for first_index, first_id in enumerate(face_ids):
            min_a, max_a = bounds_by_face[first_id]
            max_a_x = float(max_a[0]) + margin
            for second_id in face_ids[first_index + 1 :]:
                min_b, max_b = bounds_by_face[second_id]
                if float(min_b[0]) > max_a_x:
                    break
                if np.any(max_a + margin < min_b) or np.any(max_b + margin < min_a):
                    continue
                face_pair_ids.append((first_id, second_id))

    for first_id, second_id in face_pair_ids:
        min_a, max_a = bounds_by_face[first_id]
        min_b, max_b = bounds_by_face[second_id]
        if np.any(max_a + margin < min_b) or np.any(max_b + margin < min_a):
            continue
        segs_a = segments_by_face[first_id]
        tris_a = triangles_by_face[first_id]
        segs_b = segments_by_face[second_id]
        tris_b = triangles_by_face[second_id]
        tri_bounds_a = tri_bounds_by_face[first_id]
        tri_bounds_b = tri_bounds_by_face[second_id]
        for first_triangle, (first_min, first_max) in zip(tris_a, tri_bounds_a):
            for second_triangle, (second_min, second_max) in zip(tris_b, tri_bounds_b):
                if (
                    np.any(first_max + pos_tol < second_min)
                    or np.any(second_max + pos_tol < first_min)
                ):
                    continue
                if _triangles_intersect_detail(
                    first_triangle,
                    second_triangle,
                    segs_a,
                    segs_b,
                    pos_tol=pos_tol,
                    area_tol=area_tol,
                    angle_tol=angle_tol,
                ):
                    return CheckResult(
                        check_id="geometry.self_intersections",
                        status=CheckStatus.FAIL,
                        method="face-pair triangle intersection and coplanar overlap check",
                        diagnostics=(
                            Diagnostic(
                                code="SELF_INTERSECTION",
                                severity=Severity.ERROR,
                                stage="verification.geometry_checks",
                                message="Faces intersect or overlap inconsistently",
                            ),
                        ),
                    )

    return CheckResult(
        check_id="geometry.self_intersections",
        status=CheckStatus.PASS,
        method="P0 single-face loop and all-pair triangle intersection/overlap checks",
    )
