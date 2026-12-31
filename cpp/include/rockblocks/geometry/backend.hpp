#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <limits>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/exact_predicates.hpp>
#include <rockblocks/core/triangulation.hpp>
#include <rockblocks/domain/intersections.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/working.hpp>

namespace rockblocks {

struct Capabilities {
  bool analytic_discs = false;
  bool concave_polygons = false;
  bool coplanar_overlaps = false;
  bool multi_surface_vertices = false;
  bool multi_surface_edges = false;
  bool faces_with_holes = false;
  bool multiple_shells = false;
  bool nonmanifold_contacts = false;
  bool excavation = false;
  bool fracture_embedding = false;
  bool occt_excavation = false;
  bool tunnel_then_joints = false;
};

struct ToleranceConfig {
  double position_residual_m = 1.0e-10;
  double angle_rad = 1.0e-10;
  double degenerate_area_m2 = 1.0e-20;
  double degenerate_volume_m3 = 1.0e-30;
  double snap_limit_m = 0.0;
  double volume_comparison_abs_m3 = 1.0e-12;
  double volume_comparison_rel = 1.0e-12;

  ToleranceConfig() = default;

  ToleranceConfig(
      double position,
      double angle,
      double area,
      double volume,
      double snap,
      double volume_abs,
      double volume_rel)
      : position_residual_m(position),
        angle_rad(angle),
        degenerate_area_m2(area),
        degenerate_volume_m3(volume),
        snap_limit_m(snap),
        volume_comparison_abs_m3(volume_abs),
        volume_comparison_rel(volume_rel) {
    const std::array<double, 7> values{
        position_residual_m,
        angle_rad,
        degenerate_area_m2,
        degenerate_volume_m3,
        snap_limit_m,
        volume_comparison_abs_m3,
        volume_comparison_rel};
    for (double value : values) {
      if (!std::isfinite(value) || value < 0.0) {
        throw std::invalid_argument(
            "ToleranceConfig values must be finite and non-negative");
      }
    }
  }
};

namespace geometry_detail {

ROCKBLOCKS_INLINE Diagnostic diagnostic(
    std::string code,
    std::string stage,
    std::string message,
    Severity severity = Severity::Warning,
    std::vector<std::string> object_refs = {},
    std::vector<SourceId> source_ids = {}) {
  return {
      std::move(code),
      severity,
      std::move(stage),
      std::move(message),
      std::move(object_refs),
      std::move(source_ids)};
}

ROCKBLOCKS_INLINE double cross_2d(const Vec2& first, const Vec2& second) {
  return first[0] * second[1] - first[1] * second[0];
}

ROCKBLOCKS_INLINE double point_segment_distance(
    const Vec3& point,
    const Vec3& start,
    const Vec3& end) {
  const Vec3 segment = end - start;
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

ROCKBLOCKS_INLINE Vec3 surface_normal(const SurfaceRegion& region) {
  return std::visit(
      [](const auto& value) -> Vec3 {
        return value.frame.basis_xyz.col(2);
      },
      region);
}

ROCKBLOCKS_INLINE const LocalFrame& surface_frame(
    const SurfaceRegion& region) {
  return std::visit(
      [](const auto& value) -> const LocalFrame& {
        return value.frame;
      },
      region);
}

ROCKBLOCKS_INLINE Plane surface_plane(const CuttingSurface& surface) {
  const LocalFrame& frame = surface_frame(surface.region);
  return Plane(
      frame.origin_xyz,
      frame.basis_xyz.col(2));
}

ROCKBLOCKS_INLINE std::vector<Vec3> polygon_global_vertices(
    const PolygonRegion& region) {
  std::vector<Vec3> points;
  points.reserve(region.outer_loop_uv.size());
  for (const Vec2& point : region.outer_loop_uv) {
    points.push_back(unproject_from_uv(region.frame, point));
  }
  return points;
}

ROCKBLOCKS_INLINE std::optional<std::pair<double, double>>
clip_line_to_convex_polygon_2d(
    const Vec2& line_point,
    const Vec2& line_direction,
    std::span<const Vec2> polygon,
    double epsilon) {
  double parameter_min = -std::numeric_limits<double>::infinity();
  double parameter_max = std::numeric_limits<double>::infinity();
  for (std::size_t index = 0; index < polygon.size(); ++index) {
    const Vec2 edge = polygon[(index + 1) % polygon.size()] - polygon[index];
    const double edge_length = edge.norm();
    if (edge_length == 0.0) {
      return std::nullopt;
    }
    const Vec2 edge_unit = edge / edge_length;
    const double signed_distance =
        cross_2d(edge_unit, line_point - polygon[index]);
    const double sine = cross_2d(edge_unit, line_direction);
    if (std::abs(sine) <= 1.0e-12) {
      if (signed_distance < -epsilon) {
        return std::nullopt;
      }
      continue;
    }
    const double parameter = -signed_distance / sine;
    if (sine > 0.0) {
      parameter_min = std::max(parameter_min, parameter);
    } else {
      parameter_max = std::min(parameter_max, parameter);
    }
    if (parameter_min - parameter_max > epsilon) {
      return std::nullopt;
    }
  }
  if (!std::isfinite(parameter_min) || !std::isfinite(parameter_max)) {
    return std::nullopt;
  }
  return std::pair{parameter_min, parameter_max};
}

ROCKBLOCKS_INLINE void merge_intervals(
    std::vector<std::pair<double, double>>& intervals,
    double epsilon) {
  std::sort(intervals.begin(), intervals.end());
  std::vector<std::pair<double, double>> merged;
  for (const auto& interval : intervals) {
    if (!merged.empty() && interval.first <= merged.back().second + epsilon) {
      merged.back().second =
          std::max(merged.back().second, interval.second);
    } else {
      merged.push_back(interval);
    }
  }
  intervals = std::move(merged);
}

ROCKBLOCKS_INLINE std::optional<std::vector<std::pair<double, double>>>
clip_line_to_region_2d(
    const Vec2& line_point,
    const Vec2& line_direction,
    const PolygonRegion& region,
    double epsilon) {
  std::vector<std::span<const Vec2>> holes;
  holes.reserve(region.hole_loops_uv.size());
  for (const std::vector<Vec2>& hole : region.hole_loops_uv) {
    holes.emplace_back(hole);
  }
  const auto triangles = triangulate_polygon_with_holes_2d(
      region.outer_loop_uv,
      holes);
  if (!triangles.has_value()) {
    return std::nullopt;
  }
  std::vector<Vec2> points = region.outer_loop_uv;
  for (const std::vector<Vec2>& hole : region.hole_loops_uv) {
    points.insert(points.end(), hole.begin(), hole.end());
  }
  std::vector<std::pair<double, double>> intervals;
  for (const TriangleIndices& triangle : *triangles) {
    const std::array<Vec2, 3> polygon{
        points[triangle[0]],
        points[triangle[1]],
        points[triangle[2]]};
    if (auto clipped = clip_line_to_convex_polygon_2d(
            line_point, line_direction, polygon, epsilon)) {
      intervals.push_back(*clipped);
    }
  }
  merge_intervals(intervals, epsilon);
  return intervals;
}

ROCKBLOCKS_INLINE std::vector<std::pair<double, double>> intersect_intervals(
    const std::vector<std::pair<double, double>>& first,
    const std::vector<std::pair<double, double>>& second,
    double epsilon) {
  std::vector<std::pair<double, double>> result;
  for (const auto& [first_start, first_end] : first) {
    for (const auto& [second_start, second_end] : second) {
      const double start = std::max(first_start, second_start);
      const double end = std::min(first_end, second_end);
      if (end - start >= -epsilon) {
        result.emplace_back(
            end < start ? 0.5 * (start + end) : start,
            end < start ? 0.5 * (start + end) : end);
      }
    }
  }
  merge_intervals(result, epsilon);
  return result;
}

ROCKBLOCKS_INLINE bool segments_intersect_2d(
    const Vec2& first_start,
    const Vec2& first_end,
    const Vec2& second_start,
    const Vec2& second_end) {
  const int first_a =
      predicates::ccw_hybrid(first_start, first_end, second_start, 1.0e-12);
  const int first_b =
      predicates::ccw_hybrid(first_start, first_end, second_end, 1.0e-12);
  const int second_a =
      predicates::ccw_hybrid(second_start, second_end, first_start, 1.0e-12);
  const int second_b =
      predicates::ccw_hybrid(second_start, second_end, first_end, 1.0e-12);
  if (first_a != 0 && first_b != 0 && second_a != 0 && second_b != 0) {
    return first_a * first_b < 0 && second_a * second_b < 0;
  }
  return predicates::segment_intersect_exact(
      first_start, first_end, second_start, second_end);
}

ROCKBLOCKS_INLINE std::vector<Vec2> normalize_ccw(
    std::vector<Vec2> polygon) {
  if (polygon.size() >= 3 && polygon_signed_area_2d(polygon) < 0.0) {
    std::reverse(polygon.begin(), polygon.end());
  }
  return polygon;
}

ROCKBLOCKS_INLINE std::vector<Vec2> convex_polygon_intersection(
    std::vector<Vec2> first,
    const std::vector<Vec2>& second,
    double epsilon) {
  first = normalize_ccw(std::move(first));
  const std::vector<Vec2> second_ccw = normalize_ccw(second);
  for (std::size_t index = 0; index < second_ccw.size(); ++index) {
    const Vec2& start = second_ccw[index];
    const Vec2& end = second_ccw[(index + 1) % second_ccw.size()];
    const Vec2 edge = end - start;
    const Vec2 normal(-edge[1], edge[0]);
    if (first.empty()) {
      break;
    }
    std::vector<Vec2> output;
    Vec2 previous = first.back();
    double previous_value = normal.dot(previous - start);
    for (const Vec2& current : first) {
      const double current_value = normal.dot(current - start);
      if ((current_value >= -epsilon) !=
          (previous_value >= -epsilon)) {
        const double denominator = previous_value - current_value;
        if (std::abs(denominator) <= epsilon) {
          output.push_back(current);
        } else {
          const double parameter = previous_value / denominator;
          output.push_back(previous + parameter * (current - previous));
        }
      }
      if (current_value >= -epsilon) {
        output.push_back(current);
      }
      previous = current;
      previous_value = current_value;
    }
    first = std::move(output);
  }
  return first;
}

}  // namespace geometry_detail

class GeometryBackend {
 public:
  explicit GeometryBackend(
      ToleranceConfig tolerances = {},
      Capabilities capabilities = {})
      : tolerances_(tolerances),
        capabilities_(capabilities) {}

  ROCKBLOCKS_INLINE std::string_view name() const {
    return "python";
  }

  ROCKBLOCKS_INLINE std::string_view version() const {
    return "0.1.0";
  }

  ROCKBLOCKS_INLINE const Capabilities& capabilities() const {
    return capabilities_;
  }

  ROCKBLOCKS_INLINE const ToleranceConfig& tolerances() const {
    return tolerances_;
  }

  ROCKBLOCKS_INLINE OperationResult<PlaneRelation> classify_planes(
      const Plane& first,
      const Plane& second) const {
    const Vec3 cross = first.unit_normal_xyz.cross(second.unit_normal_xyz);
    const double dot = std::min(
        1.0,
        std::abs(first.unit_normal_xyz.dot(second.unit_normal_xyz)));
    const double angle = std::atan2(cross.norm(), dot);
    if (angle <= 1.0e-2 * tolerances_.angle_rad) {
      const Vec3 offset =
          second.origin_xyz - first.origin_xyz;
      const double distance = std::max(
          std::abs(offset.dot(first.unit_normal_xyz)),
          std::abs((-offset).dot(second.unit_normal_xyz)));
      if (distance <= tolerances_.position_residual_m) {
        return OperationResult<PlaneRelation>::ok(PlaneRelation::Coplanar);
      }
      if (distance > 10.0 * tolerances_.position_residual_m) {
        return OperationResult<PlaneRelation>::ok(
            PlaneRelation::ParallelDisjoint);
      }
      return OperationResult<PlaneRelation>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "geometry.backend.python.classify_planes",
              "Parallel plane separation is in the uncertainty band")});
    }
    if (angle <= tolerances_.angle_rad) {
      return OperationResult<PlaneRelation>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "geometry.backend.python.classify_planes",
              "Plane angle is in the uncertainty band")});
    }
    return OperationResult<PlaneRelation>::ok(PlaneRelation::NonParallel);
  }

  ROCKBLOCKS_INLINE OperationResult<SurfaceIntersectionSet>
  intersect_surface_pair(
      const CuttingSurface& first,
      const CuttingSurface& second,
      std::string model_revision) const;

  ROCKBLOCKS_INLINE OperationResult<std::vector<IntersectionEvent>>
  intersect_traces(
      const IntersectionTrace& first,
      const IntersectionTrace& second,
      const CuttingSurface& support) const;

  ROCKBLOCKS_INLINE OperationResult<Vec3> solve_three_planes(
      const std::array<Plane, 3>& planes) const;

  ROCKBLOCKS_INLINE OperationResult<int> point_in_surface(
      const Vec3& point_xyz,
      const SurfaceRegion& surface) const;

 private:
  ToleranceConfig tolerances_;
  Capabilities capabilities_;
};

using PythonGeometryBackend = GeometryBackend;

struct IntersectionLine {
  Vec3 origin;
  Vec3 direction;
};

ROCKBLOCKS_INLINE OperationResult<PlaneRelation> plane_relation(
    const Plane& first,
    const Plane& second,
    const ToleranceConfig& tolerances = {}) {
  return GeometryBackend(tolerances).classify_planes(first, second);
}

ROCKBLOCKS_INLINE OperationResult<IntersectionLine> intersect_planes(
    const Plane& first,
    const Plane& second,
    const ToleranceConfig& tolerances = {}) {
  const auto relation =
      GeometryBackend(tolerances).classify_planes(first, second);
  if (!relation.succeeded()) {
    return OperationResult<IntersectionLine>::fail(
        relation.status,
        relation.diagnostics);
  }
  if (*relation.value != PlaneRelation::NonParallel) {
    return OperationResult<IntersectionLine>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_planes",
            "Parallel planes do not define a unique intersection line")});
  }
  const Vec3 direction =
      first.unit_normal_xyz.cross(second.unit_normal_xyz);
  const double direction_norm = direction.norm();
  const Vec3 unit = direction / direction_norm;
  const Vec3 reference =
      0.5 * (first.origin_xyz + second.origin_xyz);
  Eigen::Matrix2d gram;
  gram(0, 0) = 1.0;
  gram(0, 1) =
      first.unit_normal_xyz.dot(second.unit_normal_xyz);
  gram(1, 0) = gram(0, 1);
  gram(1, 1) = 1.0;
  const Vec2 rhs(
      first.unit_normal_xyz.dot(first.origin_xyz - reference),
      second.unit_normal_xyz.dot(second.origin_xyz - reference));
  const Vec2 coefficients = gram.inverse() * rhs;
  return OperationResult<IntersectionLine>::ok(
      {reference +
           coefficients[0] * first.unit_normal_xyz +
           coefficients[1] * second.unit_normal_xyz,
       unit});
}

ROCKBLOCKS_INLINE std::optional<std::pair<double, double>>
clip_line_to_polygon_2d(
    const Vec2& point,
    const Vec2& direction,
    std::span<const Vec2> polygon,
    double epsilon) {
  return geometry_detail::clip_line_to_convex_polygon_2d(
      point,
      direction,
      polygon,
      epsilon);
}

ROCKBLOCKS_INLINE int point_in_polygon_2d(
    const Vec2& point,
    std::span<const Vec2> polygon) {
  return predicates::point_in_polygon_exact(point, polygon);
}

ROCKBLOCKS_INLINE OperationResult<SurfaceIntersectionSet>
intersect_surfaces(
    const CuttingSurface& first,
    const CuttingSurface& second,
    std::string model_revision,
    const ToleranceConfig& tolerances = {},
    const Capabilities& capabilities = {}) {
  return GeometryBackend(tolerances, capabilities).intersect_surface_pair(
      first,
      second,
      std::move(model_revision));
}

ROCKBLOCKS_INLINE OperationResult<SurfaceIntersectionSet>
GeometryBackend::intersect_surface_pair(
    const CuttingSurface& first,
    const CuttingSurface& second,
    std::string model_revision) const {
  const double epsilon = tolerances_.position_residual_m;
  const double angle_epsilon = tolerances_.angle_rad;
  if (std::holds_alternative<EllipseRegion>(first.region) ||
      std::holds_alternative<EllipseRegion>(second.region)) {
    return OperationResult<SurfaceIntersectionSet>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "geometry.backend.python.intersect_surface_pair",
            "Analytic ellipse regions are unsupported in P0")});
  }
  const PolygonRegion& first_region =
      std::get<PolygonRegion>(first.region);
  const PolygonRegion& second_region =
      std::get<PolygonRegion>(second.region);
  if ((!first_region.hole_loops_uv.empty() ||
       !second_region.hole_loops_uv.empty()) &&
      !capabilities_.faces_with_holes) {
    return OperationResult<SurfaceIntersectionSet>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "geometry.backend.python.intersect_surface_pair",
            "Faces with holes are unsupported in P0")});
  }

  const Plane first_plane = geometry_detail::surface_plane(first);
  const Plane second_plane = geometry_detail::surface_plane(second);
  const auto relation_result = classify_planes(first_plane, second_plane);
  if (!relation_result.succeeded()) {
    return OperationResult<SurfaceIntersectionSet>::fail(
        relation_result.status,
        relation_result.diagnostics);
  }
  const PlaneRelation relation = *relation_result.value;
  if (relation == PlaneRelation::ParallelDisjoint) {
    return OperationResult<SurfaceIntersectionSet>::ok(
        SurfaceIntersectionSet({}, {}, {}, model_revision));
  }
  if (relation == PlaneRelation::Coplanar) {
    const LocalFrame& first_frame = first_region.frame;
    const std::vector<Vec3> second_global =
        geometry_detail::polygon_global_vertices(second_region);
    std::vector<Vec2> second_local;
    second_local.reserve(second_global.size());
    for (const Vec3& point : second_global) {
      second_local.push_back(project_to_uv(first_frame, point));
    }
    const std::vector<Vec2> intersection =
        geometry_detail::convex_polygon_intersection(
            first_region.outer_loop_uv,
            second_local,
            epsilon);
    if (intersection.size() < 3 ||
        std::abs(polygon_signed_area_2d(intersection)) <= epsilon * epsilon) {
      if (!capabilities_.coplanar_overlaps) {
        return OperationResult<SurfaceIntersectionSet>::fail(
            OperationStatus::Unsupported,
            {geometry_detail::diagnostic(
                "UNSUPPORTED_COPLANAR_OVERLAP",
                "geometry.backend.python.intersect_surface_pair",
                "Coplanar contact or overlap is unsupported in P0")});
      }
      return OperationResult<SurfaceIntersectionSet>::ok(
          SurfaceIntersectionSet({}, {}, {}, model_revision));
    }
    if (!capabilities_.coplanar_overlaps) {
      return OperationResult<SurfaceIntersectionSet>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_COPLANAR_OVERLAP",
              "geometry.backend.python.intersect_surface_pair",
              "Coplanar contact or overlap is unsupported in P0")});
    }
    PolygonRegion overlap(
        first_frame,
        intersection);
    return OperationResult<SurfaceIntersectionSet>::ok(
        SurfaceIntersectionSet(
            {},
            {},
            {CoplanarOverlap(
                {first.surface_id, second.surface_id},
                std::move(overlap))},
            model_revision));
  }

  const Vec3 direction =
      first_plane.unit_normal_xyz.cross(second_plane.unit_normal_xyz);
  const double direction_norm = direction.norm();
  if (direction_norm <= angle_epsilon) {
    return OperationResult<SurfaceIntersectionSet>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_surface_pair",
            "Intersection line direction is uncertain")});
  }
  const Vec3 unit_direction = direction / direction_norm;
  const Vec3 reference =
      0.5 * (first_plane.origin_xyz + second_plane.origin_xyz);
  Eigen::Matrix2d gram;
  gram(0, 0) = 1.0;
  gram(0, 1) = first_plane.unit_normal_xyz.dot(
      second_plane.unit_normal_xyz);
  gram(1, 0) = gram(0, 1);
  gram(1, 1) = 1.0;
  const Vec2 rhs(
      first_plane.unit_normal_xyz.dot(
          first_plane.origin_xyz - reference),
      second_plane.unit_normal_xyz.dot(
          second_plane.origin_xyz - reference));
  if (std::abs(gram.determinant()) <= angle_epsilon * angle_epsilon) {
    return OperationResult<SurfaceIntersectionSet>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_surface_pair",
            "Intersection line basis is uncertain")});
  }
  const Vec2 coefficients = gram.inverse() * rhs;
  const Vec3 line_point =
      reference +
      coefficients[0] * first_plane.unit_normal_xyz +
      coefficients[1] * second_plane.unit_normal_xyz;
  const double residual = std::max(
      std::abs(
          first_plane.unit_normal_xyz.dot(
              line_point - first_plane.origin_xyz)),
      std::abs(
          second_plane.unit_normal_xyz.dot(
              line_point - second_plane.origin_xyz)));
  if (residual > epsilon) {
    return OperationResult<SurfaceIntersectionSet>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_surface_pair",
            "Intersection line point residual exceeds P0 tolerance")});
  }

  std::vector<std::vector<std::pair<double, double>>> intervals_by_region;
  for (const PolygonRegion* region : {&first_region, &second_region}) {
    const Vec2 point_2d = project_to_uv(region->frame, line_point);
    const Vec2 direction_2d(
        unit_direction.dot(region->frame.basis_xyz.col(0)),
        unit_direction.dot(region->frame.basis_xyz.col(1)));
    auto intervals = geometry_detail::clip_line_to_region_2d(
        point_2d,
        direction_2d,
        *region,
        epsilon);
    if (!intervals.has_value()) {
      return OperationResult<SurfaceIntersectionSet>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INPUT_DEGENERATE_FACE",
              "geometry.backend.python.intersect_surface_pair",
              "Polygon triangulation failed during surface intersection",
              Severity::Error)});
    }
    intervals_by_region.push_back(std::move(*intervals));
  }
  const auto common = geometry_detail::intersect_intervals(
      intervals_by_region[0],
      intervals_by_region[1],
      epsilon);
  std::vector<IntersectionTrace> traces;
  std::vector<PointContact> contacts;
  for (const auto& [start_parameter, end_parameter] : common) {
    const double span = end_parameter - start_parameter;
    const Vec3 start = line_point + start_parameter * unit_direction;
    const Vec3 end = line_point + end_parameter * unit_direction;
    if (span > 10.0 * epsilon) {
      traces.emplace_back(
          -1,
          start,
          end,
          std::vector<SurfaceId>{first.surface_id, second.surface_id});
    } else if (std::abs(span) <= epsilon) {
      contacts.emplace_back(
          0.5 * (start + end),
          std::vector<SurfaceId>{first.surface_id, second.surface_id});
    } else {
      return OperationResult<SurfaceIntersectionSet>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "geometry.backend.python.intersect_surface_pair",
              "Intersection segment length lies in the uncertainty band")});
    }
  }
  return OperationResult<SurfaceIntersectionSet>::ok(
      SurfaceIntersectionSet(
          std::move(traces),
          std::move(contacts),
          {},
          model_revision));
}

ROCKBLOCKS_INLINE OperationResult<std::vector<IntersectionEvent>>
GeometryBackend::intersect_traces(
    const IntersectionTrace& first,
    const IntersectionTrace& second,
    const CuttingSurface& support) const {
  const double epsilon = tolerances_.position_residual_m;
  if (std::holds_alternative<EllipseRegion>(support.region)) {
    return OperationResult<std::vector<IntersectionEvent>>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "geometry.backend.python.intersect_traces",
            "Analytic support regions are unsupported in P0")});
  }
  const LocalFrame& frame = std::get<PolygonRegion>(support.region).frame;
  const Vec2 first_start(0.0, 0.0);
  const Vec2 first_end =
      project_to_uv(frame, first.end_xyz) -
      project_to_uv(frame, first.start_xyz);
  const Vec2 second_start =
      project_to_uv(frame, second.start_xyz) -
      project_to_uv(frame, first.start_xyz);
  const Vec2 second_end =
      project_to_uv(frame, second.end_xyz) -
      project_to_uv(frame, first.start_xyz);
  const Vec2 first_direction = first_end - first_start;
  const Vec2 second_direction = second_end - second_start;
  const double first_length = first_direction.norm();
  const double second_length = second_direction.norm();
  if (first_length <= epsilon || second_length <= epsilon) {
    return OperationResult<std::vector<IntersectionEvent>>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_traces",
            "Trace direction is numerically degenerate")});
  }
  const Vec2 first_unit = first_direction / first_length;
  const Vec2 second_unit = second_direction / second_length;
  const double unit_denominator =
      geometry_detail::cross_2d(first_unit, second_unit);
  const double denominator =
      geometry_detail::cross_2d(first_direction, second_direction);
  std::vector<SurfaceId> combined;
  for (SurfaceId id : first.surface_ids) {
    combined.push_back(id);
  }
  for (SurfaceId id : second.surface_ids) {
    if (std::find(combined.begin(), combined.end(), id) == combined.end()) {
      combined.push_back(id);
    }
  }
  if (std::abs(unit_denominator) <= 1.0e-2 * tolerances_.angle_rad) {
    const double first_distance = std::abs(geometry_detail::cross_2d(
        first_unit,
        second_start - first_start));
    const double second_distance = std::abs(geometry_detail::cross_2d(
        first_unit,
        second_end - first_start));
    if (std::min(first_distance, second_distance) > 10.0 * epsilon) {
      return OperationResult<std::vector<IntersectionEvent>>::ok({});
    }
    if (std::max(first_distance, second_distance) > epsilon) {
      return OperationResult<std::vector<IntersectionEvent>>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "geometry.backend.python.intersect_traces",
              "Collinear trace separation is uncertain")});
    }
    const double second_parameter_start =
        (second_start - first_start).dot(first_direction) /
        std::max(first_direction.squaredNorm(), 1.0e-30);
    const double second_parameter_end =
        (second_end - first_start).dot(first_direction) /
        std::max(first_direction.squaredNorm(), 1.0e-30);
    const double start =
        std::max(0.0, std::min(second_parameter_start, second_parameter_end));
    const double end =
        std::min(1.0, std::max(second_parameter_start, second_parameter_end));
    const double overlap = (end - start) * first_length;
    if (overlap < -10.0 * epsilon) {
      return OperationResult<std::vector<IntersectionEvent>>::ok({});
    }
    if (overlap < -epsilon || overlap > epsilon) {
      return OperationResult<std::vector<IntersectionEvent>>::fail(
          overlap > epsilon ? OperationStatus::Unsupported
                            : OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              overlap > epsilon ? "UNSUPPORTED_MULTI_SURFACE_EVENT"
                                : "UNCERTAIN_GEOMETRIC_PREDICATE",
              "geometry.backend.python.intersect_traces",
              overlap > epsilon
                  ? "Collinear trace overlap is unsupported in P0"
                  : "Collinear trace endpoint gap is uncertain")});
    }
    const double midpoint = 0.5 * (start + end);
    const Vec3 point =
        first.start_xyz + midpoint * (first.end_xyz - first.start_xyz);
    return OperationResult<std::vector<IntersectionEvent>>::ok(
        {IntersectionEvent(
            point,
            combined,
            {first.trace_id, second.trace_id})});
  }
  if (std::abs(unit_denominator) <= tolerances_.angle_rad) {
    return OperationResult<std::vector<IntersectionEvent>>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_traces",
            "Trace directions are in the angular uncertainty band")});
  }
  const Vec2 offset = second_start - first_start;
  const double first_parameter =
      geometry_detail::cross_2d(offset, second_direction) / denominator;
  const double second_parameter =
      geometry_detail::cross_2d(offset, first_direction) / denominator;
  const double first_overshoot =
      std::max({0.0, -first_parameter, first_parameter - 1.0}) *
      first_length;
  const double second_overshoot =
      std::max({0.0, -second_parameter, second_parameter - 1.0}) *
      second_length;
  const double overshoot = std::max(first_overshoot, second_overshoot);
  if (overshoot > 10.0 * epsilon) {
    return OperationResult<std::vector<IntersectionEvent>>::ok({});
  }
  if (overshoot > epsilon) {
    return OperationResult<std::vector<IntersectionEvent>>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_traces",
            "Trace endpoint intersection falls in the uncertainty band")});
  }
  const double clamped = std::clamp(first_parameter, 0.0, 1.0);
  const Vec2 point_2d = first_start + clamped * first_direction;
  const Vec3 point =
      first.start_xyz +
      point_2d[0] * frame.basis_xyz.col(0) +
      point_2d[1] * frame.basis_xyz.col(1);
  const double residual = std::max(
      {std::abs((point - frame.origin_xyz).dot(frame.basis_xyz.col(2))),
       geometry_detail::point_segment_distance(
           point, first.start_xyz, first.end_xyz),
       geometry_detail::point_segment_distance(
           point, second.start_xyz, second.end_xyz)});
  if (residual > epsilon) {
    return OperationResult<std::vector<IntersectionEvent>>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.intersect_traces",
            "Trace intersection point violates 3D segment or support-plane residual")});
  }
  return OperationResult<std::vector<IntersectionEvent>>::ok(
      {IntersectionEvent(
          point,
          combined,
          {first.trace_id, second.trace_id})});
}

ROCKBLOCKS_INLINE OperationResult<Vec3> GeometryBackend::solve_three_planes(
    const std::array<Plane, 3>& planes) const {
  Mat3 normals;
  Vec3 rhs;
  for (Eigen::Index index = 0; index < 3; ++index) {
    normals.row(index) = planes[index].unit_normal_xyz.transpose();
    rhs[index] = planes[index].unit_normal_xyz.dot(
        planes[index].origin_xyz);
  }
  if (std::abs(normals.determinant()) <=
      tolerances_.angle_rad *
          normals.row(0).norm() *
          normals.row(1).norm() *
          normals.row(2).norm()) {
    return OperationResult<Vec3>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.solve_three_planes",
            "Three-plane system is numerically degenerate")});
  }
  const Vec3 point = normals.inverse() * rhs;
  double residual = 0.0;
  for (std::size_t index = 0; index < planes.size(); ++index) {
    residual = std::max(
        residual,
        std::abs(
            planes[index].unit_normal_xyz.dot(
                point - planes[index].origin_xyz)));
  }
  if (residual > tolerances_.position_residual_m) {
    return OperationResult<Vec3>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.solve_three_planes",
            "Three-plane point residual exceeds tolerance")});
  }
  return OperationResult<Vec3>::ok(point);
}

ROCKBLOCKS_INLINE OperationResult<int> GeometryBackend::point_in_surface(
    const Vec3& point_xyz,
    const SurfaceRegion& surface) const {
  if (std::holds_alternative<EllipseRegion>(surface)) {
    return OperationResult<int>::fail(
        OperationStatus::Unsupported,
        {geometry_detail::diagnostic(
            "UNSUPPORTED_GEOMETRY",
            "geometry.backend.python.point_in_surface",
            "Analytic ellipse regions are unsupported in P0")});
  }
  const PolygonRegion& region = std::get<PolygonRegion>(surface);
  const int exact_plane_sign = predicates::plane_sign_exact(
      point_xyz,
      region.frame.origin_xyz,
      region.frame.basis_xyz.col(2));
  const double plane_distance =
      std::abs((point_xyz - region.frame.origin_xyz)
                   .dot(region.frame.basis_xyz.col(2)));
  if (exact_plane_sign != 0) {
    if (plane_distance > 10.0 * tolerances_.position_residual_m) {
      return OperationResult<int>::ok(-1);
    }
    if (plane_distance > tolerances_.position_residual_m) {
      return OperationResult<int>::fail(
          OperationStatus::Uncertain,
          {geometry_detail::diagnostic(
              "UNCERTAIN_GEOMETRIC_PREDICATE",
              "geometry.backend.python.point_in_surface",
              "Point is in the support-plane uncertainty band")});
    }
  }
  const Vec2 point_uv = project_to_uv(region.frame, point_xyz);
  double minimum_distance =
      std::numeric_limits<double>::infinity();
  const auto update_loop_distance =
      [&](const std::vector<Vec2>& loop) {
        for (std::size_t index = 0; index < loop.size(); ++index) {
          const Vec2 segment =
              loop[(index + 1) % loop.size()] - loop[index];
          const double length_squared = segment.squaredNorm();
          double parameter = 0.0;
          if (length_squared != 0.0) {
            parameter = std::clamp(
                (point_uv - loop[index]).dot(segment) /
                    length_squared,
                0.0,
                1.0);
          }
          minimum_distance = std::min(
              minimum_distance,
              (point_uv -
               (loop[index] + parameter * segment))
                  .norm());
        }
      };
  update_loop_distance(region.outer_loop_uv);
  for (const std::vector<Vec2>& hole : region.hole_loops_uv) {
    update_loop_distance(hole);
  }
  if (minimum_distance <= tolerances_.position_residual_m) {
    return OperationResult<int>::ok(0);
  }
  if (minimum_distance <=
      10.0 * tolerances_.position_residual_m) {
    return OperationResult<int>::fail(
        OperationStatus::Uncertain,
        {geometry_detail::diagnostic(
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "geometry.backend.python.point_in_surface",
            "Point is in the surface-edge uncertainty band")});
  }
  const int outer = predicates::point_in_polygon_exact(
      point_uv,
      region.outer_loop_uv);
  if (outer < 0) {
    return OperationResult<int>::ok(-1);
  }
  if (outer == 0) {
    return OperationResult<int>::ok(0);
  }
  for (const std::vector<Vec2>& hole : region.hole_loops_uv) {
    const int location =
        predicates::point_in_polygon_exact(point_uv, hole);
    if (location == 0) {
      return OperationResult<int>::ok(0);
    }
    if (location > 0) {
      return OperationResult<int>::ok(-1);
    }
  }
  return OperationResult<int>::ok(1);
}

}  // namespace rockblocks

