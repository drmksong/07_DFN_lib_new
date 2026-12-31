#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <functional>
#include <map>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/exact_predicates.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/core/triangulation.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/geometry.hpp>
#include <rockblocks/domain/intersections.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>
#include <rockblocks/verification/block_checks.hpp>

namespace rockblocks {

struct BlockFaceMesh {
  FaceId face_id;
  std::vector<Vec3> outer_vertices_xyz;
  std::vector<std::array<Vec3, 3>> triangles_xyz;
  bool has_holes = false;
};

using PointInBlockFn = std::function<OperationResult<int>(
    const Vec3&,
    const BlockCandidate&,
    const CandidateBlockSystem&)>;

namespace embedding_clip_detail {

template <typename T>
ROCKBLOCKS_INLINE OperationResult<T> diagnostic_result(
    OperationStatus status,
    std::string code,
    std::string message,
    std::string stage = "fracture_embedding.clipping") {
  const Severity sev =
      status == OperationStatus::Failed ? Severity::Error : Severity::Warning;
  return OperationResult<T>::fail(
      status,
      {Diagnostic(std::move(code), sev, std::move(stage), std::move(message))});
}

ROCKBLOCKS_INLINE std::optional<std::vector<Vec3>> extract_loop(
    const std::vector<EdgeId>& edge_ids,
    int orientation,
    const std::map<EdgeId, const DirectedEdge*>& edges,
    const std::map<VertexId, Vec3>& vertices) {
  std::vector<EdgeId> ordered = edge_ids;
  if (orientation == -1) {
    std::reverse(ordered.begin(), ordered.end());
  }
  std::vector<Vec3> coords;
  coords.reserve(ordered.size());
  for (EdgeId eid : ordered) {
    const auto e_it = edges.find(eid);
    if (e_it == edges.end()) {
      return std::nullopt;
    }
    const VertexId vid = orientation == 1 ? e_it->second->start_vertex_id
                                          : e_it->second->end_vertex_id;
    const auto v_it = vertices.find(vid);
    if (v_it == vertices.end()) {
      return std::nullopt;
    }
    coords.push_back(v_it->second);
  }
  if (coords.size() < 3) {
    return std::nullopt;
  }
  return coords;
}

ROCKBLOCKS_INLINE double signed_area_2d(const std::vector<Vec2>& poly) {
  if (poly.size() < 3) {
    return 0.0;
  }
  return polygon_signed_area_2d(poly);
}

ROCKBLOCKS_INLINE double polygon_area_2d(const std::vector<Vec2>& poly) {
  return std::abs(signed_area_2d(poly));
}

ROCKBLOCKS_INLINE std::vector<Vec2> clean_polygon_2d(
    const std::vector<Vec2>& points,
    double epsilon) {
  std::vector<Vec2> cleaned;
  cleaned.reserve(points.size());
  for (const Vec2& pt : points) {
    if (cleaned.empty() || (pt - cleaned.back()).norm() > epsilon) {
      cleaned.push_back(pt);
    }
  }
  if (cleaned.size() > 1 &&
      (cleaned.front() - cleaned.back()).norm() <= epsilon) {
    cleaned.pop_back();
  }
  return cleaned;
}

ROCKBLOCKS_INLINE std::optional<std::vector<std::array<Vec2, 3>>>
surface_triangles_2d(const PolygonRegion& surface, double area_tolerance) {
  std::vector<std::span<const Vec2>> holes;
  holes.reserve(surface.hole_loops_uv.size());
  for (const auto& hole : surface.hole_loops_uv) {
    holes.emplace_back(hole);
  }
  const auto indices = triangulate_polygon_with_holes_2d(
      surface.outer_loop_uv, holes, area_tolerance);
  if (!indices.has_value()) {
    return std::nullopt;
  }
  std::vector<Vec2> all_pts = surface.outer_loop_uv;
  for (const auto& hole : surface.hole_loops_uv) {
    all_pts.insert(all_pts.end(), hole.begin(), hole.end());
  }
  std::vector<std::array<Vec2, 3>> tris;
  tris.reserve(indices->size());
  for (const TriangleIndices& tri : *indices) {
    tris.push_back({all_pts[tri[0]], all_pts[tri[1]], all_pts[tri[2]]});
  }
  return tris;
}

ROCKBLOCKS_INLINE Vec3 to_xyz(const PolygonRegion& surface, const Vec2& uv) {
  return unproject_from_uv(surface.frame, uv);
}

ROCKBLOCKS_INLINE void append_contact(
    const std::vector<Vec2>& polygon_uv,
    const PolygonRegion& surface,
    double epsilon,
    std::vector<std::vector<Vec3>>& lines,
    std::vector<Vec3>& points) {
  if (polygon_uv.size() == 1) {
    const Vec3 cand = to_xyz(surface, polygon_uv[0]);
    const bool dup = std::any_of(
        points.begin(),
        points.end(),
        [&](const Vec3& item) { return (cand - item).norm() <= epsilon; });
    if (!dup) {
      points.push_back(cand);
    }
    return;
  }
  if (polygon_uv.size() < 2) {
    return;
  }
  double max_dist = -1.0;
  std::size_t best_first = 0;
  std::size_t best_second = 1;
  for (std::size_t i = 0; i < polygon_uv.size(); ++i) {
    for (std::size_t j = i + 1; j < polygon_uv.size(); ++j) {
      const double d = (polygon_uv[i] - polygon_uv[j]).norm();
      if (d > max_dist) {
        max_dist = d;
        best_first = i;
        best_second = j;
      }
    }
  }
  const Vec3 p0 = to_xyz(surface, polygon_uv[best_first]);
  const Vec3 p1 = to_xyz(surface, polygon_uv[best_second]);
  if (max_dist <= epsilon) {
    const bool dup = std::any_of(
        points.begin(),
        points.end(),
        [&](const Vec3& item) { return (p0 - item).norm() <= epsilon; });
    if (!dup) {
      points.push_back(p0);
    }
    return;
  }
  for (const auto& existing : lines) {
    const bool same =
        (p0 - existing[0]).norm() <= epsilon &&
        (p1 - existing[1]).norm() <= epsilon;
    const bool rev =
        (p0 - existing[1]).norm() <= epsilon &&
        (p1 - existing[0]).norm() <= epsilon;
    if (same || rev) {
      return;
    }
  }
  lines.push_back({p0, p1});
}

ROCKBLOCKS_INLINE void append_intersection(
    const std::array<Vec2, 3>& first,
    const std::array<Vec2, 3>& second,
    const PolygonRegion& surface,
    double epsilon,
    double area_tolerance,
    std::vector<SurfaceRegion>& area_regions,
    std::vector<std::vector<Vec3>>& lines,
    std::vector<Vec3>& points) {
  std::vector<Vec2> inter = geometry_detail::convex_polygon_intersection(
      std::vector<Vec2>{first[0], first[1], first[2]},
      std::vector<Vec2>{second[0], second[1], second[2]},
      0.0);
  inter = clean_polygon_2d(inter, epsilon);
  if (inter.size() >= 3 && polygon_area_2d(inter) > area_tolerance) {
    if (signed_area_2d(inter) < 0.0) {
      std::reverse(inter.begin(), inter.end());
    }
    area_regions.emplace_back(
        PolygonRegion(surface.frame, std::move(inter), {}, surface.geometry_ref));
  } else if (!inter.empty()) {
    append_contact(inter, surface, epsilon, lines, points);
  }
}

ROCKBLOCKS_INLINE std::optional<Vec3> face_mesh_normal(
    const BlockFaceMesh& face) {
  if (face.outer_vertices_xyz.size() < 3) {
    return std::nullopt;
  }
  const Vec3& anchor = face.outer_vertices_xyz[0];
  Vec3 normal = Vec3::Zero();
  const std::size_t n = face.outer_vertices_xyz.size();
  for (std::size_t i = 0; i < n; ++i) {
    normal += (face.outer_vertices_xyz[i] - anchor)
                  .cross(face.outer_vertices_xyz[(i + 1) % n] - anchor);
  }
  const double norm = normal.norm();
  if (norm == 0.0) {
    return std::nullopt;
  }
  return normal / norm;
}

ROCKBLOCKS_INLINE std::optional<std::vector<std::pair<Vec3, Vec3>>>
convex_halfspaces(
    const BlockCandidate& block,
    const std::vector<BlockFaceMesh>& faces,
    double position_tolerance) {
  if (!block.cavity_shell_ids.empty() || faces.empty()) {
    return std::nullopt;
  }
  for (const BlockFaceMesh& face : faces) {
    if (face.has_holes) {
      return std::nullopt;
    }
  }
  std::vector<Vec3> unique_verts;
  for (const BlockFaceMesh& face : faces) {
    for (const Vec3& pt : face.outer_vertices_xyz) {
      const bool dup = std::any_of(
          unique_verts.begin(),
          unique_verts.end(),
          [&](const Vec3& e) { return (pt - e).norm() <= 1.0e-15; });
      if (!dup) {
        unique_verts.push_back(pt);
      }
    }
  }
  if (unique_verts.empty()) {
    return std::nullopt;
  }
  Vec3 interior = Vec3::Zero();
  for (const Vec3& v : unique_verts) {
    interior += v;
  }
  interior /= static_cast<double>(unique_verts.size());

  std::vector<std::pair<Vec3, Vec3>> planes;
  planes.reserve(faces.size());
  for (const BlockFaceMesh& face : faces) {
    auto normal = face_mesh_normal(face);
    if (!normal.has_value()) {
      return std::nullopt;
    }
    const Vec3& point = face.outer_vertices_xyz[0];
    if (normal->dot(interior - point) > 0.0) {
      *normal = -(*normal);
    }
    for (const Vec3& v : unique_verts) {
      if ((v - point).dot(*normal) > position_tolerance) {
        return std::nullopt;
      }
    }
    planes.emplace_back(*normal, point);
  }
  return planes;
}

ROCKBLOCKS_INLINE std::optional<std::vector<Vec2>> clip_to_halfspace(
    const std::vector<Vec2>& polygon,
    const PolygonRegion& surface,
    const Vec3& normal,
    const Vec3& plane_point,
    double epsilon) {
  if (polygon.empty()) {
    return polygon;
  }
  const auto signed_distance = [&](const Vec2& uv) -> std::optional<double> {
    const double d = normal.dot(to_xyz(surface, uv) - plane_point);
    if (std::abs(d) > epsilon && std::abs(d) <= 10.0 * epsilon) {
      return std::nullopt;
    }
    return std::abs(d) <= epsilon ? 0.0 : d;
  };

  std::vector<Vec2> output;
  Vec2 prev = polygon.back();
  auto prev_d = signed_distance(prev);
  if (!prev_d.has_value()) {
    return std::nullopt;
  }
  for (const Vec2& curr : polygon) {
    auto curr_d = signed_distance(curr);
    if (!curr_d.has_value()) {
      return std::nullopt;
    }
    const bool prev_in = *prev_d <= 0.0;
    const bool curr_in = *curr_d <= 0.0;
    if (prev_in != curr_in) {
      const double denom = *prev_d - *curr_d;
      if (denom == 0.0) {
        return std::vector<Vec2>{};
      }
      const double t = *prev_d / denom;
      output.push_back(prev + t * (curr - prev));
    }
    if (curr_in) {
      output.push_back(curr);
    }
    prev = curr;
    prev_d = curr_d;
  }
  if (output.empty()) {
    return std::vector<Vec2>{};
  }
  return clean_polygon_2d(output, epsilon);
}

ROCKBLOCKS_INLINE OperationResult<SurfaceClipResult> fast_convex_clip(
    const PolygonRegion& surface,
    const std::vector<std::array<Vec2, 3>>& source_triangles,
    const std::vector<std::pair<Vec3, Vec3>>& planes,
    double position_tolerance,
    double area_tolerance) {
  std::vector<SurfaceRegion> regions;
  std::vector<std::vector<Vec3>> lines;
  std::vector<Vec3> points;
  for (const auto& src_tri : source_triangles) {
    std::vector<Vec2> clipped{src_tri[0], src_tri[1], src_tri[2]};
    for (const auto& [normal, plane_point] : planes) {
      auto next = clip_to_halfspace(
          clipped, surface, normal, plane_point, position_tolerance);
      if (!next.has_value()) {
        return diagnostic_result<SurfaceClipResult>(
            OperationStatus::Uncertain,
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "Fracture vertex lies in a block-plane uncertainty band");
      }
      clipped = std::move(*next);
      if (clipped.empty()) {
        break;
      }
    }
    if (clipped.size() >= 3 && polygon_area_2d(clipped) > area_tolerance) {
      if (signed_area_2d(clipped) < 0.0) {
        std::reverse(clipped.begin(), clipped.end());
      }
      regions.emplace_back(PolygonRegion(
          surface.frame, std::move(clipped), {}, surface.geometry_ref));
    } else if (!clipped.empty()) {
      append_contact(clipped, surface, position_tolerance, lines, points);
    }
  }
  return OperationResult<SurfaceClipResult>::ok(SurfaceClipResult(
      std::move(regions), std::move(lines), std::move(points)));
}

ROCKBLOCKS_INLINE std::optional<std::vector<std::vector<Vec3>>> slice_triangle(
    const std::array<Vec3, 3>& triangle,
    const PolygonRegion& surface,
    double epsilon) {
  const Vec3 normal = surface.frame.basis_xyz.col(2);
  const Vec3& origin = surface.frame.origin_xyz;
  std::array<double, 3> dists{};
  for (std::size_t i = 0; i < 3; ++i) {
    dists[i] = (triangle[i] - origin).dot(normal);
    if (std::abs(dists[i]) > epsilon && std::abs(dists[i]) <= 10.0 * epsilon) {
      return std::nullopt;
    }
    if (std::abs(dists[i]) <= epsilon) {
      dists[i] = 0.0;
    }
  }
  if (dists[0] == 0.0 && dists[1] == 0.0 && dists[2] == 0.0) {
    return std::vector<std::vector<Vec3>>{};
  }
  std::vector<Vec3> pts;
  for (std::size_t i = 0; i < 3; ++i) {
    const std::size_t nxt = (i + 1) % 3;
    const double d0 = dists[i];
    const double d1 = dists[nxt];
    if (d0 == 0.0) {
      pts.push_back(triangle[i]);
    }
    if (d1 == 0.0 && d0 != 0.0) {
      pts.push_back(triangle[nxt]);
    }
    if (d0 * d1 < 0.0) {
      const double t = d0 / (d0 - d1);
      pts.push_back(triangle[i] + t * (triangle[nxt] - triangle[i]));
    }
  }
  std::vector<Vec3> unique;
  for (const Vec3& p : pts) {
    const bool dup = std::any_of(
        unique.begin(),
        unique.end(),
        [&](const Vec3& e) { return (p - e).norm() <= epsilon; });
    if (!dup) {
      unique.push_back(p);
    }
  }
  if (unique.empty()) {
    return std::vector<std::vector<Vec3>>{};
  }
  if (unique.size() > 2) {
    return std::nullopt;
  }
  return std::vector<std::vector<Vec3>>{std::move(unique)};
}

struct SectionGraph {
  std::vector<std::vector<Vec3>> loops_xyz;
  std::vector<std::vector<Vec3>> chains_xyz;
  std::vector<Vec3> isolated_points_xyz;
};

ROCKBLOCKS_INLINE std::optional<
    std::pair<std::vector<std::vector<Vec3>>, std::vector<std::vector<Vec3>>>>
planar_face_loops_xyz(
    const std::vector<Vec3>& nodes,
    const std::set<std::pair<std::size_t, std::size_t>>& edges,
    const LocalFrame& frame) {
  if (edges.empty()) {
    return std::pair<std::vector<std::vector<Vec3>>,
                     std::vector<std::vector<Vec3>>>{};
  }
  std::vector<Vec2> pts_uv;
  pts_uv.reserve(nodes.size());
  for (const Vec3& p : nodes) {
    pts_uv.push_back(project_to_uv(frame, p));
  }
  std::map<std::size_t, std::vector<std::size_t>> adj;
  for (const auto& [u, v] : edges) {
    adj[u].push_back(v);
    adj[v].push_back(u);
  }
  std::set<std::pair<std::size_t, std::size_t>> active_edges = edges;
  std::vector<std::vector<Vec3>> dangling_chains;
  std::vector<std::size_t> deg1;
  for (const auto& [node, nbrs] : adj) {
    if (nbrs.size() == 1) {
      deg1.push_back(node);
    }
  }
  while (!deg1.empty()) {
    const std::size_t start = deg1.back();
    deg1.pop_back();
    std::vector<std::size_t> nbrs;
    for (std::size_t n : adj[start]) {
      if (active_edges.contains({std::min(start, n), std::max(start, n)})) {
        nbrs.push_back(n);
      }
    }
    if (nbrs.empty()) {
      continue;
    }
    const std::size_t nxt = nbrs[0];
    active_edges.erase({std::min(start, nxt), std::max(start, nxt)});
    dangling_chains.push_back({nodes[start], nodes[nxt]});
    std::size_t rem_count = 0;
    for (std::size_t n : adj[nxt]) {
      if (active_edges.contains({std::min(nxt, n), std::max(nxt, n)})) {
        ++rem_count;
      }
    }
    if (rem_count == 1) {
      deg1.push_back(nxt);
    }
  }
  if (active_edges.empty()) {
    return std::pair{std::vector<std::vector<Vec3>>{}, std::move(dangling_chains)};
  }
  std::map<std::size_t, std::vector<std::size_t>> active_adj;
  for (const auto& [u, v] : active_edges) {
    active_adj[u].push_back(v);
    active_adj[v].push_back(u);
  }
  std::map<std::size_t, std::vector<std::size_t>> sorted_nbrs;
  for (const auto& [node, nbrs] : active_adj) {
    std::vector<std::size_t> ordered = nbrs;
    std::sort(ordered.begin(), ordered.end(), [&](std::size_t a, std::size_t b) {
      const double ang_a = std::atan2(
          pts_uv[a][1] - pts_uv[node][1], pts_uv[a][0] - pts_uv[node][0]);
      const double ang_b = std::atan2(
          pts_uv[b][1] - pts_uv[node][1], pts_uv[b][0] - pts_uv[node][0]);
      return ang_a < ang_b;
    });
    sorted_nbrs[node] = std::move(ordered);
  }
  std::set<std::pair<std::size_t, std::size_t>> half_edges;
  for (const auto& [u, v] : active_edges) {
    half_edges.insert({u, v});
    half_edges.insert({v, u});
  }
  std::set<std::pair<std::size_t, std::size_t>> used;
  std::vector<std::vector<Vec3>> loops;
  for (const auto& start_edge : half_edges) {
    if (used.contains(start_edge)) {
      continue;
    }
    std::vector<std::size_t> cycle;
    auto curr = start_edge;
    while (!used.contains(curr)) {
      used.insert(curr);
      const auto [u, v] = curr;
      cycle.push_back(u);
      const auto& nbrs = sorted_nbrs.at(v);
      const auto it = std::find(nbrs.begin(), nbrs.end(), u);
      const std::size_t back_idx =
          static_cast<std::size_t>(std::distance(nbrs.begin(), it));
      const std::size_t next_v = nbrs[(back_idx + nbrs.size() - 1) % nbrs.size()];
      curr = {v, next_v};
      if (cycle.size() > half_edges.size() + 2) {
        return std::nullopt;
      }
    }
    if (curr != start_edge || cycle.size() < 3) {
      continue;
    }
    std::vector<Vec2> ring_uv;
    ring_uv.reserve(cycle.size());
    for (std::size_t idx : cycle) {
      ring_uv.push_back(pts_uv[idx]);
    }
    if (signed_area_2d(ring_uv) > 1.0e-12) {
      std::vector<Vec3> loop_xyz;
      loop_xyz.reserve(cycle.size());
      for (std::size_t idx : cycle) {
        loop_xyz.push_back(nodes[idx]);
      }
      loops.push_back(std::move(loop_xyz));
    }
  }
  return std::pair{std::move(loops), std::move(dangling_chains)};
}

ROCKBLOCKS_INLINE std::optional<SectionGraph> build_section_graph(
    const std::vector<std::vector<Vec3>>& segments_xyz,
    const std::vector<Vec3>& initial_isolated,
    double epsilon,
    const LocalFrame& frame) {
  std::vector<Vec3> nodes;
  std::set<std::pair<std::size_t, std::size_t>> edges;
  std::vector<Vec3> isolated;

  const auto node_for = [&](const Vec3& pt) -> std::optional<std::size_t> {
    if (nodes.empty()) {
      nodes.push_back(pt);
      return std::size_t{0};
    }
    std::size_t nearest = 0;
    double best_d = (pt - nodes[0]).norm();
    for (std::size_t i = 1; i < nodes.size(); ++i) {
      const double d = (pt - nodes[i]).norm();
      if (d < best_d) {
        best_d = d;
        nearest = i;
      }
    }
    if (best_d <= epsilon) {
      return nearest;
    }
    if (best_d <= 10.0 * epsilon) {
      return std::nullopt;
    }
    nodes.push_back(pt);
    return nodes.size() - 1;
  };

  for (const auto& seg : segments_xyz) {
    const auto first = node_for(seg[0]);
    const auto second = node_for(seg[1]);
    if (!first.has_value() || !second.has_value()) {
      return std::nullopt;
    }
    if (*first == *second) {
      isolated.push_back(nodes[*first]);
      continue;
    }
    edges.insert({std::min(*first, *second), std::max(*first, *second)});
  }
  for (const Vec3& pt : initial_isolated) {
    if (!node_for(pt).has_value()) {
      return std::nullopt;
    }
  }

  std::vector<std::set<std::size_t>> adj(nodes.size());
  for (const auto& [u, v] : edges) {
    adj[u].insert(v);
    adj[v].insert(u);
  }
  for (const auto& nbrs : adj) {
    if (nbrs.size() > 2) {
      auto planar = planar_face_loops_xyz(nodes, edges, frame);
      if (!planar.has_value()) {
        return std::nullopt;
      }
      return SectionGraph{
          std::move(planar->first),
          std::move(planar->second),
          std::move(isolated)};
    }
  }

  auto unused = edges;
  std::vector<std::vector<Vec3>> loops;
  std::vector<std::vector<Vec3>> chains;
  while (!unused.empty()) {
    std::set<std::size_t> active_nodes;
    for (const auto& [u, v] : unused) {
      active_nodes.insert(u);
      active_nodes.insert(v);
    }
    std::optional<std::size_t> start;
    for (std::size_t node : active_nodes) {
      std::size_t deg = 0;
      for (std::size_t nbr : adj[node]) {
        if (unused.contains({std::min(node, nbr), std::max(node, nbr)})) {
          ++deg;
        }
      }
      if (deg == 1) {
        start = node;
        break;
      }
    }
    if (!start.has_value()) {
      start = *active_nodes.begin();
    }
    std::vector<std::size_t> path{*start};
    std::size_t curr = *start;
    bool closed = false;
    while (true) {
      std::optional<std::size_t> next_node;
      for (std::size_t nbr : adj[curr]) {
        if (unused.contains({std::min(curr, nbr), std::max(curr, nbr)})) {
          next_node = nbr;
          break;
        }
      }
      if (!next_node.has_value()) {
        break;
      }
      unused.erase({std::min(curr, *next_node), std::max(curr, *next_node)});
      path.push_back(*next_node);
      if (*next_node == *start) {
        closed = true;
        break;
      }
      curr = *next_node;
      if (path.size() > edges.size() + 2) {
        return std::nullopt;
      }
    }
    std::vector<Vec3> coords;
    coords.reserve(path.size());
    for (std::size_t idx : path) {
      coords.push_back(nodes[idx]);
    }
    if (closed) {
      coords.pop_back();
      loops.push_back(std::move(coords));
    } else if (coords.size() >= 2) {
      chains.push_back(std::move(coords));
    }
  }
  for (std::size_t i = 0; i < adj.size(); ++i) {
    if (adj[i].empty()) {
      const bool dup = std::any_of(
          isolated.begin(),
          isolated.end(),
          [&](const Vec3& e) { return (nodes[i] - e).norm() <= epsilon; });
      if (!dup) {
        isolated.push_back(nodes[i]);
      }
    }
  }
  return SectionGraph{
      std::move(loops), std::move(chains), std::move(isolated)};
}

ROCKBLOCKS_INLINE std::optional<Vec2> ring_sample(
    const std::vector<Vec2>& ring_uv,
    double area_tolerance) {
  const auto tris = triangulate_polygon_2d(ring_uv, area_tolerance);
  if (!tris.has_value() || tris->empty()) {
    return std::nullopt;
  }
  const auto& t = (*tris)[0];
  return (ring_uv[t[0]] + ring_uv[t[1]] + ring_uv[t[2]]) / 3.0;
}

ROCKBLOCKS_INLINE bool same_uv_polygon(
    const std::vector<Vec2>& first,
    const std::vector<Vec2>& second,
    double epsilon) {
  if (first.size() != second.size()) {
    return false;
  }
  const std::size_t n = first.size();
  for (int rev = 0; rev < 2; ++rev) {
    std::vector<Vec2> ordered = second;
    if (rev == 1) {
      std::reverse(ordered.begin(), ordered.end());
    }
    for (std::size_t offset = 0; offset < n; ++offset) {
      bool match = true;
      for (std::size_t i = 0; i < n; ++i) {
        if ((first[i] - ordered[(i + offset) % n]).norm() > epsilon) {
          match = false;
          break;
        }
      }
      if (match) {
        return true;
      }
    }
  }
  return false;
}

}  // namespace embedding_clip_detail

ROCKBLOCKS_INLINE OperationResult<std::vector<BlockFaceMesh>> block_face_meshes(
    const BlockCandidate& block,
    const CandidateBlockSystem& system,
    bool faces_with_holes) {
  using namespace embedding_clip_detail;
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }
  std::vector<ShellId> shell_ids{block.outer_shell_id};
  shell_ids.insert(
      shell_ids.end(),
      block.cavity_shell_ids.begin(),
      block.cavity_shell_ids.end());
  for (ShellId sid : shell_ids) {
    if (!shells.contains(sid)) {
      return diagnostic_result<std::vector<BlockFaceMesh>>(
          OperationStatus::Failed,
          "INVALID_EDGE_INCIDENCE",
          "Block references an unknown shell");
    }
  }

  std::map<VertexId, Vec3> vertices;
  for (const Vertex& v : system.arrangement.network.vertices.vertices) {
    vertices.emplace(v.vertex_id, v.xyz);
  }
  std::map<EdgeId, const DirectedEdge*> edges;
  for (const DirectedEdge& e : system.arrangement.network.edges) {
    edges.emplace(e.edge_id, &e);
  }
  std::map<FaceId, const FacePatch*> faces;
  for (const FacePatch& f : system.arrangement.faces) {
    faces.emplace(f.face_id, &f);
  }

  std::vector<BlockFaceMesh> result;
  std::set<std::pair<FaceId, int>> seen;
  for (ShellId sid : shell_ids) {
    for (const FaceUse& fu : shells.at(sid)->face_uses) {
      if (!seen.insert({fu.face_id, fu.orientation}).second) {
        continue;
      }
      const auto f_it = faces.find(fu.face_id);
      if (f_it == faces.end()) {
        return diagnostic_result<std::vector<BlockFaceMesh>>(
            OperationStatus::Failed,
            "INVALID_EDGE_INCIDENCE",
            "Block shell references an unknown face");
      }
      const FacePatch& face = *f_it->second;
      if (!face.inner_loops.empty() && !faces_with_holes) {
        return diagnostic_result<std::vector<BlockFaceMesh>>(
            OperationStatus::Unsupported,
            "UNSUPPORTED_GEOMETRY",
            "Block clipping requires faces_with_holes for holed faces");
      }
      const auto outer = extract_loop(
          face.outer_loop.edge_ids, fu.orientation, edges, vertices);
      if (!outer.has_value()) {
        return diagnostic_result<std::vector<BlockFaceMesh>>(
            OperationStatus::Failed,
            "INVALID_EDGE_INCIDENCE",
            "Unable to resolve a block face outer loop");
      }
      std::vector<std::vector<Vec3>> holes;
      for (const EdgeLoop& inner_loop : face.inner_loops) {
        const auto hole = extract_loop(
            inner_loop.edge_ids, fu.orientation, edges, vertices);
        if (!hole.has_value()) {
          return diagnostic_result<std::vector<BlockFaceMesh>>(
              OperationStatus::Failed,
              "INVALID_EDGE_INCIDENCE",
              "Unable to resolve a block face inner loop");
        }
        holes.push_back(*hole);
      }
      const auto triangles =
          shell_grouping_detail::triangulate_3d(*outer, holes, 1.0e-20);
      if (triangles.empty()) {
        return diagnostic_result<std::vector<BlockFaceMesh>>(
            OperationStatus::Failed,
            "DEGENERATE_FACE",
            "Unable to triangulate a block face for clipping");
      }
      result.push_back(BlockFaceMesh{
          face.face_id, *outer, triangles, !face.inner_loops.empty()});
    }
  }
  return OperationResult<std::vector<BlockFaceMesh>>::ok(std::move(result));
}

ROCKBLOCKS_INLINE OperationResult<SurfaceClipResult>
clip_surface_to_face_triangles(
    const PolygonRegion& surface,
    const std::vector<std::array<Vec3, 3>>& triangles_xyz,
    double position_tolerance,
    double area_tolerance) {
  using namespace embedding_clip_detail;
  const auto src_tris = surface_triangles_2d(surface, area_tolerance);
  if (!src_tris.has_value()) {
    return diagnostic_result<SurfaceClipResult>(
        OperationStatus::Failed,
        "INPUT_DEGENERATE_FACE",
        "Unable to triangulate the source fracture polygon");
  }
  const Vec3 normal = surface.frame.basis_xyz.col(2);
  const Vec3& origin = surface.frame.origin_xyz;
  std::vector<SurfaceRegion> area_regions;
  std::vector<std::vector<Vec3>> lines;
  std::vector<Vec3> points;

  for (const auto& tri : triangles_xyz) {
    const double d0 = (tri[0] - origin).dot(normal);
    const double d1 = (tri[1] - origin).dot(normal);
    const double d2 = (tri[2] - origin).dot(normal);
    const double d_min = std::min({d0, d1, d2});
    const double d_max = std::max({d0, d1, d2});
    if (d_max - d_min > position_tolerance) {
      continue;
    }
    const double offset = std::max({std::abs(d0), std::abs(d1), std::abs(d2)});
    if (offset > position_tolerance && offset <= 10.0 * position_tolerance) {
      return diagnostic_result<SurfaceClipResult>(
          OperationStatus::Uncertain,
          "UNCERTAIN_GEOMETRIC_PREDICATE",
          "Block face lies in the positional uncertainty band");
    }
    if (offset > position_tolerance) {
      continue;
    }
    const std::array<Vec2, 3> tri_uv{
        project_to_uv(surface.frame, tri[0]),
        project_to_uv(surface.frame, tri[1]),
        project_to_uv(surface.frame, tri[2])};
    for (const auto& src_tri : *src_tris) {
      append_intersection(
          src_tri,
          tri_uv,
          surface,
          position_tolerance,
          area_tolerance,
          area_regions,
          lines,
          points);
    }
  }
  return OperationResult<SurfaceClipResult>::ok(SurfaceClipResult(
      std::move(area_regions), std::move(lines), std::move(points)));
}

ROCKBLOCKS_INLINE OperationResult<SurfaceClipResult> clip_surface_to_block(
    const SurfaceRegion& surface_region,
    const BlockCandidate& block,
    const CandidateBlockSystem& system,
    bool faces_with_holes,
    bool multiple_shells,
    double position_tolerance,
    double area_tolerance,
    const PointInBlockFn& point_in_block = nullptr) {
  using namespace embedding_clip_detail;
  const auto* surface = std::get_if<PolygonRegion>(&surface_region);
  if (surface == nullptr) {
    return diagnostic_result<SurfaceClipResult>(
        OperationStatus::Unsupported,
        "UNSUPPORTED_GEOMETRY",
        "EllipseRegion clipping is unsupported; polygonize the ellipse first");
  }
  if (!block.cavity_shell_ids.empty() && !multiple_shells) {
    return diagnostic_result<SurfaceClipResult>(
        OperationStatus::Unsupported,
        "UNSUPPORTED_MULTIPLE_SHELLS",
        "Clipping blocks with cavity shells requires multiple_shells");
  }

  const auto faces_res = block_face_meshes(block, system, faces_with_holes);
  if (!faces_res.succeeded() || !faces_res.value.has_value()) {
    return OperationResult<SurfaceClipResult>::fail(
        faces_res.status, faces_res.diagnostics);
  }
  const auto& faces = *faces_res.value;
  const auto src_tris = surface_triangles_2d(*surface, area_tolerance);
  if (!src_tris.has_value()) {
    return diagnostic_result<SurfaceClipResult>(
        OperationStatus::Failed,
        "INPUT_DEGENERATE_FACE",
        "Unable to triangulate the source fracture polygon");
  }

  const auto planes = convex_halfspaces(block, faces, position_tolerance);
  if (planes.has_value()) {
    return fast_convex_clip(
        *surface, *src_tris, *planes, position_tolerance, area_tolerance);
  }

  // Non-convex block sectioning path.
  std::vector<std::vector<Vec3>> segments_xyz;
  std::vector<Vec3> isolated;
  for (const BlockFaceMesh& face : faces) {
    for (const auto& tri : face.triangles_xyz) {
      const auto sliced = slice_triangle(tri, *surface, position_tolerance);
      if (!sliced.has_value()) {
        return diagnostic_result<SurfaceClipResult>(
            OperationStatus::Uncertain,
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "Block-face section lies in the positional uncertainty band");
      }
      for (const auto& item : *sliced) {
        if (item.size() == 1) {
          isolated.push_back(item[0]);
        } else {
          segments_xyz.push_back(item);
        }
      }
    }
  }

  const auto graph = build_section_graph(
      segments_xyz, isolated, position_tolerance, surface->frame);
  if (!graph.has_value()) {
    return diagnostic_result<SurfaceClipResult>(
        OperationStatus::Uncertain,
        "UNCERTAIN_GEOMETRIC_PREDICATE",
        "Block-plane section has ambiguous vertex or edge incidence");
  }

  std::vector<std::vector<Vec2>> loops_uv;
  loops_uv.reserve(graph->loops_xyz.size());
  std::vector<double> ring_areas;
  ring_areas.reserve(graph->loops_xyz.size());
  std::vector<Vec2> samples;
  samples.reserve(graph->loops_xyz.size());
  for (const auto& loop_xyz : graph->loops_xyz) {
    std::vector<Vec2> uv;
    uv.reserve(loop_xyz.size());
    for (const Vec3& p : loop_xyz) {
      uv.push_back(project_to_uv(surface->frame, p));
    }
    ring_areas.push_back(polygon_area_2d(uv));
    const auto sample = ring_sample(uv, area_tolerance);
    if (!sample.has_value()) {
      return diagnostic_result<SurfaceClipResult>(
          OperationStatus::Uncertain,
          "UNCERTAIN_GEOMETRIC_PREDICATE",
          "Unable to find an interior sample for a block-plane section loop");
    }
    samples.push_back(*sample);
    loops_uv.push_back(std::move(uv));
  }

  // Default point-in-block classifier if none provided.
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }
  const auto classify_pt = [&](const Vec3& pt) -> OperationResult<int> {
    if (point_in_block != nullptr) {
      return point_in_block(pt, block, system);
    }
    const auto loc = verification_block_detail::point_in_block_status(
        pt, block, shells, lookup, position_tolerance, area_tolerance);
    if (!loc.has_value()) {
      return diagnostic_result<int>(
          OperationStatus::Uncertain,
          "UNCERTAIN_GEOMETRIC_PREDICATE",
          "Point-in-block classification failed");
    }
    return OperationResult<int>::ok(*loc);
  };

  std::vector<int> classifications;
  classifications.reserve(samples.size());
  for (const Vec2& sample : samples) {
    const Vec3 xyz = to_xyz(*surface, sample);
    const auto cls = classify_pt(xyz);
    if (!cls.succeeded() || !cls.value.has_value()) {
      return OperationResult<SurfaceClipResult>::fail(
          cls.status, cls.diagnostics);
    }
    classifications.push_back(*cls.value);
  }

  std::vector<std::optional<std::size_t>> parents(loops_uv.size(), std::nullopt);
  for (std::size_t i = 0; i < samples.size(); ++i) {
    std::optional<std::size_t> best_parent;
    for (std::size_t j = 0; j < loops_uv.size(); ++j) {
      if (i == j || ring_areas[j] <= ring_areas[i]) {
        continue;
      }
      const int rel = predicates::point_in_polygon_exact(samples[i], loops_uv[j]);
      if (rel == 0) {
        return diagnostic_result<SurfaceClipResult>(
            OperationStatus::Uncertain,
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "Block-plane section loops have ambiguous containment");
      }
      if (rel > 0) {
        if (!best_parent.has_value() ||
            ring_areas[j] < ring_areas[*best_parent]) {
          best_parent = j;
        }
      }
    }
    parents[i] = best_parent;
  }

  std::vector<std::vector<Vec2>> boundary_extra_rings;
  for (std::size_t i = 0; i < classifications.size(); ++i) {
    if (classifications[i] != 0) {
      continue;
    }
    const auto parent = parents[i];
    if (!block.cavity_shell_ids.empty()) {
      classifications[i] = parent.has_value() ? -1 : 1;
      if (parent.has_value()) {
        boundary_extra_rings.push_back(loops_uv[i]);
      }
    } else {
      classifications[i] = parent.has_value() ? 1 : -1;
    }
  }

  std::vector<std::array<Vec2, 3>> section_tris;
  for (const auto& boundary : boundary_extra_rings) {
    const auto tris = triangulate_polygon_2d(boundary, area_tolerance);
    if (!tris.has_value()) {
      return diagnostic_result<SurfaceClipResult>(
          OperationStatus::Uncertain,
          "UNCERTAIN_GEOMETRIC_PREDICATE",
          "Unable to triangulate a block boundary section");
    }
    for (const auto& t : *tris) {
      section_tris.push_back({boundary[t[0]], boundary[t[1]], boundary[t[2]]});
    }
  }

  for (std::size_t outer_idx = 0; outer_idx < loops_uv.size(); ++outer_idx) {
    if (classifications[outer_idx] != 1) {
      continue;
    }
    std::vector<std::span<const Vec2>> holes;
    std::vector<Vec2> combined_pts = loops_uv[outer_idx];
    for (std::size_t idx = 0; idx < classifications.size(); ++idx) {
      if (classifications[idx] != -1) {
        continue;
      }
      auto parent = parents[idx];
      while (parent.has_value() && classifications[*parent] != 1) {
        parent = parents[*parent];
      }
      if (parent.has_value() && *parent == outer_idx) {
        holes.emplace_back(loops_uv[idx]);
        combined_pts.insert(
            combined_pts.end(), loops_uv[idx].begin(), loops_uv[idx].end());
      }
    }
    const auto tris = triangulate_polygon_with_holes_2d(
        loops_uv[outer_idx], holes, area_tolerance);
    if (!tris.has_value()) {
      return diagnostic_result<SurfaceClipResult>(
          OperationStatus::Uncertain,
          "UNCERTAIN_GEOMETRIC_PREDICATE",
          "Unable to triangulate a block-plane section with its holes");
    }
    for (const auto& t : *tris) {
      section_tris.push_back(
          {combined_pts[t[0]], combined_pts[t[1]], combined_pts[t[2]]});
    }
  }

  std::vector<SurfaceRegion> regions;
  std::vector<std::vector<Vec3>> lines = graph->chains_xyz;
  std::vector<Vec3> points = graph->isolated_points_xyz;
  for (const auto& src_tri : *src_tris) {
    for (const auto& sec_tri : section_tris) {
      append_intersection(
          src_tri,
          sec_tri,
          *surface,
          position_tolerance,
          area_tolerance,
          regions,
          lines,
          points);
    }
  }

  std::vector<SurfaceRegion> unique_regions;
  for (SurfaceRegion& reg : regions) {
    const auto& poly = std::get<PolygonRegion>(reg);
    const bool dup = std::any_of(
        unique_regions.begin(),
        unique_regions.end(),
        [&](const SurfaceRegion& existing) {
          return same_uv_polygon(
              poly.outer_loop_uv,
              std::get<PolygonRegion>(existing).outer_loop_uv,
              position_tolerance);
        });
    if (!dup) {
      unique_regions.push_back(std::move(reg));
    }
  }
  return OperationResult<SurfaceClipResult>::ok(SurfaceClipResult(
      std::move(unique_regions), std::move(lines), std::move(points)));
}

}  // namespace rockblocks
