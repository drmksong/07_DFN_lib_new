"""Vertex construction."""

from dataclasses import dataclass
from itertools import combinations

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


def _is_coplanar_overlay_pair(
    first: Vertex,
    second: Vertex,
    working: WorkingModel,
    epsilon: float,
) -> bool:
    if not any(
        record.operation_code == "COPLANAR_OVERLAY"
        for record in working.change_records
    ):
        return False

    surface_by_id = {
        int(surface.surface_id): surface
        for surface in working.surfaces
    }
    first_sources: set[str] = set()
    second_sources: set[str] = set()
    first_planes: list[tuple[np.ndarray, np.ndarray]] = []
    second_planes: list[tuple[np.ndarray, np.ndarray]] = []

    for surface_id in first.incident_surface_ids:
        surface = surface_by_id.get(int(surface_id))
        if surface is None:
            continue
        first_sources.update(str(source_id) for source_id in surface.source.source_ids)
        first_planes.append((
            readonly_float_array(
                surface.region.frame.origin_xyz,
                expected_shape=(3,),
            ),
            readonly_float_array(
                surface.region.frame.basis_xyz[:, 2],
                expected_shape=(3,),
            ),
        ))
    for surface_id in second.incident_surface_ids:
        surface = surface_by_id.get(int(surface_id))
        if surface is None:
            continue
        second_sources.update(str(source_id) for source_id in surface.source.source_ids)
        second_planes.append((
            readonly_float_array(
                surface.region.frame.origin_xyz,
                expected_shape=(3,),
            ),
            readonly_float_array(
                surface.region.frame.basis_xyz[:, 2],
                expected_shape=(3,),
            ),
        ))

    if not first_sources or not second_sources or not first_sources & second_sources:
        return False
    if not first_planes or not second_planes:
        return False

    for first_origin, first_normal in first_planes:
        for second_origin, second_normal in second_planes:
            normal_match = float(
                np.linalg.norm(
                    first_normal - second_normal
                )
            ) <= 10.0 * epsilon or float(
                np.linalg.norm(
                    first_normal + second_normal
                )
            ) <= 10.0 * epsilon
            origin_residual = abs(
                float(np.dot(second_origin - first_origin, first_normal))
            )
            if normal_match and origin_residual <= 10.0 * epsilon:
                return True
    return False


def _resolve_multi_surface_point(
    backend: GeometryBackend,
    surface_by_id: dict[int, object],
    surface_ids: tuple[int, ...],
    candidates: list[_PointCandidate],
    epsilon: float,
    angle_epsilon: float,
) -> OperationResult[np.ndarray]:
    successful: list[tuple[float, tuple[int, int, int], np.ndarray, float]] = []
    uncertain = False
    for combo in combinations(sorted(set(surface_ids)), 3):
        if any(surface_id not in surface_by_id for surface_id in combo):
            continue
        planes: list[Plane] = []
        normals: list[np.ndarray] = []
        origins: list[np.ndarray] = []
        for surface_id in combo:
            surface = surface_by_id[surface_id]
            origin = readonly_float_array(
                surface.region.frame.origin_xyz,
                expected_shape=(3,),
            )
            normal = readonly_float_array(
                surface.region.frame.basis_xyz[:, 2],
                expected_shape=(3,),
            )
            planes.append(Plane(origin_xyz=origin, unit_normal_xyz=normal))
            origins.append(origin)
            normals.append(normal)

        normal_matrix = np.vstack(normals)
        _, singular_values, _ = np.linalg.svd(normal_matrix, full_matrices=False)
        sigma_1 = float(singular_values[0])
        sigma_3 = float(singular_values[-1])
        condition_ratio = sigma_3 / max(sigma_1, 1e-30)
        if sigma_3 <= angle_epsilon * sigma_1:
            uncertain = True
            continue

        plane_result = backend.solve_three_planes(tuple(planes))
        if not plane_result.is_success or plane_result.value is None:
            if plane_result.status == OperationStatus.UNCERTAIN:
                uncertain = True
            continue
        point = readonly_float_array(
            plane_result.value,
            expected_shape=(3,),
        )

        residuals: list[float] = []
        for surface_id in sorted(set(surface_ids)):
            surface = surface_by_id.get(surface_id)
            if surface is None:
                continue
            origin = readonly_float_array(
                surface.region.frame.origin_xyz,
                expected_shape=(3,),
            )
            normal = readonly_float_array(
                surface.region.frame.basis_xyz[:, 2],
                expected_shape=(3,),
            )
            residuals.append(abs(float(np.dot(point - origin, normal))))

        max_residual = max(residuals, default=float("inf"))
        if max_residual <= epsilon:
            successful.append((condition_ratio, combo, point, max_residual))
        elif max_residual <= 10.0 * epsilon:
            uncertain = True

    if successful:
        _, _, point, _ = max(
            successful,
            key=lambda item: (item[0], tuple(-value for value in item[1]), -item[3]),
        )
        return OperationResult.ok(point)
    if uncertain:
        return OperationResult.stop(
            OperationStatus.UNCERTAIN,
            diagnostics=(
                Diagnostic(
                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                    severity=Severity.WARNING,
                    stage="topology.vertices",
                    message="Multi-surface vertex residual or condition is uncertain",
                ),
            ),
        )
    return OperationResult.stop(
        OperationStatus.UNSUPPORTED,
        diagnostics=(
            Diagnostic(
                code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                severity=Severity.WARNING,
                stage="topology.vertices",
                message="No valid 3-plane solution satisfies all multi-surface residuals",
            ),
        ),
    )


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
        multi_candidates: dict[frozenset[int], list[_PointCandidate]] = {}
        multi_surface_vertices = bool(
            getattr(
                getattr(self.backend, "capabilities", None),
                "multi_surface_vertices",
                False,
            )
        )

        for event in trace_network.events:
            surface_ints = tuple(sorted({int(v) for v in event.incident_surface_ids}))
            if len(surface_ints) >= 4:
                if not multi_surface_vertices:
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
            if len(surface_ints) >= 4:
                multi_candidates.setdefault(
                    frozenset(surface_ints),
                    [],
                ).append(candidate)
                continue
            if len(surface_ints) == 3:
                triple_key = (surface_ints[0], surface_ints[1], surface_ints[2])
                triple_candidates.setdefault(triple_key, []).append(candidate)
            else:
                lower_candidates.append(candidate)

        for trace in trace_network.traces:
            surface_ints = tuple(sorted({int(v) for v in trace.surface_ids}))
            if len(surface_ints) >= 4:
                if not multi_surface_vertices:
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
                if len(surface_ints) >= 4:
                    multi_candidates.setdefault(
                        frozenset(surface_ints),
                        [],
                    ).append(candidate)
                    continue
                if len(surface_ints) == 3:
                    triple_key = (surface_ints[0], surface_ints[1], surface_ints[2])
                    triple_candidates.setdefault(triple_key, []).append(candidate)
                else:
                    lower_candidates.append(candidate)

        triple_vertices: list[Vertex] = []
        for surface_set in sorted(multi_candidates, key=lambda item: tuple(sorted(item))):
            group = multi_candidates[surface_set]
            resolved = _resolve_multi_surface_point(
                self.backend,
                surface_by_id,
                tuple(sorted(surface_set)),
                group,
                epsilon,
                context.config.tolerances.angle_rad if context is not None else 1e-10,
            )
            if not resolved.is_success or resolved.value is None:
                return OperationResult.stop(
                    resolved.status,
                    diagnostics=resolved.diagnostics,
                )
            merged_traces = tuple(
                TraceId(trace_id)
                for trace_id in sorted(
                    {
                        int(trace_id)
                        for candidate in group
                        for trace_id in candidate.incident_trace_ids
                    }
                )
            )
            triple_vertices.append(
                Vertex(
                    vertex_id=VertexId(len(triple_vertices)),
                    xyz=resolved.value,
                    incident_surface_ids=tuple(
                        SurfaceId(surface_id)
                        for surface_id in sorted(surface_set)
                    ),
                    incident_trace_ids=merged_traces,
                    geometry_ref=_first_geometry_ref(group),
                )
            )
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
                independent_planes: list[Plane] = []
                for surface_id in triple_key:
                    surface = surface_by_id[surface_id]
                    candidate_plane = Plane(
                        origin_xyz=surface.region.frame.origin_xyz,
                        unit_normal_xyz=surface.region.frame.basis_xyz[:, 2],
                    )
                    duplicate = False
                    for existing in independent_planes:
                        normal_parallel = (
                            abs(float(
                                np.dot(
                                    candidate_plane.unit_normal_xyz,
                                    existing.unit_normal_xyz,
                                )
                            )) >= 1.0 - 10.0 * epsilon
                        )
                        plane_offset = abs(float(
                            np.dot(
                                candidate_plane.origin_xyz
                                - existing.origin_xyz,
                                existing.unit_normal_xyz,
                            )
                        ))
                        if normal_parallel and plane_offset <= 10.0 * epsilon:
                            duplicate = True
                            break
                    if not duplicate:
                        independent_planes.append(candidate_plane)

                if len(independent_planes) == 3:
                    plane_result = self.backend.solve_three_planes(
                        (
                            independent_planes[0],
                            independent_planes[1],
                            independent_planes[2],
                        )
                    )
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
                    for plane in independent_planes:
                        residual = abs(float(
                            np.dot(
                                resolved_xyz - plane.origin_xyz,
                                plane.unit_normal_xyz,
                            )
                        ))
                        if residual > 10.0 * epsilon:
                            return OperationResult.stop(
                                OperationStatus.UNCERTAIN,
                                diagnostics=(
                                    Diagnostic(
                                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                        severity=Severity.WARNING,
                                        stage="topology.vertices",
                                        message=(
                                            "Coplanar seam representative "
                                            "plane residual exceeds tolerance"
                                        ),
                                    ),
                                ),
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
                    multi_surface_vertices = bool(
                        getattr(
                            getattr(self.backend, "capabilities", None),
                            "multi_surface_vertices",
                            False,
                        )
                    )
                    exact_targets = [
                        triple_vertices[index]
                        for index in exact_matches
                    ]
                    target_xyzs = [
                        readonly_float_array(
                            target.xyz,
                            expected_shape=(3,),
                        )
                        for target in exact_targets
                    ]
                    target_sets = [
                        {int(surface_id) for surface_id in target.incident_surface_ids}
                        for target in exact_targets
                    ]
                    same_geometry_vertex = (
                        len(target_xyzs) >= 2
                        and max(
                            float(np.linalg.norm(
                                target_xyzs[index] - target_xyzs[0]
                            ))
                            for index in range(1, len(target_xyzs))
                        ) <= 10.0 * epsilon
                    )
                    coplanar_overlay = any(
                        record.operation_code == "COPLANAR_OVERLAY"
                        for record in working.change_records
                    )
                    seam_vertex = (
                        (coplanar_overlay or multi_surface_vertices)
                        and same_geometry_vertex
                    )
                    independent_planes: list[tuple[np.ndarray, np.ndarray]] = []
                    if seam_vertex:
                        union_surface_ids = sorted(set.union(*target_sets))
                        for surface_id in union_surface_ids:
                            surface = surface_by_id.get(surface_id)
                            if surface is None:
                                seam_vertex = False
                                break
                            origin = readonly_float_array(
                                surface.region.frame.origin_xyz,
                                expected_shape=(3,),
                            )
                            normal = readonly_float_array(
                                surface.region.frame.basis_xyz[:, 2],
                                expected_shape=(3,),
                            )
                            duplicate_plane = False
                            for existing_origin, existing_normal in independent_planes:
                                normal_parallel = (
                                    abs(float(np.dot(normal, existing_normal)))
                                    >= 1.0 - 10.0 * epsilon
                                )
                                plane_offset = abs(float(
                                    np.dot(
                                        origin - existing_origin,
                                        existing_normal,
                                    )
                                ))
                                if normal_parallel and plane_offset <= 10.0 * epsilon:
                                    duplicate_plane = True
                                    break
                            if not duplicate_plane:
                                independent_planes.append((origin, normal))
                        if len(independent_planes) > 3:
                            if not multi_surface_vertices:
                                seam_vertex = False

                    if seam_vertex:
                        merged_xyz = readonly_float_array(
                            np.mean(target_xyzs, axis=0),
                            expected_shape=(3,),
                        )
                        for origin, normal in independent_planes:
                            residual = abs(float(
                                np.dot(
                                    merged_xyz - origin,
                                    normal,
                                )
                            ))
                            if residual > 10.0 * epsilon:
                                seam_vertex = False
                                break
                            if residual > epsilon:
                                return OperationResult.stop(
                                    OperationStatus.UNCERTAIN,
                                    diagnostics=(
                                        Diagnostic(
                                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                            severity=Severity.WARNING,
                                            stage="topology.vertices",
                                            message="Multi-surface vertex residual is in the uncertainty band",
                                        ),
                                    ),
                                )

                    if seam_vertex:
                        merged_surface_ids = tuple(
                            SurfaceId(surface_id)
                            for surface_id in sorted(set.union(*target_sets))
                        )
                        merged_trace_ids = tuple(
                            TraceId(trace_id)
                            for trace_id in sorted(
                                {
                                    int(trace_id)
                                    for target in exact_targets
                                    for trace_id in target.incident_trace_ids
                                }
                            )
                        )
                        merged_geometry_ref = next(
                            (
                                target.geometry_ref
                                for target in exact_targets
                                if target.geometry_ref is not None
                            ),
                            None,
                        )
                        for index in sorted(exact_matches, reverse=True):
                            del triple_vertices[index]
                        triple_vertices.append(
                            Vertex(
                                vertex_id=VertexId(len(triple_vertices)),
                                xyz=merged_xyz,
                                incident_surface_ids=merged_surface_ids,
                                incident_trace_ids=merged_trace_ids,
                                geometry_ref=merged_geometry_ref,
                            )
                        )
                        exact_matches = [len(triple_vertices) - 1]
                    else:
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
        multi_surface_vertices = bool(
            getattr(
                getattr(self.backend, "capabilities", None),
                "multi_surface_vertices",
                False,
            )
        )

        for first_idx in range(len(final_vertices)):
            for second_idx in range(first_idx + 1, len(final_vertices)):
                distance = float(
                    np.linalg.norm(
                        final_vertices[first_idx].xyz
                        - final_vertices[second_idx].xyz
                    )
                )
                if epsilon < distance <= 10.0 * epsilon:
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

        adjacency: list[list[int]] = [
            [] for _ in range(len(final_vertices))
        ]
        for first_idx in range(len(final_vertices)):
            for second_idx in range(first_idx + 1, len(final_vertices)):
                distance = float(
                    np.linalg.norm(
                        final_vertices[first_idx].xyz
                        - final_vertices[second_idx].xyz
                    )
                )
                if distance <= epsilon:
                    adjacency[first_idx].append(second_idx)
                    adjacency[second_idx].append(first_idx)

        merged_final_vertices: list[Vertex] = []
        visited = [False] * len(final_vertices)
        for start_idx in range(len(final_vertices)):
            if visited[start_idx]:
                continue
            component: list[int] = []
            stack = [start_idx]
            visited[start_idx] = True
            while stack:
                idx = stack.pop()
                component.append(idx)
                for neighbor in adjacency[idx]:
                    if not visited[neighbor]:
                        visited[neighbor] = True
                        stack.append(neighbor)

            component_vertices = [
                final_vertices[idx]
                for idx in component
            ]
            if len(component_vertices) == 1:
                merged_final_vertices.append(component_vertices[0])
                continue

            if not multi_surface_vertices:
                if not all(
                    _is_coplanar_overlay_pair(
                        first,
                        second,
                        working,
                        epsilon,
                    )
                    for position, first in enumerate(component_vertices)
                    for second in component_vertices[position + 1 :]
                ):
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
                if len(component_vertices) == 2:
                    merged_final_vertices.append(component_vertices[0])
                    continue

            representative = readonly_float_array(
                np.mean(
                    np.vstack([
                        vertex.xyz
                        for vertex in component_vertices
                    ]),
                    axis=0,
                ),
                expected_shape=(3,),
            )
            independent_planes: list[tuple[np.ndarray, np.ndarray]] = []
            incident_surface_ids: set[SurfaceId] = set()
            incident_trace_ids: set[TraceId] = set()
            geometry_ref = None
            for vertex in component_vertices:
                incident_surface_ids.update(vertex.incident_surface_ids)
                incident_trace_ids.update(vertex.incident_trace_ids)
                if geometry_ref is None:
                    geometry_ref = vertex.geometry_ref
                for surface_id in vertex.incident_surface_ids:
                    surface = surface_by_id.get(int(surface_id))
                    if surface is None:
                        continue
                    origin = readonly_float_array(
                        surface.region.frame.origin_xyz,
                        expected_shape=(3,),
                    )
                    normal = readonly_float_array(
                        surface.region.frame.basis_xyz[:, 2],
                        expected_shape=(3,),
                    )
                    duplicate = False
                    for existing_origin, existing_normal in independent_planes:
                        normal_parallel = (
                            abs(float(np.dot(normal, existing_normal)))
                            >= 1.0 - 10.0 * epsilon
                        )
                        plane_offset = abs(float(
                            np.dot(
                                origin - existing_origin,
                                existing_normal,
                            )
                        ))
                        if normal_parallel and plane_offset <= 10.0 * epsilon:
                            duplicate = True
                            break
                    if not duplicate:
                        independent_planes.append((origin, normal))

            for origin, normal in independent_planes:
                residual = abs(float(
                    np.dot(
                        representative - origin,
                        normal,
                    )
                ))
                if residual > 10.0 * epsilon:
                    return OperationResult.stop(
                        OperationStatus.UNSUPPORTED,
                        diagnostics=(
                            Diagnostic(
                                code="UNSUPPORTED_MULTI_SURFACE_EVENT",
                                severity=Severity.WARNING,
                                stage="topology.vertices",
                                message="Multi-surface vertex cluster residual exceeds tolerance",
                            ),
                        ),
                    )
                if residual > epsilon:
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.vertices",
                                message="Multi-surface vertex cluster residual is in the uncertainty band",
                            ),
                        ),
                    )

            merged_final_vertices.append(
                Vertex(
                    vertex_id=VertexId(len(merged_final_vertices)),
                    xyz=representative,
                    incident_surface_ids=tuple(
                        sorted(incident_surface_ids, key=int)
                    ),
                    incident_trace_ids=tuple(
                        sorted(incident_trace_ids, key=int)
                    ),
                    geometry_ref=geometry_ref,
                )
            )

        final_vertices = merged_final_vertices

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
