#pragma once

#include <optional>
#include <set>
#include <stdexcept>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/domain/topology.hpp>

namespace rockblocks {

struct Shell {
  ShellId shell_id;
  std::vector<FaceUse> face_uses;

  Shell(ShellId id, std::vector<FaceUse> uses)
      : shell_id(id), face_uses(std::move(uses)) {}
};

struct BlockCandidate {
  BlockId block_id;
  ShellId outer_shell_id;
  std::vector<ShellId> cavity_shell_ids;

  BlockCandidate(
      BlockId id,
      ShellId outer_shell,
      std::vector<ShellId> cavity_shells)
      : block_id(id),
        outer_shell_id(outer_shell),
        cavity_shell_ids(std::move(cavity_shells)) {}
};

struct CandidateBlockSystem {
  FaceArrangement arrangement;
  std::vector<Shell> shells;
  std::vector<BlockCandidate> blocks;
  std::string model_revision;

  CandidateBlockSystem(
      FaceArrangement face_arrangement,
      std::vector<Shell> system_shells,
      std::vector<BlockCandidate> candidates,
      std::string revision)
      : arrangement(std::move(face_arrangement)),
        shells(std::move(system_shells)),
        blocks(std::move(candidates)),
        model_revision(std::move(revision)) {}
};

struct RegionSide {
  std::optional<BlockId> block_id;
  std::optional<std::string> exterior_region_ref;

  RegionSide(
      std::optional<BlockId> block = std::nullopt,
      std::optional<std::string> exterior_ref = std::nullopt)
      : block_id(block), exterior_region_ref(std::move(exterior_ref)) {
    if (block_id.has_value() == exterior_region_ref.has_value()) {
      throw std::invalid_argument("RegionSide must specify exactly one region");
    }
  }
};

struct SharedInterface {
  FaceId face_id;
  RegionSide side_a;
  RegionSide side_b;
  std::set<BoundaryRole> boundary_roles;
  std::vector<SourceId> source_ids;

  SharedInterface(
      FaceId id,
      RegionSide first_side,
      RegionSide second_side,
      std::set<BoundaryRole> roles,
      std::vector<SourceId> sources)
      : face_id(id),
        side_a(std::move(first_side)),
        side_b(std::move(second_side)),
        boundary_roles(std::move(roles)),
        source_ids(std::move(sources)) {}
};

struct ValidatedBlockSystem {
  CandidateBlockSystem candidate_system;
  std::vector<SharedInterface> interfaces;
  std::string verification_report_ref;
  std::string verification_profile_id;

  ValidatedBlockSystem(
      CandidateBlockSystem candidates,
      std::vector<SharedInterface> system_interfaces,
      std::string report_ref,
      std::string profile_id)
      : candidate_system(std::move(candidates)),
        interfaces(std::move(system_interfaces)),
        verification_report_ref(std::move(report_ref)),
        verification_profile_id(std::move(profile_id)) {}
};

}  // namespace rockblocks
