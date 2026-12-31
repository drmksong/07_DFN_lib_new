#pragma once

#include <cmath>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <variant>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/core/math.hpp>

namespace rockblocks {

struct Plane {
  Vec3 origin_xyz;
  Vec3 unit_normal_xyz;
  std::optional<GeometryRef> geometry_ref;

  Plane(
      Vec3 origin,
      Vec3 unit_normal,
      std::optional<GeometryRef> geometry = std::nullopt)
      : origin_xyz(std::move(origin)),
        unit_normal_xyz(std::move(unit_normal)),
        geometry_ref(std::move(geometry)) {
    if (!is_finite(origin_xyz) || !is_finite(unit_normal_xyz)) {
      throw std::invalid_argument("Plane values must be finite");
    }
    const double normal_norm = unit_normal_xyz.norm();
    if (normal_norm == 0.0) {
      throw std::invalid_argument("Plane normal must be non-zero");
    }
    if (std::abs(normal_norm - 1.0) > kNormalUnitTolerance) {
      throw std::invalid_argument("Plane normal must be unit length");
    }
  }
};

struct PolygonRegion {
  LocalFrame frame;
  std::vector<Vec2> outer_loop_uv;
  std::vector<std::vector<Vec2>> hole_loops_uv;
  std::optional<GeometryRef> geometry_ref;

  PolygonRegion(
      LocalFrame local_frame,
      std::vector<Vec2> outer_loop,
      std::vector<std::vector<Vec2>> hole_loops = {},
      std::optional<GeometryRef> geometry = std::nullopt)
      : frame(std::move(local_frame)),
        outer_loop_uv(std::move(outer_loop)),
        hole_loops_uv(std::move(hole_loops)),
        geometry_ref(std::move(geometry)) {
    if (outer_loop_uv.size() < 3) {
      throw std::invalid_argument(
          "Polygon outer loop must contain at least three points");
    }
    for (const Vec2& point : outer_loop_uv) {
      if (!is_finite(point)) {
        throw std::invalid_argument("Polygon points must be finite");
      }
    }
    for (const std::vector<Vec2>& loop : hole_loops_uv) {
      if (loop.size() < 3) {
        throw std::invalid_argument(
            "Polygon hole loop must contain at least three points");
      }
      for (const Vec2& point : loop) {
        if (!is_finite(point)) {
          throw std::invalid_argument("Polygon points must be finite");
        }
      }
    }
  }
};

struct EllipseRegion {
  LocalFrame frame;
  double semi_major_m;
  double semi_minor_m;
  std::optional<GeometryRef> geometry_ref;

  EllipseRegion(
      LocalFrame local_frame,
      double semi_major,
      double semi_minor,
      std::optional<GeometryRef> geometry = std::nullopt)
      : frame(std::move(local_frame)),
        semi_major_m(semi_major),
        semi_minor_m(semi_minor),
        geometry_ref(std::move(geometry)) {
    if (!std::isfinite(semi_major_m) || !std::isfinite(semi_minor_m)) {
      throw std::invalid_argument("Ellipse dimensions must be finite");
    }
    if (semi_major_m < semi_minor_m || semi_minor_m <= 0.0) {
      throw std::invalid_argument("Ellipse dimensions are invalid");
    }
  }
};

using SurfaceRegion = std::variant<PolygonRegion, EllipseRegion>;

struct GeometryMeasure {
  double value;
  std::string unit;
  std::string method;
  std::optional<double> estimated_abs_error;

  GeometryMeasure(
      double measured_value,
      std::string measured_unit,
      std::string measurement_method,
      std::optional<double> estimated_error = std::nullopt)
      : value(measured_value),
        unit(std::move(measured_unit)),
        method(std::move(measurement_method)),
        estimated_abs_error(estimated_error) {
    if (!std::isfinite(value)) {
      throw std::invalid_argument("Geometry measure must be finite");
    }
    if (estimated_abs_error.has_value() &&
        (!std::isfinite(*estimated_abs_error) ||
         *estimated_abs_error < 0.0)) {
      throw std::invalid_argument(
          "Geometry measure estimated_abs_error must be finite and non-negative");
    }
  }
};

}  // namespace rockblocks
