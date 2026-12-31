#pragma once

#include <array>
#include <cmath>
#include <optional>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/ids.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/embedding.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/domain/working.hpp>

namespace rockblocks {

struct BlockLineageEntry {
  std::vector<BlockId> parent_block_ids;
  std::vector<BlockId> child_block_ids;
  std::string change_type;

  BlockLineageEntry(
      std::vector<BlockId> parents,
      std::vector<BlockId> children,
      std::string type)
      : parent_block_ids(std::move(parents)),
        child_block_ids(std::move(children)),
        change_type(std::move(type)) {
    if (change_type != "unchanged" &&
        change_type != "modified" &&
        change_type != "removed" &&
        change_type != "split") {
      throw std::invalid_argument(
          "Unsupported lineage change_type: " + change_type);
    }
  }
};

struct ExcavationRequest {
  std::string stage_id;
  SourceSolid excavation_solid;
  std::string length_unit = "m";
  std::optional<std::array<double, 3>> origin_shift_xyz = std::nullopt;

  ExcavationRequest(
      std::string id,
      SourceSolid solid,
      std::string unit = "m",
      std::optional<std::array<double, 3>> shift = std::nullopt)
      : stage_id(std::move(id)),
        excavation_solid(std::move(solid)),
        length_unit(std::move(unit)),
        origin_shift_xyz(shift) {
    if (length_unit != "m" && length_unit != "mm" && length_unit != "cm") {
      throw std::invalid_argument("Unsupported length unit: " + length_unit);
    }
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

struct ExcavationCandidateResult {
  CandidateBlockSystem candidate_system;
  std::vector<BlockLineageEntry> lineage;
  std::vector<std::pair<std::string, double>> stage_durations_s;

  ExcavationCandidateResult(
      CandidateBlockSystem system,
      std::vector<BlockLineageEntry> entries = {},
      std::vector<std::pair<std::string, double>> durations = {})
      : candidate_system(std::move(system)),
        lineage(std::move(entries)),
        stage_durations_s(std::move(durations)) {}
};

struct ExcavationValidationResult {
  ExcavationCandidateResult candidate_result;
  ValidatedBlockSystem validated_system;
  WorkingModel working_model;
  std::optional<FractureEmbeddingResult> embedding;

  ExcavationValidationResult(
      ExcavationCandidateResult candidate,
      ValidatedBlockSystem validated,
      WorkingModel working,
      std::optional<FractureEmbeddingResult> embedded = std::nullopt)
      : candidate_result(std::move(candidate)),
        validated_system(std::move(validated)),
        working_model(std::move(working)),
        embedding(std::move(embedded)) {}

  const ExcavationCandidateResult& candidate() const {
    return candidate_result;
  }

  const std::vector<BlockLineageEntry>& lineage() const {
    return candidate_result.lineage;
  }
};

struct ExcavationSequenceResult {
  std::vector<ExcavationValidationResult> steps;

  explicit ExcavationSequenceResult(
      std::vector<ExcavationValidationResult> sequence_steps = {})
      : steps(std::move(sequence_steps)) {}

  const ValidatedBlockSystem& final_validated_system() const {
    if (steps.empty()) {
      throw std::invalid_argument("Excavation sequence contains no steps");
    }
    return steps.back().validated_system;
  }

  const ValidatedBlockSystem& validated_system() const {
    return final_validated_system();
  }

  std::size_t size() const { return steps.size(); }
  bool empty() const { return steps.empty(); }
};

}  // namespace rockblocks
