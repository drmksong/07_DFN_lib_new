"""Application configuration."""

from dataclasses import dataclass, fields
import math

import numpy as np

from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import Severity
from rockblocks.domain.verification import VerificationProfile
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy


FAST_DEV_VERIFICATION_CHECK_IDS = (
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
)


def create_fast_verification_profile(
    maximum_reference_cells: int = 10000,
) -> VerificationProfile:
    """Create the lightweight development verification profile."""
    return VerificationProfile(
        profile_id="fast_dev",
        required_check_ids=FAST_DEV_VERIFICATION_CHECK_IDS,
        maximum_reference_cells=maximum_reference_cells,
    )


@dataclass(frozen=True, slots=True)
class Capabilities:
    analytic_discs: bool
    concave_polygons: bool
    coplanar_overlaps: bool
    multi_surface_vertices: bool
    multi_surface_edges: bool
    faces_with_holes: bool
    multiple_shells: bool
    nonmanifold_contacts: bool
    excavation: bool = False
    fracture_embedding: bool = False
    occt_excavation: bool = False
    tunnel_then_joints: bool = False


@dataclass(frozen=True, slots=True)
class ToleranceConfig:
    position_residual_m: float
    angle_rad: float
    degenerate_area_m2: float
    degenerate_volume_m3: float
    snap_limit_m: float
    volume_comparison_abs_m3: float
    volume_comparison_rel: float

    def __post_init__(self) -> None:
        values = (
            self.position_residual_m,
            self.angle_rad,
            self.degenerate_area_m2,
            self.degenerate_volume_m3,
            self.snap_limit_m,
            self.volume_comparison_abs_m3,
            self.volume_comparison_rel,
        )
        if not all(np.isfinite(value) and value >= 0.0 for value in values):
            raise ValueError("ToleranceConfig values must be finite and non-negative")


@dataclass(frozen=True, slots=True)
class RunConfig:
    geometry_backend: str
    requested_capabilities: Capabilities
    tolerances: ToleranceConfig
    normalization_policy: NormalizationPolicy
    repair_policy: RepairPolicy
    verification_profile: VerificationProfile
    save_checkpoints: bool
    maximum_trace_steps: int


def validate_config(config: RunConfig) -> tuple[Diagnostic, ...]:
    diagnostics: list[Diagnostic] = []

    if not config.geometry_backend.strip():
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="geometry_backend must not be empty",
            )
        )
    elif config.geometry_backend not in {"python", "native", "occt"}:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message=f"Unsupported geometry_backend: {config.geometry_backend}",
            )
        )

    tolerance_fields = (
        ("position_residual_m", config.tolerances.position_residual_m),
        ("angle_rad", config.tolerances.angle_rad),
        ("degenerate_area_m2", config.tolerances.degenerate_area_m2),
        ("degenerate_volume_m3", config.tolerances.degenerate_volume_m3),
        ("snap_limit_m", config.tolerances.snap_limit_m),
        ("volume_comparison_abs_m3", config.tolerances.volume_comparison_abs_m3),
        ("volume_comparison_rel", config.tolerances.volume_comparison_rel),
    )
    for field_name, field_value in tolerance_fields:
        if not np.isfinite(field_value) or field_value < 0.0:
            diagnostics.append(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="application.config",
                    message=f"ToleranceConfig.{field_name} must be finite and non-negative",
                )
            )

    if config.maximum_trace_steps <= 0:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="maximum_trace_steps must be positive",
            )
        )
    if config.repair_policy.maximum_attempts < 0:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="repair_policy.maximum_attempts must be non-negative",
            )
        )
    if (
        not math.isfinite(config.repair_policy.maximum_displacement_m)
        or config.repair_policy.maximum_displacement_m < 0.0
    ):
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="repair_policy.maximum_displacement_m must be finite and non-negative",
            )
        )
    if config.verification_profile.maximum_reference_cells < 0:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="verification_profile.maximum_reference_cells must be non-negative",
            )
        )
    if (
        config.normalization_policy.allow_vertex_snapping
        and not config.normalization_policy.allow_coordinate_changes
    ):
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="vertex snapping requires coordinate changes",
            )
        )
    if (
        config.normalization_policy.allow_origin_shift
        and not config.normalization_policy.allow_coordinate_changes
    ):
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="origin shift requires coordinate changes",
            )
        )
    coplanar_p1_requested = (
        config.normalization_policy.allow_coplanar_consolidation
        and config.requested_capabilities.coplanar_overlaps
    )
    if (
        config.normalization_policy.allow_coplanar_consolidation
        and not coplanar_p1_requested
    ):
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message=(
                    "allow_coplanar_consolidation requires "
                    "requested_capabilities.coplanar_overlaps"
                ),
            )
        )
    p1_profile_requested = (
        config.normalization_policy.allow_origin_shift
        or config.requested_capabilities.coplanar_overlaps
        or config.requested_capabilities.multi_surface_vertices
        or config.requested_capabilities.multi_surface_edges
    )
    if config.repair_policy.enabled and p1_profile_requested:
        if config.repair_policy.maximum_attempts > 2:
            diagnostics.append(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="application.config",
                    message="P1 repair_policy.maximum_attempts must not exceed 2",
                )
            )
        if (
            config.repair_policy.maximum_displacement_m
            > config.tolerances.snap_limit_m
        ):
            diagnostics.append(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="application.config",
                    message=(
                        "P1 repair_policy.maximum_displacement_m "
                        "must not exceed tolerances.snap_limit_m"
                    ),
                )
            )
        allowed_p1_codes = {
            "RECOMPUTE_SHARED_VERTEX",
            "ALIGN_COPLANAR_BOUNDARY",
        }
        unknown_codes = sorted(
            set(config.repair_policy.allowed_operation_codes) - allowed_p1_codes
        )
        if unknown_codes:
            diagnostics.append(
                Diagnostic(
                    code="INVALID_CONFIGURATION",
                    severity=Severity.ERROR,
                    stage="application.config",
                    message=(
                        "P1 repair policy has unsupported operation codes: "
                        + ", ".join(unknown_codes)
                    ),
                )
            )
    if not config.verification_profile.profile_id:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="verification profile ID must not be empty",
            )
        )
    if len(set(config.verification_profile.required_check_ids)) != len(
        config.verification_profile.required_check_ids
    ):
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="verification profile has duplicate check IDs",
            )
        )

    return tuple(diagnostics)


def validate_capabilities(
    requested: Capabilities,
    supported: Capabilities,
    *,
    stage: str = "pipeline.capabilities",
) -> tuple[Diagnostic, ...]:
    """Compare requested capabilities against active backend capabilities (Stage B)."""
    diagnostics: list[Diagnostic] = []
    for cap_field in fields(Capabilities):
        name = cap_field.name
        if bool(getattr(requested, name)) and not bool(getattr(supported, name)):
            diagnostics.append(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage=stage,
                    message=(
                        f"Requested capability '{name}' is not supported by the active geometry backend"
                    ),
                )
            )
    return tuple(diagnostics)
