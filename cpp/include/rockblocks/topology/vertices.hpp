#pragma once

#include <algorithm>
#include <array>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/topology.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/normalization/policy.hpp>
#include <rockblocks/normalization/service.hpp>

namespace rockblocks {

namespace vertex_detail {

struct PointCandidate {
  Vec3 xyz;
  std::vector<SurfaceId> incident_surface_ids;
  std::vector<TraceId> incident_trace_ids;
  std::optional<GeometryRef> geometry_ref;
};

ROCKBLOCKS_INLINE Vec3 representative(
    const std::vector<PointCandidate>& candidates) {
  const Vec3& first = candidates.front().xyz;
  bool equal = true;
  for (std::size_t index = 1; index < candidates.size(); ++index) {
    equal = equal && candidates[index].xyz == first;
  }
  if (equal) {
    return first;
  }
  Vec3 result = Vec3::Zero();
  for (const PointCandidate& candidate : candidates) {
    result += candidate.xyz;
  }
  return result / static_cast<double>(candidates.size());
}

ROCKBLOCKS_INLINE std::optional<GeometryRef> first_geometry_ref(
    const std::vector<PointCandidate>& candidates) {
  for (const PointCandidate& candidate : candidates) {
    if (candidate.geometry_ref.has_value()) {
      return candidate.geometry_ref;
    }
  }
  return std::nullopt;
}

ROCKBLOCKS_INLINE std::vector<TraceId> merged_trace_ids(
    const std::vector<PointCandidate>& candidates) {
  std::vector<TraceId> trace_ids;
  for (const PointCandidate& candidate : candidates) {
    trace_ids.insert(
        trace_ids.end(),
        candidate.incident_trace_ids.begin(),
        candidate.incident_trace_ids.end());
  }
  std::sort(trace_ids.begin(), trace_ids.end());
  trace_ids.erase(
      std::unique(trace_ids.begin(), trace_ids.end()),
      trace_ids.end());
  return trace_ids;
}

ROCKBLOCKS_INLINE std::vector<std::vector<std::size_t>> components(
    const std::vector<PointCandidate>& candidates,
    double epsilon) {
  std::vector<std::vector<std::size_t>> adjacency(candidates.size());
  for (std::size_t first = 0; first < candidates.size(); ++first) {
    for (std::size_t second = first + 1;
         second < candidates.size();
         ++second) {
      if ((candidates[first].xyz - candidates[second].xyz).norm() <=
          epsilon) {
        adjacency[first].push_back(second);
        adjacency[second].push_back(first);
      }
    }
  }
  std::vector<std::vector<std::size_t>> result;
  std::vector<bool> visited(candidates.size(), false);
  for (std::size_t start = 0; start < candidates.size(); ++start) {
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
    std::sort(component.begin(), component.end());
    result.push_back(std::move(component));
  }
  return result;
}

ROCKBLOCKS_INLINE OperationResult<Vec3> resolve_surface_point(
    const GeometryBackend& backend,
    const std::map<SurfaceId, const CuttingSurface*>& surface_by_id,
    const std::vector<SurfaceId>& surface_ids,
    const std::vector<PointCandidate>& candidates) {
  const double epsilon = backend.tolerances().position_residual_m;
  std::vector<Plane> independent;
  for (SurfaceId surface_id : surface_ids) {
    const auto surface = surface_by_id.find(surface_id);
    if (surface == surface_by_id.end()) {
      return OperationResult<Vec3>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REVISION_MISMATCH",
              "topology.vertices",
              "Event references unknown surface ID",
              Severity::Error)});
    }
    const Plane plane = geometry_detail::surface_plane(*surface->second);
    bool duplicate = false;
    for (const Plane& existing : independent) {
      const bool parallel =
          std::abs(plane.unit_normal_xyz.dot(existing.unit_normal_xyz)) >=
          1.0 - 10.0 * epsilon;
      const bool same_plane =
          std::abs(
              (plane.origin_xyz - existing.origin_xyz)
                  .dot(existing.unit_normal_xyz)) <=
          10.0 * epsilon;
      if (parallel && same_plane) {
        duplicate = true;
        break;
      }
    }
    if (!duplicate) {
      independent.push_back(plane);
    }
  }
  if (independent.size() >= 3) {
    std::optional<Vec3> best;
    double best_condition = -std::numeric_limits<double>::infinity();
    std::tuple<int, int, int> best_combo{
        std::numeric_limits<int>::max(),
        std::numeric_limits<int>::max(),
        std::numeric_limits<int>::max()};
    bool uncertain = false;
    for (std::size_t first = 0; first < independent.size(); ++first) {
      for (std::size_t second = first + 1;
           second < independent.size();
           ++second) {
        for (std::size_t third = second + 1;
             third < independent.size();
             ++third) {
          const auto solved = backend.solve_three_planes(
              {independent[first],
               independent[second],
               independent[third]});
          if (!solved.succeeded()) {
            if (solved.status == OperationStatus::Uncertain) {
              uncertain = true;
            }
            continue;
          }
          double maximum_residual = 0.0;
          for (const Plane& plane : independent) {
            maximum_residual = std::max(
                maximum_residual,
                std::abs(
                    plane.unit_normal_xyz.dot(
                        *solved.value - plane.origin_xyz)));
          }
          if (maximum_residual <= epsilon) {
            Mat3 normals;
            normals.row(0) =
                independent[first].unit_normal_xyz.transpose();
            normals.row(1) =
                independent[second].unit_normal_xyz.transpose();
            normals.row(2) =
                independent[third].unit_normal_xyz.transpose();
            const double condition =
                std::abs(normals.determinant()) /
                std::max(
                    normals.row(0).norm() *
                        normals.row(1).norm() *
                        normals.row(2).norm(),
                    1.0e-30);
            const std::tuple<int, int, int> combo{
                static_cast<int>(first),
                static_cast<int>(second),
                static_cast<int>(third)};
            if (!best.has_value() ||
                condition > best_condition ||
                (condition == best_condition &&
                 combo < best_combo)) {
              best = *solved.value;
              best_condition = condition;
              best_combo = combo;
            }
          } else if (maximum_residual <= 10.0 * epsilon) {
            uncertain = true;
          }
        }
      }
    }
    if (best.has_value()) {
      return OperationResult<Vec3>::ok(*best);
    }
    if (uncertain) {
      return OperationResult<Vec3>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "topology.vertices",
              "Multi-surface vertex residual or condition is uncertain")});
    }
  }
  const Vec3 representative_point = representative(candidates);
  for (const Plane& plane : independent) {
    const double residual = std::abs(
        plane.unit_normal_xyz.dot(
            representative_point - plane.origin_xyz));
    if (residual > 10.0 * epsilon) {
      return OperationResult<Vec3>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_MULTI_SURFACE_EVENT",
              "topology.vertices",
              "No valid 3-plane solution satisfies all multi-surface residuals")});
    }
    if (residual > epsilon) {
      return OperationResult<Vec3>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "topology.vertices",
              "Coplanar seam representative plane residual exceeds tolerance")});
    }
  }
  return OperationResult<Vec3>::ok(representative_point);
}

}  // namespace vertex_detail

class VertexRegistry {
 public:
  VertexRegistry() = default;

  explicit VertexRegistry(
      GeometryBackend backend,
      NormalizationService normalization = NormalizationService{})
      : backend_(std::move(backend)),
        normalization_(std::move(normalization)) {}

  ROCKBLOCKS_INLINE OperationResult<VertexTable> build(
      const WorkingModel& working,
      const TraceNetwork& trace_network,
      const NormalizationPolicy& = NormalizationPolicy{}) const;

 private:
  GeometryBackend backend_;
  [[maybe_unused]] NormalizationService normalization_;
};

ROCKBLOCKS_INLINE OperationResult<VertexTable> VertexRegistry::build(
    const WorkingModel& working,
    const TraceNetwork& trace_network,
    const NormalizationPolicy&) const {
  if (trace_network.model_revision != working.model_revision) {
    return OperationResult<VertexTable>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "topology.vertices",
            "Trace network and working model revisions differ",
            Severity::Error)});
  }
  const double epsilon = backend_.tolerances().position_residual_m;
  std::map<SurfaceId, const CuttingSurface*> surface_by_id;
  for (const CuttingSurface& surface : working.surfaces) {
    surface_by_id.emplace(surface.surface_id, &surface);
  }
  std::map<std::vector<SurfaceId>, std::vector<vertex_detail::PointCandidate>>
      candidates_by_sources;
  const auto append_candidate =
      [&candidates_by_sources](
          const Vec3& xyz,
          std::vector<SurfaceId> surfaces,
          std::vector<TraceId> traces,
          std::optional<GeometryRef> geometry_ref) {
        std::sort(surfaces.begin(), surfaces.end());
        surfaces.erase(
            std::unique(surfaces.begin(), surfaces.end()),
            surfaces.end());
        std::sort(traces.begin(), traces.end());
        traces.erase(
            std::unique(traces.begin(), traces.end()),
            traces.end());
        candidates_by_sources[surfaces].push_back(
            {xyz,
             std::move(surfaces),
             std::move(traces),
             std::move(geometry_ref)});
      };
  for (const IntersectionEvent& event : trace_network.events) {
    append_candidate(
        event.xyz,
        event.incident_surface_ids,
        event.incident_trace_ids,
        event.geometry_ref);
  }
  for (const IntersectionTrace& trace : trace_network.traces) {
    append_candidate(
        trace.start_xyz,
        trace.surface_ids,
        {trace.trace_id},
        trace.geometry_ref);
    append_candidate(
        trace.end_xyz,
        trace.surface_ids,
        {trace.trace_id},
        trace.geometry_ref);
  }

  std::vector<Vertex> resolved_vertices;
  std::map<std::vector<SurfaceId>, std::vector<vertex_detail::PointCandidate>>
      lower_groups;
  for (const auto& [surface_ids, candidates] : candidates_by_sources) {
    if (surface_ids.size() >= 3) {
      if (surface_ids.size() >= 4 &&
          !backend_.capabilities().multi_surface_vertices) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                "UNSUPPORTED_MULTI_SURFACE_EVENT",
                "topology.vertices",
                "A single intersection event is associated with four or more surface sources")});
      }
      const auto resolved = vertex_detail::resolve_surface_point(
          backend_,
          surface_by_id,
          surface_ids,
          candidates);
      if (!resolved.succeeded()) {
        return OperationResult<VertexTable>::fail(
            resolved.status,
            resolved.diagnostics);
      }
      const double maximum_residual = [&] {
        double result = 0.0;
        for (const vertex_detail::PointCandidate& candidate : candidates) {
          result = std::max(
              result,
              (candidate.xyz - *resolved.value).norm());
        }
        return result;
      }();
      if (maximum_residual > 10.0 * epsilon) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "VERTEX_MERGE_CONFLICT",
                "topology.vertices",
                "Intersection candidates for triple exceed vertex conflict threshold",
                Severity::Error)});
      }
      if (maximum_residual > epsilon) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.vertices",
                "Intersection candidates for triple lie in the residual uncertainty band")});
      }
      resolved_vertices.emplace_back(
          static_cast<VertexId>(resolved_vertices.size()),
          *resolved.value,
          surface_ids,
          vertex_detail::merged_trace_ids(candidates),
          vertex_detail::first_geometry_ref(candidates));
    } else {
      lower_groups.emplace(surface_ids, candidates);
    }
  }

  std::vector<vertex_detail::PointCandidate> unattached;
  for (const auto& [surface_ids, candidates] : lower_groups) {
    for (const vertex_detail::PointCandidate& candidate : candidates) {
      std::vector<std::size_t> exact_matches;
      std::vector<std::size_t> gray_matches;
      for (std::size_t index = 0;
           index < resolved_vertices.size();
           ++index) {
        const Vertex& vertex = resolved_vertices[index];
        bool subset = true;
        for (SurfaceId id : surface_ids) {
          subset = subset &&
                   std::find(
                       vertex.incident_surface_ids.begin(),
                       vertex.incident_surface_ids.end(),
                       id) != vertex.incident_surface_ids.end();
        }
        if (!subset) {
          continue;
        }
        const double distance = (candidate.xyz - vertex.xyz).norm();
        if (distance <= epsilon) {
          exact_matches.push_back(index);
        } else if (distance <= 10.0 * epsilon) {
          gray_matches.push_back(index);
        }
      }
      if (exact_matches.size() > 1) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                "UNSUPPORTED_MULTI_SURFACE_EVENT",
                "topology.vertices",
                "Endpoint matches multiple triple intersections")});
      }
      if (exact_matches.size() == 1) {
        if (!gray_matches.empty()) {
          return OperationResult<VertexTable>::fail(
              OperationStatus::Uncertain,
              {geometry_detail::diagnostic(
                  "UNCERTAIN_GEOMETRIC_PREDICATE",
                  "topology.vertices",
                  "Endpoint is also near another triple intersection")});
        }
        Vertex& target = resolved_vertices[exact_matches.front()];
        for (TraceId id : candidate.incident_trace_ids) {
          if (std::find(
                  target.incident_trace_ids.begin(),
                  target.incident_trace_ids.end(),
                  id) == target.incident_trace_ids.end()) {
            target.incident_trace_ids.push_back(id);
          }
        }
        std::sort(
            target.incident_trace_ids.begin(),
            target.incident_trace_ids.end());
        if (!target.geometry_ref.has_value()) {
          target.geometry_ref = candidate.geometry_ref;
        }
        continue;
      }
      if (!gray_matches.empty()) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.vertices",
                "Trace endpoint lies in the uncertainty band of a triple intersection")});
      }
      unattached.push_back(candidate);
    }
  }

  std::map<std::vector<SurfaceId>, std::vector<vertex_detail::PointCandidate>>
      unattached_by_sources;
  for (vertex_detail::PointCandidate& candidate : unattached) {
    unattached_by_sources[candidate.incident_surface_ids].push_back(
        std::move(candidate));
  }
  for (const auto& [surface_ids, candidates] : unattached_by_sources) {
    const auto groups = vertex_detail::components(candidates, epsilon);
    for (std::size_t first = 0; first < groups.size(); ++first) {
      for (std::size_t second = first + 1; second < groups.size();
           ++second) {
        double distance = std::numeric_limits<double>::infinity();
        for (std::size_t left : groups[first]) {
          for (std::size_t right : groups[second]) {
            distance = std::min(
                distance,
                (candidates[left].xyz - candidates[right].xyz).norm());
          }
        }
        if (distance <= 10.0 * epsilon) {
          return OperationResult<VertexTable>::fail(
              OperationStatus::Uncertain,
              {geometry_detail::diagnostic(
                  "UNCERTAIN_GEOMETRIC_PREDICATE",
                  "topology.vertices",
                  "Same-source vertex candidates lie in the uncertainty band")});
        }
      }
    }
    for (const std::vector<std::size_t>& group : groups) {
      std::vector<vertex_detail::PointCandidate> selected;
      for (std::size_t index : group) {
        selected.push_back(candidates[index]);
      }
      double diameter = 0.0;
      for (std::size_t first = 0; first < selected.size(); ++first) {
        for (std::size_t second = first + 1; second < selected.size();
             ++second) {
          diameter = std::max(
              diameter,
              (selected[first].xyz - selected[second].xyz).norm());
        }
      }
      if (diameter > 10.0 * epsilon) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "VERTEX_MERGE_CONFLICT",
                "topology.vertices",
                "Chain of same-source vertex candidates exceeds conflict threshold",
                Severity::Error)});
      }
      if (diameter > epsilon) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.vertices",
                "Chain proximity exceeds vertex merge tolerance")});
      }
      resolved_vertices.emplace_back(
          static_cast<VertexId>(resolved_vertices.size()),
          vertex_detail::representative(selected),
          surface_ids,
          vertex_detail::merged_trace_ids(selected),
          vertex_detail::first_geometry_ref(selected));
    }
  }

  for (std::size_t first = 0; first < resolved_vertices.size(); ++first) {
    for (std::size_t second = first + 1;
         second < resolved_vertices.size();
         ++second) {
      const double distance =
          (resolved_vertices[first].xyz -
           resolved_vertices[second].xyz)
              .norm();
      if (epsilon < distance && distance <= 10.0 * epsilon) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.vertices",
                "Nearby distinct vertex sources are in the uncertainty band")});
      }
    }
  }

  std::vector<std::vector<std::size_t>> final_adjacency(
      resolved_vertices.size());
  for (std::size_t first = 0; first < resolved_vertices.size(); ++first) {
    for (std::size_t second = first + 1;
         second < resolved_vertices.size();
         ++second) {
      if ((resolved_vertices[first].xyz -
           resolved_vertices[second].xyz)
              .norm() <=
          epsilon) {
        final_adjacency[first].push_back(second);
        final_adjacency[second].push_back(first);
      }
    }
  }
  std::vector<bool> final_visited(resolved_vertices.size(), false);
  std::vector<Vertex> merged_final;
  for (std::size_t start = 0; start < resolved_vertices.size(); ++start) {
    if (final_visited[start]) {
      continue;
    }
    std::vector<std::size_t> component;
    std::vector<std::size_t> stack{start};
    final_visited[start] = true;
    while (!stack.empty()) {
      const std::size_t current = stack.back();
      stack.pop_back();
      component.push_back(current);
      for (std::size_t neighbor : final_adjacency[current]) {
        if (!final_visited[neighbor]) {
          final_visited[neighbor] = true;
          stack.push_back(neighbor);
        }
      }
    }
    if (component.size() == 1) {
      merged_final.push_back(resolved_vertices[start]);
      continue;
    }
    if (!backend_.capabilities().multi_surface_vertices) {
      const bool coplanar_overlay =
          std::any_of(
              working.change_records.begin(),
              working.change_records.end(),
              [](const ChangeRecord& record) {
                return record.operation_code == "COPLANAR_OVERLAY";
              });
      if (!coplanar_overlay || component.size() != 2) {
        return OperationResult<VertexTable>::fail(
            OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                "UNSUPPORTED_MULTI_SURFACE_EVENT",
                "topology.vertices",
                "Nearby vertices with distinct sources must not be merged")});
      }
      merged_final.push_back(
          resolved_vertices[component.front()]);
      continue;
    }
    std::vector<SurfaceId> union_surface_ids;
    std::vector<TraceId> union_trace_ids;
    std::vector<vertex_detail::PointCandidate> candidates;
    std::optional<GeometryRef> geometry_ref;
    for (std::size_t index : component) {
      const Vertex& vertex = resolved_vertices[index];
      union_surface_ids.insert(
          union_surface_ids.end(),
          vertex.incident_surface_ids.begin(),
          vertex.incident_surface_ids.end());
      union_trace_ids.insert(
          union_trace_ids.end(),
          vertex.incident_trace_ids.begin(),
          vertex.incident_trace_ids.end());
      if (!geometry_ref.has_value()) {
        geometry_ref = vertex.geometry_ref;
      }
      candidates.push_back(
          {vertex.xyz,
           vertex.incident_surface_ids,
           vertex.incident_trace_ids,
           vertex.geometry_ref});
    }
    std::sort(union_surface_ids.begin(), union_surface_ids.end());
    union_surface_ids.erase(
        std::unique(
            union_surface_ids.begin(),
            union_surface_ids.end()),
        union_surface_ids.end());
    std::sort(union_trace_ids.begin(), union_trace_ids.end());
    union_trace_ids.erase(
        std::unique(union_trace_ids.begin(), union_trace_ids.end()),
        union_trace_ids.end());
    const auto resolved = vertex_detail::resolve_surface_point(
        backend_,
        surface_by_id,
        union_surface_ids,
        candidates);
    if (!resolved.succeeded()) {
      return OperationResult<VertexTable>::fail(
          resolved.status,
          resolved.diagnostics);
    }
    merged_final.emplace_back(
        static_cast<VertexId>(merged_final.size()),
        *resolved.value,
        std::move(union_surface_ids),
        std::move(union_trace_ids),
        geometry_ref);
  }
  resolved_vertices = std::move(merged_final);

  for (const Vertex& vertex : resolved_vertices) {
    for (const CuttingSurface& surface : working.surfaces) {
      if (std::find(
              vertex.incident_surface_ids.begin(),
              vertex.incident_surface_ids.end(),
              surface.surface_id) !=
          vertex.incident_surface_ids.end()) {
        continue;
      }
      const PolygonRegion* polygon =
          std::get_if<PolygonRegion>(&surface.region);
      if (polygon == nullptr) {
        continue;
      }
      const double signed_distance =
          (vertex.xyz - polygon->frame.origin_xyz)
              .dot(polygon->frame.basis_xyz.col(2));
      if (std::abs(signed_distance) > 10.0 * epsilon) {
        continue;
      }
      const Vec3 projected =
          vertex.xyz -
          signed_distance * polygon->frame.basis_xyz.col(2);
      const auto inside =
          backend_.point_in_surface(projected, surface.region);
      if (!inside.succeeded()) {
        return OperationResult<VertexTable>::fail(
            inside.status,
            inside.diagnostics);
      }
      if (*inside.value >= 0) {
        return OperationResult<VertexTable>::fail(
            std::abs(signed_distance) > epsilon
                ? OperationStatus::Uncertain
                : OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                std::abs(signed_distance) > epsilon
                    ? "UNCERTAIN_GEOMETRIC_PREDICATE"
                    : "UNSUPPORTED_MULTI_SURFACE_EVENT",
                "topology.vertices",
                std::abs(signed_distance) > epsilon
                    ? "Vertex lies in the plane uncertainty band of a cutting surface"
                    : "Vertex lies on additional cutting surface")});
      }
    }
  }

  std::sort(
      resolved_vertices.begin(),
      resolved_vertices.end(),
      [](const Vertex& first, const Vertex& second) {
        return std::tie(
                   first.xyz[0],
                   first.xyz[1],
                   first.xyz[2],
                   first.incident_surface_ids,
                   first.incident_trace_ids) <
               std::tie(
                   second.xyz[0],
                   second.xyz[1],
                   second.xyz[2],
                   second.incident_surface_ids,
                   second.incident_trace_ids);
      });
  std::vector<Vertex> reindexed;
  for (std::size_t index = 0; index < resolved_vertices.size(); ++index) {
    const Vertex& vertex = resolved_vertices[index];
    reindexed.emplace_back(
        static_cast<VertexId>(index),
        vertex.xyz,
        vertex.incident_surface_ids,
        vertex.incident_trace_ids,
        vertex.geometry_ref);
  }
  return OperationResult<VertexTable>::ok(
      VertexTable(std::move(reindexed), trace_network.model_revision));
}

}  // namespace rockblocks
