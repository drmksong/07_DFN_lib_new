#pragma once

#include <string>
#include <utility>

namespace rockblocks {

struct NormalizationPolicy {
  std::string policy_id = "p0";
  bool allow_coordinate_changes = false;
  bool allow_vertex_snapping = false;
  bool allow_coplanar_consolidation = false;
  bool require_source_compatibility = true;
  bool allow_origin_shift = false;

  NormalizationPolicy() = default;

  NormalizationPolicy(
      std::string id,
      bool coordinate_changes,
      bool vertex_snapping,
      bool coplanar_consolidation,
      bool source_compatibility,
      bool origin_shift = false)
      : policy_id(std::move(id)),
        allow_coordinate_changes(coordinate_changes),
        allow_vertex_snapping(vertex_snapping),
        allow_coplanar_consolidation(coplanar_consolidation),
        require_source_compatibility(source_compatibility),
        allow_origin_shift(origin_shift) {}
};

}  // namespace rockblocks
