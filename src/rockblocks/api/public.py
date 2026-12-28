"""Public API definitions."""

from pathlib import Path
from collections.abc import Sequence
from time import perf_counter
from uuid import uuid4
import json

import numpy as np

from rockblocks.application.config import (
    RunConfig,
    validate_capabilities,
    validate_config,
)
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.adapters.output.result_io import (
    BundleResultReader,
    BundleResultWriter,
    ExportManifest,
)
from rockblocks.domain.blocks import CandidateBlockSystem, ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.enums import BoundaryRole
from rockblocks.domain.excavation import (
    BlockLineageEntry,
    ExcavationCandidateResult,
    ExcavationRequest,
    ExcavationSequenceResult,
    ExcavationValidationResult,
)
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId, SurfaceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.source import SourceModel
from rockblocks.domain.verification import CheckResult, CheckStatus, VerificationReport
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.excavation.service import (
    ExcavationService,
    align_excavation_solid_to_working,
)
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
from rockblocks.reconstruction.excavation import reconstruct_excavation_candidate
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


def _reconstruct_merged_finite(
    source: SourceModel,
    config: RunConfig,
    *,
    output_directory: Path,
    verify_result: bool = True,
) -> ReconstructionRunResult:
    from rockblocks.normalization.service import NormalizationService
    from rockblocks.verification.reference_oracle import (
        build_merged_finite_candidate_system,
    )

    context = _context(config, output_directory)
    backend_res = _prepare_backend(config)
    if not backend_res.is_success or backend_res.value is None:
        return ReconstructionRunResult(
            status=backend_res.status,
            working_model=None,
            candidate_system=None,
            validated_system=None,
            diagnostics=backend_res.diagnostics,
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )
    backend = backend_res.value
    wm_res = NormalizationService(backend).prepare(
        source,
        config.normalization_policy,
        context,
    )
    if not wm_res.is_success or wm_res.value is None:
        return ReconstructionRunResult(
            status=wm_res.status,
            working_model=None,
            candidate_system=None,
            validated_system=None,
            diagnostics=wm_res.diagnostics,
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )

    working = wm_res.value
    candidate = build_merged_finite_candidate_system(
        working,
        tolerance=config.tolerances.position_residual_m,
        volume_tolerance=config.tolerances.degenerate_volume_m3,
    )
    interfaces = InterfaceBuilder().build(candidate, working, context)
    if not interfaces.is_success or interfaces.value is None:
        return ReconstructionRunResult(
            status=interfaces.status,
            working_model=working,
            candidate_system=candidate,
            validated_system=None,
            diagnostics=interfaces.diagnostics,
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )

    if verify_result:
        report = VerificationService(backend).verify(
            candidate,
            interfaces.value,
            working,
            config.verification_profile,
            context,
            source_model=source,
        )
        if not all(
            check.status == CheckStatus.PASS
            for check in report.checks
        ):
            failed_diags = tuple(
                diagnostic
                for check in report.checks
                if check.status != CheckStatus.PASS
                for diagnostic in check.diagnostics
            )
            return ReconstructionRunResult(
                status=OperationStatus.FAILED,
                working_model=working,
                candidate_system=candidate,
                validated_system=None,
                diagnostics=failed_diags,
                verification_report_ref=None,
                run_manifest_ref="manifest.json",
            )
        report_ref = write_verification_summary(report, context)
    else:
        report_ref = "verification_report.json"

    validated = ValidatedBlockSystem(
        candidate_system=candidate,
        interfaces=interfaces.value,
        verification_report_ref=report_ref,
        verification_profile_id=config.verification_profile.profile_id,
    )
    return ReconstructionRunResult(
        status=OperationStatus.SUCCESS,
        working_model=working,
        candidate_system=candidate,
        validated_system=validated,
        diagnostics=(),
        verification_report_ref=report_ref,
        run_manifest_ref="manifest.json",
    )


def reconstruct(
    source: SourceModel,
    config: RunConfig,
    *,
    output_directory: Path,
    extraction_mode: str = "brep",
) -> ReconstructionRunResult:
    normalized_extraction_mode = str(extraction_mode).strip().lower().replace("_", "-")
    if normalized_extraction_mode not in {"brep", "infinite-merge"}:
        return ReconstructionRunResult(
            status=OperationStatus.FAILED,
            working_model=None,
            candidate_system=None,
            validated_system=None,
            diagnostics=(
                Diagnostic(
                    code="INVALID_EXTRACTION_MODE",
                    severity=Severity.ERROR,
                    stage="api.reconstruct",
                    message=f"Unsupported extraction mode: {extraction_mode}",
                ),
            ),
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )
    if normalized_extraction_mode == "infinite-merge":
        return _reconstruct_merged_finite(
            source,
            config,
            output_directory=output_directory,
        )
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
                "excavate returns an unvalidated P4-02 candidate; use excavate_and_validate for P4-03 reconstruction and approval",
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


def _derive_working_model(
    validated: ValidatedBlockSystem,
) -> WorkingModel:
    candidate = validated.candidate_system
    source_surfaces: list[CuttingSurface] = []
    edge_by_id = {
        edge.edge_id: edge
        for edge in candidate.arrangement.network.edges
    }
    vertex_by_id = {
        vertex.vertex_id: vertex
        for vertex in candidate.arrangement.network.vertices.vertices
    }
    shells_by_id = {
        shell.shell_id: shell
        for shell in candidate.shells
    }
    used_faces = set()
    for block in candidate.blocks:
        for shell_id in (block.outer_shell_id, *block.cavity_shell_ids):
            shell = shells_by_id.get(shell_id)
            if shell is None:
                continue
            used_faces.update(
                face_use.face_id
                for face_use in shell.face_uses
            )
    for face in candidate.arrangement.faces:
        if face.face_id not in used_faces:
            continue
        region = _candidate_face_region(face, edge_by_id, vertex_by_id)
        if region is None:
            continue
        roles = frozenset()
        interface_role = next(
            (
                interface.boundary_roles
                for interface in validated.interfaces
                if interface.face_id == face.face_id
            ),
            frozenset(),
        )
        roles = frozenset(interface_role)
        if not roles:
            roles = frozenset((BoundaryRole.ORIGINAL_EXTERIOR,))
        for support_surface_id in face.support_surface_ids:
            source_surfaces.append(
                CuttingSurface(
                    surface_id=support_surface_id,
                    region=region,
                    source=face.source,
                    boundary_roles=roles,
                )
            )
    return WorkingModel(
        model_revision=candidate.model_revision,
        surfaces=tuple(source_surfaces),
        source_model_ref=validated.verification_report_ref,
        change_records=(),
        origin_shift_xyz=None,
    )


def _candidate_face_region(
    face,
    edge_by_id,
    vertex_by_id,
):
    points: list[np.ndarray] = []
    loop_edges = tuple(
        edge_by_id.get(edge_id)
        for edge_id in face.outer_loop.edge_ids
    )
    if len(loop_edges) < 3 or any(edge is None for edge in loop_edges):
        return None
    for edge in loop_edges:
        vertex = vertex_by_id.get(edge.start_vertex_id)
        if vertex is None:
            return None
        points.append(np.asarray(vertex.xyz, dtype=np.float64))
    if len(points) < 3:
        return None
    point_array = np.vstack(points)
    normal = np.sum(
        np.cross(
            point_array,
            np.roll(point_array, -1, axis=0),
        ),
        axis=0,
    )
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm <= 1e-18:
        normal_unit = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    else:
        normal_unit = normal / normal_norm

    edges_vec = np.roll(point_array, -1, axis=0) - point_array
    edge_norms = np.linalg.norm(edges_vec, axis=1)
    best_idx = int(np.argmax(edge_norms))
    x_axis = edges_vec[best_idx]
    x_norm = float(edge_norms[best_idx])
    if x_norm <= 1e-18:
        x_axis = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    else:
        x_axis = x_axis / x_norm
    y_axis = np.cross(normal_unit, x_axis)
    y_norm = float(np.linalg.norm(y_axis))
    if y_norm <= 1e-15:
        y_axis = np.cross(
            np.array([0.0, 0.0, 1.0]),
            x_axis,
        )
        y_norm = float(np.linalg.norm(y_axis))
        if y_norm <= 1e-15:
            y_axis = np.cross(
                np.array([0.0, 1.0, 0.0]),
                x_axis,
            )
            y_norm = float(np.linalg.norm(y_axis))
        if y_norm <= 1e-15:
            return None
    y_axis = y_axis / y_norm
    z_axis = np.cross(x_axis, y_axis)
    z_norm = float(np.linalg.norm(z_axis))
    if z_norm <= 1e-15:
        return None
    z_axis = z_axis / z_norm
    basis = np.column_stack((x_axis, y_axis, z_axis))
    origin = point_array[0]
    outer_uv = (point_array - origin) @ basis[:, :2]
    return PolygonRegion(
        frame=LocalFrame(
            origin_xyz=origin,
            basis_xyz=basis,
        ),
        outer_loop_uv=outer_uv,
    )


def _promote_working_model(
    original_working: WorkingModel,
    validated: ValidatedBlockSystem,
    candidate: CandidateBlockSystem,
) -> WorkingModel:
    candidate_shells_by_id = {
        shell.shell_id: shell
        for shell in candidate.shells
    }
    face_use_for_block: dict[object, set[object]] = {}
    for block in candidate.blocks:
        for shell_id in (block.outer_shell_id, *block.cavity_shell_ids):
            shell = candidate_shells_by_id.get(shell_id)
            if shell is None:
                continue
            for face_use in shell.face_uses:
                face_use_for_block.setdefault(face_use.face_id, set()).add(
                    block.block_id
                )

    original_surface_by_source: dict[object, list[CuttingSurface]] = {}
    for surface in original_working.surfaces:
        for source_id in surface.source.source_ids:
            original_surface_by_source.setdefault(source_id, []).append(surface)

    old_interface_by_face = {
        interface.face_id: interface
        for interface in validated.interfaces
    }
    edge_by_id = {
        edge.edge_id: edge
        for edge in candidate.arrangement.network.edges
    }
    vertex_by_id = {
        vertex.vertex_id: vertex
        for vertex in candidate.arrangement.network.vertices.vertices
    }
    promoted_surfaces = list(original_working.surfaces)
    known_surface_ids = {surface.surface_id for surface in promoted_surfaces}
    for face in candidate.arrangement.faces:
        source_ids = set(face.source.source_ids)
        roles: set[BoundaryRole] = set()
        if SourceId("EXCAVATION_FREE_FACE") in source_ids:
            roles = {BoundaryRole.EXCAVATION_FREE_FACE}
        else:
            for source_id in source_ids:
                for surface in original_surface_by_source.get(source_id, ()):
                    roles.update(surface.boundary_roles)

        if not roles:
            block_count = len(face_use_for_block.get(face.face_id, set()))
            if block_count >= 2:
                roles.add(BoundaryRole.JOINT_INTERFACE)
            else:
                roles.add(BoundaryRole.ORIGINAL_EXTERIOR)

        region = _candidate_face_region(face, edge_by_id, vertex_by_id)
        if region is None:
            continue
        for support_surface_id in face.support_surface_ids:
            if support_surface_id in known_surface_ids:
                continue
            promoted_surfaces.append(
                CuttingSurface(
                    surface_id=support_surface_id,
                    region=region,
                    source=face.source,
                    boundary_roles=frozenset(roles),
                )
            )
            known_surface_ids.add(support_surface_id)

    return WorkingModel(
        model_revision=candidate.model_revision,
        surfaces=tuple(promoted_surfaces),
        source_model_ref=original_working.source_model_ref,
        change_records=original_working.change_records,
        origin_shift_xyz=original_working.origin_shift_xyz,
    )


def excavate_and_validate(
    validated: ValidatedBlockSystem,
    request,
    config,
    working=None,
    *,
    output_directory: Path,
    source: SourceModel | None = None,
    embed_fractures_after: bool = False,
) -> OperationResult[ExcavationValidationResult]:
    if isinstance(request, WorkingModel):
        if isinstance(config, ExcavationRequest) and isinstance(
            working,
            RunConfig,
        ):
            request, working, config = config, request, working
        elif isinstance(config, RunConfig):
            working, config = request, config
    elif isinstance(config, WorkingModel) and isinstance(working, RunConfig):
        config, working = working, config

    context = _context(config, output_directory)
    prepared = _prepare_backend(config)
    if not prepared.is_success or prepared.value is None:
        return OperationResult.stop(
            prepared.status,
            diagnostics=prepared.diagnostics,
        )
    backend = prepared.value

    candidate_result = ExcavationService(backend).carve(
        validated,
        request,
        context,
    )
    post_carve_started = perf_counter()
    candidate_manifest_ref = context.artifact_store.write_json(
        "excavation_manifest.json",
        {
            "run_id": context.run_id,
            "operation": "excavate_and_validate",
            "status": candidate_result.status,
            "stage_id": request.stage_id,
            "model_revision": (
                validated.candidate_system.model_revision
                if validated is not None
                else None
            ),
            "diagnostics": _diagnostic_payload(candidate_result.diagnostics),
            "stage_durations_s": dict(
                candidate_result.value.stage_durations_s
                if candidate_result.value is not None
                else ()
            ),
        },
    )
    if not candidate_result.is_success or candidate_result.value is None:
        return OperationResult.stop(
            candidate_result.status,
            diagnostics=candidate_result.diagnostics,
            artifact_refs=(
                *candidate_result.artifact_refs,
                candidate_manifest_ref,
            ),
        )

    reconstructed = reconstruct_excavation_candidate(
        candidate_result.value.candidate_system,
        context,
    )
    if not reconstructed.is_success or reconstructed.value is None:
        return OperationResult.stop(
            reconstructed.status,
            diagnostics=reconstructed.diagnostics,
            artifact_refs=(candidate_manifest_ref,),
        )

    original_working = working
    if original_working is None:
        original_working = _derive_working_model(validated)
    promoted_working = _promote_working_model(
        original_working,
        validated,
        reconstructed.value,
    )

    interfaces = InterfaceBuilder().build(
        reconstructed.value,
        promoted_working,
        context,
    )
    if not interfaces.is_success or interfaces.value is None:
        return OperationResult.stop(
            interfaces.status,
            diagnostics=interfaces.diagnostics,
            artifact_refs=(candidate_manifest_ref,),
        )

    verification = VerificationService(backend)
    input_check_result = None
    if source is None:
        input_check_result = CheckResult(
            check_id="input.source_model",
            status=CheckStatus.PASS,
            method="prevalidated source model from the approved block system",
        )
    try:
        aligned_excavation_solid = align_excavation_solid_to_working(
            request.excavation_solid,
            length_unit=request.length_unit,
            origin_shift_xyz=request.origin_shift_xyz,
        )
    except (TypeError, ValueError) as exc:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INPUT_INVALID_SOLID",
                    severity=Severity.ERROR,
                    stage="api.excavate_and_validate",
                    message=str(exc),
                ),
            ),
        )
    report = verification.verify(
        reconstructed.value,
        interfaces.value,
        promoted_working,
        config.verification_profile,
        context,
        source_model=source,
        input_check_result=input_check_result,
        pre_excavation_system=validated.candidate_system,
        excavation_solid=aligned_excavation_solid,
    )
    report_ref = write_verification_summary(report, context)
    approved = verification.approve(
        reconstructed.value,
        interfaces.value,
        report,
        context,
    )
    if not approved.is_success or approved.value is None:
        return OperationResult.stop(
            approved.status,
            diagnostics=approved.diagnostics,
            artifact_refs=(candidate_manifest_ref, report_ref),
        )

    embedding: FractureEmbeddingResult | None = None
    embedding_refs: tuple[str, ...] = ()
    if embed_fractures_after:
        if source is None:
            failed = OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_CONFIGURATION",
                        severity=Severity.ERROR,
                        stage="api.excavate_and_validate",
                        message="source is required when embed_fractures_after=True",
                    ),
                ),
            )
            validation_manifest_ref = context.artifact_store.write_json(
                "excavation_validation_manifest.json",
                {
                    "run_id": context.run_id,
                    "operation": "excavate_and_validate",
                    "status": failed.status,
                    "stage_id": request.stage_id,
                    "model_revision": reconstructed.value.model_revision,
                    "diagnostics": _diagnostic_payload(failed.diagnostics),
                    "lineage": [
                        {
                            "change_type": entry.change_type,
                            "parent_block_ids": [
                                int(block_id)
                                for block_id in entry.parent_block_ids
                            ],
                            "child_block_ids": [
                                int(block_id)
                                for block_id in entry.child_block_ids
                            ],
                        }
                        for entry in candidate_result.value.lineage
                    ],
                },
            )
            return OperationResult.stop(
                failed.status,
                diagnostics=failed.diagnostics,
                artifact_refs=(
                    candidate_manifest_ref,
                    report_ref,
                    validation_manifest_ref,
                ),
            )
        embedding_result = FractureEmbeddingService(
            backend,
            BoundingBoxIndex(),
        ).embed(
            source,
            promoted_working,
            approved.value,
            context,
        )
        if not embedding_result.is_success or embedding_result.value is None:
            return OperationResult.stop(
                embedding_result.status,
                diagnostics=embedding_result.diagnostics,
                artifact_refs=(
                    candidate_manifest_ref,
                    report_ref,
                    *embedding_result.artifact_refs,
                ),
            )
        embedding = embedding_result.value
        embedding_refs = tuple(embedding_result.artifact_refs)

    validation_result = ExcavationValidationResult(
        candidate_result=candidate_result.value,
        validated_system=approved.value,
        working_model=promoted_working,
        embedding=embedding,
    )
    validation_manifest_ref = context.artifact_store.write_json(
        "excavation_validation_manifest.json",
        {
            "run_id": context.run_id,
            "operation": "excavate_and_validate",
            "status": OperationStatus.SUCCESS,
            "stage_id": request.stage_id,
            "model_revision": reconstructed.value.model_revision,
            "diagnostics": [
                diagnostic_payload
                for check in report.checks
                for diagnostic_payload in _diagnostic_payload(check.diagnostics)
            ],
            "lineage": [
                {
                    "change_type": entry.change_type,
                    "parent_block_ids": [
                        int(block_id)
                        for block_id in entry.parent_block_ids
                    ],
                    "child_block_ids": [
                        int(block_id)
                        for block_id in entry.child_block_ids
                    ],
                }
                for entry in candidate_result.value.lineage
            ],
            "embedding": embedding is not None,
            "stage_durations_s": {
                **dict(candidate_result.value.stage_durations_s),
                "post_carve_validation": perf_counter() - post_carve_started,
            },
        },
    )
    return OperationResult.ok(
        validation_result,
        diagnostics=approved.diagnostics,
        artifact_refs=(
            candidate_manifest_ref,
            report_ref,
            *embedding_refs,
            validation_manifest_ref,
        ),
    )


def excavate_sequence(
    validated: ValidatedBlockSystem,
    requests,
    config,
    working=None,
    *,
    output_directory: Path,
    source: SourceModel | None = None,
    embed_fractures_after: bool = False,
) -> OperationResult[ExcavationSequenceResult]:
    if isinstance(requests, WorkingModel):
        if isinstance(config, Sequence) and isinstance(
            working,
            RunConfig,
        ):
            requests, working, config = config, requests, working
        elif isinstance(config, RunConfig):
            working, config = requests, config
    elif isinstance(config, WorkingModel) and isinstance(working, RunConfig):
        working, config = config, working
    elif isinstance(config, Sequence) and isinstance(working, RunConfig):
        requests, config, working = config, working, requests

    if isinstance(requests, (str, bytes)):
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="api.excavate_sequence",
                    message="requests must be a sequence of ExcavationRequest",
                ),
            ),
        )
    request_list = tuple(requests)
    if not request_list:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="api.excavate_sequence",
                    message="excavate_sequence requires at least one request",
                ),
            ),
        )
    if any(not isinstance(request, ExcavationRequest) for request in request_list):
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="api.excavate_sequence",
                    message="requests must contain only ExcavationRequest values",
                ),
            ),
        )

    current_validated = validated
    current_working = working
    steps: list[ExcavationValidationResult] = []
    accumulated_refs: list[str] = []
    for index, request in enumerate(request_list, start=1):
        step_directory = (
            output_directory
            / f"step_{index:03d}_{request.stage_id}"
        )
        step_result = excavate_and_validate(
            current_validated,
            request,
            config,
            current_working,
            output_directory=step_directory,
            source=source,
            embed_fractures_after=embed_fractures_after,
        )
        accumulated_refs.extend(step_result.artifact_refs)
        if not step_result.is_success or step_result.value is None:
            sequence_manifest_ref = output_directory / "excavation_sequence_manifest.json"
            if not output_directory.exists():
                output_directory.mkdir(parents=True, exist_ok=False)
            sequence_manifest_ref.write_text(
                "{}",
                encoding="utf-8",
            )
            return OperationResult.stop(
                step_result.status,
                diagnostics=step_result.diagnostics,
                artifact_refs=tuple(accumulated_refs),
            )
        step = step_result.value
        steps.append(step)
        current_validated = step.validated_system
        current_working = step.working_model

    sequence_result = ExcavationSequenceResult(steps=tuple(steps))
    sequence_directory = output_directory
    sequence_directory.mkdir(parents=True, exist_ok=True)
    sequence_manifest_ref = (
        sequence_directory / "excavation_sequence_manifest.json"
    )
    sequence_manifest_ref.write_text(
        json.dumps(
            {
                "operation": "excavate_sequence",
                "status": OperationStatus.SUCCESS.value,
                "step_count": len(steps),
                "model_revision": sequence_result.final_validated_system.candidate_system.model_revision,
                "stage_ids": [request.stage_id for request in request_list],
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    return OperationResult.ok(
        sequence_result,
        artifact_refs=(
            *accumulated_refs,
            "excavation_sequence_manifest.json",
        ),
    )


def export_result_bundle(
    validated: ValidatedBlockSystem,
    embedding: FractureEmbeddingResult | None = None,
    destination: Path | None = None,
    *,
    lineage: tuple[BlockLineageEntry, ...] | None = None,
    output_directory: Path | None = None,
) -> OperationResult[ExportManifest]:
    if isinstance(embedding, (str, Path)):
        if destination is None:
            destination = Path(embedding)
        embedding = None
    if destination is None:
        destination = output_directory
    if destination is None:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="api.export_result_bundle",
                    message="destination or output_directory must be provided",
                ),
            ),
        )
    if not isinstance(destination, Path):
        destination = Path(destination)
    if validated is None:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="api.export_result_bundle",
                    message="ValidatedBlockSystem is required",
                ),
            ),
        )
    return BundleResultWriter().write(
        validated,
        embedding,
        destination,
        lineage=lineage,
    )


def import_result_bundle(
    source: Path | None = None,
    *,
    bundle_directory: Path | None = None,
) -> OperationResult[ValidatedBlockSystem]:
    if source is None:
        source = bundle_directory
    if source is None:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="api.import_result_bundle",
                    message="source or bundle_directory must be provided",
                ),
            ),
        )
    if not isinstance(source, Path):
        source = Path(source)
    return BundleResultReader().read(source)
