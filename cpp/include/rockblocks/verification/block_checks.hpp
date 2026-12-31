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
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/verification.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>
#include <rockblocks/verification/geometry_checks.hpp>
#include <rockblocks/verification/topology_checks.hpp>

namespace rockblocks {

namespace verification_block_detail {

using Triangle3 = shell_grouping_detail::Triangle3;

ROCKBLOCKS_INLINE std::optional<std::vector<Triangle3>> shell_triangles_strict(
    const Shell& shell,
    const shell_grouping_detail::ArrangementLookup& lookup,
    double area_tol) {
  std::vector<Triangle3> triangles;
  for (const FaceUse& face_use : shell.face_uses) {
    const auto face_it = lookup.faces.find(face_use.face_id);
    if (face_it == lookup.faces.end()) {
      return std::nullopt;
    }
    const FacePatch& face = *face_it->second;
    const auto extract_loop = [&](const EdgeLoop& loop) -> std::optional<std::vector<Vec3>> {
      std::vector<EdgeId> edge_ids = loop.edge_ids;
      if (face_use.orientation == -1) {
        std::reverse(edge_ids.begin(), edge_ids.end());
      }
      std::vector<Vec3> pts;
      pts.reserve(edge_ids.size());
      for (EdgeId eid : edge_ids) {
        const auto edge_it = lookup.edges.find(eid);
        if (edge_it == lookup.edges.end()) {
          return std::nullopt;
        }
        const VertexId vid = face_use.orientation == 1
                                 ? edge_it->second->start_vertex_id
                                 : edge_it->second->end_vertex_id;
        const auto v_it = lookup.vertices.find(vid);
        if (v_it == lookup.vertices.end()) {
          return std::nullopt;
        }
        pts.push_back(v_it->second->xyz);
      }
      if (pts.size() < 3) {
        return std::nullopt;
      }
      return pts;
    };

    const auto outer = extract_loop(face.outer_loop);
    if (!outer.has_value()) {
      return std::nullopt;
    }
    std::vector<std::vector<Vec3>> holes;
    holes.reserve(face.inner_loops.size());
    for (const EdgeLoop& inner : face.inner_loops) {
      const auto hole = extract_loop(inner);
      if (!hole.has_value()) {
        return std::nullopt;
      }
      holes.push_back(*hole);
    }
    const auto face_tris =
        shell_grouping_detail::triangulate_3d(*outer, holes, area_tol);
    if (face_tris.empty()) {
      return std::nullopt;
    }
    triangles.insert(triangles.end(), face_tris.begin(), face_tris.end());
  }
  if (triangles.empty()) {
    return std::nullopt;
  }
  return triangles;
}

ROCKBLOCKS_INLINE std::optional<double> independent_signed_volume(
    const Shell& shell,
    const shell_grouping_detail::ArrangementLookup& lookup,
    double area_tol) {
  const auto triangles = shell_triangles_strict(shell, lookup, area_tol);
  if (!triangles.has_value() || triangles->empty()) {
    return std::nullopt;
  }
  const Vec3& ref = triangles->front()[0];
  double volume = 0.0;
  for (const Triangle3& tri : *triangles) {
    volume += (tri[0] - ref).dot((tri[1] - ref).cross(tri[2] - ref)) / 6.0;
  }
  return volume;
}

ROCKBLOCKS_INLINE std::optional<int> point_in_block_status(
    const Vec3& point,
    const BlockCandidate& block,
    const std::map<ShellId, const Shell*>& shells,
    const shell_grouping_detail::ArrangementLookup& lookup,
    double pos_tol,
    double area_tol) {
  const auto outer_it = shells.find(block.outer_shell_id);
  if (outer_it == shells.end()) {
    return std::nullopt;
  }
  const auto outer_tris =
      shell_triangles_strict(*outer_it->second, lookup, area_tol);
  if (!outer_tris.has_value()) {
    return std::nullopt;
  }
  const double tol = std::max(pos_tol, 1.0e-12);
  const int outer_loc =
      shell_grouping_detail::point_in_triangles(point, *outer_tris, tol);
  if (outer_loc <= 0) {
    return outer_loc;
  }
  for (ShellId cav_id : block.cavity_shell_ids) {
    const auto cav_it = shells.find(cav_id);
    if (cav_it == shells.end()) {
      return std::nullopt;
    }
    const auto cav_tris =
        shell_triangles_strict(*cav_it->second, lookup, area_tol);
    if (!cav_tris.has_value()) {
      return std::nullopt;
    }
    const int cav_loc =
        shell_grouping_detail::point_in_triangles(point, *cav_tris, tol);
    if (cav_loc == 0) {
      return 0;
    }
    if (cav_loc == 1) {
      return -1;
    }
  }
  return 1;
}

ROCKBLOCKS_INLINE std::pair<bool, CheckResult> verify_interior_separation(
    const BlockCandidate& block,
    const Shell& outer_shell,
    const std::map<ShellId, const Shell*>& shells,
    const shell_grouping_detail::ArrangementLookup& lookup,
    const GeometryBackend& backend) {
  const double area_tol = backend.tolerances().degenerate_area_m2;
  const double pos_tol = backend.tolerances().position_residual_m;
  const auto triangles = shell_triangles_strict(outer_shell, lookup, area_tol);
  if (!triangles.has_value() || triangles->empty()) {
    return {
        false,
        CheckResult(
            "block.connectedness",
            CheckStatus::Fail,
            "stable interior witness verification",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.block_checks",
                "Block shell triangles could not be built")})};
  }
  Vec3 minimum = triangles->front()[0];
  Vec3 maximum = triangles->front()[0];
  for (const Triangle3& tri : *triangles) {
    for (const Vec3& pt : tri) {
      minimum = minimum.cwiseMin(pt);
      maximum = maximum.cwiseMax(pt);
    }
  }
  const double min_extent = (maximum - minimum).minCoeff();
  if (min_extent <= pos_tol) {
    return {
        false,
        CheckResult(
            "block.connectedness",
            CheckStatus::Indeterminate,
            "stable interior witness verification",
            {Diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                Severity::Warning,
                "verification.block_checks",
                "Block bounding box extent is degenerate")})};
  }

  struct WeightedTri {
    double area;
    Vec3 centroid;
    Vec3 outward;
    double inradius;
  };
  std::vector<WeightedTri> weighted;
  weighted.reserve(triangles->size());
  for (const Triangle3& tri : *triangles) {
    const Vec3 cross = (tri[1] - tri[0]).cross(tri[2] - tri[0]);
    const double norm = cross.norm();
    const double area = 0.5 * norm;
    if (area <= area_tol) {
      continue;
    }
    const double perim = (tri[1] - tri[0]).norm() +
                         (tri[2] - tri[1]).norm() +
                         (tri[0] - tri[2]).norm();
    if (perim <= 0.0) {
      continue;
    }
    weighted.push_back(
        {area,
         (tri[0] + tri[1] + tri[2]) / 3.0,
         cross / norm,
         2.0 * area / perim});
  }
  std::sort(
      weighted.begin(),
      weighted.end(),
      [](const WeightedTri& a, const WeightedTri& b) {
        return a.area > b.area;
      });

  const double tol = std::max(pos_tol, 1.0e-12);
  // Pre-collect cavity triangles once for this block.
  std::vector<std::vector<Triangle3>> cavity_tris;
  cavity_tris.reserve(block.cavity_shell_ids.size());
  for (ShellId cav_id : block.cavity_shell_ids) {
    const auto cav_it = shells.find(cav_id);
    if (cav_it == shells.end()) {
      return {
          false,
          CheckResult(
              "block.connectedness",
              CheckStatus::Fail,
              "stable interior witness verification",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.block_checks",
                  "Block references an unknown cavity shell")})};
    }
    const auto ct = shell_triangles_strict(*cav_it->second, lookup, area_tol);
    if (!ct.has_value()) {
      return {
          false,
          CheckResult(
              "block.connectedness",
              CheckStatus::Fail,
              "stable interior witness verification",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.block_checks",
                  "Cavity shell triangles could not be built")})};
    }
    cavity_tris.push_back(*ct);
  }

  for (const WeightedTri& wt : weighted) {
    const double initial = std::min(0.25 * wt.inradius, 0.25 * min_extent);
    for (int attempt = 0; attempt < 41; ++attempt) {
      const double offset = initial * std::pow(2.0, -static_cast<double>(attempt));
      if (pos_tol > 0.0 && offset < 10.0 * pos_tol) {
        break;
      }
      const Vec3 probe = wt.centroid - offset * wt.outward;
      if (shell_grouping_detail::point_in_triangles(probe, *triangles, tol) != 1) {
        continue;
      }
      bool inside_cavity = false;
      for (const auto& ct : cavity_tris) {
        if (shell_grouping_detail::point_in_triangles(probe, ct, tol) >= 0) {
          inside_cavity = true;
          break;
        }
      }
      if (!inside_cavity) {
        return {true, CheckResult("block.connectedness", CheckStatus::Pass, "")};
      }
    }
  }

  return {
      false,
      CheckResult(
          "block.connectedness",
          CheckStatus::Indeterminate,
          "stable interior witness verification",
          {Diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              Severity::Warning,
              "verification.block_checks",
              "Could not confirm a strict interior point for block")})};
}

}  // namespace verification_block_detail

ROCKBLOCKS_INLINE CheckResult check_block_volumes(
    const CandidateBlockSystem& system,
    const GeometryBackend& backend) {
  const bool allow_multiple = backend.capabilities().multiple_shells;
  const double threshold = backend.tolerances().degenerate_volume_m3;
  const double area_tol = backend.tolerances().degenerate_area_m2;
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);

  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  for (const BlockCandidate& block : system.blocks) {
    if (!block.cavity_shell_ids.empty() && !allow_multiple) {
      return CheckResult(
          "block.volumes",
          CheckStatus::Indeterminate,
          "P0 single-shell block profile",
          {Diagnostic(
              "UNSUPPORTED_MULTIPLE_SHELLS",
              Severity::Warning,
              "verification.block_checks",
              "Cavity shells are outside P0")});
    }
    const auto shell_it = shells.find(block.outer_shell_id);
    if (shell_it == shells.end()) {
      return CheckResult(
          "block.volumes",
          CheckStatus::Fail,
          "block shell reference and volume",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.block_checks",
              "Block references an unknown shell")});
    }
    const auto outer_vol = verification_block_detail::independent_signed_volume(
        *shell_it->second, lookup, area_tol);
    if (!outer_vol.has_value()) {
      return CheckResult(
          "block.volumes",
          CheckStatus::Fail,
          "backend shell volume",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.block_checks",
              "Shell geometry could not be triangulated for volume measurement")});
    }
    double volume = *outer_vol;
    for (ShellId cav_id : block.cavity_shell_ids) {
      const auto cav_it = shells.find(cav_id);
      if (cav_it == shells.end()) {
        return CheckResult(
            "block.volumes",
            CheckStatus::Fail,
            "cavity shell reference",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.block_checks",
                "Block references an unknown cavity shell")});
      }
      const auto cav_vol = verification_block_detail::independent_signed_volume(
          *cav_it->second, lookup, area_tol);
      if (!cav_vol.has_value() || !std::isfinite(*cav_vol) || *cav_vol >= 0.0) {
        return CheckResult(
            "block.volumes",
            CheckStatus::Fail,
            "negative cavity shell signed volume validation",
            {Diagnostic(
                "NONMANIFOLD_BOUNDARY",
                Severity::Error,
                "verification.block_checks",
                "Cavity shell must enclose negative signed volume")});
      }
      volume += *cav_vol;
    }
    if (!std::isfinite(volume) || volume <= 0.0) {
      return CheckResult(
          "block.volumes",
          CheckStatus::Fail,
          "positive finite block volume validation",
          {Diagnostic(
              "NONMANIFOLD_BOUNDARY",
              Severity::Error,
              "verification.block_checks",
              "Block volume is zero, negative, or non-finite")});
    }
    if (volume <= threshold) {
      return CheckResult(
          "block.volumes",
          CheckStatus::Indeterminate,
          "finite positive volume validation",
          {Diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              Severity::Warning,
              "verification.block_checks",
              "Block volume is within degenerate threshold")});
    }
  }

  return CheckResult(
      "block.volumes",
      CheckStatus::Pass,
      "all block outer shells have finite positive volume");
}

ROCKBLOCKS_INLINE CheckResult check_block_connectedness(
    const CandidateBlockSystem& system,
    const GeometryBackend& backend) {
  const bool allow_holes = backend.capabilities().faces_with_holes;
  const bool allow_pinch_edges =
      backend.capabilities().multi_surface_edges ||
      backend.capabilities().concave_polygons ||
      backend.capabilities().multiple_shells;

  for (const CheckResult& prereq : {
           check_shell_closure(system, allow_holes, allow_pinch_edges),
           check_vertex_neighborhoods(system, allow_holes, allow_pinch_edges),
           check_self_intersections(system, backend)}) {
    if (prereq.status != CheckStatus::Pass) {
      return CheckResult(
          "block.connectedness",
          prereq.status,
          "prerequisite (" + prereq.check_id + ")",
          prereq.diagnostics);
    }
  }

  std::map<EdgeId, const DirectedEdge*> edge_by_id;
  for (const DirectedEdge& e : system.arrangement.network.edges) {
    edge_by_id.emplace(e.edge_id, &e);
  }
  std::map<FaceId, std::set<std::pair<VertexId, VertexId>>> face_to_edge_pairs;
  std::map<FaceId, std::set<VertexId>> face_to_vertices;
  for (const FacePatch& face : system.arrangement.faces) {
    std::set<std::pair<VertexId, VertexId>> pairs;
    std::set<VertexId> verts;
    const auto collect = [&](const EdgeLoop& loop) -> bool {
      for (EdgeId eid : loop.edge_ids) {
        const auto it = edge_by_id.find(eid);
        if (it == edge_by_id.end()) {
          return false;
        }
        const VertexId u = it->second->start_vertex_id;
        const VertexId v = it->second->end_vertex_id;
        pairs.insert(u < v ? std::pair{u, v} : std::pair{v, u});
        verts.insert(u);
        verts.insert(v);
      }
      return true;
    };
    if (!collect(face.outer_loop)) {
      return CheckResult(
          "block.connectedness",
          CheckStatus::Fail,
          "face graph edge existence",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.block_checks",
              "Face references unknown EdgeId")});
    }
    for (const EdgeLoop& inner : face.inner_loops) {
      if (!collect(inner)) {
        return CheckResult(
            "block.connectedness",
            CheckStatus::Fail,
            "face graph edge existence",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.block_checks",
                "Face inner loop references unknown EdgeId")});
      }
    }
    face_to_edge_pairs.emplace(face.face_id, std::move(pairs));
    face_to_vertices.emplace(face.face_id, std::move(verts));
  }

  const bool allow_multiple = backend.capabilities().multiple_shells;
  const bool allow_nonmanifold = backend.capabilities().nonmanifold_contacts;
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  for (const BlockCandidate& block : system.blocks) {
    if (!block.cavity_shell_ids.empty() && !allow_multiple) {
      return CheckResult(
          "block.connectedness",
          CheckStatus::Indeterminate,
          "P0 single-shell block profile",
          {Diagnostic(
              "UNSUPPORTED_MULTIPLE_SHELLS",
              Severity::Warning,
              "verification.block_checks",
              "Cavity shells are outside P0")});
    }
    const auto outer_it = shells.find(block.outer_shell_id);
    if (outer_it == shells.end()) {
      return CheckResult(
          "block.connectedness",
          CheckStatus::Fail,
          "edge-sharing face graph connectivity",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.block_checks",
              "Block references an unknown shell")});
    }
    std::vector<const Shell*> block_shells{outer_it->second};
    std::set<VertexId> outer_vertices;
    for (const FaceUse& fu : outer_it->second->face_uses) {
      const auto it = face_to_vertices.find(fu.face_id);
      if (it != face_to_vertices.end()) {
        outer_vertices.insert(it->second.begin(), it->second.end());
      }
    }

    for (ShellId cav_id : block.cavity_shell_ids) {
      const auto cav_it = shells.find(cav_id);
      if (cav_it == shells.end()) {
        return CheckResult(
            "block.connectedness",
            CheckStatus::Fail,
            "cavity shell reference",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.block_checks",
                "Block references an unknown cavity shell")});
      }
      if (!allow_nonmanifold) {
        for (const FaceUse& fu : cav_it->second->face_uses) {
          const auto it = face_to_vertices.find(fu.face_id);
          if (it != face_to_vertices.end()) {
            for (VertexId vid : it->second) {
              if (outer_vertices.contains(vid)) {
                return CheckResult(
                    "block.connectedness",
                    CheckStatus::Indeterminate,
                    "non-manifold outer/cavity contact check",
                    {Diagnostic(
                        "UNSUPPORTED_NONMANIFOLD",
                        Severity::Warning,
                        "verification.block_checks",
                        "Outer and cavity shells touch at a vertex or edge without nonmanifold_contacts")});
              }
            }
          }
        }
      }
      block_shells.push_back(cav_it->second);
    }

    for (const Shell* component_shell : block_shells) {
      std::set<FaceId> unseen;
      for (const FaceUse& fu : component_shell->face_uses) {
        if (!face_to_edge_pairs.contains(fu.face_id)) {
          return CheckResult(
              "block.connectedness",
              CheckStatus::Fail,
              "edge-sharing face graph connectivity",
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "verification.block_checks",
                  "Block shell has empty or invalid face uses")});
        }
        unseen.insert(fu.face_id);
      }
      if (unseen.empty()) {
        return CheckResult(
            "block.connectedness",
            CheckStatus::Fail,
            "edge-sharing face graph connectivity",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.block_checks",
                "Block shell has empty or invalid face uses")});
      }

      std::map<std::pair<VertexId, VertexId>, int> edge_degree;
      std::map<std::pair<VertexId, VertexId>, std::vector<FaceId>> edge_to_faces;
      for (FaceId fid : unseen) {
        for (const auto& pair : face_to_edge_pairs.at(fid)) {
          edge_degree[pair] += 1;
          edge_to_faces[pair].push_back(fid);
        }
      }

      std::vector<FaceId> stack{*unseen.begin()};
      unseen.erase(unseen.begin());
      while (!stack.empty()) {
        const FaceId current = stack.back();
        stack.pop_back();
        for (const auto& pair : face_to_edge_pairs.at(current)) {
          if (edge_degree[pair] != 2) {
            continue;
          }
          for (FaceId other : edge_to_faces[pair]) {
            if (unseen.erase(other) > 0) {
              stack.push_back(other);
            }
          }
        }
      }
      if (!unseen.empty()) {
        return CheckResult(
            "block.connectedness",
            CheckStatus::Fail,
            "manifold edge-sharing volume connectivity",
            {Diagnostic(
                "NONMANIFOLD_BOUNDARY",
                Severity::Error,
                "verification.block_checks",
                "Block volume is disconnected or pinched along a non-manifold edge")});
      }
    }

    const auto [ok, witness_result] =
        verification_block_detail::verify_interior_separation(
            block, *outer_it->second, shells, lookup, backend);
    if (!ok) {
      return witness_result;
    }
  }

  return CheckResult(
      "block.connectedness",
      CheckStatus::Pass,
      "manifold edge-sharing connectivity with verified interior regions");
}

ROCKBLOCKS_INLINE CheckResult check_shell_orientation(
    const CandidateBlockSystem& system,
    const GeometryBackend& backend) {
  const bool allow_holes = backend.capabilities().faces_with_holes;
  const bool allow_pinch_edges =
      backend.capabilities().multi_surface_edges ||
      backend.capabilities().concave_polygons ||
      backend.capabilities().multiple_shells;

  for (const CheckResult& prereq : {
           check_shell_closure(system, allow_holes, allow_pinch_edges),
           check_self_intersections(system, backend)}) {
    if (prereq.status != CheckStatus::Pass) {
      return CheckResult(
          "block.shell_orientation",
          prereq.status,
          "prerequisite (" + prereq.check_id + ")",
          prereq.diagnostics);
    }
  }

  const bool allow_multiple = backend.capabilities().multiple_shells;
  const double area_tol = backend.tolerances().degenerate_area_m2;
  const shell_grouping_detail::ArrangementLookup lookup(system.arrangement);
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : system.shells) {
    shells.emplace(shell.shell_id, &shell);
  }

  for (const BlockCandidate& block : system.blocks) {
    if (!block.cavity_shell_ids.empty() && !allow_multiple) {
      return CheckResult(
          "block.shell_orientation",
          CheckStatus::Indeterminate,
          "P0 single-shell orientation profile",
          {Diagnostic(
              "UNSUPPORTED_MULTIPLE_SHELLS",
              Severity::Warning,
              "verification.block_checks",
              "Cavity shells are outside P0")});
    }
    const auto outer_it = shells.find(block.outer_shell_id);
    if (outer_it == shells.end()) {
      return CheckResult(
          "block.shell_orientation",
          CheckStatus::Fail,
          "shell reference validation",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.block_checks",
              "Block references an unknown outer shell")});
    }
    const auto signed_vol = verification_block_detail::independent_signed_volume(
        *outer_it->second, lookup, area_tol);
    if (!signed_vol.has_value()) {
      return CheckResult(
          "block.shell_orientation",
          CheckStatus::Fail,
          "independent signed volume calculation",
          {Diagnostic(
              "INVALID_EDGE_INCIDENCE",
              Severity::Error,
              "verification.block_checks",
              "Shell geometry could not be triangulated for orientation check")});
    }
    if (*signed_vol <= 0.0) {
      return CheckResult(
          "block.shell_orientation",
          CheckStatus::Fail,
          "outward shell signed volume",
          {Diagnostic(
              "NONMANIFOLD_BOUNDARY",
              Severity::Error,
              "verification.block_checks",
              "Block outer shell is not oriented with outward normals")});
    }
    for (ShellId cav_id : block.cavity_shell_ids) {
      const auto cav_it = shells.find(cav_id);
      if (cav_it == shells.end()) {
        return CheckResult(
            "block.shell_orientation",
            CheckStatus::Fail,
            "cavity shell reference validation",
            {Diagnostic(
                "INVALID_EDGE_INCIDENCE",
                Severity::Error,
                "verification.block_checks",
                "Block references an unknown cavity shell")});
      }
      const auto cav_signed =
          verification_block_detail::independent_signed_volume(
              *cav_it->second, lookup, area_tol);
      if (!cav_signed.has_value() || *cav_signed >= 0.0) {
        return CheckResult(
            "block.shell_orientation",
            CheckStatus::Fail,
            "inward cavity shell signed volume",
            {Diagnostic(
                "NONMANIFOLD_BOUNDARY",
                Severity::Error,
                "verification.block_checks",
                "Cavity shell must be oriented with inward normals")});
      }
    }
  }

  return CheckResult(
      "block.shell_orientation",
      CheckStatus::Pass,
      "closed non-self-intersecting outer shells have consistent outward orientation");
}

}  // namespace rockblocks
