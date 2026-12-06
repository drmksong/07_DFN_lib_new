"""Finite-surface pair intersection service."""

from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.intersections import SurfaceIntersectionSet
from rockblocks.domain.intersections import IntersectionTrace
from rockblocks.domain.ids import TraceId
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
    ) -> OperationResult[SurfaceIntersectionSet]:
        revision = model_revision or working.model_revision
        traces = []
        point_contacts = []
        coplanar_overlaps = []

        surfaces = tuple(working.surfaces)
        for i, first in enumerate(surfaces):
            for second in surfaces[i + 1 :]:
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
