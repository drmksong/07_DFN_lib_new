"""Normalization service."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import BoundaryRole, OperationStatus, Severity
from rockblocks.domain.geometry import EllipseRegion, LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId, SurfaceId
from rockblocks.domain.intersections import IntersectionEvent
from rockblocks.domain.provenance import ChangeRecord, SourceReference
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.normalization.coplanar import overlay_coplanar_surfaces

_UNIT_SCALES: dict[str, float] = {
    "m": 1.0,
    "mm": 1e-3,
    "cm": 1e-2,
}


def _signed_area_2d(loop: np.ndarray) -> float:
    x = loop[:, 0]
    y = loop[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _point_segment_distance_2d(
    point: np.ndarray,
    start: np.ndarray,
    end: np.ndarray,
) -> float:
    segment = end - start
    length_sq = float(np.dot(segment, segment))
    if length_sq == 0.0:
        return float(np.linalg.norm(point - start))
    t = float(np.dot(point - start, segment)) / length_sq
    t = min(max(t, 0.0), 1.0)
    projection = start + t * segment
    return float(np.linalg.norm(point - projection))


def _segments_intersect_2d(
    a0: np.ndarray,
    a1: np.ndarray,
    b0: np.ndarray,
    b1: np.ndarray,
    tol: float,
) -> bool:
    if (
        max(float(a0[0]), float(a1[0])) + tol < min(float(b0[0]), float(b1[0]))
        or max(float(b0[0]), float(b1[0])) + tol < min(float(a0[0]), float(a1[0]))
        or max(float(a0[1]), float(a1[1])) + tol < min(float(b0[1]), float(b1[1]))
        or max(float(b0[1]), float(b1[1])) + tol < min(float(a0[1]), float(a1[1]))
    ):
        return False

    if (
        _point_segment_distance_2d(a0, b0, b1) <= tol
        or _point_segment_distance_2d(a1, b0, b1) <= tol
        or _point_segment_distance_2d(b0, a0, a1) <= tol
        or _point_segment_distance_2d(b1, a0, a1) <= tol
    ):
        return True

    def _orient(p: np.ndarray, q: np.ndarray, r: np.ndarray) -> float:
        return float((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))

    o1 = _orient(a0, a1, b0)
    o2 = _orient(a0, a1, b1)
    o3 = _orient(b0, b1, a0)
    o4 = _orient(b0, b1, a1)
    return ((o1 > 0.0 and o2 < 0.0) or (o1 < 0.0 and o2 > 0.0)) and (
        (o3 > 0.0 and o4 < 0.0) or (o3 < 0.0 and o4 > 0.0)
    )


def _prepare_polygon_region(
    region: PolygonRegion,
    unit_scale: float,
    source_id: SourceId,
    context: RunContext,
    origin_shift_xyz: np.ndarray | None = None,
) -> OperationResult[PolygonRegion]:
    if region.hole_loops_uv and not context.config.requested_capabilities.faces_with_holes:
        return OperationResult.stop(
            OperationStatus.UNSUPPORTED,
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="normalization.prepare",
                    message="Faces with holes are unsupported in P0",
                    source_ids=(source_id,),
                ),
            ),
        )

    origin = readonly_float_array(region.frame.origin_xyz, expected_shape=(3,)) * unit_scale
    if origin_shift_xyz is not None:
        origin = origin - origin_shift_xyz
    basis = readonly_float_array(region.frame.basis_xyz, expected_shape=(3, 3))
    if (
        not np.all(np.isfinite(origin))
        or not np.allclose(basis.T @ basis, np.eye(3), rtol=1e-9, atol=1e-12)
        or abs(float(np.linalg.det(basis)) - 1.0) > 1e-9
    ):
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="normalization.prepare",
                    message="Polygon local frame must be orthonormal and right-handed",
                    source_ids=(source_id,),
                ),
            ),
        )

    outer_loop = (
        readonly_float_array(region.outer_loop_uv, expected_shape=(None, 2))
        * unit_scale
    )
    if not np.all(np.isfinite(outer_loop)) or outer_loop.shape[0] < 3:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="normalization.prepare",
                    message="Polygon has fewer than three vertices or non-finite coordinates",
                    source_ids=(source_id,),
                ),
            ),
        )

    pos_tol = context.config.tolerances.position_residual_m
    area_tol = context.config.tolerances.degenerate_area_m2
    angle_tol = context.config.tolerances.angle_rad

    vertex_count = outer_loop.shape[0]
    for index in range(vertex_count):
        edge_len = float(
            np.linalg.norm(outer_loop[(index + 1) % vertex_count] - outer_loop[index])
        )
        if edge_len <= pos_tol:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="normalization.prepare",
                        message="Polygon contains a zero-length or degenerate edge",
                        source_ids=(source_id,),
                    ),
                ),
            )

    signed_area = _signed_area_2d(outer_loop)
    if abs(signed_area) <= area_tol:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="normalization.prepare",
                    message="Polygon has zero or degenerate area",
                    source_ids=(source_id,),
                ),
            ),
        )

    if signed_area < 0.0:
        outer_loop = outer_loop[::-1].copy()

    for first in range(vertex_count):
        a0 = outer_loop[first]
        a1 = outer_loop[(first + 1) % vertex_count]
        for second in range(first + 2, vertex_count):
            if first == 0 and second == vertex_count - 1:
                continue
            b0 = outer_loop[second]
            b1 = outer_loop[(second + 1) % vertex_count]
            if _segments_intersect_2d(a0, a1, b0, b1, pos_tol):
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INPUT_SELF_INTERSECTING_FACE",
                            severity=Severity.ERROR,
                            stage="normalization.prepare",
                            message="Polygon outer loop is self-intersecting",
                            source_ids=(source_id,),
                        ),
                    ),
                )

    if not context.config.requested_capabilities.concave_polygons:
        for index in range(vertex_count):
            prev_pt = outer_loop[(index - 1) % vertex_count]
            curr_pt = outer_loop[index]
            next_pt = outer_loop[(index + 1) % vertex_count]
            edge_prev = curr_pt - prev_pt
            edge_next = next_pt - curr_pt
            denom = float(np.linalg.norm(edge_prev) * np.linalg.norm(edge_next))
            cross_z = float(edge_prev[0] * edge_next[1] - edge_prev[1] * edge_next[0])
            if cross_z / denom < -angle_tol:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="normalization.prepare",
                            message="Concave polygons are unsupported in P0",
                            source_ids=(source_id,),
                        ),
                    ),
                )

    normalized_holes: list[np.ndarray] = []
    for raw_hole in region.hole_loops_uv:
        hole = (
            readonly_float_array(raw_hole, expected_shape=(None, 2)) * unit_scale
        )
        if not np.all(np.isfinite(hole)) or hole.shape[0] < 3:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="normalization.prepare",
                        message="Hole loop has fewer than three vertices or non-finite coordinates",
                        source_ids=(source_id,),
                    ),
                ),
            )
        h_count = hole.shape[0]
        for idx in range(h_count):
            if float(np.linalg.norm(hole[(idx + 1) % h_count] - hole[idx])) <= pos_tol:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INPUT_DEGENERATE_FACE",
                            severity=Severity.ERROR,
                            stage="normalization.prepare",
                            message="Hole loop contains a zero-length or degenerate edge",
                            source_ids=(source_id,),
                        ),
                    ),
                )
        h_area = _signed_area_2d(hole)
        if abs(h_area) <= area_tol:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INPUT_DEGENERATE_FACE",
                        severity=Severity.ERROR,
                        stage="normalization.prepare",
                        message="Hole loop has zero or degenerate area",
                        source_ids=(source_id,),
                    ),
                ),
            )
        if h_area > 0.0:
            hole = hole[::-1].copy()
        for first in range(h_count):
            a0 = hole[first]
            a1 = hole[(first + 1) % h_count]
            for second in range(first + 2, h_count):
                if first == 0 and second == h_count - 1:
                    continue
                b0 = hole[second]
                b1 = hole[(second + 1) % h_count]
                if _segments_intersect_2d(a0, a1, b0, b1, pos_tol):
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INPUT_SELF_INTERSECTING_FACE",
                                severity=Severity.ERROR,
                                stage="normalization.prepare",
                                message="Hole loop is self-intersecting",
                                source_ids=(source_id,),
                            ),
                        ),
                    )
        normalized_holes.append(hole)

    return OperationResult.ok(
        PolygonRegion(
            frame=LocalFrame(origin_xyz=origin, basis_xyz=basis),
            outer_loop_uv=outer_loop,
            hole_loops_uv=tuple(normalized_holes),
            geometry_ref=region.geometry_ref,
        )
    )


@dataclass(frozen=True, slots=True)
class VertexMergeProposal:
    proposal_id: str
    event_indices: tuple[int, ...]
    proposed_xyz: np.ndarray
    incident_surface_ids: tuple[SurfaceId, ...]
    maximum_displacement_m: float
    constraint_residual_m: float
    policy_id: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "proposed_xyz",
            readonly_float_array(self.proposed_xyz, expected_shape=(3,)),
        )


class NormalizationService:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def prepare(
        self,
        source: SourceModel,
        policy: NormalizationPolicy,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="normalization.prepare",
                        message="Normalization cancelled",
                    ),
                ),
            )
        p1_profile_requested = (
            policy.allow_origin_shift
            or policy.allow_coplanar_consolidation
            or context.config.requested_capabilities.coplanar_overlaps
            or context.config.requested_capabilities.multi_surface_vertices
            or context.config.requested_capabilities.multi_surface_edges
        )
        if (
            policy.allow_coordinate_changes
            and not p1_profile_requested
        ):
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="normalization.prepare",
                        message="Coordinate changes are outside P0",
                    ),
                ),
            )
        if policy.allow_vertex_snapping and not p1_profile_requested:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="normalization.prepare",
                        message="Vertex snapping is outside P0",
                    ),
                ),
            )
        if policy.allow_coplanar_consolidation:
            if not context.config.requested_capabilities.coplanar_overlaps:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="normalization.prepare",
                            message="Coplanar consolidation is not requested",
                        ),
                    ),
                )

        unit_scale = _UNIT_SCALES.get(source.length_unit)
        if unit_scale is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_CONFIGURATION",
                        severity=Severity.ERROR,
                        stage="normalization.prepare",
                        message=f"Unsupported length unit: {source.length_unit}",
                    ),
                ),
            )

        surfaces: list[CuttingSurface] = []
        change_records: list[ChangeRecord] = []

        origin_shift_xyz: np.ndarray | None = None
        if policy.allow_origin_shift:
            if not policy.allow_coordinate_changes:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_CONFIGURATION",
                            severity=Severity.ERROR,
                            stage="normalization.prepare",
                            message=(
                                "allow_origin_shift requires "
                                "allow_coordinate_changes"
                            ),
                        ),
                    ),
                )

            boundary_points: list[np.ndarray] = []
            for boundary in source.solid.boundary_faces:
                if isinstance(boundary.region, EllipseRegion):
                    continue
                origin = readonly_float_array(
                    boundary.region.frame.origin_xyz,
                    expected_shape=(3,),
                )
                basis = readonly_float_array(
                    boundary.region.frame.basis_xyz,
                    expected_shape=(3, 3),
                )
                loop = readonly_float_array(
                    boundary.region.outer_loop_uv,
                    expected_shape=(None, 2),
                )
                global_points = (
                    loop * unit_scale
                ) @ basis[:, :2].T + origin * unit_scale
                if np.all(np.isfinite(global_points)):
                    boundary_points.append(global_points)

            if boundary_points:
                all_boundary_points = np.vstack(boundary_points)
                if float(np.max(np.abs(all_boundary_points))) > 1.0e4:
                    minimum = np.min(all_boundary_points, axis=0)
                    maximum = np.max(all_boundary_points, axis=0)
                    origin_shift_xyz = 0.5 * (minimum + maximum)

        for joint_index, joint in enumerate(source.joints):
            if isinstance(joint.region, EllipseRegion):
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="normalization.prepare",
                            message="Analytic ellipse joints are unsupported in P0",
                            source_ids=(joint.source_id,),
                        ),
                    ),
                )

            region_result = _prepare_polygon_region(
                joint.region,
                unit_scale,
                joint.source_id,
                context,
                origin_shift_xyz,
            )
            if not region_result.is_success or region_result.value is None:
                return OperationResult.stop(
                    region_result.status,
                    diagnostics=region_result.diagnostics,
                )

            surfaces.append(
                CuttingSurface(
                    surface_id=SurfaceId(joint_index),
                    region=region_result.value,
                    source=SourceReference(source_ids=(joint.source_id,)),
                    boundary_roles=frozenset(),
                )
            )

        boundary_offset = len(source.joints)
        for boundary_index, boundary in enumerate(source.solid.boundary_faces):
            region_result = _prepare_polygon_region(
                boundary.region,
                unit_scale,
                boundary.source_id,
                context,
                origin_shift_xyz,
            )
            if not region_result.is_success or region_result.value is None:
                return OperationResult.stop(
                    region_result.status,
                    diagnostics=region_result.diagnostics,
                )

            surfaces.append(
                CuttingSurface(
                    surface_id=SurfaceId(boundary_offset + boundary_index),
                    region=region_result.value,
                    source=SourceReference(source_ids=(boundary.source_id,)),
                    boundary_roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
                )
            )

        if unit_scale != 1.0:
            all_source_ids = tuple(
                dict.fromkeys(
                    [
                        *(joint.source_id for joint in source.joints),
                        *(boundary.source_id for boundary in source.solid.boundary_faces),
                    ]
                )
            )
            affected_refs = tuple(
                f"surface:{int(surface.surface_id)}" for surface in surfaces
            )
            change_records.append(
                ChangeRecord(
                    change_id="unit-conversion",
                    policy_id=policy.policy_id,
                    operation_code="UNIT_CONVERSION",
                    source_ids=all_source_ids,
                    affected_object_refs=affected_refs,
                    before_artifact_ref=None,
                    after_artifact_ref=None,
                    max_displacement_m=0.0,
                    description=(
                        f"Converted source unit {source.length_unit} to m "
                        f"(scale={unit_scale:g})"
                    ),
                )
            )

        if policy.allow_coplanar_consolidation:
            overlay_result = overlay_coplanar_surfaces(
                tuple(surfaces),
                self.backend,
                context.config.tolerances.position_residual_m,
            )
            if not overlay_result.is_success or overlay_result.value is None:
                return OperationResult.stop(
                    overlay_result.status,
                    diagnostics=overlay_result.diagnostics,
                )
            previous_surface_ids = tuple(surface.surface_id for surface in surfaces)
            surfaces = list(overlay_result.value)
            if tuple(surface.surface_id for surface in surfaces) != previous_surface_ids:
                all_source_ids = tuple(
                    dict.fromkeys(
                        [
                            *(joint.source_id for joint in source.joints),
                            *(boundary.source_id for boundary in source.solid.boundary_faces),
                        ]
                    )
                )
                affected_refs = tuple(
                    f"surface:{int(surface.surface_id)}" for surface in surfaces
                )
                change_records.append(
                    ChangeRecord(
                        change_id="coplanar-overlay",
                        policy_id=policy.policy_id,
                        operation_code="COPLANAR_OVERLAY",
                        source_ids=all_source_ids,
                        affected_object_refs=affected_refs,
                        before_artifact_ref=None,
                        after_artifact_ref=None,
                        max_displacement_m=0.0,
                        description=(
                            "Reconstructed coplanar source patches by 2D overlay "
                            "and convex decomposition"
                        ),
                    )
                )

        if origin_shift_xyz is not None:
            all_source_ids = tuple(
                dict.fromkeys(
                    [
                        *(joint.source_id for joint in source.joints),
                        *(boundary.source_id for boundary in source.solid.boundary_faces),
                    ]
                )
            )
            affected_refs = tuple(
                f"surface:{int(surface.surface_id)}" for surface in surfaces
            )
            change_records.append(
                ChangeRecord(
                    change_id="origin-shift",
                    policy_id=policy.policy_id,
                    operation_code="ORIGIN_SHIFT",
                    source_ids=all_source_ids,
                    affected_object_refs=affected_refs,
                    before_artifact_ref=None,
                    after_artifact_ref=None,
                    max_displacement_m=float(np.linalg.norm(origin_shift_xyz)),
                    description=(
                        "Shifted all working coordinates to the exterior "
                        "boundary AABB center "
                        f"work_origin={tuple(float(v) for v in origin_shift_xyz)}"
                    ),
                )
            )

        return OperationResult.ok(
            WorkingModel(
                model_revision="working-v1",
                surfaces=tuple(surfaces),
                source_model_ref="source",
                change_records=tuple(change_records),
                origin_shift_xyz=(
                    tuple(float(v) for v in origin_shift_xyz)
                    if origin_shift_xyz is not None
                    else None
                ),
            )
        )

    def propose_vertex_merge(
        self,
        events: Sequence[IntersectionEvent],
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[tuple[VertexMergeProposal, ...]]:
        del working
        event_list = tuple(events)
        if len(event_list) < 2:
            return OperationResult.ok(())

        epsilon = context.config.tolerances.position_residual_m
        policy = context.config.normalization_policy
        coords = [
            readonly_float_array(event.xyz, expected_shape=(3,))
            for event in event_list
        ]
        surface_sets = [
            frozenset(int(surface_id) for surface_id in event.incident_surface_ids)
            for event in event_list
        ]

        count = len(event_list)
        adjacency: list[list[int]] = [[] for _ in range(count)]
        has_gray_zone = False
        for first in range(count):
            for second in range(first + 1, count):
                distance = float(np.linalg.norm(coords[first] - coords[second]))
                if distance <= epsilon:
                    adjacency[first].append(second)
                    adjacency[second].append(first)
                elif distance <= 10.0 * epsilon:
                    has_gray_zone = True

        visited = [False] * count
        needs_repair = False
        has_chain_conflict = False
        has_distinct_conflict = False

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
            if len(component) < 2:
                continue

            diameter = max(
                float(np.linalg.norm(coords[u] - coords[v]))
                for index, u in enumerate(component)
                for v in component[index + 1 :]
            )
            if diameter > epsilon:
                needs_repair = True
                has_chain_conflict = True

            union_surfaces = frozenset().union(*(surface_sets[index] for index in component))
            triples = {
                surface_sets[index]
                for index in component
                if len(surface_sets[index]) == 3
            }
            same_sources = len({surface_sets[index] for index in component}) == 1
            subset_of_single_triple = (
                len(triples) == 1
                and len(union_surfaces) == 3
                and all(
                    len(surface_sets[index]) in (2, 3)
                    and surface_sets[index].issubset(union_surfaces)
                    for index in component
                )
            )
            if len(union_surfaces) > 3 or not (same_sources or subset_of_single_triple):
                needs_repair = True
                has_distinct_conflict = True

        if policy.allow_coordinate_changes or policy.allow_vertex_snapping:
            if needs_repair or has_gray_zone:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="normalization.propose_vertex_merge",
                            message="Automatic vertex merge proposals are not implemented in P0",
                        ),
                    ),
                )
            return OperationResult.ok(())

        if has_chain_conflict:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="VERTEX_MERGE_CONFLICT",
                        severity=Severity.ERROR,
                        stage="normalization.propose_vertex_merge",
                        message="Chain proximity detected; transitive vertex merging is forbidden in P0",
                    ),
                ),
            )
        if has_distinct_conflict:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="VERTEX_MERGE_CONFLICT",
                        severity=Severity.ERROR,
                        stage="normalization.propose_vertex_merge",
                        message="Nearby events with distinct sources require coordinate changes forbidden by policy",
                    ),
                ),
            )
        if has_gray_zone:
            return OperationResult.stop(
                OperationStatus.UNCERTAIN,
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="normalization.propose_vertex_merge",
                        message="Nearby events lie in the vertex merge uncertainty band",
                    ),
                ),
            )
        return OperationResult.ok(())

    def apply_vertex_merge(
        self,
        proposal: VertexMergeProposal,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        del proposal, working, context
        return OperationResult.stop(
            OperationStatus.UNSUPPORTED,
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="normalization.apply_vertex_merge",
                    message="P0 vertex merge is disabled",
                ),
            ),
        )
