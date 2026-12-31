#pragma once

#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>

namespace rockblocks {

struct Diagnostic {
  std::string code;
  Severity severity;
  std::string stage;
  std::string message;
  std::vector<std::string> object_refs;
  std::vector<SourceId> source_ids;
  std::vector<std::string> evidence_refs;
  std::vector<std::string> suggested_actions;

  Diagnostic(
      std::string diagnostic_code,
      Severity diagnostic_severity,
      std::string diagnostic_stage,
      std::string diagnostic_message,
      std::vector<std::string> objects = {},
      std::vector<SourceId> sources = {},
      std::vector<std::string> evidence = {},
      std::vector<std::string> actions = {})
      : code(std::move(diagnostic_code)),
        severity(diagnostic_severity),
        stage(std::move(diagnostic_stage)),
        message(std::move(diagnostic_message)),
        object_refs(std::move(objects)),
        source_ids(std::move(sources)),
        evidence_refs(std::move(evidence)),
        suggested_actions(std::move(actions)) {}
};

}  // namespace rockblocks
