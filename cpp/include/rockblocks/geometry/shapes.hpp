#pragma once

#include <algorithm>
#include <charconv>
#include <cmath>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/source.hpp>

namespace rockblocks {

ROCKBLOCKS_INLINE std::string json_number(double value) {
  std::array<char, 32> buffer{};
  const auto converted =
      std::to_chars(buffer.data(), buffer.data() + buffer.size(), value);
  if (converted.ec != std::errc{}) {
    throw std::runtime_error("Could not serialize shape number");
  }
  std::string result(buffer.data(), converted.ptr);
  if (result.find('.') == std::string::npos &&
      result.find('e') == std::string::npos &&
      result.find('E') == std::string::npos) {
    result += ".0";
  }
  return result;
}

ROCKBLOCKS_INLINE Vec3 normal_from_dip(
    double dip_deg,
    double dip_direction_deg) {
  constexpr double radians = 3.1415926535897932384626433832795 / 180.0;
  const double dip = radians * dip_deg;
  const double dip_direction = radians * dip_direction_deg;
  if (!std::isfinite(dip) || !std::isfinite(dip_direction) ||
      dip < 0.0 ||
      dip > 3.1415926535897932384626433832795 / 2.0) {
    throw std::invalid_argument(
        "dip_deg must be finite and between 0 and 90 degrees");
  }
  return {
      -std::sin(dip_direction) * std::sin(dip),
      -std::cos(dip_direction) * std::sin(dip),
      std::cos(dip)};
}

ROCKBLOCKS_INLINE LocalFrame joint_frame(
    const Vec3& center,
    const Vec3& normal) {
  const double norm = normal.norm();
  if (norm <= 1.0e-15) {
    throw std::invalid_argument("Joint normal must be non-zero");
  }
  const Vec3 unit = normal / norm;
  const Vec3 reference =
      std::abs(unit[2]) < 0.9 ? Vec3::UnitZ() : Vec3::UnitX();
  Vec3 u = reference - reference.dot(unit) * unit;
  if (u.norm() <= 1.0e-15) {
    throw std::invalid_argument("Could not construct joint frame");
  }
  u.normalize();
  Vec3 v = unit.cross(u);
  v.normalize();
  Mat3 basis;
  basis.col(0) = u;
  basis.col(1) = v;
  basis.col(2) = unit;
  return LocalFrame(center, basis);
}

ROCKBLOCKS_INLINE double positive_finite(double value, std::string_view name) {
  if (!std::isfinite(value) || value <= 0.0) {
    throw std::invalid_argument(
        std::string(name) + " must be finite and positive");
  }
  return value;
}

ROCKBLOCKS_INLINE std::size_t validated_segments(std::size_t segments) {
  if (segments < 3) {
    throw std::invalid_argument(
        "segments must be an integer of at least 3");
  }
  return segments;
}

ROCKBLOCKS_INLINE PolygonRegion circle_to_polygon_region(
    LocalFrame frame,
    double radius_m,
    std::size_t segments) {
  const double radius = positive_finite(radius_m, "radius_m");
  const std::size_t count = validated_segments(segments);
  std::vector<Vec2> loop;
  loop.reserve(count);
  constexpr double two_pi = 6.283185307179586476925286766559;
  for (std::size_t index = 0; index < count; ++index) {
    const double angle =
        two_pi * static_cast<double>(index) / static_cast<double>(count);
    loop.emplace_back(radius * std::cos(angle), radius * std::sin(angle));
  }
  const std::string geometry_ref =
      "shape-history:{\"radius_m\":" + json_number(radius) +
      ",\"schema\":\"rockblocks.polygonized-shape.v1\",\"segments\":" +
      std::to_string(count) + ",\"shape\":\"circle\"}";
  return PolygonRegion(
      std::move(frame),
      std::move(loop),
      {},
      geometry_ref);
}

ROCKBLOCKS_INLINE PolygonRegion ellipse_to_polygon_region(
    LocalFrame frame,
    double semi_major_m,
    double semi_minor_m,
    std::size_t segments) {
  const double major = positive_finite(semi_major_m, "semi_major_m");
  const double minor = positive_finite(semi_minor_m, "semi_minor_m");
  if (major < minor) {
    throw std::invalid_argument(
        "semi_major_m must be greater than or equal to semi_minor_m");
  }
  const std::size_t count = validated_segments(segments);
  std::vector<Vec2> loop;
  loop.reserve(count);
  constexpr double two_pi = 6.283185307179586476925286766559;
  for (std::size_t index = 0; index < count; ++index) {
    const double angle =
        two_pi * static_cast<double>(index) / static_cast<double>(count);
    loop.emplace_back(major * std::cos(angle), minor * std::sin(angle));
  }
  const std::string geometry_ref =
      "shape-history:{\"schema\":\"rockblocks.polygonized-shape.v1\","
      "\"segments\":" +
      std::to_string(count) +
      ",\"semi_major_m\":" + json_number(major) +
      ",\"semi_minor_m\":" + json_number(minor) +
      ",\"shape\":\"ellipse\"}";
  return PolygonRegion(
      std::move(frame),
      std::move(loop),
      {},
      geometry_ref);
}

ROCKBLOCKS_INLINE PolygonRegion rectangle_to_polygon_region(
    LocalFrame frame,
    double width_m,
    double height_m) {
  const double width = positive_finite(width_m, "width_m");
  const double height = positive_finite(height_m, "height_m");
  const double half_width = width / 2.0;
  const double half_height = height / 2.0;
  std::vector<Vec2> loop{
      {-half_width, -half_height},
      {half_width, -half_height},
      {half_width, half_height},
      {-half_width, half_height},
  };
  const std::string geometry_ref =
      "shape-history:{\"height_m\":" + json_number(height) +
      ",\"schema\":\"rockblocks.polygonized-shape.v1\","
      "\"shape\":\"rectangle\",\"width_m\":" +
      json_number(width) + "}";
  return PolygonRegion(
      std::move(frame),
      std::move(loop),
      {},
      geometry_ref);
}

ROCKBLOCKS_INLINE SourceJoint make_polygonal_disc_joint(
    const Vec3& center,
    double dip_deg,
    double dip_direction_deg,
    double radius,
    std::size_t n_sides,
    SourceId source_id = "joint") {
  return SourceJoint(
      std::move(source_id),
      circle_to_polygon_region(
          joint_frame(
              center,
              normal_from_dip(dip_deg, dip_direction_deg)),
          radius,
          n_sides));
}

ROCKBLOCKS_INLINE SourceSolid make_box_solid(
    double x_min,
    double y_min,
    double z_min,
    double x_len,
    double y_len,
    double z_len) {
  positive_finite(x_len, "x_len");
  positive_finite(y_len, "y_len");
  positive_finite(z_len, "z_len");
  const double x_max = x_min + x_len;
  const double y_max = y_min + y_len;
  const double z_max = z_min + z_len;

  const auto polygon_face =
      [](const std::string& source_id,
         const Vec3& hint,
         std::vector<Vec3> points) {
        Vec3 normal = Vec3::Zero();
        for (std::size_t index = 0; index < points.size(); ++index) {
          normal += points[index].cross(
              points[(index + 1) % points.size()]);
        }
        if (normal.norm() <= 1.0e-15) {
          throw std::invalid_argument("Boundary face is degenerate");
        }
        normal.normalize();
        if (normal.dot(hint) < 0.0) {
          std::reverse(points.begin(), points.end());
          normal = -normal;
        }
        const LocalFrame frame =
            make_orthonormal_frame(points.front(), normal);
        std::vector<Vec2> loop;
        loop.reserve(points.size());
        for (const Vec3& point : points) {
          loop.push_back(project_to_uv(frame, point));
        }
        return SourceBoundaryFace(
            source_id,
            PolygonRegion(frame, std::move(loop)));
      };

  return SourceSolid({
      polygon_face(
          "box_X_MIN",
          {-1, 0, 0},
          {{x_min, y_min, z_min},
           {x_min, y_min, z_max},
           {x_min, y_max, z_max},
           {x_min, y_max, z_min}}),
      polygon_face(
          "box_X_MAX",
          {1, 0, 0},
          {{x_max, y_min, z_min},
           {x_max, y_max, z_min},
           {x_max, y_max, z_max},
           {x_max, y_min, z_max}}),
      polygon_face(
          "box_Y_MIN",
          {0, -1, 0},
          {{x_min, y_min, z_min},
           {x_max, y_min, z_min},
           {x_max, y_min, z_max},
           {x_min, y_min, z_max}}),
      polygon_face(
          "box_Y_MAX",
          {0, 1, 0},
          {{x_min, y_max, z_min},
           {x_min, y_max, z_max},
           {x_max, y_max, z_max},
           {x_max, y_max, z_min}}),
      polygon_face(
          "box_Z_MIN",
          {0, 0, -1},
          {{x_min, y_min, z_min},
           {x_min, y_max, z_min},
           {x_max, y_max, z_min},
           {x_max, y_min, z_min}}),
      polygon_face(
          "box_Z_MAX",
          {0, 0, 1},
          {{x_min, y_min, z_max},
           {x_max, y_min, z_max},
           {x_max, y_max, z_max},
           {x_min, y_max, z_max}}),
  });
}

namespace shapes_detail {

ROCKBLOCKS_INLINE double profile_signed_area_2d(
    const std::vector<Vec2>& loop) {
  double area = 0.0;
  for (std::size_t i = 0; i < loop.size(); ++i) {
    const Vec2& a = loop[i];
    const Vec2& b = loop[(i + 1) % loop.size()];
    area += a[0] * b[1] - b[0] * a[1];
  }
  return 0.5 * area;
}

ROCKBLOCKS_INLINE bool profile_segments_intersect(
    const Vec2& a0,
    const Vec2& a1,
    const Vec2& b0,
    const Vec2& b1) {
  constexpr double eps = 1.0e-12;
  const auto orient = [](const Vec2& a, const Vec2& b, const Vec2& c) {
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
  };
  if (std::max(a0[0], a1[0]) + eps < std::min(b0[0], b1[0]) ||
      std::max(b0[0], b1[0]) + eps < std::min(a0[0], a1[0]) ||
      std::max(a0[1], a1[1]) + eps < std::min(b0[1], b1[1]) ||
      std::max(b0[1], b1[1]) + eps < std::min(a0[1], a1[1])) {
    return false;
  }
  const double o1 = orient(a0, a1, b0);
  const double o2 = orient(a0, a1, b1);
  const double o3 = orient(b0, b1, a0);
  const double o4 = orient(b0, b1, a1);
  const bool proper =
      ((o1 > eps && o2 < -eps) || (o1 < -eps && o2 > eps)) &&
      ((o3 > eps && o4 < -eps) || (o3 < -eps && o4 > eps));
  if (proper) {
    return true;
  }
  const Vec2 da = a1 - a0;
  return (std::abs(o1) <= eps &&
          (b0 - a0).dot(da) >= -eps &&
          (b0 - a1).dot(da) <= eps) ||
         (std::abs(o2) <= eps &&
          (b1 - a0).dot(da) >= -eps &&
          (b1 - a1).dot(da) <= eps);
}

ROCKBLOCKS_INLINE std::vector<Vec2> validate_profile_loop(
    std::vector<Vec2> loop) {
  if (loop.size() < 3) {
    throw std::invalid_argument(
        "Tunnel 2D profile must contain at least three (x, z) points");
  }
  for (const Vec2& pt : loop) {
    if (!is_finite(pt)) {
      throw std::invalid_argument(
          "Tunnel 2D profile must contain finite coordinates");
    }
  }
  const std::size_t n = loop.size();
  for (std::size_t i = 0; i < n; ++i) {
    if ((loop[i] - loop[(i + 1) % n]).norm() <= 1.0e-12) {
      throw std::invalid_argument(
          "Tunnel 2D profile contains a degenerate edge");
    }
  }
  const double signed_area = profile_signed_area_2d(loop);
  if (std::abs(signed_area) <= 1.0e-14) {
    throw std::invalid_argument("Tunnel 2D profile has zero area");
  }
  for (std::size_t i = 0; i < n; ++i) {
    for (std::size_t j = i + 1; j < n; ++j) {
      if (j == i || j == (i + n - 1) % n || j == (i + 1) % n) {
        continue;
      }
      if (i == (j + n - 1) % n) {
        continue;
      }
      if (profile_segments_intersect(
              loop[i], loop[(i + 1) % n], loop[j], loop[(j + 1) % n])) {
        throw std::invalid_argument(
            "Tunnel 2D profile has a self-intersection");
      }
    }
  }
  if (signed_area < 0.0) {
    std::reverse(loop.begin(), loop.end());
  }
  return loop;
}

ROCKBLOCKS_INLINE std::array<Vec3, 3> axis_and_profile_frame_named(
    std::string_view axis_name,
    double axis_angle_deg) {
  if (!std::isfinite(axis_angle_deg)) {
    throw std::invalid_argument("axis_angle_deg must be a finite number");
  }
  std::string lower;
  for (char c : axis_name) {
    if (c != ' ' && c != '\t' && c != '\n' && c != '\r') {
      lower.push_back(static_cast<char>(std::tolower(static_cast<unsigned char>(c))));
    }
  }
  Vec3 axis_unit = Vec3::Zero();
  Vec3 u_ref = Vec3::Zero();
  Vec3 v_ref = Vec3::Zero();
  if (lower == "x" || lower == "+x") {
    axis_unit = Vec3(1.0, 0.0, 0.0);
    u_ref = Vec3(0.0, 1.0, 0.0);
    v_ref = Vec3(0.0, 0.0, 1.0);
  } else if (lower == "y" || lower == "+y") {
    axis_unit = Vec3(0.0, 1.0, 0.0);
    u_ref = Vec3(1.0, 0.0, 0.0);
    v_ref = Vec3(0.0, 0.0, 1.0);
  } else if (lower == "z" || lower == "+z") {
    axis_unit = Vec3(0.0, 0.0, 1.0);
    u_ref = Vec3(1.0, 0.0, 0.0);
    v_ref = Vec3(0.0, 1.0, 0.0);
  } else {
    throw std::invalid_argument(
        "axis must be 'x', 'y', 'z', or a three-component vector");
  }
  constexpr double kPi = 3.1415926535897932384626433832795;
  const double rad = axis_angle_deg * kPi / 180.0;
  const double c = std::cos(rad);
  const double s = std::sin(rad);
  Vec3 u_unit = (c * u_ref + s * v_ref).normalized();
  Vec3 v_unit = (-s * u_ref + c * v_ref).normalized();
  return {u_unit, v_unit, axis_unit};
}

ROCKBLOCKS_INLINE std::array<Vec3, 3> axis_and_profile_frame_vec(
    const Vec3& axis_vec,
    double axis_angle_deg) {
  if (!std::isfinite(axis_angle_deg)) {
    throw std::invalid_argument("axis_angle_deg must be a finite number");
  }
  if (!is_finite(axis_vec)) {
    throw std::invalid_argument(
        "axis must be 'x', 'y', 'z', or a three-component finite vector");
  }
  const double axis_norm = axis_vec.norm();
  if (axis_norm <= 1.0e-15) {
    throw std::invalid_argument("axis must be non-zero");
  }
  const Vec3 axis_unit = axis_vec / axis_norm;
  const std::array<Vec3, 3> candidates{
      Vec3::UnitX(), Vec3::UnitY(), Vec3::UnitZ()};
  Vec3 u_ref = Vec3::Zero();
  double best_norm = -1.0;
  for (const Vec3& cand : candidates) {
    Vec3 proj = cand - cand.dot(axis_unit) * axis_unit;
    const double n = proj.norm();
    if (n > best_norm) {
      best_norm = n;
      u_ref = proj;
    }
  }
  u_ref /= best_norm;
  const Vec3 v_ref = axis_unit.cross(u_ref);
  constexpr double kPi = 3.1415926535897932384626433832795;
  const double rad = axis_angle_deg * kPi / 180.0;
  const double c = std::cos(rad);
  const double s = std::sin(rad);
  Vec3 u_unit = (c * u_ref + s * v_ref).normalized();
  Vec3 v_unit = (-s * u_ref + c * v_ref).normalized();
  return {u_unit, v_unit, axis_unit};
}

ROCKBLOCKS_INLINE SourceBoundaryFace make_tunnel_face(
    std::vector<Vec3> points,
    const Vec3& normal_hint,
    std::string source_id) {
  if (points.size() < 3) {
    throw std::invalid_argument(
        "Tunnel face must contain at least three points");
  }
  for (const Vec3& p : points) {
    if (!is_finite(p)) {
      throw std::invalid_argument(
          "Tunnel face points must be finite 3D coordinates");
    }
  }
  Vec3 newell = Vec3::Zero();
  for (std::size_t i = 0; i < points.size(); ++i) {
    newell += points[i].cross(points[(i + 1) % points.size()]);
  }
  if (newell.norm() <= 1.0e-15) {
    throw std::invalid_argument("Tunnel face is degenerate");
  }
  if (newell.dot(normal_hint) < 0.0) {
    std::reverse(points.begin(), points.end());
  }
  const Vec3 hint = normal_hint.normalized();
  Vec3 u = points[1] - points[0];
  u -= u.dot(hint) * hint;
  const double u_norm = u.norm();
  if (u_norm <= 1.0e-15) {
    throw std::invalid_argument("Could not construct a tunnel face frame");
  }
  u /= u_norm;
  Vec3 v = hint.cross(u);
  const double v_norm = v.norm();
  if (v_norm <= 1.0e-15) {
    throw std::invalid_argument("Could not construct a tunnel face frame");
  }
  v /= v_norm;
  Mat3 basis;
  basis.col(0) = u;
  basis.col(1) = v;
  basis.col(2) = hint;
  const Vec3 origin = points.front();
  std::vector<Vec2> outer_uv;
  outer_uv.reserve(points.size());
  for (const Vec3& p : points) {
    const Vec3 d = p - origin;
    outer_uv.emplace_back(d.dot(u), d.dot(v));
  }
  return SourceBoundaryFace(
      std::move(source_id),
      PolygonRegion(LocalFrame(origin, basis), std::move(outer_uv)));
}

ROCKBLOCKS_INLINE SourceSolid extrude_tunnel_profile(
    const std::vector<Vec2>& profile,
    double length,
    const std::array<Vec3, 3>& frame_vecs,
    const Vec3& center) {
  const double len = positive_finite(length, "length");
  if (!is_finite(center)) {
    throw std::invalid_argument("center must contain three finite coordinates");
  }
  const Vec3& u_unit = frame_vecs[0];
  const Vec3& v_unit = frame_vecs[1];
  const Vec3& axis_unit = frame_vecs[2];
  const double half_len = 0.5 * len;
  const Vec3 minus_center = center - half_len * axis_unit;
  const Vec3 plus_center = center + half_len * axis_unit;

  const std::size_t n = profile.size();
  std::vector<Vec3> minus_profile;
  std::vector<Vec3> plus_profile;
  minus_profile.reserve(n);
  plus_profile.reserve(n);
  for (const Vec2& pt : profile) {
    minus_profile.push_back(minus_center + pt[0] * u_unit + pt[1] * v_unit);
    plus_profile.push_back(plus_center + pt[0] * u_unit + pt[1] * v_unit);
  }

  std::vector<Vec3> minus_rev = minus_profile;
  std::reverse(minus_rev.begin(), minus_rev.end());

  std::vector<SourceBoundaryFace> faces;
  faces.reserve(n + 2);
  faces.push_back(
      make_tunnel_face(std::move(minus_rev), -axis_unit, "TUNNEL_END_MINUS"));
  faces.push_back(
      make_tunnel_face(plus_profile, axis_unit, "TUNNEL_END_PLUS"));

  for (std::size_t i = 0; i < n; ++i) {
    const std::size_t next_i = (i + 1) % n;
    std::vector<Vec3> side_pts{
        minus_profile[i],
        minus_profile[next_i],
        plus_profile[next_i],
        plus_profile[i]};
    const Vec2 edge_uv = profile[next_i] - profile[i];
    Vec2 outward_uv(edge_uv[1], -edge_uv[0]);
    outward_uv.normalize();
    const Vec3 outward_hint =
        outward_uv[0] * u_unit + outward_uv[1] * v_unit;
    std::string side_id = "TUNNEL_SIDE_";
    if (i < 10) {
      side_id += "00";
    } else if (i < 100) {
      side_id += "0";
    }
    side_id += std::to_string(i);
    faces.push_back(
        make_tunnel_face(std::move(side_pts), outward_hint, std::move(side_id)));
  }
  return SourceSolid(std::move(faces));
}

}  // namespace shapes_detail

ROCKBLOCKS_INLINE SourceSolid tunnel_profile_to_solid(
    const std::vector<Vec2>& tunnel_polygon_xz_m,
    double length,
    std::string_view axis = "z",
    double axis_angle_deg = 0.0,
    const Vec3& center = Vec3::Zero()) {
  const auto profile =
      shapes_detail::validate_profile_loop(tunnel_polygon_xz_m);
  const auto frame_vecs =
      shapes_detail::axis_and_profile_frame_named(axis, axis_angle_deg);
  return shapes_detail::extrude_tunnel_profile(
      profile, length, frame_vecs, center);
}

ROCKBLOCKS_INLINE SourceSolid tunnel_profile_to_solid(
    const std::vector<Vec2>& tunnel_polygon_xz_m,
    double length,
    const Vec3& axis_vec,
    double axis_angle_deg = 0.0,
    const Vec3& center = Vec3::Zero()) {
  const auto profile =
      shapes_detail::validate_profile_loop(tunnel_polygon_xz_m);
  const auto frame_vecs =
      shapes_detail::axis_and_profile_frame_vec(axis_vec, axis_angle_deg);
  return shapes_detail::extrude_tunnel_profile(
      profile, length, frame_vecs, center);
}

ROCKBLOCKS_INLINE SourceSolid circular_tunnel_to_solid(
    double radius,
    std::size_t n_sides,
    double length,
    std::string_view axis = "z",
    double axis_angle_deg = 0.0,
    const Vec3& center = Vec3::Zero()) {
  const double r = positive_finite(radius, "radius");
  const std::size_t count = validated_segments(n_sides);
  std::vector<Vec2> profile;
  profile.reserve(count);
  constexpr double kTwoPi = 6.283185307179586476925286766559;
  for (std::size_t i = 0; i < count; ++i) {
    const double angle =
        kTwoPi * static_cast<double>(i) / static_cast<double>(count);
    profile.emplace_back(r * std::cos(angle), r * std::sin(angle));
  }
  const auto frame_vecs =
      shapes_detail::axis_and_profile_frame_named(axis, axis_angle_deg);
  return shapes_detail::extrude_tunnel_profile(
      profile, length, frame_vecs, center);
}

ROCKBLOCKS_INLINE SourceSolid circular_tunnel_to_solid(
    double radius,
    std::size_t n_sides,
    double length,
    const Vec3& axis_vec,
    double axis_angle_deg = 0.0,
    const Vec3& center = Vec3::Zero()) {
  const double r = positive_finite(radius, "radius");
  const std::size_t count = validated_segments(n_sides);
  std::vector<Vec2> profile;
  profile.reserve(count);
  constexpr double kTwoPi = 6.283185307179586476925286766559;
  for (std::size_t i = 0; i < count; ++i) {
    const double angle =
        kTwoPi * static_cast<double>(i) / static_cast<double>(count);
    profile.emplace_back(r * std::cos(angle), r * std::sin(angle));
  }
  const auto frame_vecs =
      shapes_detail::axis_and_profile_frame_vec(axis_vec, axis_angle_deg);
  return shapes_detail::extrude_tunnel_profile(
      profile, length, frame_vecs, center);
}

}  // namespace rockblocks
