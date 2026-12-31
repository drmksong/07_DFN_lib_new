#pragma once

#include <algorithm>
#include <cctype>
#include <cmath>
#include <set>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/normalization/service.hpp>
#include <rockblocks/repair/policy.hpp>

namespace rockblocks {

struct RepairProposal {
  std::string proposal_id;
  std::string operation_code;
  std::vector<std::string> affected_object_refs;
  std::vector<SourceId> source_ids;
  std::string change_artifact_ref;
  std::vector<std::string> affected_stage_names;
  double maximum_displacement_m;
  std::string rationale;

  RepairProposal(
      std::string id,
      std::string operation,
      std::vector<std::string> objects,
      std::vector<SourceId> sources,
      std::string artifact,
      std::vector<std::string> stages,
      double displacement,
      std::string reason)
      : proposal_id(std::move(id)),
        operation_code(std::move(operation)),
        affected_object_refs(std::move(objects)),
        source_ids(std::move(sources)),
        change_artifact_ref(std::move(artifact)),
        affected_stage_names(std::move(stages)),
        maximum_displacement_m(displacement),
        rationale(std::move(reason)) {
    if (!std::isfinite(maximum_displacement_m) ||
        maximum_displacement_m < 0.0) {
      throw std::invalid_argument(
          "maximum_displacement_m must be finite and non-negative");
    }
  }
};

namespace repair_detail {

ROCKBLOCKS_INLINE std::string uppercase(std::string value) {
  std::transform(
      value.begin(),
      value.end(),
      value.begin(),
      [](unsigned char character) {
        return static_cast<char>(std::toupper(character));
      });
  return value;
}

ROCKBLOCKS_INLINE std::string next_revision(
    const std::string& revision) {
  const std::size_t position = revision.rfind("-r");
  if (position != std::string::npos) {
    const std::string suffix = revision.substr(position + 2);
    if (!suffix.empty() &&
        std::all_of(suffix.begin(), suffix.end(), [](char value) {
          return value >= '0' && value <= '9';
        })) {
      return revision.substr(0, position + 2) +
             std::to_string(std::stoll(suffix) + 1);
    }
  }
  return revision + "-r1";
}

ROCKBLOCKS_INLINE bool is_destructive(const RepairProposal& proposal) {
  const std::string text =
      uppercase(proposal.proposal_id + " " + proposal.rationale);
  return text.find("CLOSE_ROCK_BRIDGE") != std::string::npos ||
         text.find("COLLAPSE_THIN_BLOCK") != std::string::npos ||
         text.find("MERGE_DISTINCT_JOINTS") != std::string::npos ||
         text.find("DESTRUCTIVE") != std::string::npos;
}

}  // namespace repair_detail

class RepairService {
 public:
  RepairService() = default;

  explicit RepairService(
      GeometryBackend backend,
      NormalizationService normalization = NormalizationService{})
      : backend_(std::move(backend)),
        normalization_(std::move(normalization)) {}

  ROCKBLOCKS_INLINE OperationResult<std::vector<RepairProposal>> propose(
      const WorkingModel&,
      const std::vector<Diagnostic>& diagnostics,
      const RepairPolicy& policy) const {
    if (!policy.enabled) {
      return OperationResult<std::vector<RepairProposal>>::ok({});
    }
    if (!backend_.capabilities().multi_surface_vertices &&
        !backend_.capabilities().multi_surface_edges &&
        !backend_.capabilities().coplanar_overlaps) {
      return OperationResult<std::vector<RepairProposal>>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_GEOMETRY",
              "repair.service",
              "Automated repair is not implemented in P0")});
    }
    std::vector<RepairProposal> proposals;
    const std::set<std::string> allowed(
        policy.allowed_operation_codes.begin(),
        policy.allowed_operation_codes.end());
    for (std::size_t index = 0; index < diagnostics.size(); ++index) {
      const Diagnostic& diagnostic = diagnostics[index];
      const std::set<std::string> actions(
          diagnostic.suggested_actions.begin(),
          diagnostic.suggested_actions.end());
      if ((diagnostic.code == "VERTEX_MERGE_CONFLICT" ||
           diagnostic.code == "UNCERTAIN_GEOMETRIC_PREDICATE" ||
           diagnostic.code == "INVALID_EDGE_INCIDENCE") &&
          actions.contains("RECOMPUTE_SHARED_VERTEX") &&
          allowed.contains("RECOMPUTE_SHARED_VERTEX") &&
          !diagnostic.source_ids.empty()) {
        proposals.emplace_back(
            "recompute-vertex-" + std::to_string(index + 1),
            "RECOMPUTE_SHARED_VERTEX",
            diagnostic.object_refs,
            diagnostic.source_ids,
            "repairs/proposal_" + std::to_string(index + 1) + ".json",
            std::vector<std::string>{
                "surface_intersections",
                "trace_network",
                "vertices",
                "edges"},
            std::min(
                policy.maximum_displacement_m,
                backend_.tolerances().snap_limit_m),
            "Recompute shared intersection vertex from supporting planes for identical geometric event");
      } else if (
          actions.contains("ALIGN_COPLANAR_BOUNDARY") &&
          allowed.contains("ALIGN_COPLANAR_BOUNDARY") &&
          !diagnostic.source_ids.empty()) {
        proposals.emplace_back(
            "align-coplanar-" + std::to_string(index + 1),
            "ALIGN_COPLANAR_BOUNDARY",
            diagnostic.object_refs,
            diagnostic.source_ids,
            "repairs/proposal_" + std::to_string(index + 1) + ".json",
            std::vector<std::string>{
                "surface_intersections",
                "trace_network",
                "vertices",
                "edges"},
            std::min(
                policy.maximum_displacement_m,
                backend_.tolerances().snap_limit_m),
            "Align coplanar boundary segments within policy displacement bound");
      }
    }
    return OperationResult<std::vector<RepairProposal>>::ok(
        std::move(proposals));
  }

  ROCKBLOCKS_INLINE OperationResult<WorkingModel> apply(
      const RepairProposal& proposal,
      const WorkingModel& working,
      const RepairPolicy& policy) const {
    if (!policy.enabled) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REPAIR_POLICY_VIOLATION",
              "repair.service",
              "Repair policy is disabled",
              Severity::Error)});
    }
    if (!backend_.capabilities().multi_surface_vertices &&
        !backend_.capabilities().multi_surface_edges &&
        !backend_.capabilities().coplanar_overlaps) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Unsupported,
          {geometry_detail::diagnostic(
              "UNSUPPORTED_GEOMETRY",
              "repair.service",
              "Repair application is not implemented in P0")});
    }
    const std::set<std::string> supported{
        "RECOMPUTE_SHARED_VERTEX",
        "ALIGN_COPLANAR_BOUNDARY"};
    if (!supported.contains(proposal.operation_code)) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REPAIR_POLICY_VIOLATION",
              "repair.service",
              "Repair operation is not a supported P1 repair operation",
              Severity::Error,
              proposal.affected_object_refs,
              proposal.source_ids)});
    }
    if (std::find(
            policy.allowed_operation_codes.begin(),
            policy.allowed_operation_codes.end(),
            proposal.operation_code) ==
        policy.allowed_operation_codes.end()) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REPAIR_POLICY_VIOLATION",
              "repair.service",
              "Repair operation is outside allowed_operation_codes",
              Severity::Error,
              proposal.affected_object_refs,
              proposal.source_ids)});
    }
    if (proposal.maximum_displacement_m >
            policy.maximum_displacement_m ||
        proposal.maximum_displacement_m >
            backend_.tolerances().snap_limit_m) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REPAIR_POLICY_VIOLATION",
              "repair.service",
              "Repair proposal exceeds the configured displacement bound",
              Severity::Error,
              proposal.affected_object_refs,
              proposal.source_ids)});
    }
    if (proposal.change_artifact_ref.empty()) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REPAIR_POLICY_VIOLATION",
              "repair.service",
              "Repair proposal requires a non-empty change_artifact_ref",
              Severity::Error)});
    }
    if (proposal.source_ids.empty()) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REPAIR_POLICY_VIOLATION",
              "repair.service",
              "Repair proposal requires source_ids provenance",
              Severity::Error)});
    }
    if (repair_detail::is_destructive(proposal)) {
      return OperationResult<WorkingModel>::fail(
          OperationStatus::Failed,
          {geometry_detail::diagnostic(
              "REPAIR_POLICY_VIOLATION",
              "repair.service",
              "Destructive repair proposal is rejected",
              Severity::Error,
              proposal.affected_object_refs,
              proposal.source_ids)});
    }
    std::set<std::string> known_surface_refs;
    for (const CuttingSurface& surface : working.surfaces) {
      known_surface_refs.insert(
          "surface:" + std::to_string(surface.surface_id));
    }
    for (const std::string& ref : proposal.affected_object_refs) {
      if (ref.starts_with("surface:") &&
          !known_surface_refs.contains(ref)) {
        return OperationResult<WorkingModel>::fail(
            OperationStatus::Failed,
            {geometry_detail::diagnostic(
                "REVISION_MISMATCH",
                "repair.service",
                "Repair proposal references unknown " + ref,
                Severity::Error)});
      }
    }
    const std::string revision =
        repair_detail::next_revision(working.model_revision);
    std::vector<ChangeRecord> records = working.change_records;
    records.emplace_back(
        proposal.proposal_id,
        policy.policy_id,
        proposal.operation_code,
        proposal.source_ids,
        proposal.affected_object_refs,
        std::nullopt,
        proposal.change_artifact_ref,
        proposal.maximum_displacement_m,
        proposal.rationale);
    WorkingModel repaired(
        revision,
        working.surfaces,
        working.source_model_ref,
        std::move(records),
        working.origin_shift_xyz);
    return OperationResult<WorkingModel>::ok(
        std::move(repaired),
        {geometry_detail::diagnostic(
            "REPAIR_APPLIED",
            "repair.service",
            "Applied " + proposal.operation_code +
                " (" + proposal.proposal_id +
                "); revision updated to " + revision,
            Severity::Info,
            proposal.affected_object_refs,
            proposal.source_ids)},
        {proposal.change_artifact_ref});
  }

 private:
  GeometryBackend backend_;
  [[maybe_unused]] NormalizationService normalization_;
};

}  // namespace rockblocks
