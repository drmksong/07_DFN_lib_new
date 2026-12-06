"""Directed-edge construction."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.intersections import TraceNetwork
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import DirectedEdge, EdgeLoop, EdgeNetwork, VertexTable
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.domain.ids import EdgeId


class EdgeNetworkBuilder:
    def build(
        self,
        trace_network: TraceNetwork,
        vertices: VertexTable,
        context: RunContext | None = None,
    ) -> OperationResult[EdgeNetwork]:
        if trace_network.model_revision != vertices.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="topology.edges",
                        message="Trace network and vertex table revisions differ",
                    ),
                ),
            )

        epsilon = context.config.tolerances.position_residual_m if context is not None else 1e-10
        edges: list[DirectedEdge] = []
        trace_edge_ids: dict[int, tuple[EdgeId, ...]] = {}
        directed_edge_index = 0

        def find_vertex(point: np.ndarray) -> int | None:
            for vertex in vertices.vertices:
                if float(np.linalg.norm(point - vertex.xyz)) <= epsilon:
                    return int(vertex.vertex_id)
            return None

        for trace in trace_network.traces:
            start = readonly_float_array(trace.start_xyz, expected_shape=(3,))
            end = readonly_float_array(trace.end_xyz, expected_shape=(3,))
            if float(np.linalg.norm(end - start)) <= epsilon:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.edges",
                            message="Trace has zero or degenerate length",
                        ),
                    ),
                )

            start_vertex_id = find_vertex(start)
            end_vertex_id = find_vertex(end)
            if start_vertex_id is None or end_vertex_id is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.edges",
                            message="Trace endpoint is absent from VertexTable",
                        ),
                    ),
                )

            if start_vertex_id == end_vertex_id:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.edges",
                            message="Trace collapses to an empty-length edge",
                        ),
                    ),
                )

            trace_events = [
                event
                for event in trace_network.events
                if int(trace.trace_id) in event.incident_trace_ids
            ]
            split_points: list[tuple[float, int]] = [
                (0.0, start_vertex_id),
                (1.0, end_vertex_id),
            ]
            direction = end - start
            direction_norm_squared = float(np.dot(direction, direction))
            for event in trace_events:
                if float(np.dot(event.xyz - start, direction)) / direction_norm_squared <= 0.0:
                    continue
                if float(np.dot(event.xyz - start, direction)) / direction_norm_squared >= 1.0:
                    continue
                midpoint_distance = float(
                    np.linalg.norm(
                        np.cross(event.xyz - start, direction)
                    )
                    / np.linalg.norm(direction)
                )
                if midpoint_distance > epsilon:
                    continue
                vertex_id = find_vertex(readonly_float_array(event.xyz, expected_shape=(3,)))
                if vertex_id is not None:
                    parameter = float(
                        np.dot(event.xyz - start, direction)
                        / direction_norm_squared
                    )
                    split_points.append((parameter, vertex_id))

            split_points = sorted(set(split_points), key=lambda item: item[0])
            trace_created_edges: list[EdgeId] = []
            for (start_parameter, start_id), (end_parameter, end_id) in zip(
                split_points,
                split_points[1:],
            ):
                del start_parameter, end_parameter
                if start_id == end_id:
                    continue
                pair = frozenset((start_id, end_id))
                existing = [
                    edge
                    for edge in edges
                    if frozenset((int(edge.start_vertex_id), int(edge.end_vertex_id))) == pair
                ]
                if existing:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                severity=Severity.WARNING,
                                stage="topology.edges",
                                message="P0 does not allow one vertex pair to be shared by multiple traces",
                            ),
                        ),
                    )

                forward_id = EdgeId(directed_edge_index)
                reverse_id = EdgeId(directed_edge_index + 1)
                directed_edge_index += 2
                forward = DirectedEdge(
                    edge_id=forward_id,
                    start_vertex_id=int_to_vertex_id(start_id),
                    end_vertex_id=int_to_vertex_id(end_id),
                    reverse_edge_id=reverse_id,
                    incident_surface_ids=trace.surface_ids,
                )
                reverse = DirectedEdge(
                    edge_id=reverse_id,
                    start_vertex_id=int_to_vertex_id(end_id),
                    end_vertex_id=int_to_vertex_id(start_id),
                    reverse_edge_id=forward_id,
                    incident_surface_ids=trace.surface_ids,
                )
                edges.extend((forward, reverse))
                trace_created_edges.extend((forward_id, reverse_id))

            trace_edge_ids[int(trace.trace_id)] = tuple(sorted(set(trace_created_edges)))

        return OperationResult.ok(
            EdgeNetwork(
                vertices=vertices,
                edges=tuple(edges),
                trace_edge_ids=trace_edge_ids,
                model_revision=trace_network.model_revision,
            )
        )


def int_to_vertex_id(value: int):
    from rockblocks.domain.ids import VertexId
    return VertexId(value)
