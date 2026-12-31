#pragma once

#include <algorithm>
#include <set>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/reconstruction/shell_grouping.hpp>

namespace rockblocks {

class RegionClassifier {
 public:
  RegionClassifier() = default;

  explicit RegionClassifier(GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE OperationResult<CandidateBlockSystem> classify(
      const ShellGroupingResult& grouping,
      const FaceArrangement& arrangement,
      const WorkingModel& working) const;

 private:
  GeometryBackend backend_;
};

ROCKBLOCKS_INLINE OperationResult<CandidateBlockSystem>
RegionClassifier::classify(
    const ShellGroupingResult& grouping,
    const FaceArrangement& arrangement,
    const WorkingModel& working) const {
  if (grouping.model_revision != working.model_revision) {
    return OperationResult<CandidateBlockSystem>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "reconstruction.region_classification",
            "Shell grouping and working model revisions differ",
            Severity::Error)});
  }
  if (arrangement.model_revision != working.model_revision) {
    return OperationResult<CandidateBlockSystem>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "REVISION_MISMATCH",
            "reconstruction.region_classification",
            "Face arrangement and working model revisions differ",
            Severity::Error)});
  }
  std::map<ShellId, const Shell*> shells;
  for (const Shell& shell : grouping.shells) {
    shells.emplace(shell.shell_id, &shell);
  }
  std::vector<BlockCandidate> blocks;
  std::vector<Shell> normalized_shells;
  std::set<ShellId> included;
  std::set<std::vector<FaceId>> seen_face_sets;
  for (const Shell& shell : grouping.shells) {
    const auto volume =
        grouping.signed_volume_m3_by_shell.find(shell.shell_id);
    if (volume == grouping.signed_volume_m3_by_shell.end()) {
      return OperationResult<CandidateBlockSystem>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "reconstruction.region_classification",
              "Missing signed volume entry for shell " +
                  std::to_string(shell.shell_id),
              Severity::Error)});
    }
    const auto contained_it =
        grouping.contained_shell_ids_by_shell.find(shell.shell_id);
    const std::vector<ShellId> contained =
        contained_it ==
                grouping.contained_shell_ids_by_shell.end()
            ? std::vector<ShellId>{}
            : contained_it->second;
    if (!contained.empty() &&
        !backend_.capabilities().multiple_shells) {
      return OperationResult<CandidateBlockSystem>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_MULTIPLE_SHELLS",
              "reconstruction.region_classification",
              "P0 does not support cavity or multiple-shell blocks")});
    }
    if (volume->second <= 0.0) {
      continue;
    }
    std::vector<ShellId> direct_cavities;
    if (backend_.capabilities().multiple_shells &&
        !contained.empty()) {
      std::set<ShellId> nested_positive_contained;
      for (ShellId middle : contained) {
        const auto middle_volume =
            grouping.signed_volume_m3_by_shell.find(middle);
        if (middle_volume ==
                grouping.signed_volume_m3_by_shell.end() ||
            middle_volume->second <= 0.0) {
          continue;
        }
        const auto grandchildren =
            grouping.contained_shell_ids_by_shell.find(middle);
        if (grandchildren !=
            grouping.contained_shell_ids_by_shell.end()) {
          nested_positive_contained.insert(
              grandchildren->second.begin(),
              grandchildren->second.end());
        }
      }
      for (ShellId cavity : contained) {
        const auto cavity_volume =
            grouping.signed_volume_m3_by_shell.find(cavity);
        if (cavity_volume !=
                grouping.signed_volume_m3_by_shell.end() &&
            cavity_volume->second < 0.0 &&
            !nested_positive_contained.contains(cavity)) {
          direct_cavities.push_back(cavity);
        }
      }
      std::sort(direct_cavities.begin(), direct_cavities.end());
    }
    if (included.insert(shell.shell_id).second) {
      normalized_shells.push_back(shell);
    }
    for (ShellId cavity : direct_cavities) {
      if (included.insert(cavity).second &&
          shells.contains(cavity)) {
        normalized_shells.push_back(*shells.at(cavity));
      }
    }
    std::vector<FaceId> face_ids;
    for (const FaceUse& use : shell.face_uses) {
      face_ids.push_back(use.face_id);
    }
    std::sort(face_ids.begin(), face_ids.end());
    if (!seen_face_sets.insert(face_ids).second) {
      return OperationResult<CandidateBlockSystem>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "INVALID_EDGE_INCIDENCE",
              "reconstruction.region_classification",
              "Duplicate block candidate shell detected",
              Severity::Error)});
    }
    blocks.emplace_back(
        static_cast<BlockId>(blocks.size()),
        shell.shell_id,
        std::move(direct_cavities));
  }
  if (blocks.empty()) {
    return OperationResult<CandidateBlockSystem>::fail(
        OperationStatus::Failed,
        {geometry_detail::diagnostic(
            "UNCOVERED_REGION",
            "reconstruction.region_classification",
            "No rock-interior shell candidate was classified",
            Severity::Error)});
  }
  return OperationResult<CandidateBlockSystem>::ok(
      CandidateBlockSystem(
          arrangement,
          std::move(normalized_shells),
          std::move(blocks),
          working.model_revision));
}

}  // namespace rockblocks
