"""Public API definitions."""

from pathlib import Path
from uuid import uuid4

from rockblocks.application.config import RunConfig
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.blocks import CandidateBlockSystem, ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import ExcavationCandidateResult, ExcavationRequest
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.verification import VerificationReport
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.observability.reporting import write_verification_summary
from rockblocks.topology.interfaces import InterfaceBuilder
from rockblocks.verification.service import VerificationService


def _artifact_store(output_directory: Path) -> FileArtifactStore:
    if output_directory.exists():
        raise FileExistsError(
            f"Output directory must not already exist: {output_directory}"
        )
    return FileArtifactStore(output_directory)


def _context(
    config: RunConfig,
    output_directory: Path,
) -> RunContext:
    return RunContext(
        run_id=uuid4().hex,
        config=config,
        artifact_store=_artifact_store(output_directory),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )


def reconstruct(
    source: SourceModel,
    config: RunConfig,
    *,
    output_directory: Path,
) -> ReconstructionRunResult:
    context = _context(config, output_directory)
    backend_result = create_geometry_backend(config)
    if not backend_result.is_success or backend_result.value is None:
        result = ReconstructionRunResult(
            status=backend_result.status,
            working_model=None,
            candidate_system=None,
            validated_system=None,
            diagnostics=backend_result.diagnostics,
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )
        context.artifact_store.write_json(
            "manifest.json",
            {
                "run_id": context.run_id,
                "final_status": result.status,
                "diagnostics": [
                    {
                        "code": diagnostic.code,
                        "severity": diagnostic.severity.value,
                        "message": diagnostic.message,
                    }
                    for diagnostic in result.diagnostics
                ],
            },
        )
        return result
    pipeline = ReconstructionPipeline(
        backend_result.value,
        BoundingBoxIndex(),
    )
    return pipeline.run(source, context)


def verify(
    candidate: CandidateBlockSystem,
    working: WorkingModel,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[VerificationReport]:
    context = _context(config, output_directory)
    backend_result = create_geometry_backend(config)
    if not backend_result.is_success or backend_result.value is None:
        return backend_result
    interfaces = InterfaceBuilder().build(
        candidate,
        working,
        context,
    )
    if not interfaces.is_success or interfaces.value is None:
        return interfaces
    report = VerificationService(backend_result.value).verify(
        candidate,
        interfaces.value,
        working,
        config.verification_profile,
        context,
    )
    write_verification_summary(report, context)
    return OperationResult.ok(report)


def embed_fractures(
    source: SourceModel,
    working: WorkingModel,
    validated: ValidatedBlockSystem,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[FractureEmbeddingResult]:
    del source, working, validated, config
    if output_directory.exists():
        raise FileExistsError(
            f"Output directory must not already exist: {output_directory}"
        )
    return OperationResult.stop(
        OperationStatus.UNSUPPORTED,
        diagnostics=(
            Diagnostic(
                code="UNSUPPORTED_GEOMETRY",
                severity=Severity.WARNING,
                stage="api.embed_fractures",
                message="Fracture embedding is outside P0",
            ),
        ),
    )


def excavate(
    validated: ValidatedBlockSystem,
    request: ExcavationRequest,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[ExcavationCandidateResult]:
    del validated, request, config
    if output_directory.exists():
        raise FileExistsError(
            f"Output directory must not already exist: {output_directory}"
        )
    return OperationResult.stop(
        OperationStatus.UNSUPPORTED,
        diagnostics=(
            Diagnostic(
                code="UNSUPPORTED_GEOMETRY",
                severity=Severity.WARNING,
                stage="api.excavate",
                message="Excavation is outside P0",
            ),
        ),
    )
