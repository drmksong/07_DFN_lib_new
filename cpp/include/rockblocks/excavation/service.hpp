#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <map>
#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/excavation.hpp>
#include <rockblocks/domain/geometry.hpp>
#include <rockblocks/domain/provenance.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/embedding/service.hpp>
#include <rockblocks/excavation/occt_carving.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/topology/interfaces.hpp>
#include <rockblocks/verification/service.hpp>

namespace rockblocks {

ROCKBLOCKS_INLINE SourceSolid align_excavation_solid_to_working(
    const SourceSolid& solid,
    const std::string& length_unit,
    const std::optional<std::array<double, 3>>& origin_shift_xyz = std::nullopt) {
  double unit_scale = 1.0;
  if (length_unit == "m") {
    unit_scale = 1.0;
  } else if (length_unit == "cm") {
    unit_scale = 1.0e-2;
  } else if (length_unit == "mm") {
    unit_scale = 1.0e-3;
  } else {
    throw std::invalid_argument("Unsupported length unit: " + length_unit);
  }

  std::vector<SourceBoundaryFace> aligned_faces;
  aligned_faces.reserve(solid.boundary_faces.size());
  for (const SourceBoundaryFace& face : solid.boundary_faces) {
    const PolygonRegion& poly = face.region;
    Vec3 origin = poly.frame.origin_xyz * unit_scale;
    if (origin_shift_xyz.has_value()) {
      origin -= Vec3(
          (*origin_shift_xyz)[0],
          (*origin_shift_xyz)[1],
          (*origin_shift_xyz)[2]);
    }
    std::vector<Vec2> outer;
    outer.reserve(poly.outer_loop_uv.size());
    for (const Vec2& uv : poly.outer_loop_uv) {
      outer.push_back(uv * unit_scale);
    }
    std::vector<std::vector<Vec2>> holes;
    holes.reserve(poly.hole_loops_uv.size());
    for (const auto& hole : poly.hole_loops_uv) {
      std::vector<Vec2> scaled_hole;
      scaled_hole.reserve(hole.size());
      for (const Vec2& uv : hole) {
        scaled_hole.push_back(uv * unit_scale);
      }
      holes.push_back(std::move(scaled_hole));
    }
    aligned_faces.emplace_back(
        face.source_id,
        PolygonRegion(
            LocalFrame(origin, poly.frame.basis_xyz),
            std::move(outer),
            std::move(holes),
            poly.geometry_ref));
  }
  return SourceSolid(std::move(aligned_faces));
}

ROCKBLOCKS_INLINE std::vector<Diagnostic> validate_excavation_solid(
    const SourceSolid& solid,
    double position_tolerance,
    double area_tolerance,
    double volume_tolerance) {
  if (solid.boundary_faces.empty()) {
    return {Diagnostic(
        "INPUT_DEGENERATE_FACE",
        Severity::Error,
        "excavation.validation",
        "Excavation solid must contain boundary faces")};
  }

  std::vector<Vec3> all_points;
  std::vector<std::vector<Vec3>> face_loops;
  face_loops.reserve(solid.boundary_faces.size());

  for (const SourceBoundaryFace& face : solid.boundary_faces) {
    const PolygonRegion& poly = face.region;
    if (!poly.hole_loops_uv.empty()) {
      return {Diagnostic(
          "UNSUPPORTED_GEOMETRY",
          Severity::Error,
          "excavation.validation",
          "Excavation solid faces with holes are unsupported")};
    }
    if (!is_finite(poly.frame.origin_xyz) ||
        !poly.frame.basis_xyz.allFinite()) {
      return {Diagnostic(
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "excavation.validation",
          "Excavation solid contains non-finite coordinates")};
    }
    const auto& outer = poly.outer_loop_uv;
    if (outer.size() < 3) {
      return {Diagnostic(
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "excavation.validation",
          "Excavation solid face has fewer than three vertices")};
    }
    std::vector<Vec3> points;
    points.reserve(outer.size());
    for (const Vec2& uv : outer) {
      if (!is_finite(uv)) {
        return {Diagnostic(
            "INPUT_DEGENERATE_FACE",
            Severity::Error,
            "excavation.validation",
            "Excavation solid contains non-finite coordinates")};
      }
      points.push_back(unproject_from_uv(poly.frame, uv));
    }

    const std::size_t n = points.size();
    for (std::size_t i = 0; i < n; ++i) {
      if ((points[i] - points[(i + 1) % n]).norm() <= position_tolerance) {
        return {Diagnostic(
            "INPUT_DEGENERATE_FACE",
            Severity::Error,
            "excavation.validation",
            "Excavation solid face contains a degenerate edge")};
      }
    }
    Vec3 normal = Vec3::Zero();
    for (std::size_t i = 0; i < n; ++i) {
      normal += points[i].cross(points[(i + 1) % n]);
    }
    if (0.5 * normal.norm() <= area_tolerance) {
      return {Diagnostic(
          "INPUT_DEGENERATE_FACE",
          Severity::Error,
          "excavation.validation",
          "Excavation solid face has zero or degenerate area")};
    }

    const auto orient = [](const Vec2& a, const Vec2& b, const Vec2& c) {
      return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
    };
    for (std::size_t i = 0; i < n; ++i) {
      for (std::size_t j = i + 1; j < n; ++j) {
        if (j == i || j == (i + n - 1) % n || j == (i + 1) % n) {
          continue;
        }
        if (i == (j + n - 1) % n) {
          continue;
        }
        const Vec2& a0 = outer[i];
        const Vec2& a1 = outer[(i + 1) % n];
        const Vec2& b0 = outer[j];
        const Vec2& b1 = outer[(j + 1) % n];
        const Vec2 da = a1 - a0;
        const Vec2 db = b1 - b0;
        const double cross = da[0] * db[1] - da[1] * db[0];
        if (std::abs(cross) <= position_tolerance) {
          continue;
        }
        if (std::min(a0[0], a1[0]) <= std::max(b0[0], b1[0]) &&
            std::min(b0[0], b1[0]) <= std::max(a0[0], a1[0]) &&
            std::min(a0[1], a1[1]) <= std::max(b0[1], b1[1]) &&
            std::min(b0[1], b1[1]) <= std::max(a0[1], a1[1])) {
          const double o1 = orient(a0, a1, b0);
          const double o2 = orient(a0, a1, b1);
          const double o3 = orient(b0, b1, a0);
          const double o4 = orient(b0, b1, a1);
          if (((o1 > position_tolerance && o2 < -position_tolerance) ||
               (o1 < -position_tolerance && o2 > position_tolerance)) &&
              ((o3 > position_tolerance && o4 < -position_tolerance) ||
               (o3 < -position_tolerance && o4 > position_tolerance))) {
            return {Diagnostic(
                "INPUT_SELF_INTERSECTION",
                Severity::Error,
                "excavation.validation",
                "Excavation solid face loop has a self-intersection")};
          }
        }
      }
    }
    all_points.insert(all_points.end(), points.begin(), points.end());
    face_loops.push_back(std::move(points));
  }

  std::vector<Vec3> unique_points;
  for (const Vec3& p : all_points) {
    const bool dup = std::any_of(
        unique_points.begin(),
        unique_points.end(),
        [&](const Vec3& e) { return (p - e).norm() <= position_tolerance; });
    if (!dup) {
      unique_points.push_back(p);
    }
  }
  const auto point_index = [&](const Vec3& p) -> int {
    for (std::size_t i = 0; i < unique_points.size(); ++i) {
      if ((p - unique_points[i]).norm() <= position_tolerance) {
        return static_cast<int>(i);
      }
    }
    return -1;
  };

  std::map<std::pair<int, int>, int> edge_counts;
  for (const auto& loop : face_loops) {
    for (std::size_t i = 0; i < loop.size(); ++i) {
      const int s = point_index(loop[i]);
      const int e = point_index(loop[(i + 1) % loop.size()]);
      if (s < 0 || e < 0) {
        return {Diagnostic(
            "INPUT_UNCLOSED_SOLID",
            Severity::Error,
            "excavation.validation",
            "Excavation solid has a topologically unmatched edge")};
      }
      edge_counts[{std::min(s, e), std::max(s, e)}] += 1;
    }
  }
  for (const auto& [edge, count] : edge_counts) {
    static_cast<void>(edge);
    if (count != 2) {
      return {Diagnostic(
          "INPUT_UNCLOSED_SOLID",
          Severity::Error,
          "excavation.validation",
          "Excavation solid boundary faces do not form a closed solid")};
    }
  }

  double signed_volume = 0.0;
  for (const auto& loop : face_loops) {
    const Vec3& origin = loop[0];
    for (std::size_t i = 1; i + 1 < loop.size(); ++i) {
      signed_volume += origin.dot(loop[i].cross(loop[i + 1])) / 6.0;
    }
  }
  if (std::abs(signed_volume) <= volume_tolerance) {
    return {Diagnostic(
        "INPUT_DEGENERATE_FACE",
        Severity::Error,
        "excavation.validation",
        "Excavation solid encloses zero or degenerate volume")};
  }
  if (signed_volume < 0.0) {
    return {Diagnostic(
        "INPUT_INWARD_SOLID",
        Severity::Error,
        "excavation.validation",
        "Excavation solid boundary has inward face orientation")};
  }
  return {};
}

namespace excavation_service_detail {

ROCKBLOCKS_INLINE std::optional<PolygonRegion> candidate_face_region(
    const FacePatch& face,
    const std::map<EdgeId, const DirectedEdge*>& edge_by_id,
    const std::map<VertexId, Vec3>& vertex_by_id) {
  std::vector<Vec3> pts;
  pts.reserve(face.outer_loop.edge_ids.size());
  for (EdgeId eid : face.outer_loop.edge_ids) {
    const auto e_it = edge_by_id.find(eid);
    if (e_it == edge_by_id.end()) {
      return std::nullopt;
    }
    const auto v_it = vertex_by_id.find(e_it->second->start_vertex_id);
    if (v_it == vertex_by_id.end()) {
      return std::nullopt;
    }
    pts.push_back(v_it->second);
  }
  if (pts.size() < 3) {
    return std::nullopt;
  }
  Vec3 normal = Vec3::Zero();
  for (std::size_t i = 0; i < pts.size(); ++i) {
    normal += pts[i].cross(pts[(i + 1) % pts.size()]);
  }
  if (normal.norm() <= 1.0e-15) {
    return std::nullopt;
  }
  normal.normalize();
  const LocalFrame frame = make_orthonormal_frame(pts.front(), normal);
  std::vector<Vec2> outer_uv;
  outer_uv.reserve(pts.size());
  for (const Vec3& p : pts) {
    outer_uv.push_back(project_to_uv(frame, p));
  }
  return PolygonRegion(frame, std::move(outer_uv));
}

ROCKBLOCKS_INLINE WorkingModel promote_working_model(
    const WorkingModel& original_working,
    const CandidateBlockSystem& candidate) {
  std::map<ShellId, const Shell*> shells_by_id;
  for (const Shell& sh : candidate.shells) {
    shells_by_id.emplace(sh.shell_id, &sh);
  }
  std::map<FaceId, std::set<BlockId>> face_use_blocks;
  for (const BlockCandidate& blk : candidate.blocks) {
    std::vector<ShellId> sids{blk.outer_shell_id};
    sids.insert(
        sids.end(), blk.cavity_shell_ids.begin(), blk.cavity_shell_ids.end());
    for (ShellId sid : sids) {
      const auto s_it = shells_by_id.find(sid);
      if (s_it == shells_by_id.end()) {
        continue;
      }
      for (const FaceUse& fu : s_it->second->face_uses) {
        face_use_blocks[fu.face_id].insert(blk.block_id);
      }
    }
  }

  std::map<SourceId, std::vector<const CuttingSurface*>> orig_by_source;
  for (const CuttingSurface& surf : original_working.surfaces) {
    for (const SourceId& sid : surf.source.source_ids) {
      orig_by_source[sid].push_back(&surf);
    }
  }

  std::map<EdgeId, const DirectedEdge*> edge_by_id;
  for (const DirectedEdge& e : candidate.arrangement.network.edges) {
    edge_by_id.emplace(e.edge_id, &e);
  }
  std::map<VertexId, Vec3> vertex_by_id;
  for (const Vertex& v : candidate.arrangement.network.vertices.vertices) {
    vertex_by_id.emplace(v.vertex_id, v.xyz);
  }

  std::vector<CuttingSurface> promoted = original_working.surfaces;
  std::set<SurfaceId> known_ids;
  for (const CuttingSurface& s : promoted) {
    known_ids.insert(s.surface_id);
  }

  for (const FacePatch& face : candidate.arrangement.faces) {
    std::set<BoundaryRole> roles;
    const bool is_exc = std::find(
                            face.source.source_ids.begin(),
                            face.source.source_ids.end(),
                            SourceId("EXCAVATION_FREE_FACE")) !=
                        face.source.source_ids.end();
    if (is_exc) {
      roles.insert(BoundaryRole::ExcavationFreeFace);
    } else {
      for (const SourceId& sid : face.source.source_ids) {
        const auto it = orig_by_source.find(sid);
        if (it != orig_by_source.end()) {
          for (const CuttingSurface* s : it->second) {
            roles.insert(s->boundary_roles.begin(), s->boundary_roles.end());
          }
        }
      }
    }
    if (roles.empty()) {
      if (face_use_blocks[face.face_id].size() >= 2) {
        roles.insert(BoundaryRole::JointInterface);
      } else {
        roles.insert(BoundaryRole::OriginalExterior);
      }
    }

    const auto region = candidate_face_region(face, edge_by_id, vertex_by_id);
    if (!region.has_value()) {
      continue;
    }
    for (SurfaceId sup_id : face.support_surface_ids) {
      if (known_ids.insert(sup_id).second) {
        promoted.emplace_back(sup_id, *region, face.source, roles);
      }
    }
  }

  return WorkingModel(
      candidate.model_revision,
      std::move(promoted),
      original_working.source_model_ref,
      original_working.change_records,
      original_working.origin_shift_xyz);
}

}  // namespace excavation_service_detail

class ExcavationService {
 public:
  ExcavationService() = default;

  explicit ExcavationService(GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE const GeometryBackend& backend() const {
    return backend_;
  }

  ROCKBLOCKS_INLINE OperationResult<ExcavationCandidateResult> carve(
      const ValidatedBlockSystem& validated,
      const WorkingModel& working,
      const ExcavationRequest& request) const {
    if (!backend_.capabilities().excavation) {
      return OperationResult<ExcavationCandidateResult>::fail(
          OperationStatus::Unsupported,
          {Diagnostic(
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              "excavation.service",
              "Excavation capability is disabled")});
    }
    SourceSolid aligned_solid({});
    try {
      aligned_solid = align_excavation_solid_to_working(
          request.excavation_solid,
          request.length_unit,
          request.origin_shift_xyz);
    } catch (const std::exception& exc) {
      return OperationResult<ExcavationCandidateResult>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "INPUT_INVALID_SOLID",
              Severity::Error,
              "excavation.service",
              exc.what())});
    }
    const auto val_diags = validate_excavation_solid(
        aligned_solid,
        backend_.tolerances().position_residual_m,
        backend_.tolerances().degenerate_area_m2,
        backend_.tolerances().degenerate_volume_m3);
    if (!val_diags.empty()) {
      return OperationResult<ExcavationCandidateResult>::fail(
          OperationStatus::Failed, val_diags);
    }

    const ExcavationRequest aligned_request(
        request.stage_id, std::move(aligned_solid), "m", std::nullopt);
    return carve_with_occt(validated, working, aligned_request, backend_);
  }

  ROCKBLOCKS_INLINE OperationResult<ExcavationValidationResult>
  excavate_and_verify(
      const SourceModel& source,
      const WorkingModel& working,
      const ValidatedBlockSystem& validated,
      const ExcavationRequest& request,
      const VerificationProfile& profile = create_full_verification_profile(),
      bool embed_fractures_after = false) const {
    const auto carved = carve(validated, working, request);
    if (!carved.succeeded() || !carved.value.has_value()) {
      return OperationResult<ExcavationValidationResult>::fail(
          carved.status, carved.diagnostics);
    }

    const WorkingModel promoted_working =
        excavation_service_detail::promote_working_model(
            working, carved.value->candidate_system);

    const auto interfaces =
        InterfaceBuilder(backend_).build(
            carved.value->candidate_system, promoted_working);
    if (!interfaces.succeeded() || !interfaces.value.has_value()) {
      return OperationResult<ExcavationValidationResult>::fail(
          interfaces.status, interfaces.diagnostics);
    }

    SourceSolid aligned_solid({});
    try {
      aligned_solid = align_excavation_solid_to_working(
          request.excavation_solid,
          request.length_unit,
          request.origin_shift_xyz);
    } catch (const std::exception& exc) {
      return OperationResult<ExcavationValidationResult>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "INPUT_INVALID_SOLID",
              Severity::Error,
              "excavation.service",
              exc.what())});
    }

    const VerificationService verifier(backend_);
    const auto report = verifier.verify(
        source,
        promoted_working,
        carved.value->candidate_system,
        *interfaces.value,
        profile,
        &validated.candidate_system,
        &aligned_solid);
    if (!report.succeeded() || !report.value.has_value()) {
      return OperationResult<ExcavationValidationResult>::fail(
          report.status, report.diagnostics);
    }

    const auto approved = verifier.approve(
        carved.value->candidate_system,
        *interfaces.value,
        *report.value,
        profile);
    if (!approved.succeeded() || !approved.value.has_value()) {
      return OperationResult<ExcavationValidationResult>::fail(
          approved.status, approved.diagnostics);
    }

    std::optional<FractureEmbeddingResult> embedding;
    if (embed_fractures_after) {
      const auto emb =
          FractureEmbeddingService(backend_).embed(
              source, promoted_working, *approved.value);
      if (!emb.succeeded() || !emb.value.has_value()) {
        return OperationResult<ExcavationValidationResult>::fail(
            emb.status, emb.diagnostics);
      }
      embedding = std::move(*emb.value);
    }

    return OperationResult<ExcavationValidationResult>::ok(
        ExcavationValidationResult(
            *carved.value,
            std::move(*approved.value),
            std::move(promoted_working),
            std::move(embedding)));
  }

 private:
  GeometryBackend backend_;
};

}  // namespace rockblocks
