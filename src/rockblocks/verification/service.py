"""Verification service."""

from collections.abc import Sequence

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import (
    CandidateBlockSystem,
    SharedInterface,
    ValidatedBlockSystem,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, OperationStatus, Severity
from rockblocks.domain.results import OperationResult
from rockblocks.domain.verification import (
    CheckResult,
    VerificationProfile,
    VerificationReport,
)
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.verification.block_checks import (
    check_block_connectedness,
    check_block_volumes,
    check_shell_orientation,
)
from rockblocks.verification.geometry_checks import (
    check_geometric_incidence,
    check_self_intersections,
)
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


class VerificationService:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def verify(
        self,
        system: CandidateBlockSystem,
        interfaces: Sequence[SharedInterface],
        working: WorkingModel,
        profile: VerificationProfile,
        context: RunContext,
    ) -> VerificationReport:
        diagnostics: list[Diagnostic] = []
        checks: list[CheckResult] = []
        if system.model_revision != working.model_revision:
            diagnostics.append(
                Diagnostic(
                    code="REVISION_MISMATCH",
                    severity=Severity.ERROR,
                    stage="verification.service",
                    message="Candidate and working revisions differ",
                )
            )

        callbacks = {
            "geometry.incidence": lambda: check_geometric_incidence(
                system, working, context, backend=self.backend
            ),
            "geometry.self_intersections": lambda: check_self_intersections(
                system, context, backend=self.backend
            ),
            "topology.edge_reversals": lambda: check_edge_reversals(
                system.arrangement.network
            ),
            "topology.shell_closure": lambda: check_shell_closure(system),
            "topology.vertex_neighborhoods": lambda: check_vertex_neighborhoods(
                system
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
                system, working, context, backend=self.backend
            ),
            "system.volume_balance": lambda: check_volume_balance(
                system, working, context, backend=self.backend
            ),
            "system.interface_consistency": lambda: check_interface_consistency(
                system, interfaces, working, context
            ),
        }

        known_check_ids = set(callbacks) | {"input.source_model"}
        for check_id in profile.required_check_ids:
            callback = callbacks.get(check_id)
            if callback is None:
                status = (
                    CheckStatus.NOT_RUN
                    if check_id in known_check_ids
                    else CheckStatus.INDETERMINATE
                )
                message = (
                    "This check is registered but requires a separate source-model input"
                    if check_id == "input.source_model"
                    else "Verification profile references an unknown check ID"
                )
                checks.append(
                    CheckResult(
                        check_id=check_id,
                        status=status,
                        method="verification profile lookup",
                        diagnostics=(
                            Diagnostic(
                                code="INCOMPLETE_VERIFICATION",
                                severity=Severity.ERROR,
                                stage="verification.service",
                                message=message,
                            ),
                        ),
                    )
                )
                continue
            checks.append(callback())

        if diagnostics:
            checks.append(
                CheckResult(
                    check_id="system.revision_consistency",
                    status=CheckStatus.FAIL,
                    method="candidate and working revision comparison",
                    diagnostics=tuple(diagnostics),
                )
            )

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
        checks_by_id = {
            check.check_id: check
            for check in report.checks
        }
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

        payload = {
            "profile_id": report.profile_id,
            "model_revision": report.model_revision,
            "checks": [
                {
                    "check_id": check.check_id,
                    "status": check.status.value,
                    "method": check.method,
                }
                for check in report.checks
            ],
        }
        report_ref = context.artifact_store.write_json(
            "verification_report.json",
            payload,
        )
        return OperationResult.ok(
            ValidatedBlockSystem(
                candidate_system=system,
                interfaces=tuple(interfaces),
                verification_report_ref=report_ref,
                verification_profile_id=report.profile_id,
            )
        )
