#pragma once

#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <map>
#include <numeric>
#include <optional>
#include <span>
#include <stdexcept>
#include <unordered_map>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/working.hpp>

namespace rockblocks {

using BoundingBox = AABB3;

ROCKBLOCKS_INLINE AABB3 surface_bounding_box(const CuttingSurface& surface) {
  if (const auto* polygon = std::get_if<PolygonRegion>(&surface.region)) {
    std::vector<Vec3> points;
    points.reserve(polygon->outer_loop_uv.size());
    for (const Vec2& point_uv : polygon->outer_loop_uv) {
      points.push_back(unproject_from_uv(polygon->frame, point_uv));
    }
    return AABB3::from_points(points);
  }

  const EllipseRegion& ellipse = std::get<EllipseRegion>(surface.region);
  const double radius = ellipse.semi_major_m;
  const Vec3 padding = Vec3::Constant(radius);
  return {ellipse.frame.origin_xyz - padding,
          ellipse.frame.origin_xyz + padding};
}

ROCKBLOCKS_INLINE std::optional<AABB3> block_bounding_box(
    const BlockCandidate& block,
    const CandidateBlockSystem& system) {
  const Shell* outer_shell = nullptr;
  for (const Shell& shell : system.shells) {
    if (shell.shell_id == block.outer_shell_id) {
      outer_shell = &shell;
      break;
    }
  }
  if (outer_shell == nullptr) {
    return std::nullopt;
  }

  std::unordered_map<VertexId, Vec3> vertices;
  for (const Vertex& vertex :
       system.arrangement.network.vertices.vertices) {
    vertices.emplace(vertex.vertex_id, vertex.xyz);
  }
  std::unordered_map<EdgeId, const DirectedEdge*> edges;
  for (const DirectedEdge& edge : system.arrangement.network.edges) {
    edges.emplace(edge.edge_id, &edge);
  }
  std::unordered_map<FaceId, const FacePatch*> faces;
  for (const FacePatch& face : system.arrangement.faces) {
    faces.emplace(face.face_id, &face);
  }

  std::vector<Vec3> coordinates;
  for (const FaceUse& face_use : outer_shell->face_uses) {
    const auto face_it = faces.find(face_use.face_id);
    if (face_it == faces.end()) {
      continue;
    }
    for (EdgeId edge_id : face_it->second->outer_loop.edge_ids) {
      const auto edge_it = edges.find(edge_id);
      if (edge_it == edges.end()) {
        continue;
      }
      const DirectedEdge& edge = *edge_it->second;
      const auto start = vertices.find(edge.start_vertex_id);
      if (start != vertices.end()) {
        coordinates.push_back(start->second);
      }
      const auto end = vertices.find(edge.end_vertex_id);
      if (end != vertices.end()) {
        coordinates.push_back(end->second);
      }
    }
  }
  if (coordinates.empty()) {
    return std::nullopt;
  }
  return AABB3::from_points(coordinates);
}

ROCKBLOCKS_INLINE AABB3 expanded(AABB3 bounds, double expansion_m) {
  bounds.expand(expansion_m);
  return bounds;
}

ROCKBLOCKS_INLINE std::vector<std::pair<std::size_t, std::size_t>>
candidate_pairs(std::span<const AABB3> bounds, double tol = 0.0) {
  if (!std::isfinite(tol) || tol < 0.0) {
    throw std::invalid_argument("AABB3 tolerance must be finite and non-negative");
  }
  std::vector<std::pair<std::size_t, std::size_t>> pairs;
  const std::size_t count = bounds.size();
  if (count < 2) {
    return pairs;
  }

  // Sweep-and-prune along the X-axis, then sort output pairs canonically (i < j).
  std::vector<std::size_t> order(count);
  std::iota(order.begin(), order.end(), 0);
  std::sort(order.begin(), order.end(), [&bounds](std::size_t a, std::size_t b) {
    const double ax = bounds[a].min_xyz[0];
    const double bx = bounds[b].min_xyz[0];
    return ax != bx ? ax < bx : a < b;
  });

  for (std::size_t i = 0; i < count; ++i) {
    const std::size_t idx_a = order[i];
    const double max_x_a = bounds[idx_a].max_xyz[0] + tol;
    for (std::size_t j = i + 1; j < count; ++j) {
      const std::size_t idx_b = order[j];
      if (bounds[idx_b].min_xyz[0] > max_x_a) {
        break;
      }
      if (bounds[idx_a].intersects(bounds[idx_b], tol)) {
        const auto lo = std::min(idx_a, idx_b);
        const auto hi = std::max(idx_a, idx_b);
        pairs.emplace_back(lo, hi);
      }
    }
  }
  std::sort(pairs.begin(), pairs.end());
  return pairs;
}

class BoundingBoxIndex {
 public:
  ROCKBLOCKS_INLINE void add(std::int64_t identifier, const AABB3& bounds) {
    bounds_.insert_or_assign(identifier, bounds);
  }

  ROCKBLOCKS_INLINE std::vector<std::int64_t> query(
      const AABB3& bounds,
      double tol = 0.0) const {
    std::vector<std::int64_t> matches;
    for (const auto& [identifier, candidate_bounds] : bounds_) {
      if (candidate_bounds.intersects(bounds, tol)) {
        matches.push_back(identifier);
      }
    }
    return matches;
  }

  ROCKBLOCKS_INLINE std::vector<std::pair<SurfaceId, SurfaceId>>
  candidate_surface_pairs(
      std::span<const CuttingSurface> surfaces,
      double expansion_m = 0.0) const {
    std::vector<AABB3> boxes;
    boxes.reserve(surfaces.size());
    for (const CuttingSurface& surface : surfaces) {
      boxes.push_back(expanded(surface_bounding_box(surface), expansion_m));
    }
    std::vector<std::pair<SurfaceId, SurfaceId>> pairs;
    for (std::size_t first = 0; first < surfaces.size(); ++first) {
      for (std::size_t second = first + 1; second < surfaces.size(); ++second) {
        if (boxes[first].intersects(boxes[second])) {
          pairs.emplace_back(
              surfaces[first].surface_id,
              surfaces[second].surface_id);
        }
      }
    }
    return pairs;
  }

  ROCKBLOCKS_INLINE std::vector<BlockId> candidate_blocks_for_surface(
      const CuttingSurface& surface,
      const CandidateBlockSystem& system,
      double expansion_m = 0.0) const {
    const AABB3 surface_box =
        expanded(surface_bounding_box(surface), expansion_m);
    std::vector<BlockId> matches;
    for (const BlockCandidate& block : system.blocks) {
      const std::optional<AABB3> box = block_bounding_box(block, system);
      if (!box.has_value() ||
          expanded(*box, expansion_m).intersects(surface_box)) {
        matches.push_back(block.block_id);
      }
    }
    return matches;
  }

 private:
  std::map<std::int64_t, AABB3> bounds_;
};

}  // namespace rockblocks
