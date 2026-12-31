#pragma once

#include <optional>
#include <string>
#include <utility>
#include <vector>

#include <rockblocks/core/enums.hpp>
#include <rockblocks/core/ids.hpp>
#include <rockblocks/domain/geometry.hpp>

namespace rockblocks {

struct EmbeddedFracturePatch {
  std::string patch_ref;
  BlockId block_id;
  SourceId source_joint_id;
  SurfaceRegion region;
  FracturePatchRole role;
  std::optional<FaceId> interface_face_id;

  EmbeddedFracturePatch(
      std::string ref,
      BlockId bid,
      SourceId joint_id,
      SurfaceRegion patch_region,
      FracturePatchRole patch_role,
      std::optional<FaceId> iface_face_id = std::nullopt)
      : patch_ref(std::move(ref)),
        block_id(bid),
        source_joint_id(std::move(joint_id)),
        region(std::move(patch_region)),
        role(patch_role),
        interface_face_id(iface_face_id) {}
};

struct FractureEmbeddingResult {
  std::string model_revision;
  std::vector<EmbeddedFracturePatch> patches;
  std::vector<std::string> lower_dimensional_contact_refs;

  FractureEmbeddingResult(
      std::string revision = {},
      std::vector<EmbeddedFracturePatch> embedded_patches = {},
      std::vector<std::string> contact_refs = {})
      : model_revision(std::move(revision)),
        patches(std::move(embedded_patches)),
        lower_dimensional_contact_refs(std::move(contact_refs)) {}
};

}  // namespace rockblocks
