"""Block candidate checks."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem, Shell
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, OperationStatus, Severity
from rockblocks.domain.topology import FaceArrangement
from rockblocks.domain.verification import CheckResult
from rockblocks.geometry._triangulation import _triangulate_polygon_3d
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.verification.geometry_checks import check_self_intersections
from rockblocks.verification.topology_checks import (
    check_shell_closure,
    check_vertex_neighborhoods,
)


def _shell_triangles(
    shell: Shell,
    arrangement: FaceArrangement,
    area_tol: float,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]] | None:
    vertices = {
        int(vertex.vertex_id): vertex.xyz
        for vertex in arrangement.network.vertices.vertices
    }
    edges = {
        int(edge.edge_id): edge
        for edge in arrangement.network.edges
    }
    faces = {
        int(face.face_id): face
        for face in arrangement.faces
    }
    triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for face_use in shell.face_uses:
        face = faces.get(int(face_use.face_id))
        if face is None:
            return None
        ordered_edge_ids = face.outer_loop.edge_ids
        if face_use.orientation == -1:
            ordered_edge_ids = tuple(reversed(ordered_edge_ids))
        polygon: list[np.ndarray] = []
        for edge_id in ordered_edge_ids:
            edge = edges.get(int(edge_id))
            if edge is None:
                return None
            vid = (
                int(edge.start_vertex_id)
                if face_use.orientation == 1
                else int(edge.end_vertex_id)
            )
            pt = vertices.get(vid)
            if pt is None:
                return None
            polygon.append(pt)
        face_tris = _triangulate_polygon_3d(polygon, area_tol=area_tol)
        if not face_tris:
            return None
        triangles.extend(face_tris)
    return triangles


def _independent_signed_volume(
    shell: Shell,
    arrangement: FaceArrangement,
    area_tol: float,
) -> float | None:
    triangles = _shell_triangles(shell, arrangement, area_tol)
    if not triangles:
        return None
    ref = triangles[0][0]
    volume = 0.0
    for first, second, third in triangles:
        volume += (
            float(
                np.dot(
                    first - ref,
                    np.cross(second - ref, third - ref),
                )
            )
            / 6.0
        )
    return volume


def _verify_interior_separation(
    block,
    shell: Shell,
    system: CandidateBlockSystem,
    context: RunContext,
    backend: GeometryBackend,
) -> tuple[bool, CheckStatus, tuple[Diagnostic, ...]]:
    area_tol = context.config.tolerances.degenerate_area_m2
    pos_tol = context.config.tolerances.position_residual_m
    triangles = _shell_triangles(shell, system.arrangement, area_tol)
    if not triangles:
        return (
            False,
            CheckStatus.FAIL,
            (
                Diagnostic(
                    code="INVALID_EDGE_INCIDENCE",
                    severity=Severity.ERROR,
                    stage="verification.block_checks",
                    message="Block shell triangles could not be built",
                ),
            ),
        )
    coords = np.vstack([pt for tri in triangles for pt in tri])
    min_extent = float(np.min(np.ptp(coords, axis=0)))
    if min_extent <= pos_tol:
        return (
            False,
            CheckStatus.INDETERMINATE,
            (
                Diagnostic(
                    code="UNCERTAIN_GEOMETRIC_PREDICATE",
                    severity=Severity.WARNING,
                    stage="verification.block_checks",
                    message="Block bounding box extent is degenerate",
                ),
            ),
        )
    weighted_tris = []
    for a, b, c in triangles:
        cross = np.cross(b - a, c - a)
        norm = float(np.linalg.norm(cross))
        area = 0.5 * norm
        if area <= area_tol:
            continue
        perim = float(
            np.linalg.norm(b - a) + np.linalg.norm(c - b) + np.linalg.norm(a - c)
        )
        if perim <= 0.0:
            continue
        inradius = 2.0 * area / perim
        weighted_tris.append((area, (a + b + c) / 3.0, cross / norm, inradius))
    weighted_tris.sort(key=lambda item: -item[0])

    for _area, centroid, outward, inradius in weighted_tris:
        initial = min(0.25 * inradius, 0.25 * min_extent)
        for attempt in range(41):
            offset = initial * (2.0**-attempt)
            if pos_tol > 0.0 and offset < 10.0 * pos_tol:
                break
            probe = readonly_float_array(centroid - offset * outward, expected_shape=(3,))
            loc = backend.point_in_block(probe, block, system)
            if loc.status == OperationStatus.FAILED:
                return False, CheckStatus.FAIL, loc.diagnostics
            if loc.is_success and loc.value == 1:
                return True, CheckStatus.PASS, ()

    return (
        False,
        CheckStatus.INDETERMINATE,
        (
            Diagnostic(
                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                severity=Severity.WARNING,
                stage="verification.block_checks",
                message="Could not confirm a strict interior point for block",
            ),
        ),
    )


def check_block_volumes(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return CheckResult(
            check_id="block.volumes",
            status=CheckStatus.INDETERMINATE,
            method="cancellation check",
            diagnostics=(
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.block_checks",
                    message="Block volume check cancelled",
                ),
            ),
        )

    threshold = context.config.tolerances.degenerate_volume_m3
    shells = {shell.shell_id: shell for shell in system.shells}
    for block in system.blocks:
        if block.cavity_shell_ids:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.INDETERMINATE,
                method="P0 single-shell block profile",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_MULTIPLE_SHELLS",
                        severity=Severity.WARNING,
                        stage="verification.block_checks",
                        message="Cavity shells are outside P0",
                    ),
                ),
            )
        shell = shells.get(block.outer_shell_id)
        if shell is None:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.FAIL,
                method="block shell reference and volume",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block references an unknown shell",
                    ),
                ),
            )
        measure = backend.measure_shell(shell, system.arrangement)
        if measure.status == OperationStatus.FAILED:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.FAIL,
                method="backend shell volume",
                diagnostics=measure.diagnostics,
            )
        if not measure.is_success or measure.value is None:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.INDETERMINATE,
                method="backend shell volume",
                diagnostics=measure.diagnostics,
            )
        volume = float(measure.value.value)
        if not np.isfinite(volume) or volume <= 0.0:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.FAIL,
                method="positive finite block volume validation",
                diagnostics=(
                    Diagnostic(
                        code="NONMANIFOLD_BOUNDARY",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block volume is zero, negative, or non-finite",
                    ),
                ),
            )
        if volume <= threshold:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.INDETERMINATE,
                method="finite positive volume validation",
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="verification.block_checks",
                        message="Block volume is within degenerate threshold",
                    ),
                ),
            )
    return CheckResult(
        check_id="block.volumes",
        status=CheckStatus.PASS,
        method="all block outer shells have finite positive volume",
    )


def check_block_connectedness(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return CheckResult(
            check_id="block.connectedness",
            status=CheckStatus.INDETERMINATE,
            method="cancellation check",
            diagnostics=(
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.block_checks",
                    message="Block connectedness check cancelled",
                ),
            ),
        )

    for prereq in (
        check_shell_closure(system),
        check_vertex_neighborhoods(system),
        check_self_intersections(system, context, backend=backend),
    ):
        if prereq.status != CheckStatus.PASS:
            return CheckResult(
                check_id="block.connectedness",
                status=prereq.status,
                method=f"prerequisite ({prereq.check_id})",
                diagnostics=prereq.diagnostics,
            )

    edge_by_id = {
        int(edge.edge_id): edge
        for edge in system.arrangement.network.edges
    }
    face_to_edge_pairs: dict[int, set[tuple[int, int]]] = {}
    for face in system.arrangement.faces:
        pairs: set[tuple[int, int]] = set()
        for edge_id in face.outer_loop.edge_ids:
            edge = edge_by_id.get(int(edge_id))
            if edge is None:
                return CheckResult(
                    check_id="block.connectedness",
                    status=CheckStatus.FAIL,
                    method="face graph edge existence",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.block_checks",
                            message=f"Face references unknown EdgeId {int(edge_id)}",
                        ),
                    ),
                )
            u = int(edge.start_vertex_id)
            v = int(edge.end_vertex_id)
            pairs.add((u, v) if u < v else (v, u))
        face_to_edge_pairs[int(face.face_id)] = pairs

    shells = {shell.shell_id: shell for shell in system.shells}
    for block in system.blocks:
        if block.cavity_shell_ids:
            return CheckResult(
                check_id="block.connectedness",
                status=CheckStatus.INDETERMINATE,
                method="P0 single-shell block profile",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_MULTIPLE_SHELLS",
                        severity=Severity.WARNING,
                        stage="verification.block_checks",
                        message="Cavity shells are outside P0",
                    ),
                ),
            )
        shell = shells.get(block.outer_shell_id)
        if shell is None:
            return CheckResult(
                check_id="block.connectedness",
                status=CheckStatus.FAIL,
                method="edge-sharing face graph connectivity",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block references an unknown shell",
                    ),
                ),
            )
        unseen = {int(face_use.face_id) for face_use in shell.face_uses}
        if not unseen or any(fid not in face_to_edge_pairs for fid in unseen):
            return CheckResult(
                check_id="block.connectedness",
                status=CheckStatus.FAIL,
                method="edge-sharing face graph connectivity",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block shell has empty or invalid face uses",
                    ),
                ),
            )
        stack = [min(unseen)]
        while stack:
            current = stack.pop()
            if current not in unseen:
                continue
            unseen.remove(current)
            current_pairs = face_to_edge_pairs[current]
            for other in list(unseen):
                if current_pairs & face_to_edge_pairs[other]:
                    stack.append(other)
        if unseen:
            return CheckResult(
                check_id="block.connectedness",
                status=CheckStatus.FAIL,
                method="edge-sharing single-shell face graph connectivity",
                diagnostics=(
                    Diagnostic(
                        code="NONMANIFOLD_BOUNDARY",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block edge-sharing face graph is disconnected",
                    ),
                ),
            )

        ok, status, diags = _verify_interior_separation(
            block,
            shell,
            system,
            context,
            backend,
        )
        if not ok:
            return CheckResult(
                check_id="block.connectedness",
                status=status,
                method="stable interior witness verification",
                diagnostics=diags,
            )

    return CheckResult(
        check_id="block.connectedness",
        status=CheckStatus.PASS,
        method="manifold edge-sharing connectivity with verified interior regions",
    )


def check_shell_orientation(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return CheckResult(
            check_id="block.shell_orientation",
            status=CheckStatus.INDETERMINATE,
            method="cancellation check",
            diagnostics=(
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.block_checks",
                    message="Shell orientation check cancelled",
                ),
            ),
        )

    for prereq in (
        check_shell_closure(system),
        check_self_intersections(system, context, backend=backend),
    ):
        if prereq.status != CheckStatus.PASS:
            return CheckResult(
                check_id="block.shell_orientation",
                status=prereq.status,
                method=f"prerequisite ({prereq.check_id})",
                diagnostics=prereq.diagnostics,
            )

    area_tol = context.config.tolerances.degenerate_area_m2
    shells = {shell.shell_id: shell for shell in system.shells}
    for block in system.blocks:
        if block.cavity_shell_ids:
            return CheckResult(
                check_id="block.shell_orientation",
                status=CheckStatus.INDETERMINATE,
                method="P0 single-shell orientation profile",
                diagnostics=(
                    Diagnostic(
                        code="UNSUPPORTED_MULTIPLE_SHELLS",
                        severity=Severity.WARNING,
                        stage="verification.block_checks",
                        message="Cavity shells are outside P0",
                    ),
                ),
            )
        shell = shells.get(block.outer_shell_id)
        if shell is None:
            return CheckResult(
                check_id="block.shell_orientation",
                status=CheckStatus.FAIL,
                method="shell reference validation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block references an unknown outer shell",
                    ),
                ),
            )
        signed_volume = _independent_signed_volume(
            shell,
            system.arrangement,
            area_tol,
        )
        if signed_volume is None:
            return CheckResult(
                check_id="block.shell_orientation",
                status=CheckStatus.FAIL,
                method="independent signed volume calculation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Shell geometry could not be triangulated for orientation check",
                    ),
                ),
            )
        if signed_volume <= 0.0:
            return CheckResult(
                check_id="block.shell_orientation",
                status=CheckStatus.FAIL,
                method="outward shell signed volume",
                diagnostics=(
                    Diagnostic(
                        code="NONMANIFOLD_BOUNDARY",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block outer shell is not oriented with outward normals",
                    ),
                ),
            )
    return CheckResult(
        check_id="block.shell_orientation",
        status=CheckStatus.PASS,
        method="closed non-self-intersecting outer shells have consistent outward orientation",
    )
