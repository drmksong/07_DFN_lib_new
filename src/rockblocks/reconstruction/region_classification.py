"""Rock-region classification."""

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
)
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import BlockId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.domain.blocks import Shell
from rockblocks.reconstruction.shell_grouping import ShellGroupingResult


class RegionClassifier:
    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def classify(
        self,
        grouping: ShellGroupingResult,
        arrangement: FaceArrangement,
        working: WorkingModel,
        context: RunContext,
    ) -> OperationResult[CandidateBlockSystem]:
        del context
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

        blocks: list[BlockCandidate] = []
        seen_face_sets: set[tuple[int, ...]] = set()
        normalized_shells: list[Shell] = []
        for shell_index, shell in enumerate(grouping.shells):
            if grouping.signed_volume_m3_by_shell[shell.shell_id] <= 0.0:
                continue
            normalized_shell = shell
            normalized_shells.append(normalized_shell)
            face_ids = tuple(
                sorted(
                    int(face_use.face_id)
                    for face_use in normalized_shell.face_uses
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
                    block_id=BlockId(shell_index),
                    outer_shell_id=normalized_shell.shell_id,
                    cavity_shell_ids=(),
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
