"""Topology checks."""

from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, Severity
from rockblocks.domain.topology import EdgeNetwork
from rockblocks.domain.verification import CheckResult


def check_edge_reversals(
    network: EdgeNetwork,
) -> CheckResult:
    edge_by_id = {edge.edge_id: edge for edge in network.edges}
    for edge in network.edges:
        reverse = edge_by_id.get(edge.reverse_edge_id)
        if (
            reverse is None
            or reverse.start_vertex_id != edge.end_vertex_id
            or reverse.end_vertex_id != edge.start_vertex_id
            or reverse.reverse_edge_id != edge.edge_id
        ):
            return CheckResult(
                check_id="topology.edge_reversals",
                status=CheckStatus.FAIL,
                method="reverse edge reference and endpoint validation",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.topology_checks",
                        message="Reverse edge relation is inconsistent",
                    ),
                ),
            )
    return CheckResult(
        check_id="topology.edge_reversals",
        status=CheckStatus.PASS,
        method="all directed edges have exact reverse pairs",
    )


def check_shell_closure(
    system: CandidateBlockSystem,
) -> CheckResult:
    edge_by_id = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    face_by_id = {
        face.face_id: face
        for face in system.arrangement.faces
    }
    for shell in system.shells:
        uses: dict[int, int] = {}
        balances: dict[int, int] = {}
        for face_use in shell.face_uses:
            face = face_by_id.get(face_use.face_id)
            if face is None:
                return CheckResult(
                    check_id="topology.shell_closure",
                    status=CheckStatus.FAIL,
                    method="shell face references",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.topology_checks",
                            message="Shell references an unknown face",
                        ),
                    ),
                )
            for edge_id in face.outer_loop.edge_ids:
                edge = edge_by_id.get(edge_id)
                if edge is None:
                    continue
                base_id = min(int(edge_id), int(edge.reverse_edge_id))
                sign = face_use.orientation
                if int(edge_id) != base_id:
                    sign = -sign
                uses[base_id] = uses.get(base_id, 0) + 1
                balances[base_id] = balances.get(base_id, 0) + sign
        if any(count != 2 for count in uses.values()) or any(
            balance != 0 for balance in balances.values()
        ):
            return CheckResult(
                check_id="topology.shell_closure",
                status=CheckStatus.FAIL,
                method="manifold edge use count and direction cancellation",
                diagnostics=(
                    Diagnostic(
                        code="NONMANIFOLD_BOUNDARY",
                        severity=Severity.ERROR,
                        stage="verification.topology_checks",
                        message="Shell edge closure is inconsistent",
                    ),
                ),
            )
    return CheckResult(
        check_id="topology.shell_closure",
        status=CheckStatus.PASS,
        method="each shell edge has exactly two opposite uses",
    )


def check_vertex_neighborhoods(
    system: CandidateBlockSystem,
) -> CheckResult:
    closure = check_shell_closure(system)
    if closure.status != CheckStatus.PASS:
        return CheckResult(
            check_id="topology.vertex_neighborhoods",
            status=CheckStatus.FAIL,
            method="shell closure prerequisite",
            diagnostics=closure.diagnostics,
        )
    edge_by_id = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    face_by_id = {
        face.face_id: face
        for face in system.arrangement.faces
    }
    for shell in system.shells:
        incident: dict[int, set[int]] = {}
        for face_index, face_use in enumerate(shell.face_uses):
            face = face_by_id.get(face_use.face_id)
            if face is None:
                continue
            for edge_id in face.outer_loop.edge_ids:
                edge = edge_by_id.get(edge_id)
                if edge is None:
                    continue
                incident.setdefault(
                    int(edge.start_vertex_id),
                    set(),
                ).add(face_index)
                incident.setdefault(
                    int(edge.end_vertex_id),
                    set(),
                ).add(face_index)
        for vertex_id, face_indices in incident.items():
            link: dict[int, set[int]] = {
                face_index: set()
                for face_index in face_indices
            }
            ordered = sorted(face_indices)
            for offset, first_index in enumerate(ordered):
                first_edges = set(
                    face_by_id[
                        shell.face_uses[first_index].face_id
                    ].outer_loop.edge_ids
                )
                for second_index in ordered[offset + 1 :]:
                    second_edges = set(
                        face_by_id[
                            shell.face_uses[second_index].face_id
                        ].outer_loop.edge_ids
                    )
                    first_pairs = {
                        frozenset(
                            (
                                int(edge_by_id[edge_id].start_vertex_id),
                                int(edge_by_id[edge_id].end_vertex_id),
                            )
                        )
                        for edge_id in first_edges
                    }
                    second_pairs = {
                        frozenset(
                            (
                                int(edge_by_id[edge_id].start_vertex_id),
                                int(edge_by_id[edge_id].end_vertex_id),
                            )
                        )
                        for edge_id in second_edges
                    }
                    if first_pairs & second_pairs:
                        link[first_index].add(second_index)
                        link[second_index].add(first_index)
            if not link or any(len(neighbours) != 2 for neighbours in link.values()):
                return CheckResult(
                    check_id="topology.vertex_neighborhoods",
                    status=CheckStatus.FAIL,
                    method="face-link cycle at shell vertices",
                    diagnostics=(
                        Diagnostic(
                            code="NONMANIFOLD_BOUNDARY",
                            severity=Severity.ERROR,
                            stage="verification.topology_checks",
                            message=f"Vertex {vertex_id} does not have a single face cycle",
                        ),
                    ),
                )
    return CheckResult(
        check_id="topology.vertex_neighborhoods",
        status=CheckStatus.PASS,
        method="single connected 2-regular face-link cycle at shell vertices",
    )
