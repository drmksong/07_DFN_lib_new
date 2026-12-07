"""Excavation service."""

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import ExcavationCandidateResult, ExcavationRequest
from rockblocks.domain.results import OperationResult
from rockblocks.geometry.backend.protocol import GeometryBackend


class ExcavationService:
    """P0 excavation service contract."""

    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def carve(
        self,
        validated: ValidatedBlockSystem,
        request: ExcavationRequest,
        context: RunContext,
    ) -> OperationResult[ExcavationCandidateResult]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="excavation.service",
                        message="Excavation carving cancelled",
                    ),
                ),
            )
        if validated is None or request is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_CONFIGURATION",
                        severity=Severity.ERROR,
                        stage="excavation.service",
                        message="validated and request inputs must not be None",
                    ),
                ),
            )
        return OperationResult.stop(
            OperationStatus.UNSUPPORTED,
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="excavation.service",
                    message="Excavation carving is not implemented in P0",
                ),
            ),
        )
