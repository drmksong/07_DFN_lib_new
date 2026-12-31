#pragma once

#include <array>
#include <cmath>
#include <optional>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/enums.hpp>
#include <rockblocks/domain/geometry.hpp>
#include <rockblocks/domain/provenance.hpp>

namespace rockblocks {

struct CuttingSurface {
  SurfaceId surface_id;
  SurfaceRegion region;
  SourceReference source;
  std::set<BoundaryRole> boundary_roles;

  CuttingSurface(
      SurfaceId id,
      SurfaceRegion surface_region,
      SourceReference reference,
      std::set<BoundaryRole> roles)
      : surface_id(id),
        region(std::move(surface_region)),
        source(std::move(reference)),
        boundary_roles(std::move(roles)) {}
};

struct WorkingModel {
  std::string model_revision;
  std::vector<CuttingSurface> surfaces;
  std::string source_model_ref;
  std::vector<ChangeRecord> change_records;
  std::optional<std::array<double, 3>> origin_shift_xyz;

  WorkingModel(
      std::string revision,
      std::vector<CuttingSurface> cutting_surfaces,
      std::string source_ref,
      std::vector<ChangeRecord> records,
      std::optional<std::array<double, 3>> shift = std::nullopt)
      : model_revision(std::move(revision)),
        surfaces(std::move(cutting_surfaces)),
        source_model_ref(std::move(source_ref)),
        change_records(std::move(records)),
        origin_shift_xyz(shift) {
    if (origin_shift_xyz.has_value()) {
      for (double component : *origin_shift_xyz) {
        if (!std::isfinite(component)) {
          throw std::invalid_argument(
              "origin_shift_xyz must contain three finite coordinates");
        }
      }
    }
  }
};

}  // namespace rockblocks
