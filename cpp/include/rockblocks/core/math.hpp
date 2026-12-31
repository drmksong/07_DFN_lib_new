#pragma once

#include <algorithm>
#include <array>
#include <cmath>
#include <span>
#include <stdexcept>
#include <utility>

#include <Eigen/Core>
#include <Eigen/Geometry>

#include <rockblocks/core/config.hpp>

namespace rockblocks {

using Vec2 = Eigen::Vector2d;
using Vec3 = Eigen::Vector3d;
using Mat3 = Eigen::Matrix3d;

inline constexpr double kArrayUnitTolerance = 1.0e-12;
inline constexpr double kNormalUnitTolerance = 1.0e-9;

ROCKBLOCKS_INLINE bool is_finite(const Vec2& value) {
  return value.allFinite();
}

ROCKBLOCKS_INLINE bool is_finite(const Vec3& value) {
  return value.allFinite();
}

ROCKBLOCKS_INLINE bool is_finite(const Mat3& value) {
  return value.allFinite();
}

struct LocalFrame {
  Vec3 origin_xyz;
  Mat3 basis_xyz;

  LocalFrame(Vec3 origin, Mat3 basis)
      : origin_xyz(std::move(origin)), basis_xyz(std::move(basis)) {
    if (!is_finite(origin_xyz) || !is_finite(basis_xyz)) {
      throw std::invalid_argument("LocalFrame values must be finite");
    }
    const Mat3 gram = basis_xyz.transpose() * basis_xyz;
    const Mat3 identity = Mat3::Identity();
    for (Eigen::Index row = 0; row < 3; ++row) {
      for (Eigen::Index column = 0; column < 3; ++column) {
        const double expected = identity(row, column);
        const double tolerance =
            kArrayUnitTolerance + kNormalUnitTolerance * std::abs(expected);
        if (std::abs(gram(row, column) - expected) > tolerance) {
          throw std::invalid_argument("LocalFrame basis must be orthonormal");
        }
      }
    }
    if (std::abs(basis_xyz.determinant() - 1.0) > kNormalUnitTolerance) {
      throw std::invalid_argument("LocalFrame basis must be right-handed");
    }
  }
};

struct AABB3 {
  Vec3 min_xyz;
  Vec3 max_xyz;

  AABB3() : min_xyz(Vec3::Zero()), max_xyz(Vec3::Zero()) {}
  AABB3(Vec3 minimum, Vec3 maximum)
      : min_xyz(std::move(minimum)), max_xyz(std::move(maximum)) {}

  ROCKBLOCKS_INLINE static AABB3 from_points(std::span<const Vec3> points);

  ROCKBLOCKS_INLINE void expand(double pad);

  ROCKBLOCKS_INLINE AABB3 expanded(double pad) const;

  ROCKBLOCKS_INLINE bool intersects(const AABB3& other, double tol = 0.0) const;

  ROCKBLOCKS_INLINE bool contains(const Vec3& point, double tol = 0.0) const;

  ROCKBLOCKS_INLINE Vec3 diagonal() const;

  ROCKBLOCKS_INLINE bool is_valid() const;
};

ROCKBLOCKS_INLINE Vec2 project_to_uv(const LocalFrame& frame, const Vec3& point);
ROCKBLOCKS_INLINE Vec3 unproject_from_uv(
    const LocalFrame& frame,
    const Vec2& point_uv);
ROCKBLOCKS_INLINE LocalFrame make_orthonormal_frame(
    const Vec3& origin,
    const Vec3& unit_normal);

ROCKBLOCKS_INLINE AABB3 AABB3::from_points(std::span<const Vec3> points) {
  if (points.empty()) {
    throw std::invalid_argument("AABB3 requires at least one point");
  }
  Vec3 minimum = points.front();
  Vec3 maximum = points.front();
  for (const Vec3& point : points) {
    if (!is_finite(point)) {
      throw std::invalid_argument("AABB3 points must be finite");
    }
    minimum = minimum.cwiseMin(point);
    maximum = maximum.cwiseMax(point);
  }
  return AABB3(minimum, maximum);
}

ROCKBLOCKS_INLINE void AABB3::expand(double pad) {
  if (!std::isfinite(pad) || pad < 0.0) {
    throw std::invalid_argument("AABB3 expansion must be finite and non-negative");
  }
  min_xyz.array() -= pad;
  max_xyz.array() += pad;
}

ROCKBLOCKS_INLINE AABB3 AABB3::expanded(double pad) const {
  AABB3 result = *this;
  result.expand(pad);
  return result;
}

ROCKBLOCKS_INLINE bool AABB3::intersects(
    const AABB3& other,
    double tol) const {
  if (!std::isfinite(tol) || tol < 0.0) {
    throw std::invalid_argument("AABB3 tolerance must be finite and non-negative");
  }
  return (max_xyz.array() + tol >= other.min_xyz.array()).all() &&
         (min_xyz.array() - tol <= other.max_xyz.array()).all();
}

ROCKBLOCKS_INLINE bool AABB3::contains(const Vec3& point, double tol) const {
  if (!std::isfinite(tol) || tol < 0.0) {
    throw std::invalid_argument("AABB3 tolerance must be finite and non-negative");
  }
  return (point.array() >= min_xyz.array() - tol).all() &&
         (point.array() <= max_xyz.array() + tol).all();
}

ROCKBLOCKS_INLINE Vec3 AABB3::diagonal() const {
  return max_xyz - min_xyz;
}

ROCKBLOCKS_INLINE bool AABB3::is_valid() const {
  return is_finite(min_xyz) && is_finite(max_xyz) &&
         (min_xyz.array() <= max_xyz.array()).all();
}

ROCKBLOCKS_INLINE Vec2 project_to_uv(
    const LocalFrame& frame,
    const Vec3& point) {
  const Vec3 delta = point - frame.origin_xyz;
  return {delta.dot(frame.basis_xyz.col(0)),
          delta.dot(frame.basis_xyz.col(1))};
}

ROCKBLOCKS_INLINE Vec3 unproject_from_uv(
    const LocalFrame& frame,
    const Vec2& point_uv) {
  return frame.origin_xyz + frame.basis_xyz.leftCols<2>() * point_uv;
}

ROCKBLOCKS_INLINE LocalFrame make_orthonormal_frame(
    const Vec3& origin,
    const Vec3& unit_normal) {
  if (!is_finite(origin) || !is_finite(unit_normal)) {
    throw std::invalid_argument("Frame origin and normal must be finite");
  }
  const double normal_norm = unit_normal.norm();
  if (normal_norm == 0.0) {
    throw std::invalid_argument("Plane normal must be non-zero");
  }
  if (std::abs(normal_norm - 1.0) > kNormalUnitTolerance) {
    throw std::invalid_argument("Plane normal must be unit length");
  }

  const std::array<Vec3, 3> axes = {
      Vec3::UnitX(),
      Vec3::UnitY(),
      Vec3::UnitZ(),
  };
  Vec3 best_candidate = axes[0] - axes[0].dot(unit_normal) * unit_normal;
  double best_norm = best_candidate.norm();
  for (std::size_t index = 1; index < axes.size(); ++index) {
    const Vec3 candidate =
        axes[index] - axes[index].dot(unit_normal) * unit_normal;
    const double candidate_norm = candidate.norm();
    if (candidate_norm > best_norm) {
      best_candidate = candidate;
      best_norm = candidate_norm;
    }
  }
  if (best_norm <= 1.0e-12) {
    throw std::invalid_argument(
        "Could not construct tangent u-axis from plane normal");
  }
  const Vec3 u = best_candidate / best_norm;
  Vec3 v = unit_normal.cross(u);
  const double v_norm = v.norm();
  if (v_norm <= 1.0e-12) {
    throw std::invalid_argument(
        "Could not construct orthogonal v-axis from plane normal");
  }
  v /= v_norm;

  Mat3 basis;
  basis.col(0) = u;
  basis.col(1) = v;
  basis.col(2) = unit_normal;
  return LocalFrame(origin, basis);
}

}  // namespace rockblocks
