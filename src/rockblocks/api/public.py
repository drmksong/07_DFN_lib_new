"""Public API definitions."""

from pathlib import Path
from uuid import uuid4

from rockblocks.application.config import (
    RunConfig,
    validate_capabilities,
    validate_config,
)
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.blocks import CandidateBlockSystem, ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import ExcavationCandidateResult, ExcavationRequest
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.verification import VerificationReport
from rockblocks.domain.working import WorkingModel
from rockblocks.excavation.service import ExcavationService
from rockblocks.fracture_embedding.service import FractureEmbeddingService
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.observability.reporting import (
    write_run_manifest,
    write_verification_summary,
)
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


def _diagnostic_payload(diagnostics: tuple[Diagnostic, ...]) -> list[dict]:
    return [
        {
            "code": diagnostic.code,
            "severity": diagnostic.severity.value,
            "stage": diagnostic.stage,
            "message": diagnostic.message,
        }
        for diagnostic in diagnostics
    ]


def _prepare_backend(
    config: RunConfig,
) -> OperationResult[GeometryBackend]:
    """Stage A (config) + backend creation + Stage B (capabilities)."""
    config_diagnostics = validate_config(config)
    if config_diagnostics:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=config_diagnostics,
        )
    backend_result = create_geometry_backend(config)
    if not backend_result.is_success or backend_result.value is None:
        return OperationResult.stop(
            (
                backend_result.status
                if not backend_result.is_success
                else OperationStatus.FAILED
            ),
            diagnostics=backend_result.diagnostics
            or (
                Diagnostic(
                    code="INTERNAL_EXECUTION_ERROR",
                    severity=Severity.ERROR,
                    stage="api.backend",
                    message="Backend creation returned no backend",
                ),
            ),
        )
    backend = backend_result.value
    capability_diagnostics = validate_capabilities(
        config.requested_capabilities,
        backend.capabilities,
        stage="api.capabilities",
    )
    if config.repair_policy.enabled:
        capability_diagnostics = capability_diagnostics + (
            Diagnostic(
                code="UNSUPPORTED_GEOMETRY",
                severity=Severity.WARNING,
                stage="api.capabilities",
                message="Automated repair is not implemented in P0",
            ),
        )
    if capability_diagnostics:
        return OperationResult.stop(
            OperationStatus.UNSUPPORTED,
            diagnostics=capability_diagnostics,
        )
    return OperationResult.ok(backend)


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
            status=(
                backend_result.status
                if not backend_result.is_success
                else OperationStatus.FAILED
            ),
            working_model=None,
            candidate_system=None,
            validated_system=None,
            diagnostics=backend_result.diagnostics,
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )
        write_run_manifest(result, context, executed_stages=("backend",))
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
    prepared = _prepare_backend(config)
    if not prepared.is_success or prepared.value is None:
        return OperationResult.stop(prepared.status, diagnostics=prepared.diagnostics)
    backend = prepared.value
    interfaces = InterfaceBuilder().build(
        candidate,
        working,
        context,
    )
    if not interfaces.is_success:
        return OperationResult.stop(
            interfaces.status,
            diagnostics=interfaces.diagnostics,
        )
    if interfaces.value is None:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INTERNAL_EXECUTION_ERROR",
                    severity=Severity.ERROR,
                    stage="api.verify",
                    message="Interface construction returned success without a value",
                ),
            ),
        )
    report = VerificationService(backend).verify(
        candidate,
        interfaces.value,
        working,
        config.verification_profile,
        context,
    )
    report_ref = write_verification_summary(report, context)
    return OperationResult.ok(report, artifact_refs=(report_ref,))


def embed_fractures(
    source: SourceModel,
    working: WorkingModel,
    validated: ValidatedBlockSystem,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[FractureEmbeddingResult]:
    context = _context(config, output_directory)
    prepared = _prepare_backend(config)
    if not prepared.is_success or prepared.value is None:
        result: OperationResult[FractureEmbeddingResult] = OperationResult.stop(
            prepared.status,
            diagnostics=prepared.diagnostics,
        )
    else:
        result = FractureEmbeddingService(
            prepared.value,
            BoundingBoxIndex(),
        ).embed(source, working, validated, context)
    manifest_ref = context.artifact_store.write_json(
        "embedding_manifest.json",
        {
            "run_id": context.run_id,
            "operation": "embed_fractures",
            "status": result.status,
            "model_revision": (
                validated.candidate_system.model_revision
                if validated is not None
                else None
            ),
            "diagnostics": _diagnostic_payload(result.diagnostics),
            "limitations": [
                "Direct EllipseRegion embedding is unsupported; polygonize it first",
                "Partially covered coplanar interfaces return UNCERTAIN",
            ],
        },
    )
    if result.is_success:
        return OperationResult.ok(
            result.value,
            diagnostics=result.diagnostics,
            artifact_refs=tuple(result.artifact_refs) + (manifest_ref,),
        )
    return OperationResult.stop(
        result.status,
        diagnostics=result.diagnostics,
        artifact_refs=tuple(result.artifact_refs) + (manifest_ref,),
    )


def excavate(
    validated: ValidatedBlockSystem,
    request: ExcavationRequest,
    config: RunConfig,
    *,
    output_directory: Path,
) -> OperationResult[ExcavationCandidateResult]:
    context = _context(config, output_directory)
    prepared = _prepare_backend(config)
    if not prepared.is_success or prepared.value is None:
        result: OperationResult[ExcavationCandidateResult] = OperationResult.stop(
            prepared.status,
            diagnostics=prepared.diagnostics,
        )
    else:
        result = ExcavationService(prepared.value).carve(validated, request, context)
    manifest_ref = context.artifact_store.write_json(
        "excavation_manifest.json",
        {
            "run_id": context.run_id,
            "operation": "excavate",
            "status": result.status,
            "stage_id": request.stage_id if request is not None else None,
            "model_revision": (
                validated.candidate_system.model_revision
                if validated is not None
                else None
            ),
            "diagnostics": _diagnostic_payload(result.diagnostics),
            "limitations": [
                "P4-02 candidate carving is implemented; P4-03 reconstruction and independent validation remain pending",
            ],
        },
    )
    if result.is_success:
        return OperationResult.ok(
            result.value,
            diagnostics=result.diagnostics,
            artifact_refs=tuple(result.artifact_refs) + (manifest_ref,),
        )
    return OperationResult.stop(
        result.status,
        diagnostics=result.diagnostics,
        artifact_refs=tuple(result.artifact_refs) + (manifest_ref,),
    )
