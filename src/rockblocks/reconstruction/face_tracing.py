"""P0 directed half-edge face tracing."""

from collections import Counter
import math

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import EdgeId, FaceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import (
    EdgeLoop,
    FaceArrangement,
    FacePatch,
    SurfaceEdgeView,
)
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry._triangulation import triangulate_polygon_2d
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.geometry.backend.protocol import GeometryBackend


def _edge_key(
    edge_id: EdgeId,
    edge_by_id: dict[EdgeId, object],
    vertex_by_id: dict[int, np.ndarray],
) -> tuple:
    edge = edge_by_id[edge_id]
    start = tuple(float(value) for value in vertex_by_id[int(edge.start_vertex_id)])
    end = tuple(float(value) for value in vertex_by_id[int(edge.end_vertex_id)])
    return (start, end)


def _polygon_signed_area(points: list[np.ndarray]) -> float:
    return 0.5 * sum(
        float(
            points[index][0] * points[(index + 1) % len(points)][1]
            - points[(index + 1) % len(points)][0] * points[index][1]
        )
        for index in range(len(points))
    )


def _point_segment_distance_2d(
    point: np.ndarray,
    start: np.ndarray,
    end: np.ndarray,
) -> float:
    segment = end - start
    length_sq = float(np.dot(segment, segment))
    if length_sq == 0.0:
        return float(np.linalg.norm(point - start))
    t = float(np.dot(point - start, segment)) / length_sq
    t = min(max(t, 0.0), 1.0)
    projection = start + t * segment
    return float(np.linalg.norm(point - projection))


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


def _point_in_polygon_2d(
    point: np.ndarray,
    polygon: list[np.ndarray],
    tol: float,
) -> int:
    count = len(polygon)
    for index in range(count):
        if _point_segment_distance_2d(
            point,
            polygon[index],
            polygon[(index + 1) % count],
        ) <= tol:
            return 0
    inside = False
    px = float(point[0])
    py = float(point[1])
    for index in range(count):
        p0 = polygon[index]
        p1 = polygon[(index + 1) % count]
        y0 = float(p0[1])
        y1 = float(p1[1])
        if (y0 > py) != (y1 > py):
            x0 = float(p0[0])
            x1 = float(p1[0])
            x_intersect = x0 + (py - y0) * (x1 - x0) / (y1 - y0)
            if px < x_intersect:
                inside = not inside
    return 1 if inside else -1


def _interior_sample_2d(
    polygon: list[np.ndarray],
    area_tol: float,
) -> np.ndarray:
    triangles = triangulate_polygon_2d(polygon, area_tol=area_tol)
    if triangles:
        best_tri = max(
            triangles,
            key=lambda tri: abs(
                0.5
                * float(
                    (tri[1][0] - tri[0][0]) * (tri[2][1] - tri[0][1])
                    - (tri[1][1] - tri[0][1]) * (tri[2][0] - tri[0][0])
                )
            ),
        )
        return (best_tri[0] + best_tri[1] + best_tri[2]) / 3.0
    return sum(polygon) / float(len(polygon))


def _canonical_loop_points(points: list[tuple[float, float]]) -> tuple:
    if not points:
        return ()
    rotations = [
        tuple(points[index:] + points[:index])
        for index in range(len(points))
    ]
    reversed_points = list(reversed(points))
    rotations.extend(
        tuple(reversed_points[index:] + reversed_points[:index])
        for index in range(len(reversed_points))
    )
    return min(rotations)


def _exterior_complement_diagnostic(
    message: str,
) -> Diagnostic:
    return Diagnostic(
        code="UNSUPPORTED_GEOMETRY",
        severity=Severity.WARNING,
        stage="reconstruction.face_tracing",
        message=message,
    )


class FaceTracer:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def trace(
        self,
        active_view: SurfaceEdgeView,
        working: WorkingModel,
        context: RunContext | None = None,
    ) -> OperationResult[FaceArrangement]:
        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="reconstruction.face_tracing",
                        message="Face tracing cancelled",
                    ),
                ),
            )

        network = active_view.network
        edge_by_id = {
            edge.edge_id: edge
            for edge in network.edges
        }
        vertex_by_id = {
            int(vertex.vertex_id): readonly_float_array(
                vertex.xyz,
                expected_shape=(3,),
            )
            for vertex in network.vertices.vertices
        }
        surface_by_id = {
            int(surface.surface_id): surface
            for surface in working.surfaces
        }
        maximum_steps = (
            context.config.maximum_trace_steps
            if context is not None
            else 100000
        )
        area_tol = (
            context.config.tolerances.degenerate_area_m2
            if context is not None
            else 1e-14
        )
        pos_tol = (
            context.config.tolerances.position_residual_m
            if context is not None
            else 1e-10
        )
        faces: list[FacePatch] = []

        for surface_id in sorted(active_view.active_edge_ids_by_surface):
            if context is not None and context.cancellation.is_cancelled:
                return OperationResult.stop(
                    OperationStatus.CANCELLED,
                    diagnostics=(
                        Diagnostic(
                            code="CANCELLED",
                            severity=Severity.WARNING,
                            stage="reconstruction.face_tracing",
                            message="Face tracing cancelled",
                        ),
                    ),
                )

            surface = surface_by_id.get(int(surface_id))
            if surface is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="REVISION_MISMATCH",
                            severity=Severity.ERROR,
                            stage="reconstruction.face_tracing",
                            message="Active surface view references an unknown surface",
                        ),
                    ),
                )

            allow_holes = (
                context is not None
                and context.config.requested_capabilities.faces_with_holes
            )
            if surface.region.hole_loops_uv and not allow_holes:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="reconstruction.face_tracing",
                            message=(
                                "Faces with holes are unsupported in P0 on "
                                f"surface {int(surface_id)}"
                            ),
                        ),
                    ),
                )

            active_edge_ids = set(
                active_view.active_edge_ids_by_surface[surface_id]
            )
            origin = readonly_float_array(
                surface.region.frame.origin_xyz,
                expected_shape=(3,),
            )
            basis = readonly_float_array(
                surface.region.frame.basis_xyz,
                expected_shape=(3, 3),
            )

            outgoing: dict[int, list[EdgeId]] = {}
            for edge_id in active_edge_ids:
                edge = edge_by_id.get(edge_id)
                if edge is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="reconstruction.face_tracing",
                                message="Active view references an unknown edge",
                            ),
                        ),
                    )
                outgoing.setdefault(int(edge.start_vertex_id), []).append(edge_id)

            for vertex_id, edge_ids in outgoing.items():
                vertex = vertex_by_id[vertex_id]
                outgoing[vertex_id] = sorted(
                    edge_ids,
                    key=lambda edge_id: math.atan2(
                        float(
                            (
                                (vertex_by_id[
                                    int(edge_by_id[edge_id].end_vertex_id)
                                ] - vertex)
                                @ basis
                            )[1]
                        ),
                        float(
                            (
                                (vertex_by_id[
                                    int(edge_by_id[edge_id].end_vertex_id)
                                ] - vertex)
                                @ basis
                            )[0]
                        ),
                    ),
                )

            remaining = set(active_edge_ids)
            traced_loops: list[tuple[tuple, tuple[EdgeId, ...], list[np.ndarray]]] = []
            while remaining:
                start_edge_id = min(
                    remaining,
                    key=lambda edge_id: _edge_key(
                        edge_id,
                        edge_by_id,
                        vertex_by_id,
                    ),
                )
                current_edge_id = start_edge_id
                loop_edge_ids: list[EdgeId] = []
                loop_points_2d: list[np.ndarray] = []
                repeated: set[EdgeId] = set()

                for _ in range(maximum_steps):
                    if context is not None and context.cancellation.is_cancelled:
                        return OperationResult.stop(
                            OperationStatus.CANCELLED,
                            diagnostics=(
                                Diagnostic(
                                    code="CANCELLED",
                                    severity=Severity.WARNING,
                                    stage="reconstruction.face_tracing",
                                    message="Face tracing cancelled",
                                ),
                            ),
                        )
                    if current_edge_id in repeated:
                        if current_edge_id != start_edge_id:
                            return OperationResult.stop(
                                OperationStatus.FAILED,
                                diagnostics=(
                                    Diagnostic(
                                        code="FACE_TRACE_FAILED",
                                        severity=Severity.ERROR,
                                        stage="reconstruction.face_tracing",
                                        message="Boundary walk repeated before closure",
                                    ),
                                ),
                            )
                        break
                    repeated.add(current_edge_id)
                    loop_edge_ids.append(current_edge_id)
                    current_edge = edge_by_id[current_edge_id]
                    start_vertex = vertex_by_id[
                        int(current_edge.start_vertex_id)
                    ]
                    loop_points_2d.append(
                        ((start_vertex - origin) @ basis)[:2]
                    )

                    at_vertex = int(current_edge.end_vertex_id)
                    candidates = outgoing.get(at_vertex, [])
                    if not candidates or current_edge.reverse_edge_id not in candidates:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="FACE_TRACE_FAILED",
                                    severity=Severity.ERROR,
                                    stage="reconstruction.face_tracing",
                                    message="Boundary walk cannot locate the reverse edge",
                                ),
                            ),
                        )
                    reverse_position = candidates.index(
                        current_edge.reverse_edge_id
                    )
                    current_edge_id = candidates[
                        (reverse_position - 1) % len(candidates)
                    ]
                else:
                    return OperationResult.stop(
                        OperationStatus.RESOURCE_LIMIT,
                        diagnostics=(
                            Diagnostic(
                                code="FACE_TRACE_FAILED",
                                severity=Severity.ERROR,
                                stage="reconstruction.face_tracing",
                                message="Boundary walk exceeded maximum_trace_steps",
                            ),
                        ),
                    )

                if len(loop_edge_ids) < 3:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="FACE_TRACE_FAILED",
                                severity=Severity.ERROR,
                                stage="reconstruction.face_tracing",
                                message="Boundary walk has fewer than three edges",
                            ),
                        ),
                    )
                remaining -= set(loop_edge_ids)
                loop_key = _canonical_loop_points(
                    [
                        (float(point[0]), float(point[1]))
                        for point in loop_points_2d
                    ]
                )
                traced_loops.append(
                    (
                        loop_key,
                        tuple(loop_edge_ids),
                        loop_points_2d,
                    )
                )

            positive_by_geometry: dict[
                tuple,
                tuple[tuple[EdgeId, ...], list[np.ndarray], float],
            ] = {}
            negative_by_geometry: dict[
                tuple,
                tuple[tuple[EdgeId, ...], list[np.ndarray], float],
            ] = {}
            pinched_negative_keys: set[tuple] = set()
            for geometry_key, edge_ids, local_points in traced_loops:
                edge_id_set = set(edge_ids)
                if any(edge_by_id[eid].reverse_edge_id in edge_id_set for eid in edge_ids):
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            _exterior_complement_diagnostic(
                                "Slit or bridge loop is unsupported in P0"
                            ),
                        ),
                    )

                signed_area = _polygon_signed_area(local_points)
                if abs(signed_area) <= area_tol:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="FACE_TRACE_FAILED",
                                severity=Severity.WARNING,
                                stage="reconstruction.face_tracing",
                                message="Boundary loop has degenerate area",
                            ),
                        ),
                    )

                vertex_count = len(local_points)
                for first in range(vertex_count):
                    a0 = local_points[first]
                    a1 = local_points[(first + 1) % vertex_count]
                    for second in range(first + 2, vertex_count):
                        if first == 0 and second == vertex_count - 1:
                            continue
                        b0 = local_points[second]
                        b1 = local_points[(second + 1) % vertex_count]
                        a_min = np.minimum(a0, a1)
                        a_max = np.maximum(a0, a1)
                        b_min = np.minimum(b0, b1)
                        b_max = np.maximum(b0, b1)
                        if (
                            np.any(a_max + pos_tol < b_min)
                            or np.any(b_max + pos_tol < a_min)
                        ):
                            continue
                        if _segments_intersect_2d(a0, a1, b0, b1, pos_tol):
                            if signed_area < 0.0:
                                endpoints_shared = (
                                    bool(
                                        np.linalg.norm(a0 - b0) <= pos_tol
                                        or np.linalg.norm(a0 - b1) <= pos_tol
                                        or np.linalg.norm(a1 - b0) <= pos_tol
                                        or np.linalg.norm(a1 - b1) <= pos_tol
                                    )
                                )
                                if endpoints_shared:
                                    continue
                            return OperationResult.stop(
                                OperationStatus.FAILED,
                                diagnostics=(
                                    Diagnostic(
                                        code="FACE_TRACE_FAILED",
                                        severity=Severity.ERROR,
                                        stage="reconstruction.face_tracing",
                                        message="Traced 2D loop is self-intersecting",
                                    ),
                                ),
                            )

                start_vids = [int(edge_by_id[eid].start_vertex_id) for eid in edge_ids]
                if len(set(start_vids)) != len(start_vids):
                    if signed_area > 0.0:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="FACE_TRACE_FAILED",
                                    severity=Severity.ERROR,
                                    stage="reconstruction.face_tracing",
                                    message="Positive boundary loop is non-simple (repeated vertex)",
                                ),
                            ),
                        )
                    pinched_negative_keys.add(geometry_key)

                if signed_area > 0.0:
                    if geometry_key in positive_by_geometry:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="FACE_TRACE_FAILED",
                                    severity=Severity.ERROR,
                                    stage="reconstruction.face_tracing",
                                    message="Duplicate positive loop geometry detected on surface",
                                ),
                            ),
                        )
                    positive_by_geometry[geometry_key] = (
                        edge_ids,
                        local_points,
                        signed_area,
                    )
                else:
                    if geometry_key in negative_by_geometry:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="FACE_TRACE_FAILED",
                                    severity=Severity.ERROR,
                                    stage="reconstruction.face_tracing",
                                    message="Duplicate negative loop geometry detected on surface",
                                ),
                            ),
                        )
                    negative_by_geometry[geometry_key] = (
                        edge_ids,
                        local_points,
                        signed_area,
                    )

            positive_items = list(positive_by_geometry.items())
            hole_positive_keys: list[tuple] = []
            for first_idx, (first_key, (_, first_pts, first_area)) in enumerate(positive_items):
                for second_key, (_, second_pts, second_area) in positive_items:
                    if first_key == second_key:
                        continue
                    first_points = np.vstack(first_pts)
                    second_points = np.vstack(second_pts)
                    first_min = np.min(first_points, axis=0)
                    first_max = np.max(first_points, axis=0)
                    second_min = np.min(second_points, axis=0)
                    second_max = np.max(second_points, axis=0)
                    if (
                        np.any(first_max + pos_tol < second_min)
                        or np.any(second_max + pos_tol < first_min)
                    ):
                        continue
                    sample = _interior_sample_2d(second_pts, area_tol)
                    if _point_in_polygon_2d(sample, first_pts, pos_tol) == 1 or any(
                        _point_in_polygon_2d(pt, first_pts, pos_tol) == 1
                        for pt in second_pts
                    ):
                        if allow_holes:
                            hole_candidate_key = (
                                second_key if second_area < first_area else first_key
                            )
                            hole_pts = (
                                second_pts if second_area < first_area else first_pts
                            )
                            hole_sample = _interior_sample_2d(hole_pts, area_tol)
                            global_sample = (
                                origin
                                + hole_sample[0] * basis[:, 0]
                                + hole_sample[1] * basis[:, 1]
                            )
                            loc = self.backend.point_in_surface(
                                global_sample,
                                surface.region,
                            )
                            if loc.is_success and loc.value == -1:
                                hole_positive_keys.append(hole_candidate_key)
                                continue
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                _exterior_complement_diagnostic(
                                    f"Nested loop or hole detected on surface {int(surface_id)}"
                                ),
                            ),
                        )

            for hole_key in hole_positive_keys:
                positive_by_geometry.pop(hole_key, None)

            unmatched_negative = tuple(
                geometry_key
                for geometry_key in negative_by_geometry
                if geometry_key not in positive_by_geometry
            )

            inner_loops_by_positive: dict[tuple, list[EdgeLoop]] = {}
            hole_area_total = 0.0
            exterior_negative: list[tuple] = []
            if allow_holes and unmatched_negative:
                for neg_key in unmatched_negative:
                    neg_edges, neg_pts, neg_area = negative_by_geometry[neg_key]
                    sample = _interior_sample_2d(neg_pts, area_tol)
                    enclosing = [
                        (pos_area, pos_key)
                        for pos_key, (_, pos_pts, pos_area) in positive_by_geometry.items()
                        if abs(neg_area) < pos_area
                        and _point_in_polygon_2d(sample, pos_pts, pos_tol) == 1
                    ]
                    if enclosing:
                        if neg_key in pinched_negative_keys:
                            return OperationResult.stop(
                                OperationStatus.UNSUPPORTED,
                                diagnostics=(
                                    _exterior_complement_diagnostic(
                                        "Negative boundary loop is pinched or non-simple in P0"
                                    ),
                                ),
                            )
                        enclosing.sort(key=lambda item: item[0])
                        target_key = enclosing[0][1]
                        inner_loops_by_positive.setdefault(target_key, []).append(
                            EdgeLoop(edge_ids=tuple(neg_edges))
                        )
                        hole_area_total += abs(neg_area)
                    else:
                        exterior_negative.append(neg_key)
            else:
                exterior_negative = list(unmatched_negative)

            if exterior_negative:
                if len(exterior_negative) > 1:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            _exterior_complement_diagnostic(
                                "Multiple unmatched negative loops or holes detected on surface"
                            ),
                        ),
                    )
                if not positive_by_geometry:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            _exterior_complement_diagnostic(
                                "A negative exterior-complement loop has no "
                                "bounded positive face patches"
                            ),
                        ),
                    )

                positive_edges = Counter(
                    edge_id
                    for edge_ids, _, _ in positive_by_geometry.values()
                    for edge_id in edge_ids
                )
                negative_edges = Counter(
                    edge_id
                    for geometry_key in exterior_negative
                    for edge_id in negative_by_geometry[geometry_key][0]
                )

                for edge_id, negative_count in negative_edges.items():
                    edge = edge_by_id.get(edge_id)
                    if (
                        edge is None
                        or positive_edges[edge.reverse_edge_id]
                        != negative_count
                    ):
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                _exterior_complement_diagnostic(
                                    "Negative exterior-complement edges do "
                                    "not reverse bounded positive patch edges"
                                ),
                            ),
                        )

                for edge_id, positive_count in positive_edges.items():
                    edge = edge_by_id.get(edge_id)
                    if edge is None:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="reconstruction.face_tracing",
                                    message=(
                                        "Positive face patch references an "
                                        "unknown directed edge"
                                    ),
                                ),
                            ),
                        )
                    if positive_edges[edge.reverse_edge_id] > 0:
                        continue
                    if negative_edges[edge.reverse_edge_id] != positive_count:
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                _exterior_complement_diagnostic(
                                    "Positive patch boundary is not reversed "
                                    "by the exterior-complement loop"
                                ),
                            ),
                        )

                total_positive_area = sum(
                    area for _, _, area in positive_by_geometry.values()
                )
                exterior_area = abs(negative_by_geometry[exterior_negative[0]][2])
                area_check_tol = max(
                    area_tol,
                    1e-9 * max(total_positive_area, exterior_area),
                )
                if abs((total_positive_area - hole_area_total) - (exterior_area - hole_area_total)) > area_check_tol and abs(total_positive_area - exterior_area) > area_check_tol:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            _exterior_complement_diagnostic(
                                "Positive patch area union does not match exterior complement"
                            ),
                        ),
                    )

                for geometry_key in exterior_negative:
                    _edge_ids, local_points, _ = negative_by_geometry[
                        geometry_key
                    ]
                    sample_points: list[np.ndarray] = []
                    for index, pt in enumerate(local_points):
                        next_pt = local_points[(index + 1) % len(local_points)]
                        sample_points.append(pt)
                        sample_points.append(0.5 * (pt + next_pt))
                    for local_point in sample_points:
                        global_point = (
                            origin
                            + local_point[0] * basis[:, 0]
                            + local_point[1] * basis[:, 1]
                        )
                        location = self.backend.point_in_surface(
                            global_point,
                            surface.region,
                        )
                        if not location.is_success:
                            return OperationResult.stop(
                                location.status,
                                diagnostics=location.diagnostics,
                            )
                        if location.value is None:
                            return OperationResult.stop(
                                OperationStatus.FAILED,
                                diagnostics=(
                                    Diagnostic(
                                        code="FACE_TRACE_FAILED",
                                        severity=Severity.ERROR,
                                        stage="reconstruction.face_tracing",
                                        message="point_in_surface returned success without value",
                                    ),
                                ),
                            )
                        if location.value < 0:
                            return OperationResult.stop(
                                OperationStatus.UNSUPPORTED,
                                diagnostics=(
                                    _exterior_complement_diagnostic(
                                        "Exterior-complement loop leaves the "
                                        "source polygon boundary"
                                    ),
                                ),
                            )

            for geom_key, (edge_ids, pos_pts, pos_area) in sorted(
                positive_by_geometry.items(),
                key=lambda item: _edge_key(
                    item[1][0][0],
                    edge_by_id,
                    vertex_by_id,
                ),
            ):
                assigned_inners = tuple(inner_loops_by_positive.get(geom_key, ()))
                # If the source region has an interior hole strictly inside this
                # traced loop that was not traced as an inner loop, this loop
                # bridges over an uncut rock bridge and must not split blocks.
                if allow_holes and surface.region.hole_loops_uv and not assigned_inners:
                    uncut_hole = False
                    for hole_uv in surface.region.hole_loops_uv:
                        hole_pts = [np.asarray(pt, dtype=np.float64) for pt in hole_uv]
                        hole_sample = _interior_sample_2d(hole_pts, area_tol)
                        if _point_in_polygon_2d(hole_sample, pos_pts, pos_tol) == 1:
                            uncut_hole = True
                            break
                    if uncut_hole:
                        continue
                faces.append(
                    FacePatch(
                        face_id=FaceId(len(faces)),
                        support_surface_ids=(surface_id,),
                        outer_loop=EdgeLoop(edge_ids=tuple(edge_ids)),
                        inner_loops=assigned_inners,
                        source=surface.source,
                    )
                )

        return OperationResult.ok(
            FaceArrangement(
                network=network,
                faces=tuple(faces),
                model_revision=working.model_revision,
            )
        )
