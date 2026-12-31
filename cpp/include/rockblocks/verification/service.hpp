#pragma once

#include <algorithm>
#include <cstdint>
#include <map>
#include <set>
#include <span>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/config.hpp>
#include <rockblocks/core/enums.hpp>
#include <rockblocks/domain/blocks.hpp>
#include <rockblocks/domain/diagnostics.hpp>
#include <rockblocks/domain/results.hpp>
#include <rockblocks/domain/source.hpp>
#include <rockblocks/domain/verification.hpp>
#include <rockblocks/domain/working.hpp>
#include <rockblocks/geometry/backend.hpp>
#include <rockblocks/verification/block_checks.hpp>
#include <rockblocks/verification/geometry_checks.hpp>
#include <rockblocks/verification/input_checks.hpp>
#include <rockblocks/verification/system_checks.hpp>
#include <rockblocks/verification/topology_checks.hpp>

namespace rockblocks {

ROCKBLOCKS_INLINE VerificationProfile create_full_verification_profile(
    std::int64_t maximum_reference_cells = 10000) {
  return VerificationProfile(
      "paper-p4",
      {
          "input.source_model",
          "geometry.incidence",
          "geometry.self_intersections",
          "topology.edge_reversals",
          "topology.shell_closure",
          "topology.vertex_neighborhoods",
          "block.volumes",
          "block.connectedness",
          "block.shell_orientation",
          "system.duplicate_blocks",
          "system.interior_overlaps",
          "system.coverage",
          "system.volume_balance",
          "system.interface_consistency",
      },
      maximum_reference_cells);
}

ROCKBLOCKS_INLINE VerificationProfile create_fast_verification_profile(
    std::int64_t maximum_reference_cells = 10000) {
  return VerificationProfile(
      "fast_dev",
      {
          "input.source_model",
          "geometry.incidence",
          "geometry.self_intersections",
          "topology.edge_reversals",
          "topology.shell_closure",
          "topology.vertex_neighborhoods",
          "block.volumes",
          "block.connectedness",
          "block.shell_orientation",
          "system.duplicate_blocks",
          "system.interface_consistency",
      },
      maximum_reference_cells);
}

ROCKBLOCKS_INLINE bool all_passed(const VerificationReport& report) {
  if (report.checks.empty()) {
    return false;
  }
  return std::all_of(
      report.checks.begin(),
      report.checks.end(),
      [](const CheckResult& check) {
        return check.status == CheckStatus::Pass;
      });
}

namespace verification_service_detail {

ROCKBLOCKS_INLINE const std::map<std::string, std::vector<std::string>>&
prerequisites_map() {
  static const std::map<std::string, std::vector<std::string>> kPrereqs = {
      {"topology.shell_closure", {"topology.edge_reversals"}},
      {"topology.vertex_neighborhoods",
       {"topology.edge_reversals", "topology.shell_closure"}},
      {"block.volumes", {"topology.edge_reversals", "topology.shell_closure"}},
      {"block.connectedness",
       {"topology.edge_reversals",
        "topology.shell_closure",
        "topology.vertex_neighborhoods",
        "geometry.self_intersections"}},
      {"block.shell_orientation",
       {"topology.edge_reversals",
        "topology.shell_closure",
        "geometry.self_intersections"}},
      {"system.duplicate_blocks",
       {"topology.edge_reversals", "topology.shell_closure"}},
      {"system.interior_overlaps",
       {"topology.edge_reversals",
        "topology.shell_closure",
        "geometry.self_intersections"}},
      {"system.coverage",
       {"geometry.incidence",
        "topology.edge_reversals",
        "topology.shell_closure"}},
      {"system.volume_balance",
       {"geometry.incidence",
        "topology.edge_reversals",
        "topology.shell_closure"}},
      {"system.interface_consistency",
       {"topology.edge_reversals", "topology.shell_closure"}},
  };
  return kPrereqs;
}

ROCKBLOCKS_INLINE bool is_revision_checking_id(const std::string& check_id) {
  return check_id == "geometry.incidence" ||
         check_id == "system.coverage" ||
         check_id == "system.volume_balance" ||
         check_id == "system.interface_consistency";
}

}  // namespace verification_service_detail

class VerificationService {
 public:
  VerificationService() = default;

  explicit VerificationService(GeometryBackend backend)
      : backend_(std::move(backend)) {}

  ROCKBLOCKS_INLINE const GeometryBackend& backend() const {
    return backend_;
  }

  ROCKBLOCKS_INLINE OperationResult<VerificationReport> verify(
      const SourceModel& source,
      const WorkingModel& working,
      const CandidateBlockSystem& system,
      std::span<const SharedInterface> interfaces,
      const VerificationProfile& profile,
      const CandidateBlockSystem* pre_excavation_system = nullptr,
      const SourceSolid* excavation_solid = nullptr) const {
    std::vector<CheckResult> checks;
    checks.reserve(profile.required_check_ids.size());
    std::map<std::string, CheckStatus> executed_status;

    const bool revision_mismatch =
        system.model_revision != working.model_revision;
    const bool has_revision_check = std::any_of(
        profile.required_check_ids.begin(),
        profile.required_check_ids.end(),
        verification_service_detail::is_revision_checking_id);

    const bool allow_holes = backend_.capabilities().faces_with_holes;
    const bool allow_pinch_edges =
        backend_.capabilities().multi_surface_edges ||
        backend_.capabilities().concave_polygons ||
        backend_.capabilities().multiple_shells;
    const bool allow_origin_shift = working.origin_shift_xyz.has_value();

    const auto& prereq_map = verification_service_detail::prerequisites_map();

    for (std::size_t index = 0; index < profile.required_check_ids.size();
         ++index) {
      const std::string& check_id = profile.required_check_ids[index];

      if (revision_mismatch && !has_revision_check && index == 0) {
        CheckResult res(
            check_id,
            CheckStatus::Fail,
            "candidate and working revision comparison",
            {Diagnostic(
                "REVISION_MISMATCH",
                Severity::Error,
                "verification.service",
                "Candidate and working revisions differ")});
        executed_status[check_id] = res.status;
        checks.push_back(std::move(res));
        continue;
      }

      if (const auto prereq_it = prereq_map.find(check_id);
          prereq_it != prereq_map.end()) {
        std::vector<std::string> failed_prereqs;
        for (const std::string& prereq_id : prereq_it->second) {
          const auto exec_it = executed_status.find(prereq_id);
          if (exec_it != executed_status.end() &&
              exec_it->second != CheckStatus::Pass) {
            failed_prereqs.push_back(prereq_id);
          }
        }
        if (!failed_prereqs.empty()) {
          std::string joined;
          for (std::size_t i = 0; i < failed_prereqs.size(); ++i) {
            if (i > 0) joined += ", ";
            joined += failed_prereqs[i];
          }
          CheckResult res(
              check_id,
              CheckStatus::NotRun,
              "prerequisite gating",
              {Diagnostic(
                  "INCOMPLETE_VERIFICATION",
                  Severity::Warning,
                  "verification.service",
                  "Skipped because prerequisite check(s) did not pass: " +
                      joined)});
          executed_status[check_id] = res.status;
          checks.push_back(std::move(res));
          continue;
        }
      }

      CheckResult res = [&]() -> CheckResult {
        if (check_id == "input.source_model") {
          return check_source_model(
              source,
              backend_.tolerances(),
              backend_.capabilities(),
              allow_origin_shift);
        }
        if (check_id == "geometry.incidence") {
          return check_geometric_incidence(system, working, backend_);
        }
        if (check_id == "geometry.self_intersections") {
          return check_self_intersections(system, backend_);
        }
        if (check_id == "topology.edge_reversals") {
          return check_edge_reversals(system.arrangement.network);
        }
        if (check_id == "topology.shell_closure") {
          return check_shell_closure(system, allow_holes, allow_pinch_edges);
        }
        if (check_id == "topology.vertex_neighborhoods") {
          return check_vertex_neighborhoods(
              system, allow_holes, allow_pinch_edges);
        }
        if (check_id == "block.volumes") {
          return check_block_volumes(system, backend_);
        }
        if (check_id == "block.connectedness") {
          return check_block_connectedness(system, backend_);
        }
        if (check_id == "block.shell_orientation") {
          return check_shell_orientation(system, backend_);
        }
        if (check_id == "system.duplicate_blocks") {
          return check_duplicate_blocks(system, backend_);
        }
        if (check_id == "system.interior_overlaps") {
          return check_interior_overlaps(system, backend_);
        }
        if (check_id == "system.coverage") {
          return check_coverage(
              system, working, backend_, pre_excavation_system, excavation_solid);
        }
        if (check_id == "system.volume_balance") {
          return check_volume_balance(
              system, working, backend_, pre_excavation_system, excavation_solid);
        }
        if (check_id == "system.interface_consistency") {
          return check_interface_consistency(
              system, interfaces, working, backend_.capabilities());
        }
        return CheckResult(
            check_id,
            CheckStatus::Fail,
            "verification profile lookup",
            {Diagnostic(
                "INVALID_CONFIGURATION",
                Severity::Error,
                "verification.service",
                "Verification profile references unknown check ID: " +
                    check_id)});
      }();

      executed_status[check_id] = res.status;
      checks.push_back(std::move(res));
    }

    return OperationResult<VerificationReport>::ok(
        VerificationReport(
            profile.profile_id,
            system.model_revision,
            std::move(checks)));
  }

  ROCKBLOCKS_INLINE OperationResult<ValidatedBlockSystem> approve(
      const CandidateBlockSystem& system,
      std::span<const SharedInterface> interfaces,
      const VerificationReport& report,
      const VerificationProfile& profile,
      std::string report_ref = "verification_report.json") const {
    if (report.model_revision != system.model_revision) {
      return OperationResult<ValidatedBlockSystem>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "REVISION_MISMATCH",
              Severity::Error,
              "verification.service",
              "Verification report and candidate revisions differ")});
    }
    if (report.profile_id != profile.profile_id) {
      return OperationResult<ValidatedBlockSystem>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "INCOMPLETE_VERIFICATION",
              Severity::Error,
              "verification.service",
              "Verification report uses another profile")});
    }
    std::map<std::string, const CheckResult*> by_id;
    for (const CheckResult& check : report.checks) {
      if (!by_id.emplace(check.check_id, &check).second) {
        return OperationResult<ValidatedBlockSystem>::fail(
            OperationStatus::Failed,
            {Diagnostic(
                "INCOMPLETE_VERIFICATION",
                Severity::Error,
                "verification.service",
                "Verification report contains duplicate check ID: " +
                    check.check_id)});
      }
    }
    if (by_id.size() != profile.required_check_ids.size()) {
      return OperationResult<ValidatedBlockSystem>::fail(
          OperationStatus::Failed,
          {Diagnostic(
              "INCOMPLETE_VERIFICATION",
              Severity::Error,
              "verification.service",
              "Verification report does not exactly match required checks")});
    }
    for (const std::string& req_id : profile.required_check_ids) {
      const auto it = by_id.find(req_id);
      if (it == by_id.end() || it->second->status != CheckStatus::Pass) {
        std::vector<Diagnostic> diags;
        for (const CheckResult& check : report.checks) {
          diags.insert(
              diags.end(),
              check.diagnostics.begin(),
              check.diagnostics.end());
        }
        diags.emplace_back(
            "INCOMPLETE_VERIFICATION",
            Severity::Error,
            "verification.service",
            "Every required verification check must PASS");
        return OperationResult<ValidatedBlockSystem>::fail(
            OperationStatus::Failed,
            std::move(diags));
      }
    }

    return OperationResult<ValidatedBlockSystem>::ok(
        ValidatedBlockSystem(
            system,
            std::vector<SharedInterface>(interfaces.begin(), interfaces.end()),
            std::move(report_ref),
            report.profile_id));
  }

 private:
  GeometryBackend backend_;
};

}  // namespace rockblocks
