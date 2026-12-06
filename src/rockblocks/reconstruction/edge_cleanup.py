"""Edge and dead-end cleanup."""

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import EdgeNetwork, SurfaceEdgeView


class EdgeCleanupService:
    def build_active_view(
        self,
        network: EdgeNetwork,
        context: RunContext | None = None,
    ) -> OperationResult[SurfaceEdgeView]:
        del context
        surface_ids = sorted(
            {
                int(surface_id)
                for edge in network.edges
                for surface_id in edge.incident_surface_ids
            }
        )
        active_by_surface: dict[int, tuple] = {}
        excluded_by_surface: dict[int, tuple] = {}

        for surface_id in surface_ids:
            active = tuple(
                edge.edge_id
                for edge in network.edges
                if surface_id in edge.incident_surface_ids
            )
            active_set = set(active)
            excluded_set: set = set()

            while active_set:
                adjacency: dict[int, set[int]] = {}
                for edge_id in active_set:
                    edge = next(
                        (edge for edge in network.edges if edge.edge_id == edge_id),
                        None,
                    )
                    if edge is None:
                        continue
                    adjacency.setdefault(int(edge.start_vertex_id), set()).add(
                        int(edge.end_vertex_id)
                    )
                    adjacency.setdefault(int(edge.end_vertex_id), set()).add(
                        int(edge.start_vertex_id)
                    )

                dangling_edges = set()
                degree_one_vertices = {
                    vertex_id
                    for vertex_id, neighbours in adjacency.items()
                    if len(neighbours) <= 1
                }
                if not degree_one_vertices:
                    break

                for edge_id in active_set:
                    edge = next(
                        (edge for edge in network.edges if edge.edge_id == edge_id),
                        None,
                    )
                    if edge is None:
                        continue
                    if (
                        int(edge.start_vertex_id) in degree_one_vertices
                        or int(edge.end_vertex_id) in degree_one_vertices
                    ):
                        dangling_edges.add(edge_id)

                if not dangling_edges:
                    break
                active_set -= dangling_edges
                excluded_set |= dangling_edges

            active_by_surface[surface_id] = tuple(sorted(active_set))
            excluded_by_surface[surface_id] = tuple(sorted(excluded_set))

        return OperationResult.ok(
            SurfaceEdgeView(
                network=network,
                active_edge_ids_by_surface=active_by_surface,
                excluded_edge_ids_by_surface=excluded_by_surface,
            )
        )
