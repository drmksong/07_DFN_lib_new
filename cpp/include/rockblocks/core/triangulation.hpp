#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <limits>
#include <optional>
#include <span>
#include <tuple>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/exact_predicates.hpp>

namespace rockblocks {

using TriangleIndices = std::array<std::size_t, 3>;

ROCKBLOCKS_INLINE double polygon_signed_area_2d(
    std::span<const Vec2> points) {
  double twice_area = 0.0;
  for (std::size_t index = 0; index < points.size(); ++index) {
    const Vec2& first = points[index];
    const Vec2& second = points[(index + 1) % points.size()];
    twice_area += first[0] * second[1] - first[1] * second[0];
  }
  return 0.5 * twice_area;
}

namespace triangulation_detail {

ROCKBLOCKS_INLINE bool same_xy(const Vec2& first, const Vec2& second) {
  return first[0] == second[0] && first[1] == second[1];
}

ROCKBLOCKS_INLINE std::optional<std::vector<TriangleIndices>> ear_clip_indices(
    std::span<const Vec2> points,
    std::vector<std::size_t> loop_indices,
    std::optional<double> area_tol = std::nullopt,
    bool allow_bridge_duplicates = false) {
  if (loop_indices.size() < 3) {
    return std::nullopt;
  }
  if (loop_indices.size() == 3) {
    return std::vector<TriangleIndices>{
        {loop_indices[0], loop_indices[1], loop_indices[2]}};
  }

  const Vec2 anchor = points[loop_indices[0]];
  double scale = 1.0e-30;
  for (std::size_t index : loop_indices) {
    scale = std::max(
        scale,
        std::max(
            std::abs(points[index][0] - anchor[0]),
            std::abs(points[index][1] - anchor[1])));
  }
  const double tolerance =
      area_tol.value_or(1.0e-12 * scale * scale);

  std::vector<TriangleIndices> triangles;
  while (loop_indices.size() > 3) {
    bool ear_found = false;
    for (bool allow_collinear : {false, true}) {
      for (std::size_t position = 0; position < loop_indices.size();
           ++position) {
        const std::size_t previous_index =
            loop_indices[(position + loop_indices.size() - 1) %
                         loop_indices.size()];
        const std::size_t current_index = loop_indices[position];
        const std::size_t next_index =
            loop_indices[(position + 1) % loop_indices.size()];
        const Vec2& a = points[previous_index];
        const Vec2& b = points[current_index];
        const Vec2& c = points[next_index];
        const int turn = predicates::ccw_hybrid(a, b, c, tolerance);
        if ((allow_collinear && turn < 0) || (!allow_collinear && turn <= 0)) {
          continue;
        }

        bool contains_other = false;
        for (std::size_t other_index : loop_indices) {
          if (other_index == previous_index ||
              other_index == current_index ||
              other_index == next_index) {
            continue;
          }
          const Vec2& point = points[other_index];
          if (allow_bridge_duplicates &&
              (same_xy(point, a) || same_xy(point, b) || same_xy(point, c))) {
            continue;
          }
          if (predicates::ccw_exact(a, b, point) >= 0 &&
              predicates::ccw_exact(b, c, point) >= 0 &&
              predicates::ccw_exact(c, a, point) >= 0) {
            contains_other = true;
            break;
          }
        }
        if (contains_other) {
          continue;
        }

        triangles.push_back(
            {previous_index, current_index, next_index});
        loop_indices.erase(
            loop_indices.begin() + static_cast<std::ptrdiff_t>(position));
        ear_found = true;
        break;
      }
      if (ear_found) {
        break;
      }
    }
    if (!ear_found) {
      return std::nullopt;
    }
  }
  triangles.push_back(
      {loop_indices[0], loop_indices[1], loop_indices[2]});
  return triangles;
}

struct BridgedPolygon {
  std::vector<Vec2> points;
  std::vector<std::size_t> original_indices;
  std::vector<std::size_t> loop_indices;
};

ROCKBLOCKS_INLINE std::optional<BridgedPolygon> bridge_holes_2d(
    std::span<const Vec2> outer_points,
    const std::vector<std::span<const Vec2>>& holes) {
  if (outer_points.size() < 3) {
    return std::nullopt;
  }

  BridgedPolygon bridged;
  bridged.points.assign(outer_points.begin(), outer_points.end());
  bridged.original_indices.resize(outer_points.size());
  for (std::size_t index = 0; index < outer_points.size(); ++index) {
    bridged.original_indices[index] = index;
  }
  if (polygon_signed_area_2d(outer_points) < 0.0) {
    std::reverse(bridged.points.begin(), bridged.points.end());
    std::reverse(
        bridged.original_indices.begin(),
        bridged.original_indices.end());
  }
  for (std::size_t index = 0; index < bridged.points.size(); ++index) {
    bridged.loop_indices.push_back(index);
  }

  std::vector<std::vector<std::size_t>> prepared_holes;
  std::size_t original_offset = outer_points.size();
  for (std::span<const Vec2> hole : holes) {
    if (hole.size() < 3) {
      return std::nullopt;
    }
    std::vector<Vec2> points(hole.begin(), hole.end());
    std::vector<std::size_t> original_indices(hole.size());
    for (std::size_t index = 0; index < hole.size(); ++index) {
      original_indices[index] = original_offset + index;
    }
    if (polygon_signed_area_2d(points) > 0.0) {
      std::reverse(points.begin(), points.end());
      std::reverse(original_indices.begin(), original_indices.end());
    }
    std::vector<std::size_t> indices;
    indices.reserve(points.size());
    for (std::size_t point_index = 0; point_index < points.size();
         ++point_index) {
      indices.push_back(bridged.points.size());
      bridged.points.push_back(points[point_index]);
      bridged.original_indices.push_back(
          original_indices[point_index]);
    }
    prepared_holes.push_back(std::move(indices));
    original_offset += hole.size();
  }

  const auto hole_max_key =
      [&bridged](const std::vector<std::size_t>& indices) {
        std::pair<double, double> best = {
            -std::numeric_limits<double>::infinity(),
            -std::numeric_limits<double>::infinity()};
        for (std::size_t index : indices) {
          const Vec2& point = bridged.points[index];
          best = std::max(best, std::pair{point[0], point[1]});
        }
        return best;
      };
  std::stable_sort(
      prepared_holes.begin(),
      prepared_holes.end(),
      [&hole_max_key](
          const std::vector<std::size_t>& first,
          const std::vector<std::size_t>& second) {
        return hole_max_key(first) > hole_max_key(second);
      });

  for (const std::vector<std::size_t>& hole_indices : prepared_holes) {
    std::size_t maximum_position = 0;
    for (std::size_t position = 1; position < hole_indices.size();
         ++position) {
      const Vec2& candidate = bridged.points[hole_indices[position]];
      const Vec2& current =
          bridged.points[hole_indices[maximum_position]];
      if (candidate[0] > current[0] ||
          (candidate[0] == current[0] && candidate[1] > current[1])) {
        maximum_position = position;
      }
    }
    const std::size_t maximum_index = hole_indices[maximum_position];
    const Vec2 maximum_point = bridged.points[maximum_index];
    const double maximum_x = maximum_point[0];
    const double maximum_y = maximum_point[1];

    double nearest_hit = std::numeric_limits<double>::infinity();
    std::size_t best_edge_position = bridged.loop_indices.size();
    double intersection_x = maximum_x;
    for (std::size_t edge_position = 0;
         edge_position < bridged.loop_indices.size();
         ++edge_position) {
      const std::size_t first_index =
          bridged.loop_indices[edge_position];
      const std::size_t second_index =
          bridged.loop_indices[(edge_position + 1) %
                               bridged.loop_indices.size()];
      const Vec2& first = bridged.points[first_index];
      const Vec2& second = bridged.points[second_index];
      const double first_x = first[0];
      const double first_y = first[1];
      const double second_x = second[0];
      const double second_y = second[1];

      if ((first_y > maximum_y) == (second_y > maximum_y) &&
          first_y != maximum_y && second_y != maximum_y) {
        continue;
      }
      if (first_y == second_y) {
        if (first_y != maximum_y) {
          continue;
        }
        double candidate_x = std::min(first_x, second_x);
        if (candidate_x < maximum_x) {
          candidate_x = std::max(first_x, second_x);
        }
        if (candidate_x >= maximum_x &&
            candidate_x - maximum_x < nearest_hit) {
          nearest_hit = candidate_x - maximum_x;
          best_edge_position = edge_position;
          intersection_x = candidate_x;
        }
        continue;
      }
      if ((first_y <= maximum_y && maximum_y < second_y) ||
          (second_y <= maximum_y && maximum_y < first_y)) {
        const double candidate_x =
            first_x +
            (maximum_y - first_y) * (second_x - first_x) /
                (second_y - first_y);
        if (candidate_x >= maximum_x - 1.0e-12 &&
            candidate_x - maximum_x < nearest_hit) {
          nearest_hit = candidate_x - maximum_x;
          best_edge_position = edge_position;
          intersection_x = candidate_x;
        }
      }
    }
    if (best_edge_position == bridged.loop_indices.size()) {
      return std::nullopt;
    }

    const std::size_t first_index =
        bridged.loop_indices[best_edge_position];
    const std::size_t second_index =
        bridged.loop_indices[(best_edge_position + 1) %
                             bridged.loop_indices.size()];
    const std::size_t visible_position =
        bridged.points[first_index][0] >= bridged.points[second_index][0]
            ? best_edge_position
            : (best_edge_position + 1) % bridged.loop_indices.size();
    std::size_t bridge_position = visible_position;
    const Vec2 intersection_point(intersection_x, maximum_y);
    std::vector<std::tuple<double, double, std::size_t>> reflex_candidates;
    const std::size_t visible_index =
        bridged.loop_indices[bridge_position];
    const Vec2 visible_point = bridged.points[visible_index];

    if (!same_xy(intersection_point, visible_point)) {
      Vec2 triangle_a = maximum_point;
      Vec2 triangle_b = intersection_point;
      Vec2 triangle_c = visible_point;
      const std::array<Vec2, 3> triangle{
          triangle_a, triangle_b, triangle_c};
      if (polygon_signed_area_2d(std::span<const Vec2>(triangle)) < 0.0) {
        std::swap(triangle_b, triangle_c);
      }
      for (std::size_t position = 0;
           position < bridged.loop_indices.size();
           ++position) {
        const std::size_t candidate_index =
            bridged.loop_indices[position];
        if (position == bridge_position) {
          continue;
        }
        const Vec2 candidate = bridged.points[candidate_index];
        if (same_xy(candidate, maximum_point) ||
            same_xy(candidate, visible_point)) {
          continue;
        }
        if (predicates::ccw_exact(
                triangle_a, triangle_b, candidate) >= 0 &&
            predicates::ccw_exact(
                triangle_b, triangle_c, candidate) >= 0 &&
            predicates::ccw_exact(
                triangle_c, triangle_a, candidate) >= 0) {
          const double dx = candidate[0] - maximum_x;
          const double dy = candidate[1] - maximum_y;
          const double distance_squared = dx * dx + dy * dy;
          if (distance_squared > 0.0) {
            reflex_candidates.emplace_back(
                std::abs(std::atan2(dy, dx)),
                distance_squared,
                position);
          }
        }
      }
    }
    if (!reflex_candidates.empty()) {
      std::sort(reflex_candidates.begin(), reflex_candidates.end());
      bridge_position = std::get<2>(reflex_candidates.front());
    }

    const auto is_visible = [&bridged, &maximum_point](
                                std::size_t candidate_position) {
      const Vec2 candidate =
          bridged.points[bridged.loop_indices[candidate_position]];
      if (same_xy(candidate, maximum_point)) {
        return false;
      }
      for (std::size_t edge_position = 0;
           edge_position < bridged.loop_indices.size();
           ++edge_position) {
        const std::size_t first_index =
            bridged.loop_indices[edge_position];
        const std::size_t second_index =
            bridged.loop_indices[(edge_position + 1) %
                                 bridged.loop_indices.size()];
        if (edge_position == candidate_position ||
            (edge_position + 1) % bridged.loop_indices.size() ==
                candidate_position) {
          continue;
        }
        const Vec2 first = bridged.points[first_index];
        const Vec2 second = bridged.points[second_index];
        if (same_xy(first, maximum_point) ||
            same_xy(second, maximum_point) ||
            same_xy(first, candidate) ||
            same_xy(second, candidate)) {
          continue;
        }
        if (predicates::segment_intersect_exact(
                maximum_point, candidate, first, second)) {
          return false;
        }
      }
      return true;
    };

    if (!is_visible(bridge_position)) {
      std::vector<std::size_t> visible_positions;
      for (std::size_t position = 0;
           position < bridged.loop_indices.size();
           ++position) {
        if (is_visible(position)) {
          visible_positions.push_back(position);
        }
      }
      if (visible_positions.empty()) {
        return std::nullopt;
      }
      std::sort(
          visible_positions.begin(),
          visible_positions.end(),
          [&bridged, &maximum_point](
              std::size_t first_position,
              std::size_t second_position) {
            const Vec2 first =
                bridged.points[bridged.loop_indices[first_position]];
            const Vec2 second =
                bridged.points[bridged.loop_indices[second_position]];
            const double first_distance = (first - maximum_point).squaredNorm();
            const double second_distance =
                (second - maximum_point).squaredNorm();
            return std::tie(first_distance, first_position) <
                   std::tie(second_distance, second_position);
          });
      bridge_position = visible_positions.front();
    }

    const std::size_t bridge_index =
        bridged.loop_indices[bridge_position];
    std::vector<std::size_t> rotated_hole(
        hole_indices.begin() +
            static_cast<std::ptrdiff_t>(maximum_position),
        hole_indices.end());
    rotated_hole.insert(
        rotated_hole.end(),
        hole_indices.begin(),
        hole_indices.begin() +
            static_cast<std::ptrdiff_t>(maximum_position));
    std::vector<std::size_t> splice = {bridge_index};
    splice.insert(splice.end(), rotated_hole.begin(), rotated_hole.end());
    splice.push_back(maximum_index);
    splice.push_back(bridge_index);
    bridged.loop_indices.insert(
        bridged.loop_indices.begin() +
            static_cast<std::ptrdiff_t>(bridge_position),
        splice.begin(),
        splice.end());
    bridged.loop_indices.erase(
        bridged.loop_indices.begin() +
            static_cast<std::ptrdiff_t>(bridge_position + splice.size()));
  }
  return bridged;
}

}  // namespace triangulation_detail

ROCKBLOCKS_INLINE std::optional<std::vector<TriangleIndices>>
triangulate_polygon_2d(
    std::span<const Vec2> points,
    std::optional<double> area_tol = std::nullopt) {
  if (points.size() < 3) {
    return std::nullopt;
  }
  if (points.size() == 3) {
    return std::vector<TriangleIndices>{{0, 1, 2}};
  }
  if (polygon_signed_area_2d(points) == 0.0) {
    return std::nullopt;
  }

  std::vector<Vec2> normalized(points.begin(), points.end());
  std::vector<std::size_t> original_indices(points.size());
  for (std::size_t index = 0; index < points.size(); ++index) {
    original_indices[index] = index;
  }
  if (polygon_signed_area_2d(normalized) < 0.0) {
    std::reverse(normalized.begin(), normalized.end());
    std::reverse(original_indices.begin(), original_indices.end());
  }
  std::vector<std::size_t> indices(points.size());
  for (std::size_t index = 0; index < indices.size(); ++index) {
    indices[index] = index;
  }
  const std::optional<std::vector<TriangleIndices>> triangles =
      triangulation_detail::ear_clip_indices(
      normalized,
      std::move(indices),
      area_tol);
  if (!triangles.has_value()) {
    return std::nullopt;
  }
  std::vector<TriangleIndices> mapped;
  mapped.reserve(triangles->size());
  for (const TriangleIndices& triangle : *triangles) {
    mapped.push_back(
        {original_indices[triangle[0]],
         original_indices[triangle[1]],
         original_indices[triangle[2]]});
  }
  return mapped;
}

ROCKBLOCKS_INLINE std::optional<std::vector<TriangleIndices>>
triangulate_polygon_with_holes_2d(
    std::span<const Vec2> outer_points,
    const std::vector<std::span<const Vec2>>& hole_loops,
    std::optional<double> area_tol = std::nullopt) {
  if (hole_loops.empty()) {
    return triangulate_polygon_2d(outer_points, area_tol);
  }
  std::optional<triangulation_detail::BridgedPolygon> bridged =
      triangulation_detail::bridge_holes_2d(outer_points, hole_loops);
  if (!bridged.has_value()) {
    return std::nullopt;
  }
  const std::optional<std::vector<TriangleIndices>> triangles =
      triangulation_detail::ear_clip_indices(
      bridged->points,
      bridged->loop_indices,
      area_tol,
      true);
  if (!triangles.has_value()) {
    return std::nullopt;
  }
  std::vector<TriangleIndices> mapped;
  mapped.reserve(triangles->size());
  for (const TriangleIndices& triangle : *triangles) {
    mapped.push_back(
        {bridged->original_indices[triangle[0]],
         bridged->original_indices[triangle[1]],
         bridged->original_indices[triangle[2]]});
  }
  return mapped;
}

ROCKBLOCKS_INLINE std::optional<std::vector<TriangleIndices>>
triangulate_polygon_with_holes_2d(
    std::span<const Vec2> outer_points,
    std::span<const std::vector<Vec2>> hole_loops,
    std::optional<double> area_tol = std::nullopt) {
  std::vector<std::span<const Vec2>> spans;
  spans.reserve(hole_loops.size());
  for (const std::vector<Vec2>& hole : hole_loops) {
    spans.emplace_back(hole);
  }
  return triangulate_polygon_with_holes_2d(
      outer_points,
      spans,
      area_tol);
}

}  // namespace rockblocks
