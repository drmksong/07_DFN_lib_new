"""Input model checks."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, Severity
from rockblocks.domain.geometry import EllipseRegion
from rockblocks.domain.source import SourceModel
from rockblocks.domain.verification import CheckResult


def check_source_model(
    source: SourceModel,
    context: RunContext | None = None,
) -> CheckResult:
    del context
    if source.length_unit not in {"m", "mm", "cm"}:
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="supported length unit validation",
            diagnostics=(
                Diagnostic(
                    code="INPUT_INVALID_UNIT",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message=f"Unsupported unit: {source.length_unit}",
                ),
            ),
        )

    source_objects = [*source.solid.boundary_faces, *source.joints]
    source_ids = [item.source_id for item in source_objects]
    if len(set(source_ids)) != len(source_ids):
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="source identifier uniqueness",
            diagnostics=(
                Diagnostic(
                    code="INPUT_SELF_INTERSECTION",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message="Source IDs must be unique",
                ),
            ),
        )

    for item in source_objects:
        region = item.region
        if isinstance(region, EllipseRegion):
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.INDETERMINATE,
                method="P0 polygon-only input profile",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="verification.input_checks",
                        message="Analytic ellipse regions are outside P0",
                    ),
                ),
            )
        if region.hole_loops_uv:
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.INDETERMINATE,
                method="P0 no-holes input profile",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="verification.input_checks",
                        message="Faces with holes are outside P0",
                    ),
                ),
            )
        global_points = (
            region.outer_loop_uv @ region.frame.basis_xyz[:, :2].T
            + region.frame.origin_xyz
        )
        unit_scale = {"m": 1.0, "mm": 1e-3, "cm": 1e-2}[source.length_unit]
        if float(np.max(np.abs(global_points * unit_scale))) > 1.0e4:
            return CheckResult(
                check_id="input.source_model",
                status=CheckStatus.INDETERMINATE,
                method="P0 coordinate-range validation",
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_COORDINATE_RANGE",
                        severity=Severity.WARNING,
                        stage="verification.input_checks",
                        message=(
                            "Input coordinates exceed the P0 supported "
                            "absolute-coordinate bound of 1e4 m"
                        ),
                    ),
                ),
            )
        for loop in (region.outer_loop_uv, *region.hole_loops_uv):
            if loop.shape[0] < 3 or not np.all(np.isfinite(loop)):
                return CheckResult(
                    check_id="input.source_model",
                    status=CheckStatus.FAIL,
                    method="polygon vertex validation",
                    diagnostics=(
                        Diagnostic(
                            code="INPUT_DEGENERATE_FACE",
                            severity=Severity.ERROR,
                            stage="verification.input_checks",
                            message="Polygon loop has invalid vertices",
                        ),
                    ),
                )
            if np.any(
                np.linalg.norm(
                    loop - np.roll(loop, -1, axis=0),
                    axis=1,
                )
                == 0.0
            ):
                return CheckResult(
                    check_id="input.source_model",
                    status=CheckStatus.FAIL,
                    method="consecutive duplicate vertex validation",
                    diagnostics=(
                        Diagnostic(
                            code="INPUT_DEGENERATE_FACE",
                            severity=Severity.ERROR,
                            stage="verification.input_checks",
                            message="Polygon loop has a zero-length edge",
                        ),
                    ),
                )

    if not source.solid.boundary_faces:
        return CheckResult(
            check_id="input.source_model",
            status=CheckStatus.FAIL,
            method="rock solid boundary presence",
            diagnostics=(
                Diagnostic(
                    code="INPUT_OPEN_BOUNDARY",
                    severity=Severity.ERROR,
                    stage="verification.input_checks",
                    message="Source solid has no boundary faces",
                ),
            ),
        )

    return CheckResult(
        check_id="input.source_model",
        status=CheckStatus.PASS,
        method="P0 source unit, identifier, polygon, and finiteness checks",
    )
