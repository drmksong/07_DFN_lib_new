#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <map>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/triangulation.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/topology.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

namespace face_tracing_detail {

struct Loop {
  std::vector<std::size_t> canonical_points;
  std::vector<std::tuple<double, double>> point_key;
  std::vector<EdgeId> edge_ids;
  std::vector<Vec2> local_points;
  double signed_area = 0.0;
};

ROCKBLOCKS_INLINE std::vector<Vec2> loop_points(
    const DirectedEdge&,
    const std::vector<EdgeId>& edge_ids,
    const std::map<EdgeId, const DirectedEdge*>& edge_by_id,
    const std::map<VertexId, Vec3>& vertex_by_id,
    const LocalFrame& frame) {
  std::vector<Vec2> result;
  for (EdgeId edge_id : edge_ids) {
    const auto edge = edge_by_id.at(edge_id);
    result.push_back(project_to_uv(
        frame,
        vertex_by_id.at(edge->start_vertex_id)));
  }
  return result;
}

ROCKBLOCKS_INLINE std::vector<std::tuple<double, double>>
canonical_loop_key(const std::vector<Vec2>& points) {
  std::vector<std::tuple<double, double>> raw;
  raw.reserve(points.size());
  for (const Vec2& point : points) {
    raw.emplace_back(point[0], point[1]);
  }
  std::vector<std::tuple<double, double>> best;
  if (raw.empty()) {
    return best;
  }
  for (std::size_t reverse = 0; reverse < 2; ++reverse) {
    std::vector<std::tuple<double, double>> candidate = raw;
    if (reverse != 0) {
      std::reverse(candidate.begin(), candidate.end());
    }
    for (std::size_t offset = 0; offset < candidate.size(); ++offset) {
      std::vector<std::tuple<double, double>> rotation(
          candidate.begin() + static_cast<std::ptrdiff_t>(offset),
          candidate.end());
      rotation.insert(
          rotation.end(),
          candidate.begin(),
          candidate.begin() + static_cast<std::ptrdiff_t>(offset));
      if (best.empty() || rotation < best) {
        best = std::move(rotation);
      }
    }
  }
  return best;
}

ROCKBLOCKS_INLINE double point_segment_distance(
    const Vec2& point,
    const Vec2& start,
    const Vec2& end) {
  const Vec2 segment = end - start;
  const double length_squared = segment.squaredNorm();
  if (length_squared == 0.0) {
    return (point - start).norm();
  }
  const double parameter = std::clamp(
      (point - start).dot(segment) / length_squared,
      0.0,
      1.0);
  return (point - (start + parameter * segment)).norm();
}

ROCKBLOCKS_INLINE bool segments_intersect(
    const Vec2& a0,
    const Vec2& a1,
    const Vec2& b0,
    const Vec2& b1,
    double tolerance) {
  if (std::max(a0[0], a1[0]) + tolerance <
          std::min(b0[0], b1[0]) ||
      std::max(b0[0], b1[0]) + tolerance <
          std::min(a0[0], a1[0]) ||
      std::max(a0[1], a1[1]) + tolerance <
          std::min(b0[1], b1[1]) ||
      std::max(b0[1], b1[1]) + tolerance <
          std::min(a0[1], a1[1])) {
    return false;
  }
  if (point_segment_distance(a0, b0, b1) <= tolerance ||
      point_segment_distance(a1, b0, b1) <= tolerance ||
      point_segment_distance(b0, a0, a1) <= tolerance ||
      point_segment_distance(b1, a0, a1) <= tolerance) {
    return true;
  }
  const double first_a =
      geometry_detail::cross_2d(a1 - a0, b0 - a0);
  const double first_b =
      geometry_detail::cross_2d(a1 - a0, b1 - a0);
  const double second_a =
      geometry_detail::cross_2d(b1 - b0, a0 - b0);
  const double second_b =
      geometry_detail::cross_2d(b1 - b0, a1 - b0);
  return ((first_a > 0.0 && first_b < 0.0) ||
          (first_a < 0.0 && first_b > 0.0)) &&
         ((second_a > 0.0 && second_b < 0.0) ||
          (second_a < 0.0 && second_b > 0.0));
}

ROCKBLOCKS_INLINE int point_in_polygon(
    const Vec2& point,
    const std::vector<Vec2>& polygon,
    double tolerance) {
  for (std::size_t index = 0; index < polygon.size(); ++index) {
    if (point_segment_distance(
            point,
            polygon[index],
            polygon[(index + 1) % polygon.size()]) <=
        tolerance) {
      return 0;
    }
  }
  bool inside = false;
  for (std::size_t index = 0; index < polygon.size(); ++index) {
    const Vec2& first = polygon[index];
    const Vec2& second = polygon[(index + 1) % polygon.size()];
    if ((first[1] > point[1]) != (second[1] > point[1])) {
      const double x_intersect =
          first[0] +
          (point[1] - first[1]) *
              (second[0] - first[0]) /
              (second[1] - first[1]);
      if (point[0] < x_intersect) {
        inside = !inside;
      }
    }
  }
  return inside ? 1 : -1;
}

ROCKBLOCKS_INLINE Vec2 interior_sample(
    const std::vector<Vec2>& polygon,
    double area_tolerance) {
  const auto triangles = triangulate_polygon_2d(
      polygon,
      area_tolerance);
  if (triangles.has_value() && !triangles->empty()) {
    const TriangleIndices* best = nullptr;
    double best_area = -1.0;
    for (const TriangleIndices& triangle : *triangles) {
      const Vec2 first = polygon[triangle[0]];
      const Vec2 second = polygon[triangle[1]];
      const Vec2 third = polygon[triangle[2]];
      const double area =
          0.5 *
          std::abs(
              (second - first)[0] * (third - first)[1] -
              (second - first)[1] * (third - first)[0]);
      if (area > best_area) {
        best_area = area;
        best = &triangle;
      }
    }
    if (best != nullptr) {
      return (polygon[(*best)[0]] +
              polygon[(*best)[1]] +
              polygon[(*best)[2]]) /
             3.0;
    }
  }
  Vec2 sample = Vec2::Zero();
  for (const Vec2& point : polygon) {
    sample += point;
  }
  return sample / static_cast<double>(polygon.size());
}

ROCKBLOCKS_INLINE Diagnostic unsupported(std::string message) {
  return geometry_detail::diagnostic(
      "UNSUPPORTED_GEOMETRY",
      "reconstruction.face_tracing",
      std::move(message));
}

}  // namespace face_tracing_detail

class FaceTracer {
 public:
  FaceTracer() = default;

  explicit FaceTracer(
      GeometryBackend backend,
      std::size_t maximum_trace_steps = 100000)
      : backend_(std::move(backend)),
        maximum_trace_steps_(maximum_trace_steps) {}

  ROCKBLOCKS_INLINE OperationResult<FaceArrangement> trace(
      const SurfaceEdgeView& active_view,
      const WorkingModel& working) const;

 private:
  GeometryBackend backend_;
  std::size_t maximum_trace_steps_;
};

ROCKBLOCKS_INLINE OperationResult<FaceArrangement> FaceTracer::trace(
    const SurfaceEdgeView& active_view,
    const WorkingModel& working) const {
  const EdgeNetwork& network = active_view.network;
  std::map<EdgeId, const DirectedEdge*> edge_by_id;
  std::map<VertexId, Vec3> vertex_by_id;
  std::map<SurfaceId, const CuttingSurface*> surface_by_id;
  for (const DirectedEdge& edge : network.edges) {
    edge_by_id.emplace(edge.edge_id, &edge);
  }
  for (const Vertex& vertex : network.vertices.vertices) {
    vertex_by_id.emplace(vertex.vertex_id, vertex.xyz);
  }
  for (const CuttingSurface& surface : working.surfaces) {
    surface_by_id.emplace(surface.surface_id, &surface);
  }

  std::vector<FacePatch> faces;
  for (const auto& [surface_id, active_edges] :
       active_view.active_edge_ids_by_surface) {
    const auto surface_it = surface_by_id.find(surface_id);
    if (surface_it == surface_by_id.end()) {
      return OperationResult<FaceArrangement>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REVISION_MISMATCH",
              "reconstruction.face_tracing",
              "Active surface view references an unknown surface",
              Severity::Error)});
    }
    const CuttingSurface& surface = *surface_it->second;
    const PolygonRegion* region =
        std::get_if<PolygonRegion>(&surface.region);
    if (region == nullptr) {
      return OperationResult<FaceArrangement>::fail(
          OperationStatus::Unsupported,
          {face_tracing_detail::unsupported(
              "Analytic surfaces are unsupported in face tracing")});
    }
    const bool allow_holes = backend_.capabilities().faces_with_holes;
    if (!region->hole_loops_uv.empty() && !allow_holes) {
      return OperationResult<FaceArrangement>::fail(
          OperationStatus::Unsupported,
          {face_tracing_detail::unsupported(
              "Faces with holes are unsupported in P0 on surface " +
              std::to_string(surface_id))});
    }

    const std::set<EdgeId> active_set(
        active_edges.begin(),
        active_edges.end());
    std::map<VertexId, std::vector<EdgeId>> outgoing;
    for (EdgeId edge_id : active_set) {
      const auto edge = edge_by_id.find(edge_id);
      if (edge == edge_by_id.end()) {
        return OperationResult<FaceArrangement>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "INVALID_EDGE_INCIDENCE",
                "reconstruction.face_tracing",
                "Active view references an unknown edge",
                Severity::Error)});
      }
      outgoing[edge->second->start_vertex_id].push_back(edge_id);
    }
    for (auto& [vertex_id, edge_ids] : outgoing) {
      const Vec3& vertex = vertex_by_id.at(vertex_id);
      std::sort(
          edge_ids.begin(),
          edge_ids.end(),
          [&](EdgeId first_id, EdgeId second_id) {
            const Vec2 first =
                project_to_uv(
                    region->frame,
                    vertex_by_id.at(
                        edge_by_id.at(first_id)->end_vertex_id)) -
                project_to_uv(region->frame, vertex);
            const Vec2 second =
                project_to_uv(
                    region->frame,
                    vertex_by_id.at(
                        edge_by_id.at(second_id)->end_vertex_id)) -
                project_to_uv(region->frame, vertex);
            const double first_angle =
                std::atan2(first[1], first[0]);
            const double second_angle =
                std::atan2(second[1], second[0]);
            return std::tie(first_angle, first_id) <
                   std::tie(second_angle, second_id);
          });
    }

    std::set<EdgeId> remaining = active_set;
    std::vector<face_tracing_detail::Loop> loops;
    while (!remaining.empty()) {
      EdgeId start_edge = *std::min_element(
          remaining.begin(),
          remaining.end(),
          [&](EdgeId first, EdgeId second) {
            const DirectedEdge& first_edge = *edge_by_id.at(first);
            const DirectedEdge& second_edge =
                *edge_by_id.at(second);
            const auto first_key = std::make_tuple(
                vertex_by_id.at(first_edge.start_vertex_id)[0],
                vertex_by_id.at(first_edge.start_vertex_id)[1],
                vertex_by_id.at(first_edge.start_vertex_id)[2],
                vertex_by_id.at(first_edge.end_vertex_id)[0],
                vertex_by_id.at(first_edge.end_vertex_id)[1],
                vertex_by_id.at(first_edge.end_vertex_id)[2]);
            const auto second_key = std::make_tuple(
                vertex_by_id.at(second_edge.start_vertex_id)[0],
                vertex_by_id.at(second_edge.start_vertex_id)[1],
                vertex_by_id.at(second_edge.start_vertex_id)[2],
                vertex_by_id.at(second_edge.end_vertex_id)[0],
                vertex_by_id.at(second_edge.end_vertex_id)[1],
                vertex_by_id.at(second_edge.end_vertex_id)[2]);
            return first_key < second_key;
          });
      EdgeId current = start_edge;
      std::vector<EdgeId> loop_edges;
      std::set<EdgeId> repeated;
      for (std::size_t step = 0; step < maximum_trace_steps_; ++step) {
        if (repeated.contains(current)) {
          if (current != start_edge) {
            return OperationResult<FaceArrangement>::fail(
                OperationStatus::Failed,
                {geometry_detail::diagnostic(
                    "FACE_TRACE_FAILED",
                    "reconstruction.face_tracing",
                    "Boundary walk repeated before closure",
                    Severity::Error)});
          }
          break;
        }
        repeated.insert(current);
        loop_edges.push_back(current);
        const DirectedEdge& edge = *edge_by_id.at(current);
        const auto candidates_it =
            outgoing.find(edge.end_vertex_id);
        if (candidates_it == outgoing.end()) {
          return OperationResult<FaceArrangement>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "FACE_TRACE_FAILED",
                  "reconstruction.face_tracing",
                  "Boundary walk cannot locate the reverse edge",
                  Severity::Error)});
        }
        const auto position = std::find(
            candidates_it->second.begin(),
            candidates_it->second.end(),
            edge.reverse_edge_id);
        if (position == candidates_it->second.end()) {
          return OperationResult<FaceArrangement>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "FACE_TRACE_FAILED",
                  "reconstruction.face_tracing",
                  "Boundary walk cannot locate the reverse edge",
                  Severity::Error)});
        }
        const std::size_t index = static_cast<std::size_t>(
            std::distance(candidates_it->second.begin(), position));
        current = candidates_it->second[
            (index + candidates_it->second.size() - 1) %
            candidates_it->second.size()];
      }
      if (loop_edges.size() >= maximum_trace_steps_) {
        return OperationResult<FaceArrangement>::fail(
            OperationStatus::ResourceLimit,
            {geometry_detail::diagnostic(
                "FACE_TRACE_FAILED",
                "reconstruction.face_tracing",
                "Boundary walk exceeded maximum_trace_steps",
                Severity::Error)});
      }
      if (loop_edges.size() < 3) {
        return OperationResult<FaceArrangement>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "FACE_TRACE_FAILED",
                "reconstruction.face_tracing",
                "Boundary walk has fewer than three edges",
                Severity::Error)});
      }
      for (EdgeId edge_id : loop_edges) {
        remaining.erase(edge_id);
      }
      std::vector<Vec2> points;
      for (EdgeId edge_id : loop_edges) {
        points.push_back(project_to_uv(
            region->frame,
            vertex_by_id.at(
                edge_by_id.at(edge_id)->start_vertex_id)));
      }
      const double signed_area =
          polygon_signed_area_2d(std::span<const Vec2>(points));
      loops.push_back({
          {},
          face_tracing_detail::canonical_loop_key(points),
          std::move(loop_edges),
          std::move(points),
          signed_area});
    }

    std::map<std::vector<std::tuple<double, double>>, face_tracing_detail::Loop>
        positives;
    std::map<std::vector<std::tuple<double, double>>, face_tracing_detail::Loop>
        negatives;
    std::set<std::vector<std::tuple<double, double>>> pinched_negative;
    for (face_tracing_detail::Loop& loop : loops) {
      const std::set<EdgeId> edge_set(
          loop.edge_ids.begin(),
          loop.edge_ids.end());
      for (EdgeId edge_id : loop.edge_ids) {
        if (edge_set.contains(edge_by_id.at(edge_id)->reverse_edge_id)) {
          return OperationResult<FaceArrangement>::fail(
              OperationStatus::Unsupported,
              {face_tracing_detail::unsupported(
                  "Slit or bridge loop is unsupported in P0")});
        }
      }
      if (std::abs(loop.signed_area) <=
          backend_.tolerances().degenerate_area_m2) {
        return OperationResult<FaceArrangement>::fail(
            OperationStatus::Uncertain,
            {geometry_detail::diagnostic(
                "FACE_TRACE_FAILED",
                "reconstruction.face_tracing",
                "Boundary loop has degenerate area")});
      }
      std::set<VertexId> starts;
      for (EdgeId edge_id : loop.edge_ids) {
        starts.insert(edge_by_id.at(edge_id)->start_vertex_id);
      }
      if (starts.size() != loop.edge_ids.size()) {
        if (loop.signed_area > 0.0) {
          return OperationResult<FaceArrangement>::fail(
              OperationStatus::Failed,
              {geometry_detail::diagnostic(
                  "FACE_TRACE_FAILED",
                  "reconstruction.face_tracing",
                  "Positive boundary loop is non-simple (repeated vertex)",
                  Severity::Error)});
        }
        pinched_negative.insert(loop.point_key);
      }
      for (std::size_t first = 0;
           first < loop.local_points.size();
           ++first) {
        for (std::size_t second = first + 2;
             second < loop.local_points.size();
             ++second) {
          if (first == 0 && second + 1 == loop.local_points.size()) {
            continue;
          }
          const Vec2& a0 = loop.local_points[first];
          const Vec2& a1 =
              loop.local_points[(first + 1) %
                                loop.local_points.size()];
          const Vec2& b0 = loop.local_points[second];
          const Vec2& b1 =
              loop.local_points[(second + 1) %
                                loop.local_points.size()];
          if (face_tracing_detail::segments_intersect(
                  a0,
                  a1,
                  b0,
                  b1,
                  backend_.tolerances().position_residual_m)) {
            const bool endpoints_shared =
                (a0 - b0).norm() <=
                    backend_.tolerances().position_residual_m ||
                (a0 - b1).norm() <=
                    backend_.tolerances().position_residual_m ||
                (a1 - b0).norm() <=
                    backend_.tolerances().position_residual_m ||
                (a1 - b1).norm() <=
                    backend_.tolerances().position_residual_m;
            if (!(loop.signed_area < 0.0 && endpoints_shared)) {
              return OperationResult<FaceArrangement>::fail(
                  OperationStatus::Failed,
                  {geometry_detail::diagnostic(
                      "FACE_TRACE_FAILED",
                      "reconstruction.face_tracing",
                      "Traced 2D loop is self-intersecting",
                      Severity::Error)});
            }
          }
        }
      }
      auto& target = loop.signed_area > 0.0 ? positives : negatives;
      if (!target.emplace(loop.point_key, std::move(loop)).second) {
        return OperationResult<FaceArrangement>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "FACE_TRACE_FAILED",
                "reconstruction.face_tracing",
                loop.signed_area > 0.0
                    ? "Duplicate positive loop geometry detected on surface"
                    : "Duplicate negative loop geometry detected on surface",
                Severity::Error)});
      }
    }

    std::set<std::vector<std::tuple<double, double>>> hole_positive_keys;
    for (const auto& [first_key, first_loop] : positives) {
      for (const auto& [second_key, second_loop] : positives) {
        if (first_key == second_key) {
          continue;
        }
        const Vec2 second_sample =
            face_tracing_detail::interior_sample(
                second_loop.local_points,
                backend_.tolerances().degenerate_area_m2);
        if (face_tracing_detail::point_in_polygon(
                second_sample,
                first_loop.local_points,
                backend_.tolerances().position_residual_m) ==
            1) {
          if (!allow_holes) {
            return OperationResult<FaceArrangement>::fail(
                OperationStatus::Unsupported,
                {face_tracing_detail::unsupported(
                    "Nested loop or hole detected on surface " +
                    std::to_string(surface_id))});
          }
          const auto& smaller =
              second_loop.signed_area < first_loop.signed_area
                  ? second_loop
                  : first_loop;
          const Vec2 sample =
              face_tracing_detail::interior_sample(
                  smaller.local_points,
                  backend_.tolerances().degenerate_area_m2);
          const auto location = backend_.point_in_surface(
              unproject_from_uv(region->frame, sample),
              surface.region);
          if (location.succeeded() && location.value == -1) {
            hole_positive_keys.insert(
                second_loop.signed_area < first_loop.signed_area
                    ? second_key
                    : first_key);
            continue;
          }
          return OperationResult<FaceArrangement>::fail(
              OperationStatus::Unsupported,
              {face_tracing_detail::unsupported(
                  "Nested loop or hole detected on surface " +
                  std::to_string(surface_id))});
        }
      }
    }
    for (const auto& key : hole_positive_keys) {
      positives.erase(key);
    }

    std::map<std::vector<std::tuple<double, double>>, std::vector<EdgeLoop>>
        inner_by_positive;
    std::vector<std::vector<std::tuple<double, double>>>
        exterior_negative;
    if (allow_holes) {
      for (const auto& [negative_key, negative] : negatives) {
        if (positives.contains(negative_key)) {
          continue;
        }
        const Vec2 sample =
            face_tracing_detail::interior_sample(
                negative.local_points,
                backend_.tolerances().degenerate_area_m2);
        std::vector<std::pair<double, std::vector<std::tuple<double, double>>>>
            enclosing;
        for (const auto& [positive_key, positive] : positives) {
          if (std::abs(negative.signed_area) < positive.signed_area &&
              face_tracing_detail::point_in_polygon(
                  sample,
                  positive.local_points,
                  backend_.tolerances().position_residual_m) ==
                  1) {
            enclosing.emplace_back(
                positive.signed_area,
                positive_key);
          }
        }
        if (!enclosing.empty()) {
          if (pinched_negative.contains(negative_key)) {
            return OperationResult<FaceArrangement>::fail(
                OperationStatus::Unsupported,
                {face_tracing_detail::unsupported(
                    "Negative boundary loop is pinched or non-simple in P0")});
          }
          std::sort(enclosing.begin(), enclosing.end());
          inner_by_positive[enclosing.front().second].emplace_back(
              negative.edge_ids);
        } else {
          exterior_negative.push_back(negative_key);
        }
      }
    } else {
      for (const auto& [key, loop] : negatives) {
        static_cast<void>(loop);
        if (!positives.contains(key)) {
          exterior_negative.push_back(key);
        }
      }
    }
    if (!exterior_negative.empty()) {
      if (exterior_negative.size() > 1 ||
          positives.empty()) {
        return OperationResult<FaceArrangement>::fail(
            OperationStatus::Unsupported,
            {face_tracing_detail::unsupported(
                "Unmatched negative loop or exterior complement is unsupported")});
      }
      for (const auto& key : exterior_negative) {
        const face_tracing_detail::Loop& negative = negatives.at(key);
        for (const Vec2& point : negative.local_points) {
          const auto location = backend_.point_in_surface(
              unproject_from_uv(region->frame, point),
              surface.region);
          if (!location.succeeded()) {
            return OperationResult<FaceArrangement>::fail(
                location.status,
                location.diagnostics);
          }
          if (*location.value < 0) {
            return OperationResult<FaceArrangement>::fail(
                OperationStatus::Unsupported,
                {face_tracing_detail::unsupported(
                    "Exterior-complement loop leaves the source polygon boundary")});
          }
        }
      }
    }

    std::vector<std::pair<
        std::vector<std::tuple<double, double>>,
        face_tracing_detail::Loop*>>
        ordered_positives;
    for (auto& [key, loop] : positives) {
      ordered_positives.emplace_back(key, &loop);
    }
    std::sort(
        ordered_positives.begin(),
        ordered_positives.end(),
        [&](const auto& first, const auto& second) {
          const DirectedEdge& first_edge =
              *edge_by_id.at(first.second->edge_ids.front());
          const DirectedEdge& second_edge =
              *edge_by_id.at(second.second->edge_ids.front());
          const Vec3& first_start =
              vertex_by_id.at(first_edge.start_vertex_id);
          const Vec3& second_start =
              vertex_by_id.at(second_edge.start_vertex_id);
          const Vec3& first_end =
              vertex_by_id.at(first_edge.end_vertex_id);
          const Vec3& second_end =
              vertex_by_id.at(second_edge.end_vertex_id);
          return std::tie(
                     first_start[0],
                     first_start[1],
                     first_start[2],
                     first_end[0],
                     first_end[1],
                     first_end[2],
                     first.second->edge_ids) <
                 std::tie(
                     second_start[0],
                     second_start[1],
                     second_start[2],
                     second_end[0],
                     second_end[1],
                     second_end[2],
                     second.second->edge_ids);
        });
    for (const auto& [key, loop] : ordered_positives) {
      std::vector<EdgeLoop> inner_loops =
          inner_by_positive.contains(key)
              ? inner_by_positive.at(key)
              : std::vector<EdgeLoop>{};
      if (allow_holes && !inner_loops.empty() &&
          region->hole_loops_uv.empty()) {
        // Network holes are valid only when traced from active edges.
      } else if (allow_holes &&
                 !region->hole_loops_uv.empty() &&
                 inner_loops.empty()) {
        bool uncut_hole = false;
        for (const std::vector<Vec2>& hole : region->hole_loops_uv) {
          const Vec2 sample =
              face_tracing_detail::interior_sample(
                  hole,
                  backend_.tolerances().degenerate_area_m2);
          if (face_tracing_detail::point_in_polygon(
                  sample,
                  loop->local_points,
                  backend_.tolerances().position_residual_m) ==
              1) {
            uncut_hole = true;
            break;
          }
        }
        if (uncut_hole) {
          continue;
        }
      }
      faces.emplace_back(
          static_cast<FaceId>(faces.size()),
          std::vector<SurfaceId>{surface_id},
          EdgeLoop(loop->edge_ids),
          std::move(inner_loops),
          surface.source);
    }
  }
  return OperationResult<FaceArrangement>::ok(
      FaceArrangement(
          network,
          std::move(faces),
          working.model_revision));
}

}  // namespace rockblocks
