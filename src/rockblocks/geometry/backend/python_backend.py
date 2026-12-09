"""Python P0 geometry backend implementation."""

import math
from dataclasses import replace

import numpy as np

from rockblocks.application.config import Capabilities, ToleranceConfig
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    Shell,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import (
    OperationStatus,
    PlaneRelation,
    Severity,
)
from rockblocks.domain.geometry import (
    EllipseRegion,
    GeometryMeasure,
    Plane,
    PolygonRegion,
    SurfaceRegion,
)
from rockblocks.domain.ids import TraceId
from rockblocks.domain.intersections import (
    CoplanarOverlap,
    IntersectionEvent,
    IntersectionTrace,
    PointContact,
    SurfaceClipResult,
    SurfaceIntersectionSet,
)
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement
from rockblocks.domain.working import CuttingSurface
from rockblocks.geometry._exact_predicates import (
    ccw_hybrid,
    plane_sign_exact,
    point_in_polygon_exact,
    segment_intersect_exact,
)
from rockblocks.geometry._triangulation import (
    _triangulate_polygon_3d,
    triangulate_polygon_with_holes_2d,
)
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.fracture_embedding.clipping import (
    clip_surface_to_block as _clip_surface_to_block,
)
from rockblocks.normalization.coplanar import convex_polygon_intersection


P0_CAPABILITIES = Capabilities(
    analytic_discs=False,
    concave_polygons=False,
    coplanar_overlaps=False,
    multi_surface_vertices=False,
    multi_surface_edges=False,
    faces_with_holes=False,
    multiple_shells=False,
    nonmanifold_contacts=False,
    excavation=False,
    fracture_embedding=False,
)


def _diagnostic(
    code: str,
    stage: str,
    message: str,
    severity: Severity = Severity.WARNING,
) -> Diagnostic:
    return Diagnostic(
        code=code,
        severity=severity,
        stage=stage,
        message=message,
    )


def _surface_plane(surface: SurfaceRegion) -> Plane:
    if isinstance(surface, EllipseRegion):
        raise NotImplementedError("EllipseRegion is unsupported in P0")
    frame = surface.frame
    origin = readonly_float_array(frame.origin_xyz, expected_shape=(3,))
    basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
    normal = readonly_float_array(basis[:, 2], expected_shape=(3,))
    return Plane(origin_xyz=origin, unit_normal_xyz=normal)


def _cutting_surface_plane(surface: CuttingSurface) -> Plane:
    return _surface_plane(surface.region)


def _cross_2d(a: np.ndarray, b: np.ndarray) -> float:
    return float(a[0] * b[1] - a[1] * b[0])


def _point_segment_distance(point: np.ndarray, start: np.ndarray, end: np.ndarray) -> float:
    delta = end - start
    length_squared = float(np.dot(delta, delta))
    if length_squared == 0.0:
        return float(np.linalg.norm(point - start))
    parameter = float(np.dot(point - start, delta) / length_squared)
    parameter = max(0.0, min(1.0, parameter))
    closest = start + parameter * delta
    return float(np.linalg.norm(point - closest))


def _segments_intersect_2d(
    a0: np.ndarray,
    a1: np.ndarray,
    b0: np.ndarray,
    b1: np.ndarray,
) -> bool:
    epsilon = 1e-12
    first_signs = (
        ccw_hybrid(tuple(a0), tuple(a1), tuple(b0), epsilon),
        ccw_hybrid(tuple(a0), tuple(a1), tuple(b1), epsilon),
    )
    second_signs = (
        ccw_hybrid(tuple(b0), tuple(b1), tuple(a0), epsilon),
        ccw_hybrid(tuple(b0), tuple(b1), tuple(a1), epsilon),
    )
    if 0 not in first_signs and 0 not in second_signs:
        return first_signs[0] * first_signs[1] < 0 and second_signs[0] * second_signs[1] < 0
    return segment_intersect_exact(
        tuple(a0),
        tuple(a1),
        tuple(b0),
        tuple(b1),
    )


def _segment_segment_distance(
    first_start: np.ndarray,
    first_end: np.ndarray,
    second_start: np.ndarray,
    second_end: np.ndarray,
) -> float:
    if _segments_intersect_2d(first_start, first_end, second_start, second_end):
        return 0.0
    minimum = float("inf")
    minimum = min(
        minimum,
        _point_segment_distance(first_start, second_start, second_end),
        _point_segment_distance(first_end, second_start, second_end),
        _point_segment_distance(second_start, first_start, first_end),
        _point_segment_distance(second_end, first_start, first_end),
    )
    return minimum


def _coplanar_edge_overlap_segments(
    first: np.ndarray,
    second: np.ndarray,
    epsilon: float,
) -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    segments: list[tuple[np.ndarray, np.ndarray]] = []
    for first_index, first_start in enumerate(first):
        first_end = first[(first_index + 1) % len(first)]
        first_delta = first_end - first_start
        first_length = float(np.linalg.norm(first_delta))
        if first_length <= epsilon:
            continue
        first_unit = first_delta / first_length
        first_normal = np.array([-first_unit[1], first_unit[0]])
        for second_index, second_start in enumerate(second):
            second_end = second[(second_index + 1) % len(second)]
            second_delta = second_end - second_start
            second_length = float(np.linalg.norm(second_delta))
            if second_length <= epsilon:
                continue
            if abs(float(np.dot(second_start - first_start, first_normal))) > epsilon:
                continue
            if abs(float(np.dot(second_end - first_start, first_normal))) > epsilon:
                continue
            second_unit = second_delta / second_length
            if abs(float(
                first_delta[0] * second_unit[1]
                - first_delta[1] * second_unit[0]
            )) > epsilon:
                continue
            first_origin = 0.0
            first_extent = first_length
            second_origin = float(np.dot(second_start - first_start, first_unit))
            second_extent = float(np.dot(second_end - first_start, first_unit))
            if second_origin > second_extent:
                second_origin, second_extent = second_extent, second_origin
            overlap_start = max(first_origin, second_origin)
            overlap_end = min(first_extent, second_extent)
            if overlap_end - overlap_start > epsilon:
                segments.append((
                    first_start + overlap_start * first_unit,
                    first_start + overlap_end * first_unit,
                ))
    return tuple(segments)


def _point_in_convex_polygon_2d(point: np.ndarray, polygon: np.ndarray) -> bool:
    epsilon = 1e-12
    sign = 0
    for index in range(polygon.shape[0]):
        start = polygon[index]
        end = polygon[(index + 1) % polygon.shape[0]]
        edge_sign = ccw_hybrid(
            tuple(start),
            tuple(end),
            tuple(point),
            epsilon,
        )
        if edge_sign == 0:
            return point_in_polygon_exact(
                tuple(point),
                tuple(tuple(vertex) for vertex in polygon),
            ) >= 0
        if sign == 0:
            sign = edge_sign
        elif sign != edge_sign:
            return point_in_polygon_exact(
                tuple(point),
                tuple(tuple(vertex) for vertex in polygon),
            ) >= 0
    location = point_in_polygon_exact(
        tuple(point),
        tuple(tuple(vertex) for vertex in polygon),
    )
    return location >= 0


def _polygon_polygon_distance_2d(first: np.ndarray, second: np.ndarray) -> float:
    for vertex in first:
        if _point_in_convex_polygon_2d(vertex, second):
            return 0.0
    for vertex in second:
        if _point_in_convex_polygon_2d(vertex, first):
            return 0.0
    minimum = float("inf")
    for first_index in range(first.shape[0]):
        first_start = first[first_index]
        first_end = first[(first_index + 1) % first.shape[0]]
        for second_index in range(second.shape[0]):
            second_start = second[second_index]
            second_end = second[(second_index + 1) % second.shape[0]]
            distance = _segment_segment_distance(
                first_start,
                first_end,
                second_start,
                second_end,
            )
            if distance == 0.0:
                return 0.0
            minimum = min(minimum, distance)
    return minimum


def _polygon_global_vertices(region: PolygonRegion) -> np.ndarray:
    points = readonly_float_array(
        region.outer_loop_uv,
        expected_shape=(None, 2),
    )
    return points @ region.frame.basis_xyz[:, :2].T + region.frame.origin_xyz


def _clip_line_to_convex_polygon_2d(
    point2: np.ndarray,
    direction2: np.ndarray,
    polygon: np.ndarray,
    epsilon: float,
) -> tuple[float, float] | None:
    """Return closed parameter interval [t_min, t_max] for line inside convex 2D polygon."""
    t_min = -float("inf")
    t_max = float("inf")
    count = polygon.shape[0]
    for index in range(count):
        start = polygon[index]
        end = polygon[(index + 1) % count]
        edge = end - start
        edge_len = float(np.linalg.norm(edge))
        if edge_len == 0.0:
            return None
        edge_unit = edge / edge_len
        d_signed = _cross_2d(edge_unit, point2 - start)
        sin_phi = _cross_2d(edge_unit, direction2)
        if abs(sin_phi) <= 1e-12:
            if d_signed < -epsilon:
                return None
            continue
        parameter = -d_signed / sin_phi
        if sin_phi > 0.0:
            t_min = max(t_min, parameter)
        else:
            t_max = min(t_max, parameter)
        if t_min - t_max > epsilon:
            return None
    if t_min == -float("inf") or t_max == float("inf"):
        return None
    return (t_min, t_max)


def _merge_1d_intervals(
    intervals: list[tuple[float, float]],
    epsilon: float,
) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda item: (item[0], item[1]))
    merged: list[tuple[float, float]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + epsilon:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _intersect_1d_interval_lists(
    first: list[tuple[float, float]],
    second: list[tuple[float, float]],
    epsilon: float,
) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for a0, a1 in first:
        for b0, b1 in second:
            lo = max(a0, b0)
            hi = min(a1, b1)
            if hi - lo >= -epsilon:
                if hi < lo:
                    mid = 0.5 * (lo + hi)
                    result.append((mid, mid))
                else:
                    result.append((lo, hi))
    return _merge_1d_intervals(result, epsilon)


def _clip_line_to_polygon_with_holes_2d(
    point2: np.ndarray,
    direction2: np.ndarray,
    region: PolygonRegion,
    epsilon: float,
) -> list[tuple[float, float]] | None:
    outer = readonly_float_array(region.outer_loop_uv, expected_shape=(None, 2))
    holes = [
        readonly_float_array(hole, expected_shape=(None, 2))
        for hole in region.hole_loops_uv
    ]
    tris = triangulate_polygon_with_holes_2d(outer, holes)
    if tris is None:
        return None
    intervals: list[tuple[float, float]] = []
    for a, b, c in tris:
        tri_poly = np.vstack((a, b, c))
        clipped = _clip_line_to_convex_polygon_2d(
            point2,
            direction2,
            tri_poly,
            epsilon,
        )
        if clipped is not None:
            intervals.append(clipped)
    return _merge_1d_intervals(intervals, epsilon)


def _extract_loop_coordinates(
    edge_ids: tuple,
    orientation: int,
    edges: dict,
    vertices: dict,
    stage: str,
) -> OperationResult[list[np.ndarray]]:
    ordered = edge_ids if orientation == 1 else tuple(reversed(edge_ids))
    coords: list[np.ndarray] = []
    for edge_id in ordered:
        edge = edges.get(edge_id)
        if edge is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    _diagnostic(
                        "INVALID_EDGE_INCIDENCE",
                        stage,
                        "Shell references an unknown edge",
                        Severity.ERROR,
                    ),
                ),
            )
        vertex_id = edge.start_vertex_id if orientation == 1 else edge.end_vertex_id
        if vertex_id not in vertices:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    _diagnostic(
                        "INVALID_EDGE_INCIDENCE",
                        stage,
                        "Shell references an unknown vertex",
                        Severity.ERROR,
                    ),
                ),
            )
        coords.append(vertices[vertex_id])
    if len(coords) < 3:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                _diagnostic(
                    "INVALID_EDGE_INCIDENCE",
                    stage,
                    "Face loop has fewer than three vertices",
                    Severity.ERROR,
                ),
            ),
        )
    return OperationResult.ok(coords)


class PythonGeometryBackend:
    def __init__(
        self,
        tolerances: ToleranceConfig,
        *,
        concave_polygons: bool = False,
        coplanar_overlaps: bool = False,
        multi_surface_vertices: bool = False,
        multi_surface_edges: bool = False,
        faces_with_holes: bool = False,
        multiple_shells: bool = False,
        nonmanifold_contacts: bool = False,
        excavation: bool = False,
        fracture_embedding: bool = False,
    ) -> None:
        self._tolerances = tolerances
        self._name = "python"
        self._version = "0.1.0"
        self._capabilities = replace(
            P0_CAPABILITIES,
            concave_polygons=bool(concave_polygons),
            coplanar_overlaps=bool(coplanar_overlaps),
            multi_surface_vertices=bool(multi_surface_vertices),
            multi_surface_edges=bool(multi_surface_edges),
            faces_with_holes=bool(faces_with_holes),
            multiple_shells=bool(multiple_shells),
            nonmanifold_contacts=bool(nonmanifold_contacts),
            excavation=bool(excavation),
            fracture_embedding=bool(fracture_embedding),
        )

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    @property
    def capabilities(self) -> Capabilities:
        return self._capabilities

    def classify_planes(
        self,
        first: Plane,
        second: Plane,
    ) -> OperationResult[PlaneRelation]:
        epsilon = self._tolerances.position_residual_m
        angle_epsilon = self._tolerances.angle_rad

        normal_first = readonly_float_array(
            first.unit_normal_xyz,
            expected_shape=(3,),
        )
        normal_second = readonly_float_array(
            second.unit_normal_xyz,
            expected_shape=(3,),
        )
        cross = np.cross(normal_first, normal_second)
        dot = abs(float(np.dot(normal_first, normal_second)))
        dot = min(1.0, dot)
        angle = math.atan2(float(np.linalg.norm(cross)), dot)

        if angle <= 1e-2 * angle_epsilon:
            origin_offset = readonly_float_array(
                second.origin_xyz - first.origin_xyz,
                expected_shape=(3,),
            )
            distance = max(
                abs(float(np.dot(origin_offset, normal_first))),
                abs(float(np.dot(-origin_offset, normal_second))),
            )
            if distance <= epsilon:
                return OperationResult.ok(PlaneRelation.COPLANAR)
            if distance > 10.0 * epsilon:
                return OperationResult.ok(PlaneRelation.PARALLEL_DISJOINT)
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.classify_planes",
                        "Parallel plane separation is in the uncertainty band",
                    ),
                ),
            )

        if angle <= angle_epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.classify_planes",
                        "Plane angle is in the uncertainty band",
                    ),
                ),
            )

        return OperationResult.ok(PlaneRelation.NONPARALLEL)

    def intersect_surface_pair(
        self,
        first: CuttingSurface,
        second: CuttingSurface,
        *,
        model_revision: str,
    ) -> OperationResult[SurfaceIntersectionSet]:
        epsilon = self._tolerances.position_residual_m
        angle_epsilon = self._tolerances.angle_rad

        if isinstance(first.region, EllipseRegion) or isinstance(
            second.region,
            EllipseRegion,
        ):
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    _diagnostic(
                        "UNSUPPORTED_GEOMETRY",
                        "geometry.backend.python.intersect_surface_pair",
                        "Analytic ellipse regions are unsupported in P0",
                        Severity.WARNING,
                    ),
                ),
            )
        if (
            first.region.hole_loops_uv or second.region.hole_loops_uv
        ) and not self._capabilities.faces_with_holes:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    _diagnostic(
                        "UNSUPPORTED_GEOMETRY",
                        "geometry.backend.python.intersect_surface_pair",
                        "Faces with holes are unsupported in P0",
                        Severity.WARNING,
                    ),
                ),
            )

        first_plane = _cutting_surface_plane(first)
        second_plane = _cutting_surface_plane(second)
        relation = self.classify_planes(first_plane, second_plane)
        if not relation.is_success:
            return relation
        if relation.value in (
            PlaneRelation.PARALLEL_DISJOINT,
            PlaneRelation.COPLANAR,
        ):
            verts_1 = _polygon_global_vertices(first.region)
            verts_2 = _polygon_global_vertices(second.region)
            dists_1_to_2 = np.abs(
                (verts_1 - second_plane.origin_xyz) @ second_plane.unit_normal_xyz
            )
            dists_2_to_1 = np.abs(
                (verts_2 - first_plane.origin_xyz) @ first_plane.unit_normal_xyz
            )
            if relation.value == PlaneRelation.PARALLEL_DISJOINT:
                min_vertex_dist = min(
                    float(np.min(dists_1_to_2)),
                    float(np.min(dists_2_to_1)),
                )
                if min_vertex_dist <= 10.0 * epsilon:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            _diagnostic(
                                "UNCERTAIN_GEOMETRIC_PREDICATE",
                                "geometry.backend.python.intersect_surface_pair",
                                "Parallel surface vertices fall inside the uncertainty band",
                            ),
                        ),
                    )
                return OperationResult.ok(
                    SurfaceIntersectionSet(
                        traces=(),
                        point_contacts=(),
                        coplanar_overlaps=(),
                        model_revision=model_revision,
                    )
                )
            max_vertex_dist = max(
                float(np.max(dists_1_to_2)),
                float(np.max(dists_2_to_1)),
            )
            if max_vertex_dist > epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.intersect_surface_pair",
                            "Coplanar polygon vertices deviate from the support plane",
                        ),
                    ),
                )
        if relation.value == PlaneRelation.COPLANAR:
            first_frame = first.region.frame
            second_frame = second.region.frame
            first_polygon_local = readonly_float_array(
                first.region.outer_loop_uv,
                expected_shape=(None, 2),
            )
            second_polygon_local = readonly_float_array(
                second.region.outer_loop_uv,
                expected_shape=(None, 2),
            )
            first_basis = readonly_float_array(
                first_frame.basis_xyz,
                expected_shape=(3, 3),
            )
            second_basis = readonly_float_array(
                second_frame.basis_xyz,
                expected_shape=(3, 3),
            )
            first_polygon = first_polygon_local
            second_polygon_global = (
                second_polygon_local @ second_basis[:, :2].T
                + second_frame.origin_xyz
            )
            second_polygon = (
                second_polygon_global - first_frame.origin_xyz
            ) @ first_basis[:, :2]
            distance = _polygon_polygon_distance_2d(
                first_polygon,
                second_polygon,
            )
            if distance <= epsilon:
                if self._capabilities.coplanar_overlaps:
                    intersection = convex_polygon_intersection(
                        first_polygon,
                        second_polygon,
                        epsilon,
                    )
                    edge_segments = _coplanar_edge_overlap_segments(
                        first_polygon,
                        second_polygon,
                        epsilon,
                    )
                    if edge_segments:
                        traces = []
                        for start_uv, end_uv in edge_segments:
                            start_xyz = (
                                start_uv @ first_basis[:, :2].T
                                + first_frame.origin_xyz
                            )
                            end_xyz = (
                                end_uv @ first_basis[:, :2].T
                                + first_frame.origin_xyz
                            )
                            traces.append(
                                IntersectionTrace(
                                    trace_id=TraceId(-1),
                                    start_xyz=start_xyz,
                                    end_xyz=end_xyz,
                                    surface_ids=(first.surface_id, second.surface_id),
                                )
                            )
                        return OperationResult.ok(
                            SurfaceIntersectionSet(
                                traces=tuple(traces),
                                point_contacts=(),
                                coplanar_overlaps=(),
                                model_revision=model_revision,
                            )
                        )
                    if len(intersection) >= 3:
                        area = abs(float(
                            sum(
                                point[0] * following[1] - following[0] * point[1]
                                for point, following in zip(
                                    intersection,
                                    list(intersection)[1:] + list(intersection)[:1],
                                )
                            )
                        )) / 2.0
                        if area > epsilon * epsilon:
                            overlap_region = PolygonRegion(
                                frame=first_frame,
                                outer_loop_uv=intersection,
                            )
                            return OperationResult.ok(
                                SurfaceIntersectionSet(
                                    traces=(),
                                    point_contacts=(),
                                    coplanar_overlaps=(
                                        CoplanarOverlap(
                                            surface_ids=(
                                                first.surface_id,
                                                second.surface_id,
                                            ),
                                            region=overlap_region,
                                        ),
                                    ),
                                    model_revision=model_revision,
                                )
                            )
                    return OperationResult.ok(
                        SurfaceIntersectionSet(
                            traces=(),
                            point_contacts=(),
                            coplanar_overlaps=(),
                            model_revision=model_revision,
                        )
                    )
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        _diagnostic(
                            "UNSUPPORTED_COPLANAR_OVERLAP",
                            "geometry.backend.python.intersect_surface_pair",
                            "Coplanar contact or overlap is unsupported in P0",
                        ),
                    ),
                )
            if distance <= 10.0 * epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.intersect_surface_pair",
                            "Coplanar polygon distance is uncertain",
                        ),
                    ),
                )
            return OperationResult.ok(
                SurfaceIntersectionSet(
                    traces=(),
                    point_contacts=(),
                    coplanar_overlaps=(),
                    model_revision=model_revision,
                )
            )

        first_normal = readonly_float_array(
            first_plane.unit_normal_xyz,
            expected_shape=(3,),
        )
        second_normal = readonly_float_array(
            second_plane.unit_normal_xyz,
            expected_shape=(3,),
        )
        direction = np.cross(first_normal, second_normal)
        direction_norm = float(np.linalg.norm(direction))
        if direction_norm <= angle_epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_surface_pair",
                        "Intersection line direction is uncertain",
                    ),
                ),
            )
        direction = readonly_float_array(
            direction / direction_norm,
            expected_shape=(3,),
        )

        reference_origin = (
            readonly_float_array(first_plane.origin_xyz, expected_shape=(3,))
            + readonly_float_array(second_plane.origin_xyz, expected_shape=(3,))
        ) * 0.5
        matrix = np.vstack((first_normal, second_normal))
        rhs = np.array(
            [
                float(
                    np.dot(
                        first_normal,
                        first_plane.origin_xyz - reference_origin,
                    )
                ),
                float(
                    np.dot(
                        second_normal,
                        second_plane.origin_xyz - reference_origin,
                    )
                ),
            ]
        )
        coefficient_matrix = np.linalg.pinv(matrix)
        point_xy = reference_origin + coefficient_matrix @ rhs
        point_xy = readonly_float_array(point_xy, expected_shape=(3,))
        residual = max(
            abs(float(np.dot(first_normal, point_xy - first_plane.origin_xyz))),
            abs(float(np.dot(second_normal, point_xy - second_plane.origin_xyz))),
        )
        if residual > epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_surface_pair",
                        "Intersection line point residual exceeds P0 tolerance",
                    ),
                ),
            )

        if (
            self._capabilities.concave_polygons
            or self._capabilities.faces_with_holes
            or first.region.hole_loops_uv
            or second.region.hole_loops_uv
        ):
            per_region_intervals: list[list[tuple[float, float]]] = []
            for region in (first.region, second.region):
                frame = region.frame
                frame_origin = readonly_float_array(
                    frame.origin_xyz,
                    expected_shape=(3,),
                )
                basis_xyz = readonly_float_array(
                    frame.basis_xyz,
                    expected_shape=(3, 3),
                )
                point2 = ((point_xy - frame_origin) @ basis_xyz)[:2]
                direction2 = (direction @ basis_xyz)[:2]
                clipped_list = _clip_line_to_polygon_with_holes_2d(
                    point2,
                    direction2,
                    region,
                    epsilon,
                )
                if clipped_list is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                                "INPUT_DEGENERATE_FACE",
                                "geometry.backend.python.intersect_surface_pair",
                                "Polygon triangulation failed during surface intersection",
                                Severity.ERROR,
                            ),
                        ),
                    )
                per_region_intervals.append(clipped_list)

            common_intervals = _intersect_1d_interval_lists(
                per_region_intervals[0],
                per_region_intervals[1],
                epsilon,
            )
            traces_out: list[IntersectionTrace] = []
            contacts_out: list[PointContact] = []
            for t_start, t_end in common_intervals:
                span = t_end - t_start
                if span > 10.0 * epsilon:
                    traces_out.append(
                        IntersectionTrace(
                            trace_id=TraceId(-1),
                            start_xyz=readonly_float_array(
                                point_xy + t_start * direction,
                                expected_shape=(3,),
                            ),
                            end_xyz=readonly_float_array(
                                point_xy + t_end * direction,
                                expected_shape=(3,),
                            ),
                            surface_ids=(first.surface_id, second.surface_id),
                        )
                    )
                elif abs(span) <= epsilon:
                    midpoint = readonly_float_array(
                        point_xy + 0.5 * (t_start + t_end) * direction,
                        expected_shape=(3,),
                    )
                    contacts_out.append(
                        PointContact(
                            xyz=midpoint,
                            surface_ids=(first.surface_id, second.surface_id),
                        )
                    )
                else:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            _diagnostic(
                                "UNCERTAIN_GEOMETRIC_PREDICATE",
                                "geometry.backend.python.intersect_surface_pair",
                                "Intersection segment length lies in the uncertainty band",
                            ),
                        ),
                    )
            return OperationResult.ok(
                SurfaceIntersectionSet(
                    traces=tuple(traces_out),
                    point_contacts=tuple(contacts_out),
                    coplanar_overlaps=(),
                    model_revision=model_revision,
                )
            )

        parameter_min = -float("inf")
        parameter_max = float("inf")
        parallel_gray_zone = False

        for region, line_point in (
            (first.region, point_xy),
            (second.region, point_xy),
        ):
            frame = region.frame
            frame_origin = readonly_float_array(
                frame.origin_xyz,
                expected_shape=(3,),
            )
            basis_xyz = readonly_float_array(
                frame.basis_xyz,
                expected_shape=(3, 3),
            )
            point_local = (line_point - frame_origin) @ basis_xyz
            direction_local = direction @ basis_xyz
            point2 = point_local[:2]
            direction2 = direction_local[:2]
            polygon = readonly_float_array(
                region.outer_loop_uv,
                expected_shape=(None, 2),
            )

            for index in range(polygon.shape[0]):
                start = polygon[index]
                end = polygon[(index + 1) % polygon.shape[0]]
                edge = end - start
                edge_len = float(np.linalg.norm(edge))
                if edge_len == 0.0:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                                "INPUT_DEGENERATE_FACE",
                                "geometry.backend.python.intersect_surface_pair",
                                "Polygon edge has zero length",
                                Severity.ERROR,
                            ),
                        ),
                    )
                edge_unit = edge / edge_len
                d_signed = _cross_2d(edge_unit, point2 - start)
                sin_phi = _cross_2d(edge_unit, direction2)
                if abs(sin_phi) <= 1e-12:
                    if d_signed < -10.0 * epsilon:
                        return OperationResult.ok(
                            SurfaceIntersectionSet(
                                traces=(),
                                point_contacts=(),
                                coplanar_overlaps=(),
                                model_revision=model_revision,
                            )
                        )
                    if d_signed < -epsilon:
                        parallel_gray_zone = True
                    continue
                parameter = -d_signed / sin_phi
                if sin_phi > 0.0:
                    parameter_min = max(parameter_min, parameter)
                else:
                    parameter_max = min(parameter_max, parameter)
                if parameter_min - parameter_max > 10.0 * epsilon:
                    return OperationResult.ok(
                        SurfaceIntersectionSet(
                            traces=(),
                            point_contacts=(),
                            coplanar_overlaps=(),
                            model_revision=model_revision,
                        )
                    )

        if parameter_min == -float("inf") or parameter_max == float("inf"):
            return OperationResult.ok(
                SurfaceIntersectionSet(
                    traces=(),
                    point_contacts=(),
                    coplanar_overlaps=(),
                    model_revision=model_revision,
                )
            )

        delta = parameter_max - parameter_min
        if delta < -10.0 * epsilon:
            return OperationResult.ok(
                SurfaceIntersectionSet(
                    traces=(),
                    point_contacts=(),
                    coplanar_overlaps=(),
                    model_revision=model_revision,
                )
            )
        if delta < -epsilon or parallel_gray_zone:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_surface_pair",
                        "Intersection segment boundary classification is uncertain",
                    ),
                ),
            )
        if abs(delta) <= epsilon:
            midpoint = readonly_float_array(
                point_xy + (parameter_min + parameter_max) * 0.5 * direction,
                expected_shape=(3,),
            )
            midpoint_residual = max(
                abs(float(np.dot(first_normal, midpoint - first_plane.origin_xyz))),
                abs(float(np.dot(second_normal, midpoint - second_plane.origin_xyz))),
            )
            if midpoint_residual > epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.intersect_surface_pair",
                            "Point contact plane residual exceeds P0 tolerance",
                        ),
                    ),
                )
            return OperationResult.ok(
                SurfaceIntersectionSet(
                    traces=(),
                    point_contacts=(
                        PointContact(
                            xyz=midpoint,
                            surface_ids=(
                                first.surface_id,
                                second.surface_id,
                            ),
                        ),
                    ),
                    coplanar_overlaps=(),
                    model_revision=model_revision,
                )
            )
        if delta <= 10.0 * epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_surface_pair",
                        "Finite intersection segment length is uncertain",
                    ),
                ),
            )

        start_xyz = readonly_float_array(
            point_xy + parameter_min * direction,
            expected_shape=(3,),
        )
        end_xyz = readonly_float_array(
            point_xy + parameter_max * direction,
            expected_shape=(3,),
        )
        endpoint_residual = max(
            abs(float(np.dot(first_normal, start_xyz - first_plane.origin_xyz))),
            abs(float(np.dot(second_normal, start_xyz - second_plane.origin_xyz))),
            abs(float(np.dot(first_normal, end_xyz - first_plane.origin_xyz))),
            abs(float(np.dot(second_normal, end_xyz - second_plane.origin_xyz))),
        )
        if endpoint_residual > epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_surface_pair",
                        "Intersection trace endpoint residual exceeds P0 tolerance",
                    ),
                ),
            )
        return OperationResult.ok(
            SurfaceIntersectionSet(
                traces=(
                    IntersectionTrace(
                        trace_id=TraceId(0),
                        start_xyz=start_xyz,
                        end_xyz=end_xyz,
                        surface_ids=(
                            first.surface_id,
                            second.surface_id,
                        ),
                    ),
                ),
                point_contacts=(),
                coplanar_overlaps=(),
                model_revision=model_revision,
            )
        )

    def intersect_traces(
        self,
        first: IntersectionTrace,
        second: IntersectionTrace,
        support: CuttingSurface,
    ) -> OperationResult[tuple[IntersectionEvent, ...]]:
        epsilon = self._tolerances.position_residual_m
        first_start = readonly_float_array(first.start_xyz, expected_shape=(3,))
        first_end = readonly_float_array(first.end_xyz, expected_shape=(3,))
        second_start = readonly_float_array(second.start_xyz, expected_shape=(3,))
        second_end = readonly_float_array(second.end_xyz, expected_shape=(3,))

        if isinstance(support.region, EllipseRegion):
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    _diagnostic(
                        "UNSUPPORTED_GEOMETRY",
                        "geometry.backend.python.intersect_traces",
                        "Analytic support regions are unsupported in P0",
                    ),
                ),
            )

        frame = support.region.frame
        basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
        first_start_2d = np.zeros(2, dtype=np.float64)
        first_end_2d = ((first_end - first_start) @ basis)[:2]
        second_start_2d = ((second_start - first_start) @ basis)[:2]
        second_end_2d = ((second_end - first_start) @ basis)[:2]

        first_minimum = np.minimum(first_start_2d, first_end_2d)
        first_maximum = np.maximum(first_start_2d, first_end_2d)
        second_minimum = np.minimum(second_start_2d, second_end_2d)
        second_maximum = np.maximum(second_start_2d, second_end_2d)
        minimum_separation = np.maximum(
            np.maximum(first_minimum - second_maximum, 0.0),
            np.maximum(second_minimum - first_maximum, 0.0),
        )
        if float(np.max(minimum_separation)) > 10.0 * epsilon:
            return OperationResult.ok(())

        first_direction = first_end_2d - first_start_2d
        second_direction = second_end_2d - second_start_2d
        first_direction_norm = float(np.linalg.norm(first_direction))
        second_direction_norm = float(np.linalg.norm(second_direction))
        if first_direction_norm <= epsilon or second_direction_norm <= epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_traces",
                        "Trace direction is numerically degenerate",
                    ),
                ),
            )
        first_unit = first_direction / first_direction_norm
        second_unit = second_direction / second_direction_norm
        unit_denominator = _cross_2d(first_unit, second_unit)
        denominator = _cross_2d(first_direction, second_direction)

        angle_epsilon = self._tolerances.angle_rad
        combined_surface_ids = tuple(
            dict.fromkeys((*first.surface_ids, *second.surface_ids))
        )

        def _residual_uncertain(candidate_xyz: np.ndarray) -> OperationResult[tuple[IntersectionEvent, ...]] | None:
            plane_dist = abs(
                float(np.dot(candidate_xyz - frame.origin_xyz, basis[:, 2]))
            )
            dist_first = _point_segment_distance(candidate_xyz, first_start, first_end)
            dist_second = _point_segment_distance(candidate_xyz, second_start, second_end)
            if max(plane_dist, dist_first, dist_second) > epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.intersect_traces",
                            "Trace intersection point violates 3D segment or support-plane residual",
                        ),
                    ),
                )
            return None

        if abs(unit_denominator) <= 1e-2 * angle_epsilon:
            d0 = abs(_cross_2d(first_unit, second_start_2d - first_start_2d))
            d1 = abs(_cross_2d(first_unit, second_end_2d - first_start_2d))
            if min(d0, d1) > 10.0 * epsilon:
                return OperationResult.ok(())
            if max(d0, d1) > epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.intersect_traces",
                            "Collinear trace separation is uncertain",
                        ),
                    ),
                )
            first_parameter_0 = 0.0
            first_parameter_1 = 1.0
            second_parameter_0 = float(
                np.dot(second_start_2d - first_start_2d, first_direction)
                / max(float(np.dot(first_direction, first_direction)), 1e-30)
            )
            second_parameter_1 = float(
                np.dot(second_end_2d - first_start_2d, first_direction)
                / max(float(np.dot(first_direction, first_direction)), 1e-30)
            )
            start = max(first_parameter_0, min(second_parameter_0, second_parameter_1))
            end = min(first_parameter_1, max(second_parameter_0, second_parameter_1))
            physical_overlap = (end - start) * first_direction_norm
            midpoint_parameter = (start + end) * 0.5
            midpoint_2d = first_start_2d + midpoint_parameter * first_direction
            midpoint_xyz = readonly_float_array(
                first_start
                + midpoint_2d[0] * basis[:, 0]
                + midpoint_2d[1] * basis[:, 1],
                expected_shape=(3,),
            )
            if physical_overlap < -10.0 * epsilon:
                return OperationResult.ok(())
            if physical_overlap < -epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.intersect_traces",
                            "Collinear trace endpoint gap is uncertain",
                        ),
                    ),
                )
            if physical_overlap > 10.0 * epsilon:
                if self._capabilities.multi_surface_edges:
                    return OperationResult.ok(())
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        _diagnostic(
                            "UNSUPPORTED_MULTI_SURFACE_EVENT",
                            "geometry.backend.python.intersect_traces",
                            "Collinear trace overlap is unsupported in P0",
                        ),
                    ),
                )
            if physical_overlap > epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.intersect_traces",
                            "Collinear trace overlap is uncertain",
                        ),
                    ),
                )
            residual_error = _residual_uncertain(midpoint_xyz)
            if residual_error is not None:
                return residual_error
            return OperationResult.ok(
                (
                    IntersectionEvent(
                        xyz=midpoint_xyz,
                        incident_surface_ids=combined_surface_ids,
                        incident_trace_ids=(first.trace_id, second.trace_id),
                    ),
                )
            )
        if abs(unit_denominator) <= angle_epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_traces",
                        "Trace directions are in the angular uncertainty band",
                    ),
                ),
            )

        offset = second_start_2d - first_start_2d
        first_parameter = _cross_2d(offset, second_direction) / denominator
        second_parameter = _cross_2d(offset, first_direction) / denominator

        overshoot_first = max(0.0, -first_parameter, first_parameter - 1.0) * first_direction_norm
        overshoot_second = max(0.0, -second_parameter, second_parameter - 1.0) * second_direction_norm
        max_overshoot = max(overshoot_first, overshoot_second)
        if max_overshoot > 10.0 * epsilon:
            return OperationResult.ok(())
        if max_overshoot > epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.intersect_traces",
                        "Trace endpoint intersection falls in the uncertainty band",
                    ),
                ),
            )

        clamped_first = max(0.0, min(1.0, first_parameter))
        point_2d = first_start_2d + clamped_first * first_direction
        point_xyz = readonly_float_array(
            first_start
            + point_2d[0] * basis[:, 0]
            + point_2d[1] * basis[:, 1],
            expected_shape=(3,),
        )
        residual_error = _residual_uncertain(point_xyz)
        if residual_error is not None:
            return residual_error
        return OperationResult.ok(
            (
                IntersectionEvent(
                    xyz=point_xyz,
                    incident_surface_ids=combined_surface_ids,
                    incident_trace_ids=(first.trace_id, second.trace_id),
                ),
            )
        )

    def solve_three_planes(
        self,
        planes: tuple[Plane, Plane, Plane],
    ) -> OperationResult[np.ndarray]:
        epsilon = self._tolerances.position_residual_m
        angle_epsilon = self._tolerances.angle_rad
        normals = np.vstack(
            [
                readonly_float_array(plane.unit_normal_xyz, expected_shape=(3,))
                for plane in planes
            ]
        )
        origins = np.vstack(
            [
                readonly_float_array(plane.origin_xyz, expected_shape=(3,))
                for plane in planes
            ]
        )
        reference = readonly_float_array(
            np.mean(origins, axis=0),
            expected_shape=(3,),
        )
        shifted_rhs = np.einsum("ij,ij->i", normals, origins - reference)
        _, singular_values, _ = np.linalg.svd(normals, full_matrices=False)
        sigma_1 = float(singular_values[0])
        sigma_3 = float(singular_values[-1])

        if sigma_3 <= 1e-2 * angle_epsilon * sigma_1:
            least_squares = np.linalg.lstsq(
                normals,
                shifted_rhs,
                rcond=1e-2 * angle_epsilon,
            )[0]
            residual = float(
                np.max(
                    np.abs(
                        normals @ least_squares - shifted_rhs
                    )
                )
            )
            if residual <= epsilon:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        _diagnostic(
                            "UNSUPPORTED_MULTI_SURFACE_EVENT",
                            "geometry.backend.python.solve_three_planes",
                            "Three planes share a line or plane",
                        ),
                    ),
                )
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    _diagnostic(
                        "INPUT_DEGENERATE_FACE",
                        "geometry.backend.python.solve_three_planes",
                        "Three-plane system has no compatible solution",
                        Severity.ERROR,
                    ),
                ),
            )

        if sigma_3 <= angle_epsilon * sigma_1:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.solve_three_planes",
                        "Three-plane system is ill-conditioned",
                    ),
                ),
            )

        try:
            solution = np.linalg.solve(normals, shifted_rhs)
        except np.linalg.LinAlgError:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.solve_three_planes",
                        "Three-plane solve failed",
                    ),
                ),
            )
        point = readonly_float_array(
            reference + solution,
            expected_shape=(3,),
        )
        residual = max(
            abs(
                float(
                    np.dot(normals[index], point - origins[index])
                )
            )
            for index in range(3)
        )
        if residual > epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.solve_three_planes",
                        "Three-plane solution residual exceeds P0 tolerance",
                    ),
                ),
            )
        return OperationResult.ok(point)

    def point_in_surface(
        self,
        point_xyz: np.ndarray,
        surface: SurfaceRegion,
    ) -> OperationResult[int]:
        epsilon = self._tolerances.position_residual_m
        point = readonly_float_array(point_xyz, expected_shape=(3,))
        if isinstance(surface, EllipseRegion):
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    _diagnostic(
                        "UNSUPPORTED_GEOMETRY",
                        "geometry.backend.python.point_in_surface",
                        "EllipseRegion is unsupported in P0",
                    ),
                ),
            )
        if surface.hole_loops_uv and not self._capabilities.faces_with_holes:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    _diagnostic(
                        "UNSUPPORTED_GEOMETRY",
                        "geometry.backend.python.point_in_surface",
                        "Faces with holes are unsupported in P0",
                    ),
                ),
            )

        frame = surface.frame
        origin = readonly_float_array(frame.origin_xyz, expected_shape=(3,))
        basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
        local = (point - origin) @ basis
        plane_distance = abs(float(local[2]))
        exact_plane_sign = plane_sign_exact(
            tuple(point),
            tuple(origin),
            tuple(basis[:, 2]),
        )
        if exact_plane_sign == 0:
            plane_distance = 0.0
        else:
            if plane_distance > 10.0 * epsilon:
                return OperationResult.ok(-1)
            if plane_distance > epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        _diagnostic(
                            "UNCERTAIN_GEOMETRIC_PREDICATE",
                            "geometry.backend.python.point_in_surface",
                            "Point is in the support-plane uncertainty band",
                        ),
                    ),
                )

        polygon = readonly_float_array(
            surface.outer_loop_uv,
            expected_shape=(None, 2),
        )
        holes = [
            readonly_float_array(hole, expected_shape=(None, 2))
            for hole in surface.hole_loops_uv
        ]
        point2 = local[:2]
        minimum_distance = float("inf")
        for loop in (polygon, *holes):
            for index in range(loop.shape[0]):
                start = loop[index]
                end = loop[(index + 1) % loop.shape[0]]
                minimum_distance = min(
                    minimum_distance,
                    _point_segment_distance(point2, start, end),
                )
        if minimum_distance <= epsilon:
            return OperationResult.ok(0)
        if minimum_distance <= 10.0 * epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.point_in_surface",
                        "Point is in the surface-edge uncertainty band",
                    ),
                ),
            )

        location = point_in_polygon_exact(
            tuple(point2),
            tuple(tuple(vertex) for vertex in polygon),
        )
        if location == 0:
            return OperationResult.ok(0)
        if location < 0:
            return OperationResult.ok(-1)
        for hole in holes:
            hole_loc = point_in_polygon_exact(
                tuple(point2),
                tuple(tuple(vertex) for vertex in hole),
            )
            if hole_loc == 0:
                return OperationResult.ok(0)
            if hole_loc == 1:
                return OperationResult.ok(-1)
        return OperationResult.ok(1)

    def measure_shell(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
    ) -> OperationResult[GeometryMeasure]:
        if len(shell.face_uses) == 0:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    _diagnostic(
                        "INVALID_EDGE_INCIDENCE",
                        "geometry.backend.python.measure_shell",
                        "Shell has no face uses",
                        Severity.ERROR,
                    ),
                ),
            )

        vertices = {
            vertex.vertex_id: readonly_float_array(
                vertex.xyz,
                expected_shape=(3,),
            )
            for vertex in arrangement.network.vertices.vertices
        }
        edges = {
            edge.edge_id: edge
            for edge in arrangement.network.edges
        }
        faces = {
            face.face_id: face
            for face in arrangement.faces
        }

        triangles = []
        for face_use in shell.face_uses:
            face = faces.get(face_use.face_id)
            if face is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        _diagnostic(
                            "INVALID_EDGE_INCIDENCE",
                            "geometry.backend.python.measure_shell",
                            "Shell references an unknown face",
                            Severity.ERROR,
                        ),
                    ),
                )
            if face.inner_loops and not self._capabilities.faces_with_holes:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        _diagnostic(
                            "UNSUPPORTED_GEOMETRY",
                            "geometry.backend.python.measure_shell",
                            "Faces with holes are unsupported in P0",
                        ),
                    ),
                )
            outer_res = _extract_loop_coordinates(
                face.outer_loop.edge_ids,
                face_use.orientation,
                edges,
                vertices,
                "geometry.backend.python.measure_shell",
            )
            if not outer_res.is_success or outer_res.value is None:
                return outer_res  # type: ignore[return-value]
            hole_coords_list: list[list[np.ndarray]] = []
            for inner_loop in face.inner_loops:
                inner_res = _extract_loop_coordinates(
                    inner_loop.edge_ids,
                    face_use.orientation,
                    edges,
                    vertices,
                    "geometry.backend.python.measure_shell",
                )
                if not inner_res.is_success or inner_res.value is None:
                    return inner_res  # type: ignore[return-value]
                hole_coords_list.append(inner_res.value)
            face_triangles = _triangulate_polygon_3d(
                outer_res.value,
                hole_coords_list=hole_coords_list,
            )
            if face_triangles is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        _diagnostic(
                            "INVALID_EDGE_INCIDENCE",
                            "geometry.backend.python.measure_shell",
                            "Face polygon triangulation failed",
                            Severity.ERROR,
                        ),
                    ),
                )
            triangles.extend(face_triangles)

        if not triangles:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    _diagnostic(
                        "INVALID_EDGE_INCIDENCE",
                        "geometry.backend.python.measure_shell",
                        "No triangles could be constructed for the shell",
                        Severity.ERROR,
                    ),
                ),
            )

        volume_reference = triangles[0][0]
        volume = 0.0
        for first, second, third in triangles:
            relative_first = first - volume_reference
            relative_second = second - volume_reference
            relative_third = third - volume_reference
            volume += float(
                np.dot(
                    relative_first,
                    np.cross(relative_second, relative_third),
                )
            ) / 6.0
        return OperationResult.ok(
            GeometryMeasure(
                value=volume,
                unit="m^3",
                method="float64_ear_clipping_signed_tetrahedra",
                estimated_abs_error=None,
            )
        )

    def point_in_block(
        self,
        point_xyz: np.ndarray,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[int]:
        epsilon = self._tolerances.position_residual_m
        point = readonly_float_array(point_xyz, expected_shape=(3,))

        shells = {s.shell_id: s for s in system.shells}
        shell = shells.get(block.outer_shell_id)
        if shell is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    _diagnostic(
                        "INVALID_EDGE_INCIDENCE",
                        "geometry.backend.python.point_in_block",
                        "Block references an unknown outer shell",
                        Severity.ERROR,
                    ),
                ),
            )

        if block.cavity_shell_ids and not self._capabilities.multiple_shells:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    _diagnostic(
                        "UNSUPPORTED_MULTIPLE_SHELLS",
                        "geometry.backend.python.point_in_block",
                        "Blocks with cavity shells are unsupported in P0",
                    ),
                ),
            )

        active_shells = [shell]
        for cavity_shell_id in block.cavity_shell_ids:
            cav_shell = shells.get(cavity_shell_id)
            if cav_shell is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        _diagnostic(
                            "INVALID_EDGE_INCIDENCE",
                            "geometry.backend.python.point_in_block",
                            "Block references an unknown cavity shell",
                            Severity.ERROR,
                        ),
                    ),
                )
            active_shells.append(cav_shell)

        faces = {
            face.face_id: face
            for face in system.arrangement.faces
        }
        vertices = {
            vertex.vertex_id: readonly_float_array(
                vertex.xyz,
                expected_shape=(3,),
            )
            for vertex in system.arrangement.network.vertices.vertices
        }
        edges = {
            edge.edge_id: edge
            for edge in system.arrangement.network.edges
        }

        triangles = []
        for active_shell in active_shells:
            for face_use in active_shell.face_uses:
                face = faces.get(face_use.face_id)
                if face is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                                "INVALID_EDGE_INCIDENCE",
                                "geometry.backend.python.point_in_block",
                                "Block shell references an unknown face",
                                Severity.ERROR,
                            ),
                        ),
                    )
                if face.inner_loops and not self._capabilities.faces_with_holes:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            _diagnostic(
                                "UNSUPPORTED_GEOMETRY",
                                "geometry.backend.python.point_in_block",
                                "Faces with holes are unsupported in P0",
                            ),
                        ),
                    )
                outer_res = _extract_loop_coordinates(
                    face.outer_loop.edge_ids,
                    face_use.orientation,
                    edges,
                    vertices,
                    "geometry.backend.python.point_in_block",
                )
                if not outer_res.is_success or outer_res.value is None:
                    return outer_res  # type: ignore[return-value]
                hole_coords_list: list[list[np.ndarray]] = []
                for inner_loop in face.inner_loops:
                    inner_res = _extract_loop_coordinates(
                        inner_loop.edge_ids,
                        face_use.orientation,
                        edges,
                        vertices,
                        "geometry.backend.python.point_in_block",
                    )
                    if not inner_res.is_success or inner_res.value is None:
                        return inner_res  # type: ignore[return-value]
                    hole_coords_list.append(inner_res.value)
                face_triangles = _triangulate_polygon_3d(
                    outer_res.value,
                    hole_coords_list=hole_coords_list,
                )
                if face_triangles is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                                "INVALID_EDGE_INCIDENCE",
                                "geometry.backend.python.point_in_block",
                                "Face polygon triangulation failed",
                                Severity.ERROR,
                            ),
                        ),
                    )
                triangles.extend(face_triangles)

        if not triangles:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.point_in_block",
                        "No triangular shell geometry is available",
                    ),
                ),
            )

        minimum_distance = float("inf")
        winding = 0.0
        for first, second, third in triangles:
            minimum_distance = min(
                minimum_distance,
                _distance_point_triangle(point, first, second, third),
            )
            a = first - point
            b = second - point
            c = third - point
            a_norm = float(np.linalg.norm(a))
            b_norm = float(np.linalg.norm(b))
            c_norm = float(np.linalg.norm(c))
            denominator = (
                a_norm * b_norm * c_norm
                + float(np.dot(a, b)) * c_norm
                + float(np.dot(b, c)) * a_norm
                + float(np.dot(c, a)) * b_norm
            )
            winding += 2.0 * math.atan2(
                float(np.dot(a, np.cross(b, c))),
                denominator,
            )
        winding /= 4.0 * math.pi

        if minimum_distance <= epsilon:
            return OperationResult.ok(0)
        if minimum_distance <= 10.0 * epsilon:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    _diagnostic(
                        "UNCERTAIN_GEOMETRIC_PREDICATE",
                        "geometry.backend.python.point_in_block",
                        "Point is in the shell boundary uncertainty band",
                    ),
                ),
            )
        if abs(winding - 1.0) <= 1e-3:
            return OperationResult.ok(1)
        if abs(winding) <= 1e-3:
            return OperationResult.ok(-1)
        return OperationResult.stop(
            OperationStatus.UNCERTAIN,
            diagnostics=(
                _diagnostic(
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    "geometry.backend.python.point_in_block",
                    "Solid-angle winding did not identify interior or exterior",
                ),
            ),
        )

    def clip_surface_to_block(
        self,
        surface: SurfaceRegion,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[SurfaceClipResult]:
        if not self._capabilities.fracture_embedding:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    _diagnostic(
                        "UNSUPPORTED_GEOMETRY",
                        "geometry.backend.python.clip_surface_to_block",
                        "Fracture embedding capability is disabled",
                    ),
                ),
            )
        return _clip_surface_to_block(
            surface,
            block,
            system,
            faces_with_holes=self._capabilities.faces_with_holes,
            multiple_shells=self._capabilities.multiple_shells,
            position_tolerance=self._tolerances.position_residual_m,
            area_tolerance=self._tolerances.degenerate_area_m2,
            point_in_block=self.point_in_block,
        )


def _distance_point_segment(
    point: np.ndarray,
    start: np.ndarray,
    end: np.ndarray,
) -> float:
    return _point_segment_distance(point, start, end)


def _distance_point_triangle(
    point: np.ndarray,
    first: np.ndarray,
    second: np.ndarray,
    third: np.ndarray,
) -> float:
    ab = second - first
    ac = third - first
    normal = np.cross(ab, ac)
    normal_squared = float(np.dot(normal, normal))
    if normal_squared == 0.0:
        return min(
            _distance_point_segment(point, first, second),
            _distance_point_segment(point, second, third),
            _distance_point_segment(point, third, first),
        )

    normal = normal / math.sqrt(normal_squared)
    projected = point - float(np.dot(point - first, normal)) * normal

    ap = projected - first
    ab_dot = float(np.dot(ab, ab))
    ac_dot = float(np.dot(ac, ac))
    ab_ac = float(np.dot(ab, ac))
    ap_ab = float(np.dot(ap, ab))
    ap_ac = float(np.dot(ap, ac))
    determinant = ab_dot * ac_dot - ab_ac * ab_ac
    if determinant > 1e-30 * max(ab_dot * ac_dot, 1e-300):
        u = (ap_ab * ac_dot - ap_ac * ab_ac) / determinant
        v = (ap_ac * ab_dot - ap_ab * ab_ac) / determinant
        if u >= -1e-12 and v >= -1e-12 and u + v <= 1.0 + 1e-12:
            return abs(float(np.dot(point - first, normal)))

    return min(
        _distance_point_segment(point, first, second),
        _distance_point_segment(point, second, third),
        _distance_point_segment(point, third, first),
    )
