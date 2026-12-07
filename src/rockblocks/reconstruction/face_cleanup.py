"""Face cleanup."""

from collections import Counter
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
        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="reconstruction.face_cleanup",
                        message="Face cleanup cancelled",
                    ),
                ),
            )

        edge_pair_by_edge_id = {
            int(edge.edge_id): frozenset(
                (int(edge.start_vertex_id), int(edge.end_vertex_id))
            )
            for edge in arrangement.network.edges
        }

        active = {
            int(face.face_id): face
            for face in arrangement.faces
        }
        pairs_by_face: dict[int, set[frozenset[int]]] = {}
        loop_edge_counts: dict[int, int] = {}
        for face_id, face in active.items():
            pairs: set[frozenset[int]] = set()
            unique_edges = {int(edge_id) for edge_id in face.outer_loop.edge_ids}
            loop_edge_counts[face_id] = len(unique_edges)
            for edge_id in unique_edges:
                pair = edge_pair_by_edge_id.get(edge_id)
                if pair is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="reconstruction.face_cleanup",
                                message=(
                                    f"Face {face_id} references unknown edge "
                                    f"{edge_id}"
                                ),
                            ),
                        ),
                    )
                pairs.add(pair)
            pairs_by_face[face_id] = pairs

        excluded: set[int] = set()
        while True:
            if context is not None and context.cancellation.is_cancelled:
                return OperationResult.stop(
                    OperationStatus.CANCELLED,
                    diagnostics=(
                        Diagnostic(
                            code="CANCELLED",
                            severity=Severity.WARNING,
                            stage="reconstruction.face_cleanup",
                            message="Face cleanup cancelled",
                        ),
                    ),
                )

            active_face_ids = [
                face_id for face_id in active if face_id not in excluded
            ]
            pair_counts = Counter(
                pair
                for face_id in active_face_ids
                for pair in pairs_by_face[face_id]
            )

            excluded_in_pass: set[int] = set()
            for face_id in active_face_ids:
                if loop_edge_counts[face_id] < 3 or any(
                    pair_counts[pair] < 2 for pair in pairs_by_face[face_id]
                ):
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
