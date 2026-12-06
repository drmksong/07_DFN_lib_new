"""Face cleanup."""

from dataclasses import dataclass

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import FaceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement


@dataclass(frozen=True, slots=True)
class FaceCleanupResult:
    arrangement: FaceArrangement
    active_face_ids: tuple[FaceId, ...]
    excluded_face_ids: tuple[FaceId, ...]
    unresolved_face_ids: tuple[FaceId, ...]


class FaceCleanupService:
    def classify(
        self,
        arrangement: FaceArrangement,
        context: RunContext | None = None,
    ) -> OperationResult[FaceCleanupResult]:
        del context
        active = {
            int(face.face_id): face
            for face in arrangement.faces
        }
        excluded: set[int] = set()

        while True:
            excluded_in_pass: set[int] = set()
            loop_edge_sets = {
                face_id: {
                    int(edge_id)
                    for edge_id in face.outer_loop.edge_ids
                }
                for face_id, face in active.items()
                if face_id not in excluded
            }

            edge_pair_by_edge_id = {
                int(edge.edge_id): frozenset(
                    (int(edge.start_vertex_id), int(edge.end_vertex_id))
                )
                for edge in arrangement.network.edges
            }
            pairs_by_face = {
                face_id: {
                    edge_pair_by_edge_id[edge_id]
                    for edge_id in face_edge_ids
                    if edge_id in edge_pair_by_edge_id
                }
                for face_id, face_edge_ids in loop_edge_sets.items()
            }

            for face_id, face_edge_ids in loop_edge_sets.items():
                if len(face_edge_ids) < 3:
                    excluded_in_pass.add(face_id)
                    continue

                all_edges_shared = True
                for pair in pairs_by_face[face_id]:
                    shared = False
                    for other_id, other_pairs in pairs_by_face.items():
                        if other_id == face_id:
                            continue
                        if pair in other_pairs:
                            shared = True
                            break
                    if not shared:
                        all_edges_shared = False
                        break
                if not all_edges_shared:
                    excluded_in_pass.add(face_id)
            if not excluded_in_pass:
                break
            excluded |= excluded_in_pass

        unresolved: tuple[FaceId, ...] = ()
        active_ids = tuple(
            FaceId(face_id)
            for face_id in sorted(active)
            if face_id not in excluded
        )
        excluded_ids = tuple(
            FaceId(face_id)
            for face_id in sorted(excluded)
        )

        if not active_ids:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="FACE_TRACE_FAILED",
                        severity=Severity.ERROR,
                        stage="reconstruction.face_cleanup",
                        message="No active face patches remain",
                    ),
                ),
            )

        return OperationResult.ok(
            FaceCleanupResult(
                arrangement=arrangement,
                active_face_ids=active_ids,
                excluded_face_ids=excluded_ids,
                unresolved_face_ids=unresolved,
            )
        )
