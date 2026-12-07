"""Repair service."""

from dataclasses import dataclass
import math
from typing import Sequence

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import SourceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.normalization.service import NormalizationService
from rockblocks.repair.policy import RepairPolicy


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
    """P0 repair service contract."""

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
        del working, diagnostics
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

    def apply(
        self,
        proposal: RepairProposal,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[WorkingModel]:
        del working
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
