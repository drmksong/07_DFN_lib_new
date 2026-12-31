#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <map>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/intersections.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/geometry/shapes.hpp>
#include <rockblocks/normalization/coplanar.hpp>
#include <rockblocks/normalization/policy.hpp>

namespace rockblocks {

struct VertexMergeProposal {
  std::string proposal_id;
  std::vector<std::size_t> event_indices;
  Vec3 proposed_xyz;
  std::vector<SurfaceId> incident_surface_ids;
  double maximum_displacement_m;
  double constraint_residual_m;
  std::string policy_id;

  VertexMergeProposal(
      std::string id,
      std::vector<std::size_t> indices,
      Vec3 proposed,
      std::vector<SurfaceId> surfaces,
      double maximum_displacement,
      double residual,
      std::string policy)
      : proposal_id(std::move(id)),
        event_indices(std::move(indices)),
        proposed_xyz(std::move(proposed)),
        incident_surface_ids(std::move(surfaces)),
        maximum_displacement_m(maximum_displacement),
        constraint_residual_m(residual),
        policy_id(std::move(policy)) {
    if (!is_finite(proposed_xyz)) {
      throw std::invalid_argument("proposed_xyz must be finite");
    }
  }
};

namespace normalization_detail {

ROCKBLOCKS_INLINE double unit_scale(const std::string& unit) {
  if (unit == "m") {
    return 1.0;
  }
  if (unit == "mm") {
    return 1.0e-3;
  }
  if (unit == "cm") {
    return 1.0e-2;
  }
  throw std::invalid_argument("Unsupported length unit: " + unit);
}

ROCKBLOCKS_INLINE OperationResult<PolygonRegion> prepare_polygon_region(
    const PolygonRegion& region,
    double scale,
    const SourceId& source_id,
    const ToleranceConfig& tolerances,
    const Capabilities& capabilities,
    std::optional<Vec3> origin_shift) {
  if (!region.hole_loops_uv.empty() &&
      !capabilities.faces_with_holes) {
    return OperationResult<PolygonRegion>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "normalization.prepare",
            "Faces with holes are unsupported in P0",
            Severity::Warning,
            {},
            {source_id})});
  }
  Vec3 origin = scale * region.frame.origin_xyz;
  if (origin_shift.has_value()) {
    origin -= *origin_shift;
  }
  const Mat3& basis = region.frame.basis_xyz;
  LocalFrame frame(origin, basis);

  std::vector<Vec2> outer;
  outer.reserve(region.outer_loop_uv.size());
  for (const Vec2& point : region.outer_loop_uv) {
    outer.push_back(scale * point);
  }
  const std::string invalid_polygon =
      "Polygon has fewer than three vertices or non-finite coordinates";
  if (outer.size() < 3) {
    return OperationResult<PolygonRegion>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "INPUT_DEGENERATE_FACE",
            "normalization.prepare",
            invalid_polygon,
            Severity::Error,
            {},
            {source_id})});
  }
  for (std::size_t index = 0; index < outer.size(); ++index) {
    const double length =
        (outer[(index + 1) % outer.size()] - outer[index]).norm();
    if (length <= tolerances.position_residual_m) {
      return OperationResult<PolygonRegion>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INPUT_DEGENERATE_FACE",
              "normalization.prepare",
              "Polygon contains a zero-length or degenerate edge",
              Severity::Error,
              {},
              {source_id})});
    }
  }
  const double signed_area = polygon_signed_area_2d(outer);
  if (std::abs(signed_area) <= tolerances.degenerate_area_m2) {
    return OperationResult<PolygonRegion>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "INPUT_DEGENERATE_FACE",
            "normalization.prepare",
            "Polygon has zero or degenerate area",
            Severity::Error,
            {},
            {source_id})});
  }
  if (signed_area < 0.0) {
    std::reverse(outer.begin(), outer.end());
  }
  for (std::size_t first = 0; first < outer.size(); ++first) {
    const Vec2& first_start = outer[first];
    const Vec2& first_end = outer[(first + 1) % outer.size()];
    for (std::size_t second = first + 2; second < outer.size(); ++second) {
      if (first == 0 && second + 1 == outer.size()) {
        continue;
      }
      const Vec2& second_start = outer[second];
      const Vec2& second_end = outer[(second + 1) % outer.size()];
      if (predicates::segment_intersect_exact(
              first_start,
              first_end,
              second_start,
              second_end)) {
        return OperationResult<PolygonRegion>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INPUT_SELF_INTERSECTING_FACE",
                "normalization.prepare",
                "Polygon outer loop is self-intersecting",
                Severity::Error,
                {},
                {source_id})});
      }
    }
  }
  if (!capabilities.concave_polygons) {
    for (std::size_t index = 0; index < outer.size(); ++index) {
      const Vec2 previous = outer[(index + outer.size() - 1) % outer.size()];
      const Vec2 current = outer[index];
      const Vec2 following = outer[(index + 1) % outer.size()];
      const Vec2 first_edge = current - previous;
      const Vec2 second_edge = following - current;
      const double denominator =
          first_edge.norm() * second_edge.norm();
      const double turn =
          geometry_detail::cross_2d(first_edge, second_edge) /
          denominator;
      if (turn < -tolerances.angle_rad) {
        return OperationResult<PolygonRegion>::fail(
            OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                "UNSUPPORTED_GEOMETRY",
                "normalization.prepare",
                "Concave polygons are unsupported in P0",
                Severity::Warning,
                {},
                {source_id})});
      }
    }
  }

  std::vector<std::vector<Vec2>> holes;
  for (const std::vector<Vec2>& raw_hole : region.hole_loops_uv) {
    std::vector<Vec2> hole;
    hole.reserve(raw_hole.size());
    for (const Vec2& point : raw_hole) {
      hole.push_back(scale * point);
    }
    if (hole.size() < 3) {
      return OperationResult<PolygonRegion>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INPUT_DEGENERATE_FACE",
              "normalization.prepare",
              "Hole loop has fewer than three vertices or non-finite coordinates",
              Severity::Error,
              {},
              {source_id})});
    }
    for (std::size_t index = 0; index < hole.size(); ++index) {
      if ((hole[(index + 1) % hole.size()] - hole[index]).norm() <=
          tolerances.position_residual_m) {
        return OperationResult<PolygonRegion>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INPUT_DEGENERATE_FACE",
                "normalization.prepare",
                "Hole loop contains a zero-length or degenerate edge",
                Severity::Error,
                {},
                {source_id})});
      }
    }
    const double hole_area = polygon_signed_area_2d(hole);
    if (std::abs(hole_area) <= tolerances.degenerate_area_m2) {
      return OperationResult<PolygonRegion>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INPUT_DEGENERATE_FACE",
              "normalization.prepare",
              "Hole loop has zero or degenerate area",
              Severity::Error,
              {},
              {source_id})});
    }
    if (hole_area > 0.0) {
      std::reverse(hole.begin(), hole.end());
    }
    holes.push_back(std::move(hole));
  }
  return OperationResult<PolygonRegion>::ok(
      PolygonRegion(
          frame,
          std::move(outer),
          std::move(holes),
          region.geometry_ref));
}

ROCKBLOCKS_INLINE std::optional<Vec3> compute_origin_shift(
    const SourceModel& source,
    double scale,
    bool allow_coordinate_changes,
    bool allow_origin_shift) {
  if (!allow_origin_shift) {
    return std::nullopt;
  }
  if (!allow_coordinate_changes) {
    throw std::invalid_argument(
        "allow_origin_shift requires allow_coordinate_changes");
  }
  std::vector<Vec3> points;
  for (const SourceBoundaryFace& face :
       source.solid.boundary_faces) {
    const PolygonRegion& polygon = face.region;
    for (const Vec2& point_uv : polygon.outer_loop_uv) {
      points.push_back(scale * unproject_from_uv(
                                    polygon.frame,
                                    point_uv));
    }
  }
  if (points.empty()) {
    return std::nullopt;
  }
  const AABB3 bounds = AABB3::from_points(points);
  const double maximum_coordinate =
      std::max(bounds.min_xyz.cwiseAbs().maxCoeff(),
               bounds.max_xyz.cwiseAbs().maxCoeff());
  if (maximum_coordinate <= 1.0e4) {
    return std::nullopt;
  }
  return 0.5 * (bounds.min_xyz + bounds.max_xyz);
}

}  // namespace normalization_detail

class NormalizationService {
 public:
  NormalizationService() = default;

  explicit NormalizationService(GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE OperationResult<WorkingModel> prepare_working_model(
      const SourceModel& source,
      const NormalizationPolicy& policy) const;

  ROCKBLOCKS_INLINE OperationResult<WorkingModel> prepare(
      const SourceModel& source,
      const NormalizationPolicy& policy) const {
    return prepare_working_model(source, policy);
  }

  ROCKBLOCKS_INLINE OperationResult<std::vector<VertexMergeProposal>>
  propose_vertex_merge(
      const std::vector<IntersectionEvent>& events,
      const WorkingModel&,
      const NormalizationPolicy& policy) const;

  ROCKBLOCKS_INLINE OperationResult<WorkingModel> apply_vertex_merge(
      const VertexMergeProposal&,
      const WorkingModel&,
      const NormalizationPolicy&) const {
    return OperationResult<WorkingModel>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "normalization.apply_vertex_merge",
            "P0 vertex merge is disabled")});
  }

 private:
  GeometryBackend backend_;
};

ROCKBLOCKS_INLINE OperationResult<WorkingModel>
NormalizationService::prepare_working_model(
    const SourceModel& source,
    const NormalizationPolicy& policy) const {
  if (policy.allow_coordinate_changes &&
      !policy.allow_origin_shift &&
      !policy.allow_coplanar_consolidation &&
      !backend_.capabilities().coplanar_overlaps &&
      !backend_.capabilities().multi_surface_vertices &&
      !backend_.capabilities().multi_surface_edges) {
    return OperationResult<WorkingModel>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "normalization.prepare",
            "Coordinate changes are outside P0")});
  }
  if (policy.allow_vertex_snapping &&
      !policy.allow_origin_shift &&
      !backend_.capabilities().coplanar_overlaps &&
      !backend_.capabilities().multi_surface_vertices &&
      !backend_.capabilities().multi_surface_edges) {
    return OperationResult<WorkingModel>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "normalization.prepare",
            "Vertex snapping is outside P0")});
  }
  if (policy.allow_coplanar_consolidation &&
      !backend_.capabilities().coplanar_overlaps) {
    return OperationResult<WorkingModel>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "normalization.prepare",
            "Coplanar consolidation is not requested")});
  }
  if (policy.allow_origin_shift &&
      !policy.allow_coordinate_changes) {
    return OperationResult<WorkingModel>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "INVALID_CONFIGURATION",
            "normalization.prepare",
            "allow_origin_shift requires allow_coordinate_changes",
            Severity::Error)});
  }

  double scale = 1.0;
  try {
    scale = normalization_detail::unit_scale(source.length_unit);
  } catch (const std::invalid_argument&) {
    return OperationResult<WorkingModel>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "INVALID_CONFIGURATION",
            "normalization.prepare",
            "Unsupported length unit: " + source.length_unit,
            Severity::Error)});
  }
  std::optional<Vec3> origin_shift;
  try {
    origin_shift = normalization_detail::compute_origin_shift(
        source,
        scale,
        policy.allow_coordinate_changes,
        policy.allow_origin_shift);
  } catch (const std::invalid_argument&) {
    return OperationResult<WorkingModel>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "INVALID_CONFIGURATION",
            "normalization.prepare",
            "allow_origin_shift requires allow_coordinate_changes",
            Severity::Error)});
  }

  std::vector<CuttingSurface> surfaces;
  surfaces.reserve(
      source.joints.size() + source.solid.boundary_faces.size());
  for (std::size_t index = 0; index < source.joints.size(); ++index) {
    const SourceJoint& joint = source.joints[index];
    if (std::holds_alternative<EllipseRegion>(joint.region)) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_GEOMETRY",
              "normalization.prepare",
              "Analytic ellipse joints are unsupported in P0",
              Severity::Warning,
              {},
              {joint.source_id})});
    }
    const auto prepared = normalization_detail::prepare_polygon_region(
        std::get<PolygonRegion>(joint.region),
        scale,
        joint.source_id,
        backend_.tolerances(),
        backend_.capabilities(),
        origin_shift);
    if (!prepared.succeeded()) {
      return OperationResult<WorkingModel>::fail(
          prepared.status,
          prepared.diagnostics);
    }
    surfaces.emplace_back(
        static_cast<SurfaceId>(index),
        *prepared.value,
        SourceReference({joint.source_id}),
        std::set<BoundaryRole>{});
  }
  const std::size_t boundary_offset = source.joints.size();
  for (std::size_t index = 0;
       index < source.solid.boundary_faces.size();
       ++index) {
    const SourceBoundaryFace& boundary =
        source.solid.boundary_faces[index];
    const auto prepared = normalization_detail::prepare_polygon_region(
        boundary.region,
        scale,
        boundary.source_id,
        backend_.tolerances(),
        backend_.capabilities(),
        origin_shift);
    if (!prepared.succeeded()) {
      return OperationResult<WorkingModel>::fail(
          prepared.status,
          prepared.diagnostics);
    }
    surfaces.emplace_back(
        static_cast<SurfaceId>(boundary_offset + index),
        *prepared.value,
        SourceReference({boundary.source_id}),
        std::set<BoundaryRole>{BoundaryRole::OriginalExterior});
  }

  std::vector<ChangeRecord> changes;
  const std::vector<SourceId> source_ids = [&source] {
    std::vector<SourceId> ids;
    for (const SourceJoint& joint : source.joints) {
      ids.push_back(joint.source_id);
    }
    for (const SourceBoundaryFace& boundary :
         source.solid.boundary_faces) {
      ids.push_back(boundary.source_id);
    }
    return ids;
  }();
  const auto affected_refs = [&surfaces] {
    std::vector<std::string> refs;
    for (const CuttingSurface& surface : surfaces) {
      refs.push_back("surface:" + std::to_string(surface.surface_id));
    }
    return refs;
  };
  if (scale != 1.0) {
    changes.emplace_back(
        "unit-conversion",
        policy.policy_id,
        "UNIT_CONVERSION",
        source_ids,
        affected_refs(),
        std::nullopt,
        std::nullopt,
        0.0,
        "Converted source unit " + source.length_unit +
            " to m (scale=" + json_number(scale) + ")");
  }
  if (policy.allow_coplanar_consolidation) {
    const auto overlay = overlay_coplanar_surfaces(
        surfaces,
        backend_,
        backend_.tolerances().position_residual_m);
    if (!overlay.succeeded()) {
      return OperationResult<WorkingModel>::fail(
          overlay.status,
          overlay.diagnostics);
    }
    const std::vector<SurfaceId> previous_ids = [&surfaces] {
      std::vector<SurfaceId> ids;
      for (const CuttingSurface& surface : surfaces) {
        ids.push_back(surface.surface_id);
      }
      return ids;
    }();
    surfaces = *overlay.value;
    std::vector<SurfaceId> current_ids;
    for (const CuttingSurface& surface : surfaces) {
      current_ids.push_back(surface.surface_id);
    }
    if (current_ids != previous_ids) {
      changes.emplace_back(
          "coplanar-overlay",
          policy.policy_id,
          "COPLANAR_OVERLAY",
          source_ids,
          affected_refs(),
          std::nullopt,
          std::nullopt,
          0.0,
          "Reconstructed coplanar source patches by 2D overlay and convex decomposition");
    }
  }
  std::optional<std::array<double, 3>> shift_array;
  if (origin_shift.has_value()) {
    changes.emplace_back(
        "origin-shift",
        policy.policy_id,
        "ORIGIN_SHIFT",
        source_ids,
        affected_refs(),
        std::nullopt,
        std::nullopt,
        origin_shift->norm(),
        "Shifted all working coordinates to the exterior boundary AABB center work_origin");
    shift_array =
        std::array<double, 3>{
            (*origin_shift)[0],
            (*origin_shift)[1],
            (*origin_shift)[2]};
  }
  return OperationResult<WorkingModel>::ok(
      WorkingModel(
          "working-v1",
          std::move(surfaces),
          "source",
          std::move(changes),
          shift_array));
}

ROCKBLOCKS_INLINE OperationResult<std::vector<VertexMergeProposal>>
NormalizationService::propose_vertex_merge(
    const std::vector<IntersectionEvent>& events,
    const WorkingModel&,
    const NormalizationPolicy& policy) const {
  if (events.size() < 2) {
    return OperationResult<std::vector<VertexMergeProposal>>::ok({});
  }
  const double epsilon = backend_.tolerances().position_residual_m;
  std::vector<std::vector<std::size_t>> adjacency(events.size());
  bool gray_zone = false;
  for (std::size_t first = 0; first < events.size(); ++first) {
    for (std::size_t second = first + 1; second < events.size();
         ++second) {
      const double distance =
          (events[first].xyz - events[second].xyz).norm();
      if (distance <= epsilon) {
        adjacency[first].push_back(second);
        adjacency[second].push_back(first);
      } else if (distance <= 10.0 * epsilon) {
        gray_zone = true;
      }
    }
  }
  bool needs_repair = false;
  bool chain_conflict = false;
  bool distinct_conflict = false;
  std::vector<bool> visited(events.size(), false);
  for (std::size_t start = 0; start < events.size(); ++start) {
    if (visited[start]) {
      continue;
    }
    std::vector<std::size_t> component;
    std::vector<std::size_t> stack{start};
    visited[start] = true;
    while (!stack.empty()) {
      const std::size_t current = stack.back();
      stack.pop_back();
      component.push_back(current);
      for (std::size_t neighbor : adjacency[current]) {
        if (!visited[neighbor]) {
          visited[neighbor] = true;
          stack.push_back(neighbor);
        }
      }
    }
    if (component.size() < 2) {
      continue;
    }
    double diameter = 0.0;
    for (std::size_t first = 0; first < component.size(); ++first) {
      for (std::size_t second = first + 1;
           second < component.size();
           ++second) {
        diameter = std::max(
            diameter,
            (events[component[first]].xyz -
             events[component[second]].xyz)
                .norm());
      }
    }
    if (diameter > epsilon) {
      needs_repair = true;
      chain_conflict = true;
    }
    std::set<SurfaceId> union_surfaces;
    std::set<std::vector<SurfaceId>> surface_sets;
    std::set<std::vector<SurfaceId>> triples;
    for (std::size_t index : component) {
      std::vector<SurfaceId> sources =
          events[index].incident_surface_ids;
      std::sort(sources.begin(), sources.end());
      sources.erase(
          std::unique(sources.begin(), sources.end()),
          sources.end());
      union_surfaces.insert(sources.begin(), sources.end());
      surface_sets.insert(sources);
      if (sources.size() == 3) {
        triples.insert(sources);
      }
    }
    const bool same_sources = surface_sets.size() == 1;
    bool subset_of_single_triple = false;
    if (triples.size() == 1 && union_surfaces.size() == 3) {
      subset_of_single_triple = true;
      const std::vector<SurfaceId>& triple = *triples.begin();
      for (const std::vector<SurfaceId>& sources : surface_sets) {
        if (sources.size() != 2 && sources.size() != 3) {
          subset_of_single_triple = false;
          break;
        }
        for (SurfaceId id : sources) {
          if (std::find(triple.begin(), triple.end(), id) ==
              triple.end()) {
            subset_of_single_triple = false;
          }
        }
      }
    }
    if (union_surfaces.size() > 3 ||
        (!same_sources && !subset_of_single_triple)) {
      needs_repair = true;
      distinct_conflict = true;
    }
  }
  if (policy.allow_coordinate_changes ||
      policy.allow_vertex_snapping) {
    if (needs_repair || gray_zone) {
      return OperationResult<std::vector<VertexMergeProposal>>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_GEOMETRY",
              "normalization.propose_vertex_merge",
              "Automatic vertex merge proposals are not implemented in P0")});
    }
    return OperationResult<std::vector<VertexMergeProposal>>::ok({});
  }
  if (chain_conflict) {
    return OperationResult<std::vector<VertexMergeProposal>>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "VERTEX_MERGE_CONFLICT",
            "normalization.propose_vertex_merge",
            "Chain proximity detected; transitive vertex merging is forbidden in P0",
            Severity::Error)});
  }
  if (distinct_conflict) {
    return OperationResult<std::vector<VertexMergeProposal>>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "VERTEX_MERGE_CONFLICT",
            "normalization.propose_vertex_merge",
            "Nearby events with distinct sources require coordinate changes forbidden by policy",
            Severity::Error)});
  }
  if (gray_zone) {
    return OperationResult<std::vector<VertexMergeProposal>>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "normalization.propose_vertex_merge",
            "Nearby events lie in the vertex merge uncertainty band")});
  }
  return OperationResult<std::vector<VertexMergeProposal>>::ok({});
}

}  // namespace rockblocks
