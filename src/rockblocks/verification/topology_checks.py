"""Topology checks."""

from collections import deque

import numpy as np

from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, Severity
from rockblocks.domain.topology import EdgeNetwork
from rockblocks.domain.verification import CheckResult


def check_edge_reversals(
    network: EdgeNetwork,
) -> CheckResult:
    edge_by_id = {}
    for edge in network.edges:
        if edge.edge_id in edge_by_id:
            return CheckResult(
                check_id="topology.edge_reversals",
                status=CheckStatus.FAIL,
                method="edge identifier uniqueness",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.topology_checks",
                        message=f"Duplicate EdgeId {int(edge.edge_id)} in network",
                    ),
                ),
            )
        if edge.start_vertex_id == edge.end_vertex_id or edge.edge_id == edge.reverse_edge_id:
            return CheckResult(
                check_id="topology.edge_reversals",
                status=CheckStatus.FAIL,
                method="edge endpoint and reverse non-identity check",
                diagnostics=(
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.topology_checks",
                        message="DirectedEdge has identical endpoints or self-reverse reference",
                    ),
                ),
            )
        edge_by_id[edge.edge_id] = edge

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
        method="all directed edges have valid distinct endpoints and exact reverse pairs",
    )


def check_shell_closure(
    system: CandidateBlockSystem,
    *,
    allow_holes: bool = False,
    allow_pinch_edges: bool = False,
) -> CheckResult:
    reversals = check_edge_reversals(system.arrangement.network)
    if reversals.status != CheckStatus.PASS:
        return CheckResult(
            check_id="topology.shell_closure",
            status=CheckStatus.FAIL,
            method="edge reversal prerequisite",
            diagnostics=reversals.diagnostics,
        )

    if not system.shells:
        return CheckResult(
            check_id="topology.shell_closure",
            status=CheckStatus.FAIL,
            method="non-empty shell presence",
            diagnostics=(
                Diagnostic(
                    code="NONMANIFOLD_BOUNDARY",
                    severity=Severity.ERROR,
                    stage="verification.topology_checks",
                    message="Candidate block system contains no shells",
                ),
            ),
        )

    edge_by_id = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    vertex_by_id = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in system.arrangement.network.vertices.vertices
    }
    face_by_id = {
        face.face_id: face
        for face in system.arrangement.faces
    }
    vertex_by_id = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in system.arrangement.network.vertices.vertices
    }
    for shell in system.shells:
        if not shell.face_uses:
            return CheckResult(
                check_id="topology.shell_closure",
                status=CheckStatus.FAIL,
                method="non-empty shell face uses",
                diagnostics=(
                    Diagnostic(
                        code="NONMANIFOLD_BOUNDARY",
                        severity=Severity.ERROR,
                        stage="verification.topology_checks",
                        message=f"Shell {int(shell.shell_id)} has no face uses",
                    ),
                ),
            )

        seen_face_ids = set()
        uses: dict[int, int] = {}
        balances: dict[int, int] = {}
        for face_use in shell.face_uses:
            if face_use.face_id in seen_face_ids:
                return CheckResult(
                    check_id="topology.shell_closure",
                    status=CheckStatus.FAIL,
                    method="duplicate face use in shell check",
                    diagnostics=(
                        Diagnostic(
                            code="NONMANIFOLD_BOUNDARY",
                            severity=Severity.ERROR,
                            stage="verification.topology_checks",
                            message="Shell uses the same face more than once",
                        ),
                    ),
                )
            seen_face_ids.add(face_use.face_id)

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
            if face.inner_loops and not allow_holes:
                return CheckResult(
                    check_id="topology.shell_closure",
                    status=CheckStatus.INDETERMINATE,
                    method="P0 no-holes shell face check",
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="verification.topology_checks",
                            message="Faces with inner hole loops are outside P0",
                        ),
                    ),
                )
            if len(face.outer_loop.edge_ids) < 3:
                return CheckResult(
                    check_id="topology.shell_closure",
                    status=CheckStatus.FAIL,
                    method="shell face edge count check",
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.topology_checks",
                            message="Shell face has fewer than three outer edges",
                        ),
                    ),
                )
            for loop in (face.outer_loop, *face.inner_loops):
                for edge_id in loop.edge_ids:
                    edge = edge_by_id.get(edge_id)
                    if edge is None:
                        return CheckResult(
                            check_id="topology.shell_closure",
                            status=CheckStatus.FAIL,
                            method="shell edge references",
                            diagnostics=(
                                Diagnostic(
                                    code="INVALID_EDGE_INCIDENCE",
                                    severity=Severity.ERROR,
                                    stage="verification.topology_checks",
                                    message=f"Shell face references unknown EdgeId {int(edge_id)}",
                                ),
                            ),
                        )
                    base_id = min(int(edge_id), int(edge.reverse_edge_id))
                    sign = face_use.orientation
                    if int(edge_id) != base_id:
                        sign = -sign
                    uses[base_id] = uses.get(base_id, 0) + 1
                    balances[base_id] = balances.get(base_id, 0) + sign
        # With pinch/slit capabilities enabled, concave pinch edges may carry
        # more than two uses (e.g. count == 4 with balance == 0); only fail on
        # missing (count < 2) or odd (count % 2 != 0) uses. The direction
        # balance check always applies. The default P0 profile keeps count == 2.
        if not uses or any(
            (count < 2 or count % 2 != 0) if allow_pinch_edges else count != 2
            for count in uses.values()
        ) or any(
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


def _is_collinear_degree_two_split(
    vertex_id: int,
    vertex_edge_faces: dict[tuple[int, int], list[int]],
    vertex_by_id: dict[int, np.ndarray],
    link: dict[int, list[int]],
    *,
    angle_tolerance: float = 1e-9,
) -> bool:
    if len(link) != 2:
        return False
    if any(len(neighbours) != 2 for neighbours in link.values()):
        return False

    neighbour_ids: set[int] = set()
    for edge_pair in vertex_edge_faces:
        u, v = edge_pair
        if u == vertex_id:
            neighbour_ids.add(v)
        elif v == vertex_id:
            neighbour_ids.add(u)
    if len(neighbour_ids) != 2:
        return False

    origin = vertex_by_id[vertex_id]
    neighbours = [vertex_by_id[neighbour_id] for neighbour_id in neighbour_ids]
    first = neighbours[0] - origin
    second = neighbours[1] - origin
    first_norm = float(np.linalg.norm(first))
    second_norm = float(np.linalg.norm(second))
    if first_norm <= angle_tolerance or second_norm <= angle_tolerance:
        return False
    first_unit = first / first_norm
    second_unit = second / second_norm
    opposite = float(np.dot(first_unit, second_unit)) < -(
        1.0 - angle_tolerance
    )
    cross_norm = float(np.linalg.norm(np.cross(first_unit, second_unit)))
    return bool(opposite and cross_norm <= angle_tolerance)


def check_vertex_neighborhoods(
    system: CandidateBlockSystem,
    *,
    allow_holes: bool = False,
    allow_pinch_edges: bool = False,
) -> CheckResult:
    closure = check_shell_closure(
        system,
        allow_holes=allow_holes,
        allow_pinch_edges=allow_pinch_edges,
    )
    if closure.status != CheckStatus.PASS:
        return CheckResult(
            check_id="topology.vertex_neighborhoods",
            status=closure.status,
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
    vertex_by_id = {
        int(vertex.vertex_id): np.asarray(vertex.xyz, dtype=np.float64)
        for vertex in system.arrangement.network.vertices.vertices
    }
    for shell in system.shells:
        # vertex_id -> undirected incident edge pair -> list[face_index]
        vertex_edge_faces: dict[int, dict[tuple[int, int], list[int]]] = {}
        vertex_faces: dict[int, set[int]] = {}
        for face_index, face_use in enumerate(shell.face_uses):
            face = face_by_id[face_use.face_id]
            for loop in (face.outer_loop, *face.inner_loops):
                for edge_id in loop.edge_ids:
                    edge = edge_by_id[edge_id]
                    u = int(edge.start_vertex_id)
                    v = int(edge.end_vertex_id)
                    pair = (u, v) if u < v else (v, u)
                    for vertex_id in (u, v):
                        vertex_faces.setdefault(vertex_id, set()).add(face_index)
                        vertex_edge_faces.setdefault(vertex_id, {}).setdefault(
                            pair,
                            [],
                        ).append(face_index)

        for vertex_id, face_indices in vertex_faces.items():
            link: dict[int, list[int]] = {
                face_index: []
                for face_index in face_indices
            }
            for f_indices in vertex_edge_faces[vertex_id].values():
                if allow_pinch_edges:
                    if len(f_indices) < 2 or len(f_indices) % 2 != 0:
                        return CheckResult(
                            check_id="topology.vertex_neighborhoods",
                            status=CheckStatus.FAIL,
                            method="vertex incident edge manifoldness",
                            diagnostics=(
                                Diagnostic(
                                    code="NONMANIFOLD_BOUNDARY",
                                    severity=Severity.ERROR,
                                    stage="verification.topology_checks",
                                    message=f"Vertex {vertex_id} has non-manifold incident edge",
                                ),
                            ),
                        )
                    if len(f_indices) == 2 and f_indices[0] != f_indices[1]:
                        link[f_indices[0]].append(f_indices[1])
                        link[f_indices[1]].append(f_indices[0])
                    else:
                        for i in range(0, len(f_indices), 2):
                            a, b = f_indices[i], f_indices[i + 1]
                            link[a].append(b)
                            link[b].append(a)
                else:
                    if len(f_indices) != 2 or f_indices[0] == f_indices[1]:
                        return CheckResult(
                            check_id="topology.vertex_neighborhoods",
                            status=CheckStatus.FAIL,
                            method="vertex incident edge manifoldness",
                            diagnostics=(
                                Diagnostic(
                                    code="NONMANIFOLD_BOUNDARY",
                                    severity=Severity.ERROR,
                                    stage="verification.topology_checks",
                                    message=f"Vertex {vertex_id} has non-manifold incident edge",
                                ),
                            ),
                        )
                    link[f_indices[0]].append(f_indices[1])
                    link[f_indices[1]].append(f_indices[0])

            collinear_degree_two = _is_collinear_degree_two_split(
                vertex_id,
                vertex_edge_faces[vertex_id],
                vertex_by_id,
                link,
            )
            if len(link) < 3 and not collinear_degree_two and not (
                allow_pinch_edges
                and all(len(nbrs) >= 2 and len(nbrs) % 2 == 0 for nbrs in link.values())
            ):
                return CheckResult(
                    check_id="topology.vertex_neighborhoods",
                    status=CheckStatus.FAIL,
                    method="face-link 2-regular cycle at shell vertices",
                    diagnostics=(
                        Diagnostic(
                            code="NONMANIFOLD_BOUNDARY",
                            severity=Severity.ERROR,
                            stage="verification.topology_checks",
                            message=f"Vertex {vertex_id} does not form a 2-regular face cycle",
                        ),
                    ),
                )
            if len(link) >= 3 and any(
                (len(nbrs) < 2 or len(nbrs) % 2 != 0) if allow_pinch_edges else len(nbrs) != 2
                for nbrs in link.values()
            ):
                return CheckResult(
                    check_id="topology.vertex_neighborhoods",
                    status=CheckStatus.FAIL,
                    method="face-link 2-regular cycle at shell vertices",
                    diagnostics=(
                        Diagnostic(
                            code="NONMANIFOLD_BOUNDARY",
                            severity=Severity.ERROR,
                            stage="verification.topology_checks",
                            message=f"Vertex {vertex_id} does not form a 2-regular face cycle",
                        ),
                    ),
                )

            start = min(link)
            visited: set[int] = {start}
            queue: deque[int] = deque((start,))
            while queue:
                curr = queue.popleft()
                for nbr in link[curr]:
                    if nbr not in visited:
                        visited.add(nbr)
                        queue.append(nbr)
            if not allow_pinch_edges and len(visited) != len(link):
                return CheckResult(
                    check_id="topology.vertex_neighborhoods",
                    status=CheckStatus.FAIL,
                    method="connected single-cycle BFS at shell vertices",
                    diagnostics=(
                        Diagnostic(
                            code="NONMANIFOLD_BOUNDARY",
                            severity=Severity.ERROR,
                            stage="verification.topology_checks",
                            message=f"Vertex {vertex_id} has disconnected face-link cycles (pinch vertex)",
                        ),
                    ),
                )

    return CheckResult(
        check_id="topology.vertex_neighborhoods",
        status=CheckStatus.PASS,
        method="single connected 2-regular face-link cycle at shell vertices",
    )
