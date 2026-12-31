#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <numeric>
#include <optional>
#include <set>
#include <span>
#include <stdexcept>
#include <string>
#include <string_view>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/core/spatial_index.hpp>
#include <rockblocks/domain/geometry.hpp>
#include <rockblocks/domain/source.hpp>

namespace rockblocks {

struct OraclePlane {
  Vec3 normal;
  double offset;
  Vec3 origin;

  OraclePlane(Vec3 n, double d, Vec3 o)
      : normal(std::move(n)), offset(d), origin(std::move(o)) {}
};

struct OracleConvexCell {
  std::int64_t cell_id;
  std::vector<Vec3> vertices;
  double volume_m3;
  Vec3 centroid_xyz;
};

struct ReferenceOracleResult {
  std::size_t expected_block_count = 0;
  std::vector<double> block_volumes_m3;
  double total_volume_m3 = 0.0;
  std::vector<std::vector<std::size_t>> merged_groups;
  std::size_t bsp_cell_count = 0;
  std::size_t residual_cell_count = 0;
  std::size_t retained_separating_wall_count = 0;

  std::size_t block_count() const {
    return expected_block_count;
  }
  const std::vector<double>& sorted_block_volumes_m3() const {
    return block_volumes_m3;
  }
  const std::vector<std::vector<std::size_t>>& merged_cell_groups() const {
    return merged_groups;
  }
};

namespace reference_oracle_detail {

ROCKBLOCKS_INLINE double scale_for_length_unit(std::string_view unit) {
  if (unit == "m") return 1.0;
  if (unit == "cm") return 0.01;
  if (unit == "mm") return 0.001;
  throw std::invalid_argument(
      "Unsupported length unit: " + std::string(unit));
}

ROCKBLOCKS_INLINE std::vector<Vec3> deduplicate_points(
    const std::vector<Vec3>& points,
    double tolerance) {
  std::vector<Vec3> result;
  for (const Vec3& pt : points) {
    if (!is_finite(pt)) {
      continue;
    }
    bool dup = false;
    for (const Vec3& existing : result) {
      if ((pt - existing).norm() <= tolerance) {
        dup = true;
        break;
      }
    }
    if (!dup) {
      result.push_back(pt);
    }
  }
  return result;
}

ROCKBLOCKS_INLINE std::vector<Vec3> polygon_xyz(
    const PolygonRegion& region,
    double scale) {
  const Vec3 origin = region.frame.origin_xyz * scale;
  std::vector<Vec3> pts;
  pts.reserve(region.outer_loop_uv.size());
  for (const Vec2& uv : region.outer_loop_uv) {
    pts.push_back(origin + region.frame.basis_xyz.leftCols<2>() * (uv * scale));
  }
  return deduplicate_points(pts, 1.0e-12);
}

ROCKBLOCKS_INLINE std::vector<Vec3> ellipse_polygon_xyz(
    const EllipseRegion& region,
    double scale) {
  const Vec3 origin = region.frame.origin_xyz * scale;
  constexpr std::size_t kSegments = 64;
  constexpr double kTwoPi = 2.0 * 3.1415926535897932384626433832795;
  const double major = region.semi_major_m * scale;
  const double minor = region.semi_minor_m * scale;
  std::vector<Vec3> pts;
  pts.reserve(kSegments);
  for (std::size_t i = 0; i < kSegments; ++i) {
    const double angle =
        kTwoPi * static_cast<double>(i) / static_cast<double>(kSegments);
    pts.push_back(
        origin +
        major * std::cos(angle) * region.frame.basis_xyz.col(0) +
        minor * std::sin(angle) * region.frame.basis_xyz.col(1));
  }
  return deduplicate_points(pts, 1.0e-12);
}

ROCKBLOCKS_INLINE std::vector<Vec3> surface_polygon_xyz(
    const SurfaceRegion& region,
    double scale) {
  if (const auto* poly = std::get_if<PolygonRegion>(&region)) {
    return polygon_xyz(*poly, scale);
  }
  return ellipse_polygon_xyz(std::get<EllipseRegion>(region), scale);
}

ROCKBLOCKS_INLINE std::optional<Vec3> newell_normal(
    const std::vector<Vec3>& points) {
  if (points.size() < 3) {
    return std::nullopt;
  }
  Vec3 normal = Vec3::Zero();
  for (std::size_t i = 0; i < points.size(); ++i) {
    normal += points[i].cross(points[(i + 1) % points.size()]);
  }
  const double norm = normal.norm();
  if (norm <= 1.0e-15) {
    return std::nullopt;
  }
  return normal / norm;
}

ROCKBLOCKS_INLINE std::optional<OraclePlane> boundary_plane(
    const std::vector<Vec3>& points,
    const Vec3& solid_centroid) {
  const auto normal_opt = newell_normal(points);
  if (!normal_opt.has_value()) {
    return std::nullopt;
  }
  Vec3 normal = *normal_opt;
  Vec3 center = Vec3::Zero();
  for (const Vec3& pt : points) {
    center += pt;
  }
  center /= static_cast<double>(points.size());
  if (normal.dot(center - solid_centroid) < 0.0) {
    normal = -normal;
  }
  return OraclePlane(normal, normal.dot(points.front()), points.front());
}

ROCKBLOCKS_INLINE std::vector<OraclePlane> solid_halfspaces(
    const SourceSolid& solid,
    double scale,
    double tolerance) {
  std::vector<std::vector<Vec3>> face_points;
  std::vector<Vec3> all_points;
  for (const SourceBoundaryFace& face : solid.boundary_faces) {
    auto pts = polygon_xyz(face.region, scale);
    if (pts.size() >= 3) {
      all_points.insert(all_points.end(), pts.begin(), pts.end());
      face_points.push_back(std::move(pts));
    }
  }
  if (all_points.empty()) {
    throw std::invalid_argument(
        "SourceSolid must contain boundary polygon faces");
  }
  Vec3 centroid = Vec3::Zero();
  for (const Vec3& pt : all_points) {
    centroid += pt;
  }
  centroid /= static_cast<double>(all_points.size());

  std::vector<OraclePlane> unique;
  for (const auto& pts : face_points) {
    const auto plane = boundary_plane(pts, centroid);
    if (!plane.has_value()) {
      continue;
    }
    bool dup = false;
    for (const OraclePlane& ex : unique) {
      if (plane->normal.dot(ex.normal) >= 1.0 - tolerance &&
          std::abs(plane->offset - ex.offset) <= tolerance) {
        dup = true;
        break;
      }
    }
    if (!dup) {
      unique.push_back(*plane);
    }
  }
  if (unique.empty()) {
    throw std::invalid_argument("SourceSolid boundary faces do not define planes");
  }
  return unique;
}

ROCKBLOCKS_INLINE OraclePlane joint_plane(
    const SourceJoint& joint,
    double scale) {
  const auto pts = surface_polygon_xyz(joint.region, scale);
  if (pts.size() < 3) {
    throw std::invalid_argument(
        "SourceJoint region must contain at least three points");
  }
  const auto normal = newell_normal(pts);
  if (!normal.has_value()) {
    throw std::invalid_argument("SourceJoint region is degenerate");
  }
  return OraclePlane(*normal, normal->dot(pts.front()), pts.front());
}

ROCKBLOCKS_INLINE std::vector<OraclePlane> deduplicate_planes(
    const std::vector<OraclePlane>& planes,
    double tolerance) {
  std::vector<OraclePlane> unique;
  for (const OraclePlane& plane : planes) {
    const double n_norm = plane.normal.norm();
    if (n_norm <= tolerance) {
      continue;
    }
    const Vec3 cand_n = plane.normal / n_norm;
    const double cand_d = cand_n.dot(plane.origin);
    bool dup = false;
    for (const OraclePlane& ex : unique) {
      const double ex_norm = ex.normal.norm();
      if (ex_norm <= tolerance) {
        continue;
      }
      const Vec3 ex_n = ex.normal / ex_norm;
      const double ex_d = ex_n.dot(ex.origin);
      const double dot = cand_n.dot(ex_n);
      if ((dot >= 1.0 - tolerance && std::abs(cand_d - ex_d) <= tolerance) ||
          (dot <= -(1.0 - tolerance) && std::abs(cand_d + ex_d) <= tolerance)) {
        dup = true;
        break;
      }
    }
    if (!dup) {
      unique.emplace_back(cand_n, cand_d, plane.origin);
    }
  }
  return unique;
}

ROCKBLOCKS_INLINE std::vector<Vec3> enumerate_vertices(
    const std::vector<OraclePlane>& halfspaces,
    double tolerance) {
  const std::size_t count = halfspaces.size();
  if (count < 3) {
    return {};
  }
  std::vector<Vec3> points;
  for (std::size_t i = 0; i < count; ++i) {
    for (std::size_t j = i + 1; j < count; ++j) {
      for (std::size_t k = j + 1; k < count; ++k) {
        Mat3 mat;
        mat.row(0) = halfspaces[i].normal.transpose();
        mat.row(1) = halfspaces[j].normal.transpose();
        mat.row(2) = halfspaces[k].normal.transpose();
        if (std::abs(mat.determinant()) <= tolerance) {
          continue;
        }
        const Vec3 rhs(
            halfspaces[i].offset, halfspaces[j].offset, halfspaces[k].offset);
        const Vec3 pt = mat.inverse() * rhs;
        if (!is_finite(pt)) {
          continue;
        }
        bool ok = true;
        for (const OraclePlane& p : halfspaces) {
          if (p.normal.dot(pt) - p.offset > tolerance) {
            ok = false;
            break;
          }
        }
        if (ok) {
          points.push_back(pt);
        }
      }
    }
  }
  return deduplicate_points(points, tolerance);
}

ROCKBLOCKS_INLINE std::tuple<Vec3, Vec3, Vec3> plane_basis(const Vec3& normal) {
  const Vec3 unit = normal.normalized();
  const std::array<Vec3, 3> candidates{
      Vec3::UnitX(), Vec3::UnitY(), Vec3::UnitZ()};
  Vec3 ref = candidates[0];
  double best = candidates[0].cross(unit).norm();
  for (std::size_t i = 1; i < 3; ++i) {
    const double c = candidates[i].cross(unit).norm();
    if (c > best) {
      best = c;
      ref = candidates[i];
    }
  }
  Vec3 u = ref - ref.dot(unit) * unit;
  u.normalize();
  Vec3 v = unit.cross(u);
  v.normalize();
  return {u, v, unit};
}

ROCKBLOCKS_INLINE std::vector<OraclePlane> facet_planes(
    const std::vector<Vec3>& vertices,
    double tolerance) {
  const std::size_t count = vertices.size();
  if (count < 4) {
    return {};
  }
  std::vector<OraclePlane> facets;
  for (std::size_t i = 0; i < count; ++i) {
    for (std::size_t j = i + 1; j < count; ++j) {
      for (std::size_t k = j + 1; k < count; ++k) {
        Vec3 n = (vertices[j] - vertices[i]).cross(vertices[k] - vertices[i]);
        const double n_norm = n.norm();
        if (n_norm <= tolerance) {
          continue;
        }
        n /= n_norm;
        const double offset = n.dot(vertices[i]);
        bool all_le = true;
        bool all_ge = true;
        for (const Vec3& pt : vertices) {
          const double s = n.dot(pt) - offset;
          if (s > tolerance) all_le = false;
          if (s < -tolerance) all_ge = false;
        }
        if (all_le) {
          facets.emplace_back(n, offset, vertices[i]);
        } else if (all_ge) {
          facets.emplace_back(-n, -offset, vertices[i]);
        }
      }
    }
  }
  std::vector<OraclePlane> unique;
  for (const OraclePlane& f : facets) {
    bool dup = false;
    for (const OraclePlane& ex : unique) {
      if (f.normal.dot(ex.normal) >= 1.0 - tolerance &&
          std::abs(f.offset - ex.offset) <= tolerance) {
        dup = true;
        break;
      }
    }
    if (!dup) {
      unique.push_back(f);
    }
  }
  return unique;
}

ROCKBLOCKS_INLINE double polyhedron_volume(
    const std::vector<Vec3>& vertices,
    double tolerance) {
  if (vertices.size() < 4) {
    return 0.0;
  }
  Vec3 reference = Vec3::Zero();
  for (const Vec3& v : vertices) {
    reference += v;
  }
  reference /= static_cast<double>(vertices.size());

  const auto facets = facet_planes(vertices, tolerance);
  // Deduplicate facets by their incident vertex-index sets so nearly-collinear
  // vertex triples on the same face can never double-count a facet's pyramid.
  std::vector<std::vector<std::size_t>> facet_vsets;
  std::vector<OraclePlane> dedup_facets;
  facet_vsets.reserve(facets.size());
  dedup_facets.reserve(facets.size());
  for (const OraclePlane& facet : facets) {
    std::vector<std::size_t> vset;
    for (std::size_t vi = 0; vi < vertices.size(); ++vi) {
      if (std::abs(facet.normal.dot(vertices[vi]) - facet.offset) <=
          std::max(tolerance, 1.0e-7)) {
        vset.push_back(vi);
      }
    }
    if (vset.size() < 3) {
      continue;
    }
    bool same_or_subset = false;
    for (std::size_t k = 0; k < facet_vsets.size(); ++k) {
      if (std::includes(facet_vsets[k].begin(), facet_vsets[k].end(),
                        vset.begin(), vset.end())) {
        same_or_subset = true;
        break;
      }
      if (std::includes(vset.begin(), vset.end(),
                        facet_vsets[k].begin(), facet_vsets[k].end())) {
        facet_vsets[k] = vset;
        dedup_facets[k] = facet;
        same_or_subset = true;
        break;
      }
    }
    if (!same_or_subset) {
      facet_vsets.push_back(std::move(vset));
      dedup_facets.push_back(facet);
    }
  }

  double volume = 0.0;
  for (const OraclePlane& facet : dedup_facets) {
    const auto [u, v, normal] = plane_basis(facet.normal);
    std::vector<Vec3> plane_pts;
    for (const Vec3& pt : vertices) {
      if (std::abs(normal.dot(pt) - facet.offset) <= tolerance) {
        plane_pts.push_back(pt);
      }
    }
    plane_pts = deduplicate_points(plane_pts, tolerance);
    if (plane_pts.size() < 3) {
      continue;
    }
    const Vec3 origin = plane_pts.front();
    std::vector<Vec2> uv_pts;
    uv_pts.reserve(plane_pts.size());
    Vec2 center_uv = Vec2::Zero();
    for (const Vec3& pt : plane_pts) {
      const Vec2 uv((pt - origin).dot(u), (pt - origin).dot(v));
      uv_pts.push_back(uv);
      center_uv += uv;
    }
    center_uv /= static_cast<double>(uv_pts.size());
    std::sort(
        uv_pts.begin(),
        uv_pts.end(),
        [&](const Vec2& a, const Vec2& b) {
          return std::atan2(a[1] - center_uv[1], a[0] - center_uv[0]) <
                 std::atan2(b[1] - center_uv[1], b[0] - center_uv[0]);
        });
    std::vector<Vec3> pts_xyz;
    pts_xyz.reserve(uv_pts.size());
    for (const Vec2& uv : uv_pts) {
      pts_xyz.push_back(origin + uv[0] * u + uv[1] * v);
    }
    for (std::size_t idx = 1; idx + 1 < pts_xyz.size(); ++idx) {
      volume += std::abs(
                    (pts_xyz[0] - reference)
                        .dot((pts_xyz[idx] - reference)
                                 .cross(pts_xyz[idx + 1] - reference))) /
                6.0;
    }
  }
  return std::abs(volume);
}

ROCKBLOCKS_INLINE std::vector<OraclePlane> active_halfspaces(
    const std::vector<OraclePlane>& halfspaces,
    const std::vector<Vec3>& vertices,
    double tolerance) {
  const double tol = std::max(tolerance, 1.0e-7);
  std::vector<OraclePlane> active;
  for (const OraclePlane& plane : halfspaces) {
    std::size_t on_count = 0;
    for (const Vec3& v : vertices) {
      if (std::abs(v.dot(plane.normal) - plane.offset) <= tol) {
        ++on_count;
      }
    }
    if (on_count >= 3) {
      active.push_back(plane);
    }
  }
  return active;
}

ROCKBLOCKS_INLINE std::vector<std::pair<std::vector<OraclePlane>, std::vector<Vec3>>>
bsp_split_cells(
    const std::vector<OraclePlane>& initial_halfspaces,
    const std::vector<Vec3>& initial_vertices,
    const std::vector<OraclePlane>& split_planes,
    double tolerance) {
  std::vector<std::pair<std::vector<OraclePlane>, std::vector<Vec3>>> cells;
  if (initial_vertices.size() >= 4) {
    cells.emplace_back(
        active_halfspaces(initial_halfspaces, initial_vertices, tolerance),
        initial_vertices);
  }
  for (const OraclePlane& split_plane : split_planes) {
    std::vector<std::pair<std::vector<OraclePlane>, std::vector<Vec3>>> next_cells;
    for (const auto& [halfspaces, vertices] : cells) {
      bool all_ge = true;
      bool all_le = true;
      for (const Vec3& v : vertices) {
        const double d = v.dot(split_plane.normal) - split_plane.offset;
        if (d < -tolerance) all_ge = false;
        if (d > tolerance) all_le = false;
      }
      if (all_ge || all_le) {
        next_cells.emplace_back(halfspaces, vertices);
        continue;
      }
      for (int sign : {1, -1}) {
        const OraclePlane split =
            sign > 0
                ? OraclePlane(-split_plane.normal, -split_plane.offset, split_plane.origin)
                : split_plane;
        std::vector<OraclePlane> candidate = halfspaces;
        candidate.push_back(split);
        auto cand_verts = enumerate_vertices(candidate, tolerance);
        if (cand_verts.size() < 4) {
          continue;
        }
        next_cells.emplace_back(
            active_halfspaces(candidate, cand_verts, tolerance),
            std::move(cand_verts));
      }
    }
    cells = std::move(next_cells);
  }
  return cells;
}

ROCKBLOCKS_INLINE std::optional<std::vector<OraclePlane>> split_halfspace(
    const std::vector<OraclePlane>& halfspaces,
    const OraclePlane& plane,
    int sign,
    double tolerance) {
  const OraclePlane split =
      sign > 0
          ? OraclePlane(-plane.normal, -plane.offset, plane.origin)
          : plane;
  std::vector<OraclePlane> candidate = halfspaces;
  candidate.push_back(split);
  if (enumerate_vertices(candidate, tolerance).size() < 4) {
    return std::nullopt;
  }
  return candidate;
}

ROCKBLOCKS_INLINE std::vector<std::vector<OraclePlane>> subtract_excavation(
    const std::vector<std::vector<OraclePlane>>& bsp_cells,
    const std::vector<OraclePlane>& excavation_planes,
    double tolerance) {
  if (excavation_planes.empty()) {
    return bsp_cells;
  }
  std::vector<std::vector<OraclePlane>> residual;
  for (const auto& bsp_cell : bsp_cells) {
    std::vector<std::vector<OraclePlane>> pending{bsp_cell};
    for (const OraclePlane& exc_plane : excavation_planes) {
      std::vector<std::vector<OraclePlane>> outside_pending;
      std::vector<std::vector<OraclePlane>> inside_pending;
      for (const auto& cell : pending) {
        if (auto out = split_halfspace(cell, exc_plane, 1, tolerance)) {
          outside_pending.push_back(std::move(*out));
        }
        if (auto in = split_halfspace(cell, exc_plane, -1, tolerance)) {
          inside_pending.push_back(std::move(*in));
        }
      }
      residual.insert(
          residual.end(),
          std::make_move_iterator(outside_pending.begin()),
          std::make_move_iterator(outside_pending.end()));
      pending = std::move(inside_pending);
      if (pending.empty()) {
        break;
      }
    }
  }
  return residual;
}

ROCKBLOCKS_INLINE std::vector<Vec2> deduplicate_polygon_2d(
    const std::vector<Vec2>& polygon,
    double tolerance) {
  std::vector<Vec2> result;
  for (const Vec2& pt : polygon) {
    bool dup = false;
    for (const Vec2& ex : result) {
      if (std::abs(pt[0] - ex[0]) <= tolerance &&
          std::abs(pt[1] - ex[1]) <= tolerance) {
        dup = true;
        break;
      }
    }
    if (!dup) {
      result.push_back(pt);
    }
  }
  if (result.size() >= 2 &&
      std::abs(result.front()[0] - result.back()[0]) <= tolerance &&
      std::abs(result.front()[1] - result.back()[1]) <= tolerance) {
    result.pop_back();
  }
  return result;
}

ROCKBLOCKS_INLINE std::vector<Vec2> clip_convex_polygon_2d(
    const std::vector<Vec2>& polygon,
    const Vec2& normal,
    double offset,
    double tolerance) {
  if (polygon.empty()) {
    return {};
  }
  std::vector<Vec2> clipped;
  Vec2 prev = polygon.back();
  double prev_val = normal[0] * prev[0] + normal[1] * prev[1] - offset;
  bool prev_in = prev_val <= tolerance;
  for (const Vec2& curr : polygon) {
    const double curr_val = normal[0] * curr[0] + normal[1] * curr[1] - offset;
    const bool curr_in = curr_val <= tolerance;
    if (curr_in != prev_in) {
      const double denom = prev_val - curr_val;
      if (std::abs(denom) <= tolerance) {
        clipped.push_back(prev);
      } else {
        const double t = prev_val / denom;
        clipped.push_back(prev + t * (curr - prev));
      }
    }
    if (curr_in) {
      clipped.push_back(curr);
    }
    prev = curr;
    prev_val = curr_val;
    prev_in = curr_in;
  }
  return deduplicate_polygon_2d(clipped, tolerance);
}

ROCKBLOCKS_INLINE double signed_area_2d(const std::vector<Vec2>& poly) {
  if (poly.size() < 3) {
    return 0.0;
  }
  double area = 0.0;
  for (std::size_t i = 0; i < poly.size(); ++i) {
    const Vec2& a = poly[i];
    const Vec2& b = poly[(i + 1) % poly.size()];
    area += a[0] * b[1] - b[0] * a[1];
  }
  return 0.5 * area;
}

ROCKBLOCKS_INLINE std::vector<Vec2> normalize_ccw(std::vector<Vec2> poly) {
  if (signed_area_2d(poly) < 0.0) {
    std::reverse(poly.begin(), poly.end());
  }
  return poly;
}

ROCKBLOCKS_INLINE std::vector<Vec2> polygon_on_plane(
    const std::vector<OraclePlane>& halfspaces,
    const OraclePlane& plane,
    const std::vector<Vec3>& rock_vertices,
    double tolerance) {
  const auto [u, v, normal] = plane_basis(plane.normal);
  static_cast<void>(normal);
  double min_u = 0.0, max_u = 0.0, min_v = 0.0, max_v = 0.0;
  if (!rock_vertices.empty()) {
    min_u = max_u = (rock_vertices.front() - plane.origin).dot(u);
    min_v = max_v = (rock_vertices.front() - plane.origin).dot(v);
    for (const Vec3& pt : rock_vertices) {
      const double pu = (pt - plane.origin).dot(u);
      const double pv = (pt - plane.origin).dot(v);
      min_u = std::min(min_u, pu);
      max_u = std::max(max_u, pu);
      min_v = std::min(min_v, pv);
      max_v = std::max(max_v, pv);
    }
  }
  const double cu = 0.5 * (min_u + max_u);
  const double cv = 0.5 * (min_v + max_v);
  const double radius = std::max({max_u - min_u, max_v - min_v, 1.0}) * 2.0;

  std::vector<Vec2> poly{
      {cu - radius, cv - radius},
      {cu + radius, cv - radius},
      {cu + radius, cv + radius},
      {cu - radius, cv + radius}};
  for (const OraclePlane& c : halfspaces) {
    const double a = c.normal.dot(u);
    const double b = c.normal.dot(v);
    const double d = c.offset - c.normal.dot(plane.origin);
    poly = clip_convex_polygon_2d(poly, Vec2(a, b), d, tolerance);
    if (poly.size() < 3) {
      return {};
    }
  }
  return poly;
}

ROCKBLOCKS_INLINE std::vector<Vec2> joint_polygon_in_plane(
    const SourceJoint& joint,
    const OraclePlane& plane,
    double scale,
    double tolerance) {
  const auto pts = surface_polygon_xyz(joint.region, scale);
  if (pts.size() < 3) {
    return {};
  }
  for (const Vec3& pt : pts) {
    if (std::abs(plane.normal.dot(pt) - plane.offset) > tolerance) {
      return {};
    }
  }
  const auto [u, v, normal] = plane_basis(plane.normal);
  static_cast<void>(normal);
  std::vector<Vec2> poly;
  poly.reserve(pts.size());
  for (const Vec3& pt : pts) {
    poly.emplace_back((pt - plane.origin).dot(u), (pt - plane.origin).dot(v));
  }
  poly = deduplicate_polygon_2d(poly, tolerance);
  return poly.size() >= 3 ? poly : std::vector<Vec2>{};
}

ROCKBLOCKS_INLINE double vertical_union_area(
    const std::vector<std::vector<Vec2>>& polygons,
    double tolerance) {
  if (polygons.empty()) {
    return 0.0;
  }
  std::vector<double> raw_events;
  for (const auto& poly : polygons) {
    for (const Vec2& pt : poly) {
      raw_events.push_back(pt[0]);
    }
  }
  for (std::size_t i = 0; i < polygons.size(); ++i) {
    for (std::size_t j = i + 1; j < polygons.size(); ++j) {
      const auto& p1 = polygons[i];
      const auto& p2 = polygons[j];
      for (std::size_t ei = 0; ei < p1.size(); ++ei) {
        const Vec2& a0 = p1[ei];
        const Vec2& a1 = p1[(ei + 1) % p1.size()];
        for (std::size_t ej = 0; ej < p2.size(); ++ej) {
          const Vec2& b0 = p2[ej];
          const Vec2& b1 = p2[(ej + 1) % p2.size()];
          const double rx = a1[0] - a0[0], ry = a1[1] - a0[1];
          const double sx = b1[0] - b0[0], sy = b1[1] - b0[1];
          const double cross = rx * sy - ry * sx;
          if (std::abs(cross) <= tolerance) {
            continue;
          }
          const double qpx = b0[0] - a0[0], qpy = b0[1] - a0[1];
          const double t = (qpx * sy - qpy * sx) / cross;
          const double u = (qpx * ry - qpy * rx) / cross;
          if (t >= -tolerance && t <= 1.0 + tolerance &&
              u >= -tolerance && u <= 1.0 + tolerance) {
            raw_events.push_back(a0[0] + t * rx);
          }
        }
      }
    }
  }
  std::sort(raw_events.begin(), raw_events.end());
  std::vector<double> events;
  for (double ev : raw_events) {
    if (events.empty() || std::abs(ev - events.back()) > tolerance) {
      events.push_back(ev);
    }
  }
  if (events.size() < 2) {
    return 0.0;
  }

  double area = 0.0;
  for (std::size_t i = 0; i + 1 < events.size(); ++i) {
    const double width = events[i + 1] - events[i];
    if (width <= tolerance) {
      continue;
    }
    const double mid = 0.5 * (events[i] + events[i + 1]);
    std::vector<std::pair<double, double>> intervals;
    for (const auto& poly : polygons) {
      std::vector<double> ys;
      for (std::size_t e = 0; e < poly.size(); ++e) {
        const Vec2& p = poly[e];
        const Vec2& q = poly[(e + 1) % poly.size()];
        if (std::abs(q[0] - p[0]) <= tolerance) {
          if (std::abs(p[0] - mid) <= tolerance) {
            ys.push_back(p[1]);
            ys.push_back(q[1]);
          }
          continue;
        }
        const double lo = std::min(p[0], q[0]);
        const double hi = std::max(p[0], q[0]);
        if (lo - tolerance <= mid && mid <= hi + tolerance) {
          const double t = (mid - p[0]) / (q[0] - p[0]);
          ys.push_back(p[1] + t * (q[1] - p[1]));
        }
      }
      if (ys.size() >= 2) {
        const auto [mn, mx] = std::minmax_element(ys.begin(), ys.end());
        intervals.emplace_back(*mn, *mx);
      }
    }
    if (intervals.empty()) {
      continue;
    }
    std::sort(intervals.begin(), intervals.end());
    std::vector<std::pair<double, double>> merged;
    for (const auto& [lo, hi] : intervals) {
      if (merged.empty() || lo > merged.back().second + tolerance) {
        merged.emplace_back(lo, hi);
      } else {
        merged.back().second = std::max(merged.back().second, hi);
      }
    }
    for (const auto& [lo, hi] : merged) {
      area += width * (hi - lo);
    }
  }
  return std::abs(area);
}

ROCKBLOCKS_INLINE std::optional<OraclePlane> opposite_shared_plane(
    const std::vector<OraclePlane>& first,
    const std::vector<OraclePlane>& second,
    double tolerance) {
  for (const OraclePlane& fp : first) {
    const double fn = fp.normal.norm();
    if (fn <= tolerance) continue;
    const Vec3 fu = fp.normal / fn;
    for (const OraclePlane& sp : second) {
      const double sn = sp.normal.norm();
      if (sn <= tolerance) continue;
      const Vec3 su = sp.normal / sn;
      if (fu.dot(su) <= -1.0 + tolerance &&
          std::abs(fp.offset + sp.offset) <= tolerance) {
        return OraclePlane(fu, fp.offset, fp.origin);
      }
    }
  }
  return std::nullopt;
}

ROCKBLOCKS_INLINE std::tuple<double, double, bool> shared_plane_coverage(
    const std::vector<OraclePlane>& first_hs,
    const std::vector<OraclePlane>& second_hs,
    const OraclePlane& plane,
    const std::vector<Vec3>& rock_vertices,
    std::span<const SourceJoint> joints,
    double scale,
    double tolerance,
    double area_tolerance) {
  auto first_poly =
      normalize_ccw(polygon_on_plane(first_hs, plane, rock_vertices, tolerance));
  if (std::abs(signed_area_2d(first_poly)) <= area_tolerance) {
    return {0.0, 0.0, false};
  }
  auto second_poly =
      normalize_ccw(polygon_on_plane(second_hs, plane, rock_vertices, tolerance));
  if (std::abs(signed_area_2d(second_poly)) <= area_tolerance) {
    return {0.0, 0.0, false};
  }

  std::vector<Vec2> shared_poly = first_poly;
  for (std::size_t i = 0; i < second_poly.size(); ++i) {
    const Vec2& p = second_poly[i];
    const Vec2& q = second_poly[(i + 1) % second_poly.size()];
    const double nx = q[1] - p[1];
    const double ny = p[0] - q[0];
    const double offset = nx * p[0] + ny * p[1];
    shared_poly = clip_convex_polygon_2d(shared_poly, Vec2(nx, ny), offset, tolerance);
    if (shared_poly.size() < 3) {
      return {0.0, 0.0, false};
    }
  }
  shared_poly = normalize_ccw(std::move(shared_poly));
  const double shared_area = std::abs(signed_area_2d(shared_poly));
  if (shared_area <= area_tolerance) {
    return {0.0, shared_area, false};
  }

  std::vector<std::vector<Vec2>> covered_polys;
  for (const SourceJoint& joint : joints) {
    auto jp = joint_polygon_in_plane(joint, plane, scale, tolerance);
    if (jp.size() < 3) {
      continue;
    }
    jp = normalize_ccw(std::move(jp));
    std::vector<Vec2> clipped = std::move(jp);
    for (std::size_t i = 0; i < shared_poly.size(); ++i) {
      const Vec2& p = shared_poly[i];
      const Vec2& q = shared_poly[(i + 1) % shared_poly.size()];
      const double nx = q[1] - p[1];
      const double ny = p[0] - q[0];
      const double offset = nx * p[0] + ny * p[1];
      clipped = clip_convex_polygon_2d(clipped, Vec2(nx, ny), offset, tolerance);
      if (clipped.size() < 3) {
        break;
      }
    }
    if (clipped.size() >= 3) {
      covered_polys.push_back(std::move(clipped));
    }
  }

  const double covered_area = vertical_union_area(covered_polys, tolerance);
  const double cov_tol =
      std::max(area_tolerance, tolerance * std::max(1.0, shared_area));
  const bool covered = covered_area + cov_tol >= shared_area;
  return {covered_area, shared_area, covered};
}

class UnionFind {
 public:
  explicit UnionFind(std::size_t count) : parent_(count), rank_(count, 0) {
    std::iota(parent_.begin(), parent_.end(), 0);
  }

  ROCKBLOCKS_INLINE std::size_t find(std::size_t item) {
    if (parent_[item] != item) {
      parent_[item] = find(parent_[item]);
    }
    return parent_[item];
  }

  ROCKBLOCKS_INLINE void unite(std::size_t a, std::size_t b) {
    std::size_t ra = find(a);
    std::size_t rb = find(b);
    if (ra == rb) {
      return;
    }
    if (rank_[ra] < rank_[rb]) {
      std::swap(ra, rb);
    }
    parent_[rb] = ra;
    if (rank_[ra] == rank_[rb]) {
      ++rank_[ra];
    }
  }

  ROCKBLOCKS_INLINE std::vector<std::vector<std::size_t>> groups() {
    std::map<std::size_t, std::vector<std::size_t>> grouped;
    for (std::size_t i = 0; i < parent_.size(); ++i) {
      grouped[find(i)].push_back(i);
    }
    std::vector<std::vector<std::size_t>> result;
    result.reserve(grouped.size());
    for (auto& [root, items] : grouped) {
      static_cast<void>(root);
      std::sort(items.begin(), items.end());
      result.push_back(std::move(items));
    }
    std::sort(
        result.begin(),
        result.end(),
        [](const auto& a, const auto& b) { return a.front() < b.front(); });
    return result;
  }

 private:
  std::vector<std::size_t> parent_;
  std::vector<std::size_t> rank_;
};

}  // namespace reference_oracle_detail

ROCKBLOCKS_INLINE ReferenceOracleResult compute_reference_oracle(
    const SourceSolid& solid,
    std::span<const SourceJoint> joints,
    double tolerance = 1.0e-9,
    const std::optional<SourceSolid>& excavation_solid = std::nullopt,
    std::string_view length_unit = "m") {
  using namespace reference_oracle_detail;

  const double scale = scale_for_length_unit(length_unit);
  const double pos_tol = std::max(std::abs(tolerance), 1.0e-12) * scale;
  const double area_tol = pos_tol * pos_tol;

  const auto rock_halfspaces = solid_halfspaces(solid, scale, pos_tol);
  const auto rock_vertices = enumerate_vertices(rock_halfspaces, pos_tol);
  if (rock_vertices.size() < 4) {
    throw std::invalid_argument(
        "SourceSolid must define a bounded convex polyhedron");
  }

  std::vector<OraclePlane> joint_planes;
  joint_planes.reserve(joints.size());
  for (const SourceJoint& joint : joints) {
    joint_planes.push_back(joint_plane(joint, scale));
  }
  joint_planes = deduplicate_planes(joint_planes, pos_tol);

  const auto bsp_entries =
      bsp_split_cells(rock_halfspaces, rock_vertices, joint_planes, pos_tol);
  std::vector<std::vector<OraclePlane>> bsp_cells;
  bsp_cells.reserve(bsp_entries.size());
  for (const auto& [hs, verts] : bsp_entries) {
    static_cast<void>(verts);
    bsp_cells.push_back(hs);
  }

  std::vector<std::vector<OraclePlane>> residual_cells;
  if (excavation_solid.has_value()) {
    const auto exc_planes = solid_halfspaces(*excavation_solid, scale, pos_tol);
    residual_cells = subtract_excavation(bsp_cells, exc_planes, pos_tol);
  } else {
    residual_cells = bsp_cells;
  }

  UnionFind uf(residual_cells.size());
  std::size_t retained_walls = 0;

  std::vector<std::size_t> eligible_indices;
  std::vector<AABB3> eligible_aabbs;
  std::map<std::size_t, double> cell_volumes;

  for (std::size_t idx = 0; idx < residual_cells.size(); ++idx) {
    const auto verts = enumerate_vertices(residual_cells[idx], pos_tol);
    if (verts.size() < 4) {
      continue;
    }
    eligible_indices.push_back(idx);
    eligible_aabbs.push_back(AABB3::from_points(verts));
    cell_volumes[idx] = polyhedron_volume(verts, pos_tol);
  }

  const auto broad_pairs =
      candidate_pairs(eligible_aabbs, std::max(1.0e-4, pos_tol));
  std::set<std::pair<std::size_t, std::size_t>> aabb_pairs;
  for (const auto& [bi, bj] : broad_pairs) {
    const std::size_t i = eligible_indices[bi];
    const std::size_t j = eligible_indices[bj];
    aabb_pairs.emplace(std::min(i, j), std::max(i, j));
  }

  using PlaneBucketKey = std::array<std::int64_t, 4>;
  const auto bucket_key = [](const Vec3& n, double offset) -> PlaneBucketKey {
    constexpr double kScale = 1.0e8;
    return {
        static_cast<std::int64_t>(std::llround(n[0] * kScale)),
        static_cast<std::int64_t>(std::llround(n[1] * kScale)),
        static_cast<std::int64_t>(std::llround(n[2] * kScale)),
        static_cast<std::int64_t>(std::llround(offset * kScale))};
  };

  std::map<PlaneBucketKey, std::set<std::size_t>> plane_buckets;
  for (std::size_t idx : eligible_indices) {
    for (const OraclePlane& plane : residual_cells[idx]) {
      const double norm = plane.normal.norm();
      if (norm <= pos_tol) continue;
      plane_buckets[bucket_key(plane.normal / norm, plane.offset)].insert(idx);
    }
  }

  std::set<std::pair<std::size_t, std::size_t>> adjacent_pairs;
  for (std::size_t first : eligible_indices) {
    for (const OraclePlane& plane : residual_cells[first]) {
      const double norm = plane.normal.norm();
      if (norm <= pos_tol) continue;
      const Vec3 unit = plane.normal / norm;
      const auto it = plane_buckets.find(bucket_key(-unit, -plane.offset));
      if (it == plane_buckets.end()) continue;
      for (std::size_t second : it->second) {
        if (first == second) continue;
        const auto pair =
            std::pair{std::min(first, second), std::max(first, second)};
        if (aabb_pairs.contains(pair)) {
          adjacent_pairs.insert(pair);
        }
      }
    }
  }

  for (const auto& [first, second] : adjacent_pairs) {
    const auto shared_plane =
        opposite_shared_plane(residual_cells[first], residual_cells[second], pos_tol);
    if (!shared_plane.has_value()) {
      continue;
    }
    const auto [covered_area, shared_area, covered] = shared_plane_coverage(
        residual_cells[first],
        residual_cells[second],
        *shared_plane,
        rock_vertices,
        joints,
        scale,
        pos_tol,
        area_tol);
    static_cast<void>(covered_area);
    if (shared_area <= area_tol) {
      continue;
    }
    if (covered) {
      ++retained_walls;
      continue;
    }
    uf.unite(first, second);
  }

  const auto groups = uf.groups();
  std::vector<double> volumes;
  for (const auto& group : groups) {
    double group_vol = 0.0;
    for (std::size_t idx : group) {
      const auto it = cell_volumes.find(idx);
      if (it != cell_volumes.end()) {
        group_vol += it->second;
      }
    }
    if (group_vol > area_tol) {
      volumes.push_back(group_vol);
    }
  }
  std::sort(volumes.begin(), volumes.end());

  double total_volume = 0.0;
  for (double v : volumes) {
    total_volume += v;
  }

  ReferenceOracleResult result;
  result.expected_block_count = volumes.size();
  result.block_volumes_m3 = std::move(volumes);
  result.total_volume_m3 = total_volume;
  result.merged_groups = groups;
  result.bsp_cell_count = bsp_cells.size();
  result.residual_cell_count = residual_cells.size();
  result.retained_separating_wall_count = retained_walls;
  return result;
}

}  // namespace rockblocks
