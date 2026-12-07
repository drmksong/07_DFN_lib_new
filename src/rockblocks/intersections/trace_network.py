"""Intersection trace network builder."""

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.intersections import (
    IntersectionEvent,
    SurfaceIntersectionSet,
    TraceNetwork,
)
from rockblocks.domain.results import OperationResult
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend


class TraceNetworkBuilder:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def build(
        self,
        working: WorkingModel,
        intersections: SurfaceIntersectionSet,
        *,
        model_revision: str | None = None,
        context: RunContext | None = None,
    ) -> OperationResult[TraceNetwork]:
        revision = model_revision or working.model_revision
        if intersections.model_revision != revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="intersections.trace_network",
                        message="Intersection set revision does not match the working model",
                    ),
                ),
            )

        seen_trace_ids: set[int] = set()
        for trace in intersections.traces:
            trace_int = int(trace.trace_id)
            if trace_int in seen_trace_ids:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="intersections.trace_network",
                            message=f"Duplicate trace_id detected: {trace_int}",
                        ),
                    ),
                )
            seen_trace_ids.add(trace_int)

        events: list[IntersectionEvent] = []
        for point_contact in intersections.point_contacts:
            events.append(
                IntersectionEvent(
                    xyz=point_contact.xyz,
                    incident_surface_ids=tuple(dict.fromkeys(point_contact.surface_ids)),
                    incident_trace_ids=(),
                    geometry_ref=point_contact.geometry_ref,
                )
            )

        for trace in intersections.traces:
            unique_surfaces = tuple(dict.fromkeys(trace.surface_ids))
            events.append(
                IntersectionEvent(
                    xyz=trace.start_xyz,
                    incident_surface_ids=unique_surfaces,
                    incident_trace_ids=(trace.trace_id,),
                    geometry_ref=trace.geometry_ref,
                )
            )
            events.append(
                IntersectionEvent(
                    xyz=trace.end_xyz,
                    incident_surface_ids=unique_surfaces,
                    incident_trace_ids=(trace.trace_id,),
                    geometry_ref=trace.geometry_ref,
                )
            )

        surface_by_id = {
            surface.surface_id: surface
            for surface in working.surfaces
        }
        traces_by_surface: dict[int, list] = {}
        for trace in intersections.traces:
            for surface_id in trace.surface_ids:
                traces_by_surface.setdefault(surface_id, []).append(trace)

        processed_pairs: set[tuple[int, int]] = set()
        for surface_id, traces in sorted(traces_by_surface.items()):
            support = surface_by_id.get(surface_id)
            if support is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="REVISION_MISMATCH",
                            severity=Severity.ERROR,
                            stage="intersections.trace_network",
                            message=f"Trace references unknown surface {surface_id}",
                        ),
                    ),
                )
            for first_index, first in enumerate(traces):
                for second in traces[first_index + 1 :]:
                    if context is not None and context.cancellation.is_cancelled:
                        return OperationResult.stop(
                            OperationStatus.CANCELLED,
                            diagnostics=(
                                Diagnostic(
                                    code="CANCELLED",
                                    severity=Severity.WARNING,
                                    stage="intersections.trace_network",
                                    message="Trace network construction cancelled",
                                ),
                            ),
                        )
                    pair = tuple(sorted((int(first.trace_id), int(second.trace_id))))
                    if pair in processed_pairs:
                        continue
                    processed_pairs.add(pair)
                    result = self.backend.intersect_traces(
                        first,
                        second,
                        support,
                    )
                    if not result.is_success:
                        return result
                    if result.value is None:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="intersections.trace_network",
                                    message="Trace intersection returned success without a result",
                                ),
                            ),
                        )
                    events.extend(result.value)

        return OperationResult.ok(
            TraceNetwork(
                traces=intersections.traces,
                events=tuple(events),
                model_revision=revision,
            )
        )
