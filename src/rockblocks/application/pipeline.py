"""Block reconstruction pipeline."""

from __future__ import annotations

import sys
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
        self.repair_history: list[dict[str, object]] = []
        self.repair_history_ref: str | None = None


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
        print(f"[reconstruct] {stage_name} ...", file=sys.stderr, flush=True)
        started = time.perf_counter()
        result = call()
        duration = max(0.0, time.perf_counter() - started)
        print(
            f"[reconstruct] {stage_name} -> {result.status.value} ({duration:.2f}s)",
            file=sys.stderr,
            flush=True,
        )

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
            repair_history_ref=state.repair_history_ref,
        )
        return result

    @staticmethod
    def _write_repair_history(state: _RunState, context: RunContext) -> str | None:
        if not state.repair_history:
            return None
        ref = context.artifact_store.write_json(
            "repair_history.json",
            {
                "run_id": context.run_id,
                "entries": state.repair_history,
            },
        )
        state.repair_history_ref = ref
        return ref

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
        p1_profile_requested = (
            context.config.normalization_policy.allow_origin_shift
            or context.config.requested_capabilities.coplanar_overlaps
            or context.config.requested_capabilities.multi_surface_vertices
            or context.config.requested_capabilities.multi_surface_edges
        )
        if context.config.repair_policy.enabled and not p1_profile_requested:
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

        attempt = 0
        previous_failure_signature: tuple[str, tuple[str, ...]] | None = None
        pre_repair_block_count: int | None = None

        while True:
            failed_stage: str | None = None
            failed_result: OperationResult | None = None
            candidate_system = None
            verification_report_ref: str | None = None
            report = None

            # E. finite surface intersections
            intersections = self._run_stage(
                state,
                context,
                "surface_intersections",
                lambda: self.surface_intersections.build(working, context=context),
                revision,
            )
            if not intersections.is_success:
                failed_stage, failed_result = "surface_intersections", intersections

            # F. trace network
            if failed_result is None:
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
                    failed_stage, failed_result = "trace_network", trace_network

            # G. vertices
            if failed_result is None:
                vertices = self._run_stage(
                    state,
                    context,
                    "vertices",
                    lambda: self.vertices.build(trace_network.value, working, context),
                    revision,
                )
                if not vertices.is_success:
                    failed_stage, failed_result = "vertices", vertices

            # H. directed edges
            if failed_result is None:
                edges = self._run_stage(
                    state,
                    context,
                    "edges",
                    lambda: self.edges.build(trace_network.value, vertices.value, context),
                    revision,
                )
                if not edges.is_success:
                    failed_stage, failed_result = "edges", edges

            # I. dead-end cleanup
            if failed_result is None:
                edge_view = self._run_stage(
                    state,
                    context,
                    "edge_cleanup",
                    lambda: self.edge_cleanup.build_active_view(edges.value, context),
                    revision,
                )
                if not edge_view.is_success:
                    failed_stage, failed_result = "edge_cleanup", edge_view

            # J. face tracing
            if failed_result is None:
                arrangement = self._run_stage(
                    state,
                    context,
                    "face_tracing",
                    lambda: self.face_tracer.trace(edge_view.value, working, context),
                    revision,
                )
                if not arrangement.is_success:
                    failed_stage, failed_result = "face_tracing", arrangement

            # K. face cleanup
            if failed_result is None:
                face_cleanup = self._run_stage(
                    state,
                    context,
                    "face_cleanup",
                    lambda: self.face_cleanup.classify(arrangement.value, context),
                    revision,
                )
                if not face_cleanup.is_success:
                    failed_stage, failed_result = "face_cleanup", face_cleanup

            # L. shell tracing
            if failed_result is None:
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
                    failed_stage, failed_result = "block_tracing", shells

            # M. shell grouping
            if failed_result is None:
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
                    failed_stage, failed_result = "shell_grouping", grouping

            # N. region classification
            if failed_result is None:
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
                    failed_stage, failed_result = "region_classification", candidate
                else:
                    candidate_system = candidate.value
                    if attempt == 0:
                        pre_repair_block_count = len(candidate_system.blocks)
                    elif (
                        pre_repair_block_count is not None
                        and len(candidate_system.blocks) < pre_repair_block_count
                    ):
                        # Post-repair destructive-repair gate (SV-G05)
                        gate_diag = Diagnostic(
                            code="REPAIR_POLICY_VIOLATION",
                            severity=Severity.ERROR,
                            stage="pipeline.repair_gate",
                            message=(
                                f"Repair reduced block count from {pre_repair_block_count} "
                                f"to {len(candidate_system.blocks)}; destructive repair blocked"
                            ),
                        )
                        state.repair_history.append(
                            {
                                "attempt": attempt,
                                "stage": "repair_gate",
                                "applied": False,
                                "status": OperationStatus.FAILED.value,
                                "diagnostics": [gate_diag.code],
                            }
                        )
                        self._write_repair_history(state, context)
                        return stop(
                            "approval",
                            OperationResult.stop(
                                OperationStatus.FAILED, diagnostics=(gate_diag,)
                            ),
                            working_model=working,
                            candidate_system=candidate_system,
                        )

            # O. shared interfaces
            if failed_result is None:
                interfaces = self._run_stage(
                    state,
                    context,
                    "interfaces",
                    lambda: self.interfaces.build(candidate_system, working, context),
                    revision,
                )
                if not interfaces.is_success:
                    failed_stage, failed_result = "interfaces", interfaces

            # P. independent verification
            if failed_result is None:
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
                    failed_stage, failed_result = "verification", verification
                else:
                    report = verification.value

            # Q. approval
            if failed_result is None:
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
                if approval.is_success:
                    self._write_repair_history(state, context)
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
                        repair_history_ref=state.repair_history_ref,
                    )
                    return result

                verification_report_ref = write_verification_summary(report, context)
                failed_stage, failed_result = "approval", approval

            assert failed_stage is not None and failed_result is not None
            if (
                failed_result.status == OperationStatus.CANCELLED
                or not context.config.repair_policy.enabled
            ):
                self._write_repair_history(state, context)
                return stop(
                    failed_stage,
                    failed_result,
                    working_model=working,
                    candidate_system=candidate_system,
                    verification_report_ref=verification_report_ref,
                )

            signature = (
                failed_stage,
                tuple(d.code for d in failed_result.diagnostics),
            )
            if previous_failure_signature == signature:
                repeated_diag = Diagnostic(
                    code="REPAIR_REPEATED_FAILURE",
                    severity=Severity.ERROR,
                    stage="pipeline.repair",
                    message=(
                        "Repair stopped because failure signature repeated at "
                        f"stage '{failed_stage}'"
                    ),
                )
                state.repair_history.append(
                    {
                        "attempt": attempt,
                        "stage": failed_stage,
                        "applied": False,
                        "status": OperationStatus.FAILED.value,
                        "diagnostics": [repeated_diag.code],
                    }
                )
                self._write_repair_history(state, context)
                return stop(
                    failed_stage,
                    OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=tuple(failed_result.diagnostics) + (repeated_diag,),
                    ),
                    working_model=working,
                    candidate_system=candidate_system,
                    verification_report_ref=verification_report_ref,
                )

            if attempt >= context.config.repair_policy.maximum_attempts:
                max_diag = Diagnostic(
                    code="REPAIR_MAX_ATTEMPTS_EXCEEDED",
                    severity=Severity.ERROR,
                    stage="pipeline.repair",
                    message="Repair stopped after reaching maximum_attempts",
                )
                state.repair_history.append(
                    {
                        "attempt": attempt,
                        "stage": failed_stage,
                        "applied": False,
                        "status": failed_result.status.value,
                        "diagnostics": [max_diag.code],
                    }
                )
                self._write_repair_history(state, context)
                return stop(
                    failed_stage,
                    OperationResult.stop(
                        failed_result.status,
                        diagnostics=tuple(failed_result.diagnostics) + (max_diag,),
                    ),
                    working_model=working,
                    candidate_system=candidate_system,
                    verification_report_ref=verification_report_ref,
                )

            propose_res = self.repair.propose(
                working,
                failed_result.diagnostics,
                context.config.repair_policy,
                context,
            )
            if not propose_res.is_success:
                state.repair_history.append(
                    {
                        "attempt": attempt + 1,
                        "stage": failed_stage,
                        "applied": False,
                        "status": propose_res.status.value,
                        "diagnostics": [d.code for d in propose_res.diagnostics],
                    }
                )
                self._write_repair_history(state, context)
                return stop(
                    failed_stage,
                    propose_res,
                    working_model=working,
                    candidate_system=candidate_system,
                    verification_report_ref=verification_report_ref,
                )
            if not propose_res.value:
                state.repair_history.append(
                    {
                        "attempt": attempt + 1,
                        "stage": failed_stage,
                        "applied": False,
                        "status": failed_result.status.value,
                        "diagnostics": [d.code for d in failed_result.diagnostics],
                        "reason": "no_applicable_proposal",
                    }
                )
                self._write_repair_history(state, context)
                return stop(
                    failed_stage,
                    failed_result,
                    working_model=working,
                    candidate_system=candidate_system,
                    verification_report_ref=verification_report_ref,
                )

            proposal = propose_res.value[0]
            apply_res = self.repair.apply(proposal, working, context)
            if not apply_res.is_success or apply_res.value is None:
                state.repair_history.append(
                    {
                        "attempt": attempt + 1,
                        "stage": failed_stage,
                        "proposal_id": proposal.proposal_id,
                        "operation_code": proposal.operation_code,
                        "applied": False,
                        "status": apply_res.status.value,
                        "diagnostics": [d.code for d in apply_res.diagnostics],
                    }
                )
                self._write_repair_history(state, context)
                return stop(
                    "repair",
                    apply_res,
                    working_model=working,
                    candidate_system=candidate_system,
                    verification_report_ref=verification_report_ref,
                )

            state.repair_history.append(
                {
                    "attempt": attempt + 1,
                    "stage": failed_stage,
                    "proposal_id": proposal.proposal_id,
                    "operation_code": proposal.operation_code,
                    "applied": True,
                    "before_revision": working.model_revision,
                    "after_revision": apply_res.value.model_revision,
                    "change_artifact_ref": proposal.change_artifact_ref,
                    "maximum_displacement_m": proposal.maximum_displacement_m,
                }
            )
            state.diagnostics.extend(apply_res.diagnostics)
            working = apply_res.value
            revision = working.model_revision
            previous_failure_signature = signature
            attempt += 1
