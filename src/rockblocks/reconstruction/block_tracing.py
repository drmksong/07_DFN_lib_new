"""Deterministic P0 block and shell tracing."""

import math
from typing import Mapping

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import Shell
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import EdgeId, FaceUseId, ShellId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import EdgeNetwork, FaceUse
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.reconstruction.face_cleanup import FaceCleanupResult


def _norm_zero(value: float) -> float:
    normalized = float(value)
    return 0.0 if normalized == 0.0 else normalized


def _uses_quantized_keys(arrangement, grid_size_m: float) -> bool:
    if grid_size_m <= 0.0:
        return False
    return all(
        abs(float(coordinate)) / grid_size_m <= float(2**52)
        for vertex in arrangement.network.vertices.vertices
        for coordinate in vertex.xyz
    )


def _coordinate_key(
    value: np.ndarray,
    grid_size_m: float,
    *,
    use_quantized: bool,
) -> tuple:
    raw = tuple(_norm_zero(component) for component in value)
    if not use_quantized:
        return raw
    quantized = tuple(
        int(math.floor(component / grid_size_m + 0.5))
        for component in raw
    )
    return quantized, raw


def _sequence_key(
    points: tuple[np.ndarray, ...] | list[np.ndarray],
    grid_size_m: float,
    *,
    use_quantized: bool,
) -> tuple:
    coordinate_keys = tuple(
        _coordinate_key(
            point,
            grid_size_m,
            use_quantized=use_quantized,
        )
        for point in points
    )
    if not use_quantized:
        return coordinate_keys
    return (
        tuple(key[0] for key in coordinate_keys),
        tuple(key[1] for key in coordinate_keys),
    )


class EdgeCancellationBucket:
    def __init__(self, network: EdgeNetwork) -> None:
        self.network = network
        self._balance: dict[EdgeId, int] = {}
        self._sources: dict[EdgeId, list[tuple[FaceUse, int]]] = {}

    def _base_edge_id(self, edge_id: EdgeId) -> EdgeId:
        edge = next(
            (edge for edge in self.network.edges if edge.edge_id == edge_id),
            None,
        )
        if edge is None:
            return edge_id
        return EdgeId(min(int(edge_id), int(edge.reverse_edge_id)))

    def add_face_use(
        self,
        face_use: FaceUse,
        arrangement,
    ) -> OperationResult[None]:
        face = next(
            (face for face in arrangement.faces if face.face_id == face_use.face_id),
            None,
        )
        if face is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="reconstruction.edge_cancellation",
                        message="Face use references an unknown face",
                    ),
                ),
            )

        for edge_id in face.outer_loop.edge_ids:
            base_id = self._base_edge_id(edge_id)
            sign = face_use.orientation
            if int(edge_id) != int(base_id):
                sign = -sign
            self._balance[base_id] = self._balance.get(base_id, 0) + sign
            self._sources.setdefault(base_id, []).append((face_use, sign))

        return OperationResult.ok(None)

    def unmatched_uses(self) -> Mapping[EdgeId, int]:
        return {
            edge_id: balance
            for edge_id, balance in self._balance.items()
            if balance != 0
        }

    def is_empty(self) -> bool:
        return not self.unmatched_uses()

    def unmatched_source(self, edge_id: EdgeId) -> FaceUse | None:
        balance = self._balance.get(edge_id, 0)
        if abs(balance) != 1:
            return None
        for face_use, sign in reversed(self._sources.get(edge_id, ())):
            if sign == balance:
                return face_use
        return None


class BlockTracer:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    @staticmethod
    def _oriented_edge_ids(
        face_use: FaceUse,
        arrangement,
    ) -> tuple[EdgeId, ...]:
        face = next(
            (face for face in arrangement.faces if face.face_id == face_use.face_id),
            None,
        )
        if face is None:
            return ()
        if face_use.orientation == 1:
            return tuple(face.outer_loop.edge_ids)

        edge_by_id = {
            edge.edge_id: edge
            for edge in arrangement.network.edges
        }
        return tuple(
            edge_by_id[edge_id].reverse_edge_id
            for edge_id in reversed(face.outer_loop.edge_ids)
        )

    @staticmethod
    def _oriented_points(
        face_use: FaceUse,
        arrangement,
    ) -> tuple[np.ndarray, ...]:
        edge_by_id = {
            edge.edge_id: edge
            for edge in arrangement.network.edges
        }
        vertex_by_id = {
            vertex.vertex_id: vertex.xyz
            for vertex in arrangement.network.vertices.vertices
        }
        points = []
        for edge_id in BlockTracer._oriented_edge_ids(
            face_use,
            arrangement,
        ):
            edge = edge_by_id.get(edge_id)
            if edge is None:
                return ()
            points.append(vertex_by_id[edge.start_vertex_id])
        return tuple(points)

    @staticmethod
    def _oriented_normal(
        face_use: FaceUse,
        arrangement,
    ) -> np.ndarray | None:
        points = BlockTracer._oriented_points(face_use, arrangement)
        if len(points) < 3:
            return None
        reference = points[0]
        normal = np.zeros(3, dtype=float)
        for index, point in enumerate(points):
            normal += np.cross(
                point - reference,
                points[(index + 1) % len(points)] - reference,
            )
        normal_norm = float(np.linalg.norm(normal))
        if normal_norm == 0.0:
            return None
        return normal / normal_norm

    @staticmethod
    def _edge_key(
        edge_id: EdgeId,
        arrangement,
        grid_size_m: float,
        *,
        use_quantized: bool,
    ) -> tuple:
        edge_by_id = {
            edge.edge_id: edge
            for edge in arrangement.network.edges
        }
        vertex_by_id = {
            vertex.vertex_id: vertex.xyz
            for vertex in arrangement.network.vertices.vertices
        }
        edge = edge_by_id.get(edge_id)
        if edge is None:
            return ()
        start = vertex_by_id.get(edge.start_vertex_id)
        end = vertex_by_id.get(edge.end_vertex_id)
        if start is None or end is None:
            return ()
        start_key = _coordinate_key(
            start,
            grid_size_m,
            use_quantized=use_quantized,
        )
        end_key = _coordinate_key(
            end,
            grid_size_m,
            use_quantized=use_quantized,
        )
        if start_key == end_key:
            return ()
        direction_bit = 0 if start_key < end_key else 1
        low, high = sorted((start_key, end_key))
        if not use_quantized:
            return low, high, direction_bit
        return low[0], high[0], low[1], high[1], direction_bit

    @staticmethod
    def _face_use_key(
        face_use: FaceUse,
        arrangement,
        grid_size_m: float,
        *,
        use_quantized: bool,
    ) -> tuple:
        points = BlockTracer._oriented_points(face_use, arrangement)
        if not points:
            return (), face_use.orientation
        point_keys = [
            _coordinate_key(
                point,
                grid_size_m,
                use_quantized=use_quantized,
            )
            for point in points
        ]
        minimum = min(point_keys)
        minimum_indices = [
            index
            for index, key in enumerate(point_keys)
            if key == minimum
        ]
        if len(minimum_indices) != 1:
            return (), face_use.orientation
        index = minimum_indices[0]
        forward = points[index:] + points[:index]
        reverse = (points[index],) + tuple(reversed(points[:index])) + tuple(
            reversed(points[index + 1 :])
        )
        forward_key = _sequence_key(
            forward,
            grid_size_m,
            use_quantized=use_quantized,
        )
        reverse_key = _sequence_key(
            reverse,
            grid_size_m,
            use_quantized=use_quantized,
        )
        if forward_key < reverse_key:
            loop_key = forward_key
            direction_bit = 0
        elif reverse_key < forward_key:
            loop_key = reverse_key
            direction_bit = 1
        else:
            return (), face_use.orientation

        normal = BlockTracer._oriented_normal(face_use, arrangement)
        if normal is None:
            return (), face_use.orientation
        normal_key = _coordinate_key(
            normal,
            grid_size_m,
            use_quantized=use_quantized,
        )
        if use_quantized:
            return loop_key, direction_bit, normal_key[0], normal_key[1]
        return loop_key, direction_bit, normal_key

    @staticmethod
    def _same_plane(
        first_normal: np.ndarray,
        second_normal: np.ndarray,
        angle_tolerance: float,
    ) -> bool:
        dot = min(
            1.0,
            abs(float(np.dot(first_normal, second_normal))),
        )
        cross = float(np.linalg.norm(np.cross(first_normal, second_normal)))
        angle = math.atan2(cross, dot)
        return angle <= angle_tolerance

    @staticmethod
    def _candidate_angle(
        source: FaceUse,
        candidate: FaceUse,
        desired_edge_id: EdgeId,
        arrangement,
    ) -> float | None:
        source_normal = BlockTracer._oriented_normal(source, arrangement)
        candidate_normal = BlockTracer._oriented_normal(candidate, arrangement)
        if source_normal is None or candidate_normal is None:
            return None
        edge = next(
            (
                edge
                for edge in arrangement.network.edges
                if edge.edge_id == desired_edge_id
            ),
            None,
        )
        vertex_by_id = {
            vertex.vertex_id: vertex.xyz
            for vertex in arrangement.network.vertices.vertices
        }
        if edge is None:
            return None
        candidate_direction = (
            vertex_by_id[edge.end_vertex_id]
            - vertex_by_id[edge.start_vertex_id]
        )
        source_direction = -candidate_direction
        source_direction_norm = float(np.linalg.norm(source_direction))
        if source_direction_norm == 0.0:
            return None
        edge_direction = source_direction / source_direction_norm
        source_inward_tangent = np.cross(source_normal, edge_direction)
        candidate_inward_tangent = np.cross(
            candidate_normal,
            -edge_direction,
        )
        angle = math.atan2(
            float(
                np.dot(
                    edge_direction,
                    np.cross(
                        candidate_inward_tangent,
                        source_inward_tangent,
                    ),
                )
            ),
            float(np.dot(
                source_inward_tangent,
                candidate_inward_tangent,
            )),
        )
        if angle < 0.0:
            angle += 2.0 * math.pi
        return angle

    @classmethod
    def _candidate_result(
        cls,
        source: FaceUse,
        desired_edge_id: EdgeId,
        candidates: list[FaceUse],
        arrangement,
        angle_tolerance: float,
    ) -> OperationResult[FaceUse]:
        if not candidates:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="BLOCK_TRACE_STALLED",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="No valid next face candidate",
                    ),
                ),
            )

        source_normal = cls._oriented_normal(source, arrangement)
        if source_normal is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="FACE_TRACE_FAILED",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="Source face has no valid oriented normal",
                    ),
                ),
            )

        angles: list[tuple[float, FaceUse, np.ndarray]] = []
        for candidate in candidates:
            candidate_normal = cls._oriented_normal(candidate, arrangement)
            angle = cls._candidate_angle(
                source,
                candidate,
                desired_edge_id,
                arrangement,
            )
            if angle is None or candidate_normal is None:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="reconstruction.block_tracing",
                            message="Candidate face angle could not be determined",
                        ),
                    ),
                )
            zero_angle = (
                angle < angle_tolerance
                or 2.0 * math.pi - angle < angle_tolerance
            )
            if zero_angle:
                if cls._same_plane(
                    source_normal,
                    candidate_normal,
                    1e-2 * angle_tolerance,
                ):
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_COPLANAR_OVERLAP",
                                severity=Severity.WARNING,
                                stage="reconstruction.block_tracing",
                                message="Coplanar zero-angle candidate is unsupported in P0",
                            ),
                        ),
                    )
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="reconstruction.block_tracing",
                            message="Candidate wedge angle is numerically uncertain",
                        ),
                    ),
                )
            angles.append((angle, candidate, candidate_normal))

        angles.sort(key=lambda item: item[0])
        tied = [
            item
            for item in angles
            if item[0] - angles[0][0] < angle_tolerance
        ]
        if len(tied) > 1:
            planes: list[np.ndarray] = []
            for _angle, _candidate, normal in tied:
                if not any(
                    cls._same_plane(
                        normal,
                        existing,
                        1e-2 * angle_tolerance,
                    )
                    for existing in planes
                ):
                    planes.append(normal)
            same_structural_plane = len(planes) < len(tied)
            if same_structural_plane or angles[0][0] - angles[1][0] == 0.0:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                            severity=Severity.WARNING,
                            stage="reconstruction.block_tracing",
                            message="Structurally tied next-face candidates are unsupported in P0",
                        ),
                    ),
                )
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="reconstruction.block_tracing",
                        message="Next-face rotation-angle tie is numerically uncertain",
                    ),
                ),
            )

        candidate = angles[0][1]
        noncoplanar_planes: list[np.ndarray] = []
        for _angle, _other, normal in angles:
            if cls._same_plane(
                source_normal,
                normal,
                1e-2 * angle_tolerance,
            ):
                continue
            if not any(
                cls._same_plane(
                    normal,
                    existing,
                    1e-2 * angle_tolerance,
                )
                for existing in noncoplanar_planes
            ):
                noncoplanar_planes.append(normal)
        if len(noncoplanar_planes) > 1:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                        severity=Severity.WARNING,
                        stage="reconstruction.block_tracing",
                        message="P0 base edge is shared by multiple noncoplanar candidate planes",
                    ),
                ),
            )
        return OperationResult.ok(candidate)

    def trace_shells(
        self,
        cleanup: FaceCleanupResult,
        working: WorkingModel,
        context: RunContext | None,
    ) -> OperationResult[tuple[Shell, ...]]:
        if cleanup.arrangement.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="Face arrangement revision differs from working model",
                    ),
                ),
            )

        active_faces = [
            face
            for face in cleanup.arrangement.faces
            if face.face_id in cleanup.active_face_ids
        ]
        if not active_faces:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="FACE_TRACE_FAILED",
                        severity=Severity.ERROR,
                        stage="reconstruction.block_tracing",
                        message="No active faces are available for shell tracing",
                    ),
                ),
            )

        remaining: dict[tuple, FaceUse] = {}
        face_use_index = 0
        for face in active_faces:
            for orientation in (-1, 1):
                face_use = FaceUse(
                    face_use_id=FaceUseId(face_use_index),
                    face_id=face.face_id,
                    orientation=orientation,
                )
                face_use_index += 1
                remaining[(face.face_id, orientation)] = face_use

        candidates_by_edge: dict[EdgeId, list[FaceUse]] = {}
        for face_use in remaining.values():
            for edge_id in self._oriented_edge_ids(
                face_use,
                cleanup.arrangement,
            ):
                candidates_by_edge.setdefault(edge_id, []).append(face_use)

        edge_by_id = {
            edge.edge_id: edge
            for edge in cleanup.arrangement.network.edges
        }
        grid_size_m = (
            context.config.tolerances.position_residual_m
            if context is not None
            else 1e-10
        )
        angle_tolerance = (
            context.config.tolerances.angle_rad
            if context is not None
            else 1e-10
        )
        use_quantized_keys = _uses_quantized_keys(
            cleanup.arrangement,
            grid_size_m,
        )
        shells: list[Shell] = []
        maximum_steps = (
            context.config.maximum_trace_steps
            if context is not None
            else 100000
        )

        while remaining:
            keyed_face_uses = [
                (
                    self._face_use_key(
                        face_use,
                        cleanup.arrangement,
                        grid_size_m,
                        use_quantized=use_quantized_keys,
                    ),
                    face_use,
                )
                for face_use in remaining.values()
            ]
            minimum_key = min(key for key, _face_use in keyed_face_uses)
            minimum_face_uses = [
                face_use
                for key, face_use in keyed_face_uses
                if key == minimum_key
            ]
            if len(minimum_face_uses) != 1:
                faces_by_id = {
                    face.face_id: face
                    for face in cleanup.arrangement.faces
                }
                source_sets = {
                    tuple(sorted(str(source_id) for source_id in faces_by_id[
                        face_use.face_id
                    ].source.source_ids))
                    for face_use in minimum_face_uses
                    if face_use.face_id in faces_by_id
                }
                different_sources = len(source_sets) > 1
                return OperationResult.stop(
                    (
                        OperationStatus.UNSUPPORTED
                        if different_sources
                        else OperationStatus.FAILED
                    ),
                    diagnostics=(
                        Diagnostic(
                            code=(
                                "UNSUPPORTED_MULTI_SURFACE_EVENT"
                                if different_sources
                                else "INVALID_EDGE_INCIDENCE"
                            ),
                            severity=(
                                Severity.WARNING
                                if different_sources
                                else Severity.ERROR
                            ),
                            stage="reconstruction.block_tracing",
                            message=(
                                "Complete FaceUse geometric tie has multiple "
                                "sources"
                                if different_sources
                                else "Complete FaceUse geometric tie indicates "
                                "an internal duplicate"
                            ),
                        ),
                    ),
                )
            current = minimum_face_uses[0]
            bucket = EdgeCancellationBucket(cleanup.arrangement.network)
            shell_face_uses: list[FaceUse] = []
            used: set[tuple] = set()
            entry_edge_by_use: dict[tuple, EdgeId] = {}
            step = 0

            while True:
                step += 1
                if step > maximum_steps:
                    return OperationResult.stop(
                        OperationStatus.RESOURCE_LIMIT,
                        diagnostics=(
                            Diagnostic(
                                code="BLOCK_TRACE_STALLED",
                                severity=Severity.ERROR,
                                stage="reconstruction.block_tracing",
                                message="Shell tracing exceeded maximum_trace_steps",
                            ),
                        ),
                    )

                current_key = (current.face_id, current.orientation)
                if current_key in used:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="BLOCK_TRACE_STALLED",
                                severity=Severity.ERROR,
                                stage="reconstruction.block_tracing",
                                message="Face use repeated before shell closure",
                            ),
                        ),
                    )

                used.add(current_key)
                shell_face_uses.append(current)
                result = bucket.add_face_use(current, cleanup.arrangement)
                if not result.is_success:
                    return result
                if bucket.is_empty():
                    break

                unmatched = bucket.unmatched_uses()
                edge_options: dict[
                    EdgeId,
                    tuple[
                        EdgeId,
                        FaceUse,
                        OperationResult[FaceUse],
                    ],
                ] = {}
                for base_edge_id, balance in unmatched.items():
                    if abs(balance) != 1:
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                Diagnostic(
                                    code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                    severity=Severity.WARNING,
                                    stage="reconstruction.block_tracing",
                                    message="P0 edge use multiplicity is not one",
                                ),
                            ),
                        )
                    current_edge = edge_by_id[base_edge_id]
                    desired_edge_id = (
                        current_edge.reverse_edge_id
                        if balance > 0
                        else base_edge_id
                    )
                    candidates = [
                        candidate
                        for candidate in candidates_by_edge.get(
                            desired_edge_id,
                            (),
                        )
                        if (candidate.face_id, candidate.orientation)
                        in remaining
                        and (candidate.face_id, candidate.orientation)
                        not in used
                        and candidate.face_id
                        not in {
                            face_id
                            for face_id, _orientation in used
                        }
                        and (candidate.face_id, candidate.orientation)
                        != (
                            current.face_id,
                            -current.orientation,
                        )
                    ]
                    if not candidates:
                        continue
                    source_face_use = bucket.unmatched_source(
                        base_edge_id
                    ) or current
                    edge_options[base_edge_id] = (
                        desired_edge_id,
                        source_face_use,
                        self._candidate_result(
                            source_face_use,
                            desired_edge_id,
                            candidates,
                            cleanup.arrangement,
                            angle_tolerance,
                        ),
                    )

                if not edge_options:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="BLOCK_TRACE_STALLED",
                                severity=Severity.ERROR,
                                stage="reconstruction.block_tracing",
                                message="No next face can cancel an unmatched edge",
                            ),
                        ),
                    )

                ordered_base_edges: list[EdgeId] = []
                frontier = [current] + [
                    face_use
                    for face_use in shell_face_uses
                    if face_use != current
                ]
                for face_use in frontier:
                    oriented_edges = self._oriented_edge_ids(
                        face_use,
                        cleanup.arrangement,
                    )
                    entry_edge = entry_edge_by_use.get(
                        (face_use.face_id, face_use.orientation)
                    )
                    if entry_edge is not None and entry_edge in oriented_edges:
                        entry_index = oriented_edges.index(entry_edge)
                        oriented_edges = (
                            oriented_edges[entry_index + 1 :]
                            + oriented_edges[: entry_index + 1]
                        )
                    else:
                        first_edge = min(
                            oriented_edges,
                            key=lambda edge_id: self._edge_key(
                                edge_id,
                                cleanup.arrangement,
                                grid_size_m,
                                use_quantized=use_quantized_keys,
                            ),
                        )
                        first_index = oriented_edges.index(first_edge)
                        oriented_edges = (
                            oriented_edges[first_index:]
                            + oriented_edges[:first_index]
                        )
                    for edge_id in oriented_edges:
                        base_edge_id = bucket._base_edge_id(edge_id)
                        if (
                            base_edge_id in edge_options
                            and base_edge_id not in ordered_base_edges
                        ):
                            ordered_base_edges.append(base_edge_id)

                ordered_base_edges.extend(
                    sorted(
                        (
                            base_edge_id
                            for base_edge_id in edge_options
                            if base_edge_id not in ordered_base_edges
                        ),
                        key=lambda edge_id: self._edge_key(
                            edge_id,
                            cleanup.arrangement,
                            grid_size_m,
                            use_quantized=use_quantized_keys,
                        ),
                    )
                )

                successful_edges = [
                    base_edge_id
                    for base_edge_id in ordered_base_edges
                    if edge_options[base_edge_id][2].is_success
                ]
                selected_edge_id = (
                    successful_edges[0]
                    if successful_edges
                    else ordered_base_edges[0]
                )
                desired_edge_id, _source_face_use, selection = (
                    edge_options[selected_edge_id]
                )
                if not selection.is_success or selection.value is None:
                    return selection
                next_face_use = selection.value
                entry_edge_by_use[
                    (next_face_use.face_id, next_face_use.orientation)
                ] = desired_edge_id
                current = next_face_use

            for face_use in shell_face_uses:
                remaining.pop(
                    (face_use.face_id, face_use.orientation),
                    None,
                )
            next_shell_index = len(shells)
            shells.append(
                Shell(
                    shell_id=ShellId(next_shell_index),
                    face_uses=tuple(
                        FaceUse(
                            face_use_id=FaceUseId(
                                face_use_index + index
                            ),
                            face_id=face_use.face_id,
                            orientation=face_use.orientation,
                        )
                        for index, face_use in enumerate(shell_face_uses)
                    ),
                )
            )
            face_use_index += len(shell_face_uses)

        return OperationResult.ok(tuple(shells))
