"""Shell grouping."""

from dataclasses import dataclass
from typing import Mapping, Sequence

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem, Shell
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import ShellId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement, FaceUse
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.arrays import readonly_float_array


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
        triangles = []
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
            for index in range(1, len(polygon) - 1):
                triangles.append(
                    (
                        polygon[0],
                        polygon[index],
                        polygon[index + 1],
                    )
                )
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
            block_id=0,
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
                polygon.append(vertices_by_id[vertex_id])
            for index in range(1, len(polygon) - 1):
                first = polygon[0]
                second = polygon[index]
                third = polygon[index + 1]
                normal = np.cross(second - first, third - first)
                normal_norm = float(np.linalg.norm(normal))
                if normal_norm == 0.0:
                    continue
                area = 0.5 * normal_norm
                perimeter = float(
                    np.linalg.norm(second - first)
                    + np.linalg.norm(third - second)
                    + np.linalg.norm(first - third)
                )
                inradius = 2.0 * area / perimeter
                points_key = tuple(
                    sorted(
                        (
                            tuple(float(value) for value in first),
                            tuple(float(value) for value in second),
                            tuple(float(value) for value in third),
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
                    return location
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
        context: RunContext,
    ) -> OperationResult[ShellGroupingResult]:
        epsilon_position = (
            context.config.tolerances.position_residual_m
            if context is not None
            else 1e-10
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
        epsilon_volume = 1e-14

        for shell in shells:
            shell_id = shell.shell_id
            measured = self.backend.measure_shell(shell, arrangement)
            if not measured.is_success:
                return measured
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

            signed = self._signed_volume(shell, arrangement)
            if abs(signed) <= epsilon_volume:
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
            signed_volume[shell_id] = signed

            flipped_shell = Shell(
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
            normalized_shell = shell
            point_result = self._find_interior_point(
                normalized_shell,
                arrangement,
                working.model_revision,
                epsilon_position,
            )
            if point_result.status == OperationStatus.UNCERTAIN:
                point_result = self._find_interior_point(
                    flipped_shell,
                    arrangement,
                    working.model_revision,
                    epsilon_position,
                )
                if point_result.is_success and point_result.value is not None:
                    normalized_shell = flipped_shell
            if not point_result.is_success:
                return point_result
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
            candidate = point_result.value
            shells_to_return.append(shell)
            signed_volume[shell_id] = signed
            interior_points[shell_id] = candidate
            contained[shell_id] = ()

        normalized_shells = tuple(shells_to_return)
        for outer in normalized_shells:
            if signed_volume[outer.shell_id] <= 0.0:
                continue
            contained_ids: list[ShellId] = []
            for inner in normalized_shells:
                if inner.shell_id == outer.shell_id:
                    continue
                if signed_volume[inner.shell_id] <= 0.0:
                    continue
                outer_faces = {
                    int(face_use.face_id)
                    for face_use in outer.face_uses
                }
                inner_faces = {
                    int(face_use.face_id)
                    for face_use in inner.face_uses
                }
                outer_orientations = {
                    int(face_use.face_id): face_use.orientation
                    for face_use in outer.face_uses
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
                temporary_block = BlockCandidate(
                    block_id=0,
                    outer_shell_id=outer.shell_id,
                    cavity_shell_ids=(),
                )
                temporary_system = CandidateBlockSystem(
                    arrangement=arrangement,
                    shells=(outer,),
                    blocks=(temporary_block,),
                    model_revision=working.model_revision,
                )
                location = self.backend.point_in_block(
                    interior_points[inner.shell_id],
                    temporary_block,
                    temporary_system,
                )
                if location.is_success and location.value == 1:
                    contained_ids.append(inner.shell_id)
            contained[outer.shell_id] = tuple(sorted(contained_ids))

        if any(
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
