"""Application result types."""

from dataclasses import dataclass

from rockblocks.domain.blocks import CandidateBlockSystem, ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.working import WorkingModel


@dataclass(frozen=True, slots=True)
class ReconstructionRunResult:
    status: OperationStatus
    working_model: WorkingModel | None
    candidate_system: CandidateBlockSystem | None
    validated_system: ValidatedBlockSystem | None
    diagnostics: tuple[Diagnostic, ...]
    verification_report_ref: str | None
    run_manifest_ref: str

    def __post_init__(self) -> None:
        if self.status == OperationStatus.SUCCESS:
            if self.validated_system is None:
                raise ValueError(
                    "SUCCESS reconstruction result must include a validated system"
                )
            if not self.verification_report_ref:
                raise ValueError(
                    "SUCCESS reconstruction result must include a verification_report_ref"
                )
        elif self.validated_system is not None:
            raise ValueError(
                "Non-SUCCESS reconstruction result cannot include a validated system"
            )
