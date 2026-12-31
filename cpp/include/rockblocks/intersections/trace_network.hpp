#pragma once

#include <algorithm>
#include <map>
#include <set>
#include <tuple>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

namespace trace_network_detail {

ROCKBLOCKS_INLINE std::vector<SurfaceId> unique_sorted(
    std::vector<SurfaceId> values) {
  std::sort(values.begin(), values.end());
  values.erase(std::unique(values.begin(), values.end()), values.end());
  return values;
}

}  // namespace trace_network_detail

class TraceNetworkBuilder {
 public:
  TraceNetworkBuilder() = default;

  explicit TraceNetworkBuilder(GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE OperationResult<TraceNetwork> build(
      const WorkingModel& working,
      const SurfaceIntersectionSet& intersections) const;

 private:
  GeometryBackend backend_;
};

ROCKBLOCKS_INLINE OperationResult<TraceNetwork>
TraceNetworkBuilder::build(
    const WorkingModel& working,
    const SurfaceIntersectionSet& intersections) const {
  if (intersections.model_revision != working.model_revision) {
    return OperationResult<TraceNetwork>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "intersections.trace_network",
            "Intersection set revision does not match the working model",
            Severity::Error)});
  }
  std::set<TraceId> trace_ids;
  for (const IntersectionTrace& trace : intersections.traces) {
    if (!trace_ids.insert(trace.trace_id).second) {
      return OperationResult<TraceNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "intersections.trace_network",
              "Duplicate trace_id detected: " +
                  std::to_string(trace.trace_id),
              Severity::Error)});
    }
  }

  std::vector<IntersectionEvent> events;
  for (const PointContact& contact : intersections.point_contacts) {
    events.emplace_back(
        contact.xyz,
        trace_network_detail::unique_sorted(contact.surface_ids),
        std::vector<TraceId>{},
        contact.geometry_ref);
  }
  for (const IntersectionTrace& trace : intersections.traces) {
    const std::vector<SurfaceId> surfaces =
        trace_network_detail::unique_sorted(trace.surface_ids);
    events.emplace_back(
        trace.start_xyz,
        surfaces,
        std::vector<TraceId>{trace.trace_id},
        trace.geometry_ref);
    events.emplace_back(
        trace.end_xyz,
        surfaces,
        std::vector<TraceId>{trace.trace_id},
        trace.geometry_ref);
  }

  std::map<SurfaceId, const CuttingSurface*> surfaces;
  for (const CuttingSurface& surface : working.surfaces) {
    surfaces.emplace(surface.surface_id, &surface);
  }
  std::map<SurfaceId, std::vector<const IntersectionTrace*>>
      traces_by_surface;
  for (const IntersectionTrace& trace : intersections.traces) {
    for (SurfaceId surface_id : trace.surface_ids) {
      traces_by_surface[surface_id].push_back(&trace);
    }
  }
  std::set<std::pair<TraceId, TraceId>> processed;
  for (const auto& [surface_id, traces] : traces_by_surface) {
    const auto support = surfaces.find(surface_id);
    if (support == surfaces.end()) {
      return OperationResult<TraceNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REVISION_MISMATCH",
              "intersections.trace_network",
              "Trace references unknown surface " +
                  std::to_string(surface_id),
              Severity::Error)});
    }
    for (std::size_t first = 0; first < traces.size(); ++first) {
      for (std::size_t second = first + 1; second < traces.size();
           ++second) {
        const std::pair<TraceId, TraceId> pair = std::minmax(
            traces[first]->trace_id,
            traces[second]->trace_id);
        if (!processed.insert(pair).second) {
          continue;
        }
        const auto result = backend_.intersect_traces(
            *traces[first],
            *traces[second],
            *support->second);
        if (!result.succeeded()) {
          return OperationResult<TraceNetwork>::fail(
              result.status,
              result.diagnostics);
        }
        events.insert(
            events.end(),
            result.value->begin(),
            result.value->end());
      }
    }
  }
  return OperationResult<TraceNetwork>::ok(
      TraceNetwork(
          intersections.traces,
          std::move(events),
          working.model_revision));
}

}  // namespace rockblocks
