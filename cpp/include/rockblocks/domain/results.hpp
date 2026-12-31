#pragma once

#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/enums.hpp>
#include <rockblocks/domain/diagnostics.hpp>

namespace rockblocks {

template <typename T>
struct OperationResult {
  OperationStatus status;
  std::optional<T> value;
  std::vector<Diagnostic> diagnostics;
  std::vector<std::string> artifact_refs;

  OperationResult(
      OperationStatus operation_status,
      std::optional<T> operation_value,
      std::vector<Diagnostic> operation_diagnostics = {},
      std::vector<std::string> artifacts = {})
      : status(operation_status),
        value(std::move(operation_value)),
        diagnostics(std::move(operation_diagnostics)),
        artifact_refs(std::move(artifacts)) {
    if (status != OperationStatus::Success && value.has_value()) {
      throw std::invalid_argument(
          "Non-SUCCESS OperationResult cannot carry a value");
    }
  }

  bool succeeded() const {
    return status == OperationStatus::Success;
  }

  bool is_success() const {
    return succeeded();
  }

  static OperationResult ok(
      T result,
      std::vector<Diagnostic> operation_diagnostics = {},
      std::vector<std::string> artifacts = {}) {
    return {
        OperationStatus::Success,
        std::move(result),
        std::move(operation_diagnostics),
        std::move(artifacts)};
  }

  static OperationResult fail(
      OperationStatus failure_status,
      std::vector<Diagnostic> operation_diagnostics = {},
      std::vector<std::string> artifacts = {}) {
    if (failure_status == OperationStatus::Success) {
      throw std::invalid_argument("fail() cannot use Success");
    }
    return {
        failure_status,
        std::nullopt,
        std::move(operation_diagnostics),
        std::move(artifacts)};
  }

  static OperationResult stop(
      OperationStatus failure_status,
      std::vector<Diagnostic> operation_diagnostics = {},
      std::vector<std::string> artifacts = {}) {
    return fail(
        failure_status,
        std::move(operation_diagnostics),
        std::move(artifacts));
  }
};

}  // namespace rockblocks
