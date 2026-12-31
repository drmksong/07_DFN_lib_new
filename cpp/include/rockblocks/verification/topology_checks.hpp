#pragma once

#include <algorithm>
#include <cstddef>
#include <deque>
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/topology.hpp>
#include <rockblocks/domain/verification.hpp>

namespace rockblocks {

namespace verification_topology_detail {

ROCKBLOCKS_INLINE bool is_collinear_degree_two_split(
    VertexId vertex_id,
    const std::map<std::pair<VertexId, VertexId>, std::vector<std::size_t>>&
        vertex_edge_faces,
    const std::map<VertexId, Vec3>& vertex_by_id,
    const std::map<std::size_t, std::vector<std::size_t>>& link,
    double angle_tolerance = 1.0e-9) {
  if (link.size() != 2) {
    return false;
  }
  for (const auto& [face_idx, neighbours] : link) {
    static_cast<void>(face_idx);
    if (neighbours.size() != 2) {
      return false;
    }
  }
  std::set<VertexId> neighbour_ids;
  for (const auto& [edge_pair, faces] : vertex_edge_faces) {
    static_cast<void>(faces);
    if (edge_pair.first == vertex_id) {
      neighbour_ids.insert(edge_pair.second);
    } else if (edge_pair.second == vertex_id) {
      neighbour_ids.insert(edge_pair.first);
    }
  }
  if (neighbour_ids.size() != 2) {
    return false;
  }
  const auto origin_it = vertex_by_id.find(vertex_id);
  if (origin_it == vertex_by_id.end()) {
    return false;
  }
  auto it = neighbour_ids.begin();
  const auto n0_it = vertex_by_id.find(*it++);
  const auto n1_it = vertex_by_id.find(*it);
  if (n0_it == vertex_by_id.end() || n1_it == vertex_by_id.end()) {
    return false;
  }
  const Vec3 first = n0_it->second - origin_it->second;
  const Vec3 second = n1_it->second - origin_it->second;
  const double first_norm = first.norm();
  const double second_norm = second.norm();
  if (first_norm <= angle_tolerance || second_norm <= angle_tolerance) {
    return false;
  }
  const Vec3 first_unit = first / first_norm;
  const Vec3 second_unit = second / second_norm;
  const bool opposite = first_unit.dot(second_unit) < -(1.0 - angle_tolerance);
  const double cross_norm = first_unit.cross(second_unit).norm();
  return opposite && cross_norm <= angle_tolerance;
}

}  // namespace verification_topology_detail

ROCKBLOCKS_INLINE CheckResult check_edge_reversals(const EdgeNetwork& network) {
  std::map<EdgeId, const DirectedEdge*> edge_by_id;
  for (const DirectedEdge& edge : network.edges) {
    if (!edge_by_id.emplace(edge.edge_id, &edge).second) {
      return CheckResult(
          "topology.edge_reversals",
          CheckStatus::Fail,
          "edge identifier uniqueness",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.topology_checks",
              "Duplicate EdgeId " + std::to_string(edge.edge_id) +
                  " in network")});
    }
    if (edge.start_vertex_id == edge.end_vertex_id ||
        edge.edge_id == edge.reverse_edge_id) {
      return CheckResult(
          "topology.edge_reversals",
          CheckStatus::Fail,
          "edge endpoint and reverse non-identity check",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.topology_checks",
              "DirectedEdge has identical endpoints or self-reverse reference")});
    }
  }

  for (const DirectedEdge& edge : network.edges) {
    const auto rev_it = edge_by_id.find(edge.reverse_edge_id);
    if (rev_it == edge_by_id.end() ||
        rev_it->second->start_vertex_id != edge.end_vertex_id ||
        rev_it->second->end_vertex_id != edge.start_vertex_id ||
        rev_it->second->reverse_edge_id != edge.edge_id) {
      return CheckResult(
          "topology.edge_reversals",
          CheckStatus::Fail,
          "reverse edge reference and endpoint validation",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.topology_checks",
              "Reverse edge relation is inconsistent")});
    }
  }

  return CheckResult(
      "topology.edge_reversals",
      CheckStatus::Pass,
      "all directed edges have valid distinct endpoints and exact reverse pairs");
}

ROCKBLOCKS_INLINE CheckResult check_shell_closure(
    const CandidateBlockSystem& system,
    bool allow_holes = false,
    bool allow_pinch_edges = false) {
  const CheckResult reversals = check_edge_reversals(system.arrangement.network);
  if (reversals.status != CheckStatus::Pass) {
    return CheckResult(
        "topology.shell_closure",
        CheckStatus::Fail,
        "edge reversal prerequisite",
        reversals.diagnostics);
  }

  if (system.shells.empty()) {
    return CheckResult(
        "topology.shell_closure",
        CheckStatus::Fail,
        "non-empty shell presence",
        {Diagnostic(
            "NONMANIFOLD_BOUNDARY",
            Severity::Error,
            "verification.topology_checks",
            "Candidate block system contains no shells")});
  }

  std::map<EdgeId, const DirectedEdge*> edge_by_id;
  for (const DirectedEdge& edge : system.arrangement.network.edges) {
    edge_by_id.emplace(edge.edge_id, &edge);
  }
  std::map<FaceId, const FacePatch*> face_by_id;
  for (const FacePatch& face : system.arrangement.faces) {
    face_by_id.emplace(face.face_id, &face);
  }

  for (const Shell& shell : system.shells) {
    if (shell.face_uses.empty()) {
      return CheckResult(
          "topology.shell_closure",
          CheckStatus::Fail,
          "non-empty shell face uses",
          {Diagnostic(
              "NONMANIFOLD_BOUNDARY",
              Severity::Error,
              "verification.topology_checks",
              "Shell " + std::to_string(shell.shell_id) + " has no face uses")});
    }

    std::set<FaceId> seen_face_ids;
    std::map<EdgeId, int> uses;
    std::map<EdgeId, int> balances;

    for (const FaceUse& face_use : shell.face_uses) {
      if (!seen_face_ids.insert(face_use.face_id).second) {
        return CheckResult(
            "topology.shell_closure",
            CheckStatus::Fail,
            "duplicate face use in shell check",
            {Diagnostic(
                "NONMANIFOLD_BOUNDARY",
                Severity::Error,
                "verification.topology_checks",
                "Shell uses the same face more than once")});
      }
      const auto face_it = face_by_id.find(face_use.face_id);
      if (face_it == face_by_id.end()) {
        return CheckResult(
            "topology.shell_closure",
            CheckStatus::Fail,
            "shell face references",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.topology_checks",
                "Shell references an unknown face")});
      }
      const FacePatch& face = *face_it->second;
      if (!face.inner_loops.empty() && !allow_holes) {
        return CheckResult(
            "topology.shell_closure",
            CheckStatus::Indeterminate,
            "P0 no-holes shell face check",
            {Diagnostic(
                "UNSUPPORTED_GEOMETRY",
                Severity::Warning,
                "verification.topology_checks",
                "Faces with inner hole loops are outside P0")});
      }
      if (face.outer_loop.edge_ids.size() < 3) {
        return CheckResult(
            "topology.shell_closure",
            CheckStatus::Fail,
            "shell face edge count check",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.topology_checks",
                "Shell face has fewer than three outer edges")});
      }

      const auto accumulate_loop = [&](const EdgeLoop& loop) -> bool {
        for (EdgeId edge_id : loop.edge_ids) {
          const auto edge_it = edge_by_id.find(edge_id);
          if (edge_it == edge_by_id.end()) {
            return false;
          }
          const DirectedEdge& edge = *edge_it->second;
          const EdgeId base_id = std::min(edge_id, edge.reverse_edge_id);
          const int sign =
              edge_id == base_id ? face_use.orientation : -face_use.orientation;
          uses[base_id] += 1;
          balances[base_id] += sign;
        }
        return true;
      };

      if (!accumulate_loop(face.outer_loop)) {
        return CheckResult(
            "topology.shell_closure",
            CheckStatus::Fail,
            "shell edge references",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.topology_checks",
                "Shell face references unknown EdgeId")});
      }
      for (const EdgeLoop& inner : face.inner_loops) {
        if (!accumulate_loop(inner)) {
          return CheckResult(
              "topology.shell_closure",
              CheckStatus::Fail,
              "shell edge references",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.topology_checks",
                  "Shell face inner loop references unknown EdgeId")});
        }
      }
    }

    bool valid = !uses.empty();
    for (const auto& [base_id, count] : uses) {
      const bool count_ok =
          allow_pinch_edges ? (count >= 2 && count % 2 == 0) : (count == 2);
      if (!count_ok || balances[base_id] != 0) {
        valid = false;
        break;
      }
    }
    if (!valid) {
      return CheckResult(
          "topology.shell_closure",
          CheckStatus::Fail,
          "manifold edge use count and direction cancellation",
          {Diagnostic(
              "NONMANIFOLD_BOUNDARY",
              Severity::Error,
              "verification.topology_checks",
              "Shell edge closure is inconsistent")});
    }
  }

  return CheckResult(
      "topology.shell_closure",
      CheckStatus::Pass,
      "each shell edge has exactly two opposite uses");
}

ROCKBLOCKS_INLINE CheckResult check_vertex_neighborhoods(
    const CandidateBlockSystem& system,
    bool allow_holes = false,
    bool allow_pinch_edges = false) {
  const CheckResult closure =
      check_shell_closure(system, allow_holes, allow_pinch_edges);
  if (closure.status != CheckStatus::Pass) {
    return CheckResult(
        "topology.vertex_neighborhoods",
        closure.status,
        "shell closure prerequisite",
        closure.diagnostics);
  }

  std::map<EdgeId, const DirectedEdge*> edge_by_id;
  for (const DirectedEdge& edge : system.arrangement.network.edges) {
    edge_by_id.emplace(edge.edge_id, &edge);
  }
  std::map<FaceId, const FacePatch*> face_by_id;
  for (const FacePatch& face : system.arrangement.faces) {
    face_by_id.emplace(face.face_id, &face);
  }
  std::map<VertexId, Vec3> vertex_by_id;
  for (const Vertex& vertex : system.arrangement.network.vertices.vertices) {
    vertex_by_id.emplace(vertex.vertex_id, vertex.xyz);
  }

  for (const Shell& shell : system.shells) {
    std::map<VertexId, std::map<std::pair<VertexId, VertexId>, std::vector<std::size_t>>>
        vertex_edge_faces;
    std::map<VertexId, std::set<std::size_t>> vertex_faces;

    for (std::size_t face_index = 0; face_index < shell.face_uses.size();
         ++face_index) {
      const FacePatch& face = *face_by_id.at(shell.face_uses[face_index].face_id);
      const auto record_loop = [&](const EdgeLoop& loop) {
        for (EdgeId edge_id : loop.edge_ids) {
          const DirectedEdge& edge = *edge_by_id.at(edge_id);
          const VertexId u = edge.start_vertex_id;
          const VertexId v = edge.end_vertex_id;
          const auto pair = u < v ? std::pair{u, v} : std::pair{v, u};
          vertex_faces[u].insert(face_index);
          vertex_faces[v].insert(face_index);
          vertex_edge_faces[u][pair].push_back(face_index);
          vertex_edge_faces[v][pair].push_back(face_index);
        }
      };
      record_loop(face.outer_loop);
      for (const EdgeLoop& inner : face.inner_loops) {
        record_loop(inner);
      }
    }

    for (const auto& [vertex_id, face_indices] : vertex_faces) {
      std::map<std::size_t, std::vector<std::size_t>> link;
      for (std::size_t face_index : face_indices) {
        link.emplace(face_index, std::vector<std::size_t>{});
      }

      for (const auto& [edge_pair, f_indices] : vertex_edge_faces[vertex_id]) {
        static_cast<void>(edge_pair);
        if (allow_pinch_edges) {
          if (f_indices.size() < 2 || f_indices.size() % 2 != 0) {
            return CheckResult(
                "topology.vertex_neighborhoods",
                CheckStatus::Fail,
                "vertex incident edge manifoldness",
                {Diagnostic(
                    "NONMANIFOLD_BOUNDARY",
                    Severity::Error,
                    "verification.topology_checks",
                    "Vertex " + std::to_string(vertex_id) +
                        " has non-manifold incident edge")});
          }
          if (f_indices.size() == 2 && f_indices[0] != f_indices[1]) {
            link[f_indices[0]].push_back(f_indices[1]);
            link[f_indices[1]].push_back(f_indices[0]);
          } else {
            for (std::size_t i = 0; i + 1 < f_indices.size(); i += 2) {
              link[f_indices[i]].push_back(f_indices[i + 1]);
              link[f_indices[i + 1]].push_back(f_indices[i]);
            }
          }
        } else {
          if (f_indices.size() != 2 || f_indices[0] == f_indices[1]) {
            return CheckResult(
                "topology.vertex_neighborhoods",
                CheckStatus::Fail,
                "vertex incident edge manifoldness",
                {Diagnostic(
                    "NONMANIFOLD_BOUNDARY",
                    Severity::Error,
                    "verification.topology_checks",
                    "Vertex " + std::to_string(vertex_id) +
                        " has non-manifold incident edge")});
          }
          link[f_indices[0]].push_back(f_indices[1]);
          link[f_indices[1]].push_back(f_indices[0]);
        }
      }

      const bool collinear_deg2 =
          verification_topology_detail::is_collinear_degree_two_split(
              vertex_id,
              vertex_edge_faces[vertex_id],
              vertex_by_id,
              link);
      const bool all_even_ge2 = std::all_of(
          link.begin(),
          link.end(),
          [](const auto& entry) {
            return entry.second.size() >= 2 && entry.second.size() % 2 == 0;
          });
      if (link.size() < 3 && !collinear_deg2 &&
          !(allow_pinch_edges && all_even_ge2)) {
        return CheckResult(
            "topology.vertex_neighborhoods",
            CheckStatus::Fail,
            "face-link 2-regular cycle at shell vertices",
            {Diagnostic(
                "NONMANIFOLD_BOUNDARY",
                Severity::Error,
                "verification.topology_checks",
                "Vertex " + std::to_string(vertex_id) +
                    " does not form a 2-regular face cycle")});
      }
      if (link.size() >= 3) {
        for (const auto& [fi, nbrs] : link) {
          static_cast<void>(fi);
          const bool ok = allow_pinch_edges
                              ? (nbrs.size() >= 2 && nbrs.size() % 2 == 0)
                              : (nbrs.size() == 2);
          if (!ok) {
            return CheckResult(
                "topology.vertex_neighborhoods",
                CheckStatus::Fail,
                "face-link 2-regular cycle at shell vertices",
                {Diagnostic(
                    "NONMANIFOLD_BOUNDARY",
                    Severity::Error,
                    "verification.topology_checks",
                    "Vertex " + std::to_string(vertex_id) +
                        " does not form a 2-regular face cycle")});
          }
        }
      }

      if (!allow_pinch_edges) {
        const std::size_t start = link.begin()->first;
        std::set<std::size_t> visited{start};
        std::deque<std::size_t> queue{start};
        while (!queue.empty()) {
          const std::size_t curr = queue.front();
          queue.pop_front();
          for (std::size_t nbr : link.at(curr)) {
            if (visited.insert(nbr).second) {
              queue.push_back(nbr);
            }
          }
        }
        if (visited.size() != link.size()) {
          return CheckResult(
              "topology.vertex_neighborhoods",
              CheckStatus::Fail,
              "connected single-cycle BFS at shell vertices",
              {Diagnostic(
                  "NONMANIFOLD_BOUNDARY",
                  Severity::Error,
                  "verification.topology_checks",
                  "Vertex " + std::to_string(vertex_id) +
                      " has disconnected face-link cycles (pinch vertex)")});
        }
      }
    }
  }

  return CheckResult(
      "topology.vertex_neighborhoods",
      CheckStatus::Pass,
      "single connected 2-regular face-link cycle at shell vertices");
}

}  // namespace rockblocks
