#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <map>
#include <numeric>
#include <set>
#include <string>
#include <tuple>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>

namespace rockblocks {

namespace coplanar_detail {

using Segment = std::pair<Vec2, Vec2>;

ROCKBLOCKS_INLINE Vec2 snap_point(const Vec2& point, double epsilon) {
  const double scale = std::max(1.0, point.cwiseAbs().maxCoeff());
  const double quantum = std::max(epsilon, 1.0e-12 * scale);
  return (point / quantum).array().round().matrix() * quantum;
}

ROCKBLOCKS_INLINE std::array<double, 2> point_key(
    const Vec2& point,
    double epsilon) {
  const Vec2 snapped = snap_point(point, epsilon);
  return {snapped[0], snapped[1]};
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

ROCKBLOCKS_INLINE std::vector<Vec2> segment_intersection(
    const Vec2& first_start,
    const Vec2& first_end,
    const Vec2& second_start,
    const Vec2& second_end,
    double epsilon) {
  const Vec2 first_delta = first_end - first_start;
  const Vec2 second_delta = second_end - second_start;
  const double denominator =
      geometry_detail::cross_2d(first_delta, second_delta);
  const Vec2 offset = second_start - first_start;
  if (std::abs(denominator) <= epsilon) {
    std::vector<Vec2> points;
    for (const Vec2& point : {second_start, second_end}) {
      if (point_segment_distance(
              point,
              first_start,
              first_end) <= epsilon) {
        points.push_back(point);
      }
    }
    for (const Vec2& point : {first_start, first_end}) {
      if (point_segment_distance(
              point,
              second_start,
              second_end) <= epsilon) {
        points.push_back(point);
      }
    }
    return points;
  }
  const double first_parameter =
      geometry_detail::cross_2d(offset, second_delta) /
      denominator;
  const double second_parameter =
      geometry_detail::cross_2d(offset, first_delta) /
      denominator;
  if (-epsilon <= first_parameter &&
      first_parameter <= 1.0 + epsilon &&
      -epsilon <= second_parameter &&
      second_parameter <= 1.0 + epsilon) {
    return {first_start + first_parameter * first_delta};
  }
  return {};
}

ROCKBLOCKS_INLINE std::vector<Segment> polygon_segments(
    const std::vector<std::vector<Vec2>>& polygons,
    double epsilon) {
  std::vector<Segment> raw;
  for (const std::vector<Vec2>& polygon : polygons) {
    for (std::size_t index = 0; index < polygon.size(); ++index) {
      raw.emplace_back(
          polygon[index],
          polygon[(index + 1) % polygon.size()]);
    }
  }
  std::vector<std::vector<Vec2>> split_points(raw.size());
  for (std::size_t index = 0; index < raw.size(); ++index) {
    split_points[index].push_back(raw[index].first);
    split_points[index].push_back(raw[index].second);
  }
  for (std::size_t first = 0; first < raw.size(); ++first) {
    for (std::size_t second = first + 1; second < raw.size();
         ++second) {
      const std::vector<Vec2> intersections = segment_intersection(
          raw[first].first,
          raw[first].second,
          raw[second].first,
          raw[second].second,
          epsilon);
      split_points[first].insert(
          split_points[first].end(),
          intersections.begin(),
          intersections.end());
      split_points[second].insert(
          split_points[second].end(),
          intersections.begin(),
          intersections.end());
    }
  }
  std::vector<Segment> result;
  for (std::size_t index = 0; index < raw.size(); ++index) {
    const Vec2 delta = raw[index].second - raw[index].first;
    const double length = delta.norm();
    if (length <= epsilon) {
      continue;
    }
    const Vec2 unit = delta / length;
    std::vector<std::pair<double, Vec2>> parameterized;
    for (const Vec2& point : split_points[index]) {
      const double parameter =
          (point - raw[index].first).dot(unit);
      const Vec2 snapped =
          snap_point(
              raw[index].first + parameter * unit,
              epsilon);
      parameterized.emplace_back(
          (snapped - raw[index].first).dot(unit),
          snapped);
    }
    std::sort(
        parameterized.begin(),
        parameterized.end(),
        [](const auto& first, const auto& second) {
          return std::tie(
                     first.first,
                     first.second[0],
                     first.second[1]) <
                 std::tie(
                     second.first,
                     second.second[0],
                     second.second[1]);
        });
    std::vector<Vec2> unique;
    for (const auto& [parameter, point] : parameterized) {
      static_cast<void>(parameter);
      if (unique.empty() ||
          (point - unique.back()).norm() > epsilon) {
        unique.push_back(point);
      }
    }
    for (std::size_t point = 1; point < unique.size(); ++point) {
      if ((unique[point] - unique[point - 1]).norm() > epsilon &&
          point_key(unique[point - 1], epsilon) !=
              point_key(unique[point], epsilon)) {
        result.emplace_back(
            unique[point - 1],
            unique[point]);
      }
    }
  }
  return result;
}

ROCKBLOCKS_INLINE bool point_in_polygon(
    const Vec2& point,
    const std::vector<Vec2>& polygon) {
  return predicates::point_in_polygon_exact(point, polygon) >= 0;
}

ROCKBLOCKS_INLINE std::size_t coverage_count(
    const Vec2& point,
    const std::vector<std::vector<Vec2>>& polygons) {
  std::size_t count = 0;
  for (const std::vector<Vec2>& polygon : polygons) {
    if (point_in_polygon(point, polygon)) {
      ++count;
    }
  }
  return count;
}

ROCKBLOCKS_INLINE std::vector<Segment> boundary_segments(
    const std::vector<std::vector<Vec2>>& polygons,
    double epsilon) {
  const std::vector<Segment> segments =
      polygon_segments(polygons, epsilon);
  std::map<
      std::pair<std::array<double, 2>, std::array<double, 2>>,
      Segment>
      unique;
  for (const Segment& segment : segments) {
    auto start = point_key(segment.first, epsilon);
    auto end = point_key(segment.second, epsilon);
    if (end < start) {
      std::swap(start, end);
    }
    unique[{start, end}] = {
        snap_point(segment.first, epsilon),
        snap_point(segment.second, epsilon)};
  }
  const double offset = std::max(10.0 * epsilon, 1.0e-10);
  std::vector<Segment> boundary;
  for (const auto& [key, segment] : unique) {
    static_cast<void>(key);
    const Vec2 delta = segment.second - segment.first;
    const double length = delta.norm();
    if (length <= epsilon) {
      continue;
    }
    const Vec2 normal(-delta[1] / length, delta[0] / length);
    const Vec2 midpoint =
        0.5 * (segment.first + segment.second);
    const std::size_t left =
        coverage_count(midpoint + offset * normal, polygons);
    const std::size_t right =
        coverage_count(midpoint - offset * normal, polygons);
    if ((left == 0 && right > 0) ||
        (right == 0 && left > 0)) {
      boundary.push_back(segment);
    }
  }
  return boundary;
}

ROCKBLOCKS_INLINE std::vector<Vec2> remove_collinear(
    std::vector<Vec2> polygon,
    double epsilon) {
  bool changed = true;
  while (changed && polygon.size() > 3) {
    changed = false;
    for (std::size_t index = 0; index < polygon.size(); ++index) {
      const Vec2 previous =
          polygon[(index + polygon.size() - 1) % polygon.size()];
      const Vec2 current = polygon[index];
      const Vec2 following =
          polygon[(index + 1) % polygon.size()];
      if (std::abs(
              geometry_detail::cross_2d(
                  current - previous,
                  following - current)) <=
          epsilon * epsilon) {
        polygon.erase(
            polygon.begin() + static_cast<std::ptrdiff_t>(index));
        changed = true;
        break;
      }
    }
  }
  return polygon;
}

ROCKBLOCKS_INLINE std::vector<std::vector<Vec2>> trace_cycles(
    const std::vector<Segment>& segments,
    double epsilon) {
  std::map<
      std::array<double, 2>,
      std::vector<Segment>>
      adjacency;
  for (const Segment& segment : segments) {
    adjacency[point_key(segment.first, epsilon)].push_back(segment);
    adjacency[point_key(segment.second, epsilon)].emplace_back(
        segment.second,
        segment.first);
  }
  std::set<std::pair<std::array<double, 2>, std::array<double, 2>>>
      used;
  std::vector<std::vector<Vec2>> cycles;
  for (const auto& [start_key, outgoing] : adjacency) {
    std::vector<Segment> ordered = outgoing;
    std::sort(
        ordered.begin(),
        ordered.end(),
        [](const Segment& first, const Segment& second) {
          return std::atan2(
                     (first.second - first.first)[1],
                     (first.second - first.first)[0]) <
                 std::atan2(
                     (second.second - second.first)[1],
                     (second.second - second.first)[0]);
        });
    for (const Segment& first_edge : ordered) {
      const auto first_key =
          point_key(first_edge.first, epsilon);
      const auto second_key =
          point_key(first_edge.second, epsilon);
      if (used.contains({first_key, second_key}) ||
          used.contains({second_key, first_key})) {
        continue;
      }
      std::vector<Vec2> cycle{first_edge.first};
      Vec2 current = first_edge.second;
      used.insert({first_key, second_key});
      while ((current - cycle.front()).norm() > epsilon) {
        cycle.push_back(current);
        const Vec2 incoming =
            cycle[cycle.size() - 1] -
            cycle[cycle.size() - 2];
        std::vector<std::tuple<double, Segment>> candidates;
        for (const Segment& candidate :
             adjacency[point_key(current, epsilon)]) {
          const auto candidate_first =
              point_key(candidate.first, epsilon);
          const auto candidate_second =
              point_key(candidate.second, epsilon);
          if (used.contains({candidate_first, candidate_second}) ||
              used.contains({candidate_second, candidate_first})) {
            continue;
          }
          const Vec2 outgoing_direction =
              candidate.second - candidate.first;
          const double angle = std::atan2(
              geometry_detail::cross_2d(
                  incoming,
                  outgoing_direction),
              incoming.dot(outgoing_direction));
          candidates.emplace_back(angle, candidate);
        }
        if (candidates.empty()) {
          break;
        }
        const Segment candidate =
            std::get<1>(*std::max_element(
                candidates.begin(),
                candidates.end(),
                [](const auto& left, const auto& right) {
                  return std::get<0>(left) < std::get<0>(right);
                }));
        used.insert(
            {point_key(candidate.first, epsilon),
             point_key(candidate.second, epsilon)});
        current = candidate.second;
      }
      const std::vector<Vec2> cleaned =
          remove_collinear(cycle, epsilon);
      if (cleaned.size() >= 3) {
        cycles.push_back(cleaned);
      }
    }
  }
  return cycles;
}

}  // namespace coplanar_detail

ROCKBLOCKS_INLINE std::vector<Vec2> convex_polygon_intersection(
    const std::vector<Vec2>& first,
    const std::vector<Vec2>& second,
    double epsilon) {
  return geometry_detail::convex_polygon_intersection(
      first,
      second,
      epsilon);
}

ROCKBLOCKS_INLINE std::vector<Vec2> polygon_in_frame(
    const PolygonRegion& region,
    const LocalFrame& target_frame) {
  std::vector<Vec2> result;
  result.reserve(region.outer_loop_uv.size());
  for (const Vec2& point : region.outer_loop_uv) {
    result.push_back(
        project_to_uv(
            target_frame,
            unproject_from_uv(region.frame, point)));
  }
  return result;
}

ROCKBLOCKS_INLINE OperationResult<std::vector<CuttingSurface>>
overlay_coplanar_surfaces(
    const std::vector<CuttingSurface>& surfaces,
    const GeometryBackend& backend,
    double epsilon) {
  if (surfaces.size() < 2) {
    return OperationResult<std::vector<CuttingSurface>>::ok(surfaces);
  }
  std::vector<std::vector<std::size_t>> groups;
  std::vector<CuttingSurface> non_polygon;
  for (std::size_t index = 0; index < surfaces.size(); ++index) {
    if (!std::holds_alternative<PolygonRegion>(surfaces[index].region)) {
      non_polygon.push_back(surfaces[index]);
      continue;
    }
    bool placed = false;
    for (std::vector<std::size_t>& group : groups) {
      const Plane first = geometry_detail::surface_plane(surfaces[index]);
      const Plane second =
          geometry_detail::surface_plane(surfaces[group.front()]);
      const auto relation = backend.classify_planes(first, second);
      if (relation.succeeded() &&
          relation.value == PlaneRelation::Coplanar) {
        group.push_back(index);
        placed = true;
        break;
      }
    }
    if (!placed) {
      groups.push_back({index});
    }
  }

  std::vector<CuttingSurface> output = non_polygon;
  std::int64_t next_surface_id = -1;
  for (const CuttingSurface& surface : surfaces) {
    next_surface_id = std::max(next_surface_id, surface.surface_id);
  }
  ++next_surface_id;

  for (const std::vector<std::size_t>& group : groups) {
    if (group.size() == 1) {
      output.push_back(surfaces[group.front()]);
      continue;
    }
    const PolygonRegion& first_region =
        std::get<PolygonRegion>(surfaces[group.front()].region);
    const LocalFrame common_frame = first_region.frame;
    std::vector<std::vector<Vec2>> polygons;
    for (std::size_t index : group) {
      polygons.push_back(polygon_in_frame(
          std::get<PolygonRegion>(surfaces[index].region),
          common_frame));
    }
    bool changed = false;
    bool emitted_contained = false;
    for (std::size_t first = 0; first < polygons.size(); ++first) {
      for (std::size_t second = first + 1; second < polygons.size();
           ++second) {
        const std::vector<Vec2> intersection =
            convex_polygon_intersection(
                polygons[first],
                polygons[second],
                epsilon);
        const double area =
            std::abs(polygon_signed_area_2d(intersection));
        if (area > epsilon * epsilon) {
          changed = true;
        }
      }
    }
    if (!changed) {
      for (std::size_t index : group) {
        output.push_back(surfaces[index]);
      }
      continue;
    }

    const std::vector<coplanar_detail::Segment> boundary =
        coplanar_detail::boundary_segments(polygons, epsilon);
    std::vector<std::vector<Vec2>> cycles =
        coplanar_detail::trace_cycles(boundary, epsilon);
    if (!cycles.empty()) {
      bool area_overlap_needed = false;
      for (std::size_t first = 0; first < polygons.size(); ++first) {
        for (std::size_t second = first + 1;
             second < polygons.size();
             ++second) {
          const std::vector<Vec2> intersection =
              convex_polygon_intersection(
                  polygons[first],
                  polygons[second],
                  epsilon);
          if (std::abs(polygon_signed_area_2d(intersection)) >
              epsilon * epsilon) {
            area_overlap_needed = true;
          }
        }
      }
      bool emitted = false;
      for (const std::vector<Vec2>& cycle : cycles) {
        const std::vector<Vec2> normalized =
            geometry_detail::normalize_ccw(cycle);
        if (!area_overlap_needed) {
          std::set<SourceId> source_ids;
          std::set<BoundaryRole> boundary_roles;
          const Vec2 centroid =
              std::accumulate(
                  normalized.begin(),
                  normalized.end(),
                  Vec2::Zero().eval(),
                  [](const Vec2& sum, const Vec2& point) {
                    return sum + point;
                  }) /
              static_cast<double>(normalized.size());
          for (std::size_t index = 0; index < polygons.size(); ++index) {
            if (coplanar_detail::point_in_polygon(
                    centroid,
                    polygons[index])) {
              const CuttingSurface& surface = surfaces[group[index]];
              source_ids.insert(
                  surface.source.source_ids.begin(),
                  surface.source.source_ids.end());
              boundary_roles.insert(
                  surface.boundary_roles.begin(),
                  surface.boundary_roles.end());
            }
          }
          output.emplace_back(
              next_surface_id++,
              PolygonRegion(common_frame, normalized),
              SourceReference(
                  std::vector<SourceId>(
                      source_ids.begin(),
                      source_ids.end())),
              boundary_roles);
          emitted = true;
          continue;
        }
        const auto triangles =
            triangulate_polygon_2d(normalized);
        if (!triangles.has_value()) {
          continue;
        }
        for (const TriangleIndices& indices : *triangles) {
          const std::vector<Vec2> triangle{
              normalized[indices[0]],
              normalized[indices[1]],
              normalized[indices[2]]};
          const Vec2 centroid =
              (triangle[0] + triangle[1] + triangle[2]) / 3.0;
          std::set<SourceId> source_ids;
          std::set<BoundaryRole> boundary_roles;
          for (std::size_t index = 0; index < polygons.size(); ++index) {
            if (coplanar_detail::point_in_polygon(
                    centroid,
                    polygons[index])) {
              const CuttingSurface& surface = surfaces[group[index]];
              source_ids.insert(
                  surface.source.source_ids.begin(),
                  surface.source.source_ids.end());
              boundary_roles.insert(
                  surface.boundary_roles.begin(),
                  surface.boundary_roles.end());
            }
          }
          output.emplace_back(
              next_surface_id++,
              PolygonRegion(common_frame, triangle),
              SourceReference(
                  std::vector<SourceId>(
                      source_ids.begin(),
                      source_ids.end())),
              boundary_roles);
          emitted = true;
        }
      }
      if (emitted) {
        continue;
      }
    }

    for (std::size_t first = 0; first < polygons.size(); ++first) {
      bool contained = true;
      for (std::size_t second = 0; second < polygons.size(); ++second) {
        if (first == second) {
          continue;
        }
        const std::vector<Vec2> intersection =
            convex_polygon_intersection(
                polygons[first],
                polygons[second],
                epsilon);
        const double second_area =
            std::abs(polygon_signed_area_2d(polygons[second]));
        if (std::abs(
                std::abs(polygon_signed_area_2d(intersection)) -
                second_area) >
            epsilon * epsilon) {
          contained = false;
          break;
        }
      }
      if (!contained) {
        continue;
      }
      std::set<std::string> source_ids;
      std::set<BoundaryRole> boundary_roles;
      for (std::size_t index : group) {
        const CuttingSurface& surface = surfaces[index];
        source_ids.insert(
            surface.source.source_ids.begin(),
            surface.source.source_ids.end());
        boundary_roles.insert(
            surface.boundary_roles.begin(),
            surface.boundary_roles.end());
      }
      output.emplace_back(
          next_surface_id++,
          PolygonRegion(common_frame, polygons[first]),
          SourceReference(
              std::vector<SourceId>(source_ids.begin(), source_ids.end())),
          boundary_roles);
      emitted_contained = true;
      break;
    }
    if (emitted_contained) {
      continue;
    }
    for (std::size_t index : group) {
      if (std::none_of(
              output.begin(),
              output.end(),
              [&surfaces, index](const CuttingSurface& surface) {
                return surface.surface_id ==
                       surfaces[index].surface_id;
              })) {
        output.push_back(surfaces[index]);
      }
    }
  }
  return OperationResult<std::vector<CuttingSurface>>::ok(
      std::move(output));
}

}  // namespace rockblocks
