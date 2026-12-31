#pragma once

#include <cmath>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

namespace rockblocks {

struct RepairPolicy {
  std::string policy_id = "p0-repair";
  bool enabled = false;
  int maximum_attempts = 0;
  double maximum_displacement_m = 0.0;
  std::vector<std::string> allowed_operation_codes;

  RepairPolicy() = default;

  RepairPolicy(
      std::string id,
      bool repair_enabled,
      int attempts,
      double displacement,
      std::vector<std::string> operation_codes)
      : policy_id(std::move(id)),
        enabled(repair_enabled),
        maximum_attempts(attempts),
        maximum_displacement_m(displacement),
        allowed_operation_codes(std::move(operation_codes)) {
    if (maximum_attempts < 0) {
      throw std::invalid_argument(
          "maximum_attempts must be non-negative");
    }
    if (!std::isfinite(maximum_displacement_m) ||
        maximum_displacement_m < 0.0) {
      throw std::invalid_argument(
          "maximum_displacement_m must be finite and non-negative");
    }
  }
};

}  // namespace rockblocks
