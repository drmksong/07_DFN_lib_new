"""System-level partition checks."""

from collections.abc import Sequence
from itertools import combinations

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem, SharedInterface
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, Severity
from rockblocks.domain.verification import CheckResult
from rockblocks.domain.working import WorkingModel
from rockblocks.domain.enums import BoundaryRole
from rockblocks.geometry.backend.protocol import GeometryBackend


def _result(
    check_id: str,
    status: CheckStatus,
    method: str,
    diagnostics: tuple[Diagnostic, ...] = (),
) -> CheckResult:
    return CheckResult(
        check_id=check_id,
        status=status,
        method=method,
        diagnostics=diagnostics,
    )


def _block_shell_bounds(
    system: CandidateBlockSystem,
    block,
) -> tuple[np.ndarray, np.ndarray] | None:
    vertices = {
        vertex.vertex_id: vertex.xyz
        for vertex in system.arrangement.network.vertices.vertices
    }
    edges = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    faces = {
        face.face_id: face
        for face in system.arrangement.faces
    }
    shell = next(
        (shell for shell in system.shells if shell.shell_id == block.outer_shell_id),
        None,
    )
    if shell is None:
        return None
    points = []
    for face_use in shell.face_uses:
        face = faces.get(face_use.face_id)
        if face is None:
            continue
        for edge_id in face.outer_loop.edge_ids:
            edge = edges.get(edge_id)
            if edge is not None:
                points.append(vertices[edge.start_vertex_id])
                points.append(vertices[edge.end_vertex_id])
    if not points:
        return None
    array = np.vstack(points)
    return np.min(array, axis=0), np.max(array, axis=0)


def _cell_vertices(
    planes: tuple[tuple[np.ndarray, np.ndarray], ...],
    tolerance_m: float,
) -> tuple[np.ndarray, ...]:
    if len(planes) < 4:
        return ()
    candidate_vertices: list[np.ndarray] = []
    for first, second, third in combinations(planes, 3):
        matrix = np.vstack(
            (
                first[0],
                second[0],
                third[0],
            )
        )
        if abs(float(np.linalg.det(matrix))) <= 1e-12:
            continue
        rhs = np.array(
            [
                float(np.dot(first[0], first[1])),
                float(np.dot(second[0], second[1])),
                float(np.dot(third[0], third[1])),
            ]
        )
        try:
            point = np.linalg.solve(matrix, rhs)
        except np.linalg.LinAlgError:
            continue
        if all(
            float(np.dot(normal, point - origin)) <= 10.0 * tolerance_m
            for normal, origin in planes
        ):
            if not any(
                float(np.linalg.norm(point - existing)) <= tolerance_m
                for existing in candidate_vertices
            ):
                candidate_vertices.append(point)
    return tuple(candidate_vertices)


def _cell_volume(
    vertices: tuple[np.ndarray, ...],
    planes: tuple[tuple[np.ndarray, np.ndarray], ...],
    tolerance_m: float,
) -> float:
    if len(vertices) < 4:
        return 0.0
    interior = np.mean(np.vstack(vertices), axis=0)
    volume = 0.0
    for normal, origin in planes:
        normal_length = float(np.linalg.norm(normal))
        if normal_length == 0.0:
            continue
        on_plane = [
            point
            for point in vertices
            if abs(float(np.dot(normal / normal_length, point - origin)))
            <= 10.0 * tolerance_m
        ]
        if len(on_plane) < 3:
            continue
        normal_unit = normal / normal_length
        face_center = np.mean(np.vstack(on_plane), axis=0)
        reference = max(
            (
                np.array([1.0, 0.0, 0.0]),
                np.array([0.0, 1.0, 0.0]),
                np.array([0.0, 0.0, 1.0]),
            ),
            key=lambda axis: float(
                np.linalg.norm(np.cross(axis, normal_unit))
            ),
        )
        axis_x = np.cross(reference, normal_unit)
        axis_x /= np.linalg.norm(axis_x)
        axis_y = np.cross(normal_unit, axis_x)
        sorted_points = sorted(
            on_plane,
            key=lambda point: np.arctan2(
                float(np.dot(point - face_center, axis_y)),
                float(np.dot(point - face_center, axis_x)),
            ),
        )
        for index in range(1, len(sorted_points) - 1):
            first = sorted_points[0]
            second = sorted_points[index]
            third = sorted_points[index + 1]
            volume += abs(
                float(
                    np.dot(
                        first - interior,
                        np.cross(
                            second - interior,
                            third - interior,
                        ),
                    )
                )
            ) / 6.0
    return volume


def _build_reference_cells(
    working: WorkingModel,
    context: RunContext,
) -> tuple[
    tuple[tuple[np.ndarray, np.ndarray, float], ...],
    CheckResult | None,
]:
    tolerance_m = context.config.tolerances.position_residual_m
    boundary_surfaces = tuple(
        surface
        for surface in working.surfaces
        if BoundaryRole.ORIGINAL_EXTERIOR in surface.boundary_roles
        and hasattr(surface.region, "frame")
    )
    boundary_support_points = tuple(
        np.asarray(surface.region.frame.origin_xyz)
        for surface in boundary_surfaces
    )
    boundary_planes: list[tuple[np.ndarray, np.ndarray]] = []
    cut_planes: list[tuple[np.ndarray, np.ndarray]] = []
    for surface in working.surfaces:
        if not hasattr(surface.region, "frame"):
            continue
        normal = surface.region.frame.basis_xyz[:, 2]
        origin = surface.region.frame.origin_xyz
        if BoundaryRole.ORIGINAL_EXTERIOR in surface.boundary_roles:
            index = next(
                (
                    candidate_index
                    for candidate_index, candidate in enumerate(boundary_surfaces)
                    if candidate is surface
                ),
                None,
            )
            if index is None:
                return (), CheckResult(
                    check_id="system.reference_cells",
                    status=CheckStatus.INDETERMINATE,
                    method="P0 convex exterior half-space construction",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Boundary surface centroid could not be indexed",
                        ),
                    ),
                )
            relative_directions = tuple(
                float(np.dot(normal, support_point - origin))
                for candidate_index, support_point in enumerate(
                    boundary_support_points
                )
                if candidate_index != index
            )
            meaningful = tuple(
                value
                for value in relative_directions
                if abs(value) > 10.0 * tolerance_m
            )
            if meaningful and all(value > 0.0 for value in meaningful):
                normal = -normal
            elif meaningful and not all(value < 0.0 for value in meaningful):
                return (), CheckResult(
                    check_id="system.reference_cells",
                    status=CheckStatus.INDETERMINATE,
                    method="P0 convex exterior half-space construction",
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="verification.system_checks",
                            message=(
                                "Boundary centroids do not define one "
                                "convex supporting half-space"
                            ),
                        ),
                    ),
                )
            boundary_planes.append((normal, origin))
        elif not surface.boundary_roles:
            cut_planes.append((normal, origin))

    if len(boundary_planes) < 4:
        return (), CheckResult(
            check_id="system.reference_cells",
            status=CheckStatus.INDETERMINATE,
            method="P0 convex exterior half-space construction",
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Working model does not provide enough exterior boundary planes",
                ),
            ),
        )

    cell_constraints: list[
        tuple[tuple[np.ndarray, np.ndarray], ...]
    ] = [tuple(boundary_planes)]
    for normal, origin in cut_planes:
        expanded: list[
            tuple[tuple[np.ndarray, np.ndarray], ...]
        ] = []
        for constraints in cell_constraints:
            expanded.append((*constraints, (normal, origin)))
            expanded.append((*constraints, (-normal, origin)))
        cell_constraints = expanded
        if len(cell_constraints) > context.config.verification_profile.maximum_reference_cells:
            return (), CheckResult(
                check_id="system.reference_cells",
                status=CheckStatus.INDETERMINATE,
                method="P0 convex plane-cell enumeration",
                diagnostics=(
                    Diagnostic(
                        code="RESOURCE_LIMIT",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Reference cell count exceeded maximum_reference_cells",
                    ),
                ),
            )

    reference_cells = []
    for constraints in cell_constraints:
        vertices = _cell_vertices(constraints, tolerance_m)
        volume = _cell_volume(vertices, constraints, tolerance_m)
        if volume <= context.config.tolerances.degenerate_volume_m3:
            continue
        centroid = np.mean(np.vstack(vertices), axis=0)
        reference_cells.append((centroid, np.vstack(vertices), volume))

    if not reference_cells:
        return (), CheckResult(
            check_id="system.reference_cells",
            status=CheckStatus.INDETERMINATE,
            method="P0 convex plane-cell enumeration",
            diagnostics=(
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="No non-degenerate reference cells were constructed",
                ),
            ),
        )
    return tuple(reference_cells), None


def _reference_cell_assignment(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    backend: GeometryBackend,
) -> tuple[list[tuple[np.ndarray, float, int]], CheckResult | None]:
    cells, failure = _build_reference_cells(working, context)
    if failure is not None:
        return [], failure
    assignments: list[tuple[np.ndarray, float, int]] = []
    for centroid, _vertices, volume in cells:
        containing_blocks = 0
        for block in system.blocks:
            location = backend.point_in_block(
                centroid,
                block,
                system,
            )
            if not location.is_success:
                return [], CheckResult(
                    check_id="system.reference_cells",
                    status=CheckStatus.INDETERMINATE,
                    method="reference-cell candidate assignment",
                    diagnostics=location.diagnostics,
                )
            containing_blocks += int(location.value == 1)
        assignments.append((centroid, volume, containing_blocks))
    return assignments, None


def check_duplicate_blocks(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    del context, backend
    signatures: dict[tuple[int, ...], int] = {}
    shells = {shell.shell_id: shell for shell in system.shells}
    for block in system.blocks:
        shell = shells.get(block.outer_shell_id)
        if shell is None:
            return _result(
                "system.duplicate_blocks",
                CheckStatus.FAIL,
                "block shell reference",
                (
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Block references an unknown shell",
                    ),
                ),
            )
        signature = tuple(
            sorted(int(face_use.face_id) for face_use in shell.face_uses)
        )
        if signature in signatures:
            return _result(
                "system.duplicate_blocks",
                CheckStatus.FAIL,
                "normalized face-set duplicate candidate",
                (
                    Diagnostic(
                        code="OVERLAPPING_BLOCKS",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Two block candidates use the same face set",
                    ),
                ),
            )
        signatures[signature] = int(block.block_id)
    return _result(
        "system.duplicate_blocks",
        CheckStatus.PASS,
        "candidate face-set and shell reference uniqueness",
    )


def check_interior_overlaps(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    bounds = [
        _block_shell_bounds(system, block)
        for block in system.blocks
    ]
    for first_index, first_bounds in enumerate(bounds):
        if first_bounds is None:
            return _result(
                "system.interior_overlaps",
                CheckStatus.INDETERMINATE,
                "block AABB construction",
                (
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Block bounds could not be constructed",
                    ),
                ),
            )
        first_minimum, first_maximum = first_bounds
        for second_index in range(first_index + 1, len(bounds)):
            second_bounds = bounds[second_index]
            if second_bounds is None:
                continue
            second_minimum, second_maximum = second_bounds
            overlap_minimum = np.maximum(first_minimum, second_minimum)
            overlap_maximum = np.minimum(first_maximum, second_maximum)
            if np.any(overlap_maximum <= overlap_minimum):
                continue
            center = (overlap_minimum + overlap_maximum) * 0.5
            first_location = backend.point_in_block(
                center,
                system.blocks[first_index],
                system,
            )
            second_location = backend.point_in_block(
                center,
                system.blocks[second_index],
                system,
            )
            if not first_location.is_success or not second_location.is_success:
                return _result(
                    "system.interior_overlaps",
                    CheckStatus.INDETERMINATE,
                    "candidate overlap point-in-block validation",
                    (*first_location.diagnostics, *second_location.diagnostics),
                )
            if first_location.value == 1 and second_location.value == 1:
                return _result(
                    "system.interior_overlaps",
                    CheckStatus.FAIL,
                    "strict interior witness point for block overlap",
                    (
                        Diagnostic(
                            code="OVERLAPPING_BLOCKS",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Two blocks contain a strict interior witness point",
                        ),
                    ),
                )
    return _result(
        "system.interior_overlaps",
        CheckStatus.PASS,
        "P0 AABB candidates with strict interior witnesses",
    )


def check_coverage(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    assignments, failure = _reference_cell_assignment(
        system,
        working,
        context,
        backend,
    )
    if failure is not None:
        return _result(
            "system.coverage",
            failure.status,
            failure.method,
            failure.diagnostics,
        )
    if any(container_count == 0 for _, _, container_count in assignments):
        return _result(
            "system.coverage",
            CheckStatus.FAIL,
            "independent convex reference-cell coverage",
            (
                Diagnostic(
                    code="UNCOVERED_REGION",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="At least one reference cell is not covered by a candidate block",
                ),
            ),
        )
    return _result(
        "system.coverage",
        CheckStatus.PASS,
        "every independent convex reference cell has a candidate owner",
    )


def check_volume_balance(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    if system.model_revision != working.model_revision:
        return _result(
            "system.volume_balance",
            CheckStatus.FAIL,
            "revision and volume balance",
            (
                Diagnostic(
                    code="REVISION_MISMATCH",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Candidate and working revisions differ",
                ),
            ),
        )
    reference_cells, reference_failure = _build_reference_cells(
        working,
        context,
    )
    if reference_failure is not None:
        return _result(
            "system.volume_balance",
            reference_failure.status,
            reference_failure.method,
            reference_failure.diagnostics,
        )
    source_volume = sum(volume for _, _, volume in reference_cells)
    block_volume = 0.0
    for block in system.blocks:
        shell = next(
            (shell for shell in system.shells if shell.shell_id == block.outer_shell_id),
            None,
        )
        if shell is None:
            return _result(
                "system.volume_balance",
                CheckStatus.FAIL,
                "candidate volume references",
                (
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Block references an unknown shell",
                    ),
                ),
            )
        measure = backend.measure_shell(shell, system.arrangement)
        if not measure.is_success or measure.value is None:
            return _result(
                "system.volume_balance",
                CheckStatus.INDETERMINATE,
                "candidate shell measurement",
                measure.diagnostics,
            )
        block_volume += abs(measure.value.value)

    tolerance = (
        context.config.tolerances.volume_comparison_abs_m3
        + context.config.tolerances.volume_comparison_rel * source_volume
    )
    if abs(block_volume - source_volume) <= tolerance:
        return _result(
            "system.volume_balance",
            CheckStatus.PASS,
            "block total versus P0 unit-rock volume",
        )
    return _result(
        "system.volume_balance",
        CheckStatus.FAIL,
        "block total versus P0 unit-rock volume",
        (
            Diagnostic(
                code="UNCOVERED_REGION",
                severity=Severity.ERROR,
                stage="verification.system_checks",
                message="Block volume sum differs from the source volume",
            ),
        ),
    )


def check_interface_consistency(
    system: CandidateBlockSystem,
    interfaces: Sequence[SharedInterface],
    working: WorkingModel,
    context: RunContext,
) -> CheckResult:
    del context
    if system.model_revision != working.model_revision:
        return _result(
            "system.interface_consistency",
            CheckStatus.FAIL,
            "revision consistency",
            (
                Diagnostic(
                    code="REVISION_MISMATCH",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Interface and candidate revisions differ",
                ),
            ),
        )
    face_ids = {
        face.face_id
        for face in system.arrangement.faces
    }
    block_ids = {
        block.block_id
        for block in system.blocks
    }
    for interface in interfaces:
        if interface.face_id not in face_ids:
            return _result(
                "system.interface_consistency",
                CheckStatus.FAIL,
                "interface face reference",
                (
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Interface references an unknown face",
                    ),
                ),
            )
        for side in (interface.side_a, interface.side_b):
            if side.block_id is not None and side.block_id not in block_ids:
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "interface block reference",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Interface references an unknown block",
                        ),
                    ),
                )
    return _result(
        "system.interface_consistency",
        CheckStatus.PASS,
        "face and block reference consistency",
    )
