"""Edge and dead-end cleanup."""

from collections import deque

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import EdgeId, SurfaceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import DirectedEdge, EdgeNetwork, SurfaceEdgeView


class EdgeCleanupService:
    def build_active_view(
        self,
        network: EdgeNetwork,
        context: RunContext | None = None,
    ) -> OperationResult[SurfaceEdgeView]:
        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="reconstruction.edge_cleanup",
                        message="Edge cleanup cancelled",
                    ),
                ),
            )

        edges_by_surface: dict[int, list[DirectedEdge]] = {}
        for edge in network.edges:
            for surface_id in edge.incident_surface_ids:
                edges_by_surface.setdefault(int(surface_id), []).append(edge)

        active_by_surface: dict[SurfaceId, tuple[EdgeId, ...]] = {}
        excluded_by_surface: dict[SurfaceId, tuple[EdgeId, ...]] = {}

        for surface_id_int in sorted(edges_by_surface):
            if context is not None and context.cancellation.is_cancelled:
                return OperationResult.stop(
                    OperationStatus.CANCELLED,
                    diagnostics=(
                        Diagnostic(
                            code="CANCELLED",
                            severity=Severity.WARNING,
                            stage="reconstruction.edge_cleanup",
                            message="Edge cleanup cancelled",
                        ),
                    ),
                )

            surface_edges = edges_by_surface[surface_id_int]
            pair_edges: dict[tuple[int, int], list[EdgeId]] = {}
            adjacency: dict[int, set[int]] = {}
            all_edge_ids: set[EdgeId] = set()

            for edge in surface_edges:
                all_edge_ids.add(edge.edge_id)
                u = int(edge.start_vertex_id)
                v = int(edge.end_vertex_id)
                pair = (u, v) if u < v else (v, u)
                pair_edges.setdefault(pair, []).append(edge.edge_id)
                adjacency.setdefault(u, set()).add(v)
                adjacency.setdefault(v, set()).add(u)

            excluded_set: set[EdgeId] = set()
            queue: deque[int] = deque(
                vertex_id
                for vertex_id, neighbours in adjacency.items()
                if len(neighbours) <= 1
            )
            while queue:
                vertex_id = queue.popleft()
                neighbours = adjacency.get(vertex_id)
                if not neighbours or len(neighbours) > 1:
                    continue
                neighbour = next(iter(neighbours))
                pair = (
                    (vertex_id, neighbour)
                    if vertex_id < neighbour
                    else (neighbour, vertex_id)
                )
                excluded_set.update(pair_edges.get(pair, ()))
                adjacency[vertex_id].discard(neighbour)
                adjacency[neighbour].discard(vertex_id)
                if len(adjacency[neighbour]) == 1:
                    queue.append(neighbour)

            active_set = all_edge_ids - excluded_set
            sid = SurfaceId(surface_id_int)
            active_by_surface[sid] = tuple(sorted(active_set))
            excluded_by_surface[sid] = tuple(sorted(excluded_set))

        return OperationResult.ok(
            SurfaceEdgeView(
                network=network,
                active_edge_ids_by_surface=active_by_surface,
                excluded_edge_ids_by_surface=excluded_by_surface,
            )
        )
