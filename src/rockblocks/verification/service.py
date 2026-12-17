"""Verification service."""

from collections.abc import Sequence
from time import perf_counter

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import (
    CandidateBlockSystem,
    SharedInterface,
    ValidatedBlockSystem,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, OperationStatus, Severity
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel
from rockblocks.domain.source import SourceSolid
from rockblocks.domain.verification import (
    CheckResult,
    VerificationProfile,
    VerificationReport,
)
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.observability.reporting import write_verification_summary
from rockblocks.verification.block_checks import (
    check_block_connectedness,
    check_block_volumes,
    check_shell_orientation,
)
from rockblocks.verification.geometry_checks import (
    check_geometric_incidence,
    check_self_intersections,
)
from rockblocks.verification.input_checks import check_source_model
from rockblocks.verification.system_checks import (
    check_coverage,
    check_duplicate_blocks,
    check_interface_consistency,
    check_interior_overlaps,
    check_volume_balance,
)
from rockblocks.verification.topology_checks import (
    check_edge_reversals,
    check_shell_closure,
    check_vertex_neighborhoods,
)

_PREREQUISITES: dict[str, tuple[str, ...]] = {
    "topology.shell_closure": ("topology.edge_reversals",),
    "topology.vertex_neighborhoods": (
        "topology.edge_reversals",
        "topology.shell_closure",
    ),
    "block.volumes": ("topology.edge_reversals", "topology.shell_closure"),
    "block.connectedness": (
        "topology.edge_reversals",
        "topology.shell_closure",
        "topology.vertex_neighborhoods",
        "geometry.self_intersections",
    ),
    "block.shell_orientation": (
        "topology.edge_reversals",
        "topology.shell_closure",
        "geometry.self_intersections",
    ),
    "system.duplicate_blocks": (
        "topology.edge_reversals",
        "topology.shell_closure",
    ),
    "system.interior_overlaps": (
        "topology.edge_reversals",
        "topology.shell_closure",
        "geometry.self_intersections",
    ),
    "system.coverage": (
        "geometry.incidence",
        "topology.edge_reversals",
        "topology.shell_closure",
    ),
    "system.volume_balance": (
        "geometry.incidence",
        "topology.edge_reversals",
        "topology.shell_closure",
    ),
    "system.interface_consistency": (
        "topology.edge_reversals",
        "topology.shell_closure",
    ),
}

_REVISION_CHECKING_IDS = frozenset(
    {
        "geometry.incidence",
        "system.coverage",
        "system.volume_balance",
        "system.interface_consistency",
    }
)


class VerificationService:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend
        self.check_timings: dict[str, float] = {}

    def verify(
        self,
        system: CandidateBlockSystem,
        interfaces: Sequence[SharedInterface],
        working: WorkingModel,
        profile: VerificationProfile,
        context: RunContext,
        *,
        source_model: SourceModel | None = None,
        input_check_result: CheckResult | None = None,
        pre_excavation_system: CandidateBlockSystem | None = None,
        excavation_solid: SourceSolid | None = None,
    ) -> VerificationReport:
        checks: list[CheckResult] = []
        executed_results: dict[str, CheckResult] = {}
        self.check_timings = {}
        revision_mismatch = system.model_revision != working.model_revision
        has_revision_check_in_profile = any(
            cid in _REVISION_CHECKING_IDS for cid in profile.required_check_ids
        )

        def _input_check() -> CheckResult:
            if input_check_result is not None:
                return input_check_result
            if source_model is not None:
                return check_source_model(source_model, context)
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.NOT_RUN,
                method="source model input lookup",
                diagnostics=(
                    Diagnostic(
                        code="INCOMPLETE_VERIFICATION",
                        severity=Severity.ERROR,
                        stage="verification.service",
                        message="input.source_model requested without source_model or precomputed CheckResult",
                    ),
                ),
            )

        callbacks = {
            "input.source_model": _input_check,
            "geometry.incidence": lambda: check_geometric_incidence(
                system, working, context, backend=self.backend
            ),
            "geometry.self_intersections": lambda: check_self_intersections(
                system, context, backend=self.backend
            ),
            "topology.edge_reversals": lambda: check_edge_reversals(
                system.arrangement.network
            ),
            "topology.shell_closure": lambda: check_shell_closure(
                system,
                allow_holes=context.config.requested_capabilities.faces_with_holes,
                allow_pinch_edges=(
                    context.config.requested_capabilities.multi_surface_edges
                    or context.config.requested_capabilities.concave_polygons
                    or context.config.requested_capabilities.multiple_shells
                ),
            ),
            "topology.vertex_neighborhoods": lambda: check_vertex_neighborhoods(
                system,
                allow_holes=context.config.requested_capabilities.faces_with_holes,
                allow_pinch_edges=(
                    context.config.requested_capabilities.multi_surface_edges
                    or context.config.requested_capabilities.concave_polygons
                    or context.config.requested_capabilities.multiple_shells
                ),
            ),
            "block.volumes": lambda: check_block_volumes(
                system, context, backend=self.backend
            ),
            "block.connectedness": lambda: check_block_connectedness(
                system, context, backend=self.backend
            ),
            "block.shell_orientation": lambda: check_shell_orientation(
                system, context, backend=self.backend
            ),
            "system.duplicate_blocks": lambda: check_duplicate_blocks(
                system, context, backend=self.backend
            ),
            "system.interior_overlaps": lambda: check_interior_overlaps(
                system, context, backend=self.backend
            ),
            "system.coverage": lambda: check_coverage(
                system,
                working,
                context,
                backend=self.backend,
                pre_excavation_system=pre_excavation_system,
                excavation_solid=excavation_solid,
            ),
            "system.volume_balance": lambda: check_volume_balance(
                system,
                working,
                context,
                backend=self.backend,
                pre_excavation_system=pre_excavation_system,
                excavation_solid=excavation_solid,
            ),
            "system.interface_consistency": lambda: check_interface_consistency(
                system, interfaces, working, context
            ),
        }

        for index, check_id in enumerate(profile.required_check_ids):
            callback = callbacks.get(check_id)
            if callback is None:
                res = CheckResult(
                    check_id=check_id,
                    status=CheckStatus.FAIL,
                    method="verification profile lookup",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_CONFIGURATION",
                            severity=Severity.ERROR,
                            stage="verification.service",
                            message=f"Verification profile references unknown check ID: {check_id}",
                        ),
                    ),
                )
                checks.append(res)
                executed_results[check_id] = res
                continue

            if revision_mismatch and not has_revision_check_in_profile and index == 0:
                res = CheckResult(
                    check_id=check_id,
                    status=CheckStatus.FAIL,
                    method="candidate and working revision comparison",
                    diagnostics=(
                        Diagnostic(
                            code="REVISION_MISMATCH",
                            severity=Severity.ERROR,
                            stage="verification.service",
                            message="Candidate and working revisions differ",
                        ),
                    ),
                )
                checks.append(res)
                executed_results[check_id] = res
                continue

            failed_prereqs = [
                prereq_id
                for prereq_id in _PREREQUISITES.get(check_id, ())
                if prereq_id in executed_results
                and executed_results[prereq_id].status != CheckStatus.PASS
            ]
            if failed_prereqs:
                res = CheckResult(
                    check_id=check_id,
                    status=CheckStatus.NOT_RUN,
                    method="prerequisite gating",
                    diagnostics=(
                        Diagnostic(
                            code="INCOMPLETE_VERIFICATION",
                            severity=Severity.WARNING,
                            stage="verification.service",
                            message=(
                                f"Skipped because prerequisite check(s) did not pass: "
                                f"{', '.join(failed_prereqs)}"
                            ),
                        ),
                    ),
                )
                checks.append(res)
                executed_results[check_id] = res
                continue

            started = perf_counter()
            res = callback()
            self.check_timings[check_id] = perf_counter() - started
            checks.append(res)
            executed_results[check_id] = res

        return VerificationReport(
            profile_id=profile.profile_id,
            model_revision=system.model_revision,
            checks=tuple(checks),
        )

    def approve(
        self,
        system: CandidateBlockSystem,
        interfaces: Sequence[SharedInterface],
        report: VerificationReport,
        context: RunContext,
    ) -> OperationResult[ValidatedBlockSystem]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="verification.service",
                        message="Verification approval cancelled",
                    ),
                ),
            )
        if report.model_revision != system.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="verification.service",
                        message="Verification report and candidate revisions differ",
                    ),
                ),
            )
        if report.profile_id != context.config.verification_profile.profile_id:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INCOMPLETE_VERIFICATION",
                        severity=Severity.ERROR,
                        stage="verification.service",
                        message="Verification report uses another profile",
                    ),
                ),
            )

        required_ids = tuple(
            context.config.verification_profile.required_check_ids
        )
        checks_by_id: dict[str, CheckResult] = {}
        for check in report.checks:
            if check.check_id in checks_by_id:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INCOMPLETE_VERIFICATION",
                            severity=Severity.ERROR,
                            stage="verification.service",
                            message=f"Verification report contains duplicate check ID: {check.check_id}",
                        ),
                    ),
                )
            checks_by_id[check.check_id] = check

        if set(required_ids) != set(checks_by_id):
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INCOMPLETE_VERIFICATION",
                        severity=Severity.ERROR,
                        stage="verification.service",
                        message="Verification report does not exactly match required checks",
                    ),
                ),
            )
        if any(
            checks_by_id[check_id].status != CheckStatus.PASS
            for check_id in required_ids
        ):
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=tuple(
                    diagnostic
                    for check in report.checks
                    for diagnostic in check.diagnostics
                )
                + (
                    Diagnostic(
                        code="INCOMPLETE_VERIFICATION",
                        severity=Severity.ERROR,
                        stage="verification.service",
                        message="Every required verification check must PASS",
                    ),
                ),
            )

        face_ids = {face.face_id for face in system.arrangement.faces}
        block_ids = {block.block_id for block in system.blocks}
        seen_iface_faces = set()
        for iface in interfaces:
            if iface.face_id in seen_iface_faces or iface.face_id not in face_ids:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.service",
                            message="Approved interfaces contain unknown or duplicate face IDs",
                        ),
                    ),
                )
            seen_iface_faces.add(iface.face_id)
            for side in (iface.side_a, iface.side_b):
                if side.block_id is not None and side.block_id not in block_ids:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="verification.service",
                                message="Approved interface references an unknown block ID",
                            ),
                        ),
                    )
        if "system.interface_consistency" in checks_by_id:
            shells_by_id = {shell.shell_id: shell for shell in system.shells}
            used_face_ids = {
                face_use.face_id
                for block in system.blocks
                for shell_id in (block.outer_shell_id, *block.cavity_shell_ids)
                for shell in (shells_by_id.get(shell_id),)
                if shell is not None
                for face_use in shell.face_uses
            }
            if seen_iface_faces != used_face_ids:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.service",
                            message="Approved interfaces do not match candidate block shell faces",
                        ),
                    ),
                )

        report_ref = write_verification_summary(report, context)
        return OperationResult.ok(
            ValidatedBlockSystem(
                candidate_system=system,
                interfaces=tuple(interfaces),
                verification_report_ref=report_ref,
                verification_profile_id=report.profile_id,
            )
        )
