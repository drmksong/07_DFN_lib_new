"""Shared status and classification enums."""

from enum import Enum


class OperationStatus(Enum):
    SUCCESS = "success"
    UNSUPPORTED = "unsupported"
    UNCERTAIN = "uncertain"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RESOURCE_LIMIT = "resource_limit"


class Severity(Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class CheckStatus(Enum):
    PASS = "pass"
    FAIL = "fail"
    INDETERMINATE = "indeterminate"
    NOT_RUN = "not_run"


class PlaneRelation(Enum):
    NONPARALLEL = "nonparallel"
    PARALLEL_DISJOINT = "parallel_disjoint"
    COPLANAR = "coplanar"
    UNCERTAIN = "uncertain"


class BoundaryRole(Enum):
    JOINT_INTERFACE = "joint_interface"
    ORIGINAL_EXTERIOR = "original_exterior"
    EXCAVATION_FREE_FACE = "excavation_free_face"


class FracturePatchRole(Enum):
    INTERNAL = "internal"
    SHARED_INTERFACE = "shared_interface"
    EXPOSED = "exposed"
    LOWER_DIMENSIONAL_CONTACT = "lower_dimensional_contact"
    UNCERTAIN = "uncertain"
