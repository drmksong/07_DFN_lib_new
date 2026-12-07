"""Post-reconstruction fracture embedding service."""

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.spatial_index import SpatialIndex


class FractureEmbeddingService:
    """P0 fracture embedding service contract."""

    def __init__(
        self,
        backend: GeometryBackend,
        spatial_index: SpatialIndex,
    ) -> None:
        self.backend = backend
        self.spatial_index = spatial_index

    def embed(
        self,
        source: SourceModel,
        working: WorkingModel,
        validated: ValidatedBlockSystem,
        context: RunContext,
    ) -> OperationResult[FractureEmbeddingResult]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="fracture_embedding.service",
                        message="Fracture embedding cancelled",
                    ),
                ),
            )
        if source is None or working is None or validated is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_CONFIGURATION",
                        severity=Severity.ERROR,
                        stage="fracture_embedding.service",
                        message="source, working, and validated inputs must not be None",
                    ),
                ),
            )
        if working.model_revision != validated.candidate_system.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="fracture_embedding.service",
                        message="Working model and validated system revisions differ",
                    ),
                ),
            )
        return OperationResult.stop(
            OperationStatus.UNSUPPORTED,
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="fracture_embedding.service",
                    message="Fracture embedding block clipping is not implemented in P0",
                ),
            ),
        )
