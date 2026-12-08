"""Finite-surface pair intersection service."""

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.geometry import PolygonRegion
from rockblocks.domain.ids import TraceId
from rockblocks.domain.intersections import IntersectionTrace, SurfaceIntersectionSet
from rockblocks.domain.results import OperationResult
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.spatial_index import SpatialIndex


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
