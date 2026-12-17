"""Shell grouping."""

from dataclasses import dataclass
import math
from typing import Mapping, Sequence

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem, Shell
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import BoundaryRole, OperationStatus, Severity
from rockblocks.domain.ids import BlockId, ShellId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement, FaceUse
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry._triangulation import _triangulate_polygon_3d
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.geometry.backend.protocol import GeometryBackend


def _kv_point_key(point: np.ndarray, tol: float) -> tuple:
    raw = tuple(0.0 if float(c) == 0.0 else float(c) for c in point)
    if tol > 0.0 and 1.0 / tol <= float(2**52) and all(
        abs(c) / tol <= float(2**52) for c in raw
    ):
        quantized = tuple(int(math.floor(c / tol + 0.5)) for c in raw)
        return quantized, raw
    return raw


def _point_on_triangle(
    point: np.ndarray,
    first: np.ndarray,
    second: np.ndarray,
    third: np.ndarray,
    tolerance: float,
) -> bool:
    normal = np.cross(second - first, third - first)
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm <= tolerance:
        return False
    if abs(float(np.dot(point - first, normal / normal_norm))) > tolerance:
        return False

    edge_crosses = (
        np.cross(second - first, point - first),
        np.cross(third - second, point - second),
        np.cross(first - third, point - third),
    )
    normal_unit = normal / normal_norm
    signs = [
        float(np.dot(cross, normal_unit))
        for cross in edge_crosses
    ]
    return all(sign >= -tolerance for sign in signs) or all(
        sign <= tolerance for sign in signs
    )


def _ray_intersects_triangle(
    origin: np.ndarray,
    direction: np.ndarray,
    first: np.ndarray,
    second: np.ndarray,
    third: np.ndarray,
    tolerance: float,
) -> bool:
    edge_a = second - first
    edge_b = third - first
    cross_direction = np.cross(direction, edge_b)
    determinant = float(np.dot(edge_a, cross_direction))
    if abs(determinant) <= tolerance:
        return False
    inverse = 1.0 / determinant
    from_first = origin - first
    u = inverse * float(np.dot(from_first, cross_direction))
    if u < -tolerance or u > 1.0 + tolerance:
        return False
    cross_from_first = np.cross(from_first, edge_a)
    v = inverse * float(np.dot(direction, cross_from_first))
    if v < -tolerance or u + v > 1.0 + tolerance:
        return False
    distance = inverse * float(np.dot(edge_b, cross_from_first))
    return distance > tolerance


def _point_inside_original_solid(
    point: np.ndarray,
    working: WorkingModel,
    position_tolerance_m: float,
) -> bool:
    exterior_surfaces = [
        surface
        for surface in working.surfaces
        if BoundaryRole.ORIGINAL_EXTERIOR in surface.boundary_roles
    ]
    if not exterior_surfaces:
        return True

    triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    all_vertices: list[np.ndarray] = []
    for surface in exterior_surfaces:
        region = surface.region
        if not hasattr(region, "frame") or not hasattr(region, "outer_loop_uv"):
            continue
        origin = readonly_float_array(
            region.frame.origin_xyz,
            expected_shape=(3,),
        )
        basis = readonly_float_array(
            region.frame.basis_xyz,
            expected_shape=(3, 3),
        )
        outer_uv = np.asarray(region.outer_loop_uv, dtype=np.float64)
        holes_uv = tuple(
            np.asarray(loop, dtype=np.float64)
            for loop in getattr(region, "hole_loops_uv", ())
        )
        try:
            outer_xyz = np.asarray(
                [
                    origin
                    + float(uv[0]) * basis[:, 0]
                    + float(uv[1]) * basis[:, 1]
                    for uv in outer_uv
                ],
                dtype=np.float64,
            )
            hole_xyz = tuple(
                np.asarray(
                    [
                        origin
                        + float(uv[0]) * basis[:, 0]
                        + float(uv[1]) * basis[:, 1]
                        for uv in hole
                    ],
                    dtype=np.float64,
                )
                for hole in holes_uv
            )
        except (TypeError, ValueError, IndexError):
            continue
        all_vertices.extend(outer_xyz.tolist())
        all_vertices.extend(
            point.tolist()
            for hole in hole_xyz
            for point in hole
        )
        face_triangles = _triangulate_polygon_3d(
            tuple(outer_xyz),
            hole_coords_list=hole_xyz,
            area_tol=max(position_tolerance_m, 1e-12),
        )
        if face_triangles is None:
            continue
        triangles.extend(face_triangles)

    if not triangles:
        coordinates = np.asarray(all_vertices, dtype=np.float64)
        if coordinates.size == 0:
            return True
        minimum = np.min(coordinates, axis=0)
        maximum = np.max(coordinates, axis=0)
        return bool(
            np.all(point >= minimum - position_tolerance_m)
            and np.all(point <= maximum + position_tolerance_m)
        )

    tolerance = max(position_tolerance_m, 1e-12)
    for first, second, third in triangles:
        if _point_on_triangle(
            point,
            first,
            second,
            third,
            tolerance,
        ):
            return True

    minimum = np.min(
        np.vstack(
            (
                np.asarray([triangle[0] for triangle in triangles]),
                np.asarray([triangle[1] for triangle in triangles]),
                np.asarray([triangle[2] for triangle in triangles]),
            )
        ),
        axis=0,
    )
    maximum = np.max(
        np.vstack(
            (
                np.asarray([triangle[0] for triangle in triangles]),
                np.asarray([triangle[1] for triangle in triangles]),
                np.asarray([triangle[2] for triangle in triangles]),
            )
        ),
        axis=0,
    )
    if (
        np.any(point < minimum - tolerance)
        or np.any(point > maximum + tolerance)
    ):
        return False

    ray_directions = (
        np.asarray((0.8944271909999159, 0.35777087639996635, 0.26832815729997476), dtype=np.float64),
        np.asarray((0.26832815729997476, 0.8944271909999159, 0.35777087639996635), dtype=np.float64),
        np.asarray((0.35777087639996635, 0.26832815729997476, 0.8944271909999159), dtype=np.float64),
    )
    votes = 0
    for direction in ray_directions:
        crossings = 0
        for first, second, third in triangles:
            if _ray_intersects_triangle(
                point,
                direction,
                first,
                second,
                third,
                tolerance,
            ):
                crossings += 1
        if crossings % 2 == 1:
            votes += 1
    return votes >= 2


@dataclass(frozen=True, slots=True)
class ShellGroupingResult:
    shells: tuple[Shell, ...]
    signed_volume_m3_by_shell: Mapping[ShellId, float]
    contained_shell_ids_by_shell: Mapping[ShellId, tuple[ShellId, ...]]
    interior_point_xyz_by_shell: Mapping[ShellId, np.ndarray]
    model_revision: str


class ShellGrouper:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def _shell_coordinates(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
    ) -> tuple[np.ndarray, ...]:
        vertices = {
            int(vertex.vertex_id): readonly_float_array(
                vertex.xyz,
                expected_shape=(3,),
            )
            for vertex in arrangement.network.vertices.vertices
        }
        edges = {
            int(edge.edge_id): edge
            for edge in arrangement.network.edges
        }
        faces = {
            int(face.face_id): face
            for face in arrangement.faces
        }
        coordinates: list[np.ndarray] = []
        seen: set[tuple[float, float, float]] = set()
        for face_use in shell.face_uses:
            face = faces.get(int(face_use.face_id))
            if face is None:
                continue
            for edge_id in face.outer_loop.edge_ids:
                edge = edges.get(int(edge_id))
                if edge is None:
                    continue
                vertex_id = (
                    int(edge.start_vertex_id)
                    if face_use.orientation == 1
                    else int(edge.end_vertex_id)
                )
                if vertex_id in vertices:
                    point = vertices[vertex_id]
                    key = (
                        float(point[0]),
                        float(point[1]),
                        float(point[2]),
                    )
                    if key not in seen:
                        seen.add(key)
                        coordinates.append(point)
        return tuple(coordinates)

    def _signed_volume(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
        *,
        area_tol: float | None = None,
    ) -> float:
        vertices = {
            int(vertex.vertex_id): readonly_float_array(
                vertex.xyz,
                expected_shape=(3,),
            )
            for vertex in arrangement.network.vertices.vertices
        }
        edges = {
            int(edge.edge_id): edge
            for edge in arrangement.network.edges
        }
        faces = {
            int(face.face_id): face
            for face in arrangement.faces
        }
        triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
        for face_use in shell.face_uses:
            face = faces.get(int(face_use.face_id))
            if face is None:
                continue
            polygon = []
            ordered_edge_ids = face.outer_loop.edge_ids
            if face_use.orientation == -1:
                ordered_edge_ids = tuple(reversed(ordered_edge_ids))
            for edge_id in ordered_edge_ids:
                edge = edges.get(int(edge_id))
                if edge is None:
                    continue
                vertex_id = (
                    int(edge.start_vertex_id)
                    if face_use.orientation == 1
                    else int(edge.end_vertex_id)
                )
                if vertex_id in vertices:
                    polygon.append(vertices[vertex_id])
            if len(polygon) < 3:
                continue
            face_triangles = _triangulate_polygon_3d(polygon, area_tol=area_tol)
            if face_triangles is None:
                continue
            triangles.extend(face_triangles)
        if not triangles:
            return 0.0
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
        return volume

    def _find_interior_point(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
        model_revision: str,
        position_tolerance_m: float,
        area_tolerance_m2: float = 1e-14,
    ) -> OperationResult[np.ndarray]:
        coordinates = self._shell_coordinates(shell, arrangement)
        if not coordinates:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="reconstruction.shell_grouping",
                        message="Shell has no vertices",
                    ),
                ),
            )
        coordinate_array = np.vstack(coordinates)
        bbox_extent = np.ptp(coordinate_array, axis=0)
        minimum_extent = float(np.min(bbox_extent))
        if minimum_extent <= 0.0:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="reconstruction.shell_grouping",
                        message="Shell bounding box has a zero extent",
                    ),
                ),
            )

        temporary_block = BlockCandidate(
            block_id=BlockId(0),
            outer_shell_id=shell.shell_id,
            cavity_shell_ids=(),
        )
        temporary_system = CandidateBlockSystem(
            arrangement=arrangement,
            shells=(shell,),
            blocks=(temporary_block,),
            model_revision=model_revision,
        )

        edges_by_id = {
            int(edge.edge_id): edge
            for edge in arrangement.network.edges
        }
        vertices_by_id = {
            int(vertex.vertex_id): vertex.xyz
            for vertex in arrangement.network.vertices.vertices
        }
        faces_by_id = {
            int(face.face_id): face
            for face in arrangement.faces
        }
        triangles: list[
            tuple[float, tuple, np.ndarray, np.ndarray, float]
        ] = []

        for face_use in shell.face_uses:
            face = faces_by_id.get(int(face_use.face_id))
            if face is None:
                continue
            ordered_edge_ids = face.outer_loop.edge_ids
            if face_use.orientation == -1:
                ordered_edge_ids = tuple(reversed(ordered_edge_ids))
            polygon = []
            for edge_id in ordered_edge_ids:
                edge = edges_by_id.get(int(edge_id))
                if edge is None:
                    continue
                vertex_id = (
                    int(edge.start_vertex_id)
                    if face_use.orientation == 1
                    else int(edge.end_vertex_id)
                )
                if vertex_id in vertices_by_id:
                    polygon.append(vertices_by_id[vertex_id])
            face_triangles = _triangulate_polygon_3d(
                polygon,
                area_tol=area_tolerance_m2,
            )
            if not face_triangles:
                continue
            for first, second, third in face_triangles:
                normal = np.cross(second - first, third - first)
                normal_norm = float(np.linalg.norm(normal))
                area = 0.5 * normal_norm
                if area <= area_tolerance_m2:
                    continue
                perimeter = float(
                    np.linalg.norm(second - first)
                    + np.linalg.norm(third - second)
                    + np.linalg.norm(first - third)
                )
                if perimeter <= 0.0:
                    continue
                inradius = 2.0 * area / perimeter
                points_key = tuple(
                    sorted(
                        (
                            _kv_point_key(first, position_tolerance_m),
                            _kv_point_key(second, position_tolerance_m),
                            _kv_point_key(third, position_tolerance_m),
                        )
                    )
                )
                triangles.append(
                    (
                        area,
                        points_key,
                        (first + second + third) / 3.0,
                        normal / normal_norm,
                        inradius,
                    )
                )

        triangles.sort(key=lambda item: (-item[0], item[1]))
        for _area, _point_key, centroid, outward_normal, inradius in triangles:
            initial_offset = min(
                0.25 * inradius,
                0.25 * minimum_extent,
            )
            for attempt in range(41):
                offset = initial_offset * (2.0**-attempt)
                if (
                    position_tolerance_m > 0.0
                    and offset < 10.0 * position_tolerance_m
                ):
                    break
                trial = readonly_float_array(
                    centroid - offset * outward_normal,
                    expected_shape=(3,),
                )
                location = self.backend.point_in_block(
                    trial,
                    temporary_block,
                    temporary_system,
                )
                if location.status == OperationStatus.UNCERTAIN:
                    continue
                if not location.is_success:
                    return OperationResult.stop(
                        location.status,
                        diagnostics=location.diagnostics,
                    )
                if location.value == 1:
                    return OperationResult.ok(trial)

        return OperationResult.stop(
            OperationStatus.UNCERTAIN,
            diagnostics=(
                Diagnostic(
                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                    severity=Severity.WARNING,
                    stage="reconstruction.shell_grouping",
                    message="A stable shell interior point could not be verified",
                ),
            ),
        )

    def group(
        self,
        shells: Sequence[Shell],
        arrangement: FaceArrangement,
        working: WorkingModel,
        context: RunContext | None = None,
    ) -> OperationResult[ShellGroupingResult]:
        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="reconstruction.shell_grouping",
                        message="Shell grouping cancelled",
                    ),
                ),
            )

        epsilon_position = (
            context.config.tolerances.position_residual_m
            if context is not None
            else 1e-10
        )
        epsilon_area = (
            context.config.tolerances.degenerate_area_m2
            if context is not None
            else 1e-14
        )
        epsilon_volume = (
            context.config.tolerances.degenerate_volume_m3
            if context is not None
            else 1e-14
        )
        if arrangement.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="reconstruction.shell_grouping",
                        message="Face arrangement revision differs from working model",
                    ),
                ),
            )

        signed_volume: dict[ShellId, float] = {}
        contained: dict[ShellId, tuple[ShellId, ...]] = {}
        interior_points: dict[ShellId, np.ndarray] = {}
        shells_to_return: list[Shell] = []

        for shell in shells:
            if context is not None and context.cancellation.is_cancelled:
                return OperationResult.stop(
                    OperationStatus.CANCELLED,
                    diagnostics=(
                        Diagnostic(
                            code="CANCELLED",
                            severity=Severity.WARNING,
                            stage="reconstruction.shell_grouping",
                            message="Shell grouping cancelled",
                        ),
                    ),
                )

            shell_id = shell.shell_id
            measured = self.backend.measure_shell(shell, arrangement)
            if not measured.is_success:
                return OperationResult.stop(
                    measured.status,
                    diagnostics=measured.diagnostics,
                )
            if measured.value is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="reconstruction.shell_grouping",
                            message="Shell volume measurement returned no value",
                        ),
                    ),
                )

            signed = float(measured.value.value)
            if abs(signed) <= epsilon_volume:
                # Residual zero-volume slit shells (all faces are zero-thickness
                # slivers or the net signed volume is zero) are skipped instead
                # of aborting the pipeline; the UNCERTAIN stop below still
                # applies when no valid shell remains.
                if any(
                    abs(signed_volume[kept.shell_id]) > epsilon_volume
                    for kept in shells_to_return
                ):
                    continue
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="reconstruction.shell_grouping",
                            message="Shell signed volume is degenerate",
                        ),
                    ),
                )

            target_shell = shell
            if signed < 0.0:
                target_shell = Shell(
                    shell_id=shell.shell_id,
                    face_uses=tuple(
                        FaceUse(
                            face_use_id=face_use.face_use_id,
                            face_id=face_use.face_id,
                            orientation=-face_use.orientation,
                        )
                        for face_use in shell.face_uses
                    ),
                )

            point_result = self._find_interior_point(
                target_shell,
                arrangement,
                working.model_revision,
                epsilon_position,
                epsilon_area,
            )
            if not point_result.is_success:
                return OperationResult.stop(
                    point_result.status,
                    diagnostics=point_result.diagnostics,
                )
            if point_result.value is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="reconstruction.shell_grouping",
                            message="Interior point operation returned no value",
                        ),
                    ),
                )
            if not _point_inside_original_solid(
                np.asarray(point_result.value, dtype=np.float64),
                working,
                epsilon_position,
            ):
                continue
            shells_to_return.append(shell)
            signed_volume[shell_id] = signed
            interior_points[shell_id] = point_result.value
            contained[shell_id] = ()

        normalized_shells = tuple(shells_to_return)
        shell_aabbs: dict[ShellId, tuple[np.ndarray, np.ndarray]] = {}
        for shell in normalized_shells:
            coordinates = self._shell_coordinates(shell, arrangement)
            if not coordinates:
                continue
            points = np.vstack(coordinates)
            shell_aabbs[shell.shell_id] = (
                np.min(points, axis=0),
                np.max(points, axis=0),
            )
        aabb_margin = max(epsilon_position, 1e-9)
        for outer in normalized_shells:
            if signed_volume[outer.shell_id] <= 0.0:
                continue
            outer_aabb = shell_aabbs.get(outer.shell_id)
            outer_faces = {
                int(face_use.face_id)
                for face_use in outer.face_uses
            }
            outer_orientations = {
                int(face_use.face_id): face_use.orientation
                for face_use in outer.face_uses
            }
            temporary_block = BlockCandidate(
                block_id=BlockId(0),
                outer_shell_id=outer.shell_id,
                cavity_shell_ids=(),
            )
            temporary_system = CandidateBlockSystem(
                arrangement=arrangement,
                shells=(outer,),
                blocks=(temporary_block,),
                model_revision=working.model_revision,
            )
            contained_ids: list[ShellId] = []
            for inner in normalized_shells:
                if context is not None and context.cancellation.is_cancelled:
                    return OperationResult.stop(
                        OperationStatus.CANCELLED,
                        diagnostics=(
                            Diagnostic(
                                code="CANCELLED",
                                severity=Severity.WARNING,
                                stage="reconstruction.shell_grouping",
                                message="Shell grouping cancelled",
                            ),
                        ),
                    )
                if inner.shell_id == outer.shell_id:
                    continue
                if outer_aabb is not None:
                    interior_point = np.asarray(
                        interior_points[inner.shell_id],
                        dtype=np.float64,
                    )
                    if (
                        np.any(interior_point < outer_aabb[0] - aabb_margin)
                        or np.any(interior_point > outer_aabb[1] + aabb_margin)
                    ):
                        continue
                inner_faces = {
                    int(face_use.face_id)
                    for face_use in inner.face_uses
                }
                inner_orientations = {
                    int(face_use.face_id): face_use.orientation
                    for face_use in inner.face_uses
                }
                if (
                    outer_faces == inner_faces
                    and all(
                        outer_orientations[face_id]
                        == -inner_orientations[face_id]
                        for face_id in outer_faces
                    )
                ):
                    continue
                if (
                    abs(signed_volume[inner.shell_id])
                    >= abs(signed_volume[outer.shell_id]) - epsilon_volume
                ):
                    continue
                location = self.backend.point_in_block(
                    interior_points[inner.shell_id],
                    temporary_block,
                    temporary_system,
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
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="reconstruction.shell_grouping",
                                message="point_in_block returned success without value",
                            ),
                        ),
                    )
                if location.value == 0:
                    if context is not None and context.config.requested_capabilities.multiple_shells:
                        return OperationResult.stop(
                            OperationStatus.UNCERTAIN,
                            diagnostics=(
                                Diagnostic(
                                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                    severity=Severity.WARNING,
                                    stage="reconstruction.shell_grouping",
                                    message="Nested shell containment probe lies on boundary",
                                ),
                            ),
                        )
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_MULTIPLE_SHELLS",
                                severity=Severity.WARNING,
                                stage="reconstruction.shell_grouping",
                                message="Ambiguous boundary contact between nested shells in P0",
                            ),
                        ),
                    )
                if location.value == 1:
                    contained_ids.append(inner.shell_id)
            contained[outer.shell_id] = tuple(sorted(contained_ids))

        allow_multiple = (
            context is not None
            and context.config.requested_capabilities.multiple_shells
        )
        if not allow_multiple and any(
            len(inner_ids) > 0
            for inner_ids in contained.values()
        ):
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_MULTIPLE_SHELLS",
                        severity=Severity.WARNING,
                        stage="reconstruction.shell_grouping",
                        message="P0 does not support cavity or multiple-shell blocks",
                    ),
                ),
            )

        return OperationResult.ok(
            ShellGroupingResult(
                shells=normalized_shells,
                signed_volume_m3_by_shell=signed_volume,
                contained_shell_ids_by_shell=contained,
                interior_point_xyz_by_shell=interior_points,
                model_revision=working.model_revision,
            )
        )
