#pragma once

#include <stdexcept>
#include <string_view>

#include <rockblocks/core/config.hpp>

namespace rockblocks {

enum class OperationStatus {
  Success,
  Unsupported,
  Uncertain,
  Failed,
  Cancelled,
  ResourceLimit,
};

enum class Severity { Info, Warning, Error };

enum class CheckStatus { Pass, Fail, Indeterminate, NotRun };

enum class PlaneRelation { NonParallel, ParallelDisjoint, Coplanar, Uncertain };

enum class BoundaryRole {
  JointInterface,
  OriginalExterior,
  ExcavationFreeFace,
};

enum class FracturePatchRole {
  Internal,
  SharedInterface,
  Exposed,
  LowerDimensionalContact,
  Uncertain,
};

ROCKBLOCKS_INLINE std::string_view to_string(OperationStatus value) {
  switch (value) {
    case OperationStatus::Success:
      return "success";
    case OperationStatus::Unsupported:
      return "unsupported";
    case OperationStatus::Uncertain:
      return "uncertain";
    case OperationStatus::Failed:
      return "failed";
    case OperationStatus::Cancelled:
      return "cancelled";
    case OperationStatus::ResourceLimit:
      return "resource_limit";
  }
  throw std::invalid_argument("Unknown OperationStatus");
}

ROCKBLOCKS_INLINE std::string_view to_string(Severity value) {
  switch (value) {
    case Severity::Info:
      return "info";
    case Severity::Warning:
      return "warning";
    case Severity::Error:
      return "error";
  }
  throw std::invalid_argument("Unknown Severity");
}

ROCKBLOCKS_INLINE std::string_view to_string(CheckStatus value) {
  switch (value) {
    case CheckStatus::Pass:
      return "pass";
    case CheckStatus::Fail:
      return "fail";
    case CheckStatus::Indeterminate:
      return "indeterminate";
    case CheckStatus::NotRun:
      return "not_run";
  }
  throw std::invalid_argument("Unknown CheckStatus");
}

ROCKBLOCKS_INLINE std::string_view to_string(PlaneRelation value) {
  switch (value) {
    case PlaneRelation::NonParallel:
      return "nonparallel";
    case PlaneRelation::ParallelDisjoint:
      return "parallel_disjoint";
    case PlaneRelation::Coplanar:
      return "coplanar";
    case PlaneRelation::Uncertain:
      return "uncertain";
  }
  throw std::invalid_argument("Unknown PlaneRelation");
}

ROCKBLOCKS_INLINE std::string_view to_string(BoundaryRole value) {
  switch (value) {
    case BoundaryRole::JointInterface:
      return "joint_interface";
    case BoundaryRole::OriginalExterior:
      return "original_exterior";
    case BoundaryRole::ExcavationFreeFace:
      return "excavation_free_face";
  }
  throw std::invalid_argument("Unknown BoundaryRole");
}

ROCKBLOCKS_INLINE std::string_view to_string(FracturePatchRole value) {
  switch (value) {
    case FracturePatchRole::Internal:
      return "internal";
    case FracturePatchRole::SharedInterface:
      return "shared_interface";
    case FracturePatchRole::Exposed:
      return "exposed";
    case FracturePatchRole::LowerDimensionalContact:
      return "lower_dimensional_contact";
    case FracturePatchRole::Uncertain:
      return "uncertain";
  }
  throw std::invalid_argument("Unknown FracturePatchRole");
}

template <typename Enum>
Enum from_string(std::string_view value);

template <>
ROCKBLOCKS_INLINE OperationStatus from_string<OperationStatus>(
    std::string_view value) {
  if (value == "success") return OperationStatus::Success;
  if (value == "unsupported") return OperationStatus::Unsupported;
  if (value == "uncertain") return OperationStatus::Uncertain;
  if (value == "failed") return OperationStatus::Failed;
  if (value == "cancelled") return OperationStatus::Cancelled;
  if (value == "resource_limit") return OperationStatus::ResourceLimit;
  throw std::invalid_argument("Unknown OperationStatus string");
}

template <>
ROCKBLOCKS_INLINE Severity from_string<Severity>(std::string_view value) {
  if (value == "info") return Severity::Info;
  if (value == "warning") return Severity::Warning;
  if (value == "error") return Severity::Error;
  throw std::invalid_argument("Unknown Severity string");
}

template <>
ROCKBLOCKS_INLINE CheckStatus from_string<CheckStatus>(std::string_view value) {
  if (value == "pass") return CheckStatus::Pass;
  if (value == "fail") return CheckStatus::Fail;
  if (value == "indeterminate") return CheckStatus::Indeterminate;
  if (value == "not_run") return CheckStatus::NotRun;
  throw std::invalid_argument("Unknown CheckStatus string");
}

template <>
ROCKBLOCKS_INLINE PlaneRelation from_string<PlaneRelation>(
    std::string_view value) {
  if (value == "nonparallel") return PlaneRelation::NonParallel;
  if (value == "parallel_disjoint") return PlaneRelation::ParallelDisjoint;
  if (value == "coplanar") return PlaneRelation::Coplanar;
  if (value == "uncertain") return PlaneRelation::Uncertain;
  throw std::invalid_argument("Unknown PlaneRelation string");
}

template <>
ROCKBLOCKS_INLINE BoundaryRole from_string<BoundaryRole>(
    std::string_view value) {
  if (value == "joint_interface") return BoundaryRole::JointInterface;
  if (value == "original_exterior") return BoundaryRole::OriginalExterior;
  if (value == "excavation_free_face") {
    return BoundaryRole::ExcavationFreeFace;
  }
  throw std::invalid_argument("Unknown BoundaryRole string");
}

template <>
ROCKBLOCKS_INLINE FracturePatchRole from_string<FracturePatchRole>(
    std::string_view value) {
  if (value == "internal") return FracturePatchRole::Internal;
  if (value == "shared_interface") return FracturePatchRole::SharedInterface;
  if (value == "exposed") return FracturePatchRole::Exposed;
  if (value == "lower_dimensional_contact") {
    return FracturePatchRole::LowerDimensionalContact;
  }
  if (value == "uncertain") return FracturePatchRole::Uncertain;
  throw std::invalid_argument("Unknown FracturePatchRole string");
}

}  // namespace rockblocks
