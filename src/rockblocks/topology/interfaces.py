"""Shared interface construction."""

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem, RegionSide, SharedInterface
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import BoundaryRole, OperationStatus, Severity
from rockblocks.domain.results import OperationResult
from rockblocks.domain.working import WorkingModel


class InterfaceBuilder:
    def build(
        self,
        system: CandidateBlockSystem,
        working: WorkingModel,
        context: RunContext | None = None,
    ) -> OperationResult[tuple[SharedInterface, ...]]:
        del context
        if system.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="topology.interfaces",
                        message="Candidate system revision differs from working model revision",
                    ),
                ),
            )

        shell_to_block: dict[int, int] = {}
        block_faces: dict[int, list] = {}
        for block in system.blocks:
            shell_to_block[int(block.outer_shell_id)] = int(block.block_id)
            shell = next(
                (shell for shell in system.shells if shell.shell_id == block.outer_shell_id),
                None,
            )
            if shell is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.interfaces",
                            message="Block references an unknown outer shell",
                        ),
                    ),
                )
            for face_use in shell.face_uses:
                block_faces.setdefault(int(face_use.face_id), []).append(
                    (int(block.block_id), face_use.orientation)
                )

        faces = {int(face.face_id): face for face in system.arrangement.faces}
        working_surface_by_id = {
            int(surface.surface_id): surface
            for surface in working.surfaces
        }
        interfaces: list[SharedInterface] = []

        for face_id, face_uses in sorted(block_faces.items()):
            if len(face_uses) == 1:
                block_id, _ = face_uses[0]
                face = faces.get(face_id)
                roles = frozenset((BoundaryRole.ORIGINAL_EXTERIOR,))
                source_ids = ()
                if face is not None:
                    source_ids = face.source.source_ids
                interfaces.append(
                    SharedInterface(
                        face_id=face_id,
                        side_a=RegionSide(
                            block_id=block_id,
                            exterior_region_ref=None,
                        ),
                        side_b=RegionSide(
                            block_id=None,
                            exterior_region_ref="exterior",
                        ),
                        boundary_roles=roles,
                        source_ids=source_ids,
                    )
                )
                continue

            if len(face_uses) == 2:
                (block_a, orientation_a), (block_b, orientation_b) = face_uses
                if orientation_a == orientation_b:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="topology.interfaces",
                                message="Shared face has inconsistent orientations",
                            ),
                        ),
                    )
                face = faces.get(face_id)
                source_ids = face.source.source_ids if face is not None else ()
                interfaces.append(
                    SharedInterface(
                        face_id=face_id,
                        side_a=RegionSide(
                            block_id=block_a,
                            exterior_region_ref=None,
                        ),
                        side_b=RegionSide(
                            block_id=block_b,
                            exterior_region_ref=None,
                        ),
                        boundary_roles=frozenset((BoundaryRole.JOINT_INTERFACE,)),
                        source_ids=source_ids,
                    )
                )
                continue

            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.WARNING,
                        stage="topology.interfaces",
                        message="P0 does not support a face used by more than two blocks",
                    ),
                ),
            )

        return OperationResult.ok(tuple(interfaces))
