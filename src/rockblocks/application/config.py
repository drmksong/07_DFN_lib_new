"""Application configuration."""

from dataclasses import dataclass

import numpy as np

from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import Severity
from rockblocks.domain.verification import VerificationProfile
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy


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
    excavation: bool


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

    if not config.geometry_backend:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="geometry_backend must not be empty",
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
    if config.normalization_policy.allow_coplanar_consolidation:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="coplanar consolidation is outside P0",
            )
        )
    if config.repair_policy.enabled:
        diagnostics.append(
            Diagnostic(
                code="INVALID_CONFIGURATION",
                severity=Severity.ERROR,
                stage="application.config",
                message="repair is disabled in P0",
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
