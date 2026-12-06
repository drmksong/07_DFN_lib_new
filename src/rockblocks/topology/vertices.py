"""Vertex construction."""

from dataclasses import dataclass

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.intersections import TraceNetwork
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import Vertex, VertexTable
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.normalization.service import NormalizationService
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.domain.ids import VertexId


@dataclass(frozen=True, slots=True)
class _PointCandidate:
    xyz: np.ndarray
    incident_surface_ids: tuple[int, ...]
    incident_trace_ids: tuple[int, ...]


class VertexRegistry:
    def __init__(
        self,
        backend: GeometryBackend,
        normalization: NormalizationService,
    ) -> None:
        self.backend = backend
        self.normalization = normalization

    def build(
        self,
        trace_network: TraceNetwork,
        working: WorkingModel,
        context: RunContext | None = None,
    ) -> OperationResult[VertexTable]:
        if trace_network.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="topology.vertices",
                        message="Trace network and working model revisions differ",
                    ),
                ),
            )

        epsilon = context.config.tolerances.position_residual_m if context is not None else 1e-10
        candidates: list[_PointCandidate] = []

        for event in trace_network.events:
            incident_surface_ids = tuple(
                sorted(set(int(value) for value in event.incident_surface_ids))
            )
            if len(incident_surface_ids) >= 4:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                            severity=Severity.WARNING,
                            stage="topology.vertices",
                            message=(
                                "A single intersection event is associated "
                                "with four or more surface sources"
                            ),
                        ),
                    ),
                )
            candidates.append(
                _PointCandidate(
                    xyz=readonly_float_array(event.xyz, expected_shape=(3,)),
                    incident_surface_ids=incident_surface_ids,
                    incident_trace_ids=tuple(sorted(set(int(value) for value in event.incident_trace_ids))),
                )
            )

        for trace in trace_network.traces:
            surface_ids = tuple(sorted(set(int(value) for value in trace.surface_ids)))
            candidates.append(
                _PointCandidate(
                    xyz=readonly_float_array(trace.start_xyz, expected_shape=(3,)),
                    incident_surface_ids=surface_ids,
                    incident_trace_ids=(int(trace.trace_id),),
                )
            )
            candidates.append(
                _PointCandidate(
                    xyz=readonly_float_array(trace.end_xyz, expected_shape=(3,)),
                    incident_surface_ids=surface_ids,
                    incident_trace_ids=(int(trace.trace_id),),
                )
            )

        candidates.sort(
            key=lambda candidate: (
                float(candidate.xyz[0]),
                float(candidate.xyz[1]),
                float(candidate.xyz[2]),
                candidate.incident_surface_ids,
                candidate.incident_trace_ids,
            )
        )

        vertices: list[Vertex] = []
        for candidate in candidates:
            close_matches: list[tuple[int, float]] = []
            for index, existing in enumerate(vertices):
                distance = float(np.linalg.norm(candidate.xyz - existing.xyz))
                if distance <= 10.0 * epsilon:
                    close_matches.append((index, distance))

            if not close_matches:
                vertex_id = VertexId(len(vertices))
                vertices.append(
                    Vertex(
                        vertex_id=vertex_id,
                        xyz=candidate.xyz,
                        incident_surface_ids=candidate.incident_surface_ids,
                        incident_trace_ids=candidate.incident_trace_ids,
                    )
                )
                continue

            index, distance = close_matches[0]
            existing = vertices[index]
            if distance > epsilon:
                if distance <= 10.0 * epsilon:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.vertices",
                                message="Nearby distinct vertex sources are in the uncertainty band",
                            ),
                        ),
                    )

            if distance <= epsilon:
                if set(existing.incident_surface_ids) != set(candidate.incident_surface_ids):
                    if len(set(existing.incident_surface_ids) | set(candidate.incident_surface_ids)) >= 4:
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                Diagnostic(
                                    code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                    severity=Severity.WARNING,
                                    stage="topology.vertices",
                                    message="Vertex is associated with four or more surface sources",
                                ),
                            ),
                        )
                    if set(existing.incident_surface_ids) & set(candidate.incident_surface_ids):
                        pass
                    else:
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                Diagnostic(
                                    code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                    severity=Severity.WARNING,
                                    stage="topology.vertices",
                                    message="Nearby vertices with distinct sources must not be merged",
                                ),
                            ),
                        )

                merged_surface_ids = tuple(
                    sorted(
                        set(existing.incident_surface_ids)
                        | set(candidate.incident_surface_ids)
                    )
                )
                merged_trace_ids = tuple(
                    sorted(
                        set(existing.incident_trace_ids)
                        | set(candidate.incident_trace_ids)
                    )
                )
                vertices[index] = Vertex(
                    vertex_id=existing.vertex_id,
                    xyz=existing.xyz,
                    incident_surface_ids=merged_surface_ids,
                    incident_trace_ids=merged_trace_ids,
                )

        ordered = tuple(
            sorted(
                vertices,
                key=lambda vertex: (
                    float(vertex.xyz[0]),
                    float(vertex.xyz[1]),
                    float(vertex.xyz[2]),
                    tuple(vertex.incident_surface_ids),
                    tuple(vertex.incident_trace_ids),
                ),
            )
        )
        reindexed = tuple(
            Vertex(
                vertex_id=VertexId(index),
                xyz=vertex.xyz,
                incident_surface_ids=vertex.incident_surface_ids,
                incident_trace_ids=vertex.incident_trace_ids,
                geometry_ref=vertex.geometry_ref,
            )
            for index, vertex in enumerate(ordered)
        )

        return OperationResult.ok(
            VertexTable(
                vertices=reindexed,
                model_revision=trace_network.model_revision,
            )
        )
