#pragma once

#include <cstdint>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/enums.hpp>
#include <rockblocks/domain/diagnostics.hpp>

namespace rockblocks {

struct CheckResult {
  std::string check_id;
  CheckStatus status;
  std::string method;
  std::vector<Diagnostic> diagnostics;
  std::vector<std::string> evidence_refs;

  CheckResult(
      std::string id,
      CheckStatus check_status,
      std::string check_method,
      std::vector<Diagnostic> check_diagnostics = {},
      std::vector<std::string> evidence = {})
      : check_id(std::move(id)),
        status(check_status),
        method(std::move(check_method)),
        diagnostics(std::move(check_diagnostics)),
        evidence_refs(std::move(evidence)) {}
};

struct VerificationProfile {
  std::string profile_id;
  std::vector<std::string> required_check_ids;
  std::int64_t maximum_reference_cells;

  VerificationProfile(
      std::string id,
      std::vector<std::string> required_checks,
      std::int64_t maximum_cells)
      : profile_id(std::move(id)),
        required_check_ids(std::move(required_checks)),
        maximum_reference_cells(maximum_cells) {
    if (profile_id.empty()) {
      throw std::invalid_argument(
          "VerificationProfile.profile_id must not be empty");
    }
    const std::set<std::string> unique_checks(
        required_check_ids.begin(),
        required_check_ids.end());
    if (unique_checks.size() != required_check_ids.size()) {
      throw std::invalid_argument(
          "VerificationProfile has duplicate check IDs");
    }
    if (maximum_reference_cells < 0) {
      throw std::invalid_argument(
          "maximum_reference_cells must be non-negative");
    }
  }
};

struct VerificationReport {
  std::string profile_id;
  std::string model_revision;
  std::vector<CheckResult> checks;

  VerificationReport(
      std::string verification_profile,
      std::string revision,
      std::vector<CheckResult> check_results)
      : profile_id(std::move(verification_profile)),
        model_revision(std::move(revision)),
        checks(std::move(check_results)) {}
};

}  // namespace rockblocks
