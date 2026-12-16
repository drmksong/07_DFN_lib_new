"""Finite-surface pair intersection service."""

import math

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.geometry import EllipseRegion, PolygonRegion
from rockblocks.domain.ids import TraceId
from rockblocks.domain.intersections import IntersectionTrace, SurfaceIntersectionSet
from rockblocks.domain.results import OperationResult
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.mlx_ops import (
    batch_aabb_overlap_pairs,
    batch_plane_polygon_distance_filter,
    mlx_availability,
)
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.spatial_index import SpatialIndex


def _surface_polygon_points(surface) -> np.ndarray:
    region = surface.region
    if isinstance(region, PolygonRegion):
        return np.asarray(
            region.outer_loop_uv @ region.frame.basis_xyz[:, :2].T
            + region.frame.origin_xyz,
            dtype=np.float64,
        )
    if isinstance(region, EllipseRegion):
        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
        normal = np.cross(
            np.asarray(region.frame.basis_xyz[:, 0], dtype=np.float64),
            np.asarray(region.frame.basis_xyz[:, 1], dtype=np.float64),
        )
        normal = normal / max(float(np.linalg.norm(normal)), 1e-300)
        basis_x = np.asarray(region.frame.basis_xyz[:, 0], dtype=np.float64)
        basis_y = np.asarray(region.frame.basis_xyz[:, 1], dtype=np.float64)
        angles = np.linspace(0.0, 2.0 * np.pi, 32, endpoint=False)
        scale = 1.0 / math.cos(math.pi / 32)
        outer_major_m = float(region.semi_major_m) * scale
        outer_minor_m = float(region.semi_minor_m) * scale
        return np.asarray(
            [
                origin
                + outer_major_m * np.cos(angle) * basis_x
                + outer_minor_m * np.sin(angle) * basis_y
                for angle in angles
            ],
            dtype=np.float64,
        )
    return np.asarray([region.frame.origin_xyz], dtype=np.float64)


def _surface_bounding_arrays(
    surfaces: tuple,
) -> tuple[np.ndarray, np.ndarray]:
    mins: list[np.ndarray] = []
    maxs: list[np.ndarray] = []
    for surface in surfaces:
        points = _surface_polygon_points(surface)
        mins.append(np.min(points, axis=0))
        maxs.append(np.max(points, axis=0))
    if not mins:
        return (
            np.empty((0, 3), dtype=np.float64),
            np.empty((0, 3), dtype=np.float64),
        )
    return np.vstack(mins), np.vstack(maxs)


def _surface_plane(
    surface,
) -> tuple[np.ndarray, float]:
    region = surface.region
    origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
    basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
    normal = np.cross(basis[:, 0], basis[:, 1])
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm <= 1e-300:
        return np.array([0.0, 0.0, 1.0]), float(origin[2])
    normal = normal / normal_norm
    return normal, float(np.dot(normal, origin))


class SurfaceIntersectionService:
    def __init__(
        self,
        backend: GeometryBackend,
        spatial_index: SpatialIndex,
    ) -> None:
        self.backend = backend
        self.spatial_index = spatial_index

    def build(
        self,
        working: WorkingModel,
        *,
        model_revision: str | None = None,
        context: RunContext | None = None,
    ) -> OperationResult[SurfaceIntersectionSet]:
        revision = model_revision or working.model_revision
        traces = []
        point_contacts = []
        coplanar_overlaps = []

        surfaces = tuple(working.surfaces)
        surface_by_id = {surface.surface_id: surface for surface in surfaces}
        if context is not None:
            tolerance = context.config.tolerances.position_residual_m
        elif hasattr(self.backend, "_tolerances"):
            tolerance = float(getattr(self.backend, "_tolerances").position_residual_m)
        else:
            tolerance = 1e-10
        expansion_m = 10.0 * tolerance

        candidate_pairs = self.spatial_index.candidate_surface_pairs(
            surfaces,
            expansion_m=expansion_m,
        )
        if mlx_availability() and candidate_pairs:
            surface_index_by_id = {
                surface.surface_id: index
                for index, surface in enumerate(surfaces)
            }
            surface_mins, surface_maxs = _surface_bounding_arrays(surfaces)
            broad_pair_indices = batch_aabb_overlap_pairs(
                surface_mins,
                surface_maxs,
                margin=max(1e-4, expansion_m),
            )
            broad_pair_set = set(broad_pair_indices)
            candidate_pair_indices: list[tuple[int, int]] = []
            candidate_pair_lookup: dict[tuple[int, int], tuple] = {}
            for first_id, second_id in candidate_pairs:
                first = surface_index_by_id.get(first_id)
                second = surface_index_by_id.get(second_id)
                if first is None or second is None:
                    continue
                pair = (min(int(first), int(second)), max(int(first), int(second)))
                if pair not in broad_pair_set:
                    continue
                candidate_pair_indices.append(pair)
                candidate_pair_lookup[pair] = (first_id, second_id)

            polygon_points = [
                _surface_polygon_points(surface)
                for surface in surfaces
            ]
            plane_normals = []
            plane_offsets = []
            for surface in surfaces:
                normal, offset = _surface_plane(surface)
                plane_normals.append(normal)
                plane_offsets.append(offset)
            remaining_indices = batch_plane_polygon_distance_filter(
                polygon_points,
                np.vstack(plane_normals),
                np.asarray(plane_offsets, dtype=np.float64),
                candidate_pairs=candidate_pair_indices,
                margin=max(1e-4, expansion_m),
            )
            candidate_pairs = tuple(
                candidate_pair_lookup[pair]
                for pair in remaining_indices
                if pair in candidate_pair_lookup
            )
        for first_id, second_id in candidate_pairs:
            if context is not None and context.cancellation.is_cancelled:
                return OperationResult.stop(
                    OperationStatus.CANCELLED,
                    diagnostics=(
                        Diagnostic(
                            code="CANCELLED",
                            severity=Severity.WARNING,
                            stage="intersections.surface_pairs",
                            message="Surface intersection cancelled",
                        ),
                    ),
                )
            first = surface_by_id.get(first_id)
            second = surface_by_id.get(second_id)
            if first is None or second is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="REVISION_MISMATCH",
                            severity=Severity.ERROR,
                            stage="intersections.surface_pairs",
                            message="Spatial index returned an unknown surface ID",
                        ),
                    ),
                )
            result = self.backend.intersect_surface_pair(
                first,
                second,
                model_revision=revision,
            )
            if not result.is_success:
                return result
            value = result.value
            if value is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="intersections.surface_pairs",
                            message="Surface intersection returned success without a result",
                        ),
                    ),
                )
            traces.extend(value.traces)
            point_contacts.extend(value.point_contacts)
            coplanar_overlaps.extend(value.coplanar_overlaps)

        for overlap in coplanar_overlaps:
            region = overlap.region
            if not isinstance(region, PolygonRegion):
                continue
            loop_uv = region.outer_loop_uv
            global_loop = (
                loop_uv @ region.frame.basis_xyz[:, :2].T
                + region.frame.origin_xyz
            )
            for index, start in enumerate(global_loop):
                end = global_loop[(index + 1) % len(global_loop)]
                key = tuple(sorted((
                    tuple(float(value) for value in start),
                    tuple(float(value) for value in end),
                )))
                if any(
                    tuple(sorted((
                        tuple(float(value) for value in existing.start_xyz),
                        tuple(float(value) for value in existing.end_xyz),
                    ))) == key
                    for existing in traces
                ):
                    continue
                traces.append(
                    IntersectionTrace(
                        trace_id=TraceId(-1),
                        start_xyz=start.copy(),
                        end_xyz=end.copy(),
                        surface_ids=tuple(overlap.surface_ids),
                    )
                )

        global_traces = tuple(
            IntersectionTrace(
                trace_id=TraceId(index),
                start_xyz=trace.start_xyz,
                end_xyz=trace.end_xyz,
                surface_ids=trace.surface_ids,
                geometry_ref=trace.geometry_ref,
            )
            for index, trace in enumerate(traces)
        )

        return OperationResult.ok(
            SurfaceIntersectionSet(
                traces=global_traces,
                point_contacts=tuple(point_contacts),
                coplanar_overlaps=tuple(coplanar_overlaps),
                model_revision=revision,
            )
        )
