#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/core/spatial_index.hpp>
#include <rockblocks/core/triangulation.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/verification.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>

namespace rockblocks {

namespace verification_geometry_detail {

using Triangle3 = shell_grouping_detail::Triangle3;

ROCKBLOCKS_INLINE double point_segment_distance_3d(
    const Vec3& point,
    const Vec3& start,
    const Vec3& end) {
  const Vec3 seg = end - start;
  const double len_sq = seg.squaredNorm();
  if (len_sq == 0.0) {
    return (point - start).norm();
  }
  const double t = std::clamp((point - start).dot(seg) / len_sq, 0.0, 1.0);
  return (point - (start + t * seg)).norm();
}

ROCKBLOCKS_INLINE double point_segment_distance_2d(
    const Vec2& point,
    const Vec2& start,
    const Vec2& end) {
  const Vec2 seg = end - start;
  const double len_sq = seg.squaredNorm();
  if (len_sq == 0.0) {
    return (point - start).norm();
  }
  const double t = std::clamp((point - start).dot(seg) / len_sq, 0.0, 1.0);
  return (point - (start + t * seg)).norm();
}

ROCKBLOCKS_INLINE bool segments_intersect_2d_tol(
    const Vec2& a0,
    const Vec2& a1,
    const Vec2& b0,
    const Vec2& b1,
    double tol) {
  if (std::max(a0[0], a1[0]) + tol < std::min(b0[0], b1[0]) ||
      std::max(b0[0], b1[0]) + tol < std::min(a0[0], a1[0]) ||
      std::max(a0[1], a1[1]) + tol < std::min(b0[1], b1[1]) ||
      std::max(b0[1], b1[1]) + tol < std::min(a0[1], a1[1])) {
    return false;
  }
  if (point_segment_distance_2d(a0, b0, b1) <= tol ||
      point_segment_distance_2d(a1, b0, b1) <= tol ||
      point_segment_distance_2d(b0, a0, a1) <= tol ||
      point_segment_distance_2d(b1, a0, a1) <= tol) {
    return true;
  }
  const auto orient = [](const Vec2& p, const Vec2& q, const Vec2& r) {
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]);
  };
  const double o1 = orient(a0, a1, b0);
  const double o2 = orient(a0, a1, b1);
  const double o3 = orient(b0, b1, a0);
  const double o4 = orient(b0, b1, a1);
  return ((o1 > 0.0 && o2 < 0.0) || (o1 < 0.0 && o2 > 0.0)) &&
         ((o3 > 0.0 && o4 < 0.0) || (o3 < 0.0 && o4 > 0.0));
}

ROCKBLOCKS_INLINE std::optional<Vec3> newell_unit_normal(
    const std::vector<Vec3>& points) {
  if (points.size() < 3) {
    return std::nullopt;
  }
  const Vec3& anchor = points.front();
  Vec3 normal = Vec3::Zero();
  for (std::size_t i = 0; i < points.size(); ++i) {
    const Vec3 a = points[i] - anchor;
    const Vec3 b = points[(i + 1) % points.size()] - anchor;
    normal += a.cross(b);
  }
  const double norm = normal.norm();
  if (norm == 0.0) {
    return std::nullopt;
  }
  return normal / norm;
}

ROCKBLOCKS_INLINE std::vector<Vec2> clip_convex_2d(
    std::vector<Vec2> subject,
    const std::vector<Vec2>& clip) {
  const std::size_t count = clip.size();
  for (std::size_t idx = 0; idx < count; ++idx) {
    if (subject.empty()) {
      return {};
    }
    const Vec2& a = clip[idx];
    const Vec2& b = clip[(idx + 1) % count];
    const Vec2 edge = b - a;
    const auto inside = [&](const Vec2& pt) {
      return edge[0] * (pt[1] - a[1]) - edge[1] * (pt[0] - a[0]);
    };
    const auto intersect = [&](const Vec2& p, const Vec2& q) {
      const Vec2 dp = q - p;
      const double denom = edge[0] * dp[1] - edge[1] * dp[0];
      if (std::abs(denom) <= 1.0e-30) {
        return q;
      }
      const double t =
          (edge[0] * (a[1] - p[1]) - edge[1] * (a[0] - p[0])) / denom;
      return Vec2(p + t * dp);
    };
    std::vector<Vec2> next_output;
    Vec2 s = subject.back();
    double s_val = inside(s);
    for (const Vec2& e : subject) {
      const double e_val = inside(e);
      if (e_val >= 0.0) {
        if (s_val < 0.0) {
          next_output.push_back(intersect(s, e));
        }
        next_output.push_back(e);
      } else if (s_val >= 0.0) {
        next_output.push_back(intersect(s, e));
      }
      s = e;
      s_val = e_val;
    }
    subject = std::move(next_output);
  }
  return subject;
}

ROCKBLOCKS_INLINE std::optional<std::pair<double, double>> tri_plane_interval(
    const Triangle3& tri,
    const Vec3& other_origin,
    const Vec3& other_normal,
    const Vec3& line_origin,
    const Vec3& line_dir,
    double pos_tol) {
  const std::array<double, 3> dists{
      other_normal.dot(tri[0] - other_origin),
      other_normal.dot(tri[1] - other_origin),
      other_normal.dot(tri[2] - other_origin)};
  const double band = 10.0 * pos_tol;
  const double min_d = std::min({dists[0], dists[1], dists[2]});
  const double max_d = std::max({dists[0], dists[1], dists[2]});
  if (min_d > band || max_d < -band) {
    return std::nullopt;
  }
  std::vector<Vec3> hits;
  hits.reserve(6);
  for (std::size_t i = 0; i < 3; ++i) {
    const Vec3& p = tri[i];
    const Vec3& q = tri[(i + 1) % 3];
    const double sp = dists[i];
    const double sq = dists[(i + 1) % 3];
    if (std::abs(sp) <= band) {
      hits.push_back(p);
    }
    if ((sp > band && sq < -band) || (sp < -band && sq > band)) {
      const double t = sp / (sp - sq);
      hits.push_back(p + t * (q - p));
    } else if (std::abs(sp) <= band && std::abs(sq) <= band) {
      hits.push_back(q);
    } else if (std::abs(sq) <= band) {
      hits.push_back(q);
    }
  }
  if (hits.empty()) {
    return std::nullopt;
  }
  double lo = (hits.front() - line_origin).dot(line_dir);
  double hi = lo;
  for (std::size_t i = 1; i < hits.size(); ++i) {
    const double param = (hits[i] - line_origin).dot(line_dir);
    lo = std::min(lo, param);
    hi = std::max(hi, param);
  }
  return std::pair{lo, hi};
}

ROCKBLOCKS_INLINE bool point_on_face_boundary(
    const Vec3& point,
    const std::vector<std::pair<Vec3, Vec3>>& face_segments,
    double tol) {
  for (const auto& [seg_a, seg_b] : face_segments) {
    if (point_segment_distance_3d(point, seg_a, seg_b) <= tol) {
      return true;
    }
  }
  return false;
}

ROCKBLOCKS_INLINE bool triangles_intersect_detail(
    const Triangle3& first,
    const Triangle3& second,
    const std::vector<std::pair<Vec3, Vec3>>& first_segments,
    const std::vector<std::pair<Vec3, Vec3>>& second_segments,
    double pos_tol,
    double area_tol,
    double angle_tol) {
  const Vec3 n1_raw = (first[1] - first[0]).cross(first[2] - first[0]);
  const Vec3 n2_raw = (second[1] - second[0]).cross(second[2] - second[0]);
  const double n1_norm = n1_raw.norm();
  const double n2_norm = n2_raw.norm();
  if (n1_norm <= 2.0 * area_tol || n2_norm <= 2.0 * area_tol) {
    return false;
  }
  const Vec3 n1 = n1_raw / n1_norm;
  const Vec3 n2 = n2_raw / n2_norm;

  const Vec3 cross = n1.cross(n2);
  const double cross_norm = cross.norm();
  const double coplanar_angle_tol = std::max(angle_tol, 1.0e-9);

  if (cross_norm <= coplanar_angle_tol) {
    double max_plane_dist = 0.0;
    for (const Vec3& pt : second) {
      max_plane_dist = std::max(max_plane_dist, std::abs(n1.dot(pt - first[0])));
    }
    if (max_plane_dist > 10.0 * pos_tol) {
      return false;
    }
    const std::array<Vec3, 3> axes{Vec3::UnitX(), Vec3::UnitY(), Vec3::UnitZ()};
    Vec3 best_axis = axes[0];
    double best_norm = axes[0].cross(n1).norm();
    for (std::size_t i = 1; i < 3; ++i) {
      const double candidate = axes[i].cross(n1).norm();
      if (candidate > best_norm) {
        best_norm = candidate;
        best_axis = axes[i];
      }
    }
    Vec3 u = best_axis - best_axis.dot(n1) * n1;
    u.normalize();
    const Vec3 v = n1.cross(u);
    const Vec3& origin = first[0];
    std::vector<Vec2> tri1_2d;
    std::vector<Vec2> tri2_2d;
    tri1_2d.reserve(3);
    tri2_2d.reserve(3);
    for (const Vec3& pt : first) {
      tri1_2d.emplace_back((pt - origin).dot(u), (pt - origin).dot(v));
    }
    for (const Vec3& pt : second) {
      tri2_2d.emplace_back((pt - origin).dot(u), (pt - origin).dot(v));
    }
    if (polygon_signed_area_2d(tri1_2d) < 0.0) {
      std::reverse(tri1_2d.begin(), tri1_2d.end());
    }
    if (polygon_signed_area_2d(tri2_2d) < 0.0) {
      std::reverse(tri2_2d.begin(), tri2_2d.end());
    }
    const std::vector<Vec2> clipped = clip_convex_2d(std::move(tri1_2d), tri2_2d);
    return clipped.size() >= 3 && std::abs(polygon_signed_area_2d(clipped)) > area_tol;
  }

  const Vec3 line_dir = cross / cross_norm;
  Mat3 mat;
  mat.row(0) = n1.transpose();
  mat.row(1) = n2.transpose();
  mat.row(2) = line_dir.transpose();
  if (std::abs(mat.determinant()) <= 1.0e-18) {
    return false;
  }
  const Vec3 rhs(n1.dot(first[0]), n2.dot(second[0]), line_dir.dot(first[0]));
  const Vec3 line_origin = mat.inverse() * rhs;

  const auto iv1 = tri_plane_interval(first, second[0], n2, line_origin, line_dir, pos_tol);
  if (!iv1.has_value()) {
    return false;
  }
  const auto iv2 = tri_plane_interval(second, first[0], n1, line_origin, line_dir, pos_tol);
  if (!iv2.has_value()) {
    return false;
  }

  const double lo = std::max(iv1->first, iv2->first);
  const double hi = std::min(iv1->second, iv2->second);
  if (hi - lo <= 10.0 * pos_tol) {
    return false;
  }

  const double edge_band = std::max(10.0 * pos_tol, 1.0e-12);
  for (double frac : {0.25, 0.5, 0.75}) {
    const Vec3 sample_pt = line_origin + (lo + frac * (hi - lo)) * line_dir;
    const bool on_first = point_on_face_boundary(sample_pt, first_segments, edge_band);
    const bool on_second = point_on_face_boundary(sample_pt, second_segments, edge_band);
    if (!(on_first && on_second)) {
      return true;
    }
  }
  return false;
}

}  // namespace verification_geometry_detail

ROCKBLOCKS_INLINE CheckResult check_geometric_incidence(
    const CandidateBlockSystem& system,
    const WorkingModel& working,
    const GeometryBackend& backend) {
  if (system.model_revision != working.model_revision ||
      system.arrangement.model_revision != system.model_revision ||
      system.arrangement.network.model_revision != system.model_revision ||
      system.arrangement.network.vertices.model_revision != system.model_revision) {
    return CheckResult(
        "geometry.incidence",
        CheckStatus::Fail,
        "revision consistency",
        {Diagnostic(
            "REVISION_MISMATCH",
            Severity::Error,
            "verification.geometry_checks",
            "Candidate, arrangement, network, or working revisions differ")});
  }

  const double pos_tol = backend.tolerances().position_residual_m;
  std::map<VertexId, Vec3> vertices;
  for (const Vertex& vertex : system.arrangement.network.vertices.vertices) {
    if (!is_finite(vertex.xyz)) {
      return CheckResult(
          "geometry.incidence",
          CheckStatus::Fail,
          "vertex coordinate validation",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.geometry_checks",
              "Vertex contains non-finite coordinates")});
    }
    vertices.emplace(vertex.vertex_id, vertex.xyz);
  }

  std::map<EdgeId, const DirectedEdge*> edge_by_id;
  for (const DirectedEdge& edge : system.arrangement.network.edges) {
    edge_by_id.emplace(edge.edge_id, &edge);
    const auto s_it = vertices.find(edge.start_vertex_id);
    const auto e_it = vertices.find(edge.end_vertex_id);
    if (edge.start_vertex_id == edge.end_vertex_id ||
        s_it == vertices.end() ||
        e_it == vertices.end() ||
        (e_it->second - s_it->second).norm() <= pos_tol) {
      return CheckResult(
          "geometry.incidence",
          CheckStatus::Fail,
          "edge endpoint and length validation",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.geometry_checks",
              "Edge has invalid or degenerate endpoint references")});
    }
  }

  std::map<SurfaceId, const CuttingSurface*> working_surfaces;
  for (const CuttingSurface& surface : working.surfaces) {
    working_surfaces.emplace(surface.surface_id, &surface);
  }

  for (const FacePatch& face : system.arrangement.faces) {
    if (!face.inner_loops.empty() && !backend.capabilities().faces_with_holes) {
      return CheckResult(
          "geometry.incidence",
          CheckStatus::Indeterminate,
          "P0 no-holes face loop check",
          {Diagnostic(
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              "verification.geometry_checks",
              "Face inner hole loops are outside P0")});
    }

    const auto& edge_ids = face.outer_loop.edge_ids;
    if (edge_ids.size() < 3) {
      return CheckResult(
          "geometry.incidence",
          CheckStatus::Fail,
          "face edge reference validation",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.geometry_checks",
              "Face has fewer than three boundary edges")});
    }

    std::vector<const DirectedEdge*> loop_edges;
    loop_edges.reserve(edge_ids.size());
    for (EdgeId edge_id : edge_ids) {
      const auto edge_it = edge_by_id.find(edge_id);
      if (edge_it == edge_by_id.end()) {
        return CheckResult(
            "geometry.incidence",
            CheckStatus::Fail,
            "face edge existence check",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Face references unknown EdgeId " + std::to_string(edge_id))});
      }
      loop_edges.push_back(edge_it->second);
    }

    for (std::size_t idx = 0; idx < loop_edges.size(); ++idx) {
      if (loop_edges[idx]->end_vertex_id !=
          loop_edges[(idx + 1) % loop_edges.size()]->start_vertex_id) {
        return CheckResult(
            "geometry.incidence",
            CheckStatus::Fail,
            "face boundary loop chaining",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Face " + std::to_string(face.face_id) +
                    " boundary loop is not chained")});
      }
    }

    std::vector<Vec3> polygon;
    polygon.reserve(loop_edges.size());
    for (const DirectedEdge* edge : loop_edges) {
      polygon.push_back(vertices.at(edge->start_vertex_id));
    }

    const std::optional<Vec3> face_normal =
        verification_geometry_detail::newell_unit_normal(polygon);
    if (!face_normal.has_value()) {
      return CheckResult(
          "geometry.incidence",
          CheckStatus::Fail,
          "face coplanarity check",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.geometry_checks",
              "Face " + std::to_string(face.face_id) +
                  " has degenerate area/normal")});
    }

    const Vec3& anchor = polygon.front();
    for (const Vec3& pt : polygon) {
      if (std::abs((pt - anchor).dot(*face_normal)) > 10.0 * pos_tol) {
        return CheckResult(
            "geometry.incidence",
            CheckStatus::Fail,
            "face coplanarity residual check",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Face " + std::to_string(face.face_id) +
                    " vertices deviate from a single plane")});
      }
    }

    for (const EdgeLoop& inner_loop : face.inner_loops) {
      if (inner_loop.edge_ids.size() < 3) {
        return CheckResult(
            "geometry.incidence",
            CheckStatus::Fail,
            "inner hole loop edge count check",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Face " + std::to_string(face.face_id) +
                    " inner loop has fewer than three edges")});
      }
      std::vector<const DirectedEdge*> inner_edges;
      inner_edges.reserve(inner_loop.edge_ids.size());
      for (EdgeId eid : inner_loop.edge_ids) {
        const auto it = edge_by_id.find(eid);
        if (it == edge_by_id.end()) {
          return CheckResult(
              "geometry.incidence",
              CheckStatus::Fail,
              "inner hole loop edge existence check",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.geometry_checks",
                  "Face inner loop references unknown EdgeId " +
                      std::to_string(eid))});
        }
        inner_edges.push_back(it->second);
      }
      for (std::size_t idx = 0; idx < inner_edges.size(); ++idx) {
        if (inner_edges[idx]->end_vertex_id !=
            inner_edges[(idx + 1) % inner_edges.size()]->start_vertex_id) {
          return CheckResult(
              "geometry.incidence",
              CheckStatus::Fail,
              "inner hole loop chaining",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.geometry_checks",
                  "Face " + std::to_string(face.face_id) +
                      " inner loop is not chained")});
        }
      }
      for (const DirectedEdge* edge : inner_edges) {
        if (std::abs((vertices.at(edge->start_vertex_id) - anchor)
                         .dot(*face_normal)) > 10.0 * pos_tol) {
          return CheckResult(
              "geometry.incidence",
              CheckStatus::Fail,
              "inner hole loop coplanarity check",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.geometry_checks",
                  "Face " + std::to_string(face.face_id) +
                      " inner loop deviates from face plane")});
        }
      }
    }

    if (!working_surfaces.empty()) {
      if (face.support_surface_ids.empty()) {
        return CheckResult(
            "geometry.incidence",
            CheckStatus::Fail,
            "face support surface linkage",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Face " + std::to_string(face.face_id) +
                    " lacks support_surface_ids")});
      }
      for (SurfaceId sid : face.support_surface_ids) {
        const auto surf_it = working_surfaces.find(sid);
        if (surf_it == working_surfaces.end()) {
          return CheckResult(
              "geometry.incidence",
              CheckStatus::Fail,
              "face support surface lookup",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.geometry_checks",
                  "Face references unknown cutting surface " +
                      std::to_string(sid))});
        }
        const CuttingSurface& surface = *surf_it->second;
        const LocalFrame& frame = geometry_detail::surface_frame(surface.region);
        const Vec3& surf_origin = frame.origin_xyz;
        const Vec3 surf_normal = frame.basis_xyz.col(2);
        for (const Vec3& pt : polygon) {
          if (std::abs((pt - surf_origin).dot(surf_normal)) > 10.0 * pos_tol) {
            return CheckResult(
                "geometry.incidence",
                CheckStatus::Fail,
                "vertex-to-support-plane residual",
                {Diagnostic(
                    "INVALID_EDGE_INCIDENCE",
                    Severity::Error,
                    "verification.geometry_checks",
                    "Vertex of face " + std::to_string(face.face_id) +
                        " lies off support surface " + std::to_string(sid))});
          }
          const OperationResult<int> in_surf =
              backend.point_in_surface(pt, surface.region);
          if (in_surf.status == OperationStatus::Uncertain ||
              in_surf.status == OperationStatus::Unsupported) {
            return CheckResult(
                "geometry.incidence",
                CheckStatus::Indeterminate,
                "point_in_surface support region check",
                in_surf.diagnostics);
          }
          if (!in_surf.succeeded() || !in_surf.value.has_value() ||
              *in_surf.value < 0) {
            std::vector<Diagnostic> diags = in_surf.diagnostics;
            if (diags.empty()) {
              diags.emplace_back(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.geometry_checks",
                  "Vertex of face " + std::to_string(face.face_id) +
                      " falls outside finite support surface " +
                      std::to_string(sid));
            }
            return CheckResult(
                "geometry.incidence",
                CheckStatus::Fail,
                "face vertex containment in finite support polygon",
                std::move(diags));
          }
        }
      }
    }
  }

  return CheckResult(
      "geometry.incidence",
      CheckStatus::Pass,
      "P0 loop chaining, coplanarity, vertex-to-plane, and finite support containment");
}

ROCKBLOCKS_INLINE CheckResult check_self_intersections(
    const CandidateBlockSystem& system,
    const GeometryBackend& backend) {
  const double pos_tol = backend.tolerances().position_residual_m;
  const double area_tol = backend.tolerances().degenerate_area_m2;
  const double angle_tol = backend.tolerances().angle_rad;

  std::map<VertexId, Vec3> vertices;
  for (const Vertex& v : system.arrangement.network.vertices.vertices) {
    vertices.emplace(v.vertex_id, v.xyz);
  }
  std::map<EdgeId, const DirectedEdge*> edges;
  for (const DirectedEdge& e : system.arrangement.network.edges) {
    edges.emplace(e.edge_id, &e);
  }

  struct FaceGeom {
    FaceId face_id;
    std::vector<verification_geometry_detail::Triangle3> triangles;
    std::vector<AABB3> tri_bounds;
    std::vector<std::pair<Vec3, Vec3>> segments;
    AABB3 bounds;
  };
  std::vector<FaceGeom> face_geoms;
  face_geoms.reserve(system.arrangement.faces.size());
  std::vector<AABB3> face_aabbs;
  face_aabbs.reserve(system.arrangement.faces.size());

  for (const FacePatch& face : system.arrangement.faces) {
    const auto& edge_ids = face.outer_loop.edge_ids;
    if (edge_ids.size() < 3) {
      return CheckResult(
          "geometry.self_intersections",
          CheckStatus::Fail,
          "face loop length check",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.geometry_checks",
              "Face loop has fewer than three edges")});
    }
    std::set<EdgeId> edge_id_set(edge_ids.begin(), edge_ids.end());
    if (edge_id_set.size() != edge_ids.size()) {
      return CheckResult(
          "geometry.self_intersections",
          CheckStatus::Fail,
          "face loop repeated-edge detection",
          {Diagnostic(
              "SELF_INTERSECTION",
              Severity::Error,
              "verification.geometry_checks",
              "Face loop repeats an edge")});
    }

    std::vector<Vec3> polygon;
    polygon.reserve(edge_ids.size());
    std::vector<std::pair<Vec3, Vec3>> face_segments;
    face_segments.reserve(edge_ids.size());
    std::set<VertexId> start_vids;
    std::vector<const DirectedEdge*> loop_edges;
    loop_edges.reserve(edge_ids.size());

    for (EdgeId edge_id : edge_ids) {
      const auto edge_it = edges.find(edge_id);
      if (edge_it == edges.end()) {
        return CheckResult(
            "geometry.self_intersections",
            CheckStatus::Fail,
            "face edge existence check",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Face references unknown EdgeId " + std::to_string(edge_id))});
      }
      const DirectedEdge& edge = *edge_it->second;
      if (edge_id_set.contains(edge.reverse_edge_id)) {
        return CheckResult(
            "geometry.self_intersections",
            CheckStatus::Fail,
            "face slit edge detection",
            {Diagnostic(
                "SELF_INTERSECTION",
                Severity::Error,
                "verification.geometry_checks",
                "Face loop contains both an edge and its reverse")});
      }
      const auto s_it = vertices.find(edge.start_vertex_id);
      const auto e_it = vertices.find(edge.end_vertex_id);
      if (s_it == vertices.end() || e_it == vertices.end()) {
        return CheckResult(
            "geometry.self_intersections",
            CheckStatus::Fail,
            "face vertex existence check",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Edge references unknown vertex")});
      }
      loop_edges.push_back(&edge);
      polygon.push_back(s_it->second);
      face_segments.emplace_back(s_it->second, e_it->second);
      start_vids.insert(edge.start_vertex_id);
    }

    for (std::size_t idx = 0; idx < loop_edges.size(); ++idx) {
      if (loop_edges[idx]->end_vertex_id !=
          loop_edges[(idx + 1) % loop_edges.size()]->start_vertex_id) {
        return CheckResult(
            "geometry.self_intersections",
            CheckStatus::Fail,
            "face boundary chaining",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.geometry_checks",
                "Face boundary edges are not chained")});
      }
    }

    if (start_vids.size() != edge_ids.size()) {
      return CheckResult(
          "geometry.self_intersections",
          CheckStatus::Fail,
          "face loop repeated-vertex detection",
          {Diagnostic(
              "SELF_INTERSECTION",
              Severity::Error,
              "verification.geometry_checks",
              "Face loop visits a vertex more than once")});
    }

    const std::optional<Vec3> normal =
        verification_geometry_detail::newell_unit_normal(polygon);
    if (!normal.has_value()) {
      return CheckResult(
          "geometry.self_intersections",
          CheckStatus::Fail,
          "face non-zero normal check",
          {Diagnostic(
              "SELF_INTERSECTION",
              Severity::Error,
              "verification.geometry_checks",
              "Face loop has zero normal / degenerate area")});
    }

    const std::array<Vec3, 3> axes{Vec3::UnitX(), Vec3::UnitY(), Vec3::UnitZ()};
    Vec3 best_axis = axes[0];
    double best_norm = axes[0].cross(*normal).norm();
    for (std::size_t i = 1; i < 3; ++i) {
      const double candidate = axes[i].cross(*normal).norm();
      if (candidate > best_norm) {
        best_norm = candidate;
        best_axis = axes[i];
      }
    }
    Vec3 u = best_axis - best_axis.dot(*normal) * (*normal);
    u.normalize();
    const Vec3 v = normal->cross(u);
    const Vec3& anchor = polygon.front();
    std::vector<Vec2> pts2;
    pts2.reserve(polygon.size());
    for (const Vec3& pt : polygon) {
      pts2.emplace_back((pt - anchor).dot(u), (pt - anchor).dot(v));
    }
    const std::size_t n_pts = pts2.size();
    for (std::size_t first = 0; first < n_pts; ++first) {
      for (std::size_t second = first + 2; second < n_pts; ++second) {
        if (first == 0 && second == n_pts - 1) {
          continue;
        }
        if (verification_geometry_detail::segments_intersect_2d_tol(
                pts2[first],
                pts2[(first + 1) % n_pts],
                pts2[second],
                pts2[(second + 1) % n_pts],
                pos_tol)) {
          return CheckResult(
              "geometry.self_intersections",
              CheckStatus::Fail,
              "2D single-face loop self-intersection check",
              {Diagnostic(
                  "SELF_INTERSECTION",
                  Severity::Error,
                  "verification.geometry_checks",
                  "Face outer loop has self-intersecting edges")});
        }
      }
    }

    std::vector<std::vector<Vec3>> holes;
    for (const EdgeLoop& inner_loop : face.inner_loops) {
      std::vector<Vec3> hole_pts;
      for (EdgeId eid : inner_loop.edge_ids) {
        const auto edge_it = edges.find(eid);
        if (edge_it == edges.end()) {
          continue;
        }
        const auto s_it = vertices.find(edge_it->second->start_vertex_id);
        const auto e_it = vertices.find(edge_it->second->end_vertex_id);
        if (s_it == vertices.end() || e_it == vertices.end()) {
          continue;
        }
        hole_pts.push_back(s_it->second);
        face_segments.emplace_back(s_it->second, e_it->second);
      }
      if (hole_pts.size() >= 3) {
        holes.push_back(std::move(hole_pts));
      }
    }

    const auto triangles =
        shell_grouping_detail::triangulate_3d(polygon, holes, area_tol);
    if (triangles.empty()) {
      return CheckResult(
          "geometry.self_intersections",
          CheckStatus::Fail,
          "face ear-clipping triangulation",
          {Diagnostic(
              "SELF_INTERSECTION",
              Severity::Error,
              "verification.geometry_checks",
              "Face loop could not be triangulated cleanly")});
    }

    std::vector<AABB3> tri_bounds;
    tri_bounds.reserve(triangles.size());
    for (const auto& tri : triangles) {
      tri_bounds.push_back(AABB3::from_points(tri));
    }
    const AABB3 face_box = AABB3::from_points(polygon);
    face_aabbs.push_back(face_box);
    face_geoms.push_back(
        {face.face_id,
         triangles,
         std::move(tri_bounds),
         std::move(face_segments),
         face_box});
  }

  const double margin = std::max(10.0 * pos_tol, 1.0e-12);
  const auto pairs = candidate_pairs(face_aabbs, margin);

  for (const auto& [first_idx, second_idx] : pairs) {
    const FaceGeom& first_face = face_geoms[first_idx];
    const FaceGeom& second_face = face_geoms[second_idx];
    for (std::size_t ti = 0; ti < first_face.triangles.size(); ++ti) {
      for (std::size_t tj = 0; tj < second_face.triangles.size(); ++tj) {
        if (!first_face.tri_bounds[ti].intersects(
                second_face.tri_bounds[tj], pos_tol)) {
          continue;
        }
        if (verification_geometry_detail::triangles_intersect_detail(
                first_face.triangles[ti],
                second_face.triangles[tj],
                first_face.segments,
                second_face.segments,
                pos_tol,
                area_tol,
                angle_tol)) {
          return CheckResult(
              "geometry.self_intersections",
              CheckStatus::Fail,
              "face-pair triangle intersection and coplanar overlap check",
              {Diagnostic(
                  "SELF_INTERSECTION",
                  Severity::Error,
                  "verification.geometry_checks",
                  "Faces intersect or overlap inconsistently")});
        }
      }
    }
  }

  return CheckResult(
      "geometry.self_intersections",
      CheckStatus::Pass,
      "P0 single-face loop and all-pair triangle intersection/overlap checks");
}

}  // namespace rockblocks
