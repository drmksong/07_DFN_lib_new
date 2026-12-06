"""Block candidate checks."""

from collections import defaultdict

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, Severity
from rockblocks.domain.verification import CheckResult
from rockblocks.geometry.backend.protocol import GeometryBackend


def check_block_volumes(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    threshold = context.config.tolerances.degenerate_volume_m3
    shells = {shell.shell_id: shell for shell in system.shells}
    for block in system.blocks:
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
        if not measure.is_success or measure.value is None:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.INDETERMINATE,
                method="backend shell volume",
                diagnostics=measure.diagnostics,
            )
        if not np.isfinite(measure.value.value) or measure.value.value <= threshold:
            return CheckResult(
                check_id="block.volumes",
                status=CheckStatus.INDETERMINATE,
                method="finite positive volume validation",
                diagnostics=(
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="verification.block_checks",
                        message="Block volume is zero, degenerate, or non-finite",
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
    del context, backend
    face_to_vertex_ids: dict[int, set[int]] = {}
    edge_by_id = {
        int(edge.edge_id): edge
        for edge in system.arrangement.network.edges
    }
    for face in system.arrangement.faces:
        vertices = set()
        for edge_id in face.outer_loop.edge_ids:
            edge = edge_by_id.get(int(edge_id))
            if edge is not None:
                vertices.add(int(edge.start_vertex_id))
                vertices.add(int(edge.end_vertex_id))
        face_to_vertex_ids[int(face.face_id)] = vertices

    for block in system.blocks:
        shell = next(
            (shell for shell in system.shells if shell.shell_id == block.outer_shell_id),
            None,
        )
        if shell is None:
            return CheckResult(
                check_id="block.connectedness",
                status=CheckStatus.FAIL,
                method="face graph connectivity",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block references an unknown shell",
                    ),
                ),
            )
        unseen = {
            int(face_use.face_id)
            for face_use in shell.face_uses
        }
        if not unseen:
            return CheckResult(
                check_id="block.connectedness",
                status=CheckStatus.FAIL,
                method="face graph connectivity",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block shell has no face uses",
                    ),
                ),
            )
        stack = [min(unseen)]
        while stack:
            current = stack.pop()
            if current not in unseen:
                continue
            unseen.remove(current)
            current_vertices = face_to_vertex_ids.get(current, set())
            for other in list(unseen):
                if current_vertices & face_to_vertex_ids.get(other, set()):
                    stack.append(other)
        if unseen:
            return CheckResult(
                check_id="block.connectedness",
                status=CheckStatus.FAIL,
                method="single-shell face graph connectivity",
                diagnostics=(
                    Diagnostic(
                        code="NONMANIFOLD_BOUNDARY",
                        severity=Severity.ERROR,
                        stage="verification.block_checks",
                        message="Block face graph is disconnected",
                    ),
                ),
            )
    return CheckResult(
        check_id="block.connectedness",
        status=CheckStatus.PASS,
        method="single-shell face graph connectivity",
    )


def check_shell_orientation(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    from rockblocks.reconstruction.shell_grouping import ShellGrouper

    shells = {shell.shell_id: shell for shell in system.shells}
    face_by_id = {
        face.face_id: face
        for face in system.arrangement.faces
    }
    for block in system.blocks:
        shell = shells.get(block.outer_shell_id)
        if shell is None:
            continue
        for face_use in shell.face_uses:
            face = face_by_id.get(face_use.face_id)
            if face is None:
                return CheckResult(
                    check_id="block.shell_orientation",
                    status=CheckStatus.FAIL,
                    method="face use reference",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.block_checks",
                            message="Shell references an unknown face",
                        ),
                    ),
                )
        grouper = ShellGrouper(backend)
        signed_volume = grouper._signed_volume(shell, system.arrangement)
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
        method="all shell face uses are valid and outer shells have positive volume",
    )
