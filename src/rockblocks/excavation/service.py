"""Excavation service."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.excavation import ExcavationCandidateResult, ExcavationRequest
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceSolid
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.excavation.carving import carve_candidate_system


_UNIT_SCALES = {
    "m": 1.0,
    "mm": 1e-3,
    "cm": 1e-2,
}


def align_excavation_solid_to_working(
    solid: SourceSolid,
    *,
    length_unit: str,
    origin_shift_xyz: tuple[float, float, float] | None = None,
) -> SourceSolid:
    """Convert an excavation solid into meters in the working coordinate system."""
    unit_scale = _UNIT_SCALES.get(length_unit)
    if unit_scale is None:
        raise ValueError(f"Unsupported length unit: {length_unit}")
    shift = (
        np.asarray(origin_shift_xyz, dtype=np.float64)
        if origin_shift_xyz is not None
        else None
    )
    aligned_faces = []
    for face in solid.boundary_faces:
        region = face.region
        if not isinstance(region, PolygonRegion):
            raise ValueError("Excavation solid faces must be polygon regions")
        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64) * unit_scale
        basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
        outer = np.asarray(region.outer_loop_uv, dtype=np.float64) * unit_scale
        if shift is not None:
            origin = origin - shift
        holes = tuple(loop * unit_scale for loop in region.hole_loops_uv)
        aligned_faces.append(
            type(face)(
                source_id=face.source_id,
                region=PolygonRegion(
                    frame=LocalFrame(
                        origin_xyz=origin,
                        basis_xyz=basis,
                    ),
                    outer_loop_uv=outer,
                    hole_loops_uv=holes,
                    geometry_ref=region.geometry_ref,
                ),
            )
        )
    return SourceSolid(boundary_faces=tuple(aligned_faces))


def validate_excavation_solid(
    solid: SourceSolid,
    *,
    position_tolerance: float,
    area_tolerance: float,
    volume_tolerance: float,
) -> tuple[Diagnostic, ...]:
    """Validate closure, planarity, self-intersection, and outward orientation."""
    if solid is None or not solid.boundary_faces:
        return (
            Diagnostic(
                code="INPUT_DEGENERATE_FACE",
                severity=Severity.ERROR,
                stage="excavation.validation",
                message="Excavation solid must contain boundary faces",
            ),
        )

    all_points: list[np.ndarray] = []
    face_loops: list[np.ndarray] = []
    for face in solid.boundary_faces:
        region = face.region
        if not isinstance(region, PolygonRegion):
            return (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.ERROR,
                    stage="excavation.validation",
                    message="Excavation solid faces must be polygon regions",
                ),
            )
        if region.hole_loops_uv:
            return (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.ERROR,
                    stage="excavation.validation",
                    message="Excavation solid faces with holes are unsupported",
                ),
            )
        origin = np.asarray(region.frame.origin_xyz, dtype=np.float64)
        basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
        outer = np.asarray(region.outer_loop_uv, dtype=np.float64)
        if (
            not np.all(np.isfinite(origin))
            or not np.all(np.isfinite(basis))
            or not np.all(np.isfinite(outer))
        ):
            return (
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="excavation.validation",
                    message="Excavation solid contains non-finite coordinates",
                ),
            )
        points = outer @ basis[:, :2].T + origin
        if len(points) < 3:
            return (
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="excavation.validation",
                    message="Excavation solid face has fewer than three vertices",
                ),
            )
        if any(
            float(np.linalg.norm(points[index] - points[(index + 1) % len(points)]))
            <= position_tolerance
            for index in range(len(points))
        ):
            return (
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="excavation.validation",
                    message="Excavation solid face contains a degenerate edge",
                ),
            )
        normal = np.sum(
            np.cross(points, np.roll(points, -1, axis=0)),
            axis=0,
        )
        area = 0.5 * float(np.linalg.norm(normal))
        if area <= area_tolerance:
            return (
                Diagnostic(
                    code="INPUT_DEGENERATE_FACE",
                    severity=Severity.ERROR,
                    stage="excavation.validation",
                    message="Excavation solid face has zero or degenerate area",
                ),
            )

        for index in range(len(outer)):
            for other in range(index + 1, len(outer)):
                if other in (
                    index,
                    (index - 1) % len(outer),
                    (index + 1) % len(outer),
                ):
                    continue
                if index == (other - 1) % len(outer):
                    continue

                a0 = outer[index]
                a1 = outer[(index + 1) % len(outer)]
                b0 = outer[other]
                b1 = outer[(other + 1) % len(outer)]
                delta_a = a1 - a0
                delta_b = b1 - b0
                cross = float(delta_a[0] * delta_b[1] - delta_a[1] * delta_b[0])
                if abs(cross) <= position_tolerance:
                    continue
                if (
                    min(a0[0], a1[0]) <= max(b0[0], b1[0])
                    and min(b0[0], b1[0]) <= max(a0[0], a1[0])
                    and min(a0[1], a1[1]) <= max(b0[1], b1[1])
                    and min(b0[1], b1[1]) <= max(a0[1], a1[1])
                ):
                    def orient(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
                        return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))

                    o1 = orient(a0, a1, b0)
                    o2 = orient(a0, a1, b1)
                    o3 = orient(b0, b1, a0)
                    o4 = orient(b0, b1, a1)
                    if (
                        ((o1 > position_tolerance and o2 < -position_tolerance)
                         or (o1 < -position_tolerance and o2 > position_tolerance))
                        and ((o3 > position_tolerance and o4 < -position_tolerance)
                             or (o3 < -position_tolerance and o4 > position_tolerance))
                    ):
                        return (
                            Diagnostic(
                                code="INPUT_SELF_INTERSECTION",
                                severity=Severity.ERROR,
                                stage="excavation.validation",
                                message="Excavation solid face loop has a self-intersection",
                            ),
                        )
        all_points.extend(points)
        face_loops.append(points)

    unique_points: list[np.ndarray] = []
    for point in all_points:
        if not any(
            float(np.linalg.norm(point - existing)) <= position_tolerance
            for existing in unique_points
        ):
            unique_points.append(point)

    def point_index(point: np.ndarray) -> int:
        for index, existing in enumerate(unique_points):
            if float(np.linalg.norm(point - existing)) <= position_tolerance:
                return index
        return -1

    edge_counts: dict[tuple[int, int], int] = {}
    for loop in face_loops:
        for index in range(len(loop)):
            start = point_index(loop[index])
            end = point_index(loop[(index + 1) % len(loop)])
            if start < 0 or end < 0:
                return (
                    Diagnostic(
                        code="INPUT_UNCLOSED_SOLID",
                        severity=Severity.ERROR,
                        stage="excavation.validation",
                        message="Excavation solid has a topologically unmatched edge",
                    ),
                )
            edge = (min(start, end), max(start, end))
            edge_counts[edge] = edge_counts.get(edge, 0) + 1
    unmatched = [edge for edge, count in edge_counts.items() if count != 2]
    if unmatched:
        return (
            Diagnostic(
                code="INPUT_UNCLOSED_SOLID",
                severity=Severity.ERROR,
                stage="excavation.validation",
                message="Excavation solid boundary faces do not form a closed solid",
            ),
        )

    signed_volume = 0.0
    for loop in face_loops:
        origin = loop[0]
        for index in range(1, len(loop) - 1):
            signed_volume += float(
                np.dot(origin, np.cross(loop[index], loop[index + 1]))
            ) / 6.0
    if abs(signed_volume) <= volume_tolerance:
        return (
            Diagnostic(
                code="INPUT_DEGENERATE_FACE",
                severity=Severity.ERROR,
                stage="excavation.validation",
                message="Excavation solid encloses zero or degenerate volume",
            ),
        )
    if signed_volume < 0.0:
        return (
            Diagnostic(
                code="INPUT_INWARD_SOLID",
                severity=Severity.ERROR,
                stage="excavation.validation",
                message="Excavation solid boundary has inward face orientation",
            ),
        )
    return ()


class ExcavationService:
    """P4-01 excavation capability and source-solid validation contract."""

    def __init__(self, backend: GeometryBackend) -> None:
        self.backend = backend

    def carve(
        self,
        validated: ValidatedBlockSystem,
        request: ExcavationRequest,
        context: RunContext,
    ) -> OperationResult[ExcavationCandidateResult]:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="excavation.service",
                        message="Excavation carving cancelled",
                    ),
                ),
            )
        if validated is None or request is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INVALID_CONFIGURATION",
                        severity=Severity.ERROR,
                        stage="excavation.service",
                        message="validated and request inputs must not be None",
                    ),
                ),
            )
        if request.excavation_solid is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INPUT_INVALID_SOLID",
                        severity=Severity.ERROR,
                        stage="excavation.service",
                        message="Excavation solid must not be None",
                    ),
                ),
            )
        if not self.backend.capabilities.excavation:
            return OperationResult.stop(
                OperationStatus.UNSUPPORTED,
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="excavation.service",
                        message="Excavation capability is disabled",
                    ),
                ),
            )
        try:
            aligned_solid = align_excavation_solid_to_working(
                request.excavation_solid,
                length_unit=request.length_unit,
                origin_shift_xyz=request.origin_shift_xyz,
            )
        except (TypeError, ValueError) as exc:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INPUT_INVALID_SOLID",
                        severity=Severity.ERROR,
                        stage="excavation.service",
                        message=str(exc),
                    ),
                ),
            )
        validation_diagnostics = validate_excavation_solid(
            aligned_solid,
            position_tolerance=context.config.tolerances.position_residual_m,
            area_tolerance=context.config.tolerances.degenerate_area_m2,
            volume_tolerance=context.config.tolerances.degenerate_volume_m3,
        )
        if validation_diagnostics:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=validation_diagnostics,
            )
        occt_selected = (
            getattr(self.backend, "name", "") == "occt"
            or getattr(
                context.config.requested_capabilities,
                "occt_excavation",
                False,
            )
        )
        if occt_selected:
            from rockblocks.geometry.backend.occt_carving import (
                carve_with_occt,
                occt_available,
            )
            if not occt_available():
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="OCCT_UNAVAILABLE",
                            severity=Severity.WARNING,
                            stage="excavation.service",
                            message=(
                                "OCCT excavation was selected but OCP/CadQuery "
                                "is unavailable"
                            ),
                        ),
                    ),
                )
            occt_request = ExcavationRequest(
                stage_id=request.stage_id,
                excavation_solid=aligned_solid,
                length_unit="m",
                origin_shift_xyz=None,
            )
            return carve_with_occt(
                validated,
                occt_request,
                tolerance=context.config.tolerances.position_residual_m,
                volume_tolerance=context.config.tolerances.degenerate_volume_m3,
            )
        candidate = carve_candidate_system(
            validated.candidate_system,
            aligned_solid,
            stage_id=request.stage_id,
            tolerance=context.config.tolerances.position_residual_m,
            volume_tolerance=context.config.tolerances.degenerate_volume_m3,
        )
        return OperationResult.ok(
            candidate,
            artifact_refs=(),
        )
