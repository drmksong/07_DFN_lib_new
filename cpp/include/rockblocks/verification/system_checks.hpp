#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <cstdint>
#include <map>
#include <optional>
#include <set>
#include <span>
#include <string>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

#include <Eigen/SVD>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/core/spatial_index.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/verification.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>
#include <rockblocks/verification/block_checks.hpp>
#include <rockblocks/verification/geometry_checks.hpp>

namespace rockblocks {

namespace verification_system_detail {

using Triangle3 = shell_grouping_detail::Triangle3;
using HalfSpacePlane = std::pair<Vec3, Vec3>;  // (unit_normal, origin)

ROCKBLOCKS_INLINE CheckResult make_sys_result(
    std::string check_id,
    CheckStatus status,
    std::string method,
    std::vector<Diagnostic> diagnostics = {}) {
  return CheckResult(
      std::move(check_id),
      status,
      std::move(method),
      std::move(diagnostics));
}

ROCKBLOCKS_INLINE std::array<std::int64_t, 3> quantize_point(
    const Vec3& point,
    double grid) {
  const double g = grid > 0.0 ? grid : 1.0e-12;
  return {
      static_cast<std::int64_t>(std::llround(point[0] / g)),
      static_cast<std::int64_t>(std::llround(point[1] / g)),
      static_cast<std::int64_t>(std::llround(point[2] / g))};
}

ROCKBLOCKS_INLINE std::pair<Vec3, Vec3> plane_basis(const Vec3& normal) {
  const Vec3 unit_n = normal.normalized();
  const std::array<Vec3, 3> axes{Vec3::UnitX(), Vec3::UnitY(), Vec3::UnitZ()};
  Vec3 best_axis = axes[0];
  double best_norm = axes[0].cross(unit_n).norm();
  for (std::size_t i = 1; i < 3; ++i) {
    const double n = axes[i].cross(unit_n).norm();
    if (n > best_norm) {
      best_norm = n;
      best_axis = axes[i];
    }
  }
  Vec3 u = best_axis - best_axis.dot(unit_n) * unit_n;
  u.normalize();
  return {u, unit_n.cross(u)};
}

ROCKBLOCKS_INLINE std::vector<HalfSpacePlane> deduplicate_planes(
    const std::vector<HalfSpacePlane>& planes,
    double pos_tol,
    double angle_tol) {
  const double cos_thresh = std::cos(std::max(angle_tol, 1.0e-7));
  std::vector<HalfSpacePlane> unique;
  for (const auto& [raw_n, origin] : planes) {
    const double norm = raw_n.norm();
    if (norm == 0.0) {
      continue;
    }
    const Vec3 unit_n = raw_n / norm;
    bool dup = false;
    for (const auto& [ex_n, ex_o] : unique) {
      if (unit_n.dot(ex_n) >= cos_thresh &&
          std::abs(unit_n.dot(origin - ex_o)) <= 10.0 * pos_tol) {
        dup = true;
        break;
      }
    }
    if (!dup) {
      unique.emplace_back(unit_n, origin);
    }
  }
  return unique;
}

ROCKBLOCKS_INLINE std::vector<Vec3> cell_vertices(
    const std::vector<HalfSpacePlane>& planes,
    double tolerance_m) {
  const std::size_t m = planes.size();
  if (m < 4) {
    return {};
  }
  std::vector<Vec3> verts;
  const double dedup_tol = std::max(tolerance_m, 1.0e-12);
  for (std::size_t i = 0; i < m; ++i) {
    for (std::size_t j = i + 1; j < m; ++j) {
      for (std::size_t k = j + 1; k < m; ++k) {
        Mat3 mat;
        mat.row(0) = planes[i].first.transpose();
        mat.row(1) = planes[j].first.transpose();
        mat.row(2) = planes[k].first.transpose();
        Eigen::JacobiSVD<Mat3> svd(mat);
        const auto sv = svd.singularValues();
        if (sv[0] == 0.0 || sv[2] <= 1.0e-10 * sv[0]) {
          continue;
        }
        const Vec3 ref =
            (planes[i].second + planes[j].second + planes[k].second) / 3.0;
        const Vec3 rhs(
            planes[i].first.dot(planes[i].second - ref),
            planes[j].first.dot(planes[j].second - ref),
            planes[k].first.dot(planes[k].second - ref));
        const Vec3 pt = ref + mat.inverse() * rhs;
        if (!is_finite(pt)) {
          continue;
        }
        bool feasible = true;
        for (const auto& [n, o] : planes) {
          if (n.dot(pt - o) > 10.0 * tolerance_m) {
            feasible = false;
            break;
          }
        }
        if (!feasible) {
          continue;
        }
        bool dup = false;
        for (const Vec3& ex : verts) {
          if ((pt - ex).norm() <= dedup_tol) {
            dup = true;
            break;
          }
        }
        if (!dup) {
          verts.push_back(pt);
        }
      }
    }
  }
  return verts;
}

ROCKBLOCKS_INLINE double cell_volume(
    const std::vector<Vec3>& vertices,
    const std::vector<HalfSpacePlane>& planes,
    double tolerance_m,
    double angle_tol = 1.0e-10) {
  if (vertices.size() < 4) {
    return 0.0;
  }
  const auto unique_planes = deduplicate_planes(planes, tolerance_m, angle_tol);
  Vec3 interior = Vec3::Zero();
  for (const Vec3& v : vertices) {
    interior += v;
  }
  interior /= static_cast<double>(vertices.size());

  double volume = 0.0;
  for (const auto& [normal, origin] : unique_planes) {
    std::vector<Vec3> on_plane;
    for (const Vec3& pt : vertices) {
      if (std::abs(normal.dot(pt - origin)) <= 10.0 * tolerance_m) {
        on_plane.push_back(pt);
      }
    }
    if (on_plane.size() < 3) {
      continue;
    }
    Vec3 center = Vec3::Zero();
    for (const Vec3& pt : on_plane) {
      center += pt;
    }
    center /= static_cast<double>(on_plane.size());
    const auto [axis_x, axis_y] = plane_basis(normal);
    std::sort(
        on_plane.begin(),
        on_plane.end(),
        [&](const Vec3& a, const Vec3& b) {
          return std::atan2((a - center).dot(axis_y), (a - center).dot(axis_x)) <
                 std::atan2((b - center).dot(axis_y), (b - center).dot(axis_x));
        });
    for (std::size_t idx = 1; idx + 1 < on_plane.size(); ++idx) {
      volume += std::abs(
                    (on_plane[0] - interior)
                        .dot((on_plane[idx] - interior)
                                 .cross(on_plane[idx + 1] - interior))) /
                6.0;
    }
  }
  return volume;
}

ROCKBLOCKS_INLINE std::optional<std::vector<Vec3>> block_shell_vertices(
    const BlockCandidate& block,
    const std::map<ShellId, const Shell*>& shells,
    const shell_grouping_detail::ArrangementLookup& lookup) {
  const auto shell_it = shells.find(block.outer_shell_id);
  if (shell_it == shells.end()) {
    return std::nullopt;
  }
  std::vector<Vec3> pts;
  for (const FaceUse& fu : shell_it->second->face_uses) {
    const auto face_it = lookup.faces.find(fu.face_id);
    if (face_it == lookup.faces.end()) {
      return std::nullopt;
    }
    for (EdgeId eid : face_it->second->outer_loop.edge_ids) {
      const auto edge_it = lookup.edges.find(eid);
      if (edge_it == lookup.edges.end()) {
        return std::nullopt;
      }
      const auto s_it = lookup.vertices.find(edge_it->second->start_vertex_id);
      const auto e_it = lookup.vertices.find(edge_it->second->end_vertex_id);
      if (s_it == lookup.vertices.end() || e_it == lookup.vertices.end()) {
        return std::nullopt;
      }
      pts.push_back(s_it->second->xyz);
      pts.push_back(e_it->second->xyz);
    }
  }
  if (pts.empty()) {
    return std::nullopt;
  }
  return pts;
}

ROCKBLOCKS_INLINE std::pair<std::optional<std::vector<HalfSpacePlane>>, bool>
block_outward_planes(
    const BlockCandidate& block,
    const std::map<ShellId, const Shell*>& shells,
    const shell_grouping_detail::ArrangementLookup& lookup,
    double pos_tol,
    double angle_tol) {
  const auto shell_it = shells.find(block.outer_shell_id);
  if (shell_it == shells.end()) {
    return {std::nullopt, false};
  }
  std::vector<HalfSpacePlane> raw_planes;
  std::vector<Vec3> all_pts;
  for (const FaceUse& fu : shell_it->second->face_uses) {
    const auto face_it = lookup.faces.find(fu.face_id);
    if (face_it == lookup.faces.end()) {
      return {std::nullopt, false};
    }
    std::vector<EdgeId> ordered = face_it->second->outer_loop.edge_ids;
    if (fu.orientation == -1) {
      std::reverse(ordered.begin(), ordered.end());
    }
    std::vector<Vec3> pts;
    pts.reserve(ordered.size());
    for (EdgeId eid : ordered) {
      const auto edge_it = lookup.edges.find(eid);
      if (edge_it == lookup.edges.end()) {
        return {std::nullopt, false};
      }
      const VertexId vid = fu.orientation == 1
                               ? edge_it->second->start_vertex_id
                               : edge_it->second->end_vertex_id;
      const auto v_it = lookup.vertices.find(vid);
      if (v_it == lookup.vertices.end()) {
        return {std::nullopt, false};
      }
      pts.push_back(v_it->second->xyz);
      all_pts.push_back(v_it->second->xyz);
    }
    if (pts.size() < 3) {
      return {std::nullopt, false};
    }
    const Vec3& anchor = pts.front();
    Vec3 normal = Vec3::Zero();
    for (std::size_t i = 0; i < pts.size(); ++i) {
      normal += (pts[i] - anchor).cross(pts[(i + 1) % pts.size()] - anchor);
    }
    const double norm_len = normal.norm();
    if (norm_len == 0.0) {
      return {std::nullopt, false};
    }
    raw_planes.emplace_back(normal / norm_len, anchor);
  }
  auto planes = deduplicate_planes(raw_planes, pos_tol, angle_tol);
  if (planes.size() < 4) {
    return {std::nullopt, false};
  }
  bool is_convex = true;
  for (const auto& [n, o] : planes) {
    for (const Vec3& pt : all_pts) {
      if (n.dot(pt - o) > 10.0 * pos_tol) {
        is_convex = false;
        break;
      }
    }
    if (!is_convex) {
      break;
    }
  }
  return {std::move(planes), is_convex};
}

ROCKBLOCKS_INLINE std::vector<Vec3> block_interior_probes(
    const BlockCandidate& block,
    const std::map<ShellId, const Shell*>& shells,
    const shell_grouping_detail::ArrangementLookup& lookup,
    double area_tol,
    double pos_tol) {
  std::vector<Vec3> probes;
  const auto outer_it = shells.find(block.outer_shell_id);
  if (outer_it == shells.end()) {
    return probes;
  }
  const auto outer_tris =
      verification_block_detail::shell_triangles_strict(
          *outer_it->second, lookup, area_tol);
  if (!outer_tris.has_value()) {
    return probes;
  }
  std::vector<std::vector<Triangle3>> cavity_tris;
  for (ShellId cav_id : block.cavity_shell_ids) {
    const auto cav_it = shells.find(cav_id);
    if (cav_it != shells.end()) {
      if (auto ct = verification_block_detail::shell_triangles_strict(
              *cav_it->second, lookup, area_tol)) {
        cavity_tris.push_back(std::move(*ct));
      }
    }
  }
  const double tol = std::max(pos_tol, 1.0e-12);
  for (const Triangle3& tri : *outer_tris) {
    const Vec3 cross = (tri[1] - tri[0]).cross(tri[2] - tri[0]);
    const double norm = cross.norm();
    if (0.5 * norm <= area_tol) {
      continue;
    }
    const Vec3 n = cross / norm;
    const double perim = (tri[1] - tri[0]).norm() +
                         (tri[2] - tri[1]).norm() +
                         (tri[0] - tri[2]).norm();
    const double inradius = perim > 0.0 ? norm / perim : 0.0;
    const Vec3 centroid = (tri[0] + tri[1] + tri[2]) / 3.0;
    for (double step : {std::min(0.25 * inradius, 1.0e-2), 1.0e-4, 1.0e-6}) {
      if (step <= 10.0 * pos_tol) {
        continue;
      }
      const Vec3 candidate = centroid - step * n;
      if (shell_grouping_detail::point_in_triangles(candidate, *outer_tris, tol) != 1) {
        continue;
      }
      bool in_cav = false;
      for (const auto& ct : cavity_tris) {
        if (shell_grouping_detail::point_in_triangles(candidate, ct, tol) >= 0) {
          in_cav = true;
          break;
        }
      }
      if (!in_cav) {
        probes.push_back(candidate);
        break;
      }
    }
    if (probes.size() >= 24) {
      return probes;
    }
  }
  return probes;
}

ROCKBLOCKS_INLINE std::optional<std::vector<HalfSpacePlane>>
extract_exterior_boundary_planes(
    const WorkingModel& working,
    double tolerance_m,
    double angle_tol) {
  std::vector<const CuttingSurface*> boundary_surfaces;
  std::vector<Vec3> centroids;
  for (const CuttingSurface& surface : working.surfaces) {
    if (!surface.boundary_roles.contains(BoundaryRole::OriginalExterior)) {
      continue;
    }
    const auto* poly = std::get_if<PolygonRegion>(&surface.region);
    if (poly == nullptr || poly->outer_loop_uv.size() < 3) {
      return std::nullopt;
    }
    Vec3 c = Vec3::Zero();
    for (const Vec2& uv : poly->outer_loop_uv) {
      c += unproject_from_uv(poly->frame, uv);
    }
    c /= static_cast<double>(poly->outer_loop_uv.size());
    boundary_surfaces.push_back(&surface);
    centroids.push_back(c);
  }
  if (boundary_surfaces.size() < 4) {
    return std::nullopt;
  }
  Vec3 region_centroid = Vec3::Zero();
  for (const Vec3& c : centroids) {
    region_centroid += c;
  }
  region_centroid /= static_cast<double>(centroids.size());

  std::vector<HalfSpacePlane> planes;
  planes.reserve(boundary_surfaces.size());
  for (std::size_t i = 0; i < boundary_surfaces.size(); ++i) {
    const auto& poly = std::get<PolygonRegion>(boundary_surfaces[i]->region);
    Vec3 normal = poly.frame.basis_xyz.col(2).normalized();
    if (normal.dot(centroids[i] - region_centroid) < 0.0) {
      normal = -normal;
    }
    planes.emplace_back(normal, centroids[i]);
  }
  return deduplicate_planes(planes, tolerance_m, angle_tol);
}

}  // namespace verification_system_detail

ROCKBLOCKS_INLINE CheckResult check_duplicate_blocks(
    const CandidateBlockSystem& system,
    const GeometryBackend& backend) {
  using namespace verification_system_detail;
  const double pos_tol = backend.tolerances().position_residual_m;
  const double area_tol = backend.tolerances().degenerate_area_m2;
  const double quant_grid = std::max(pos_tol, 1.0e-12);
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);

  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  using FaceSig = std::pair<std::vector<FaceId>, std::vector<ShellId>>;
  std::set<FaceSig> face_signatures;

  using QPoint = std::array<std::int64_t, 3>;
  using QTri = std::array<QPoint, 3>;
  using GeomSig =
      std::tuple<std::vector<QPoint>, std::vector<QTri>, std::vector<ShellId>>;
  std::set<GeomSig> geom_signatures;

  for (const BlockCandidate& block : system.blocks) {
    const auto shell_it = shells.find(block.outer_shell_id);
    if (shell_it == shells.end()) {
      return make_sys_result(
          "system.duplicate_blocks",
          CheckStatus::Fail,
          "block shell reference",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.system_checks",
              "Block references an unknown shell")});
    }
    std::vector<ShellId> cavity_sig = block.cavity_shell_ids;
    std::sort(cavity_sig.begin(), cavity_sig.end());

    std::vector<FaceId> face_ids;
    face_ids.reserve(shell_it->second->face_uses.size());
    for (const FaceUse& fu : shell_it->second->face_uses) {
      face_ids.push_back(fu.face_id);
    }
    std::sort(face_ids.begin(), face_ids.end());

    if (!face_signatures.emplace(face_ids, cavity_sig).second) {
      return make_sys_result(
          "system.duplicate_blocks",
          CheckStatus::Fail,
          "normalized face-set duplicate candidate",
          {Diagnostic(
              "OVERLAPPING_BLOCKS",
              Severity::Error,
              "verification.system_checks",
              "Two block candidates use the same face set")});
    }

    std::set<QPoint> vert_set;
    std::vector<QTri> tri_keys;
    for (const FaceUse& fu : shell_it->second->face_uses) {
      const auto face_it = lookup.faces.find(fu.face_id);
      if (face_it == lookup.faces.end()) {
        return make_sys_result(
            "system.duplicate_blocks",
            CheckStatus::Fail,
            "shell face reference",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.system_checks",
                "Shell references an unknown face")});
      }
      std::vector<EdgeId> ordered = face_it->second->outer_loop.edge_ids;
      if (fu.orientation == -1) {
        std::reverse(ordered.begin(), ordered.end());
      }
      std::vector<Vec3> poly_pts;
      poly_pts.reserve(ordered.size());
      for (EdgeId eid : ordered) {
        const auto edge_it = lookup.edges.find(eid);
        if (edge_it == lookup.edges.end()) {
          return make_sys_result(
              "system.duplicate_blocks",
              CheckStatus::Fail,
              "face edge reference",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.system_checks",
                  "Face references an unknown edge")});
        }
        const VertexId vid = fu.orientation == 1
                                 ? edge_it->second->start_vertex_id
                                 : edge_it->second->end_vertex_id;
        const auto v_it = lookup.vertices.find(vid);
        if (v_it == lookup.vertices.end()) {
          return make_sys_result(
              "system.duplicate_blocks",
              CheckStatus::Fail,
              "edge vertex reference",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.system_checks",
                  "Edge references an unknown vertex")});
        }
        poly_pts.push_back(v_it->second->xyz);
        vert_set.insert(quantize_point(v_it->second->xyz, quant_grid));
      }
      const auto tris =
          shell_grouping_detail::triangulate_3d(poly_pts, {}, area_tol);
      for (const Triangle3& tri : tris) {
        QTri qt{
            quantize_point(tri[0], quant_grid),
            quantize_point(tri[1], quant_grid),
            quantize_point(tri[2], quant_grid)};
        std::sort(qt.begin(), qt.end());
        tri_keys.push_back(qt);
      }
    }
    std::vector<QPoint> sorted_verts(vert_set.begin(), vert_set.end());
    std::sort(tri_keys.begin(), tri_keys.end());
    if (!geom_signatures
             .emplace(
                 std::move(sorted_verts),
                 std::move(tri_keys),
                 std::move(cavity_sig))
             .second) {
      return make_sys_result(
          "system.duplicate_blocks",
          CheckStatus::Fail,
          "normalized geometric boundary duplicate candidate",
          {Diagnostic(
              "OVERLAPPING_BLOCKS",
              Severity::Error,
              "verification.system_checks",
              "Two block candidates share identical boundary geometry")});
    }
  }

  return make_sys_result(
      "system.duplicate_blocks",
      CheckStatus::Pass,
      "candidate face-set and geometric boundary uniqueness");
}

ROCKBLOCKS_INLINE CheckResult check_interface_consistency(
    const CandidateBlockSystem& system,
    std::span<const SharedInterface> interfaces,
    const WorkingModel& working,
    const Capabilities& capabilities = {}) {
  using namespace verification_system_detail;
  if (system.model_revision != working.model_revision) {
    return make_sys_result(
        "system.interface_consistency",
        CheckStatus::Fail,
        "revision consistency",
        {Diagnostic(
            "REVISION_MISMATCH",
            Severity::Error,
            "verification.system_checks",
            "Interface and candidate revisions differ")});
  }

  std::map<FaceId, const FacePatch*> faces_by_id;
  for (const FacePatch& face : system.arrangement.faces) {
    faces_by_id.emplace(face.face_id, &face);
  }
  std::map<ShellId, const Shell*> shells_by_id;
  for (const Shell& shell : system.shells) {
    shells_by_id.emplace(shell.shell_id, &shell);
  }
  std::set<BlockId> block_ids;
  for (const BlockCandidate& block : system.blocks) {
    block_ids.insert(block.block_id);
  }
  std::map<SurfaceId, const CuttingSurface*> working_surfaces;
  for (const CuttingSurface& surf : working.surfaces) {
    working_surfaces.emplace(surf.surface_id, &surf);
  }

  const bool allow_multiple = capabilities.multiple_shells;
  std::map<FaceId, std::vector<std::pair<BlockId, int>>> uses_by_face;
  for (const BlockCandidate& block : system.blocks) {
    if (!block.cavity_shell_ids.empty() && !allow_multiple) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Indeterminate,
          "P0 single-shell interface profile",
          {Diagnostic(
              "UNSUPPORTED_MULTIPLE_SHELLS",
              Severity::Warning,
              "verification.system_checks",
              "Cavity shells are outside P0")});
    }
    const auto outer_it = shells_by_id.find(block.outer_shell_id);
    if (outer_it == shells_by_id.end()) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "block shell reference",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Block references an unknown outer shell")});
    }
    std::vector<const Shell*> active_shells{outer_it->second};
    for (ShellId cav_id : block.cavity_shell_ids) {
      const auto cav_it = shells_by_id.find(cav_id);
      if (cav_it == shells_by_id.end()) {
        return make_sys_result(
            "system.interface_consistency",
            CheckStatus::Fail,
            "block cavity shell reference",
            {Diagnostic(
                "INTERFACE_INCONSISTENCY",
                Severity::Error,
                "verification.system_checks",
                "Block references an unknown cavity shell")});
      }
      active_shells.push_back(cav_it->second);
    }
    for (const Shell* shell : active_shells) {
      for (const FaceUse& fu : shell->face_uses) {
        if (!faces_by_id.contains(fu.face_id)) {
          return make_sys_result(
              "system.interface_consistency",
              CheckStatus::Fail,
              "shell face reference",
              {Diagnostic(
                  "INTERFACE_INCONSISTENCY",
                  Severity::Error,
                  "verification.system_checks",
                  "Shell references an unknown FaceId")});
        }
        uses_by_face[fu.face_id].emplace_back(block.block_id, fu.orientation);
      }
    }
  }

  std::set<FaceId> seen_interface_faces;
  for (const SharedInterface& iface : interfaces) {
    const FaceId fid = iface.face_id;
    if (!seen_interface_faces.insert(fid).second) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "interface face uniqueness",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Duplicate SharedInterface for FaceId " + std::to_string(fid))});
    }
    const auto face_it = faces_by_id.find(fid);
    if (face_it == faces_by_id.end()) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "interface face reference",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Interface references an unknown face")});
    }
    const FacePatch& face = *face_it->second;

    if ((iface.side_a.block_id.has_value() &&
         !block_ids.contains(*iface.side_a.block_id)) ||
        (iface.side_b.block_id.has_value() &&
         !block_ids.contains(*iface.side_b.block_id))) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "interface block reference",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Interface references an unknown block")});
    }
    if (!iface.side_a.block_id.has_value() &&
        !iface.side_b.block_id.has_value()) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "interface region side validation",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Interface cannot connect exterior to exterior")});
    }
    if (iface.side_a.block_id.has_value() &&
        iface.side_b.block_id.has_value() &&
        *iface.side_a.block_id == *iface.side_b.block_id) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "distinct block interface requirement",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Interface cannot have the same block on both sides")});
    }

    const auto uses_it = uses_by_face.find(fid);
    if (uses_it == uses_by_face.end() || uses_it->second.empty()) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "interface face-use match",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Interface for unused FaceId " + std::to_string(fid))});
    }

    std::optional<std::set<BoundaryRole>> surf_roles;
    if (!working_surfaces.empty()) {
      if (face.support_surface_ids.empty()) {
        return make_sys_result(
            "system.interface_consistency",
            CheckStatus::Fail,
            "interface support surface provenance",
            {Diagnostic(
                "INTERFACE_INCONSISTENCY",
                Severity::Error,
                "verification.system_checks",
                "Face " + std::to_string(fid) +
                    " lacks valid working support surfaces")});
      }
      std::set<BoundaryRole> roles;
      std::set<SourceId> surf_sources;
      for (SurfaceId sid : face.support_surface_ids) {
        const auto s_it = working_surfaces.find(sid);
        if (s_it == working_surfaces.end()) {
          return make_sys_result(
              "system.interface_consistency",
              CheckStatus::Fail,
              "interface support surface provenance",
              {Diagnostic(
                  "INTERFACE_INCONSISTENCY",
                  Severity::Error,
                  "verification.system_checks",
                  "Face " + std::to_string(fid) +
                      " lacks valid working support surfaces")});
        }
        roles.insert(
            s_it->second->boundary_roles.begin(),
            s_it->second->boundary_roles.end());
        surf_sources.insert(
            s_it->second->source.source_ids.begin(),
            s_it->second->source.source_ids.end());
      }
      for (const SourceId& src : iface.source_ids) {
        if (!surf_sources.contains(src)) {
          return make_sys_result(
              "system.interface_consistency",
              CheckStatus::Fail,
              "interface source provenance",
              {Diagnostic(
                  "INTERFACE_INCONSISTENCY",
                  Severity::Error,
                  "verification.system_checks",
                  "Interface for FaceId " + std::to_string(fid) +
                      " carries invalid source IDs")});
        }
      }
      surf_roles = std::move(roles);
    }

    const auto& uses = uses_it->second;
    if (uses.size() == 1) {
      const BlockId used_bid = uses[0].first;
      const bool a_block = iface.side_a.block_id.has_value();
      const bool b_block = iface.side_b.block_id.has_value();
      const std::optional<BlockId> block_side =
          a_block ? iface.side_a.block_id : iface.side_b.block_id;
      const std::optional<std::string> ext_side =
          !a_block ? iface.side_a.exterior_region_ref
                   : iface.side_b.exterior_region_ref;
      const bool role_ok =
          (iface.boundary_roles ==
           std::set<BoundaryRole>{BoundaryRole::OriginalExterior}) ||
          (iface.boundary_roles ==
           std::set<BoundaryRole>{BoundaryRole::ExcavationFreeFace});
      if (a_block == b_block || !block_side.has_value() ||
          *block_side != used_bid || !ext_side.has_value() ||
          *ext_side != "exterior" || !role_ok) {
        return make_sys_result(
            "system.interface_consistency",
            CheckStatus::Fail,
            "single-sided exterior interface contract",
            {Diagnostic(
                "INTERFACE_INCONSISTENCY",
                Severity::Error,
                "verification.system_checks",
                "Single-used FaceId " + std::to_string(fid) +
                    " must have ORIGINAL_EXTERIOR or EXCAVATION_FREE_FACE and exterior side")});
      }
      if (surf_roles.has_value()) {
        const bool orig_match =
            iface.boundary_roles.contains(BoundaryRole::OriginalExterior) &&
            surf_roles->contains(BoundaryRole::OriginalExterior);
        const bool exc_match =
            iface.boundary_roles.contains(BoundaryRole::ExcavationFreeFace) &&
            surf_roles->contains(BoundaryRole::ExcavationFreeFace);
        if (!orig_match && !exc_match) {
          return make_sys_result(
              "system.interface_consistency",
              CheckStatus::Fail,
              "single-sided exterior working provenance",
              {Diagnostic(
                  "INTERFACE_INCONSISTENCY",
                  Severity::Error,
                  "verification.system_checks",
                  "Single-used FaceId " + std::to_string(fid) +
                      " lacks matching exterior/excavation working surface role")});
        }
      }
    } else if (uses.size() == 2) {
      const auto [b0, o0] = uses[0];
      const auto [b1, o1] = uses[1];
      if (b0 == b1 || o0 != -o1) {
        return make_sys_result(
            "system.interface_consistency",
            CheckStatus::Fail,
            "shared face opposite orientation check",
            {Diagnostic(
                "INTERFACE_INCONSISTENCY",
                Severity::Error,
                "verification.system_checks",
                "Shared FaceId " + std::to_string(fid) +
                    " lacks opposite orientations between distinct blocks")});
      }
      const std::set<BlockId> expected_blocks{b0, b1};
      const bool sides_ok =
          iface.side_a.block_id.has_value() &&
          iface.side_b.block_id.has_value() &&
          std::set<BlockId>{*iface.side_a.block_id, *iface.side_b.block_id} ==
              expected_blocks &&
          iface.boundary_roles ==
              std::set<BoundaryRole>{BoundaryRole::JointInterface};
      if (!sides_ok) {
        return make_sys_result(
            "system.interface_consistency",
            CheckStatus::Fail,
            "two-sided joint interface contract",
            {Diagnostic(
                "INTERFACE_INCONSISTENCY",
                Severity::Error,
                "verification.system_checks",
                "Two-used FaceId " + std::to_string(fid) +
                    " interface sides or role mismatch")});
      }
      if (surf_roles.has_value() &&
          (surf_roles->contains(BoundaryRole::OriginalExterior) ||
           surf_roles->contains(BoundaryRole::ExcavationFreeFace))) {
        return make_sys_result(
            "system.interface_consistency",
            CheckStatus::Fail,
            "shared joint working provenance",
            {Diagnostic(
                "INTERFACE_INCONSISTENCY",
                Severity::Error,
                "verification.system_checks",
                "Exterior or excavation-free boundary FaceId " +
                    std::to_string(fid) +
                    " cannot be shared between two blocks")});
      }
    } else {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "manifold face-use multiplicity",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "FaceId " + std::to_string(fid) +
                  " is used by more than two blocks")});
    }
  }

  if (seen_interface_faces.size() != uses_by_face.size()) {
    return make_sys_result(
        "system.interface_consistency",
        CheckStatus::Fail,
        "complete block face interface coverage",
        {Diagnostic(
            "INTERFACE_INCONSISTENCY",
            Severity::Error,
            "verification.system_checks",
            "Every block shell face use must have a matching SharedInterface")});
  }
  for (const auto& [fid, uses] : uses_by_face) {
    static_cast<void>(uses);
    if (!seen_interface_faces.contains(fid)) {
      return make_sys_result(
          "system.interface_consistency",
          CheckStatus::Fail,
          "complete block face interface coverage",
          {Diagnostic(
              "INTERFACE_INCONSISTENCY",
              Severity::Error,
              "verification.system_checks",
              "Every block shell face use must have a matching SharedInterface")});
    }
  }

  return make_sys_result(
      "system.interface_consistency",
      CheckStatus::Pass,
      "1:1 face-use matching, opposite orientations, role/side consistency, and working provenance");
}

ROCKBLOCKS_INLINE CheckResult check_interior_overlaps(
    const CandidateBlockSystem& system,
    const GeometryBackend& backend) {
  using namespace verification_system_detail;
  const double pos_tol = backend.tolerances().position_residual_m;
  const double angle_tol = backend.tolerances().angle_rad;
  const double vol_tol = backend.tolerances().degenerate_volume_m3;
  const double area_tol = backend.tolerances().degenerate_area_m2;
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);

  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  std::vector<AABB3> block_aabbs;
  block_aabbs.reserve(system.blocks.size());
  std::vector<std::pair<std::optional<std::vector<HalfSpacePlane>>, bool>>
      block_polyhedra;
  block_polyhedra.reserve(system.blocks.size());

  for (const BlockCandidate& block : system.blocks) {
    const auto pts = block_shell_vertices(block, shells, lookup);
    if (!pts.has_value()) {
      return make_sys_result(
          "system.interior_overlaps",
          CheckStatus::Fail,
          "block AABB construction",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.system_checks",
              "Block bounds could not be constructed")});
    }
    block_aabbs.push_back(AABB3::from_points(*pts));
    block_polyhedra.push_back(
        block_outward_planes(block, shells, lookup, pos_tol, angle_tol));
  }

  const auto pairs = candidate_pairs(block_aabbs, pos_tol);
  const double cos_thresh = std::cos(std::max(angle_tol, 1.0e-7));
  std::optional<CheckResult> cached_self_inter;

  for (const auto& [first_idx, second_idx] : pairs) {
    const AABB3& box_a = block_aabbs[first_idx];
    const AABB3& box_b = block_aabbs[second_idx];
    const Vec3 overlap_min = box_a.min_xyz.cwiseMax(box_b.min_xyz);
    const Vec3 overlap_max = box_a.max_xyz.cwiseMin(box_b.max_xyz);
    if (((overlap_max - overlap_min).array() <= pos_tol).any()) {
      continue;
    }

    const auto& [first_planes, first_convex] = block_polyhedra[first_idx];
    const auto& [second_planes, second_convex] = block_polyhedra[second_idx];

    if (first_convex && second_convex &&
        first_planes.has_value() && second_planes.has_value() &&
        system.blocks[first_idx].cavity_shell_ids.empty() &&
        system.blocks[second_idx].cavity_shell_ids.empty()) {
      bool separated = false;
      for (const auto& [na, oa] : *first_planes) {
        for (const auto& [nb, ob] : *second_planes) {
          if (na.dot(nb) <= -cos_thresh && na.dot(oa - ob) <= 10.0 * pos_tol) {
            separated = true;
            break;
          }
        }
        if (separated) {
          break;
        }
      }
      if (separated) {
        continue;
      }

      std::vector<HalfSpacePlane> combined = *first_planes;
      combined.insert(
          combined.end(), second_planes->begin(), second_planes->end());
      combined = deduplicate_planes(combined, pos_tol, angle_tol);
      const auto inter_verts = cell_vertices(combined, pos_tol);
      if (inter_verts.size() < 4) {
        continue;
      }
      const double inter_vol =
          cell_volume(inter_verts, combined, pos_tol, angle_tol);
      if (inter_vol <= vol_tol) {
        continue;
      }
      Vec3 witness = Vec3::Zero();
      for (const Vec3& v : inter_verts) {
        witness += v;
      }
      witness /= static_cast<double>(inter_verts.size());
      const auto loc_a = verification_block_detail::point_in_block_status(
          witness, system.blocks[first_idx], shells, lookup, pos_tol, area_tol);
      const auto loc_b = verification_block_detail::point_in_block_status(
          witness, system.blocks[second_idx], shells, lookup, pos_tol, area_tol);
      if (!loc_a.has_value() || !loc_b.has_value()) {
        return make_sys_result(
            "system.interior_overlaps",
            CheckStatus::Indeterminate,
            "convex polyhedron overlap point-in-block witness",
            {Diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                Severity::Warning,
                "verification.system_checks",
                "Could not classify convex overlap witness")});
      }
      if (*loc_a == 1 && *loc_b == 1) {
        return make_sys_result(
            "system.interior_overlaps",
            CheckStatus::Fail,
            "convex half-space intersection witness",
            {Diagnostic(
                "OVERLAPPING_BLOCKS",
                Severity::Error,
                "verification.system_checks",
                "Two blocks share a positive-volume interior overlap")});
      }
      continue;
    }

    const Vec3 center = 0.5 * (overlap_min + overlap_max);
    const auto loc_a = verification_block_detail::point_in_block_status(
        center, system.blocks[first_idx], shells, lookup, pos_tol, area_tol);
    const auto loc_b = verification_block_detail::point_in_block_status(
        center, system.blocks[second_idx], shells, lookup, pos_tol, area_tol);
    if (!loc_a.has_value() || !loc_b.has_value()) {
      return make_sys_result(
          "system.interior_overlaps",
          CheckStatus::Indeterminate,
          "non-convex overlap point-in-block validation",
          {Diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              Severity::Warning,
              "verification.system_checks",
              "Could not classify overlap center point")});
    }
    if (*loc_a == 1 && *loc_b == 1) {
      return make_sys_result(
          "system.interior_overlaps",
          CheckStatus::Fail,
          "strict interior witness point for block overlap",
          {Diagnostic(
              "OVERLAPPING_BLOCKS",
              Severity::Error,
              "verification.system_checks",
              "Two blocks contain a strict interior witness point")});
    }

    if (!cached_self_inter.has_value()) {
      cached_self_inter = check_self_intersections(system, backend);
    }
    if (cached_self_inter->status != CheckStatus::Pass) {
      return make_sys_result(
          "system.interior_overlaps",
          cached_self_inter->status,
          "prerequisite (" + cached_self_inter->check_id + ")",
          cached_self_inter->diagnostics);
    }

    const auto probes_a = block_interior_probes(
        system.blocks[first_idx], shells, lookup, area_tol, pos_tol);
    const auto probes_b = block_interior_probes(
        system.blocks[second_idx], shells, lookup, area_tol, pos_tol);
    for (const Vec3& probe : probes_a) {
      const auto loc = verification_block_detail::point_in_block_status(
          probe, system.blocks[second_idx], shells, lookup, pos_tol, area_tol);
      if (loc.has_value() && *loc == 1) {
        return make_sys_result(
            "system.interior_overlaps",
            CheckStatus::Fail,
            "non-convex interior probe overlap witness",
            {Diagnostic(
                "OVERLAPPING_BLOCKS",
                Severity::Error,
                "verification.system_checks",
                "First block interior probe lies strictly inside second block")});
      }
    }
    for (const Vec3& probe : probes_b) {
      const auto loc = verification_block_detail::point_in_block_status(
          probe, system.blocks[first_idx], shells, lookup, pos_tol, area_tol);
      if (loc.has_value() && *loc == 1) {
        return make_sys_result(
            "system.interior_overlaps",
            CheckStatus::Fail,
            "non-convex interior probe overlap witness",
            {Diagnostic(
                "OVERLAPPING_BLOCKS",
                Severity::Error,
                "verification.system_checks",
                "Second block interior probe lies strictly inside first block")});
      }
    }
  }

  return make_sys_result(
      "system.interior_overlaps",
      CheckStatus::Pass,
      "deterministic convex half-space intersection and interior witness overlap check");
}

ROCKBLOCKS_INLINE bool point_strictly_inside_source_solid(
    const Vec3& point,
    const SourceSolid& solid,
    double pos_tol) {
  std::vector<std::array<Vec3, 3>> tris;
  for (const SourceBoundaryFace& bf : solid.boundary_faces) {
    const PolygonRegion& poly = bf.region;
    std::vector<Vec3> outer_pts;
    outer_pts.reserve(poly.outer_loop_uv.size());
    for (const Vec2& uv : poly.outer_loop_uv) {
      outer_pts.push_back(unproject_from_uv(poly.frame, uv));
    }
    const auto face_tris =
        shell_grouping_detail::triangulate_3d(outer_pts, {}, 1.0e-20);
    tris.insert(tris.end(), face_tris.begin(), face_tris.end());
  }
  if (tris.empty()) {
    return false;
  }
  const double tol = std::max(pos_tol, 1.0e-12);
  return shell_grouping_detail::point_in_triangles(point, tris, tol) == 1;
}

ROCKBLOCKS_INLINE CheckResult check_volume_balance(
    const CandidateBlockSystem& system,
    const WorkingModel& working,
    const GeometryBackend& backend,
    const CandidateBlockSystem* pre_excavation_system = nullptr,
    const SourceSolid* excavation_solid = nullptr) {
  using namespace verification_system_detail;
  static_cast<void>(excavation_solid);
  if (system.model_revision != working.model_revision) {
    return make_sys_result(
        "system.volume_balance",
        CheckStatus::Fail,
        "revision and volume balance",
        {Diagnostic(
            "REVISION_MISMATCH",
            Severity::Error,
            "verification.system_checks",
            "Candidate and working revisions differ")});
  }

  const double area_tol = backend.tolerances().degenerate_area_m2;

  if (pre_excavation_system != nullptr) {
    const auto measure_system_volume =
        [area_tol](const CandidateBlockSystem& sys) -> std::optional<double> {
      const shell_grouping_detail::ArrangementLookup lkp(sys.arrangement);
      std::map<ShellId, const Shell*> sh_map;
      for (const Shell& sh : sys.shells) {
        sh_map.emplace(sh.shell_id, &sh);
      }
      double total = 0.0;
      for (const BlockCandidate& blk : sys.blocks) {
        const auto o_it = sh_map.find(blk.outer_shell_id);
        if (o_it == sh_map.end()) {
          return std::nullopt;
        }
        const auto ov = verification_block_detail::independent_signed_volume(
            *o_it->second, lkp, area_tol);
        if (!ov.has_value()) {
          return std::nullopt;
        }
        double v = *ov;
        for (ShellId cid : blk.cavity_shell_ids) {
          const auto c_it = sh_map.find(cid);
          if (c_it == sh_map.end()) {
            return std::nullopt;
          }
          const auto cv = verification_block_detail::independent_signed_volume(
              *c_it->second, lkp, area_tol);
          if (!cv.has_value()) {
            return std::nullopt;
          }
          v += *cv;
        }
        total += v;
      }
      return total;
    };

    const auto before_vol = measure_system_volume(*pre_excavation_system);
    const auto after_vol = measure_system_volume(system);
    const double vol_cmp_tol = backend.tolerances().volume_comparison_abs_m3;
    if (!before_vol.has_value() || !after_vol.has_value() ||
        !std::isfinite(*before_vol) || !std::isfinite(*after_vol) ||
        *after_vol < -vol_cmp_tol || *after_vol > *before_vol + vol_cmp_tol) {
      return make_sys_result(
          "system.volume_balance",
          CheckStatus::Fail,
          "excavation-aware block volume comparison",
          {Diagnostic(
              "VOLUME_MISMATCH",
              Severity::Error,
              "verification.system_checks",
              "Post-excavation block volume is invalid or exceeds the pre-excavation volume")});
    }
    return make_sys_result(
        "system.volume_balance",
        CheckStatus::Pass,
        "excavation-aware pre/post block volume balance");
  }

  const double pos_tol = backend.tolerances().position_residual_m;
  const double angle_tol = backend.tolerances().angle_rad;
  const double vol_tol = backend.tolerances().degenerate_volume_m3;

  const auto boundary_planes =
      extract_exterior_boundary_planes(working, pos_tol, angle_tol);
  if (!boundary_planes.has_value()) {
    return make_sys_result(
        "system.volume_balance",
        CheckStatus::Indeterminate,
        "source exterior rock solid volume calculation",
        {Diagnostic(
            "UNSUPPORTED_GEOMETRY",
            Severity::Warning,
            "verification.system_checks",
            "Working model does not provide enough exterior boundary planes")});
  }

  const auto source_verts = cell_vertices(*boundary_planes, pos_tol);
  double source_volume =
      cell_volume(source_verts, *boundary_planes, pos_tol, angle_tol);
  if (source_verts.size() < 4 || source_volume <= vol_tol) {
    // Fallback to triangulated exterior boundary volume.
    const auto ext_tris =
        shell_grouping_detail::original_solid_triangles(working, area_tol);
    if (ext_tris.empty()) {
      return make_sys_result(
          "system.volume_balance",
          CheckStatus::Indeterminate,
          "source exterior rock solid volume calculation",
          {Diagnostic(
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              "verification.system_checks",
              "Exterior boundary faces do not enclose a non-degenerate volume")});
    }
    const Vec3& ref = ext_tris.front()[0];
    double sv = 0.0;
    for (const Triangle3& tri : ext_tris) {
      sv += (tri[0] - ref).dot((tri[1] - ref).cross(tri[2] - ref)) / 6.0;
    }
    source_volume = std::abs(sv);
    if (source_volume <= vol_tol) {
      return make_sys_result(
          "system.volume_balance",
          CheckStatus::Indeterminate,
          "source exterior rock solid volume calculation",
          {Diagnostic(
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              "verification.system_checks",
              "Exterior boundary faces do not enclose a non-degenerate volume")});
    }
  }

  const bool allow_multiple = backend.capabilities().multiple_shells;
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  double block_volume = 0.0;
  for (const BlockCandidate& block : system.blocks) {
    if (!block.cavity_shell_ids.empty() && !allow_multiple) {
      return make_sys_result(
          "system.volume_balance",
          CheckStatus::Indeterminate,
          "P0 single-shell volume balance",
          {Diagnostic(
              "UNSUPPORTED_MULTIPLE_SHELLS",
              Severity::Warning,
              "verification.system_checks",
              "Cavity shells are outside P0")});
    }
    const auto outer_it = shells.find(block.outer_shell_id);
    if (outer_it == shells.end()) {
      return make_sys_result(
          "system.volume_balance",
          CheckStatus::Fail,
          "candidate volume references",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.system_checks",
              "Block references an unknown shell")});
    }
    const auto outer_vol = verification_block_detail::independent_signed_volume(
        *outer_it->second, lookup, area_tol);
    if (!outer_vol.has_value()) {
      return make_sys_result(
          "system.volume_balance",
          CheckStatus::Fail,
          "candidate shell measurement",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.system_checks",
              "Outer shell could not be measured")});
    }
    double vol = *outer_vol;
    for (ShellId cav_id : block.cavity_shell_ids) {
      const auto cav_it = shells.find(cav_id);
      if (cav_it == shells.end()) {
        return make_sys_result(
            "system.volume_balance",
            CheckStatus::Fail,
            "candidate cavity shell references",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.system_checks",
                "Block references an unknown cavity shell")});
      }
      const auto cav_vol = verification_block_detail::independent_signed_volume(
          *cav_it->second, lookup, area_tol);
      if (!cav_vol.has_value()) {
        return make_sys_result(
            "system.volume_balance",
            CheckStatus::Fail,
            "candidate cavity shell measurement",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.system_checks",
                "Cavity shell could not be measured")});
      }
      vol += *cav_vol;
    }
    if (!std::isfinite(vol) || vol <= 0.0) {
      return make_sys_result(
          "system.volume_balance",
          CheckStatus::Fail,
          "positive block volume requirement",
          {Diagnostic(
              "NONMANIFOLD_BOUNDARY",
              Severity::Error,
              "verification.system_checks",
              "Candidate block has non-positive or non-finite signed volume")});
    }
    block_volume += vol;
  }

  const double tolerance =
      backend.tolerances().volume_comparison_abs_m3 +
      backend.tolerances().volume_comparison_rel * source_volume;
  if (std::abs(block_volume - source_volume) <= tolerance) {
    return make_sys_result(
        "system.volume_balance",
        CheckStatus::Pass,
        "block total versus P0 exterior source solid volume");
  }
  if (block_volume > source_volume + tolerance) {
    return make_sys_result(
        "system.volume_balance",
        CheckStatus::Fail,
        "block total versus P0 exterior source solid volume",
        {Diagnostic(
            "OVERLAPPING_BLOCKS",
            Severity::Error,
            "verification.system_checks",
            "Block volume sum exceeds the source solid volume")});
  }
  return make_sys_result(
      "system.volume_balance",
      CheckStatus::Fail,
      "block total versus P0 exterior source solid volume",
      {Diagnostic(
          "UNCOVERED_REGION",
          Severity::Error,
          "verification.system_checks",
          "Block volume sum is smaller than the source solid volume")});
}

ROCKBLOCKS_INLINE CheckResult check_coverage(
    const CandidateBlockSystem& system,
    const WorkingModel& working,
    const GeometryBackend& backend,
    const CandidateBlockSystem* pre_excavation_system = nullptr,
    const SourceSolid* excavation_solid = nullptr) {
  using namespace verification_system_detail;
  if (system.model_revision != working.model_revision) {
    return make_sys_result(
        "system.coverage",
        CheckStatus::Fail,
        "revision consistency",
        {Diagnostic(
            "REVISION_MISMATCH",
            Severity::Error,
            "verification.system_checks",
            "Candidate and working revisions differ")});
  }

  if (pre_excavation_system != nullptr && excavation_solid != nullptr) {
    const double pos_tol = backend.tolerances().position_residual_m;
    const double angle_tol = backend.tolerances().angle_rad;
    const auto boundary_planes =
        extract_exterior_boundary_planes(working, pos_tol, angle_tol);
    if (!boundary_planes.has_value()) {
      return make_sys_result(
          "system.coverage",
          CheckStatus::Indeterminate,
          "exterior domain half-space construction",
          {Diagnostic(
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              "verification.system_checks",
              "Working model does not provide enough exterior boundary planes")});
    }
    const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);
    std::map<ShellId, const Shell*> shells;
    for (const Shell& shell : system.shells) {
      shells.emplace(shell.shell_id, &shell);
    }
    for (const BlockCandidate& block : system.blocks) {
      const auto verts = block_shell_vertices(block, shells, lookup);
      if (!verts.has_value()) {
        return make_sys_result(
            "system.coverage",
            CheckStatus::Fail,
            "candidate block vertex lookup",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.system_checks",
                "Block shell vertices could not be resolved")});
      }
      for (const Vec3& v : *verts) {
        for (const auto& [b_norm, b_orig] : *boundary_planes) {
          if (b_norm.dot(v - b_orig) > 10.0 * pos_tol) {
            return make_sys_result(
                "system.coverage",
                CheckStatus::Fail,
                "excavated candidate exterior boundary",
                {Diagnostic(
                    "OVERLAPPING_BLOCKS",
                    Severity::Error,
                    "verification.system_checks",
                    "Candidate block vertex protrudes outside the original source solid")});
          }
        }
        if (point_strictly_inside_source_solid(v, *excavation_solid, pos_tol)) {
          return make_sys_result(
              "system.coverage",
              CheckStatus::Fail,
              "excavated candidate exclusion",
              {Diagnostic(
                  "UNCOVERED_REGION",
                  Severity::Error,
                  "verification.system_checks",
                  "Candidate block contains a vertex strictly inside excavation_solid")});
        }
      }
    }
    return make_sys_result(
        "system.coverage",
        CheckStatus::Pass,
        "excavation-aware candidate boundary and exclusion validation");
  }

  if (system.blocks.empty()) {
    return make_sys_result(
        "system.coverage",
        CheckStatus::Fail,
        "candidate block presence",
        {Diagnostic(
            "UNCOVERED_REGION",
            Severity::Error,
            "verification.system_checks",
            "No candidate blocks exist to cover exterior domain")});
  }

  const double pos_tol = backend.tolerances().position_residual_m;
  const double angle_tol = backend.tolerances().angle_rad;
  const double area_tol = backend.tolerances().degenerate_area_m2;
  const double point_tol = std::max(pos_tol, 1.0e-12);

  const auto boundary_planes =
      extract_exterior_boundary_planes(working, pos_tol, angle_tol);
  if (!boundary_planes.has_value()) {
    return make_sys_result(
        "system.coverage",
        CheckStatus::Indeterminate,
        "exterior domain half-space construction",
        {Diagnostic(
            "UNSUPPORTED_GEOMETRY",
            Severity::Warning,
            "verification.system_checks",
            "Working model does not provide enough exterior boundary planes")});
  }

  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  struct BlockCache {
    BlockId block_id;
    AABB3 bounds;
    std::vector<Triangle3> outer_tris;
    std::vector<std::vector<Triangle3>> cavity_tris;
  };
  std::vector<BlockCache> caches;
  caches.reserve(system.blocks.size());

  std::map<FaceId, int> face_use_counts;
  for (const BlockCandidate& block : system.blocks) {
    const auto pts = block_shell_vertices(block, shells, lookup);
    if (!pts.has_value()) {
      return make_sys_result(
          "system.coverage",
          CheckStatus::Fail,
          "block vertex lookup",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.system_checks",
              "Block shell vertices could not be resolved")});
    }
    for (const Vec3& v_pt : *pts) {
      for (const auto& [b_norm, b_orig] : *boundary_planes) {
        if (b_norm.dot(v_pt - b_orig) > 10.0 * pos_tol) {
          return make_sys_result(
              "system.coverage",
              CheckStatus::Fail,
              "exterior protrusion validation",
              {Diagnostic(
                  "OVERLAPPING_BLOCKS",
                  Severity::Error,
                  "verification.system_checks",
                  "Candidate block protrudes outside the original source solid")});
        }
      }
    }

    const Shell& outer_shell = *shells.at(block.outer_shell_id);
    for (const FaceUse& fu : outer_shell.face_uses) {
      face_use_counts[fu.face_id] += 1;
    }
    const auto outer_tris =
        verification_block_detail::shell_triangles_strict(
            outer_shell, lookup, area_tol);
    if (!outer_tris.has_value()) {
      return make_sys_result(
          "system.coverage",
          CheckStatus::Fail,
          "block shell triangulation",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.system_checks",
              "Block outer shell could not be triangulated")});
    }
    std::vector<std::vector<Triangle3>> cav_tris;
    for (ShellId cav_id : block.cavity_shell_ids) {
      const auto cav_it = shells.find(cav_id);
      if (cav_it == shells.end()) {
        return make_sys_result(
            "system.coverage",
            CheckStatus::Fail,
            "cavity shell lookup",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.system_checks",
                "Block references unknown cavity shell")});
      }
      for (const FaceUse& fu : cav_it->second->face_uses) {
        face_use_counts[fu.face_id] += 1;
      }
      const auto ct = verification_block_detail::shell_triangles_strict(
          *cav_it->second, lookup, area_tol);
      if (!ct.has_value()) {
        return make_sys_result(
            "system.coverage",
            CheckStatus::Fail,
            "cavity shell triangulation",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.system_checks",
                "Cavity shell could not be triangulated")});
      }
      cav_tris.push_back(*ct);
    }
    caches.push_back(
        {block.block_id,
         AABB3::from_points(*pts),
         *outer_tris,
         std::move(cav_tris)});
  }

  // Compute exterior bounding box from exterior surfaces.
  std::vector<Vec3> ext_points;
  for (const CuttingSurface& surface : working.surfaces) {
    if (!surface.boundary_roles.contains(BoundaryRole::OriginalExterior)) {
      continue;
    }
    if (const auto* poly = std::get_if<PolygonRegion>(&surface.region)) {
      for (const Vec2& uv : poly->outer_loop_uv) {
        ext_points.push_back(unproject_from_uv(poly->frame, uv));
      }
    }
  }
  if (ext_points.empty()) {
    return make_sys_result(
        "system.coverage",
        CheckStatus::Indeterminate,
        "exterior domain bounding box",
        {Diagnostic(
            "UNSUPPORTED_GEOMETRY",
            Severity::Warning,
            "verification.system_checks",
            "No exterior polygon points available for coverage sampling")});
  }
  const AABB3 ext_box = AABB3::from_points(ext_points);
  const Vec3 diag = ext_box.diagonal();

  const auto strictly_inside_exterior = [&](const Vec3& pt) -> bool {
    const double margin = std::max(10.0 * pos_tol, 1.0e-9);
    for (const auto& [b_norm, b_orig] : *boundary_planes) {
      if (b_norm.dot(pt - b_orig) >= -margin) {
        return false;
      }
    }
    return true;
  };

  const auto check_sample_point =
      [&](const Vec3& pt) -> std::optional<CheckResult> {
    if (!strictly_inside_exterior(pt)) {
      return std::nullopt;
    }
    int strict_owners = 0;
    bool on_boundary = false;
    for (const BlockCache& bc : caches) {
      if (!bc.bounds.contains(pt, point_tol)) {
        continue;
      }
      const int outer_loc =
          shell_grouping_detail::point_in_triangles(pt, bc.outer_tris, point_tol);
      if (outer_loc == 0) {
        on_boundary = true;
        continue;
      }
      if (outer_loc < 0) {
        continue;
      }
      bool in_cavity = false;
      bool on_cavity = false;
      for (const auto& ct : bc.cavity_tris) {
        const int cl =
            shell_grouping_detail::point_in_triangles(pt, ct, point_tol);
        if (cl == 0) {
          on_cavity = true;
          break;
        }
        if (cl == 1) {
          in_cavity = true;
          break;
        }
      }
      if (on_cavity) {
        on_boundary = true;
        continue;
      }
      if (!in_cavity) {
        ++strict_owners;
      }
    }
    if (strict_owners > 1) {
      return make_sys_result(
          "system.coverage",
          CheckStatus::Fail,
          "deterministic interior sample coverage",
          {Diagnostic(
              "OVERLAPPING_BLOCKS",
              Severity::Error,
              "verification.system_checks",
              "Interior sample point belongs to multiple candidate blocks")});
    }
    if (strict_owners == 0 && !on_boundary) {
      return make_sys_result(
          "system.coverage",
          CheckStatus::Fail,
          "deterministic interior sample coverage",
          {Diagnostic(
              "UNCOVERED_REGION",
              Severity::Error,
              "verification.system_checks",
              "Interior sample point is not covered by any candidate block")});
    }
    return std::nullopt;
  };

  // 1) Boundary-adjacency void probe: for any face used only once, probe
  //    slightly across the outward normal — if it lands strictly inside the
  //    exterior solid, a neighboring block is missing!
  for (const BlockCandidate& block : system.blocks) {
    const Shell& outer_shell = *shells.at(block.outer_shell_id);
    for (const FaceUse& fu : outer_shell.face_uses) {
      if (face_use_counts[fu.face_id] != 1) {
        continue;
      }
      const auto face_it = lookup.faces.find(fu.face_id);
      if (face_it == lookup.faces.end()) {
        continue;
      }
      const auto outer_pts = shell_grouping_detail::loop_coordinates(
          face_it->second->outer_loop, fu.orientation, lookup);
      const auto tris =
          shell_grouping_detail::triangulate_3d(outer_pts, {}, area_tol);
      for (const Triangle3& tri : tris) {
        const Vec3 cross = (tri[1] - tri[0]).cross(tri[2] - tri[0]);
        const double norm = cross.norm();
        if (0.5 * norm <= area_tol) {
          continue;
        }
        const Vec3 normal = cross / norm;
        const Vec3 centroid = (tri[0] + tri[1] + tri[2]) / 3.0;
        const double probe_step =
            std::max(1.0e-5 * diag.minCoeff(), 100.0 * point_tol);
        const Vec3 probe = centroid + probe_step * normal;
        if (auto failure = check_sample_point(probe)) {
          return *failure;
        }
        break;
      }
    }
  }

  // 2) Deterministic stratified interior grid across the exterior AABB.
  //    Use irrational-like fractional offsets so grid points avoid symmetric
  //    plane intersections (e.g. x=0.5, y=0.5).
  constexpr int kGridN = 10;
  for (int ix = 0; ix < kGridN; ++ix) {
    const double fx = (static_cast<double>(ix) + 0.371) / static_cast<double>(kGridN);
    for (int iy = 0; iy < kGridN; ++iy) {
      const double fy = (static_cast<double>(iy) + 0.613) / static_cast<double>(kGridN);
      for (int iz = 0; iz < kGridN; ++iz) {
        const double fz = (static_cast<double>(iz) + 0.487) / static_cast<double>(kGridN);
        const Vec3 pt(
            ext_box.min_xyz[0] + fx * diag[0],
            ext_box.min_xyz[1] + fy * diag[1],
            ext_box.min_xyz[2] + fz * diag[2]);
        if (auto failure = check_sample_point(pt)) {
          return *failure;
        }
      }
    }
  }

  return make_sys_result(
      "system.coverage",
      CheckStatus::Pass,
      "deterministic interior grid and boundary-adjacency coverage validation");
}

}  // namespace rockblocks
