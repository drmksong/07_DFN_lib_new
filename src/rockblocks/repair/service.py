"""Repair service."""

from dataclasses import dataclass
import math
from typing import Sequence

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import SourceId
from rockblocks.domain.provenance import ChangeRecord
from rockblocks.domain.results import OperationResult
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.normalization.service import NormalizationService
from rockblocks.repair.policy import RepairPolicy


P1_ALLOWED_REPAIR_CODES = frozenset(
    {"RECOMPUTE_SHARED_VERTEX", "ALIGN_COPLANAR_BOUNDARY"}
)

_DESTRUCTIVE_KEYWORDS = (
    "CLOSE_ROCK_BRIDGE",
    "COLLAPSE_THIN_BLOCK",
    "MERGE_DISTINCT_JOINTS",
    "DESTRUCTIVE",
)


def _is_p1_repair_context(context: RunContext) -> bool:
    cfg = context.config
    return (
        cfg.normalization_policy.allow_origin_shift
        or cfg.requested_capabilities.coplanar_overlaps
        or cfg.requested_capabilities.multi_surface_vertices
        or cfg.requested_capabilities.multi_surface_edges
    )


def _next_revision(current_revision: str) -> str:
    if "-r" in current_revision:
        prefix, _, suffix = current_revision.rpartition("-r")
        if suffix.isdigit():
            return f"{prefix}-r{int(suffix) + 1}"
    return f"{current_revision}-r1"


@dataclass(frozen=True, slots=True)
class RepairProposal:
    proposal_id: str
    operation_code: str
    affected_object_refs: tuple[str, ...]
    source_ids: tuple[SourceId, ...]
    change_artifact_ref: str
    affected_stage_names: tuple[str, ...]
    maximum_displacement_m: float
    rationale: str

    def __post_init__(self) -> None:
        if (
            not math.isfinite(self.maximum_displacement_m)
            or self.maximum_displacement_m < 0.0
        ):
            raise ValueError(
                "maximum_displacement_m must be finite and non-negative"
            )


class RepairService:
    """P0/P1 bounded repair service."""

    def __init__(
        self,
        backend: GeometryBackend,
        normalization: NormalizationService,
    ) -> None:
        self.backend = backend
        self.normalization = normalization

    def propose(
        self,
        working: WorkingModel,
        diagnostics: Sequence[Diagnostic],
        policy: RepairPolicy,
        context: RunContext,
    ) -> OperationResult[tuple[RepairProposal, ...]]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="repair.service",
                        message="Repair proposal cancelled",
                    ),
                ),
            )
        if not policy.enabled:
            return OperationResult.ok(())
        if not _is_p1_repair_context(context):
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="repair.service",
                        message="Automated repair is not implemented in P0",
                    ),
                ),
            )

        proposals: list[RepairProposal] = []
        for index, diagnostic in enumerate(diagnostics):
            actions = set(diagnostic.suggested_actions)
            if (
                diagnostic.code
                in {
                    "VERTEX_MERGE_CONFLICT",
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    "INVALID_EDGE_INCIDENCE",
                }
                and "RECOMPUTE_SHARED_VERTEX" in actions
                and "RECOMPUTE_SHARED_VERTEX" in policy.allowed_operation_codes
                and diagnostic.source_ids
            ):
                artifact_ref = context.artifact_store.write_json(
                    f"repairs/proposal_{index + 1}.json",
                    {
                        "operation_code": "RECOMPUTE_SHARED_VERTEX",
                        "model_revision": working.model_revision,
                        "diagnostic_code": diagnostic.code,
                        "object_refs": list(diagnostic.object_refs),
                        "source_ids": [str(s) for s in diagnostic.source_ids],
                        "message": diagnostic.message,
                    },
                )
                proposals.append(
                    RepairProposal(
                        proposal_id=f"recompute-vertex-{index + 1}",
                        operation_code="RECOMPUTE_SHARED_VERTEX",
                        affected_object_refs=diagnostic.object_refs,
                        source_ids=diagnostic.source_ids,
                        change_artifact_ref=artifact_ref,
                        affected_stage_names=(
                            "surface_intersections",
                            "trace_network",
                            "vertices",
                            "edges",
                        ),
                        maximum_displacement_m=min(
                            policy.maximum_displacement_m,
                            context.config.tolerances.snap_limit_m,
                        ),
                        rationale=(
                            "Recompute shared intersection vertex from supporting "
                            "planes for identical geometric event"
                        ),
                    )
                )
            elif (
                "ALIGN_COPLANAR_BOUNDARY" in actions
                and "ALIGN_COPLANAR_BOUNDARY" in policy.allowed_operation_codes
                and diagnostic.source_ids
            ):
                artifact_ref = context.artifact_store.write_json(
                    f"repairs/proposal_{index + 1}.json",
                    {
                        "operation_code": "ALIGN_COPLANAR_BOUNDARY",
                        "model_revision": working.model_revision,
                        "diagnostic_code": diagnostic.code,
                        "object_refs": list(diagnostic.object_refs),
                        "source_ids": [str(s) for s in diagnostic.source_ids],
                        "message": diagnostic.message,
                    },
                )
                proposals.append(
                    RepairProposal(
                        proposal_id=f"align-coplanar-{index + 1}",
                        operation_code="ALIGN_COPLANAR_BOUNDARY",
                        affected_object_refs=diagnostic.object_refs,
                        source_ids=diagnostic.source_ids,
                        change_artifact_ref=artifact_ref,
                        affected_stage_names=(
                            "surface_intersections",
                            "trace_network",
                            "vertices",
                            "edges",
                        ),
                        maximum_displacement_m=min(
                            policy.maximum_displacement_m,
                            context.config.tolerances.snap_limit_m,
                        ),
                        rationale=(
                            "Align coplanar boundary segments within policy displacement bound"
                        ),
                    )
                )

        return OperationResult.ok(tuple(proposals))

    def apply(
        self,
        proposal: RepairProposal,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="repair.service",
                        message="Repair application cancelled",
                    ),
                ),
            )
        policy = context.config.repair_policy
        if not policy.enabled:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message="Repair policy is disabled",
                    ),
                ),
            )
        if proposal.operation_code not in P1_ALLOWED_REPAIR_CODES:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message=(
                            f"Repair operation '{proposal.operation_code}' is not "
                            "a supported P1 repair operation"
                        ),
                        source_ids=proposal.source_ids,
                        object_refs=proposal.affected_object_refs,
                    ),
                ),
            )
        if proposal.operation_code not in policy.allowed_operation_codes:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message=(
                            f"Repair operation '{proposal.operation_code}' is outside "
                            "allowed_operation_codes"
                        ),
                        source_ids=proposal.source_ids,
                        object_refs=proposal.affected_object_refs,
                    ),
                ),
            )
        if not _is_p1_repair_context(context):
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="repair.service",
                        message="Repair application is not implemented in P0",
                    ),
                ),
            )
        if proposal.maximum_displacement_m > policy.maximum_displacement_m:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message="Repair proposal exceeds maximum_displacement_m",
                        source_ids=proposal.source_ids,
                        object_refs=proposal.affected_object_refs,
                    ),
                ),
            )
        if proposal.maximum_displacement_m > context.config.tolerances.snap_limit_m:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message="Repair proposal exceeds tolerances.snap_limit_m",
                        source_ids=proposal.source_ids,
                        object_refs=proposal.affected_object_refs,
                    ),
                ),
            )
        if not proposal.change_artifact_ref.strip():
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message="Repair proposal requires a non-empty change_artifact_ref",
                    ),
                ),
            )
        if not proposal.source_ids:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message="Repair proposal requires source_ids provenance",
                    ),
                ),
            )

        # Reject destructive proposals (SV-G05): closing a rock bridge or
        # collapsing a thin actual block is forbidden under automatic repair.
        upper_markers = f"{proposal.proposal_id} {proposal.rationale}".upper()
        if any(keyword in upper_markers for keyword in _DESTRUCTIVE_KEYWORDS):
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REPAIR_POLICY_VIOLATION",
                        severity=Severity.ERROR,
                        stage="repair.service",
                        message=(
                            "Destructive repair proposal (closing a rock bridge or "
                            "collapsing a thin block) is rejected"
                        ),
                        source_ids=proposal.source_ids,
                        object_refs=proposal.affected_object_refs,
                    ),
                ),
            )

        known_surface_refs = {
            f"surface:{int(surface.surface_id)}" for surface in working.surfaces
        }
        for ref in proposal.affected_object_refs:
            if ref.startswith("surface:") and ref not in known_surface_refs:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="REVISION_MISMATCH",
                            severity=Severity.ERROR,
                            stage="repair.service",
                            message=f"Repair proposal references unknown {ref}",
                        ),
                    ),
                )

        new_revision = _next_revision(working.model_revision)
        record = ChangeRecord(
            change_id=proposal.proposal_id,
            policy_id=policy.policy_id,
            operation_code=proposal.operation_code,
            source_ids=proposal.source_ids,
            affected_object_refs=proposal.affected_object_refs,
            before_artifact_ref=None,
            after_artifact_ref=proposal.change_artifact_ref,
            max_displacement_m=proposal.maximum_displacement_m,
            description=proposal.rationale,
        )
        repaired_working = WorkingModel(
            model_revision=new_revision,
            surfaces=working.surfaces,
            source_model_ref=working.source_model_ref,
            change_records=working.change_records + (record,),
            origin_shift_xyz=working.origin_shift_xyz,
        )
        return OperationResult.ok(
            repaired_working,
            diagnostics=(
                Diagnostic(
                    code="REPAIR_APPLIED",
                    severity=Severity.INFO,
                    stage="repair.service",
                    message=(
                        f"Applied {proposal.operation_code} ({proposal.proposal_id}); "
                        f"revision updated to {new_revision}"
                    ),
                    source_ids=proposal.source_ids,
                    object_refs=proposal.affected_object_refs,
                    evidence_refs=(proposal.change_artifact_ref,),
                ),
            ),
            artifact_refs=(proposal.change_artifact_ref,),
        )
