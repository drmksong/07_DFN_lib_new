#pragma once

#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/domain/geometry.hpp>

namespace rockblocks {

struct SourceJoint {
  SourceId source_id;
  SurfaceRegion region;
  std::optional<std::string> property_ref;

  SourceJoint(
      SourceId source,
      SurfaceRegion joint_region,
      std::optional<std::string> property = std::nullopt)
      : source_id(std::move(source)),
        region(std::move(joint_region)),
        property_ref(std::move(property)) {}
};

struct SourceBoundaryFace {
  SourceId source_id;
  PolygonRegion region;

  SourceBoundaryFace(SourceId source, PolygonRegion face_region)
      : source_id(std::move(source)), region(std::move(face_region)) {}
};

struct SourceSolid {
  std::vector<SourceBoundaryFace> boundary_faces;

  explicit SourceSolid(std::vector<SourceBoundaryFace> faces = {})
      : boundary_faces(std::move(faces)) {}
};

struct SourceModel {
  SourceSolid solid;
  std::vector<SourceJoint> joints;
  std::string length_unit;
  std::map<std::string, std::string> metadata;

  SourceModel(
      SourceSolid source_solid,
      std::vector<SourceJoint> source_joints,
      std::string unit,
      std::map<std::string, std::string> source_metadata)
      : solid(std::move(source_solid)),
        joints(std::move(source_joints)),
        length_unit(std::move(unit)),
        metadata(std::move(source_metadata)) {
    if (length_unit != "m" && length_unit != "mm" && length_unit != "cm") {
      throw std::invalid_argument("Unsupported length unit: " + length_unit);
    }
  }
};

}  // namespace rockblocks
