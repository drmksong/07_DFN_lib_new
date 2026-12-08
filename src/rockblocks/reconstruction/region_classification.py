"""Rock-region classification."""

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    Shell,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import BlockId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.reconstruction.shell_grouping import ShellGroupingResult


class RegionClassifier:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def classify(
        self,
        grouping: ShellGroupingResult,
        arrangement: FaceArrangement,
        working: WorkingModel,
        context: RunContext | None = None,
    ) -> OperationResult[CandidateBlockSystem]:
        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="reconstruction.region_classification",
                        message="Region classification cancelled",
                    ),
                ),
            )
        if grouping.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="reconstruction.region_classification",
                        message="Shell grouping and working model revisions differ",
                    ),
                ),
            )
        if arrangement.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="reconstruction.region_classification",
                        message="Face arrangement and working model revisions differ",
                    ),
                ),
            )

        allow_multiple = (
            context is not None
            and context.config.requested_capabilities.multiple_shells
        )
        shell_by_id = {shell.shell_id: shell for shell in grouping.shells}
        blocks: list[BlockCandidate] = []
        seen_face_sets: set[tuple[int, ...]] = set()
        included_shell_ids: set = set()
        normalized_shells: list[Shell] = []
        for shell in grouping.shells:
            volume = grouping.signed_volume_m3_by_shell.get(shell.shell_id)
            if volume is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="reconstruction.region_classification",
                            message=(
                                "Missing signed volume entry for shell "
                                f"{int(shell.shell_id)}"
                            ),
                        ),
                    ),
                )
            contained_ids = grouping.contained_shell_ids_by_shell.get(
                shell.shell_id, ()
            )
            if contained_ids and not allow_multiple:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_MULTIPLE_SHELLS",
                            severity=Severity.WARNING,
                            stage="reconstruction.region_classification",
                            message="P0 does not support cavity or multiple-shell blocks",
                        ),
                    ),
                )
            if volume <= 0.0:
                continue

            direct_cavities = ()
            if allow_multiple and contained_ids:
                nested_positive_contained = {
                    grandchild_id
                    for mid_id in contained_ids
                    if (grouping.signed_volume_m3_by_shell.get(mid_id) or 0.0) > 0.0
                    for grandchild_id in grouping.contained_shell_ids_by_shell.get(mid_id, ())
                }
                direct_cavities = tuple(
                    sorted(
                        (
                            cav_id
                            for cav_id in contained_ids
                            if (grouping.signed_volume_m3_by_shell.get(cav_id) or 0.0) < 0.0
                            and cav_id not in nested_positive_contained
                        ),
                        key=int,
                    )
                )

            if shell.shell_id not in included_shell_ids:
                normalized_shells.append(shell)
                included_shell_ids.add(shell.shell_id)
            for cav_id in direct_cavities:
                if cav_id not in included_shell_ids and cav_id in shell_by_id:
                    normalized_shells.append(shell_by_id[cav_id])
                    included_shell_ids.add(cav_id)

            face_ids = tuple(
                sorted(
                    int(face_use.face_id)
                    for face_use in shell.face_uses
                )
            )
            if face_ids in seen_face_sets:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="reconstruction.region_classification",
                            message="Duplicate block candidate shell detected",
                        ),
                    ),
                )
            seen_face_sets.add(face_ids)
            blocks.append(
                BlockCandidate(
                    block_id=BlockId(len(blocks)),
                    outer_shell_id=shell.shell_id,
                    cavity_shell_ids=direct_cavities,
                )
            )

        if not blocks:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="UNCOVERED_REGION",
                        severity=Severity.ERROR,
                        stage="reconstruction.region_classification",
                        message="No rock-interior shell candidate was classified",
                    ),
                ),
            )

        return OperationResult.ok(
            CandidateBlockSystem(
                arrangement=arrangement,
                shells=tuple(normalized_shells),
                blocks=tuple(blocks),
                model_revision=working.model_revision,
            )
        )
