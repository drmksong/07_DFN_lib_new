"""Normalization service."""

from dataclasses import dataclass

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import BoundaryRole, OperationStatus, Severity
from rockblocks.domain.geometry import EllipseRegion
from rockblocks.domain.ids import SurfaceId
from rockblocks.domain.intersections import IntersectionEvent
from rockblocks.domain.provenance import ChangeRecord, SourceReference
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.normalization.policy import NormalizationPolicy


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
        del context
        if policy.allow_coordinate_changes:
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
        if policy.allow_vertex_snapping or policy.allow_coplanar_consolidation:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="normalization.prepare",
                        message="Vertex snapping and coplanar consolidation are outside P0",
                    ),
                ),
            )

        unit_scale = {"m": 1.0, "mm": 1e-3, "cm": 1e-2}[source.length_unit]
        surfaces: list[CuttingSurface] = []
        change_records: list[ChangeRecord] = []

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

            frame = joint.region.frame
            origin = readonly_float_array(frame.origin_xyz, expected_shape=(3,)) * unit_scale
            basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
            outer_loop = readonly_float_array(
                joint.region.outer_loop_uv,
                expected_shape=(None, 2),
            ) * unit_scale

            if outer_loop.shape[0] < 3:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INPUT_DEGENERATE_FACE",
                            severity=Severity.ERROR,
                            stage="normalization.prepare",
                            message="Polygon joint has fewer than three vertices",
                            source_ids=(joint.source_id,),
                        ),
                    ),
                )

            from rockblocks.domain.geometry import LocalFrame, PolygonRegion

            region = PolygonRegion(
                frame=LocalFrame(origin_xyz=origin, basis_xyz=basis),
                outer_loop_uv=outer_loop,
                hole_loops_uv=(),
            )
            surfaces.append(
                CuttingSurface(
                    surface_id=SurfaceId(joint_index),
                    region=region,
                    source=SourceReference(source_ids=(joint.source_id,)),
                    boundary_roles=frozenset(),
                )
            )

        boundary_offset = len(source.joints)
        for boundary_index, boundary in enumerate(source.solid.boundary_faces):
            frame = boundary.region.frame
            origin = readonly_float_array(frame.origin_xyz, expected_shape=(3,)) * unit_scale
            basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
            outer_loop = readonly_float_array(
                boundary.region.outer_loop_uv,
                expected_shape=(None, 2),
            ) * unit_scale

            from rockblocks.domain.geometry import LocalFrame, PolygonRegion

            region = PolygonRegion(
                frame=LocalFrame(origin_xyz=origin, basis_xyz=basis),
                outer_loop_uv=outer_loop,
                hole_loops_uv=(),
            )
            surfaces.append(
                CuttingSurface(
                    surface_id=SurfaceId(boundary_offset + boundary_index),
                    region=region,
                    source=SourceReference(source_ids=(boundary.source_id,)),
                    boundary_roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
                )
            )

        if unit_scale != 1.0:
            change_records.append(
                ChangeRecord(
                    change_id="unit-conversion",
                    policy_id=policy.policy_id,
                    operation_code="UNIT_CONVERSION",
                    source_ids=tuple(
                        joint.source_id
                        for joint in source.joints
                    ),
                    affected_object_refs=(),
                    before_artifact_ref=None,
                    after_artifact_ref=None,
                    max_displacement_m=0.0,
                    description=f"Converted source unit {source.length_unit} to m",
                )
            )

        return OperationResult.ok(
            WorkingModel(
                model_revision="working-v1",
                surfaces=tuple(surfaces),
                source_model_ref="source",
                change_records=tuple(change_records),
            )
        )

    def propose_vertex_merge(
        self,
        events: tuple[IntersectionEvent, ...] | list[IntersectionEvent],
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[tuple[VertexMergeProposal, ...]]:
        del events, working, context
        return OperationResult.ok(())

    def apply_vertex_merge(
        self,
        proposal: VertexMergeProposal,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        del proposal, context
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
