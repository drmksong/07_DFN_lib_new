#pragma once

#include <algorithm>
#include <cctype>
#include <cmath>
#include <filesystem>
#include <fstream>
#include <map>
#include <optional>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <nlohmann/json.hpp>

#include <rockblocks/domain/excavation.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/geometry/shapes.hpp>

namespace rockblocks::io {

struct ModelInputBundle {
  SourceModel source_model;
  std::optional<nlohmann::json> tunnel_metadata;
  std::optional<std::string> build_order;
  std::vector<ExcavationRequest> excavation_requests;

  ModelInputBundle(
      SourceModel source,
      std::optional<nlohmann::json> tunnel = std::nullopt,
      std::optional<std::string> order = std::nullopt,
      std::vector<ExcavationRequest> excavations = {})
      : source_model(std::move(source)),
        tunnel_metadata(std::move(tunnel)),
        build_order(std::move(order)),
        excavation_requests(std::move(excavations)) {}

  const SourceModel& source() const {
    return source_model;
  }

  const std::vector<ExcavationRequest>& excavations() const {
    return excavation_requests;
  }
};

namespace detail {

using Json = nlohmann::json;

ROCKBLOCKS_INLINE std::string json_string(const Json& value) {
  return value.is_string() ? value.get<std::string>() : value.dump();
}

ROCKBLOCKS_INLINE OperationResult<SourceModel> failed(
    std::string code,
    std::string message) {
  return OperationResult<SourceModel>::fail(
      OperationStatus::Failed,
      {Diagnostic(
          std::move(code),
          Severity::Error,
          "adapters.input.model_io",
          std::move(message))});
}

ROCKBLOCKS_INLINE OperationResult<ModelInputBundle> bundle_failed(
    OperationStatus status,
    std::string code,
    std::string message) {
  return OperationResult<ModelInputBundle>::fail(
      status,
      {Diagnostic(
          std::move(code),
          Severity::Error,
          "adapters.input.model_io",
          std::move(message))});
}

ROCKBLOCKS_INLINE double finite_float(
    const Json& mapping,
    const std::string& name) {
  if (!mapping.contains(name) || mapping.at(name).is_boolean()) {
    throw std::invalid_argument(
        name + " must be a finite number");
  }
  double result = 0.0;
  try {
    if (mapping.at(name).is_string()) {
      const std::string text = mapping.at(name).get<std::string>();
      std::size_t consumed = 0;
      result = std::stod(text, &consumed);
      if (consumed != text.size()) {
        throw std::invalid_argument("not a number");
      }
    } else if (mapping.at(name).is_number()) {
      result = mapping.at(name).get<double>();
    } else {
      throw std::invalid_argument("not a number");
    }
  } catch (const std::exception&) {
    throw std::invalid_argument(
        name + " must be a finite number");
  }
  if (!std::isfinite(result)) {
    throw std::invalid_argument(
        name + " must be a finite number");
  }
  return result;
}

ROCKBLOCKS_INLINE double finite_json_float(
    const Json& value,
    const std::string& name) {
  if (value.is_boolean()) {
    throw std::invalid_argument(
        name + " must be a finite number");
  }
  double result = 0.0;
  try {
    if (value.is_string()) {
      const std::string text = value.get<std::string>();
      std::size_t consumed = 0;
      result = std::stod(text, &consumed);
      if (consumed != text.size()) {
        throw std::invalid_argument("not a number");
      }
    } else if (value.is_number()) {
      result = value.get<double>();
    } else {
      throw std::invalid_argument("not a number");
    }
  } catch (const std::exception&) {
    throw std::invalid_argument(
        name + " must be a finite number");
  }
  if (!std::isfinite(result)) {
    throw std::invalid_argument(
        name + " must be a finite number");
  }
  return result;
}

ROCKBLOCKS_INLINE double alias_float(
    const Json& mapping,
    const std::vector<std::string>& names,
    bool required = false) {
  std::vector<std::pair<std::string, double>> values;
  for (const std::string& name : names) {
    if (mapping.contains(name)) {
      values.emplace_back(name, finite_float(mapping, name));
    }
  }
  if (values.empty()) {
    if (required) {
      std::ostringstream joined;
      for (std::size_t index = 0; index < names.size(); ++index) {
        if (index != 0) {
          joined << '/';
        }
        joined << names[index];
      }
      throw std::invalid_argument(
          "Missing required field: " + joined.str());
    }
    return std::numeric_limits<double>::quiet_NaN();
  }
  for (std::size_t index = 1; index < values.size(); ++index) {
    if (values[index].second != values.front().second) {
      throw std::invalid_argument(
          "Conflicting values for " + values[index].first +
          " and " + values.front().first);
    }
  }
  return values.front().second;
}

ROCKBLOCKS_INLINE std::optional<double> optional_alias_float(
    const Json& mapping,
    const std::vector<std::string>& names) {
  const double value = alias_float(mapping, names, false);
  if (std::isnan(value)) {
    return std::nullopt;
  }
  return value;
}

ROCKBLOCKS_INLINE std::size_t segment_count(
    const std::string& name,
    const Json& value) {
  std::int64_t result = 0;
  if (value.is_boolean()) {
    throw std::invalid_argument(name + " must be an integer");
  }
  if (value.is_number_integer()) {
    result = value.get<std::int64_t>();
  } else if (value.is_string()) {
    const std::string text = value.get<std::string>();
    std::size_t position = 0;
    try {
      result = std::stoll(text, &position);
    } catch (const std::exception&) {
      throw std::invalid_argument(name + " must be an integer");
    }
    if (position != text.size()) {
      throw std::invalid_argument(name + " must be an integer");
    }
  } else {
    throw std::invalid_argument(name + " must be an integer");
  }
  if (result < 3) {
    throw std::invalid_argument(
        name + " must be an integer of at least 3");
  }
  return static_cast<std::size_t>(result);
}

ROCKBLOCKS_INLINE Vec3 finite_vector3(
    const Json& value,
    const std::string& name) {
  if (!value.is_array() || value.size() != 3) {
    throw std::invalid_argument(
        name + " must contain three coordinates");
  }
  Vec3 result;
  for (std::size_t index = 0; index < 3; ++index) {
    result[static_cast<Eigen::Index>(index)] =
        finite_json_float(value[index], name);
  }
  if (!is_finite(result)) {
    throw std::invalid_argument(
        name + " must contain three finite coordinates");
  }
  return result;
}

ROCKBLOCKS_INLINE std::string resolved_unit(const Json& payload) {
  std::vector<std::string> explicit_units;
  const auto add_unit = [&explicit_units](const Json& mapping,
                                          const char* key) {
    if (mapping.contains(key) && !mapping.at(key).is_null()) {
      std::string value = mapping.at(key).is_string()
                              ? mapping.at(key).get<std::string>()
                              : mapping.at(key).dump();
      std::transform(
          value.begin(),
          value.end(),
          value.begin(),
          [](unsigned char character) {
            return static_cast<char>(std::tolower(character));
          });
      explicit_units.push_back(std::move(value));
    }
  };
  add_unit(payload, "length_unit");
  add_unit(payload, "unit");
  if (payload.contains("units") && payload.at("units").is_object()) {
    add_unit(payload.at("units"), "length");
    add_unit(payload.at("units"), "length_unit");
  }
  if (!explicit_units.empty()) {
    const std::string unit = explicit_units.front();
    if (unit != "m" && unit != "mm" && unit != "cm") {
      throw std::invalid_argument("Unsupported length unit: " + unit);
    }
    for (const std::string& other : explicit_units) {
      if (other != unit) {
        throw std::invalid_argument(
            "Conflicting length unit declarations");
      }
    }
    return unit;
  }
  if (payload.contains("geometry") &&
      payload.at("geometry").is_object()) {
    const Json& geometry = payload.at("geometry");
    for (const char* name : {"length_unit", "unit"}) {
      if (geometry.contains(name)) {
        std::string unit = geometry.at(name).get<std::string>();
        std::transform(
            unit.begin(),
            unit.end(),
            unit.begin(),
            [](unsigned char character) {
              return static_cast<char>(std::tolower(character));
            });
        if (unit != "m" && unit != "mm" && unit != "cm") {
          throw std::invalid_argument(
              "Unsupported length unit: " + unit);
        }
        return unit;
      }
    }
  }
  const bool has_domain =
      payload.contains("domain") ||
      (payload.contains("geometry") &&
       payload.at("geometry").contains("domain"));
  const bool has_tunnel =
      payload.contains("tunnel") ||
      (payload.contains("geometry") &&
       payload.at("geometry").contains("tunnel"));
  const bool has_joints =
      payload.contains("known_joints") ||
      payload.contains("jointsets") ||
      payload.contains("joints") ||
      (payload.contains("geometry") &&
       (payload.at("geometry").contains("known_joints") ||
        payload.at("geometry").contains("jointsets") ||
        payload.at("geometry").contains("joints")));
  if (has_domain && has_tunnel && has_joints) {
    return "m";
  }
  throw std::invalid_argument("Missing required length unit");
}

ROCKBLOCKS_INLINE LocalFrame right_handed_frame(
    const Vec3& origin,
    const Vec3& normal) {
  const double norm = normal.norm();
  if (norm <= 1.0e-15) {
    throw std::invalid_argument("Joint normal must be non-zero");
  }
  const Vec3 unit = normal / norm;
  const Vec3 reference =
      std::abs(unit[2]) < 0.9 ? Vec3::UnitZ() : Vec3::UnitX();
  Vec3 u = reference - reference.dot(unit) * unit;
  const double u_norm = u.norm();
  if (u_norm <= 1.0e-15) {
    throw std::invalid_argument("Could not construct joint frame");
  }
  u /= u_norm;
  Vec3 v = unit.cross(u);
  v /= v.norm();
  Mat3 basis;
  basis.col(0) = u;
  basis.col(1) = v;
  basis.col(2) = unit;
  return LocalFrame(origin, basis);
}

ROCKBLOCKS_INLINE Vec3 normal_from_payload(Json payload) {
  if (payload.contains("orientation") &&
      payload.at("orientation").is_object()) {
    for (auto& [key, value] : payload.at("orientation").items()) {
      payload[key] = value;
    }
  }
  std::optional<Vec3> result;
  if (payload.contains("normal")) {
    result = finite_vector3(payload.at("normal"), "normal_xyz");
  } else if (payload.contains("normal_xyz")) {
    result = finite_vector3(payload.at("normal_xyz"), "normal_xyz");
  } else if (payload.contains("nx") ||
             payload.contains("ny") ||
             payload.contains("nz")) {
    if (!payload.contains("nx") ||
        !payload.contains("ny") ||
        !payload.contains("nz")) {
      throw std::invalid_argument(
          "A normal requires nx, ny, and nz");
    }
    result = Vec3(
        finite_float(payload, "nx"),
        finite_float(payload, "ny"),
        finite_float(payload, "nz"));
  } else {
    const char* dip_name =
        payload.contains("dip_deg") ? "dip_deg"
                                    : (payload.contains("dip") ? "dip" : nullptr);
    const char* dd_name =
        payload.contains("dip_direction_deg")
            ? "dip_direction_deg"
            : (payload.contains("dip_direction") ? "dip_direction" : nullptr);
    if (dip_name == nullptr || dd_name == nullptr) {
      throw std::invalid_argument(
          "Joint requires dip/dip_direction or normal/nx/ny/nz");
    }
    constexpr double radians = 3.1415926535897932384626433832795 / 180.0;
    const double dip = radians * finite_float(payload, dip_name);
    const double dip_direction =
        radians * finite_float(payload, dd_name);
    if (dip < 0.0 ||
        dip > 3.1415926535897932384626433832795 / 2.0) {
      throw std::invalid_argument(
          "dip_deg must be between 0 and 90 degrees");
    }
    result = Vec3(
        -std::sin(dip_direction) * std::sin(dip),
        -std::cos(dip_direction) * std::sin(dip),
        std::cos(dip));
  }
  const double norm = result->norm();
  if (norm <= 1.0e-15) {
    throw std::invalid_argument("Joint normal must be non-zero");
  }
  return *result / norm;
}

ROCKBLOCKS_INLINE SourceBoundaryFace polygon_boundary_face(
    const std::string& source_id,
    const Json& points_json,
    std::optional<Vec3> normal_hint = std::nullopt) {
  if (!points_json.is_array() || points_json.size() < 3) {
    throw std::invalid_argument(
        "Boundary face must contain at least three XYZ points");
  }
  std::vector<Vec3> points;
  for (const Json& point : points_json) {
    points.push_back(finite_vector3(point, "Boundary face point"));
  }
  Vec3 normal = Vec3::Zero();
  for (std::size_t index = 0; index < points.size(); ++index) {
    normal += points[index].cross(
        points[(index + 1) % points.size()]);
  }
  const double norm = normal.norm();
  if (norm <= 1.0e-15) {
    throw std::invalid_argument("Boundary face is degenerate");
  }
  normal /= norm;
  if (normal_hint.has_value() &&
      normal.dot(*normal_hint) < 0.0) {
    std::reverse(points.begin(), points.end());
    normal = -normal;
  }
  const LocalFrame frame = right_handed_frame(points.front(), normal);
  std::vector<Vec2> loop;
  loop.reserve(points.size());
  for (const Vec3& point : points) {
    loop.push_back(project_to_uv(frame, point));
  }
  return SourceBoundaryFace(
      source_id,
      PolygonRegion(frame, std::move(loop)));
}

ROCKBLOCKS_INLINE SourceSolid box_solid(
    const Json& payload,
    const std::string& solid_id = "box") {
  double x_min = 0.0;
  double x_max = 0.0;
  double y_min = 0.0;
  double y_max = 0.0;
  double z_min = 0.0;
  double z_max = 0.0;
  const bool min_array =
      payload.contains("min_xyz") || payload.contains("min");
  if (min_array) {
    const Json& minimum =
        payload.contains("min_xyz") ? payload.at("min_xyz") : payload.at("min");
    const Json* maximum_ptr =
        payload.contains("max_xyz") ? &payload.at("max_xyz")
                                   : (payload.contains("max")
                                          ? &payload.at("max")
                                          : nullptr);
    if (maximum_ptr == nullptr) {
      throw std::invalid_argument(
          "Box requires matching min_xyz and max_xyz");
    }
    const Vec3 minimum_values =
        finite_vector3(minimum, "Box bounds");
    const Vec3 maximum_values =
        finite_vector3(*maximum_ptr, "Box bounds");
    x_min = minimum_values[0];
    y_min = minimum_values[1];
    z_min = minimum_values[2];
    x_max = maximum_values[0];
    y_max = maximum_values[1];
    z_max = maximum_values[2];
  } else {
    const std::optional<double> x_min_value =
        optional_alias_float(payload, {"x_min", "min_x"});
    const std::optional<double> y_min_value =
        optional_alias_float(payload, {"y_min", "min_y"});
    const std::optional<double> z_min_value =
        optional_alias_float(payload, {"z_min", "min_z"});
    const std::optional<double> x_length =
        optional_alias_float(payload, {"x_length", "length_x", "size_x"});
    const std::optional<double> y_length =
        optional_alias_float(payload, {"y_length", "length_y", "size_y"});
    const std::optional<double> z_length =
        optional_alias_float(payload, {"z_length", "length_z", "size_z"});
    const std::optional<double> x_max_value =
        optional_alias_float(payload, {"x_max", "max_x"});
    const std::optional<double> y_max_value =
        optional_alias_float(payload, {"y_max", "max_y"});
    const std::optional<double> z_max_value =
        optional_alias_float(payload, {"z_max", "max_z"});
    if (x_min_value.has_value() &&
        y_min_value.has_value() &&
        z_min_value.has_value()) {
      x_min = *x_min_value;
      y_min = *y_min_value;
      z_min = *z_min_value;
      if (x_max_value && y_max_value && z_max_value) {
        x_max = *x_max_value;
        y_max = *y_max_value;
        z_max = *z_max_value;
      } else if (x_length && y_length && z_length) {
        x_max = x_min + *x_length;
        y_max = y_min + *y_length;
        z_max = z_min + *z_length;
      } else {
        throw std::invalid_argument(
            "Box requires max or length on all three axes");
      }
    } else if (x_length && y_length && z_length) {
      x_min = payload.value(
          "origin_x",
          payload.value("center_x", 0.0));
      y_min = payload.value(
          "origin_y",
          payload.value("center_y", 0.0));
      z_min = payload.value(
          "origin_z",
          payload.value("center_z", 0.0));
      x_max = x_min + *x_length;
      y_max = y_min + *y_length;
      z_max = z_min + *z_length;
    } else {
      throw std::invalid_argument("Missing box domain bounds");
    }
  }
  if (x_max <= x_min || y_max <= y_min || z_max <= z_min) {
    throw std::invalid_argument("Box dimensions must be positive");
  }
  return SourceSolid({
      polygon_boundary_face(
          solid_id + "_X_MIN",
          Json::array({
              {x_min, y_min, z_min},
              {x_min, y_min, z_max},
              {x_min, y_max, z_max},
              {x_min, y_max, z_min}}),
          Vec3(-1, 0, 0)),
      polygon_boundary_face(
          solid_id + "_X_MAX",
          Json::array({
              {x_max, y_min, z_min},
              {x_max, y_max, z_min},
              {x_max, y_max, z_max},
              {x_max, y_min, z_max}}),
          Vec3(1, 0, 0)),
      polygon_boundary_face(
          solid_id + "_Y_MIN",
          Json::array({
              {x_min, y_min, z_min},
              {x_max, y_min, z_min},
              {x_max, y_min, z_max},
              {x_min, y_min, z_max}}),
          Vec3(0, -1, 0)),
      polygon_boundary_face(
          solid_id + "_Y_MAX",
          Json::array({
              {x_min, y_max, z_min},
              {x_min, y_max, z_max},
              {x_max, y_max, z_max},
              {x_max, y_max, z_min}}),
          Vec3(0, 1, 0)),
      polygon_boundary_face(
          solid_id + "_Z_MIN",
          Json::array({
              {x_min, y_min, z_min},
              {x_min, y_max, z_min},
              {x_max, y_max, z_min},
              {x_max, y_min, z_min}}),
          Vec3(0, 0, -1)),
      polygon_boundary_face(
          solid_id + "_Z_MAX",
          Json::array({
              {x_min, y_min, z_max},
              {x_max, y_min, z_max},
              {x_max, y_max, z_max},
              {x_min, y_max, z_max}}),
          Vec3(0, 0, 1)),
  });
}

ROCKBLOCKS_INLINE SourceSolid boundary_faces_from_payload(
    const Json& payload) {
  const Json* geometry =
      payload.contains("geometry") && payload.at("geometry").is_object()
          ? &payload.at("geometry")
          : nullptr;
  const std::vector<const Json*> candidates{
      payload.contains("boundary_faces") ? &payload.at("boundary_faces") : nullptr,
      payload.contains("exterior_faces") ? &payload.at("exterior_faces") : nullptr,
      payload.contains("exterior") ? &payload.at("exterior") : nullptr,
      payload.contains("solid") ? &payload.at("solid") : nullptr,
      geometry && geometry->contains("boundary_faces")
          ? &geometry->at("boundary_faces")
          : nullptr,
      geometry && geometry->contains("exterior_faces")
          ? &geometry->at("exterior_faces")
          : nullptr};
  for (const Json* candidate : candidates) {
    if (candidate == nullptr) {
      continue;
    }
    if (candidate->is_array()) {
      std::vector<SourceBoundaryFace> faces;
      for (std::size_t index = 0; index < candidate->size(); ++index) {
        const Json& item = (*candidate)[index];
        if (!item.is_object()) {
          throw std::invalid_argument(
              "Each boundary face must be an object");
        }
        std::string source_id =
            "B" + [&index] {
              std::ostringstream generated;
              generated << std::setfill('0') << std::setw(4) << index;
              return generated.str();
            }();
        if (item.contains("source_id")) {
          source_id = json_string(item.at("source_id"));
        } else if (item.contains("id")) {
          source_id = json_string(item.at("id"));
        }
        const Json* points =
            item.contains("points_xyz") ? &item.at("points_xyz")
            : item.contains("vertices_xyz") ? &item.at("vertices_xyz")
            : item.contains("outer_loop_xyz") ? &item.at("outer_loop_xyz")
                                             : nullptr;
        if (points == nullptr || !points->is_array()) {
          throw std::invalid_argument(
              "Boundary face requires points_xyz");
        }
        std::optional<Vec3> hint;
        if (item.contains("normal_xyz")) {
          hint = finite_vector3(item.at("normal_xyz"), "normal_xyz");
        }
        faces.push_back(
            polygon_boundary_face(source_id, *points, hint));
      }
      if (faces.empty()) {
        throw std::invalid_argument(
            "Boundary face list must not be empty");
      }
      return SourceSolid(std::move(faces));
    }
    if (candidate->is_object() &&
        (candidate->contains("boundary_faces") ||
         candidate->contains("faces"))) {
      Json nested = Json::object();
      nested["boundary_faces"] =
          candidate->contains("boundary_faces")
              ? candidate->at("boundary_faces")
              : candidate->at("faces");
      return boundary_faces_from_payload(nested);
    }
    throw std::invalid_argument(
        "Boundary exterior has an unsupported type");
  }
  for (const std::string& name : {"box", "box3d", "domain"}) {
    if (payload.contains(name) && payload.at(name).is_object()) {
      return box_solid(payload.at(name));
    }
    if (geometry != nullptr &&
        geometry->contains(name) &&
        geometry->at(name).is_object()) {
      return box_solid(geometry->at(name));
    }
  }
  throw std::invalid_argument(
      "Missing rock exterior (domain, box, or boundary_faces)");
}

ROCKBLOCKS_INLINE std::vector<Json> joint_records(const Json& payload) {
  const Json* geometry =
      payload.contains("geometry") && payload.at("geometry").is_object()
          ? &payload.at("geometry")
          : nullptr;
  for (const std::string& name :
       {"joints", "fractures", "known_joints", "manual_joints"}) {
    if (payload.contains(name)) {
      if (!payload.at(name).is_array()) {
        throw std::invalid_argument(name + " must be a list");
      }
      std::vector<Json> result;
      for (const Json& item : payload.at(name)) {
        if (item.is_object()) {
          result.push_back(item);
        }
      }
      return result;
    }
  }
  if (geometry != nullptr) {
    for (const std::string& name :
         {"joints", "fractures", "known_joints", "manual_joints"}) {
      if (geometry->contains(name)) {
        if (!geometry->at(name).is_array()) {
          throw std::invalid_argument(name + " must be a list");
        }
        std::vector<Json> result;
        for (const Json& item : geometry->at(name)) {
          if (item.is_object()) {
            result.push_back(item);
          }
        }
        return result;
      }
    }
  }
  return {};
}

ROCKBLOCKS_INLINE SourceJoint joint_from_payload(
    const Json& payload,
    std::size_t index) {
  std::string source_id;
  for (const std::string& name :
       {"source_id", "joint_id", "id", "name"}) {
    if (payload.contains(name) && !payload.at(name).is_null()) {
      source_id = payload.at(name).is_string()
                      ? payload.at(name).get<std::string>()
                      : payload.at(name).dump();
      break;
    }
  }
  if (source_id.empty()) {
    std::ostringstream generated;
    generated << "J" << std::setfill('0') << std::setw(4) << index;
    source_id = generated.str();
  }

  Vec3 center = Vec3::Zero();
  if (payload.contains("center")) {
    center = finite_vector3(payload.at("center"), "Joint center");
  } else if (payload.contains("center_xyz")) {
    center = finite_vector3(
        payload.at("center_xyz"),
        "Joint center");
  } else {
    center = Vec3(
        finite_float(
            payload,
            payload.contains("center_x") ? "center_x" : "x"),
        finite_float(
            payload,
            payload.contains("center_y") ? "center_y" : "y"),
        finite_float(
            payload,
            payload.contains("center_z") ? "center_z" : "z"));
  }
  const Vec3 normal = normal_from_payload(payload);
  const LocalFrame frame = right_handed_frame(center, normal);
  std::string shape =
      payload.value("shape", std::string{});
  std::transform(
      shape.begin(),
      shape.end(),
      shape.begin(),
      [](unsigned char character) {
        return static_cast<char>(std::tolower(character));
      });
  if (shape.empty()) {
    if (payload.contains("outer_loop_uv") ||
        payload.contains("outer_loop") ||
        payload.contains("points_uv")) {
      shape = "polygon";
    } else if (payload.contains("radius") ||
               payload.contains("radius_m")) {
      shape = "circle";
    } else if (payload.contains("semi_major") ||
               payload.contains("semi_major_m")) {
      shape = "ellipse";
    } else if (payload.contains("width") ||
               payload.contains("width_m")) {
      shape = "rectangle";
    } else {
      throw std::invalid_argument("Joint shape is missing");
    }
  }

  std::optional<std::string> property_ref;
  if (payload.contains("property_ref") &&
      !payload.at("property_ref").is_null()) {
    property_ref = payload.at("property_ref").is_string()
                       ? payload.at("property_ref").get<std::string>()
                       : payload.at("property_ref").dump();
  }
  std::optional<SurfaceRegion> region;
  if (shape == "circle" || shape == "disc" || shape == "disk") {
    const double radius =
        alias_float(payload, {"radius", "radius_m"}, true);
    const Json segment_value =
        payload.contains("segments")
            ? payload.at("segments")
            : (payload.contains("n_sides")
                   ? payload.at("n_sides")
                   : Json(32));
    region = circle_to_polygon_region(
        frame,
        radius,
        segment_count("segments", segment_value));
  } else if (shape == "ellipse" || shape == "elliptical") {
    const double major = alias_float(
        payload,
        {"semi_major", "semi_major_m", "a"},
        true);
    const double minor = alias_float(
        payload,
        {"semi_minor", "semi_minor_m", "b"},
        true);
    const Json segment_value =
        payload.contains("segments")
            ? payload.at("segments")
            : (payload.contains("n_sides")
                   ? payload.at("n_sides")
                   : Json(32));
    region = ellipse_to_polygon_region(
        frame,
        major,
        minor,
        segment_count("segments", segment_value));
  } else if (shape == "rectangle" || shape == "rect") {
    region = rectangle_to_polygon_region(
        frame,
        alias_float(payload, {"width", "width_m"}, true),
        alias_float(payload, {"height", "height_m"}, true));
  } else if (shape == "polygon" || shape == "poly") {
    const Json* outer =
        payload.contains("outer_loop_uv")
            ? &payload.at("outer_loop_uv")
            : (payload.contains("outer_loop")
                   ? &payload.at("outer_loop")
                   : (payload.contains("points_uv")
                          ? &payload.at("points_uv")
                          : nullptr));
    std::vector<Vec2> points;
    if (outer != nullptr) {
      if (!outer->is_array()) {
        throw std::invalid_argument(
            "Polygon outer loop must be an array");
      }
      for (const Json& point : *outer) {
        if (!point.is_array() || point.size() != 2) {
          throw std::invalid_argument(
              "Polygon outer loop must contain UV rows");
        }
        points.emplace_back(
            finite_json_float(point[0], "UV coordinate"),
            finite_json_float(point[1], "UV coordinate"));
        if (!is_finite(points.back())) {
          throw std::invalid_argument(
              "Polygon outer loop contains non-finite coordinates");
        }
      }
    } else {
      const Json* global =
          payload.contains("points_xyz")
              ? &payload.at("points_xyz")
              : (payload.contains("vertices_xyz")
                     ? &payload.at("vertices_xyz")
                     : nullptr);
      if (global == nullptr || !global->is_array()) {
        throw std::invalid_argument(
            "Polygon joint requires outer_loop_uv or points_xyz");
      }
      for (const Json& point : *global) {
        points.push_back(project_to_uv(
            frame,
            finite_vector3(point, "Polygon joint point")));
      }
    }
    region = PolygonRegion(frame, std::move(points));
  } else {
    throw std::invalid_argument(
        "Unsupported joint shape: " + shape);
  }
  return SourceJoint(
      std::move(source_id),
      std::move(*region),
      std::move(property_ref));
}

ROCKBLOCKS_INLINE SourceModel source_model_from_payload(
    const Json& payload) {
  const std::string unit = resolved_unit(payload);
  SourceSolid solid = boundary_faces_from_payload(payload);
  std::vector<SourceJoint> joints;
  std::set<std::string> joint_ids;
  std::set<std::string> boundary_ids;
  for (const SourceBoundaryFace& face : solid.boundary_faces) {
    if (!boundary_ids.insert(face.source_id).second) {
      throw std::invalid_argument(
          "Duplicate boundary source_id: " + face.source_id);
    }
  }
  const std::vector<Json> records = joint_records(payload);
  for (std::size_t index = 0; index < records.size(); ++index) {
    SourceJoint joint = joint_from_payload(records[index], index);
    if (!joint_ids.insert(joint.source_id).second) {
      throw std::invalid_argument(
          "Duplicate joint source_id: " + joint.source_id);
    }
    if (boundary_ids.contains(joint.source_id)) {
      throw std::invalid_argument(
          "Source ID collision between boundary and joint: " +
          joint.source_id);
    }
    joints.push_back(std::move(joint));
  }
  std::map<std::string, std::string> metadata;
  if (payload.contains("case_name")) {
    metadata["case_name"] = payload.at("case_name").dump();
    if (payload.at("case_name").is_string()) {
      metadata["case_name"] =
          payload.at("case_name").get<std::string>();
    }
  }
  metadata["input_format"] = "json";
  return SourceModel(
      std::move(solid),
      std::move(joints),
      unit,
      std::move(metadata));
}

ROCKBLOCKS_INLINE std::optional<Json> tunnel_from_payload(
    const Json& payload) {
  if (payload.contains("tunnel") &&
      !payload.at("tunnel").is_null()) {
    return payload.at("tunnel");
  }
  if (payload.contains("geometry") &&
      payload.at("geometry").is_object() &&
      payload.at("geometry").contains("tunnel")) {
    return payload.at("geometry").at("tunnel");
  }
  return std::nullopt;
}

ROCKBLOCKS_INLINE std::optional<std::string> build_order_from_payload(
    const Json& payload) {
  const Json* value =
      payload.contains("build_order") ? &payload.at("build_order") : nullptr;
  if (value == nullptr &&
      payload.contains("geometry") &&
      payload.at("geometry").is_object() &&
      payload.at("geometry").contains("build_order")) {
    value = &payload.at("geometry").at("build_order");
  }
  if (value == nullptr) {
    return std::nullopt;
  }
  std::string order =
      value->is_string() ? value->get<std::string>() : value->dump();
  std::transform(
      order.begin(),
      order.end(),
      order.begin(),
      [](unsigned char character) {
        return static_cast<char>(std::tolower(character));
      });
  if (order != "joints_then_tunnel" &&
      order != "tunnel_then_joints") {
    throw std::invalid_argument(
        "Unsupported build_order: " + order);
  }
  return order;
}

ROCKBLOCKS_INLINE std::vector<Json> excavation_records(const Json& payload) {
  const Json* geometry =
      payload.contains("geometry") && payload.at("geometry").is_object()
          ? &payload.at("geometry")
          : nullptr;
  const std::vector<const Json*> candidates{
      payload.contains("excavation_sequence") ? &payload.at("excavation_sequence") : nullptr,
      payload.contains("excavation_stages") ? &payload.at("excavation_stages") : nullptr,
      payload.contains("excavations") ? &payload.at("excavations") : nullptr,
      payload.contains("stages") ? &payload.at("stages") : nullptr,
      geometry && geometry->contains("excavation_sequence") ? &geometry->at("excavation_sequence") : nullptr,
      geometry && geometry->contains("excavation_stages") ? &geometry->at("excavation_stages") : nullptr,
      geometry && geometry->contains("excavations") ? &geometry->at("excavations") : nullptr,
      geometry && geometry->contains("tunnel") ? &geometry->at("tunnel") : nullptr,
      payload.contains("tunnel") ? &payload.at("tunnel") : nullptr,
  };
  for (const Json* candidate : candidates) {
    if (candidate == nullptr || candidate->is_null()) {
      continue;
    }
    if (candidate->is_array()) {
      std::vector<Json> records;
      for (const Json& item : *candidate) {
        if (!item.is_object()) {
          throw std::invalid_argument("Excavation stages must be objects");
        }
        records.push_back(item);
      }
      return records;
    }
    if (candidate->is_object()) {
      if (candidate->contains("stages") && candidate->at("stages").is_array()) {
        std::vector<Json> records;
        for (const Json& item : candidate->at("stages")) {
          if (!item.is_object()) {
            throw std::invalid_argument("Excavation stages must be objects");
          }
          records.push_back(item);
        }
        return records;
      }
      return {*candidate};
    }
  }
  return {};
}

ROCKBLOCKS_INLINE std::vector<ExcavationRequest>
excavation_requests_from_payload(const Json& payload) {
  const std::string unit = resolved_unit(payload);
  const std::vector<Json> records = excavation_records(payload);
  if (records.empty()) {
    return {};
  }
  std::vector<ExcavationRequest> requests;
  std::set<std::string> seen_stage_ids;
  for (std::size_t index = 0; index < records.size(); ++index) {
    const Json& record = records[index];
    std::string stage_id;
    if (record.contains("stage_id") && !record.at("stage_id").is_null()) {
      stage_id = json_string(record.at("stage_id"));
    } else if (record.contains("id") && !record.at("id").is_null()) {
      stage_id = json_string(record.at("id"));
    } else {
      std::ostringstream oss;
      oss << "stage_" << std::setfill('0') << std::setw(3) << (index + 1);
      stage_id = oss.str();
    }
    if (stage_id.empty()) {
      throw std::invalid_argument("Excavation stage_id must not be empty");
    }
    if (!seen_stage_ids.insert(stage_id).second) {
      throw std::invalid_argument("Duplicate excavation stage_id: " + stage_id);
    }

    const Json* profile_json = nullptr;
    for (const char* key : {"tunnel_polygon_xz_m", "polygon_2d_m",
                            "tunnel_polygon_xz", "profile_xz_m",
                            "polygon_xz_m"}) {
      if (record.contains(key) && !record.at(key).is_null()) {
        profile_json = &record.at(key);
        break;
      }
    }

    const double length =
        alias_float(record, {"length", "length_m", "tunnel_length_m"}, true);
    const double axis_angle =
        optional_alias_float(record, {"axis_angle_deg"}).value_or(0.0);

    Vec3 center = Vec3::Zero();
    if (record.contains("center") && record.at("center").is_array()) {
      center = finite_vector3(record.at("center"), "center");
    } else {
      center[0] = optional_alias_float(record, {"center_x"}).value_or(0.0);
      center[1] = optional_alias_float(record, {"center_y"}).value_or(0.0);
      center[2] = optional_alias_float(record, {"center_z"}).value_or(0.0);
    }

    const Json* axis_json = record.contains("axis") ? &record.at("axis") : nullptr;
    const bool axis_is_vec = axis_json != nullptr && axis_json->is_array();
    std::string axis_name = "z";
    Vec3 axis_vec = Vec3::UnitZ();
    if (axis_is_vec) {
      axis_vec = finite_vector3(*axis_json, "axis");
    } else if (axis_json != nullptr) {
      if (!axis_json->is_string()) {
        throw std::invalid_argument(
            "Tunnel axis must be a name or XYZ vector");
      }
      axis_name = axis_json->get<std::string>();
    }

    std::optional<SourceSolid> solid;
    if (profile_json != nullptr) {
      if (!profile_json->is_array()) {
        throw std::invalid_argument("Tunnel polygon profile must be a list");
      }
      std::vector<Vec2> profile_pts;
      profile_pts.reserve(profile_json->size());
      for (const Json& pt : *profile_json) {
        if (!pt.is_array() || pt.size() != 2) {
          throw std::invalid_argument(
              "Tunnel polygon profile points must have 2 coordinates");
        }
        profile_pts.emplace_back(
            finite_json_float(pt[0], "profile_x"),
            finite_json_float(pt[1], "profile_z"));
      }
      solid = axis_is_vec
                  ? tunnel_profile_to_solid(
                        profile_pts, length, axis_vec, axis_angle, center)
                  : tunnel_profile_to_solid(
                        profile_pts, length, axis_name, axis_angle, center);
    } else {
      const double radius =
          alias_float(record, {"radius", "radius_m"}, true);
      const Json* sides_json =
          record.contains("n_sides")
              ? &record.at("n_sides")
              : (record.contains("segments") ? &record.at("segments") : nullptr);
      if (sides_json == nullptr) {
        throw std::invalid_argument(
            "n_sides must be provided for a circular tunnel");
      }
      const std::size_t n_sides = segment_count("n_sides", *sides_json);
      solid = axis_is_vec
                  ? circular_tunnel_to_solid(
                        radius, n_sides, length, axis_vec, axis_angle, center)
                  : circular_tunnel_to_solid(
                        radius, n_sides, length, axis_name, axis_angle, center);
    }

    std::optional<std::array<double, 3>> shift_xyz;
    if (record.contains("origin_shift_xyz") &&
        !record.at("origin_shift_xyz").is_null()) {
      const Vec3 sv =
          finite_vector3(record.at("origin_shift_xyz"), "origin_shift_xyz");
      shift_xyz = std::array<double, 3>{sv[0], sv[1], sv[2]};
    }
    requests.emplace_back(
        std::move(stage_id), std::move(*solid), unit, shift_xyz);
  }
  return requests;
}

ROCKBLOCKS_INLINE Json load_json(const std::filesystem::path& path) {
  std::ifstream stream(path);
  if (!stream) {
    throw std::runtime_error("Could not open file");
  }
  Json payload;
  stream >> payload;
  return payload;
}

}  // namespace detail

class JsonModelReader {
 public:
  ROCKBLOCKS_INLINE OperationResult<SourceModel> read(
      const std::filesystem::path& path) const {
    detail::Json payload;
    try {
      payload = detail::load_json(path);
    } catch (const std::exception& exception) {
      return detail::failed(
          "MODEL_FILE_READ_FAILED",
          "Could not read JSON model " + path.string() + ": " +
              exception.what());
    }
    if (!payload.is_object()) {
      return detail::failed(
          "INVALID_MODEL_SCHEMA",
          "JSON model root must be an object");
    }
    try {
      return OperationResult<SourceModel>::ok(
          detail::source_model_from_payload(payload));
    } catch (const std::exception& exception) {
      return detail::failed(
          "INVALID_MODEL_INPUT",
          exception.what());
    }
  }

  ROCKBLOCKS_INLINE OperationResult<ModelInputBundle> read_bundle(
      const std::filesystem::path& path) const {
    detail::Json payload;
    try {
      payload = detail::load_json(path);
    } catch (const std::exception& exception) {
      return detail::bundle_failed(
          OperationStatus::Failed,
          "MODEL_FILE_READ_FAILED",
          "Could not read JSON model " + path.string() + ": " +
              exception.what());
    }
    if (!payload.is_object()) {
      return detail::bundle_failed(
          OperationStatus::Failed,
          "INVALID_MODEL_SCHEMA",
          "JSON model root must be an object");
    }
    try {
      return OperationResult<ModelInputBundle>::ok(
          ModelInputBundle(
              detail::source_model_from_payload(payload),
              detail::tunnel_from_payload(payload),
              detail::build_order_from_payload(payload),
              detail::excavation_requests_from_payload(payload)));
    } catch (const std::exception& exception) {
      return detail::bundle_failed(
          OperationStatus::Failed,
          "INVALID_MODEL_INPUT",
          exception.what());
    }
  }

  ROCKBLOCKS_INLINE OperationResult<ModelInputBundle> read_scenario(
      const std::filesystem::path& path) const {
    return read_bundle(path);
  }
};

using StructuredJsonModelReader = JsonModelReader;
using DloJsonModelReader = JsonModelReader;
using DloModelReader = JsonModelReader;

class FileModelReader {
 public:
  ROCKBLOCKS_INLINE OperationResult<SourceModel> read(
      const std::filesystem::path& path) const {
    std::string extension = path.extension().string();
    std::transform(
        extension.begin(),
        extension.end(),
        extension.begin(),
        [](unsigned char character) {
          return static_cast<char>(std::tolower(character));
        });
    if (extension == ".json") {
      return JsonModelReader{}.read(path);
    }
    return detail::failed(
        "UNSUPPORTED_MODEL_FORMAT",
        "Unsupported model input format: " +
            (path.extension().empty()
                 ? std::string("(none)")
                 : path.extension().string()));
  }

  ROCKBLOCKS_INLINE OperationResult<ModelInputBundle> read_bundle(
      const std::filesystem::path& path) const {
    std::string extension = path.extension().string();
    std::transform(
        extension.begin(),
        extension.end(),
        extension.begin(),
        [](unsigned char character) {
          return static_cast<char>(std::tolower(character));
        });
    if (extension == ".json") {
      return JsonModelReader{}.read_bundle(path);
    }
    return detail::bundle_failed(
        OperationStatus::Failed,
        "UNSUPPORTED_MODEL_FORMAT",
        "Unsupported model input format: " +
            (path.extension().empty()
                 ? std::string("(none)")
                 : path.extension().string()));
  }
};

using ModelReaderImpl = FileModelReader;
using ScenarioModelReader = JsonModelReader;

}  // namespace rockblocks::io
