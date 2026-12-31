#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <cstddef>
#include <span>
#include <stdexcept>
#include <utility>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/math.hpp>

namespace rockblocks::predicates {

namespace detail {

constexpr std::size_t kExpansionCapacity = 64;

using ComponentBuffer = std::array<double, kExpansionCapacity>;

struct Expansion {
  ComponentBuffer components{};
  std::size_t size = 0;
};

ROCKBLOCKS_INLINE void require_finite(double value) {
  if (!std::isfinite(value)) {
    throw std::domain_error("Exact predicates require finite coordinates");
  }
}

ROCKBLOCKS_INLINE std::pair<double, double> two_sum(double a, double b) {
  const double x = a + b;
  const double b_virtual = x - a;
  const double a_virtual = x - b_virtual;
  const double b_roundoff = b - b_virtual;
  const double a_roundoff = a - a_virtual;
  return {x, a_roundoff + b_roundoff};
}

ROCKBLOCKS_INLINE std::pair<double, double> two_diff(double a, double b) {
  const double x = a - b;
  const double b_virtual = a - x;
  const double a_virtual = x + b_virtual;
  const double b_roundoff = b_virtual - b;
  const double a_roundoff = a - a_virtual;
  return {x, a_roundoff + b_roundoff};
}

ROCKBLOCKS_INLINE std::pair<double, double> two_prod(double a, double b) {
  const double x = a * b;
  return {x, std::fma(a, b, -x)};
}

ROCKBLOCKS_INLINE Expansion exact_difference(double a, double b) {
  require_finite(a);
  require_finite(b);
  const auto [x, y] = two_diff(a, b);
  if (!std::isfinite(x) || !std::isfinite(y)) {
    throw std::overflow_error("Exact floating-point difference overflowed");
  }
  Expansion result;
  if (y != 0.0) {
    result.components[result.size++] = y;
  }
  if (x != 0.0) {
    result.components[result.size++] = x;
  }
  return result;
}

ROCKBLOCKS_INLINE Expansion grow_expansion(
    const Expansion& expansion,
    double value) {
  Expansion result;
  double q = value;
  for (std::size_t index = 0; index < expansion.size; ++index) {
    auto [sum, roundoff] = two_sum(q, expansion.components[index]);
    q = sum;
    if (roundoff != 0.0) {
      if (result.size >= kExpansionCapacity) {
        throw std::overflow_error("Exact expansion capacity exceeded");
      }
      result.components[result.size++] = roundoff;
    }
  }
  if (q != 0.0 || result.size == 0) {
    if (result.size >= kExpansionCapacity) {
      throw std::overflow_error("Exact expansion capacity exceeded");
    }
    result.components[result.size++] = q;
  }
  return result;
}

ROCKBLOCKS_INLINE Expansion expansion_sum(
    const Expansion& first,
    const Expansion& second) {
  Expansion result = first;
  for (std::size_t index = 0; index < second.size; ++index) {
    result = grow_expansion(result, second.components[index]);
  }
  return result;
}

ROCKBLOCKS_INLINE Expansion expansion_product(
    const Expansion& first,
    const Expansion& second) {
  Expansion result;
  for (std::size_t first_index = 0; first_index < first.size; ++first_index) {
    for (std::size_t second_index = 0; second_index < second.size;
         ++second_index) {
      const auto [x, y] =
          two_prod(first.components[first_index], second.components[second_index]);
      if (!std::isfinite(x) || !std::isfinite(y)) {
        throw std::overflow_error("Exact floating-point product overflowed");
      }
      result = grow_expansion(result, y);
      result = grow_expansion(result, x);
    }
  }
  return result;
}

ROCKBLOCKS_INLINE int expansion_sign(const Expansion& expansion) {
  if (expansion.size == 0) {
    return 0;
  }
  const double last = expansion.components[expansion.size - 1];
  return last > 0.0 ? 1 : last < 0.0 ? -1 : 0;
}

ROCKBLOCKS_INLINE Expansion expansion_difference(
    const Expansion& first,
    const Expansion& second) {
  Expansion negated = second;
  for (std::size_t index = 0; index < negated.size; ++index) {
    negated.components[index] = -negated.components[index];
  }
  return expansion_sum(first, negated);
}

ROCKBLOCKS_INLINE Expansion orientation_value(
    const Vec2& a,
    const Vec2& b,
    const Vec2& c) {
  const Expansion ab_x = exact_difference(b[0], a[0]);
  const Expansion ab_y = exact_difference(b[1], a[1]);
  const Expansion ac_x = exact_difference(c[0], a[0]);
  const Expansion ac_y = exact_difference(c[1], a[1]);
  return expansion_difference(
      expansion_product(ab_x, ac_y),
      expansion_product(ab_y, ac_x));
}

}  // namespace detail

ROCKBLOCKS_INLINE int ccw_exact(
    const Vec2& a,
    const Vec2& b,
    const Vec2& c) {
  return detail::expansion_sign(detail::orientation_value(a, b, c));
}

ROCKBLOCKS_INLINE int ccw_hybrid(
    const Vec2& a,
    const Vec2& b,
    const Vec2& c,
    double epsilon) {
  if (!is_finite(a) || !is_finite(b) || !is_finite(c)) {
    return 0;
  }

  const double ab_x = b[0] - a[0];
  const double ab_y = b[1] - a[1];
  const double ac_x = c[0] - a[0];
  const double ac_y = c[1] - a[1];
  const double first_term = ab_x * ac_y;
  const double second_term = ab_y * ac_x;
  const double float_value = first_term - second_term;
  const double coordinate_scale = std::max(
      {1.0,
       std::abs(a[0]),
       std::abs(a[1]),
       std::abs(b[0]),
       std::abs(b[1]),
       std::abs(c[0]),
       std::abs(c[1])});
  const double cross_term_scale =
      std::max(std::abs(first_term) + std::abs(second_term), 1.0);
  const double error_bound =
      epsilon * cross_term_scale +
      32.0 * 2.220446049250313e-16 * coordinate_scale * coordinate_scale;
  if (std::abs(float_value) > error_bound) {
    return float_value > 0.0 ? 1 : -1;
  }
  return ccw_exact(a, b, c);
}

ROCKBLOCKS_INLINE bool point_on_segment_exact(
    const Vec2& a,
    const Vec2& b,
    const Vec2& point) {
  if (ccw_exact(a, b, point) != 0) {
    return false;
  }
  return std::min(a[0], b[0]) <= point[0] &&
         point[0] <= std::max(a[0], b[0]) &&
         std::min(a[1], b[1]) <= point[1] &&
         point[1] <= std::max(a[1], b[1]);
}

ROCKBLOCKS_INLINE bool segment_intersect_exact(
    const Vec2& a,
    const Vec2& b,
    const Vec2& c,
    const Vec2& d) {
  const int ab_c = ccw_exact(a, b, c);
  const int ab_d = ccw_exact(a, b, d);
  const int cd_a = ccw_exact(c, d, a);
  const int cd_b = ccw_exact(c, d, b);

  if (ab_c == 0 && point_on_segment_exact(a, b, c)) {
    return true;
  }
  if (ab_d == 0 && point_on_segment_exact(a, b, d)) {
    return true;
  }
  if (cd_a == 0 && point_on_segment_exact(c, d, a)) {
    return true;
  }
  if (cd_b == 0 && point_on_segment_exact(c, d, b)) {
    return true;
  }
  return ab_c * ab_d < 0 && cd_a * cd_b < 0;
}

ROCKBLOCKS_INLINE int point_in_polygon_exact(
    const Vec2& point,
    std::span<const Vec2> polygon) {
  if (polygon.size() < 3) {
    return -1;
  }

  bool inside = false;
  for (std::size_t index = 0; index < polygon.size(); ++index) {
    const Vec2& start = polygon[index];
    const Vec2& end = polygon[(index + 1) % polygon.size()];
    if (point_on_segment_exact(start, end, point)) {
      return 0;
    }

    const bool start_above = start[1] > point[1];
    const bool end_above = end[1] > point[1];
    if (start_above == end_above) {
      continue;
    }

    const detail::Expansion numerator_left = detail::expansion_product(
        detail::Expansion{{start[0]}, 1},
        detail::exact_difference(end[1], point[1]));
    const detail::Expansion numerator_right = detail::expansion_product(
        detail::Expansion{{end[0]}, 1},
        detail::exact_difference(point[1], start[1]));
    const detail::Expansion numerator =
        detail::expansion_sum(numerator_left, numerator_right);
    const detail::Expansion denominator =
        detail::exact_difference(end[1], start[1]);
    const detail::Expansion point_scaled = detail::expansion_product(
        detail::Expansion{{point[0]}, 1},
        denominator);
    const int comparison =
        detail::expansion_sign(detail::expansion_difference(
            numerator,
            point_scaled));
    const int denominator_sign = detail::expansion_sign(denominator);
    if (comparison * denominator_sign > 0) {
      inside = !inside;
    }
  }
  return inside ? 1 : -1;
}

ROCKBLOCKS_INLINE int plane_sign_exact(
    const Vec3& point,
    const Vec3& origin,
    const Vec3& normal) {
  detail::Expansion value;
  for (Eigen::Index axis = 0; axis < 3; ++axis) {
    detail::require_finite(normal[axis]);
    const detail::Expansion delta =
        detail::exact_difference(point[axis], origin[axis]);
    const detail::Expansion component = detail::expansion_product(
        delta,
        detail::Expansion{{normal[axis]}, 1});
    value = detail::expansion_sum(value, component);
  }
  return detail::expansion_sign(value);
}

}  // namespace rockblocks::predicates
