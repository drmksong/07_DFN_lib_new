"""Excavation-candidate reconstruction helpers."""

from collections import Counter
from dataclasses import replace

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import FaceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FacePatch


class ExcavationCandidateReconstructor:
    """Remove stale face references from an excavation candidate system."""

    def reconstruct(
        self,
        candidate: CandidateBlockSystem,
        context: RunContext | None = None,
    ) -> OperationResult[CandidateBlockSystem]:
        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="reconstruction.excavation",
                        message="Excavation candidate reconstruction cancelled",
                    ),
                ),
            )
        if candidate is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_CONFIGURATION",
                        severity=Severity.ERROR,
                        stage="reconstruction.excavation",
                        message="Excavation candidate must not be None",
                    ),
                ),
            )

        used_face_ids: set[FaceId] = set()
        shells_by_id = {shell.shell_id: shell for shell in candidate.shells}
        for block in candidate.blocks:
            shell_ids = (block.outer_shell_id, *block.cavity_shell_ids)
            for shell_id in shell_ids:
                shell = shells_by_id.get(shell_id)
                if shell is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="reconstruction.excavation",
                                message=f"Candidate block references unknown shell {shell_id}",
                            ),
                        ),
                    )
                used_face_ids.update(face_use.face_id for face_use in shell.face_uses)

        faces_by_id = {
            face.face_id: face
            for face in candidate.arrangement.faces
        }
        unknown_face_ids = sorted(
            (int(face_id) for face_id in used_face_ids if face_id not in faces_by_id),
        )
        if unknown_face_ids:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="reconstruction.excavation",
                        message=(
                            "Candidate shells reference unknown face IDs: "
                            f"{unknown_face_ids}"
                        ),
                    ),
                ),
            )

        active_faces: tuple[FacePatch, ...] = tuple(
            face
            for face in candidate.arrangement.faces
            if face.face_id in used_face_ids
        )
        if not candidate.blocks:
            active_faces = ()

        used_shell_ids = {
            shell_id
            for block in candidate.blocks
            for shell_id in (
                block.outer_shell_id,
                *block.cavity_shell_ids,
            )
        }
        if candidate.blocks:
            cleaned_shells = tuple(
                replace(
                    shell,
                    face_uses=tuple(
                        face_use
                        for face_use in shell.face_uses
                        if face_use.face_id in used_face_ids
                    ),
                )
                for shell in candidate.shells
                if shell.shell_id in used_shell_ids
            )
        else:
            cleaned_shells = ()
        cleaned_arrangement = replace(
            candidate.arrangement,
            faces=active_faces,
            model_revision=candidate.model_revision,
        )
        cleaned_candidate = CandidateBlockSystem(
            arrangement=cleaned_arrangement,
            shells=cleaned_shells,
            blocks=candidate.blocks,
            model_revision=candidate.model_revision,
        )
        if not candidate.blocks:
            return OperationResult.ok(cleaned_candidate)

        face_use_counts = Counter(
            face_use.face_id
            for shell in cleaned_shells
            for face_use in shell.face_uses
        )
        duplicate_ids = sorted(
            int(face_id)
            for face_id, count in face_use_counts.items()
            if count > 2
        )
        if duplicate_ids:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="reconstruction.excavation",
                        message=(
                            "Candidate face patches are used by more than two blocks: "
                            f"{duplicate_ids}"
                        ),
                    ),
                ),
            )
        return OperationResult.ok(cleaned_candidate)


def reconstruct_excavation_candidate(
    candidate: CandidateBlockSystem,
    context: RunContext | None = None,
) -> OperationResult[CandidateBlockSystem]:
    return ExcavationCandidateReconstructor().reconstruct(candidate, context)
