"""P0 directed half-edge face tracing."""

from collections import Counter
import math

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import EdgeId, FaceId
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import (
    EdgeLoop,
    FaceArrangement,
    FacePatch,
    SurfaceEdgeView,
)
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.arrays import readonly_float_array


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
        float(points[index][0] * points[(index + 1) % len(points)][1]
              - points[(index + 1) % len(points)][0] * points[index][1])
        for index in range(len(points))
    )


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
        faces: list[FacePatch] = []

        for surface_id in sorted(active_view.active_edge_ids_by_surface):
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

            positive_by_geometry: dict[tuple, tuple[EdgeId, ...]] = {}
            negative_by_geometry: dict[
                tuple,
                tuple[tuple[EdgeId, ...], list[np.ndarray]],
            ] = {}
            for geometry_key, edge_ids, local_points in traced_loops:
                signed_area = _polygon_signed_area(local_points)
                if abs(signed_area) <= 1e-14:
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
                if signed_area > 0.0:
                    positive_by_geometry[geometry_key] = edge_ids
                else:
                    negative_by_geometry[geometry_key] = (
                        edge_ids,
                        local_points,
                    )

            unmatched_negative = tuple(
                geometry_key
                for geometry_key in negative_by_geometry
                if geometry_key not in positive_by_geometry
            )
            if unmatched_negative and surface.region.hole_loops_uv:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="reconstruction.face_tracing",
                            message=(
                                "P0 face has an unmatched reverse loop or "
                                f"a hole on surface {int(surface_id)}"
                            ),
                        ),
                    ),
                )

            if unmatched_negative:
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
                    for edge_ids in positive_by_geometry.values()
                    for edge_id in edge_ids
                )
                negative_edges = Counter(
                    edge_id
                    for geometry_key in unmatched_negative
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

                for geometry_key in unmatched_negative:
                    _edge_ids, local_points = negative_by_geometry[
                        geometry_key
                    ]
                    for local_point in local_points:
                        global_point = (
                            origin
                            + local_point[0] * basis[:, 0]
                            + local_point[1] * basis[:, 1]
                        )
                        location = self.backend.point_in_surface(
                            global_point,
                            surface.region,
                        )
                        if not location.is_success or location.value is None:
                            return location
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

            for edge_ids in sorted(
                positive_by_geometry.values(),
                key=lambda ids: _edge_key(
                    ids[0],
                    edge_by_id,
                    vertex_by_id,
                ),
            ):
                faces.append(
                    FacePatch(
                        face_id=FaceId(len(faces)),
                        support_surface_ids=(surface_id,),
                        outer_loop=EdgeLoop(edge_ids=tuple(edge_ids)),
                        inner_loops=(),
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
