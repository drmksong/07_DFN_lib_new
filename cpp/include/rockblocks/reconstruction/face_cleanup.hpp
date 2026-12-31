#pragma once

#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/topology.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

struct FaceCleanupResult {
  FaceArrangement arrangement;
  std::vector<FaceId> active_face_ids;
  std::vector<FaceId> excluded_face_ids;
  std::vector<FaceId> unresolved_face_ids;

  FaceCleanupResult(
      FaceArrangement face_arrangement,
      std::vector<FaceId> active,
      std::vector<FaceId> excluded = {},
      std::vector<FaceId> unresolved = {})
      : arrangement(std::move(face_arrangement)),
        active_face_ids(std::move(active)),
        excluded_face_ids(std::move(excluded)),
        unresolved_face_ids(std::move(unresolved)) {}
};

class FaceCleanupService {
 public:
  ROCKBLOCKS_INLINE OperationResult<FaceCleanupResult> classify(
      const FaceArrangement& arrangement) const {
    std::map<EdgeId, std::pair<VertexId, VertexId>> edge_pairs;
    for (const DirectedEdge& edge : arrangement.network.edges) {
      edge_pairs.emplace(
          edge.edge_id,
          std::minmax(edge.start_vertex_id, edge.end_vertex_id));
    }

    std::map<FaceId, const FacePatch*> active;
    std::map<FaceId, std::set<std::pair<VertexId, VertexId>>>
        pairs_by_face;
    for (const FacePatch& face : arrangement.faces) {
      active.emplace(face.face_id, &face);
      std::set<EdgeId> unique_edges(
          face.outer_loop.edge_ids.begin(),
          face.outer_loop.edge_ids.end());
      auto& pairs = pairs_by_face[face.face_id];
      for (EdgeId edge_id : unique_edges) {
        const auto pair = edge_pairs.find(edge_id);
        if (pair == edge_pairs.end()) {
          return OperationResult<FaceCleanupResult>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  "reconstruction.face_cleanup",
                  "Face " + std::to_string(face.face_id) +
                      " references unknown edge " +
                      std::to_string(edge_id),
                  Severity::Error)});
        }
        pairs.insert(pair->second);
      }
    }

    std::set<FaceId> excluded;
    while (true) {
      std::map<std::pair<VertexId, VertexId>, std::size_t> pair_counts;
      for (const auto& [face_id, pairs] : pairs_by_face) {
        if (excluded.contains(face_id)) {
          continue;
        }
        for (const auto& pair : pairs) {
          ++pair_counts[pair];
        }
      }
      std::set<FaceId> excluded_in_pass;
      for (const auto& [face_id, pairs] : pairs_by_face) {
        if (excluded.contains(face_id)) {
          continue;
        }
        if (pairs.size() < 3) {
          excluded_in_pass.insert(face_id);
          continue;
        }
        for (const auto& pair : pairs) {
          if (pair_counts[pair] < 2) {
            excluded_in_pass.insert(face_id);
            break;
          }
        }
      }
      if (excluded_in_pass.empty()) {
        break;
      }
      excluded.insert(
          excluded_in_pass.begin(),
          excluded_in_pass.end());
    }

    std::vector<FaceId> active_ids;
    for (const auto& [face_id, face] : active) {
      static_cast<void>(face);
      if (!excluded.contains(face_id)) {
        active_ids.push_back(face_id);
      }
    }
    if (active_ids.empty()) {
      return OperationResult<FaceCleanupResult>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "FACE_TRACE_FAILED",
              "reconstruction.face_cleanup",
              "No active face patches remain",
              Severity::Error)});
    }
    return OperationResult<FaceCleanupResult>::ok(
        FaceCleanupResult(
            arrangement,
            std::move(active_ids),
            std::vector<FaceId>(excluded.begin(), excluded.end()),
            {}));
  }
};

}  // namespace rockblocks
