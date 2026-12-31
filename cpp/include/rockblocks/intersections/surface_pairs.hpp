#pragma once

#include <algorithm>
#include <map>
#include <set>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/spatial_index.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

class SurfaceIntersectionService {
 public:
  SurfaceIntersectionService() = default;

  explicit SurfaceIntersectionService(
      GeometryBackend backend,
      BoundingBoxIndex spatial_index = {})
      : backend_(std::move(backend)),
        spatial_index_(std::move(spatial_index)) {}

  ROCKBLOCKS_INLINE OperationResult<SurfaceIntersectionSet> compute(
      const WorkingModel& working) const;

  ROCKBLOCKS_INLINE OperationResult<SurfaceIntersectionSet> build(
      const WorkingModel& working) const {
    return compute(working);
  }

 private:
  GeometryBackend backend_;
  BoundingBoxIndex spatial_index_;
};

ROCKBLOCKS_INLINE OperationResult<SurfaceIntersectionSet>
SurfaceIntersectionService::compute(const WorkingModel& working) const {
  std::vector<std::pair<SurfaceId, SurfaceId>> pairs =
      spatial_index_.candidate_surface_pairs(
          working.surfaces,
          10.0 * backend_.tolerances().position_residual_m);
  std::sort(pairs.begin(), pairs.end());
  std::map<SurfaceId, const CuttingSurface*> surfaces;
  for (const CuttingSurface& surface : working.surfaces) {
    if (!surfaces.emplace(surface.surface_id, &surface).second) {
      return OperationResult<SurfaceIntersectionSet>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REVISION_MISMATCH",
              "intersections.surface_pairs",
              "Working model contains a duplicate surface ID",
              Severity::Error)});
    }
  }

  std::vector<IntersectionTrace> traces;
  std::vector<PointContact> contacts;
  std::vector<CoplanarOverlap> overlaps;
  for (const auto& [first_id, second_id] : pairs) {
    const auto first = surfaces.find(first_id);
    const auto second = surfaces.find(second_id);
    if (first == surfaces.end() || second == surfaces.end()) {
      return OperationResult<SurfaceIntersectionSet>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REVISION_MISMATCH",
              "intersections.surface_pairs",
              "Spatial index returned an unknown surface ID",
              Severity::Error)});
    }
    const auto result = backend_.intersect_surface_pair(
        *first->second,
        *second->second,
        working.model_revision);
    if (!result.succeeded()) {
      return OperationResult<SurfaceIntersectionSet>::fail(
          result.status,
          result.diagnostics);
    }
    traces.insert(
        traces.end(),
        result.value->traces.begin(),
        result.value->traces.end());
    contacts.insert(
        contacts.end(),
        result.value->point_contacts.begin(),
        result.value->point_contacts.end());
    overlaps.insert(
        overlaps.end(),
        result.value->coplanar_overlaps.begin(),
        result.value->coplanar_overlaps.end());
  }

  for (const CoplanarOverlap& overlap : overlaps) {
    if (!std::holds_alternative<PolygonRegion>(overlap.region)) {
      continue;
    }
    const PolygonRegion& region =
        std::get<PolygonRegion>(overlap.region);
    for (std::size_t index = 0;
         index < region.outer_loop_uv.size();
         ++index) {
      const Vec3 start = unproject_from_uv(
          region.frame,
          region.outer_loop_uv[index]);
      const Vec3 end = unproject_from_uv(
          region.frame,
          region.outer_loop_uv[(index + 1) %
                               region.outer_loop_uv.size()]);
      bool duplicate = false;
      for (const IntersectionTrace& existing : traces) {
        if ((existing.start_xyz == start && existing.end_xyz == end) ||
            (existing.start_xyz == end && existing.end_xyz == start)) {
          duplicate = true;
          break;
        }
      }
      if (!duplicate) {
        traces.emplace_back(
            -1,
            start,
            end,
            overlap.surface_ids);
      }
    }
  }

  std::vector<IntersectionTrace> assigned;
  assigned.reserve(traces.size());
  for (std::size_t index = 0; index < traces.size(); ++index) {
    assigned.emplace_back(
        static_cast<TraceId>(index),
        traces[index].start_xyz,
        traces[index].end_xyz,
        traces[index].surface_ids,
        traces[index].geometry_ref);
  }
  return OperationResult<SurfaceIntersectionSet>::ok(
      SurfaceIntersectionSet(
          std::move(assigned),
          std::move(contacts),
          std::move(overlaps),
          working.model_revision));
}

}  // namespace rockblocks
