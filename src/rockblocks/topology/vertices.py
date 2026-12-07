"""Vertex construction."""

from dataclasses import dataclass

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.geometry import Plane
from rockblocks.domain.ids import GeometryRef, SurfaceId, TraceId, VertexId
from rockblocks.domain.intersections import TraceNetwork
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import Vertex, VertexTable
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.normalization.service import NormalizationService


@dataclass(frozen=True, slots=True)
class _PointCandidate:
    xyz: np.ndarray
    incident_surface_ids: tuple[SurfaceId, ...]
    incident_trace_ids: tuple[TraceId, ...]
    geometry_ref: GeometryRef | None = None


def _first_geometry_ref(candidates: list[_PointCandidate]) -> GeometryRef | None:
    for candidate in candidates:
        if candidate.geometry_ref is not None:
            return candidate.geometry_ref
    return None


def _representative_xyz(candidates: list[_PointCandidate]) -> np.ndarray:
    first = candidates[0].xyz
    if all(np.array_equal(candidate.xyz, first) for candidate in candidates[1:]):
        return first
    stacked = np.vstack([candidate.xyz for candidate in candidates])
    return readonly_float_array(np.mean(stacked, axis=0), expected_shape=(3,))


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

        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="topology.vertices",
                        message="Vertex construction cancelled",
                    ),
                ),
            )

        epsilon = (
            context.config.tolerances.position_residual_m
            if context is not None
            else 1e-10
        )
        surface_by_id = {
            int(surface.surface_id): surface
            for surface in working.surfaces
        }

        triple_candidates: dict[tuple[int, int, int], list[_PointCandidate]] = {}
        lower_candidates: list[_PointCandidate] = []

        for event in trace_network.events:
            surface_ints = tuple(sorted({int(v) for v in event.incident_surface_ids}))
            if len(surface_ints) >= 4:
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
            candidate = _PointCandidate(
                xyz=readonly_float_array(event.xyz, expected_shape=(3,)),
                incident_surface_ids=tuple(SurfaceId(s) for s in surface_ints),
                incident_trace_ids=tuple(
                    TraceId(t) for t in sorted({int(v) for v in event.incident_trace_ids})
                ),
                geometry_ref=event.geometry_ref,
            )
            if len(surface_ints) == 3:
                triple_key = (surface_ints[0], surface_ints[1], surface_ints[2])
                triple_candidates.setdefault(triple_key, []).append(candidate)
            else:
                lower_candidates.append(candidate)

        for trace in trace_network.traces:
            surface_ints = tuple(sorted({int(v) for v in trace.surface_ids}))
            if len(surface_ints) >= 4:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                            severity=Severity.WARNING,
                            stage="topology.vertices",
                            message="Trace is associated with four or more surface sources",
                        ),
                    ),
                )
            surface_ids = tuple(SurfaceId(s) for s in surface_ints)
            trace_ids = (TraceId(int(trace.trace_id)),)
            for point_xyz in (trace.start_xyz, trace.end_xyz):
                candidate = _PointCandidate(
                    xyz=readonly_float_array(point_xyz, expected_shape=(3,)),
                    incident_surface_ids=surface_ids,
                    incident_trace_ids=trace_ids,
                    geometry_ref=trace.geometry_ref,
                )
                if len(surface_ints) == 3:
                    triple_key = (surface_ints[0], surface_ints[1], surface_ints[2])
                    triple_candidates.setdefault(triple_key, []).append(candidate)
                else:
                    lower_candidates.append(candidate)

        triple_vertices: list[Vertex] = []
        for triple_key in sorted(triple_candidates):
            group = triple_candidates[triple_key]
            if surface_by_id:
                missing = [sid for sid in triple_key if sid not in surface_by_id]
                if missing:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="REVISION_MISMATCH",
                                severity=Severity.ERROR,
                                stage="topology.vertices",
                                message=f"Event references unknown surface IDs: {missing}",
                            ),
                        ),
                    )
                plane_tuple = (
                    Plane(
                        origin_xyz=surface_by_id[triple_key[0]].region.frame.origin_xyz,
                        unit_normal_xyz=surface_by_id[triple_key[0]].region.frame.basis_xyz[:, 2],
                    ),
                    Plane(
                        origin_xyz=surface_by_id[triple_key[1]].region.frame.origin_xyz,
                        unit_normal_xyz=surface_by_id[triple_key[1]].region.frame.basis_xyz[:, 2],
                    ),
                    Plane(
                        origin_xyz=surface_by_id[triple_key[2]].region.frame.origin_xyz,
                        unit_normal_xyz=surface_by_id[triple_key[2]].region.frame.basis_xyz[:, 2],
                    ),
                )
                plane_result = self.backend.solve_three_planes(plane_tuple)
                if not plane_result.is_success or plane_result.value is None:
                    return OperationResult.stop(
                        plane_result.status,
                        diagnostics=plane_result.diagnostics,
                    )
                resolved_xyz = readonly_float_array(
                    plane_result.value,
                    expected_shape=(3,),
                )
            else:
                resolved_xyz = _representative_xyz(group)

            max_residual = max(
                float(np.linalg.norm(candidate.xyz - resolved_xyz))
                for candidate in group
            )
            if max_residual > 10.0 * epsilon:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="VERTEX_MERGE_CONFLICT",
                            severity=Severity.ERROR,
                            stage="topology.vertices",
                            message=(
                                "Intersection candidates for triple "
                                f"{triple_key} exceed vertex conflict threshold"
                            ),
                        ),
                    ),
                )
            if max_residual > epsilon:
                return OperationResult.stop(
                    OperationStatus.UNCERTAIN,
                    diagnostics=(
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="topology.vertices",
                            message=(
                                "Intersection candidates for triple "
                                f"{triple_key} lie in the residual uncertainty band"
                            ),
                        ),
                    ),
                )

            merged_traces = tuple(
                TraceId(t)
                for t in sorted(
                    {
                        int(tid)
                        for candidate in group
                        for tid in candidate.incident_trace_ids
                    }
                )
            )
            triple_vertices.append(
                Vertex(
                    vertex_id=VertexId(len(triple_vertices)),
                    xyz=resolved_xyz,
                    incident_surface_ids=tuple(SurfaceId(s) for s in triple_key),
                    incident_trace_ids=merged_traces,
                    geometry_ref=_first_geometry_ref(group),
                )
            )

        unattached_lower: list[_PointCandidate] = []
        for candidate in lower_candidates:
            if len(candidate.incident_surface_ids) == 2:
                cand_surface_set = {int(s) for s in candidate.incident_surface_ids}
                exact_matches: list[int] = []
                gray_matches: list[int] = []
                for idx, triple_vertex in enumerate(triple_vertices):
                    triple_surface_set = {
                        int(s) for s in triple_vertex.incident_surface_ids
                    }
                    if not cand_surface_set.issubset(triple_surface_set):
                        continue
                    distance = float(np.linalg.norm(candidate.xyz - triple_vertex.xyz))
                    if distance <= epsilon:
                        exact_matches.append(idx)
                    elif distance <= 10.0 * epsilon:
                        gray_matches.append(idx)

                if len(exact_matches) > 1:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                severity=Severity.WARNING,
                                stage="topology.vertices",
                                message="Endpoint matches multiple triple intersections",
                            ),
                        ),
                    )
                if exact_matches:
                    if gray_matches:
                        return OperationResult.stop(
                            OperationStatus.UNCERTAIN,
                            diagnostics=(
                                Diagnostic(
                                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                    severity=Severity.WARNING,
                                    stage="topology.vertices",
                                    message="Endpoint is also near another triple intersection",
                                ),
                            ),
                        )
                    target_idx = exact_matches[0]
                    target = triple_vertices[target_idx]
                    merged_traces = tuple(
                        TraceId(t)
                        for t in sorted(
                            {
                                *(int(t) for t in target.incident_trace_ids),
                                *(int(t) for t in candidate.incident_trace_ids),
                            }
                        )
                    )
                    triple_vertices[target_idx] = Vertex(
                        vertex_id=target.vertex_id,
                        xyz=target.xyz,
                        incident_surface_ids=target.incident_surface_ids,
                        incident_trace_ids=merged_traces,
                        geometry_ref=target.geometry_ref or candidate.geometry_ref,
                    )
                    continue
                if gray_matches:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.vertices",
                                message="Trace endpoint lies in the uncertainty band of a triple intersection",
                            ),
                        ),
                    )
            unattached_lower.append(candidate)

        free_vertices: list[Vertex] = []
        lower_by_sources: dict[tuple[int, ...], list[_PointCandidate]] = {}
        for candidate in unattached_lower:
            source_key = tuple(int(s) for s in candidate.incident_surface_ids)
            lower_by_sources.setdefault(source_key, []).append(candidate)

        for source_key in sorted(lower_by_sources):
            bucket = lower_by_sources[source_key]
            count = len(bucket)
            adjacency: list[list[int]] = [[] for _ in range(count)]
            for first in range(count):
                for second in range(first + 1, count):
                    distance = float(
                        np.linalg.norm(bucket[first].xyz - bucket[second].xyz)
                    )
                    if distance <= epsilon:
                        adjacency[first].append(second)
                        adjacency[second].append(first)

            visited = [False] * count
            components: list[list[int]] = []
            for start in range(count):
                if visited[start]:
                    continue
                component: list[int] = []
                stack = [start]
                visited[start] = True
                while stack:
                    node = stack.pop()
                    component.append(node)
                    for neighbor in adjacency[node]:
                        if not visited[neighbor]:
                            visited[neighbor] = True
                            stack.append(neighbor)
                components.append(component)

            for comp_index, first_comp in enumerate(components):
                for second_comp in components[comp_index + 1 :]:
                    min_dist = min(
                        float(np.linalg.norm(bucket[u].xyz - bucket[v].xyz))
                        for u in first_comp
                        for v in second_comp
                    )
                    if min_dist <= 10.0 * epsilon:
                        return OperationResult.stop(
                            OperationStatus.UNCERTAIN,
                            diagnostics=(
                                Diagnostic(
                                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                    severity=Severity.WARNING,
                                    stage="topology.vertices",
                                    message="Same-source vertex candidates lie in the uncertainty band",
                                ),
                            ),
                        )

            for component in components:
                comp_candidates = [bucket[idx] for idx in component]
                if len(comp_candidates) > 1:
                    diameter = max(
                        float(
                            np.linalg.norm(
                                comp_candidates[i].xyz - comp_candidates[j].xyz
                            )
                        )
                        for i in range(len(comp_candidates))
                        for j in range(i + 1, len(comp_candidates))
                    )
                    if diameter > 10.0 * epsilon:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="VERTEX_MERGE_CONFLICT",
                                    severity=Severity.ERROR,
                                    stage="topology.vertices",
                                    message="Chain of same-source vertex candidates exceeds conflict threshold",
                                ),
                            ),
                        )
                    if diameter > epsilon:
                        return OperationResult.stop(
                            OperationStatus.UNCERTAIN,
                            diagnostics=(
                                Diagnostic(
                                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                    severity=Severity.WARNING,
                                    stage="topology.vertices",
                                    message="Chain proximity exceeds vertex merge tolerance",
                                ),
                            ),
                        )

                merged_traces = tuple(
                    TraceId(t)
                    for t in sorted(
                        {
                            int(tid)
                            for candidate in comp_candidates
                            for tid in candidate.incident_trace_ids
                        }
                    )
                )
                free_vertices.append(
                    Vertex(
                        vertex_id=VertexId(0),
                        xyz=_representative_xyz(comp_candidates),
                        incident_surface_ids=tuple(SurfaceId(s) for s in source_key),
                        incident_trace_ids=merged_traces,
                        geometry_ref=_first_geometry_ref(comp_candidates),
                    )
                )

        final_vertices = [*triple_vertices, *free_vertices]
        for first_idx in range(len(final_vertices)):
            for second_idx in range(first_idx + 1, len(final_vertices)):
                distance = float(
                    np.linalg.norm(
                        final_vertices[first_idx].xyz - final_vertices[second_idx].xyz
                    )
                )
                if distance <= epsilon:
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

        for vertex in final_vertices:
            incident_set = {int(s) for s in vertex.incident_surface_ids}
            for surface in working.surfaces:
                if int(surface.surface_id) in incident_set:
                    continue
                frame = surface.region.frame
                origin = frame.origin_xyz
                normal = frame.basis_xyz[:, 2]
                signed_plane_dist = float(np.dot(vertex.xyz - origin, normal))
                plane_distance = abs(signed_plane_dist)
                if plane_distance > 10.0 * epsilon:
                    continue
                if plane_distance <= epsilon:
                    check = self.backend.point_in_surface(vertex.xyz, surface.region)
                    if not check.is_success:
                        return OperationResult.stop(
                            check.status,
                            diagnostics=check.diagnostics,
                        )
                    if check.value in (0, 1):
                        return OperationResult.stop(
                            OperationStatus.UNSUPPORTED,
                            diagnostics=(
                                Diagnostic(
                                    code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                    severity=Severity.WARNING,
                                    stage="topology.vertices",
                                    message=(
                                        "Vertex lies on additional cutting surface "
                                        f"{int(surface.surface_id)}"
                                    ),
                                ),
                            ),
                        )
                else:
                    projected = vertex.xyz - signed_plane_dist * normal
                    check = self.backend.point_in_surface(projected, surface.region)
                    if not check.is_success:
                        return OperationResult.stop(
                            check.status,
                            diagnostics=check.diagnostics,
                        )
                    if check.value in (0, 1):
                        return OperationResult.stop(
                            OperationStatus.UNCERTAIN,
                            diagnostics=(
                                Diagnostic(
                                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                    severity=Severity.WARNING,
                                    stage="topology.vertices",
                                    message=(
                                        "Vertex lies in the plane uncertainty band of "
                                        f"cutting surface {int(surface.surface_id)}"
                                    ),
                                ),
                            ),
                        )

        ordered = tuple(
            sorted(
                final_vertices,
                key=lambda vertex: (
                    float(vertex.xyz[0]),
                    float(vertex.xyz[1]),
                    float(vertex.xyz[2]),
                    tuple(int(s) for s in vertex.incident_surface_ids),
                    tuple(int(t) for t in vertex.incident_trace_ids),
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
