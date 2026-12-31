#pragma once

#include <algorithm>
#include <deque>
#include <map>
#include <set>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/topology.hpp>

namespace rockblocks {

class EdgeCleanupService {
 public:
  ROCKBLOCKS_INLINE OperationResult<SurfaceEdgeView> build_active_view(
      const EdgeNetwork& network) const {
    std::map<SurfaceId, std::vector<const DirectedEdge*>>
        edges_by_surface;
    for (const DirectedEdge& edge : network.edges) {
      for (SurfaceId surface_id : edge.incident_surface_ids) {
        edges_by_surface[surface_id].push_back(&edge);
      }
    }

    std::map<SurfaceId, std::vector<EdgeId>> active_by_surface;
    std::map<SurfaceId, std::vector<EdgeId>> excluded_by_surface;
    for (const auto& [surface_id, surface_edges] : edges_by_surface) {
      std::map<std::pair<VertexId, VertexId>, std::vector<EdgeId>>
          pair_edges;
      std::map<VertexId, std::set<VertexId>> adjacency;
      std::set<EdgeId> all_edge_ids;
      for (const DirectedEdge* edge : surface_edges) {
        all_edge_ids.insert(edge->edge_id);
        const auto pair = std::minmax(
            edge->start_vertex_id,
            edge->end_vertex_id);
        pair_edges[pair].push_back(edge->edge_id);
        adjacency[edge->start_vertex_id].insert(edge->end_vertex_id);
        adjacency[edge->end_vertex_id].insert(edge->start_vertex_id);
      }

      std::set<EdgeId> excluded;
      std::deque<VertexId> queue;
      for (const auto& [vertex_id, neighbours] : adjacency) {
        if (neighbours.size() <= 1) {
          queue.push_back(vertex_id);
        }
      }
      while (!queue.empty()) {
        const VertexId vertex_id = queue.front();
        queue.pop_front();
        const auto adjacency_it = adjacency.find(vertex_id);
        if (adjacency_it == adjacency.end() ||
            adjacency_it->second.empty() ||
            adjacency_it->second.size() > 1) {
          continue;
        }
        const VertexId neighbour = *adjacency_it->second.begin();
        const auto pair = std::minmax(vertex_id, neighbour);
        const auto edges_it = pair_edges.find(pair);
        if (edges_it != pair_edges.end()) {
          excluded.insert(
              edges_it->second.begin(),
              edges_it->second.end());
        }
        adjacency[vertex_id].erase(neighbour);
        adjacency[neighbour].erase(vertex_id);
        if (adjacency[neighbour].size() == 1) {
          queue.push_back(neighbour);
        }
      }

      std::vector<EdgeId> active;
      std::set_difference(
          all_edge_ids.begin(),
          all_edge_ids.end(),
          excluded.begin(),
          excluded.end(),
          std::back_inserter(active));
      active_by_surface.emplace(surface_id, std::move(active));
      excluded_by_surface.emplace(
          surface_id,
          std::vector<EdgeId>(excluded.begin(), excluded.end()));
    }
    return OperationResult<SurfaceEdgeView>::ok(
        SurfaceEdgeView(
            network,
            std::move(active_by_surface),
            std::move(excluded_by_surface)));
  }
};

}  // namespace rockblocks
