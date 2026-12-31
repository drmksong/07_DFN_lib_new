#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>
#include <rockblocks/core/spatial_index.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/embedding.hpp>
#include <rockblocks/domain/geometry.hpp>
#include <rockblocks/domain/provenance.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/embedding/clipping.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

namespace embedding_service_detail {

ROCKBLOCKS_INLINE double unit_scale_for(const std::string& length_unit) {
  if (length_unit == "m") return 1.0;
  if (length_unit == "cm") return 1.0e-2;
  if (length_unit == "mm") return 1.0e-3;
  throw std::invalid_argument("Unsupported length unit: " + length_unit);
}

ROCKBLOCKS_INLINE PolygonRegion to_working_region(
    const PolygonRegion& region,
    double unit_scale,
    const std::optional<std::array<double, 3>>& origin_shift_xyz) {
  Vec3 origin = region.frame.origin_xyz * unit_scale;
  if (origin_shift_xyz.has_value()) {
    origin -= Vec3(
        (*origin_shift_xyz)[0],
        (*origin_shift_xyz)[1],
        (*origin_shift_xyz)[2]);
  }
  std::vector<Vec2> outer_uv;
  outer_uv.reserve(region.outer_loop_uv.size());
  for (const Vec2& uv : region.outer_loop_uv) {
    outer_uv.push_back(uv * unit_scale);
  }
  std::vector<std::vector<Vec2>> holes_uv;
  holes_uv.reserve(region.hole_loops_uv.size());
  for (const auto& hole : region.hole_loops_uv) {
    std::vector<Vec2> scaled_hole;
    scaled_hole.reserve(hole.size());
    for (const Vec2& uv : hole) {
      scaled_hole.push_back(uv * unit_scale);
    }
    holes_uv.push_back(std::move(scaled_hole));
  }
  return PolygonRegion(
      LocalFrame(origin, region.frame.basis_xyz),
      std::move(outer_uv),
      std::move(holes_uv),
      region.geometry_ref);
}

ROCKBLOCKS_INLINE double region_area(const PolygonRegion& region) {
  double area = std::abs(polygon_signed_area_2d(region.outer_loop_uv));
  for (const auto& hole : region.hole_loops_uv) {
    area -= std::abs(polygon_signed_area_2d(hole));
  }
  return area;
}

ROCKBLOCKS_INLINE double clip_area_tolerance(
    double first_area,
    double second_area,
    double position_tolerance,
    double area_tolerance) {
  const double scale =
      std::sqrt(std::max({first_area, second_area, area_tolerance}));
  return std::max(area_tolerance, 10.0 * position_tolerance * scale);
}

using PointTuple = std::array<double, 3>;
using LoopSig = std::vector<PointTuple>;
using PatchSig = std::pair<LoopSig, std::vector<LoopSig>>;

ROCKBLOCKS_INLINE LoopSig canonical_loop_xyz(
    const PolygonRegion& region,
    const std::vector<Vec2>& loop_uv) {
  std::vector<PointTuple> seq;
  seq.reserve(loop_uv.size());
  for (const Vec2& uv : loop_uv) {
    const Vec3 p = unproject_from_uv(region.frame, uv);
    seq.push_back({p[0], p[1], p[2]});
  }
  if (seq.size() > 1 && seq.front() == seq.back()) {
    seq.pop_back();
  }
  if (seq.empty()) {
    return seq;
  }
  std::vector<PointTuple> rev(seq.rbegin(), seq.rend());
  LoopSig best = seq;
  const std::size_t n = seq.size();
  for (std::size_t offset = 0; offset < n; ++offset) {
    LoopSig rot;
    rot.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
      rot.push_back(seq[(i + offset) % n]);
    }
    if (rot < best) {
      best = std::move(rot);
    }
    LoopSig rev_rot;
    rev_rot.reserve(n);
    for (std::size_t i = 0; i < n; ++i) {
      rev_rot.push_back(rev[(i + offset) % n]);
    }
    if (rev_rot < best) {
      best = std::move(rev_rot);
    }
  }
  return best;
}

ROCKBLOCKS_INLINE PatchSig patch_geometry_signature(
    const PolygonRegion& region) {
  std::vector<LoopSig> holes;
  holes.reserve(region.hole_loops_uv.size());
  for (const auto& hole : region.hole_loops_uv) {
    holes.push_back(canonical_loop_xyz(region, hole));
  }
  std::sort(holes.begin(), holes.end());
  return {canonical_loop_xyz(region, region.outer_loop_uv), std::move(holes)};
}

ROCKBLOCKS_INLINE std::pair<double, std::optional<std::string>>
unique_patch_area(
    const std::vector<const EmbeddedFracturePatch*>& patches,
    double area_tolerance,
    double position_tolerance) {
  std::map<std::pair<SourceId, FaceId>,
           std::map<BlockId, std::vector<const EmbeddedFracturePatch*>>>
      shared_groups;
  std::vector<const EmbeddedFracturePatch*> selected;

  for (const EmbeddedFracturePatch* patch : patches) {
    if (patch->role != FracturePatchRole::SharedInterface) {
      selected.push_back(patch);
      continue;
    }
    if (!patch->interface_face_id.has_value()) {
      return {
          0.0,
          std::string(
              "A SHARED_INTERFACE patch is missing its interface_face_id")};
    }
    shared_groups[{patch->source_joint_id, *patch->interface_face_id}]
                 [patch->block_id]
                     .push_back(patch);
  }

  for (const auto& [key, block_groups] : shared_groups) {
    static_cast<void>(key);
    if (block_groups.size() != 2) {
      return {
          0.0,
          std::string(
              "A SHARED_INTERFACE patch is not present on exactly two blocks")};
    }
    std::array<double, 2> side_areas{0.0, 0.0};
    std::size_t side_idx = 0;
    for (const auto& [bid, block_patches] : block_groups) {
      static_cast<void>(bid);
      for (const EmbeddedFracturePatch* p : block_patches) {
        if (const auto* poly = std::get_if<PolygonRegion>(&p->region)) {
          side_areas[side_idx] += region_area(*poly);
        }
      }
      ++side_idx;
    }
    const double tol = clip_area_tolerance(
        side_areas[0], side_areas[1], position_tolerance, area_tolerance);
    if (std::abs(side_areas[0] - side_areas[1]) > tol) {
      return {
          0.0,
          std::string(
              "Shared-interface patch areas differ between adjacent blocks")};
    }
    const auto& min_block_patches = block_groups.begin()->second;
    selected.insert(
        selected.end(), min_block_patches.begin(), min_block_patches.end());
  }

  std::set<std::pair<SourceId, PatchSig>> seen;
  double unique_area = 0.0;
  for (const EmbeddedFracturePatch* patch : selected) {
    const auto* poly = std::get_if<PolygonRegion>(&patch->region);
    if (poly == nullptr) {
      return {0.0, std::string("An embedded patch has a non-polygon region")};
    }
    auto sig = std::pair{patch->source_joint_id, patch_geometry_signature(*poly)};
    if (seen.insert(std::move(sig)).second) {
      unique_area += region_area(*poly);
    }
  }
  return {unique_area, std::nullopt};
}

}  // namespace embedding_service_detail

class FractureEmbeddingService {
 public:
  FractureEmbeddingService() = default;

  explicit FractureEmbeddingService(
      GeometryBackend backend,
      BoundingBoxIndex spatial_index = {})
      : backend_(std::move(backend)),
        spatial_index_(std::move(spatial_index)) {}

  ROCKBLOCKS_INLINE const GeometryBackend& backend() const {
    return backend_;
  }

  ROCKBLOCKS_INLINE OperationResult<FractureEmbeddingResult> embed(
      const SourceModel& source,
      const WorkingModel& working,
      const ValidatedBlockSystem& validated) const {
    using namespace embedding_service_detail;

    if (working.model_revision != validated.candidate_system.model_revision) {
      return OperationResult<FractureEmbeddingResult>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "REVISION_MISMATCH",
              Severity::Error,
              "fracture_embedding.service",
              "Working model and validated system revisions differ")});
    }
    if (!backend_.capabilities().fracture_embedding) {
      return OperationResult<FractureEmbeddingResult>::fail(
          OperationStatus::Unsupported,
          {Diagnostic(
              "UNSUPPORTED_GEOMETRY",
              Severity::Warning,
              "fracture_embedding.service",
              "Fracture embedding capability is disabled")});
    }

    const double unit_scale = unit_scale_for(source.length_unit);
    const double position_tolerance = backend_.tolerances().position_residual_m;
    const double area_tolerance = backend_.tolerances().degenerate_area_m2;

    std::map<FaceId, const SharedInterface*> interfaces;
    for (const SharedInterface& iface : validated.interfaces) {
      interfaces.emplace(iface.face_id, &iface);
    }
    std::map<BlockId, const BlockCandidate*> blocks_by_id;
    for (const BlockCandidate& b : validated.candidate_system.blocks) {
      blocks_by_id.emplace(b.block_id, &b);
    }

    std::map<SourceId, PolygonRegion> source_regions_by_source;
    std::vector<EmbeddedFracturePatch> patches;
    std::vector<std::string> contact_refs;

    for (std::size_t joint_idx = 0; joint_idx < source.joints.size();
         ++joint_idx) {
      const SourceJoint& joint = source.joints[joint_idx];
      const auto* poly_region = std::get_if<PolygonRegion>(&joint.region);
      if (poly_region == nullptr) {
        return OperationResult<FractureEmbeddingResult>::fail(
            OperationStatus::Unsupported,
            {Diagnostic(
                "UNSUPPORTED_GEOMETRY",
                Severity::Warning,
                "fracture_embedding.service",
                "EllipseRegion is unsupported for fracture embedding; "
                "convert it to a PolygonRegion first",
                {},
                {joint.source_id})});
      }

      const PolygonRegion region = to_working_region(
          *poly_region, unit_scale, working.origin_shift_xyz);
      source_regions_by_source.emplace(joint.source_id, region);

      const CuttingSurface candidate_surface(
          static_cast<SurfaceId>(joint_idx),
          region,
          SourceReference({joint.source_id}),
          {});
      const std::vector<BlockId> block_ids =
          spatial_index_.candidate_blocks_for_surface(
              candidate_surface,
              validated.candidate_system,
              position_tolerance);

      for (BlockId block_id : block_ids) {
        const auto b_it = blocks_by_id.find(block_id);
        if (b_it == blocks_by_id.end()) {
          return OperationResult<FractureEmbeddingResult>::fail(
              OperationStatus::Failed,
              {Diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  Severity::Error,
                  "fracture_embedding.service",
                  "Spatial index returned an unknown block ID",
                  {},
                  {joint.source_id})});
        }
        const BlockCandidate& block = *b_it->second;

        const auto clipped = clip_surface_to_block(
            region,
            block,
            validated.candidate_system,
            backend_.capabilities().faces_with_holes,
            backend_.capabilities().multiple_shells,
            position_tolerance,
            area_tolerance);
        if (!clipped.succeeded() || !clipped.value.has_value()) {
          return OperationResult<FractureEmbeddingResult>::fail(
              clipped.status, clipped.diagnostics);
        }

        const auto face_meshes = block_face_meshes(
            block,
            validated.candidate_system,
            backend_.capabilities().faces_with_holes);
        if (!face_meshes.succeeded() || !face_meshes.value.has_value()) {
          return OperationResult<FractureEmbeddingResult>::fail(
              face_meshes.status, face_meshes.diagnostics);
        }

        struct BoundaryFaceInfo {
          const BlockFaceMesh* mesh;
          FracturePatchRole role;
          std::optional<FaceId> interface_face_id;
        };
        std::vector<BoundaryFaceInfo> boundary_faces;
        for (const BlockFaceMesh& fm : *face_meshes.value) {
          const auto i_it = interfaces.find(fm.face_id);
          if (i_it == interfaces.end()) {
            continue;
          }
          const SharedInterface& iface = *i_it->second;
          const bool touches_block =
              (iface.side_a.block_id.has_value() &&
               *iface.side_a.block_id == block.block_id) ||
              (iface.side_b.block_id.has_value() &&
               *iface.side_b.block_id == block.block_id);
          if (!touches_block) {
            continue;
          }
          const bool is_orig_ext =
              iface.boundary_roles.contains(BoundaryRole::OriginalExterior);
          const bool is_joint_if =
              iface.boundary_roles.contains(BoundaryRole::JointInterface);
          const bool is_exc_free =
              iface.boundary_roles.contains(BoundaryRole::ExcavationFreeFace);
          const int role_count =
              static_cast<int>(is_orig_ext) +
              static_cast<int>(is_joint_if) +
              static_cast<int>(is_exc_free);
          if (role_count > 1) {
            return OperationResult<FractureEmbeddingResult>::fail(
                OperationStatus::Uncertain,
                {Diagnostic(
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    Severity::Warning,
                    "fracture_embedding.service",
                    "A block face has conflicting exterior and "
                    "joint-interface or excavation-free roles",
                    {},
                    {joint.source_id})});
          }
          if (is_orig_ext || is_exc_free) {
            boundary_faces.push_back(
                {&fm, FracturePatchRole::Exposed, std::nullopt});
          } else if (is_joint_if) {
            boundary_faces.push_back(
                {&fm, FracturePatchRole::SharedInterface, fm.face_id});
          }
        }

        struct ClassifiedPatch {
          PolygonRegion region;
          FracturePatchRole role;
          std::optional<FaceId> interface_face_id;
        };
        std::vector<ClassifiedPatch> patch_regions;

        for (const SurfaceRegion& area_reg : clipped.value->area_regions) {
          const auto& area_poly = std::get<PolygonRegion>(area_reg);
          std::vector<ClassifiedPatch> boundary_patches;
          for (const auto& bf : boundary_faces) {
            const auto fc = clip_surface_to_face_triangles(
                area_poly,
                bf.mesh->triangles_xyz,
                position_tolerance,
                area_tolerance);
            if (!fc.succeeded() || !fc.value.has_value()) {
              return OperationResult<FractureEmbeddingResult>::fail(
                  fc.status, fc.diagnostics);
            }
            for (const SurfaceRegion& pr : fc.value->area_regions) {
              boundary_patches.push_back(
                  {std::get<PolygonRegion>(pr), bf.role, bf.interface_face_id});
            }
          }
          if (boundary_patches.empty()) {
            patch_regions.push_back(
                {area_poly, FracturePatchRole::Internal, std::nullopt});
            continue;
          }
          const double blk_area = region_area(area_poly);
          double bnd_area = 0.0;
          for (const auto& bp : boundary_patches) {
            bnd_area += region_area(bp.region);
          }
          if (std::abs(blk_area - bnd_area) >
              clip_area_tolerance(
                  blk_area, bnd_area, position_tolerance, area_tolerance)) {
            return OperationResult<FractureEmbeddingResult>::fail(
                OperationStatus::Uncertain,
                {Diagnostic(
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    Severity::Warning,
                    "fracture_embedding.service",
                    "A block-clipped fracture region is only partially "
                    "covered by a coplanar interface",
                    {},
                    {joint.source_id})});
          }
          for (auto& bp : boundary_patches) {
            patch_regions.push_back(std::move(bp));
          }
        }

        std::set<FaceId> covered_interface_ids;
        for (const auto& pr : patch_regions) {
          if (pr.role == FracturePatchRole::SharedInterface &&
              pr.interface_face_id.has_value()) {
            covered_interface_ids.insert(*pr.interface_face_id);
          }
        }
        for (const auto& bf : boundary_faces) {
          if (bf.role != FracturePatchRole::SharedInterface ||
              !bf.interface_face_id.has_value() ||
              covered_interface_ids.contains(*bf.interface_face_id)) {
            continue;
          }
          const auto fc = clip_surface_to_face_triangles(
              region,
              bf.mesh->triangles_xyz,
              position_tolerance,
              area_tolerance);
          if (!fc.succeeded() || !fc.value.has_value()) {
            return OperationResult<FractureEmbeddingResult>::fail(
                fc.status, fc.diagnostics);
          }
          for (const SurfaceRegion& pr : fc.value->area_regions) {
            patch_regions.push_back(
                {std::get<PolygonRegion>(pr), bf.role, bf.interface_face_id});
          }
        }

        for (std::size_t patch_idx = 0; patch_idx < patch_regions.size();
             ++patch_idx) {
          auto& item = patch_regions[patch_idx];
          patches.emplace_back(
              joint.source_id + ":" + std::to_string(block.block_id) + ":" +
                  std::to_string(patch_idx),
              block.block_id,
              joint.source_id,
              std::move(item.region),
              item.role,
              item.interface_face_id);
        }

        for (std::size_t i = 0; i < clipped.value->line_contacts_xyz.size();
             ++i) {
          contact_refs.push_back(
              joint.source_id + ":" + std::to_string(block.block_id) +
              ":line:" + std::to_string(i));
        }
        for (std::size_t i = 0; i < clipped.value->point_contacts_xyz.size();
             ++i) {
          contact_refs.push_back(
              joint.source_id + ":" + std::to_string(block.block_id) +
              ":point:" + std::to_string(i));
        }
      }
    }

    // Area balance check matching Python _build_embedding_summary.
    std::map<SourceId, std::vector<const EmbeddedFracturePatch*>> patch_groups;
    for (const EmbeddedFracturePatch& patch : patches) {
      patch_groups[patch.source_joint_id].push_back(&patch);
    }
    std::vector<Diagnostic> balance_diagnostics;
    double total_residual = 0.0;
    for (const SourceJoint& joint : source.joints) {
      const auto& joint_patches = patch_groups[joint.source_id];
      const double source_area =
          region_area(source_regions_by_source.at(joint.source_id));
      double block_area = 0.0;
      for (const EmbeddedFracturePatch* p : joint_patches) {
        if (const auto* poly = std::get_if<PolygonRegion>(&p->region)) {
          block_area += region_area(*poly);
        }
      }
      const auto [unique_area, unique_error] = unique_patch_area(
          joint_patches, area_tolerance, position_tolerance);
      const double exterior_area = std::max(0.0, source_area - unique_area);
      const double residual = source_area - unique_area - exterior_area;
      total_residual += residual;
      const bool ok =
          !unique_error.has_value() &&
          std::isfinite(source_area) &&
          std::isfinite(block_area) &&
          std::isfinite(unique_area) &&
          source_area >= 0.0 &&
          block_area >= 0.0 &&
          unique_area >= 0.0 &&
          std::abs(residual) <= area_tolerance;
      if (!ok) {
        balance_diagnostics.emplace_back(
            "AREA_BALANCE_FAILED",
            Severity::Error,
            "fracture_embedding.area_balance",
            unique_error.value_or(
                "Embedded patch area does not balance against the source joint area"),
            std::vector<std::string>{},
            std::vector<SourceId>{joint.source_id});
      }
    }
    if (!balance_diagnostics.empty() ||
        !std::isfinite(total_residual) ||
        std::abs(total_residual) > area_tolerance) {
      if (balance_diagnostics.empty()) {
        balance_diagnostics.emplace_back(
            "AREA_BALANCE_FAILED",
            Severity::Error,
            "fracture_embedding.area_balance",
            "Total embedded fracture area does not balance");
      }
      return OperationResult<FractureEmbeddingResult>::fail(
          OperationStatus::Failed, std::move(balance_diagnostics));
    }

    return OperationResult<FractureEmbeddingResult>::ok(
        FractureEmbeddingResult(
            working.model_revision,
            std::move(patches),
            std::move(contact_refs)));
  }

 private:
  GeometryBackend backend_;
  BoundingBoxIndex spatial_index_;
};

}  // namespace rockblocks
