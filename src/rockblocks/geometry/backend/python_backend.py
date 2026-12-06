"""Python P0 geometry backend implementation."""

import math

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
    IntersectionEvent,
    IntersectionTrace,
    PointContact,
    SurfaceClipResult,
    SurfaceIntersectionSet,
)
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement
from rockblocks.domain.working import CuttingSurface
from rockblocks.geometry.arrays import readonly_float_array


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


def _segment_segment_distance(
    first_start: np.ndarray,
    first_end: np.ndarray,
    second_start: np.ndarray,
    second_end: np.ndarray,
) -> float:
    minimum = float("inf")
    minimum = min(
        minimum,
        _point_segment_distance(first_start, second_start, second_end),
        _point_segment_distance(first_end, second_start, second_end),
        _point_segment_distance(second_start, first_start, first_end),
        _point_segment_distance(second_end, first_start, first_end),
    )
    return minimum


def _point_in_convex_polygon_2d(point: np.ndarray, polygon: np.ndarray) -> bool:
    sign = 0
    for index in range(polygon.shape[0]):
        start = polygon[index]
        end = polygon[(index + 1) % polygon.shape[0]]
        cross = _cross_2d(end - start, point - start)
        if abs(cross) <= 1e-12:
            continue
        current_sign = 1 if cross > 0.0 else -1
        if sign == 0:
            sign = current_sign
        elif sign != current_sign:
            return False
    return True


def _polygon_polygon_distance_2d(first: np.ndarray, second: np.ndarray) -> float:
    minimum = float("inf")
    if _point_in_convex_polygon_2d(first[0], second):
        return 0.0
    if _point_in_convex_polygon_2d(second[0], first):
        return 0.0
    for first_index in range(first.shape[0]):
        first_start = first[first_index]
        first_end = first[(first_index + 1) % first.shape[0]]
        for second_index in range(second.shape[0]):
            second_start = second[second_index]
            second_end = second[(second_index + 1) % second.shape[0]]
            minimum = min(
                minimum,
                _segment_segment_distance(
                    first_start,
                    first_end,
                    second_start,
                    second_end,
                ),
            )
    return minimum


def _polygon_bbox(region: PolygonRegion) -> tuple[np.ndarray, np.ndarray]:
    points = readonly_float_array(
        region.outer_loop_uv,
        expected_shape=(None, 2),
    )
    global_points = points @ region.frame.basis_xyz[:, :2].T + region.frame.origin_xyz
    return np.min(global_points, axis=0), np.max(global_points, axis=0)


class PythonGeometryBackend:
    def __init__(self, tolerances: ToleranceConfig) -> None:
        self._tolerances = tolerances
        self._name = "python"
        self._version = "0.1.0"
        self._capabilities = P0_CAPABILITIES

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

        first_plane = _cutting_surface_plane(first)
        second_plane = _cutting_surface_plane(second)
        relation = self.classify_planes(first_plane, second_plane)
        if not relation.is_success:
            return relation
        if relation.value == PlaneRelation.PARALLEL_DISJOINT:
            return OperationResult.ok(
                SurfaceIntersectionSet(
                    traces=(),
                    point_contacts=(),
                    coplanar_overlaps=(),
                    model_revision=model_revision,
                )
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

        parameter_min = -float("inf")
        parameter_max = float("inf")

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
                numerator = _cross_2d(edge, point2 - start)
                denominator = _cross_2d(edge, direction2)
                if abs(denominator) <= 1e-14:
                    if numerator < -epsilon:
                        return OperationResult.ok(
                            SurfaceIntersectionSet(
                                traces=(),
                                point_contacts=(),
                                coplanar_overlaps=(),
                                model_revision=model_revision,
                            )
                        )
                    continue
                parameter = -numerator / denominator
                if denominator > 0.0:
                    parameter_min = max(parameter_min, parameter)
                else:
                    parameter_max = min(parameter_max, parameter)
                if parameter_min > parameter_max:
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
        if delta < -epsilon:
            return OperationResult.ok(
                SurfaceIntersectionSet(
                    traces=(),
                    point_contacts=(),
                    coplanar_overlaps=(),
                    model_revision=model_revision,
                )
            )
        if abs(delta) <= epsilon:
            midpoint = readonly_float_array(
                point_xy + (parameter_min + parameter_max) * 0.5 * direction,
                expected_shape=(3,),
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
        if abs(unit_denominator) <= 1e-2 * angle_epsilon:
            distance = abs(
                _cross_2d(first_direction, second_start_2d - first_start_2d)
                / max(float(np.linalg.norm(first_direction)), 1e-15)
            )
            if distance > 10.0 * epsilon:
                return OperationResult.ok(())
            if distance > epsilon:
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
                / max(float(np.dot(first_direction, first_direction)), 1e-15)
            )
            second_parameter_1 = float(
                np.dot(second_end_2d - first_start_2d, first_direction)
                / max(float(np.dot(first_direction, first_direction)), 1e-15)
            )
            start = max(first_parameter_0, min(second_parameter_0, second_parameter_1))
            end = min(first_parameter_1, max(second_parameter_0, second_parameter_1))
            if end - start < -epsilon:
                return OperationResult.ok(())
            overlap = end - start
            if overlap > 10.0 * epsilon:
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
            if overlap > epsilon:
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
            midpoint_parameter = (start + end) * 0.5
            midpoint_2d = first_start_2d + midpoint_parameter * first_direction
            midpoint_xyz = readonly_float_array(
                first_start
                + midpoint_2d[0] * basis[:, 0]
                + midpoint_2d[1] * basis[:, 1],
                expected_shape=(3,),
            )
            return OperationResult.ok(
                (
                    IntersectionEvent(
                        xyz=midpoint_xyz,
                        incident_surface_ids=(
                            *first.surface_ids,
                            *second.surface_ids,
                        ),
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

        if not (0.0 - epsilon <= first_parameter <= 1.0 + epsilon):
            return OperationResult.ok(())
        if not (0.0 - epsilon <= second_parameter <= 1.0 + epsilon):
            return OperationResult.ok(())

        point_2d = first_start_2d + first_parameter * first_direction
        point_xyz = readonly_float_array(
            first_start
            + point_2d[0] * basis[:, 0]
            + point_2d[1] * basis[:, 1],
            expected_shape=(3,),
        )
        return OperationResult.ok(
            (
                IntersectionEvent(
                    xyz=point_xyz,
                    incident_surface_ids=(
                        *first.surface_ids,
                        *second.surface_ids,
                    ),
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
            least_squares = np.linalg.lstsq(normals, shifted_rhs, rcond=None)[0]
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
                        "UNSUPPORTED_MULTI_SURFACE_EVENT",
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
        if surface.hole_loops_uv:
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
        point2 = local[:2]
        minimum_distance = float("inf")
        for index in range(polygon.shape[0]):
            start = polygon[index]
            end = polygon[(index + 1) % polygon.shape[0]]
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

        winding = 0.0
        for index in range(polygon.shape[0]):
            start = polygon[index] - point2
            end = polygon[(index + 1) % polygon.shape[0]] - point2
            winding += math.atan2(
                _cross_2d(start, end),
                float(np.dot(start, end)),
            )
        winding /= 2.0 * math.pi
        if abs(winding - 1.0) <= 1e-3:
            return OperationResult.ok(1)
        if abs(winding) <= 1e-3:
            return OperationResult.ok(-1)
        return OperationResult.stop(
            OperationStatus.UNCERTAIN,
            diagnostics=(
                _diagnostic(
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    "geometry.backend.python.point_in_surface",
                    "Winding angle did not identify interior or exterior",
                ),
            ),
        )

    def measure_shell(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
    ) -> OperationResult[GeometryMeasure]:
        epsilon = self._tolerances.position_residual_m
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
            vertex_ids = []
            if face_use.orientation == 1:
                ordered_edge_ids = face.outer_loop.edge_ids
            else:
                ordered_edge_ids = tuple(reversed(face.outer_loop.edge_ids))
            for edge_id in ordered_edge_ids:
                edge = edges.get(edge_id)
                if edge is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                                "INVALID_EDGE_INCIDENCE",
                                "geometry.backend.python.measure_shell",
                                "Shell references an unknown edge",
                                Severity.ERROR,
                            ),
                        ),
                    )
                if face_use.orientation == 1:
                    vertex_ids.append(edge.start_vertex_id)
                else:
                    vertex_ids.append(edge.end_vertex_id)
            coordinates = []
            for vertex_id in vertex_ids:
                if vertex_id not in vertices:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                                "INVALID_EDGE_INCIDENCE",
                                "geometry.backend.python.measure_shell",
                                "Shell references an unknown vertex",
                                Severity.ERROR,
                            ),
                        ),
                    )
                coordinates.append(vertices[vertex_id])
            if len(coordinates) < 3:
                continue
            for index in range(1, len(coordinates) - 1):
                triangles.append(
                    (
                        coordinates[0],
                        coordinates[index],
                        coordinates[index + 1],
                    )
                )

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
                value=abs(volume),
                unit="m3",
                method="oriented_triangles",
                estimated_abs_error=epsilon * epsilon * epsilon,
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

        shell = next(
            (shell for shell in system.shells if shell.shell_id == block.outer_shell_id),
            None,
        )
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
        for face_use in shell.face_uses:
            face = faces.get(face_use.face_id)
            if face is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        _diagnostic(
                            "INVALID_EDGE_INCIDENCE",
                            "geometry.backend.python.point_in_block",
                            "Block shell references an unknown face",
                        ),
                    ),
                )
            polygon = []
            if face_use.orientation == 1:
                ordered_edge_ids = face.outer_loop.edge_ids
            else:
                ordered_edge_ids = tuple(reversed(face.outer_loop.edge_ids))
            for edge_id in ordered_edge_ids:
                edge = edges.get(edge_id)
                if edge is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                            "INVALID_EDGE_INCIDENCE",
                            "geometry.backend.python.point_in_block",
                            "Block shell references an unknown edge",
                            ),
                        ),
                    )
                vertex_id = (
                    edge.start_vertex_id
                    if face_use.orientation == 1
                    else edge.end_vertex_id
                )
                if vertex_id not in vertices:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            _diagnostic(
                                "INVALID_EDGE_INCIDENCE",
                                "geometry.backend.python.point_in_block",
                                "Block shell references an unknown vertex",
                            ),
                        ),
                    )
                polygon.append(vertices[vertex_id])
            if len(polygon) < 3:
                continue
            for index in range(1, len(polygon) - 1):
                triangles.append((polygon[0], polygon[index], polygon[index + 1]))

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
        return OperationResult.stop(
            OperationStatus.UNSUPPORTED,
            diagnostics=(
                _diagnostic(
                    "UNSUPPORTED_GEOMETRY",
                    "geometry.backend.python.clip_surface_to_block",
                    "P0 block clipping is unsupported",
                ),
            ),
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
    if determinant > 1e-12:
        u = (ap_ab * ac_dot - ap_ac * ab_ac) / determinant
        v = (ap_ac * ab_dot - ap_ab * ab_ac) / determinant
        if u >= -1e-12 and v >= -1e-12 and u + v <= 1.0 + 1e-12:
            return abs(float(np.dot(point - first, normal)))

    return min(
        _distance_point_segment(point, first, second),
        _distance_point_segment(point, second, third),
        _distance_point_segment(point, third, first),
    )
