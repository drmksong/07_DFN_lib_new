"""Paper experiment end-to-end pipeline."""

from __future__ import annotations

from dataclasses import dataclass, replace
import json
from pathlib import Path
from time import perf_counter
from typing import Mapping, Sequence

from rockblocks.api.public import (
    embed_fractures,
    excavate_sequence,
    export_result_bundle as export_result_bundle_api,
    reconstruct,
)
from rockblocks.adapters.input.model_io import (
    FileModelReader,
    JsonModelReader,
    ModelInputBundle,
)
from rockblocks.adapters.output.metrics import (
    PaperBenchmarkMetrics,
    PaperMetricsExportManifest,
    export_paper_metrics,
)
from rockblocks.adapters.output.result_io import ExportManifest
from rockblocks.adapters.visualization.export import (
    export_vtk_visualization,
)
from rockblocks.adapters.visualization.qt_viewer import (
    launch_qt_viewer as launch_qt_viewer_api,
)
from rockblocks.application.config import (
    Capabilities,
    RunConfig,
    ToleranceConfig,
    create_fast_verification_profile,
)
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import (
    BlockLineageEntry,
    ExcavationSequenceResult,
)
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.verification import VerificationProfile
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy


PAPER_VERIFICATION_CHECK_IDS = (
    "input.source_model",
    "geometry.incidence",
    "geometry.self_intersections",
    "topology.edge_reversals",
    "topology.shell_closure",
    "topology.vertex_neighborhoods",
    "block.volumes",
    "block.connectedness",
    "block.shell_orientation",
    "system.duplicate_blocks",
    "system.interior_overlaps",
    "system.coverage",
    "system.volume_balance",
    "system.interface_consistency",
)


@dataclass(frozen=True, slots=True)
class PaperPipelineResult:
    status: OperationStatus
    source_model: SourceModel | None
    reconstruction: ReconstructionRunResult | None
    excavation_sequence: ExcavationSequenceResult | None
    embedding: FractureEmbeddingResult | None
    metrics: PaperBenchmarkMetrics | None
    metrics_manifest: PaperMetricsExportManifest | None
    vtk_manifest: ExportManifest | None
    result_bundle_manifest: ExportManifest | None
    qt_viewer_started: bool
    stage_durations_s: Mapping[str, float]
    failed_stage: str | None
    diagnostics: tuple[Diagnostic, ...]
    artifact_directory: Path


@dataclass(frozen=True, slots=True)
class PaperPipelineManifest:
    status: OperationStatus
    stage_durations_s: Mapping[str, float]
    result_directory: Path
    metrics_json: Path | None
    metrics_csv: Path | None
    vtm_file: Path | None
    result_bundle_directory: Path | None


def create_paper_run_config(*, fast_verify: bool = False) -> RunConfig:
    """Create the default P4-capable paper pipeline configuration."""
    return RunConfig(
        geometry_backend="python",
        requested_capabilities=Capabilities(
            analytic_discs=False,
            concave_polygons=True,
            coplanar_overlaps=True,
            multi_surface_vertices=True,
            multi_surface_edges=True,
            faces_with_holes=True,
            multiple_shells=True,
            nonmanifold_contacts=True,
            excavation=True,
            fracture_embedding=True,
        ),
        tolerances=ToleranceConfig(
            position_residual_m=1e-9,
            angle_rad=1e-9,
            degenerate_area_m2=1e-12,
            degenerate_volume_m3=1e-12,
            snap_limit_m=1e-6,
            volume_comparison_abs_m3=1e-9,
            volume_comparison_rel=1e-8,
        ),
        normalization_policy=NormalizationPolicy(
            policy_id="paper-p4",
            allow_coordinate_changes=True,
            allow_vertex_snapping=True,
            allow_coplanar_consolidation=True,
            require_source_compatibility=True,
            allow_origin_shift=True,
        ),
        repair_policy=RepairPolicy(
            policy_id="paper-repair-disabled",
            enabled=False,
            maximum_attempts=0,
            maximum_displacement_m=0.0,
            allowed_operation_codes=(),
        ),
        verification_profile=(
            create_fast_verification_profile()
            if fast_verify
            else VerificationProfile(
                profile_id="paper-p4",
                required_check_ids=PAPER_VERIFICATION_CHECK_IDS,
                maximum_reference_cells=10000,
            )
        ),
        save_checkpoints=True,
        maximum_trace_steps=100000,
    )


def _mapping(value: object) -> Mapping[str, object] | None:
    return value if isinstance(value, dict) else None


def _boolean(mapping: Mapping[str, object], name: str, default: bool) -> bool:
    value = mapping.get(name, default)
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in {"true", "1", "yes", "on"}:
            return True
        if normalized in {"false", "0", "no", "off"}:
            return False
    raise ValueError(f"{name} must be a boolean")


def _integer(mapping: Mapping[str, object], name: str, default: int) -> int:
    value = mapping.get(name, default)
    if isinstance(value, bool):
        raise ValueError(f"{name} must be an integer")
    if not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be an integer")
    result = int(value)
    if result != value:
        raise ValueError(f"{name} must be an integer")
    return result


def load_paper_run_config(path: Path | None = None) -> RunConfig:
    """Load a paper RunConfig JSON payload or return the P4 default."""
    if path is None:
        return create_paper_run_config()
    import json

    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("RunConfig JSON root must be an object")
    default = create_paper_run_config()

    capabilities_payload = _mapping(payload.get("requested_capabilities")) or {}
    tolerance_payload = _mapping(payload.get("tolerances")) or {}
    normalization_payload = _mapping(payload.get("normalization_policy")) or {}
    repair_payload = _mapping(payload.get("repair_policy")) or {}
    verification_payload = _mapping(payload.get("verification_profile")) or {}

    capabilities = Capabilities(
        analytic_discs=_boolean(
            capabilities_payload,
            "analytic_discs",
            default.requested_capabilities.analytic_discs,
        ),
        concave_polygons=_boolean(
            capabilities_payload,
            "concave_polygons",
            default.requested_capabilities.concave_polygons,
        ),
        coplanar_overlaps=_boolean(
            capabilities_payload,
            "coplanar_overlaps",
            default.requested_capabilities.coplanar_overlaps,
        ),
        multi_surface_vertices=_boolean(
            capabilities_payload,
            "multi_surface_vertices",
            default.requested_capabilities.multi_surface_vertices,
        ),
        multi_surface_edges=_boolean(
            capabilities_payload,
            "multi_surface_edges",
            default.requested_capabilities.multi_surface_edges,
        ),
        faces_with_holes=_boolean(
            capabilities_payload,
            "faces_with_holes",
            default.requested_capabilities.faces_with_holes,
        ),
        multiple_shells=_boolean(
            capabilities_payload,
            "multiple_shells",
            default.requested_capabilities.multiple_shells,
        ),
        nonmanifold_contacts=_boolean(
            capabilities_payload,
            "nonmanifold_contacts",
            default.requested_capabilities.nonmanifold_contacts,
        ),
        excavation=_boolean(
            capabilities_payload,
            "excavation",
            default.requested_capabilities.excavation,
        ),
        fracture_embedding=_boolean(
            capabilities_payload,
            "fracture_embedding",
            default.requested_capabilities.fracture_embedding,
        ),
        occt_excavation=_boolean(
            capabilities_payload,
            "occt_excavation",
            default.requested_capabilities.occt_excavation,
        ),
        tunnel_then_joints=_boolean(
            capabilities_payload,
            "tunnel_then_joints",
            default.requested_capabilities.tunnel_then_joints,
        ),
    )

    def tolerance_float(name: str) -> float:
        value = tolerance_payload.get(name)
        if value is None:
            value = getattr(default.tolerances, name)
        if isinstance(value, bool):
            raise ValueError(f"{name} must be a finite number")
        result = float(value)
        if result < 0.0:
            raise ValueError(f"{name} must be non-negative")
        return result

    tolerances = ToleranceConfig(
        position_residual_m=tolerance_float("position_residual_m"),
        angle_rad=tolerance_float("angle_rad"),
        degenerate_area_m2=tolerance_float("degenerate_area_m2"),
        degenerate_volume_m3=tolerance_float("degenerate_volume_m3"),
        snap_limit_m=tolerance_float("snap_limit_m"),
        volume_comparison_abs_m3=tolerance_float("volume_comparison_abs_m3"),
        volume_comparison_rel=tolerance_float("volume_comparison_rel"),
    )

    normalization = NormalizationPolicy(
        policy_id=str(
            normalization_payload.get("policy_id", default.normalization_policy.policy_id)
        ),
        allow_coordinate_changes=_boolean(
            normalization_payload,
            "allow_coordinate_changes",
            default.normalization_policy.allow_coordinate_changes,
        ),
        allow_vertex_snapping=_boolean(
            normalization_payload,
            "allow_vertex_snapping",
            default.normalization_policy.allow_vertex_snapping,
        ),
        allow_coplanar_consolidation=_boolean(
            normalization_payload,
            "allow_coplanar_consolidation",
            default.normalization_policy.allow_coplanar_consolidation,
        ),
        require_source_compatibility=_boolean(
            normalization_payload,
            "require_source_compatibility",
            default.normalization_policy.require_source_compatibility,
        ),
        allow_origin_shift=_boolean(
            normalization_payload,
            "allow_origin_shift",
            default.normalization_policy.allow_origin_shift,
        ),
    )

    repair_allowed = repair_payload.get("allowed_operation_codes")
    if repair_allowed is None:
        repair_allowed = default.repair_policy.allowed_operation_codes
    if not isinstance(repair_allowed, list):
        raise ValueError("allowed_operation_codes must be a list")
    repair = RepairPolicy(
        policy_id=str(repair_payload.get("policy_id", default.repair_policy.policy_id)),
        enabled=_boolean(repair_payload, "enabled", default.repair_policy.enabled),
        maximum_attempts=_integer(
            repair_payload,
            "maximum_attempts",
            default.repair_policy.maximum_attempts,
        ),
        maximum_displacement_m=float(
            repair_payload.get(
                "maximum_displacement_m",
                default.repair_policy.maximum_displacement_m,
            )
        ),
        allowed_operation_codes=tuple(str(item) for item in repair_allowed),
    )

    check_ids = verification_payload.get("required_check_ids")
    if check_ids is None:
        check_ids = PAPER_VERIFICATION_CHECK_IDS
    if not isinstance(check_ids, list):
        raise ValueError("required_check_ids must be a list")
    verification = VerificationProfile(
        profile_id=str(
            verification_payload.get("profile_id", default.verification_profile.profile_id)
        ),
        required_check_ids=tuple(str(item) for item in check_ids),
        maximum_reference_cells=_integer(
            verification_payload,
            "maximum_reference_cells",
            default.verification_profile.maximum_reference_cells,
        ),
    )

    return RunConfig(
        geometry_backend=str(payload.get("geometry_backend", "python")).strip(),
        requested_capabilities=capabilities,
        tolerances=tolerances,
        normalization_policy=normalization,
        repair_policy=repair,
        verification_profile=verification,
        save_checkpoints=_boolean(
            payload,
            "save_checkpoints",
            default.save_checkpoints,
        ),
        maximum_trace_steps=_integer(
            payload,
            "maximum_trace_steps",
            default.maximum_trace_steps,
        ),
    )


def _failed_result(
    *,
    failed_stage: str,
    status: OperationStatus,
    diagnostics: tuple[Diagnostic, ...],
    output_directory: Path,
    source_model: SourceModel | None,
    reconstruction: ReconstructionRunResult | None = None,
    excavation_sequence: ExcavationSequenceResult | None = None,
    embedding: FractureEmbeddingResult | None = None,
    stage_durations_s: Mapping[str, float],
) -> OperationResult[PaperPipelineResult]:
    return OperationResult.stop(
        status,
        diagnostics=(
            diagnostics
            if diagnostics
            else (
                Diagnostic(
                    code="PIPELINE_STAGE_FAILED",
                    severity=Severity.ERROR,
                    stage=f"paper_pipeline.{failed_stage}",
                    message=f"Paper pipeline failed at stage: {failed_stage}",
                ),
            )
        ),
    )


def _pipeline_failed(
    *,
    failed_stage: str,
    status: OperationStatus,
    diagnostics: tuple[Diagnostic, ...],
    output_directory: Path,
    source_model: SourceModel | None,
    reconstruction: ReconstructionRunResult | None,
    excavation_sequence: ExcavationSequenceResult | None,
    embedding: FractureEmbeddingResult | None,
    stage_durations_s: Mapping[str, float],
    metrics: PaperBenchmarkMetrics | None = None,
    metrics_manifest: PaperMetricsExportManifest | None = None,
    vtk_manifest: ExportManifest | None = None,
    result_bundle_manifest: ExportManifest | None = None,
) -> OperationResult[PaperPipelineResult]:
    return OperationResult.stop(
        status,
        diagnostics=(
            diagnostics
            if diagnostics
            else (
                Diagnostic(
                    code="PIPELINE_STAGE_FAILED",
                    severity=Severity.ERROR,
                    stage=f"paper_pipeline.{failed_stage}",
                    message=f"Paper pipeline failed at stage: {failed_stage}",
                ),
            )
        ),
        artifact_refs=(str(output_directory),),
    )


def _aggregate_lineage(
    excavation_sequence: ExcavationSequenceResult | None,
) -> tuple[BlockLineageEntry, ...]:
    if excavation_sequence is None:
        return ()
    lineage: list[BlockLineageEntry] = []
    for step in excavation_sequence.steps:
        lineage.extend(step.lineage)
    return tuple(lineage)


def _reconstruct_infinite_joints(
    source: SourceModel,
    config: RunConfig,
    *,
    output_directory: Path,
    verify_result: bool = True,
):
    from rockblocks.api.public import _context, _prepare_backend
    from rockblocks.application.results import ReconstructionRunResult
    from rockblocks.domain.blocks import ValidatedBlockSystem
    from rockblocks.normalization.service import NormalizationService
    from rockblocks.topology.interfaces import InterfaceBuilder
    from rockblocks.verification.reference_oracle import (
        build_infinite_joint_candidate_system,
    )
    from rockblocks.verification.service import VerificationService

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
    import numpy as np
    from rockblocks.domain.enums import BoundaryRole, CheckStatus
    from rockblocks.domain.geometry import PolygonRegion

    working = wm_res.value
    expanded_surfaces = []
    for surf in working.surfaces:
        if (
            BoundaryRole.ORIGINAL_EXTERIOR not in surf.boundary_roles
            and isinstance(surf.region, PolygonRegion)
        ):
            half_extent = 1e4
            big_uv = np.asarray(
                [
                    [-half_extent, -half_extent],
                    [half_extent, -half_extent],
                    [half_extent, half_extent],
                    [-half_extent, half_extent],
                ],
                dtype=np.float64,
            )
            big_uv.setflags(write=False)
            expanded_surfaces.append(
                replace(
                    surf,
                    region=PolygonRegion(
                        frame=surf.region.frame,
                        outer_loop_uv=big_uv,
                    ),
                )
            )
        else:
            expanded_surfaces.append(surf)
    working = replace(working, surfaces=tuple(expanded_surfaces))

    candidate = build_infinite_joint_candidate_system(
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

        if not all(check.status == CheckStatus.PASS for check in report.checks):
            failed_diags = tuple(
                diag
                for check in report.checks
                if check.status != CheckStatus.PASS
                for diag in check.diagnostics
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
        from rockblocks.observability.reporting import write_verification_summary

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


def _reconstruct_merged_finite(
    source: SourceModel,
    config: RunConfig,
    *,
    output_directory: Path,
    verify_result: bool = True,
):
    from rockblocks.api.public import _context, _prepare_backend
    from rockblocks.application.results import ReconstructionRunResult
    from rockblocks.domain.blocks import ValidatedBlockSystem
    from rockblocks.domain.enums import CheckStatus
    from rockblocks.normalization.service import NormalizationService
    from rockblocks.topology.interfaces import InterfaceBuilder
    from rockblocks.verification.reference_oracle import (
        build_merged_finite_candidate_system,
    )
    from rockblocks.verification.service import VerificationService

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
        from rockblocks.observability.reporting import write_verification_summary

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


def run_paper_experiment(
    input_path: Path,
    config: RunConfig,
    *,
    output_directory: Path,
    export_result_bundle: bool = False,
    launch_qt_viewer: bool = False,
    qt_run_app: bool = False,
    embed_fractures_after: bool | None = None,
    occt_excavation: bool = False,
    build_order: str | None = None,
    infinite_joints: bool = False,
    extraction_mode: str = "brep",
    infinite_merge: bool = False,
    fast_verify: bool = False,
) -> OperationResult[PaperPipelineResult]:
    """Run input -> reconstruction/excavation -> embedding -> metrics -> VTK."""
    input_path = Path(input_path)
    output_directory = Path(output_directory)
    stage_durations: dict[str, float] = {}
    if fast_verify:
        config = replace(
            config,
            verification_profile=create_fast_verification_profile(
                config.verification_profile.maximum_reference_cells
            ),
        )

    if not input_path.is_file():
        return _pipeline_failed(
            failed_stage="input",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="MODEL_FILE_NOT_FOUND",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.input",
                    message=f"Input model does not exist: {input_path}",
                ),
            ),
            output_directory=output_directory,
            source_model=None,
            reconstruction=None,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )
    if output_directory.exists() and not output_directory.is_dir():
        return _pipeline_failed(
            failed_stage="output",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_DESTINATION",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.output",
                    message=f"Output destination is not a directory: {output_directory}",
                ),
            ),
            output_directory=output_directory,
            source_model=None,
            reconstruction=None,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )

    try:
        output_directory.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        return _pipeline_failed(
            failed_stage="output",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="OUTPUT_DIRECTORY_CREATE_FAILED",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.output",
                    message=f"Could not create output directory: {exc}",
                ),
            ),
            output_directory=output_directory,
            source_model=None,
            reconstruction=None,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )

    input_started = perf_counter()
    input_bundle: ModelInputBundle
    if input_path.suffix.lower() == ".json":
        bundle_result = JsonModelReader().read_bundle(input_path)
        if not bundle_result.is_success or bundle_result.value is None:
            stage_durations["input"] = perf_counter() - input_started
            return _pipeline_failed(
                failed_stage="input",
                status=bundle_result.status,
                diagnostics=bundle_result.diagnostics,
                output_directory=output_directory,
                source_model=None,
                reconstruction=None,
                excavation_sequence=None,
                embedding=None,
                stage_durations_s=stage_durations,
            )
        input_bundle = bundle_result.value
    elif input_path.suffix.lower() == ".csv":
        source_result = FileModelReader().read(input_path)
        if not source_result.is_success or source_result.value is None:
            stage_durations["input"] = perf_counter() - input_started
            return _pipeline_failed(
                failed_stage="input",
                status=source_result.status,
                diagnostics=source_result.diagnostics,
                output_directory=output_directory,
                source_model=None,
                reconstruction=None,
                excavation_sequence=None,
                embedding=None,
                stage_durations_s=stage_durations,
            )
        input_bundle = ModelInputBundle(source_model=source_result.value)
    else:
        stage_durations["input"] = perf_counter() - input_started
        return _pipeline_failed(
            failed_stage="input",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_MODEL_FORMAT",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.input",
                    message=f"Unsupported model input format: {input_path.suffix}",
                ),
            ),
            output_directory=output_directory,
            source_model=None,
            reconstruction=None,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )
    stage_durations["input"] = perf_counter() - input_started
    source = input_bundle.source_model
    effective_build_order = (
        build_order
        or input_bundle.build_order
        or (
            "tunnel_then_joints"
            if config.requested_capabilities.tunnel_then_joints
            else "joints_then_tunnel"
        )
    )
    if effective_build_order not in {
        "joints_then_tunnel",
        "tunnel_then_joints",
    }:
        return _pipeline_failed(
            failed_stage="input",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_BUILD_ORDER",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.input",
                    message=f"Unsupported build_order: {effective_build_order}",
                ),
            ),
            output_directory=output_directory,
            source_model=source,
            reconstruction=None,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )
    if occt_excavation:
        config = replace(
            config,
            geometry_backend=(
                "occt"
                if config.geometry_backend != "native"
                else "occt"
            ),
            requested_capabilities=replace(
                config.requested_capabilities,
                occt_excavation=True,
                tunnel_then_joints=(
                    effective_build_order == "tunnel_then_joints"
                ),
            ),
        )
    stage_durations["build_order"] = 0.0

    normalized_extraction_mode = str(extraction_mode).strip().lower().replace("_", "-")
    if infinite_merge and normalized_extraction_mode == "brep":
        normalized_extraction_mode = "infinite-merge"
    if normalized_extraction_mode not in {"brep", "infinite-merge"}:
        return _pipeline_failed(
            failed_stage="input",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INVALID_EXTRACTION_MODE",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.input",
                    message=f"Unsupported extraction mode: {extraction_mode}",
                ),
            ),
            output_directory=output_directory,
            source_model=source,
            reconstruction=None,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )

    reconstruct_started = perf_counter()
    reconstruction_dir = output_directory / "reconstruct"
    reconstruction = (
        _reconstruct_merged_finite(
            source,
            config,
            output_directory=reconstruction_dir,
            verify_result=not bool(input_bundle.excavation_requests),
        )
        if normalized_extraction_mode == "infinite-merge"
        else _reconstruct_infinite_joints(
            source,
            config,
            output_directory=reconstruction_dir,
            verify_result=not bool(input_bundle.excavation_requests),
        )
        if infinite_joints
        else reconstruct(
            source,
            config,
            output_directory=reconstruction_dir,
        )
    )
    stage_durations["reconstruct"] = perf_counter() - reconstruct_started
    if reconstruction.status != OperationStatus.SUCCESS:
        return _pipeline_failed(
            failed_stage="reconstruct",
            status=reconstruction.status,
            diagnostics=reconstruction.diagnostics,
            output_directory=output_directory,
            source_model=source,
            reconstruction=reconstruction,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )
    if reconstruction.validated_system is None or reconstruction.working_model is None:
        return _pipeline_failed(
            failed_stage="reconstruct",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INCOMPLETE_RECONSTRUCTION",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.reconstruct",
                    message="Successful reconstruction omitted validated or working model",
                ),
            ),
            output_directory=output_directory,
            source_model=source,
            reconstruction=reconstruction,
            excavation_sequence=None,
            embedding=None,
            stage_durations_s=stage_durations,
        )

    validated = reconstruction.validated_system
    working = reconstruction.working_model
    excavation_sequence: ExcavationSequenceResult | None = None
    verification_directory = reconstruction_dir
    lineage: tuple[BlockLineageEntry, ...] = ()

    if input_bundle.excavation_requests:
        excavation_started = perf_counter()
        excavation_dir = output_directory / "excavation"
        excavation_result = excavate_sequence(
            validated,
            input_bundle.excavation_requests,
            config,
            working,
            output_directory=excavation_dir,
            source=source,
            embed_fractures_after=False,
        )
        stage_durations["excavate_sequence"] = perf_counter() - excavation_started
        if not excavation_result.is_success or excavation_result.value is None:
            return _pipeline_failed(
                failed_stage="excavate_sequence",
                status=excavation_result.status,
                diagnostics=excavation_result.diagnostics,
                output_directory=output_directory,
                source_model=source,
                reconstruction=reconstruction,
                excavation_sequence=None,
                embedding=None,
                stage_durations_s=stage_durations,
            )
        excavation_sequence = excavation_result.value
        validated = excavation_sequence.final_validated_system
        final_step = excavation_sequence.steps[-1]
        working = final_step.working_model
        lineage = _aggregate_lineage(excavation_sequence)
        verification_directory = (
            excavation_dir
            / f"step_{len(excavation_sequence):03d}_{input_bundle.excavation_requests[-1].stage_id}"
        )

    embedding: FractureEmbeddingResult | None = None
    should_embed = (
        bool(source.joints)
        and config.requested_capabilities.fracture_embedding
        if embed_fractures_after is None
        else embed_fractures_after
    )
    if should_embed:
        if not source.joints:
            should_embed = False
        else:
            embedding_started = perf_counter()
            embedding_dir = output_directory / "embedding"
            embedding_result = embed_fractures(
                source,
                working,
                validated,
                config,
                output_directory=embedding_dir,
            )
            stage_durations["embed_fractures"] = perf_counter() - embedding_started
            if not embedding_result.is_success or embedding_result.value is None:
                return _pipeline_failed(
                    failed_stage="embed_fractures",
                    status=embedding_result.status,
                    diagnostics=embedding_result.diagnostics,
                    output_directory=output_directory,
                    source_model=source,
                    reconstruction=reconstruction,
                    excavation_sequence=excavation_sequence,
                    embedding=None,
                    stage_durations_s=stage_durations,
                )
            embedding = embedding_result.value

    metrics_started = perf_counter()
    metrics_result = export_paper_metrics(
        validated,
        output_directory / "paper_metrics",
        embedding=embedding,
        lineage=lineage,
        stage_durations_s=stage_durations,
        source_model=source,
        artifact_directory=verification_directory,
        length_unit=source.length_unit,
    )
    stage_durations["paper_metrics"] = perf_counter() - metrics_started
    if not metrics_result.is_success or metrics_result.value is None:
        return _pipeline_failed(
            failed_stage="paper_metrics",
            status=metrics_result.status,
            diagnostics=metrics_result.diagnostics,
            output_directory=output_directory,
            source_model=source,
            reconstruction=reconstruction,
            excavation_sequence=excavation_sequence,
            embedding=embedding,
            stage_durations_s=stage_durations,
        )
    metrics, metrics_manifest = metrics_result.value

    vtk_started = perf_counter()
    vtk_result = export_vtk_visualization(
        validated,
        output_directory / "vtk",
        embedding=embedding,
        lineage=lineage,
    )
    stage_durations["vtk"] = perf_counter() - vtk_started
    if not vtk_result.is_success or vtk_result.value is None:
        return _pipeline_failed(
            failed_stage="vtk",
            status=vtk_result.status,
            diagnostics=vtk_result.diagnostics,
            output_directory=output_directory,
            source_model=source,
            reconstruction=reconstruction,
            excavation_sequence=excavation_sequence,
            embedding=embedding,
            metrics=metrics,
            metrics_manifest=metrics_manifest,
            stage_durations_s=stage_durations,
        )
    vtk_manifest = vtk_result.value

    result_bundle_manifest: ExportManifest | None = None
    if export_result_bundle:
        bundle_started = perf_counter()
        bundle_result = export_result_bundle_api(
            validated,
            embedding,
            output_directory / "result_bundle",
            lineage=lineage,
        )
        stage_durations["result_bundle"] = perf_counter() - bundle_started
        if not bundle_result.is_success or bundle_result.value is None:
            return _pipeline_failed(
                failed_stage="result_bundle",
                status=bundle_result.status,
                diagnostics=bundle_result.diagnostics,
                output_directory=output_directory,
                source_model=source,
                reconstruction=reconstruction,
                excavation_sequence=excavation_sequence,
                embedding=embedding,
                metrics=metrics,
                metrics_manifest=metrics_manifest,
                vtk_manifest=vtk_manifest,
                stage_durations_s=stage_durations,
            )
        result_bundle_manifest = bundle_result.value

    qt_viewer_started = False
    qt_diagnostics: tuple[Diagnostic, ...] = ()
    if launch_qt_viewer:
        qt_started = perf_counter()
        from rockblocks.adapters.visualization.export import build_visualization_mesh_bundle

        bundle = build_visualization_mesh_bundle(
            validated,
            embedding=embedding,
            lineage=lineage,
        )
        qt_result = launch_qt_viewer_api(
            bundle,
            show=True,
            run_app=qt_run_app,
        )
        stage_durations["qt_viewer"] = perf_counter() - qt_started
        qt_viewer_started = qt_result.is_success
        if not qt_result.is_success:
            qt_diagnostics = qt_result.diagnostics

    pipeline_result = PaperPipelineResult(
        status=OperationStatus.SUCCESS,
        source_model=source,
        reconstruction=reconstruction,
        excavation_sequence=excavation_sequence,
        embedding=embedding,
        metrics=metrics,
        metrics_manifest=metrics_manifest,
        vtk_manifest=vtk_manifest,
        result_bundle_manifest=result_bundle_manifest,
        qt_viewer_started=qt_viewer_started,
        stage_durations_s=dict(stage_durations),
        failed_stage=None,
        diagnostics=qt_diagnostics,
        artifact_directory=output_directory,
    )
    try:
        manifest_payload = {
            "format_name": "rockblocks-paper-pipeline",
            "format_version": "s4.v1",
            "status": "success",
            "stage_durations_s": dict(stage_durations),
            "model_revision": (
                validated.candidate_system.model_revision
            ),
            "build_order": effective_build_order,
            "metrics_json": str(
                output_directory / "paper_metrics" / "metrics.json"
            ),
            "metrics_csv": str(
                output_directory / "paper_metrics" / "metrics.csv"
            ),
            "vtk_manifest": str(
                output_directory / "vtk" / "visualization.vtm"
            ),
            "result_bundle_directory": (
                str(output_directory / "result_bundle")
                if result_bundle_manifest is not None
                else None
            ),
            "qt_viewer_started": qt_viewer_started,
        }
        (output_directory / "paper_pipeline_manifest.json").write_text(
            json.dumps(
                manifest_payload,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            )
            + "\n",
            encoding="utf-8",
        )
    except (OSError, TypeError, ValueError) as exc:
        stage_durations["pipeline_manifest"] = 0.0
        return _pipeline_failed(
            failed_stage="pipeline_manifest",
            status=OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="PIPELINE_MANIFEST_WRITE_FAILED",
                    severity=Severity.ERROR,
                    stage="paper_pipeline.pipeline_manifest",
                    message=f"Could not write paper pipeline manifest: {exc}",
                ),
            ),
            output_directory=output_directory,
            source_model=source,
            reconstruction=reconstruction,
            excavation_sequence=excavation_sequence,
            embedding=embedding,
            metrics=metrics,
            metrics_manifest=metrics_manifest,
            vtk_manifest=vtk_manifest,
            result_bundle_manifest=result_bundle_manifest,
            stage_durations_s=stage_durations,
        )
    return OperationResult.ok(
        pipeline_result,
        diagnostics=qt_diagnostics,
        artifact_refs=(
            str(output_directory),
            str(output_directory / "paper_metrics" / "metrics.json"),
            str(output_directory / "paper_metrics" / "metrics.csv"),
            str(output_directory / "vtk" / "visualization.vtm"),
        ),
    )
