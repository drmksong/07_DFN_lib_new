#pragma once

#include <algorithm>
#include <limits>
#include <map>
#include <optional>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/topology.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

namespace edge_detail {

ROCKBLOCKS_INLINE OperationResult<std::optional<VertexId>> find_vertex(
    const Vec3& point,
    const std::vector<Vertex>& vertices,
    double epsilon) {
  std::vector<VertexId> exact;
  std::vector<VertexId> gray;
  for (const Vertex& vertex : vertices) {
    const double distance = (point - vertex.xyz).norm();
    if (distance <= epsilon) {
      exact.push_back(vertex.vertex_id);
    } else if (distance <= 10.0 * epsilon) {
      gray.push_back(vertex.vertex_id);
    }
  }
  if (exact.size() > 1) {
    return OperationResult<std::optional<VertexId>>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "INVALID_EDGE_INCIDENCE",
            "topology.edges",
            "Ambiguous vertex lookup: multiple vertices match point",
            Severity::Error)});
  }
  if (!exact.empty()) {
    if (!gray.empty()) {
      return OperationResult<std::optional<VertexId>>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "topology.edges",
              "Matched vertex has a neighbor in the uncertainty band")});
    }
    return OperationResult<std::optional<VertexId>>::ok(
        exact.front());
  }
  if (!gray.empty()) {
    return OperationResult<std::optional<VertexId>>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "topology.edges",
            "Vertex lookup fell in the uncertainty band")});
  }
  return OperationResult<std::optional<VertexId>>::ok(std::nullopt);
}

}  // namespace edge_detail

class EdgeNetworkBuilder {
 public:
  EdgeNetworkBuilder() = default;

  explicit EdgeNetworkBuilder(
      GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE OperationResult<EdgeNetwork> build(
      const TraceNetwork& trace_network,
      const VertexTable& vertices) const;

  ROCKBLOCKS_INLINE OperationResult<EdgeNetwork> build(
      const WorkingModel&,
      const TraceNetwork& trace_network,
      const VertexTable& vertices) const {
    return build(trace_network, vertices);
  }

 private:
  GeometryBackend backend_;
};

ROCKBLOCKS_INLINE OperationResult<EdgeNetwork> EdgeNetworkBuilder::build(
    const TraceNetwork& trace_network,
    const VertexTable& vertices) const {
  if (trace_network.model_revision != vertices.model_revision) {
    return OperationResult<EdgeNetwork>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "topology.edges",
            "Trace network and vertex table revisions differ",
            Severity::Error)});
  }
  const double epsilon = backend_.tolerances().position_residual_m;
  std::map<VertexId, const Vertex*> vertex_by_id;
  for (const Vertex& vertex : vertices.vertices) {
    if (!vertex_by_id.emplace(vertex.vertex_id, &vertex).second) {
      return OperationResult<EdgeNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "topology.edges",
              "Duplicate vertex_id in VertexTable: " +
                  std::to_string(vertex.vertex_id),
              Severity::Error)});
    }
  }

  std::vector<DirectedEdge> edges;
  std::set<std::pair<VertexId, VertexId>> used_pairs;
  std::map<TraceId, std::vector<EdgeId>> trace_edge_ids;
  std::set<TraceId> seen_trace_ids;
  EdgeId next_edge_id = 0;
  std::vector<const IntersectionTrace*> traces;
  for (const IntersectionTrace& trace : trace_network.traces) {
    traces.push_back(&trace);
  }
  std::sort(
      traces.begin(),
      traces.end(),
      [](const IntersectionTrace* first,
         const IntersectionTrace* second) {
        return first->trace_id < second->trace_id;
      });

  for (const IntersectionTrace* trace_ptr : traces) {
    const IntersectionTrace& trace = *trace_ptr;
    if (!seen_trace_ids.insert(trace.trace_id).second) {
      return OperationResult<EdgeNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "topology.edges",
              "Duplicate trace_id detected: " +
                  std::to_string(trace.trace_id),
              Severity::Error)});
    }
    const Vec3 direction_vector = trace.end_xyz - trace.start_xyz;
    const double trace_length = direction_vector.norm();
    if (trace_length <= epsilon) {
      return OperationResult<EdgeNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "topology.edges",
              "Trace has zero or degenerate length",
              Severity::Error)});
    }
    if (trace_length <= 10.0 * epsilon) {
      return OperationResult<EdgeNetwork>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "topology.edges",
              "Trace length lies in the geometric uncertainty band")});
    }
    const auto start_result =
        edge_detail::find_vertex(
            trace.start_xyz,
            vertices.vertices,
            epsilon);
    const auto end_result =
        edge_detail::find_vertex(
            trace.end_xyz,
            vertices.vertices,
            epsilon);
    if (!start_result.succeeded()) {
      return OperationResult<EdgeNetwork>::fail(
          start_result.status,
          start_result.diagnostics);
    }
    if (!end_result.succeeded()) {
      return OperationResult<EdgeNetwork>::fail(
          end_result.status,
          end_result.diagnostics);
    }
    if (!start_result.value->has_value() ||
        !end_result.value->has_value()) {
      return OperationResult<EdgeNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "topology.edges",
              "Trace endpoint is absent from VertexTable",
              Severity::Error)});
    }
    const VertexId start_id = **start_result.value;
    const VertexId end_id = **end_result.value;
    if (start_id == end_id) {
      return OperationResult<EdgeNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "topology.edges",
              "Trace collapses to an empty-length edge",
              Severity::Error)});
    }
    const Vec3 unit_direction = direction_vector / trace_length;
    std::map<VertexId, double> interior_vertices;
    for (const IntersectionEvent& event : trace_network.events) {
      if (std::find(
              event.incident_trace_ids.begin(),
              event.incident_trace_ids.end(),
              trace.trace_id) == event.incident_trace_ids.end()) {
        continue;
      }
      const Vec3 delta = event.xyz - trace.start_xyz;
      const double along = delta.dot(unit_direction);
      const double perpendicular =
          (delta - along * unit_direction).norm();
      if (along < -10.0 * epsilon ||
          along > trace_length + 10.0 * epsilon) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.edges",
                "Trace event lies outside trace extent",
                Severity::Error)});
      }
      if (along < -epsilon || along > trace_length + epsilon) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.edges",
                "Trace event lies in the longitudinal endpoint uncertainty band")});
      }
      if (perpendicular > 10.0 * epsilon) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.edges",
                "Trace event lies off the trace line",
                Severity::Error)});
      }
      if (perpendicular > epsilon) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.edges",
                "Trace event lies in the transverse uncertainty band")});
      }
      const auto event_vertex =
          edge_detail::find_vertex(
              event.xyz,
              vertices.vertices,
              epsilon);
      if (!event_vertex.succeeded()) {
        return OperationResult<EdgeNetwork>::fail(
            event_vertex.status,
            event_vertex.diagnostics);
      }
      if (!event_vertex.value->has_value()) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.edges",
                "Trace event point is absent from VertexTable",
                Severity::Error)});
      }
      const VertexId id = **event_vertex.value;
      if (id == start_id) {
        if (std::abs(along) > 2.0 * epsilon) {
          return OperationResult<EdgeNetwork>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  "topology.edges",
                  "Start vertex event parameter mismatch",
                  Severity::Error)});
        }
        continue;
      }
      if (id == end_id) {
        if (std::abs(along - trace_length) > 2.0 * epsilon) {
          return OperationResult<EdgeNetwork>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "INVALID_EDGE_INCIDENCE",
                  "topology.edges",
                  "End vertex event parameter mismatch",
                  Severity::Error)});
        }
        continue;
      }
      const auto existing = interior_vertices.find(id);
      if (existing != interior_vertices.end() &&
          std::abs(existing->second - along) > 2.0 * epsilon) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.edges",
                "Conflicting ordering parameters for vertex along trace",
                Severity::Error)});
      }
      interior_vertices[id] = along;
    }
    for (const Vertex& vertex : vertices.vertices) {
      if (vertex.vertex_id == start_id ||
          vertex.vertex_id == end_id ||
          interior_vertices.contains(vertex.vertex_id)) {
        continue;
      }
      const Vec3 delta = vertex.xyz - trace.start_xyz;
      const double along = delta.dot(unit_direction);
      const double clamped =
          std::clamp(along, 0.0, trace_length);
      const double segment_distance =
          (vertex.xyz -
           (trace.start_xyz + clamped * unit_direction))
              .norm();
      if (segment_distance > 10.0 * epsilon) {
        continue;
      }
      const double perpendicular =
          (delta - along * unit_direction).norm();
      if (perpendicular <= epsilon &&
          epsilon < along &&
          along < trace_length - epsilon) {
        interior_vertices[vertex.vertex_id] = along;
      } else {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.edges",
                "Vertex lies in the uncertainty band of trace segment")});
      }
    }

    std::vector<std::pair<double, VertexId>> split_points{
        {0.0, start_id}};
    for (const auto& [id, along] : interior_vertices) {
      const double parameter = along / trace_length;
      if (parameter <= 0.0 || parameter >= 1.0) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.edges",
                "Interior split vertex parameter lies outside (0, 1)",
                Severity::Error)});
      }
      split_points.emplace_back(parameter, id);
    }
    split_points.emplace_back(1.0, end_id);
    std::sort(split_points.begin(), split_points.end());

    std::vector<EdgeId> trace_edges;
    std::vector<SurfaceId> surface_ids = trace.surface_ids;
    std::sort(surface_ids.begin(), surface_ids.end());
    surface_ids.erase(
        std::unique(surface_ids.begin(), surface_ids.end()),
        surface_ids.end());
    for (std::size_t index = 1; index < split_points.size(); ++index) {
      const VertexId segment_start = split_points[index - 1].second;
      const VertexId segment_end = split_points[index].second;
      if (segment_start == segment_end) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.edges",
                "Duplicate consecutive vertex in trace split",
                Severity::Error)});
      }
      const double segment_length =
          (vertex_by_id.at(segment_end)->xyz -
           vertex_by_id.at(segment_start)->xyz)
              .norm();
      if (segment_length <= epsilon) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "topology.edges",
                "Split edge has zero or degenerate length",
                Severity::Error)});
      }
      if (segment_length <= 10.0 * epsilon) {
        return OperationResult<EdgeNetwork>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "topology.edges",
                "Split edge length lies in the geometric uncertainty band")});
      }
      const auto pair = std::minmax(segment_start, segment_end);
      if (used_pairs.contains(pair)) {
        if (!backend_.capabilities().multi_surface_edges) {
          return OperationResult<EdgeNetwork>::fail(
              OperationStatus::Unsupported,
              {geometry_detail::diagnostic(
                  "UNSUPPORTED_MULTI_SURFACE_EVENT",
                  "topology.edges",
                  "P0 does not allow one vertex pair to be shared by multiple traces")});
        }
        bool reused = false;
        for (std::size_t edge_index = 0;
             edge_index < edges.size();
             edge_index += 2) {
          DirectedEdge& forward = edges[edge_index];
          if ((forward.start_vertex_id == segment_start &&
               forward.end_vertex_id == segment_end) ||
              (forward.start_vertex_id == segment_end &&
               forward.end_vertex_id == segment_start)) {
            std::vector<SurfaceId> union_ids =
                forward.incident_surface_ids;
            union_ids.insert(
                union_ids.end(),
                surface_ids.begin(),
                surface_ids.end());
            std::sort(union_ids.begin(), union_ids.end());
            union_ids.erase(
                std::unique(union_ids.begin(), union_ids.end()),
                union_ids.end());
            forward.incident_surface_ids = union_ids;
            edges[edge_index + 1].incident_surface_ids = union_ids;
            trace_edges.push_back(forward.edge_id);
            trace_edges.push_back(forward.reverse_edge_id);
            reused = true;
            break;
          }
        }
        if (reused) {
          continue;
        }
      }
      used_pairs.insert(pair);
      const EdgeId forward_id = next_edge_id;
      const EdgeId reverse_id = next_edge_id + 1;
      next_edge_id += 2;
      edges.emplace_back(
          forward_id,
          segment_start,
          segment_end,
          reverse_id,
          surface_ids);
      edges.emplace_back(
          reverse_id,
          segment_end,
          segment_start,
          forward_id,
          surface_ids);
      trace_edges.push_back(forward_id);
      trace_edges.push_back(reverse_id);
    }
    if (trace_edges.empty()) {
      return OperationResult<EdgeNetwork>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "topology.edges",
              "Trace produced no directed edges",
              Severity::Error)});
    }
    trace_edge_ids.emplace(trace.trace_id, std::move(trace_edges));
  }
  return OperationResult<EdgeNetwork>::ok(
      EdgeNetwork(
          vertices,
          std::move(edges),
          std::move(trace_edge_ids),
          trace_network.model_revision));
}

}  // namespace rockblocks
