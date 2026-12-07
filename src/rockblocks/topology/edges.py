"""Directed-edge construction."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import EdgeId, SurfaceId, TraceId, VertexId
from rockblocks.domain.intersections import TraceNetwork
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import DirectedEdge, EdgeNetwork, Vertex, VertexTable
from rockblocks.geometry.arrays import readonly_float_array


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

        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="topology.edges",
                        message="Edge network construction cancelled",
                    ),
                ),
            )

        epsilon = (
            context.config.tolerances.position_residual_m
            if context is not None
            else 1e-10
        )

        vertex_by_id: dict[int, Vertex] = {}
        for vertex in vertices.vertices:
            vid_int = int(vertex.vertex_id)
            if vid_int in vertex_by_id:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.edges",
                            message=f"Duplicate vertex_id in VertexTable: {vid_int}",
                        ),
                    ),
                )
            vertex_by_id[vid_int] = vertex

        def find_vertex(point: np.ndarray) -> OperationResult[VertexId | None]:
            exact: list[VertexId] = []
            gray: list[VertexId] = []
            for vertex in vertices.vertices:
                distance = float(np.linalg.norm(point - vertex.xyz))
                if distance <= epsilon:
                    exact.append(vertex.vertex_id)
                elif distance <= 10.0 * epsilon:
                    gray.append(vertex.vertex_id)
            if len(exact) > 1:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.edges",
                            message="Ambiguous vertex lookup: multiple vertices match point",
                        ),
                    ),
                )
            if exact:
                if gray:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.edges",
                                message="Matched vertex has a neighbor in the uncertainty band",
                            ),
                        ),
                    )
                return OperationResult.ok(exact[0])
            if gray:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="topology.edges",
                            message="Vertex lookup fell in the uncertainty band",
                        ),
                    ),
                )
            return OperationResult.ok(None)

        edges: list[DirectedEdge] = []
        used_pairs: set[frozenset[int]] = set()
        trace_edge_ids: dict[TraceId, tuple[EdgeId, ...]] = {}
        seen_trace_ids: set[int] = set()
        directed_edge_index = 0

        for trace in trace_network.traces:
            trace_int = int(trace.trace_id)
            if trace_int in seen_trace_ids:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.edges",
                            message=f"Duplicate trace_id detected: {trace_int}",
                        ),
                    ),
                )
            seen_trace_ids.add(trace_int)

            start = readonly_float_array(trace.start_xyz, expected_shape=(3,))
            end = readonly_float_array(trace.end_xyz, expected_shape=(3,))
            trace_length = float(np.linalg.norm(end - start))
            if trace_length <= epsilon:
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
            if trace_length <= 10.0 * epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="topology.edges",
                            message="Trace length lies in the geometric uncertainty band",
                        ),
                    ),
                )

            start_res = find_vertex(start)
            if not start_res.is_success:
                return OperationResult.stop(
                    start_res.status,
                    diagnostics=start_res.diagnostics,
                )
            end_res = find_vertex(end)
            if not end_res.is_success:
                return OperationResult.stop(
                    end_res.status,
                    diagnostics=end_res.diagnostics,
                )
            start_vertex_id = start_res.value
            end_vertex_id = end_res.value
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
            if int(start_vertex_id) == int(end_vertex_id):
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

            unit_dir = (end - start) / trace_length
            interior_vertex_ids: dict[int, float] = {}

            trace_events = [
                event
                for event in trace_network.events
                if trace_int in {int(tid) for tid in event.incident_trace_ids}
            ]
            for event in trace_events:
                point = readonly_float_array(event.xyz, expected_shape=(3,))
                delta = point - start
                s_along = float(np.dot(delta, unit_dir))
                perp_dist = float(np.linalg.norm(delta - s_along * unit_dir))

                if s_along < -10.0 * epsilon or s_along > trace_length + 10.0 * epsilon:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="topology.edges",
                                message="Trace event lies outside trace extent",
                            ),
                        ),
                    )
                if s_along < -epsilon or s_along > trace_length + epsilon:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.edges",
                                message="Trace event lies in the longitudinal endpoint uncertainty band",
                            ),
                        ),
                    )
                if perp_dist > 10.0 * epsilon:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="topology.edges",
                                message="Trace event lies off the trace line",
                            ),
                        ),
                    )
                if perp_dist > epsilon:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.edges",
                                message="Trace event lies in the transverse uncertainty band",
                            ),
                        ),
                    )

                v_res = find_vertex(point)
                if not v_res.is_success:
                    return OperationResult.stop(
                        v_res.status,
                        diagnostics=v_res.diagnostics,
                    )
                if v_res.value is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="topology.edges",
                                message="Trace event point is absent from VertexTable",
                            ),
                        ),
                    )
                vid_int = int(v_res.value)
                if vid_int == int(start_vertex_id):
                    if abs(s_along) > 2.0 * epsilon:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="topology.edges",
                                    message="Start vertex event parameter mismatch",
                                ),
                            ),
                        )
                    continue
                if vid_int == int(end_vertex_id):
                    if abs(s_along - trace_length) > 2.0 * epsilon:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="topology.edges",
                                    message="End vertex event parameter mismatch",
                                ),
                            ),
                        )
                    continue
                if vid_int in interior_vertex_ids:
                    if abs(interior_vertex_ids[vid_int] - s_along) > 2.0 * epsilon:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="topology.edges",
                                    message="Conflicting ordering parameters for vertex along trace",
                                ),
                            ),
                        )
                else:
                    interior_vertex_ids[vid_int] = s_along

            for vertex in vertices.vertices:
                vid_int = int(vertex.vertex_id)
                if vid_int in (int(start_vertex_id), int(end_vertex_id)):
                    continue
                if vid_int in interior_vertex_ids:
                    continue
                delta = vertex.xyz - start
                s_along = float(np.dot(delta, unit_dir))
                clamped_s = min(max(s_along, 0.0), trace_length)
                seg_dist = float(np.linalg.norm(vertex.xyz - (start + clamped_s * unit_dir)))
                if seg_dist > 10.0 * epsilon:
                    continue
                perp_dist = float(np.linalg.norm(delta - s_along * unit_dir))
                if perp_dist <= epsilon and epsilon < s_along < trace_length - epsilon:
                    interior_vertex_ids[vid_int] = s_along
                else:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.edges",
                                message="Vertex lies in the uncertainty band of trace segment",
                            ),
                        ),
                    )

            split_points: list[tuple[float, int]] = [(0.0, int(start_vertex_id))]
            for vid_int in interior_vertex_ids:
                s_vertex = float(np.dot(vertex_by_id[vid_int].xyz - start, unit_dir))
                t_param = s_vertex / trace_length
                if t_param <= 0.0 or t_param >= 1.0:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="topology.edges",
                                message="Interior split vertex parameter lies outside (0, 1)",
                            ),
                        ),
                    )
                split_points.append((t_param, vid_int))
            split_points.append((1.0, int(end_vertex_id)))
            split_points.sort(key=lambda item: (item[0], item[1]))

            surface_ids = tuple(SurfaceId(int(s)) for s in trace.surface_ids)
            trace_created_edges: list[EdgeId] = []
            for (_, start_id), (_, end_id) in zip(split_points, split_points[1:]):
                if start_id == end_id:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="topology.edges",
                                message="Duplicate consecutive vertex in trace split",
                            ),
                        ),
                    )
                seg_len = float(
                    np.linalg.norm(vertex_by_id[end_id].xyz - vertex_by_id[start_id].xyz)
                )
                if seg_len <= epsilon:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="topology.edges",
                                message="Split edge has zero or degenerate length",
                            ),
                        ),
                    )
                if seg_len <= 10.0 * epsilon:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.edges",
                                message="Split edge length lies in the geometric uncertainty band",
                            ),
                        ),
                    )
                pair = frozenset((start_id, end_id))
                if pair in used_pairs:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                severity=Severity.WARNING,
                                stage="topology.edges",
                                message=(
                                    "P0 does not allow one vertex pair to be "
                                    "shared by multiple traces"
                                ),
                            ),
                        ),
                    )
                used_pairs.add(pair)

                forward_id = EdgeId(directed_edge_index)
                reverse_id = EdgeId(directed_edge_index + 1)
                directed_edge_index += 2
                forward = DirectedEdge(
                    edge_id=forward_id,
                    start_vertex_id=VertexId(start_id),
                    end_vertex_id=VertexId(end_id),
                    reverse_edge_id=reverse_id,
                    incident_surface_ids=surface_ids,
                )
                reverse = DirectedEdge(
                    edge_id=reverse_id,
                    start_vertex_id=VertexId(end_id),
                    end_vertex_id=VertexId(start_id),
                    reverse_edge_id=forward_id,
                    incident_surface_ids=surface_ids,
                )
                edges.extend((forward, reverse))
                trace_created_edges.extend((forward_id, reverse_id))

            if not trace_created_edges:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.edges",
                            message="Trace produced no directed edges",
                        ),
                    ),
                )

            trace_edge_ids[TraceId(trace_int)] = tuple(trace_created_edges)

        return OperationResult.ok(
            EdgeNetwork(
                vertices=vertices,
                edges=tuple(edges),
                trace_edge_ids=trace_edge_ids,
                model_revision=trace_network.model_revision,
            )
        )
