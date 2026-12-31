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
#include <rockblocks/core/exact_predicates.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/core/triangulation.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/geometry.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/domain/verification.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>

namespace rockblocks {

namespace verification_input_detail {

ROCKBLOCKS_INLINE std::optional<double> unit_scale(const std::string& unit) {
  if (unit == "m") return 1.0;
  if (unit == "mm") return 1.0e-3;
  if (unit == "cm") return 1.0e-2;
  return std::nullopt;
}

ROCKBLOCKS_INLINE double point_segment_distance_2d(
    const Vec2& point,
    const Vec2& start,
    const Vec2& end) {
  const Vec2 segment = end - start;
  const double length_sq = segment.squaredNorm();
  if (length_sq == 0.0) {
    return (point - start).norm();
  }
  const double t = std::clamp((point - start).dot(segment) / length_sq, 0.0, 1.0);
  return (point - (start + t * segment)).norm();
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

ROCKBLOCKS_INLINE std::size_t distinct_point_count_2d(
    const std::vector<Vec2>& loop,
    double tol) {
  std::vector<Vec2> clusters;
  for (const Vec2& point : loop) {
    bool found = false;
    for (const Vec2& existing : clusters) {
      if ((point - existing).norm() <= tol) {
        found = true;
        break;
      }
    }
    if (!found) {
      clusters.push_back(point);
    }
  }
  return clusters.size();
}

ROCKBLOCKS_INLINE CheckResult make_input_result(
    CheckStatus status,
    std::string method,
    std::string code = {},
    Severity severity = Severity::Error,
    std::string message = {}) {
  if (code.empty()) {
    return CheckResult("input.source_model", status, std::move(method));
  }
  return CheckResult(
      "input.source_model",
      status,
      std::move(method),
      {Diagnostic(
          std::move(code),
          severity,
          "verification.input_checks",
          std::move(message))});
}

}  // namespace verification_input_detail

ROCKBLOCKS_INLINE CheckResult check_source_model(
    const SourceModel& source,
    const ToleranceConfig& tol = {},
    const Capabilities& capabilities = {},
    bool allow_origin_shift = false) {
  using namespace verification_input_detail;

  const double pos_tol = tol.position_residual_m;
  const double angle_tol = tol.angle_rad;
  const double area_tol = tol.degenerate_area_m2;
  const double vol_tol = tol.degenerate_volume_m3;
  const bool allow_concave = capabilities.concave_polygons;
  const bool allow_holes = capabilities.faces_with_holes;
  const bool allow_nonmanifold = capabilities.nonmanifold_contacts;

  const std::optional<double> scale_opt = unit_scale(source.length_unit);
  if (!scale_opt.has_value()) {
    return make_input_result(
        CheckStatus::Fail,
        "supported length unit validation",
        "INPUT_INVALID_UNIT",
        Severity::Error,
        "Unsupported unit: " + source.length_unit);
  }
  const double scale = *scale_opt;

  // Check unique source IDs across boundary faces and joints.
  std::set<SourceId> seen_ids;
  for (const SourceBoundaryFace& face : source.solid.boundary_faces) {
    if (!seen_ids.insert(face.source_id).second) {
      return make_input_result(
          CheckStatus::Fail,
          "source identifier uniqueness",
          "INPUT_DUPLICATE_SOURCE_ID",
          Severity::Error,
          "Source IDs must be unique");
    }
  }
  for (const SourceJoint& joint : source.joints) {
    if (!seen_ids.insert(joint.source_id).second) {
      return make_input_result(
          CheckStatus::Fail,
          "source identifier uniqueness",
          "INPUT_DUPLICATE_SOURCE_ID",
          Severity::Error,
          "Source IDs must be unique");
    }
  }

  std::optional<Vec3> work_origin;
  if (allow_origin_shift && !source.solid.boundary_faces.empty()) {
    std::vector<Vec3> all_boundary_points;
    for (const SourceBoundaryFace& boundary : source.solid.boundary_faces) {
      const PolygonRegion& region = boundary.region;
      if (!is_finite(region.frame.origin_xyz) ||
          !is_finite(region.frame.basis_xyz)) {
        continue;
      }
      for (const Vec2& uv : region.outer_loop_uv) {
        if (!is_finite(uv)) {
          continue;
        }
        const Vec3 pt =
            region.frame.origin_xyz * scale +
            region.frame.basis_xyz.leftCols<2>() * (uv * scale);
        if (is_finite(pt)) {
          all_boundary_points.push_back(pt);
        }
      }
    }
    if (!all_boundary_points.empty()) {
      double max_abs = 0.0;
      Vec3 minimum = all_boundary_points.front();
      Vec3 maximum = all_boundary_points.front();
      for (const Vec3& pt : all_boundary_points) {
        max_abs = std::max(max_abs, pt.cwiseAbs().maxCoeff());
        minimum = minimum.cwiseMin(pt);
        maximum = maximum.cwiseMax(pt);
      }
      if (max_abs > 1.0e4) {
        work_origin = 0.5 * (minimum + maximum);
      }
    }
  }

  struct BoundaryPolygon3D {
    std::vector<Vec3> points;
    Vec3 normal;
    Vec3 centroid;
  };
  std::vector<BoundaryPolygon3D> boundary_polygons_3d;
  const std::size_t boundary_count = source.solid.boundary_faces.size();

  const auto validate_region = [&](const SurfaceRegion& region_variant,
                                   bool is_boundary) -> std::optional<CheckResult> {
    if (std::holds_alternative<EllipseRegion>(region_variant)) {
      return make_input_result(
          CheckStatus::Indeterminate,
          "P0 polygon-only input profile",
          "UNSUPPORTED_GEOMETRY",
          Severity::Warning,
          "Analytic ellipse regions are outside P0");
    }
    const PolygonRegion& region = std::get<PolygonRegion>(region_variant);
    if (!region.hole_loops_uv.empty() && (!allow_holes || is_boundary)) {
      return make_input_result(
          CheckStatus::Indeterminate,
          "no-holes input profile",
          "UNSUPPORTED_GEOMETRY",
          Severity::Warning,
          is_boundary ? "Solid boundary faces with holes are outside P2"
                      : "Faces with holes are outside P0");
    }

    if (!is_finite(region.frame.origin_xyz) ||
        !is_finite(region.frame.basis_xyz)) {
      return make_input_result(
          CheckStatus::Fail,
          "finite input coordinate validation",
          "INPUT_NONFINITE_COORDINATE",
          Severity::Error,
          "Input geometry contains non-finite coordinates");
    }
    for (const Vec2& uv : region.outer_loop_uv) {
      if (!is_finite(uv)) {
        return make_input_result(
            CheckStatus::Fail,
            "finite input coordinate validation",
            "INPUT_NONFINITE_COORDINATE",
            Severity::Error,
            "Input geometry contains non-finite coordinates");
      }
    }

    const Mat3& basis = region.frame.basis_xyz;
    const Mat3 gram = basis.transpose() * basis;
    const Mat3 identity = Mat3::Identity();
    bool ortho_ok = std::abs(basis.determinant() - 1.0) <= 1.0e-9;
    for (Eigen::Index r = 0; r < 3 && ortho_ok; ++r) {
      for (Eigen::Index c = 0; c < 3 && ortho_ok; ++c) {
        const double expected = identity(r, c);
        if (std::abs(gram(r, c) - expected) >
            1.0e-12 + 1.0e-9 * std::abs(expected)) {
          ortho_ok = false;
        }
      }
    }
    if (!ortho_ok) {
      return make_input_result(
          CheckStatus::Fail,
          "local frame validation",
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "Polygon local frame must be orthonormal and right-handed");
    }

    const Vec3 origin_m = region.frame.origin_xyz * scale;
    std::vector<Vec2> loop_m;
    loop_m.reserve(region.outer_loop_uv.size());
    std::vector<Vec3> global_points_m;
    global_points_m.reserve(region.outer_loop_uv.size());
    double max_coord = 0.0;
    for (const Vec2& uv : region.outer_loop_uv) {
      const Vec2 scaled_uv = uv * scale;
      const Vec3 pt = origin_m + basis.leftCols<2>() * scaled_uv;
      if (!is_finite(pt)) {
        return make_input_result(
            CheckStatus::Fail,
            "finite global coordinate validation",
            "INPUT_NONFINITE_COORDINATE",
            Severity::Error,
            "Global coordinates overflow or are non-finite");
      }
      const Vec3 rel = work_origin.has_value() ? (pt - *work_origin) : pt;
      max_coord = std::max(max_coord, rel.cwiseAbs().maxCoeff());
      loop_m.push_back(scaled_uv);
      global_points_m.push_back(pt);
    }

    if (max_coord > 1.0e4) {
      return make_input_result(
          CheckStatus::Indeterminate,
          work_origin.has_value()
              ? "P1 origin-shift coordinate-range validation"
              : "P0 coordinate-range validation",
          "UNCERTAIN_COORDINATE_RANGE",
          Severity::Warning,
          work_origin.has_value()
              ? "After the P1 AABB work-origin shift, input coordinates exceed the supported relative-coordinate bound of 1e4 m"
              : "Input coordinates exceed the P0 supported absolute-coordinate bound of 1e4 m");
    }

    if (loop_m.size() < 3) {
      return make_input_result(
          CheckStatus::Fail,
          "polygon vertex validation",
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "Polygon outer loop must have at least three 2D vertices");
    }

    for (std::size_t i = 0; i < loop_m.size(); ++i) {
      const double edge_len =
          (loop_m[(i + 1) % loop_m.size()] - loop_m[i]).norm();
      if (edge_len <= pos_tol) {
        return make_input_result(
            CheckStatus::Fail,
            "polygon edge length validation",
            "INPUT_DEGENERATE_FACE",
            Severity::Error,
            "Polygon loop has a zero or degenerate edge");
      }
    }

    if (distinct_point_count_2d(loop_m, pos_tol) < 3) {
      return make_input_result(
          CheckStatus::Fail,
          "polygon distinct vertex validation",
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "Polygon outer loop has fewer than three distinct vertices");
    }

    const double signed_area = polygon_signed_area_2d(loop_m);
    if (std::abs(signed_area) <= area_tol) {
      return make_input_result(
          CheckStatus::Fail,
          "polygon area validation",
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "Polygon outer loop has zero or degenerate area");
    }

    std::vector<Vec2> ccw_loop = loop_m;
    if (signed_area < 0.0) {
      std::reverse(ccw_loop.begin(), ccw_loop.end());
    }
    const std::size_t n = ccw_loop.size();
    for (std::size_t first = 0; first < n; ++first) {
      const Vec2& a0 = ccw_loop[first];
      const Vec2& a1 = ccw_loop[(first + 1) % n];
      for (std::size_t second = first + 2; second < n; ++second) {
        if (first == 0 && second == n - 1) {
          continue;
        }
        const Vec2& b0 = ccw_loop[second];
        const Vec2& b1 = ccw_loop[(second + 1) % n];
        if (segments_intersect_2d_tol(a0, a1, b0, b1, pos_tol)) {
          return make_input_result(
              CheckStatus::Fail,
              "polygon 2D self-intersection validation",
              "INPUT_SELF_INTERSECTION",
              Severity::Error,
              "Polygon outer loop is self-intersecting");
        }
      }
    }

    if (!allow_concave || is_boundary) {
      for (std::size_t v_idx = 0; v_idx < n; ++v_idx) {
        const Vec2& prev_pt = ccw_loop[(v_idx + n - 1) % n];
        const Vec2& curr_pt = ccw_loop[v_idx];
        const Vec2& next_pt = ccw_loop[(v_idx + 1) % n];
        const Vec2 e_prev = curr_pt - prev_pt;
        const Vec2 e_next = next_pt - curr_pt;
        const double denom = e_prev.norm() * e_next.norm();
        const double cross_z = e_prev[0] * e_next[1] - e_prev[1] * e_next[0];
        if (denom > 0.0 && cross_z / denom < -angle_tol) {
          return make_input_result(
              CheckStatus::Indeterminate,
              "polygon convexity validation",
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              is_boundary ? "Concave solid boundary faces are outside P2"
                          : "Concave polygons are outside P0");
        }
      }
    }

    if (!region.hole_loops_uv.empty()) {
      std::vector<std::vector<Vec2>> normalized_holes;
      for (const std::vector<Vec2>& hole_raw : region.hole_loops_uv) {
        std::vector<Vec2> hole_m;
        hole_m.reserve(hole_raw.size());
        for (const Vec2& pt : hole_raw) {
          if (!is_finite(pt)) {
            return make_input_result(
                CheckStatus::Fail,
                "hole finite coordinate validation",
                "INPUT_NONFINITE_COORDINATE",
                Severity::Error,
                "Hole loop contains non-finite coordinates");
          }
          hole_m.push_back(pt * scale);
        }
        if (hole_m.size() < 3) {
          return make_input_result(
              CheckStatus::Fail,
              "hole vertex count validation",
              "INPUT_DEGENERATE_FACE",
              Severity::Error,
              "Hole loop must have at least three 2D vertices");
        }
        bool bad_edge = false;
        for (std::size_t i = 0; i < hole_m.size(); ++i) {
          if ((hole_m[(i + 1) % hole_m.size()] - hole_m[i]).norm() <= pos_tol) {
            bad_edge = true;
            break;
          }
        }
        if (bad_edge || distinct_point_count_2d(hole_m, pos_tol) < 3) {
          return make_input_result(
              CheckStatus::Fail,
              "hole edge validation",
              "INPUT_DEGENERATE_FACE",
              Severity::Error,
              "Hole loop has degenerate edges or vertices");
        }
        const double h_area = polygon_signed_area_2d(hole_m);
        if (std::abs(h_area) <= area_tol) {
          return make_input_result(
              CheckStatus::Fail,
              "hole area validation",
              "INPUT_DEGENERATE_FACE",
              Severity::Error,
              "Hole loop has zero or degenerate area");
        }
        std::vector<Vec2> cw_hole = hole_m;
        if (h_area > 0.0) {
          std::reverse(cw_hole.begin(), cw_hole.end());
        }
        const std::size_t h_count = cw_hole.size();
        for (std::size_t first = 0; first < h_count; ++first) {
          const Vec2& a0 = cw_hole[first];
          const Vec2& a1 = cw_hole[(first + 1) % h_count];
          for (std::size_t second = first + 2; second < h_count; ++second) {
            if (first == 0 && second == h_count - 1) {
              continue;
            }
            if (segments_intersect_2d_tol(
                    a0, a1, cw_hole[second], cw_hole[(second + 1) % h_count], pos_tol)) {
              return make_input_result(
                  CheckStatus::Fail,
                  "hole self-intersection validation",
                  "INPUT_SELF_INTERSECTION",
                  Severity::Error,
                  "Hole loop is self-intersecting");
            }
          }
        }
        for (const Vec2& pt : cw_hole) {
          const int loc = predicates::point_in_polygon_exact(pt, ccw_loop);
          if (loc < 0) {
            return make_input_result(
                CheckStatus::Fail,
                "hole containment validation",
                "INPUT_SELF_INTERSECTION",
                Severity::Error,
                "Hole loop extends outside outer polygon loop");
          }
          if (loc == 0 && !allow_nonmanifold) {
            return make_input_result(
                CheckStatus::Fail,
                "hole boundary contact validation",
                "INPUT_SELF_INTERSECTION",
                Severity::Error,
                "Hole loop touches outer loop boundary");
          }
        }
        for (std::size_t h_idx = 0; h_idx < h_count; ++h_idx) {
          const Vec2& ha = cw_hole[h_idx];
          const Vec2& hb = cw_hole[(h_idx + 1) % h_count];
          for (std::size_t o_idx = 0; o_idx < n; ++o_idx) {
            const Vec2& oa = ccw_loop[o_idx];
            const Vec2& ob = ccw_loop[(o_idx + 1) % n];
            if (predicates::segment_intersect_exact(ha, hb, oa, ob)) {
              const Vec2 mid = 0.5 * (ha + hb);
              if (predicates::point_in_polygon_exact(mid, ccw_loop) <= 0) {
                return make_input_result(
                    CheckStatus::Fail,
                    "hole-outer boundary intersection validation",
                    "INPUT_SELF_INTERSECTION",
                    Severity::Error,
                    "Hole edge intersects or shares outer boundary");
              }
              if (!allow_nonmanifold) {
                return make_input_result(
                    CheckStatus::Fail,
                    "hole-outer contact validation",
                    "INPUT_SELF_INTERSECTION",
                    Severity::Error,
                    "Hole touches outer boundary");
              }
            }
          }
        }
        for (const std::vector<Vec2>& prev_hole : normalized_holes) {
          for (const Vec2& pt : cw_hole) {
            if (predicates::point_in_polygon_exact(pt, prev_hole) > 0) {
              return make_input_result(
                  CheckStatus::Fail,
                  "hole disjointness validation",
                  "INPUT_SELF_INTERSECTION",
                  Severity::Error,
                  "Hole loops must not overlap or nest");
            }
          }
          for (const Vec2& pt : prev_hole) {
            if (predicates::point_in_polygon_exact(pt, cw_hole) > 0) {
              return make_input_result(
                  CheckStatus::Fail,
                  "hole disjointness validation",
                  "INPUT_SELF_INTERSECTION",
                  Severity::Error,
                  "Hole loops must not overlap or nest");
            }
          }
          const std::size_t p_count = prev_hole.size();
          for (std::size_t h_idx = 0; h_idx < h_count; ++h_idx) {
            for (std::size_t p_idx = 0; p_idx < p_count; ++p_idx) {
              if (predicates::segment_intersect_exact(
                      cw_hole[h_idx],
                      cw_hole[(h_idx + 1) % h_count],
                      prev_hole[p_idx],
                      prev_hole[(p_idx + 1) % p_count])) {
                return make_input_result(
                    CheckStatus::Fail,
                    "hole-hole intersection validation",
                    "INPUT_SELF_INTERSECTION",
                    Severity::Error,
                    "Hole loops must not intersect");
              }
            }
          }
        }
        normalized_holes.push_back(std::move(cw_hole));
      }
    }

    if (is_boundary) {
      std::vector<Vec3> pts_3d;
      pts_3d.reserve(n);
      Vec3 centroid = Vec3::Zero();
      for (const Vec2& uv : ccw_loop) {
        const Vec3 pt = origin_m + basis.leftCols<2>() * uv;
        pts_3d.push_back(pt);
        centroid += pt;
      }
      centroid /= static_cast<double>(n);
      boundary_polygons_3d.push_back(
          {std::move(pts_3d), basis.col(2), centroid});
    }
    return std::nullopt;
  };

  for (const SourceBoundaryFace& face : source.solid.boundary_faces) {
    if (auto failure = validate_region(face.region, true)) {
      return *failure;
    }
  }
  for (const SourceJoint& joint : source.joints) {
    if (auto failure = validate_region(joint.region, false)) {
      return *failure;
    }
  }

  if (boundary_count < 4) {
    return make_input_result(
        CheckStatus::Fail,
        "rock solid boundary closure",
        "INPUT_OPEN_BOUNDARY",
        Severity::Error,
        "Source solid requires at least four boundary faces to enclose a volume");
  }

  const double cluster_tol = std::max(10.0 * pos_tol, 1.0e-12);
  std::vector<Vec3> canonical_vertices;
  const auto vertex_index = [&](const Vec3& point) -> std::size_t {
    for (std::size_t idx = 0; idx < canonical_vertices.size(); ++idx) {
      if ((point - canonical_vertices[idx]).norm() <= cluster_tol) {
        return idx;
      }
    }
    canonical_vertices.push_back(point);
    return canonical_vertices.size() - 1;
  };

  std::map<std::pair<std::size_t, std::size_t>, int> edge_uses;
  std::map<std::pair<std::size_t, std::size_t>, int> edge_balance;
  std::vector<shell_grouping_detail::Triangle3> all_triangles;

  for (const BoundaryPolygon3D& poly : boundary_polygons_3d) {
    std::vector<std::size_t> face_v_indices;
    face_v_indices.reserve(poly.points.size());
    for (const Vec3& pt : poly.points) {
      face_v_indices.push_back(vertex_index(pt));
    }
    for (std::size_t i = 0; i < face_v_indices.size(); ++i) {
      const std::size_t u = face_v_indices[i];
      const std::size_t v = face_v_indices[(i + 1) % face_v_indices.size()];
      if (u == v) {
        return make_input_result(
            CheckStatus::Fail,
            "rock solid boundary edge validation",
            "INPUT_DEGENERATE_FACE",
            Severity::Error,
            "Boundary face collapses to a degenerate edge");
      }
      const auto key = u < v ? std::pair{u, v} : std::pair{v, u};
      edge_uses[key] += 1;
      edge_balance[key] += (u < v ? 1 : -1);
    }
    const auto tris =
        shell_grouping_detail::triangulate_3d(poly.points, {}, area_tol);
    if (tris.empty()) {
      return make_input_result(
          CheckStatus::Fail,
          "rock solid boundary triangulation",
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "Boundary face could not be triangulated cleanly");
    }
    all_triangles.insert(all_triangles.end(), tris.begin(), tris.end());
  }

  bool closed = !edge_uses.empty();
  for (const auto& [key, count] : edge_uses) {
    if (count != 2 || edge_balance[key] != 0) {
      closed = false;
      break;
    }
  }
  if (!closed) {
    return make_input_result(
        CheckStatus::Fail,
        "rock solid boundary closure and orientation consistency",
        "INPUT_OPEN_BOUNDARY",
        Severity::Error,
        "Source solid boundary faces do not form a closed oriented manifold shell");
  }

  const Vec3 vol_ref = all_triangles.front()[0];
  double signed_volume = 0.0;
  for (const auto& tri : all_triangles) {
    signed_volume +=
        (tri[0] - vol_ref).dot((tri[1] - vol_ref).cross(tri[2] - vol_ref)) / 6.0;
  }
  if (std::abs(signed_volume) <= vol_tol) {
    return make_input_result(
        CheckStatus::Fail,
        "rock solid volume validation",
        "INPUT_DEGENERATE_FACE",
        Severity::Error,
        "Source solid encloses zero or degenerate volume");
  }

  if (!allow_concave) {
    const double norm_sign = signed_volume > 0.0 ? 1.0 : -1.0;
    const AABB3 bounds = AABB3::from_points(canonical_vertices);
    const double bbox_extent = bounds.diagonal().maxCoeff();
    const double conv_tol =
        std::max(10.0 * pos_tol, 1.0e-12 * std::max(bbox_extent, 1.0));
    for (const BoundaryPolygon3D& poly : boundary_polygons_3d) {
      const Vec3 outward = norm_sign * poly.normal;
      for (const Vec3& vertex_xyz : canonical_vertices) {
        if (outward.dot(vertex_xyz - poly.centroid) > conv_tol) {
          return make_input_result(
              CheckStatus::Indeterminate,
              "P0 rock solid convexity validation",
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              "Concave source solids are outside P0");
        }
      }
    }
  }

  return make_input_result(
      CheckStatus::Pass,
      "P0 source unit, identifier, polygon, closure, convexity, and volume checks");
}

}  // namespace rockblocks
