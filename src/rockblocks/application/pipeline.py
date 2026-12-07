"""Block reconstruction pipeline."""

from rockblocks.application.config import validate_config
from rockblocks.application.context import RunContext
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, OperationStatus, Severity
from rockblocks.domain.source import SourceModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.spatial_index import SpatialIndex
from rockblocks.intersections.surface_pairs import SurfaceIntersectionService
from rockblocks.intersections.trace_network import TraceNetworkBuilder
from rockblocks.normalization.service import NormalizationService
from rockblocks.observability.reporting import (
    write_run_manifest,
    write_verification_summary,
)
from rockblocks.reconstruction.block_tracing import BlockTracer
from rockblocks.reconstruction.edge_cleanup import EdgeCleanupService
from rockblocks.reconstruction.face_cleanup import FaceCleanupService
from rockblocks.reconstruction.face_tracing import FaceTracer
from rockblocks.reconstruction.region_classification import RegionClassifier
from rockblocks.reconstruction.shell_grouping import ShellGrouper
from rockblocks.topology.edges import EdgeNetworkBuilder
from rockblocks.topology.interfaces import InterfaceBuilder
from rockblocks.topology.vertices import VertexRegistry
from rockblocks.verification.input_checks import check_source_model
from rockblocks.verification.service import VerificationService


class ReconstructionPipeline:
    def __init__(
        self,
        backend: GeometryBackend,
        spatial_index: SpatialIndex,
    ) -> None:
        self.backend = backend
        self.spatial_index = spatial_index
        self.normalization = NormalizationService(backend)
        self.surface_intersections = SurfaceIntersectionService(
            backend,
            spatial_index,
        )
        self.trace_network = TraceNetworkBuilder(backend)
        self.vertices = VertexRegistry(
            backend,
            self.normalization,
        )
        self.edges = EdgeNetworkBuilder()
        self.edge_cleanup = EdgeCleanupService()
        self.face_tracer = FaceTracer(backend)
        self.face_cleanup = FaceCleanupService()
        self.block_tracer = BlockTracer(backend)
        self.shell_grouper = ShellGrouper(backend)
        self.region_classifier = RegionClassifier(backend)
        self.interfaces = InterfaceBuilder()
        self.verification = VerificationService(backend)

    @staticmethod
    def _checkpoint(
        context: RunContext,
        stage_name: str,
        model_revision: str | None,
        diagnostics,
    ) -> str | None:
        if not context.config.save_checkpoints:
            return None
        payload = {
            "stage_name": stage_name,
            "model_revision": model_revision,
            "diagnostics": [
                {
                    "code": diagnostic.code,
                    "severity": diagnostic.severity.value,
                    "message": diagnostic.message,
                }
                for diagnostic in diagnostics
            ],
        }
        return context.artifact_store.write_json(
            f"checkpoints/{stage_name}.json",
            payload,
        )

    def _stop(
        self,
        status: OperationStatus,
        diagnostics: tuple[Diagnostic, ...],
        *,
        context: RunContext,
        stage_name: str,
        working_model=None,
        candidate_system=None,
    ) -> ReconstructionRunResult:
        self._checkpoint(
            context,
            stage_name,
            (
                candidate_system.model_revision
                if candidate_system is not None
                else (
                    working_model.model_revision
                    if working_model is not None
                    else None
                )
            ),
            diagnostics,
        )
        result = ReconstructionRunResult(
            status=status,
            working_model=working_model,
            candidate_system=candidate_system,
            validated_system=None,
            diagnostics=diagnostics,
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )
        write_run_manifest(result, context)
        return result

    def run(
        self,
        source: SourceModel,
        context: RunContext,
    ) -> ReconstructionRunResult:
        config_diagnostics = validate_config(context.config)
        if config_diagnostics:
            return self._stop(
                OperationStatus.FAILED,
                config_diagnostics,
                context=context,
                stage_name="config",
            )
        if context.cancellation.is_cancelled:
            return self._stop(
                OperationStatus.CANCELLED,
                (
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.INFO,
                        stage="pipeline",
                        message="Execution was cancelled before start",
                    ),
                ),
                context=context,
                stage_name="cancelled",
            )

        input_check = check_source_model(source, context)
        if input_check.status != CheckStatus.PASS:
            status = (
                OperationStatus.UNCERTAIN
                if input_check.status == CheckStatus.INDETERMINATE
                else OperationStatus.FAILED
            )
            return self._stop(
                status,
                input_check.diagnostics,
                context=context,
                stage_name="input_check",
            )

        prepared = self.normalization.prepare(
            source,
            context.config.normalization_policy,
            context,
        )
        if not prepared.is_success or prepared.value is None:
            return self._stop(
                prepared.status,
                prepared.diagnostics,
                context=context,
                stage_name="normalization",
            )
        working = prepared.value

        intersections = self.surface_intersections.build(working)
        if not intersections.is_success or intersections.value is None:
            return self._stop(
                intersections.status,
                intersections.diagnostics,
                context=context,
                stage_name="surface_intersections",
                working_model=working,
            )

        trace_network = self.trace_network.build(
            working,
            intersections.value,
        )
        if not trace_network.is_success or trace_network.value is None:
            return self._stop(
                trace_network.status,
                trace_network.diagnostics,
                context=context,
                stage_name="trace_network",
                working_model=working,
            )

        vertices = self.vertices.build(
            trace_network.value,
            working,
            context,
        )
        if not vertices.is_success or vertices.value is None:
            return self._stop(
                vertices.status,
                vertices.diagnostics,
                context=context,
                stage_name="vertices",
                working_model=working,
            )

        edges = self.edges.build(
            trace_network.value,
            vertices.value,
            context,
        )
        if not edges.is_success or edges.value is None:
            return self._stop(
                edges.status,
                edges.diagnostics,
                context=context,
                stage_name="edges",
                working_model=working,
            )

        edge_view = self.edge_cleanup.build_active_view(
            edges.value,
            context,
        )
        if not edge_view.is_success or edge_view.value is None:
            return self._stop(
                edge_view.status,
                edge_view.diagnostics,
                context=context,
                stage_name="edge_cleanup",
                working_model=working,
            )

        arrangement = self.face_tracer.trace(
            edge_view.value,
            working,
            context,
        )
        if not arrangement.is_success or arrangement.value is None:
            return self._stop(
                arrangement.status,
                arrangement.diagnostics,
                context=context,
                stage_name="face_tracing",
                working_model=working,
            )

        face_cleanup = self.face_cleanup.classify(
            arrangement.value,
            context,
        )
        if not face_cleanup.is_success or face_cleanup.value is None:
            return self._stop(
                face_cleanup.status,
                face_cleanup.diagnostics,
                context=context,
                stage_name="face_cleanup",
                working_model=working,
            )

        shells = self.block_tracer.trace_shells(
            face_cleanup.value,
            working,
            context,
        )
        if not shells.is_success or shells.value is None:
            return self._stop(
                shells.status,
                shells.diagnostics,
                context=context,
                stage_name="block_tracing",
                working_model=working,
            )

        grouping = self.shell_grouper.group(
            shells.value,
            arrangement.value,
            working,
            context,
        )
        if not grouping.is_success or grouping.value is None:
            return self._stop(
                grouping.status,
                grouping.diagnostics,
                context=context,
                stage_name="shell_grouping",
                working_model=working,
            )

        candidate = self.region_classifier.classify(
            grouping.value,
            arrangement.value,
            working,
            context,
        )
        if not candidate.is_success or candidate.value is None:
            return self._stop(
                candidate.status,
                candidate.diagnostics,
                context=context,
                stage_name="region_classification",
                working_model=working,
            )

        interfaces = self.interfaces.build(
            candidate.value,
            working,
            context,
        )
        if not interfaces.is_success or interfaces.value is None:
            return self._stop(
                interfaces.status,
                interfaces.diagnostics,
                context=context,
                stage_name="interfaces",
                working_model=working,
                candidate_system=candidate.value,
            )

        report = self.verification.verify(
            candidate.value,
            interfaces.value,
            working,
            context.config.verification_profile,
            context,
            source_model=source,
            input_check_result=input_check,
        )
        approval = self.verification.approve(
            candidate.value,
            interfaces.value,
            report,
            context,
        )
        if not approval.is_success or approval.value is None:
            report_ref = write_verification_summary(report, context)
            result = ReconstructionRunResult(
                status=approval.status,
                working_model=working,
                candidate_system=candidate.value,
                validated_system=None,
                diagnostics=approval.diagnostics,
                verification_report_ref=report_ref,
                run_manifest_ref="manifest.json",
            )
            write_run_manifest(result, context)
            return result

        result = ReconstructionRunResult(
            status=OperationStatus.SUCCESS,
            working_model=working,
            candidate_system=candidate.value,
            validated_system=approval.value,
            diagnostics=(),
            verification_report_ref=approval.value.verification_report_ref,
            run_manifest_ref="manifest.json",
        )
        write_run_manifest(result, context)
        return result
