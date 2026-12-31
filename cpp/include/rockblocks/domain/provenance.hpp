#pragma once

#include <cmath>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/ids.hpp>

namespace rockblocks {

struct SourceReference {
  std::vector<SourceId> source_ids;
  std::vector<std::string> parent_object_refs;

  SourceReference(
      std::vector<SourceId> sources = {},
      std::vector<std::string> parent_refs = {})
      : source_ids(std::move(sources)),
        parent_object_refs(std::move(parent_refs)) {}
};

struct ChangeRecord {
  std::string change_id;
  std::string policy_id;
  std::string operation_code;
  std::vector<SourceId> source_ids;
  std::vector<std::string> affected_object_refs;
  std::optional<std::string> before_artifact_ref;
  std::optional<std::string> after_artifact_ref;
  double max_displacement_m;
  std::string description;

  ChangeRecord(
      std::string id,
      std::string policy,
      std::string operation,
      std::vector<SourceId> sources,
      std::vector<std::string> affected_refs,
      std::optional<std::string> before_ref,
      std::optional<std::string> after_ref,
      double maximum_displacement,
      std::string change_description)
      : change_id(std::move(id)),
        policy_id(std::move(policy)),
        operation_code(std::move(operation)),
        source_ids(std::move(sources)),
        affected_object_refs(std::move(affected_refs)),
        before_artifact_ref(std::move(before_ref)),
        after_artifact_ref(std::move(after_ref)),
        max_displacement_m(maximum_displacement),
        description(std::move(change_description)) {
    if (!std::isfinite(max_displacement_m) || max_displacement_m < 0.0) {
      throw std::invalid_argument(
          "ChangeRecord max_displacement_m must be finite and non-negative");
    }
  }
};

}  // namespace rockblocks
