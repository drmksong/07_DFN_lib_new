"""Block reconstruction pipeline."""

from __future__ import annotations

import time
from typing import Callable, Mapping

import numpy as np

from rockblocks.application.config import validate_capabilities, validate_config
from rockblocks.application.context import RunContext
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, OperationStatus, Severity
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.topology import SurfaceEdgeView
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry.spatial_index import SpatialIndex
from rockblocks.intersections.surface_pairs import SurfaceIntersectionService
from rockblocks.intersections.trace_network import TraceNetworkBuilder
from rockblocks.normalization.service import NormalizationService
from rockblocks.observability.events import _stage_event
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
from rockblocks.repair.service import RepairService
from rockblocks.topology.edges import EdgeNetworkBuilder
from rockblocks.topology.interfaces import InterfaceBuilder
from rockblocks.topology.vertices import VertexRegistry
from rockblocks.verification.input_checks import check_source_model
from rockblocks.verification.service import VerificationService


_COUNTED_ATTRIBUTES = (
    "surfaces",
    "traces",
    "point_contacts",
    "coplanar_overlaps",
    "events",
    "vertices",
    "edges",
    "faces",
    "active_face_ids",
    "excluded_face_ids",
    "unresolved_face_ids",
    "shells",
    "blocks",
    "checks",
)


def _object_counts(value: object) -> dict[str, int]:
    counts: dict[str, int] = {}
    if value is None:
        return counts
    if isinstance(value, tuple):
        counts["items"] = len(value)
        return counts
    for attribute in _COUNTED_ATTRIBUTES:
        item = getattr(value, attribute, None)
        if isinstance(item, tuple):
            counts[attribute] = len(item)
    if isinstance(value, SurfaceEdgeView):
        counts["active_surfaces"] = len(value.active_edge_ids_by_surface)
        counts["active_edges"] = sum(
            len(edge_ids) for edge_ids in value.active_edge_ids_by_surface.values()
        )
    return counts


def _checkpoint_arrays(stage_name: str, value: object) -> dict[str, np.ndarray] | None:
    if stage_name == "surface_intersections":
        return {
            "trace_endpoints_xyz": np.array(
                [[trace.start_xyz, trace.end_xyz] for trace in value.traces],
                dtype=np.float64,
            ).reshape(-1, 2, 3)
        }
    if stage_name == "trace_network":
        return {
            "event_xyz": np.array(
                [event.xyz for event in value.events],
                dtype=np.float64,
            ).reshape(-1, 3)
        }
    if stage_name == "vertices":
        return {
            "vertex_xyz": np.array(
                [vertex.xyz for vertex in value.vertices],
                dtype=np.float64,
            ).reshape(-1, 3)
        }
    if stage_name == "edges":
        return {
            "edge_vertex_ids": np.array(
                [
                    [int(edge.start_vertex_id), int(edge.end_vertex_id)]
                    for edge in value.edges
                ],
                dtype=np.int64,
            ).reshape(-1, 2)
        }
    if stage_name == "region_classification":
        return {
            "block_outer_shell_ids": np.array(
                [int(block.outer_shell_id) for block in value.blocks],
                dtype=np.int64,
            ).reshape(-1)
        }
    return None


def _event_type(status: OperationStatus) -> str:
    if status == OperationStatus.SUCCESS:
        return "completed"
    if status == OperationStatus.FAILED:
        return "failed"
    return "stopped"


class _RunState:
    def __init__(self) -> None:
        self.executed_stages: list[str] = []
        self.diagnostics: list[Diagnostic] = []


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
        self.repair = RepairService(backend, self.normalization)

    # ------------------------------------------------------------------
    # Observability helpers
    # ------------------------------------------------------------------
    @staticmethod
    def _emit(
        context: RunContext,
        stage_name: str,
        event_type: str,
        model_revision: str | None,
        object_counts: Mapping[str, int],
        duration_seconds: float | None,
        diagnostics: tuple[Diagnostic, ...],
    ) -> None:
        context.event_sink.emit(
            _stage_event(
                run_id=context.run_id,
                stage_name=stage_name,
                event_type=event_type,
                model_revision=model_revision,
                object_counts=object_counts,
                duration_seconds=duration_seconds,
                diagnostic_codes=tuple(d.code for d in diagnostics),
            )
        )

    @staticmethod
    def _checkpoint(
        context: RunContext,
        stage_name: str,
        status: OperationStatus,
        model_revision: str | None,
        object_counts: Mapping[str, int],
        diagnostics: tuple[Diagnostic, ...],
        *,
        arrays: Mapping[str, np.ndarray] | None = None,
        artifact_refs: tuple[str, ...] = (),
    ) -> str | None:
        if not context.config.save_checkpoints:
            return None
        array_ref = None
        array_keys: list[str] = []
        if arrays:
            array_ref = context.artifact_store.write_arrays(
                f"checkpoints/{stage_name}.npz",
                arrays,
            )
            array_keys = sorted(arrays)
        payload = {
            "stage_name": stage_name,
            "status": status,
            "model_revision": model_revision,
            "config_ref": "manifest.json",
            "object_counts": dict(object_counts),
            "array_ref": array_ref,
            "array_keys": array_keys,
            "artifact_refs": list(artifact_refs),
            "diagnostics": [
                {
                    "code": diagnostic.code,
                    "severity": diagnostic.severity.value,
                    "stage": diagnostic.stage,
                    "message": diagnostic.message,
                }
                for diagnostic in diagnostics
            ],
        }
        return context.artifact_store.write_json(
            f"checkpoints/{stage_name}.json",
            payload,
        )

    def _run_stage(
        self,
        state: _RunState,
        context: RunContext,
        stage_name: str,
        call: Callable[[], OperationResult],
        model_revision: str | None,
    ) -> OperationResult:
        if context.cancellation.is_cancelled:
            diagnostics = (
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="pipeline",
                    message=f"Execution was cancelled before stage '{stage_name}'",
                ),
            )
            self._emit(
                context, stage_name, "stopped", model_revision, {}, None, diagnostics
            )
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=diagnostics,
            )

        state.executed_stages.append(stage_name)
        self._emit(context, stage_name, "started", model_revision, {}, None, ())
        started = time.perf_counter()
        result = call()
        duration = max(0.0, time.perf_counter() - started)

        if result.is_success and result.value is None:
            result = OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=tuple(result.diagnostics)
                + (
                    Diagnostic(
                        code="INTERNAL_EXECUTION_ERROR",
                        severity=Severity.ERROR,
                        stage=f"pipeline.{stage_name}",
                        message=f"Stage '{stage_name}' returned success without a value",
                    ),
                ),
            )

        revision = getattr(result.value, "model_revision", None) or model_revision
        counts = _object_counts(result.value)
        self._emit(
            context,
            stage_name,
            _event_type(result.status),
            revision,
            counts,
            duration,
            tuple(result.diagnostics),
        )
        if result.is_success:
            state.diagnostics.extend(result.diagnostics)
            self._checkpoint(
                context,
                stage_name,
                result.status,
                revision,
                counts,
                tuple(result.diagnostics),
                arrays=_checkpoint_arrays(stage_name, result.value),
            )
        return result

    def _stop(
        self,
        state: _RunState,
        context: RunContext,
        stage_name: str,
        status: OperationStatus,
        diagnostics: tuple[Diagnostic, ...],
        *,
        working_model=None,
        candidate_system=None,
        verification_report_ref: str | None = None,
    ) -> ReconstructionRunResult:
        revision = (
            candidate_system.model_revision
            if candidate_system is not None
            else (
                working_model.model_revision
                if working_model is not None
                else None
            )
        )
        self._checkpoint(
            context,
            stage_name,
            status,
            revision,
            {},
            tuple(diagnostics),
            artifact_refs=(
                (verification_report_ref,) if verification_report_ref else ()
            ),
        )
        result = ReconstructionRunResult(
            status=status,
            working_model=working_model,
            candidate_system=candidate_system,
            validated_system=None,
            diagnostics=tuple(state.diagnostics) + tuple(diagnostics),
            verification_report_ref=verification_report_ref,
            run_manifest_ref="manifest.json",
        )
        write_run_manifest(
            result,
            context,
            backend_capabilities=self.backend.capabilities,
            executed_stages=tuple(state.executed_stages),
            repair_history_ref=None,
        )
        return result

    # ------------------------------------------------------------------
    # Stage adapters
    # ------------------------------------------------------------------
    @staticmethod
    def _config_stage(context: RunContext) -> OperationResult:
        diagnostics = validate_config(context.config)
        if diagnostics:
            return OperationResult.stop(OperationStatus.FAILED, diagnostics=diagnostics)
        return OperationResult.ok(context.config)

    def _capabilities_stage(self, context: RunContext) -> OperationResult:
        diagnostics = validate_capabilities(
            context.config.requested_capabilities,
            self.backend.capabilities,
        )
        if context.config.repair_policy.enabled:
            diagnostics = diagnostics + (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="pipeline.capabilities",
                    message="Automated repair is not implemented in P0",
                ),
            )
        if diagnostics:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=diagnostics,
            )
        return OperationResult.ok(self.backend.capabilities)

    @staticmethod
    def _input_stage(source: SourceModel, context: RunContext) -> OperationResult:
        check = check_source_model(source, context)
        if check.status == CheckStatus.PASS:
            return OperationResult(
                status=OperationStatus.SUCCESS,
                value=check,
                diagnostics=tuple(check.diagnostics),
            )
        if check.status == CheckStatus.FAIL:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=tuple(check.diagnostics),
            )
        if check.status == CheckStatus.INDETERMINATE:
            unsupported = any(
                diagnostic.code.startswith("UNSUPPORTED")
                for diagnostic in check.diagnostics
            )
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED if unsupported else OperationStatus.UNCERTAIN,
                diagnostics=tuple(check.diagnostics),
            )
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=tuple(check.diagnostics)
            + (
                Diagnostic(
                    code="INTERNAL_EXECUTION_ERROR",
                    severity=Severity.ERROR,
                    stage="pipeline.input_check",
                    message="Input check returned NOT_RUN",
                ),
            ),
        )

    # ------------------------------------------------------------------
    # Standard pipeline A..R
    # ------------------------------------------------------------------
    def run(
        self,
        source: SourceModel,
        context: RunContext,
    ) -> ReconstructionRunResult:
        state = _RunState()

        def stop(stage: str, res: OperationResult, **kwargs) -> ReconstructionRunResult:
            return self._stop(
                state, context, stage, res.status, tuple(res.diagnostics), **kwargs
            )

        # A. configuration
        res = self._run_stage(
            state, context, "config", lambda: self._config_stage(context), None
        )
        if not res.is_success:
            return stop("config", res)

        # B. backend capabilities
        res = self._run_stage(
            state,
            context,
            "capabilities",
            lambda: self._capabilities_stage(context),
            None,
        )
        if not res.is_success:
            return stop("capabilities", res)

        # C. input checks
        res = self._run_stage(
            state,
            context,
            "input_check",
            lambda: self._input_stage(source, context),
            None,
        )
        if not res.is_success:
            return stop("input_check", res)
        input_check = res.value

        # D. working model
        res = self._run_stage(
            state,
            context,
            "normalization",
            lambda: self.normalization.prepare(
                source,
                context.config.normalization_policy,
                context,
            ),
            None,
        )
        if not res.is_success:
            return stop("normalization", res)
        working = res.value
        revision = working.model_revision

        # E. finite surface intersections
        intersections = self._run_stage(
            state,
            context,
            "surface_intersections",
            lambda: self.surface_intersections.build(working, context=context),
            revision,
        )
        if not intersections.is_success:
            return stop("surface_intersections", intersections, working_model=working)

        # F. trace network
        trace_network = self._run_stage(
            state,
            context,
            "trace_network",
            lambda: self.trace_network.build(
                working,
                intersections.value,
                context=context,
            ),
            revision,
        )
        if not trace_network.is_success:
            return stop("trace_network", trace_network, working_model=working)

        # G. vertices
        vertices = self._run_stage(
            state,
            context,
            "vertices",
            lambda: self.vertices.build(trace_network.value, working, context),
            revision,
        )
        if not vertices.is_success:
            return stop("vertices", vertices, working_model=working)

        # H. directed edges
        edges = self._run_stage(
            state,
            context,
            "edges",
            lambda: self.edges.build(trace_network.value, vertices.value, context),
            revision,
        )
        if not edges.is_success:
            return stop("edges", edges, working_model=working)

        # I. dead-end cleanup
        edge_view = self._run_stage(
            state,
            context,
            "edge_cleanup",
            lambda: self.edge_cleanup.build_active_view(edges.value, context),
            revision,
        )
        if not edge_view.is_success:
            return stop("edge_cleanup", edge_view, working_model=working)

        # J. face tracing
        arrangement = self._run_stage(
            state,
            context,
            "face_tracing",
            lambda: self.face_tracer.trace(edge_view.value, working, context),
            revision,
        )
        if not arrangement.is_success:
            return stop("face_tracing", arrangement, working_model=working)

        # K. face cleanup
        face_cleanup = self._run_stage(
            state,
            context,
            "face_cleanup",
            lambda: self.face_cleanup.classify(arrangement.value, context),
            revision,
        )
        if not face_cleanup.is_success:
            return stop("face_cleanup", face_cleanup, working_model=working)

        # L. shell tracing
        shells = self._run_stage(
            state,
            context,
            "block_tracing",
            lambda: self.block_tracer.trace_shells(
                face_cleanup.value, working, context
            ),
            revision,
        )
        if not shells.is_success:
            return stop("block_tracing", shells, working_model=working)

        # M. shell grouping
        grouping = self._run_stage(
            state,
            context,
            "shell_grouping",
            lambda: self.shell_grouper.group(
                shells.value, arrangement.value, working, context
            ),
            revision,
        )
        if not grouping.is_success:
            return stop("shell_grouping", grouping, working_model=working)

        # N. region classification
        candidate = self._run_stage(
            state,
            context,
            "region_classification",
            lambda: self.region_classifier.classify(
                grouping.value, arrangement.value, working, context
            ),
            revision,
        )
        if not candidate.is_success:
            return stop("region_classification", candidate, working_model=working)
        candidate_system = candidate.value

        # O. shared interfaces
        interfaces = self._run_stage(
            state,
            context,
            "interfaces",
            lambda: self.interfaces.build(candidate_system, working, context),
            revision,
        )
        if not interfaces.is_success:
            return stop(
                "interfaces",
                interfaces,
                working_model=working,
                candidate_system=candidate_system,
            )

        # P. independent verification
        verification = self._run_stage(
            state,
            context,
            "verification",
            lambda: OperationResult.ok(
                self.verification.verify(
                    candidate_system,
                    interfaces.value,
                    working,
                    context.config.verification_profile,
                    context,
                    source_model=source,
                    input_check_result=input_check,
                )
            ),
            revision,
        )
        if not verification.is_success:
            return stop(
                "verification",
                verification,
                working_model=working,
                candidate_system=candidate_system,
            )
        report = verification.value

        # Q. approval
        approval = self._run_stage(
            state,
            context,
            "approval",
            lambda: self.verification.approve(
                candidate_system,
                interfaces.value,
                report,
                context,
            ),
            revision,
        )
        if not approval.is_success:
            report_ref = write_verification_summary(report, context)
            return stop(
                "approval",
                approval,
                working_model=working,
                candidate_system=candidate_system,
                verification_report_ref=report_ref,
            )

        # R. report and result persistence
        result = ReconstructionRunResult(
            status=OperationStatus.SUCCESS,
            working_model=working,
            candidate_system=candidate_system,
            validated_system=approval.value,
            diagnostics=tuple(state.diagnostics),
            verification_report_ref=approval.value.verification_report_ref,
            run_manifest_ref="manifest.json",
        )
        write_run_manifest(
            result,
            context,
            backend_capabilities=self.backend.capabilities,
            executed_stages=tuple(state.executed_stages),
            repair_history_ref=None,
        )
        return result
