"""Shared interface construction."""

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem, RegionSide, SharedInterface
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import BoundaryRole, OperationStatus, Severity
from rockblocks.domain.ids import BlockId, FaceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import DirectedEdge, FacePatch, Vertex
from rockblocks.domain.working import CuttingSurface, WorkingModel


def _polygon_area_2d(points: list[np.ndarray] | np.ndarray) -> float:
    if len(points) < 3:
        return 0.0
    total = 0.0
    count = len(points)
    for index in range(count):
        p = points[index]
        q = points[(index + 1) % count]
        total += float(p[0] * q[1] - q[0] * p[1])
    return 0.5 * total


def _triangulate_2d(
    polygon: np.ndarray,
    area_tol: float,
) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    vertices = [polygon[i] for i in range(polygon.shape[0])]
    if len(vertices) < 3:
        return []
    if _polygon_area_2d(vertices) < 0.0:
        vertices.reverse()

    triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    remaining = list(vertices)
    guard = 0
    while len(remaining) > 3 and guard <= len(remaining) * len(remaining):
        guard += 1
        found_ear = False
        count = len(remaining)
        for index in range(count):
            prev_pt = remaining[(index - 1) % count]
            curr_pt = remaining[index]
            next_pt = remaining[(index + 1) % count]
            e1 = curr_pt - prev_pt
            e2 = next_pt - prev_pt
            cross = float(e1[0] * e2[1] - e1[1] * e2[0])
            if cross <= area_tol:
                continue

            contains_other = False
            for other_index in range(count):
                if other_index in ((index - 1) % count, index, (index + 1) % count):
                    continue
                pt = remaining[other_index]
                c0 = float((curr_pt[0] - prev_pt[0]) * (pt[1] - prev_pt[1]) - (curr_pt[1] - prev_pt[1]) * (pt[0] - prev_pt[0]))
                c1 = float((next_pt[0] - curr_pt[0]) * (pt[1] - curr_pt[1]) - (next_pt[1] - curr_pt[1]) * (pt[0] - curr_pt[0]))
                c2 = float((prev_pt[0] - next_pt[0]) * (pt[1] - next_pt[1]) - (prev_pt[1] - next_pt[1]) * (pt[0] - next_pt[0]))
                if c0 >= -area_tol and c1 >= -area_tol and c2 >= -area_tol:
                    contains_other = True
                    break
            if contains_other:
                continue

            triangles.append((prev_pt, curr_pt, next_pt))
            remaining.pop(index)
            found_ear = True
            break

        if not found_ear:
            return []

    if len(remaining) == 3:
        triangles.append((remaining[0], remaining[1], remaining[2]))
    return triangles


def _clip_polygon_2d(
    subject: list[np.ndarray],
    clip_tri: tuple[np.ndarray, np.ndarray, np.ndarray],
) -> list[np.ndarray]:
    output = list(subject)
    for edge_index in range(3):
        if not output:
            return []
        a = clip_tri[edge_index]
        b = clip_tri[(edge_index + 1) % 3]
        edge = b - a

        def _inside(pt: np.ndarray) -> float:
            return float(edge[0] * (pt[1] - a[1]) - edge[1] * (pt[0] - a[0]))

        def _intersect(p: np.ndarray, q: np.ndarray) -> np.ndarray:
            dp = q - p
            denom = float(edge[0] * dp[1] - edge[1] * dp[0])
            if abs(denom) <= 1e-30:
                return q
            t = float(edge[0] * (a[1] - p[1]) - edge[1] * (a[0] - p[0])) / denom
            return p + t * dp

        next_output: list[np.ndarray] = []
        s = output[-1]
        s_val = _inside(s)
        for e in output:
            e_val = _inside(e)
            if e_val >= 0.0:
                if s_val < 0.0:
                    next_output.append(_intersect(s, e))
                next_output.append(e)
            elif s_val >= 0.0:
                next_output.append(_intersect(s, e))
            s = e
            s_val = e_val
        output = next_output
    return output


def _overlap_area_2d(
    poly_a: np.ndarray,
    poly_b: np.ndarray,
    area_tol: float,
) -> float:
    if (
        float(np.max(poly_a[:, 0])) < float(np.min(poly_b[:, 0]))
        or float(np.max(poly_b[:, 0])) < float(np.min(poly_a[:, 0]))
        or float(np.max(poly_a[:, 1])) < float(np.min(poly_b[:, 1]))
        or float(np.max(poly_b[:, 1])) < float(np.min(poly_a[:, 1]))
    ):
        return 0.0
    tris_a = _triangulate_2d(poly_a, area_tol)
    tris_b = _triangulate_2d(poly_b, area_tol)
    if not tris_a or not tris_b:
        return 0.0
    total = 0.0
    for ta in tris_a:
        ax_min = min(float(ta[0][0]), float(ta[1][0]), float(ta[2][0]))
        ax_max = max(float(ta[0][0]), float(ta[1][0]), float(ta[2][0]))
        ay_min = min(float(ta[0][1]), float(ta[1][1]), float(ta[2][1]))
        ay_max = max(float(ta[0][1]), float(ta[1][1]), float(ta[2][1]))
        for tb in tris_b:
            bx_min = min(float(tb[0][0]), float(tb[1][0]), float(tb[2][0]))
            bx_max = max(float(tb[0][0]), float(tb[1][0]), float(tb[2][0]))
            by_min = min(float(tb[0][1]), float(tb[1][1]), float(tb[2][1]))
            by_max = max(float(tb[0][1]), float(tb[1][1]), float(tb[2][1]))
            if ax_max < bx_min or bx_max < ax_min or ay_max < by_min or by_max < ay_min:
                continue
            clipped = _clip_polygon_2d([ta[0], ta[1], ta[2]], tb)
            if len(clipped) >= 3:
                total += abs(_polygon_area_2d(clipped))
    return total


def _face_polygon_2d(
    face: FacePatch,
    surface: CuttingSurface,
    edge_by_id: dict[int, DirectedEdge],
    vertex_by_id: dict[int, Vertex],
    area_tol: float,
) -> np.ndarray | None:
    edge_ids = face.outer_loop.edge_ids
    if len(edge_ids) < 3:
        return None
    loop_edges: list[DirectedEdge] = []
    for edge_id in edge_ids:
        edge = edge_by_id.get(int(edge_id))
        if edge is None:
            return None
        loop_edges.append(edge)
    count = len(loop_edges)
    for index in range(count):
        if int(loop_edges[index].end_vertex_id) != int(
            loop_edges[(index + 1) % count].start_vertex_id
        ):
            return None

    origin = surface.region.frame.origin_xyz
    uv_axes = surface.region.frame.basis_xyz[:, :2]
    points_2d: list[np.ndarray] = []
    for edge in loop_edges:
        vertex = vertex_by_id.get(int(edge.start_vertex_id))
        if vertex is None:
            return None
        points_2d.append((vertex.xyz - origin) @ uv_axes)
    polygon = np.vstack(points_2d)
    area = _polygon_area_2d(polygon)
    if abs(area) <= area_tol:
        return None
    if area < 0.0:
        polygon = polygon[::-1].copy()
    return polygon


class InterfaceBuilder:
    def build(
        self,
        system: CandidateBlockSystem,
        working: WorkingModel,
        context: RunContext | None = None,
    ) -> OperationResult[tuple[SharedInterface, ...]]:
        if system.model_revision != working.model_revision:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="REVISION_MISMATCH",
                        severity=Severity.ERROR,
                        stage="topology.interfaces",
                        message="Candidate system revision differs from working model revision",
                    ),
                ),
            )

        if context is not None and context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="topology.interfaces",
                        message="Interface construction cancelled",
                    ),
                ),
            )

        allow_multiple = (
            context is not None
            and context.config.requested_capabilities.multiple_shells
        )
        shell_by_id = {int(shell.shell_id): shell for shell in system.shells}
        block_faces: dict[int, list[tuple[BlockId, int]]] = {}
        for block in system.blocks:
            if block.cavity_shell_ids and not allow_multiple:
                return OperationResult.stop(
                    OperationStatus.UNSUPPORTED,
                    diagnostics=(
                        Diagnostic(
                            code="UNSUPPORTED_MULTIPLE_SHELLS",
                            severity=Severity.WARNING,
                            stage="topology.interfaces",
                            message="P0 does not support blocks with cavity shells",
                        ),
                    ),
                )
            shell = shell_by_id.get(int(block.outer_shell_id))
            if shell is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="topology.interfaces",
                            message="Block references an unknown outer shell",
                        ),
                    ),
                )
            block_id = BlockId(int(block.block_id))
            for face_use in shell.face_uses:
                block_faces.setdefault(int(face_use.face_id), []).append(
                    (block_id, face_use.orientation)
                )
            for cavity_shell_id in block.cavity_shell_ids:
                cav_shell = shell_by_id.get(int(cavity_shell_id))
                if cav_shell is None:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="topology.interfaces",
                                message="Block references an unknown cavity shell",
                            ),
                        ),
                    )
                for face_use in cav_shell.face_uses:
                    block_faces.setdefault(int(face_use.face_id), []).append(
                        (block_id, face_use.orientation)
                    )

        faces = {int(face.face_id): face for face in system.arrangement.faces}
        working_surface_by_id = {
            int(surface.surface_id): surface
            for surface in working.surfaces
        }

        area_tol = (
            context.config.tolerances.degenerate_area_m2
            if context is not None
            else 1e-14
        )
        edge_by_id = {int(edge.edge_id): edge for edge in system.arrangement.network.edges}
        vertex_by_id = {
            int(vertex.vertex_id): vertex
            for vertex in system.arrangement.network.vertices.vertices
        }
        used_faces_by_surface: dict[int, list[int]] = {}
        for face_id_int in sorted(block_faces):
            face = faces.get(face_id_int)
            if face is None:
                continue
            for sid in face.support_surface_ids:
                used_faces_by_surface.setdefault(int(sid), []).append(face_id_int)

        for sid, face_ids in sorted(used_faces_by_surface.items()):
            if len(face_ids) < 2 or sid not in working_surface_by_id:
                continue
            support_surface = working_surface_by_id[sid]
            polygons: list[tuple[int, np.ndarray]] = []
            for fid in face_ids:
                poly = _face_polygon_2d(
                    faces[fid],
                    support_surface,
                    edge_by_id,
                    vertex_by_id,
                    area_tol,
                )
                if poly is not None:
                    polygons.append((fid, poly))
            for first_idx in range(len(polygons)):
                fa_id, poly_a = polygons[first_idx]
                for second_idx in range(first_idx + 1, len(polygons)):
                    fb_id, poly_b = polygons[second_idx]
                    if _overlap_area_2d(poly_a, poly_b, area_tol) > area_tol:
                        return OperationResult.stop(
                            OperationStatus.FAILED,
                            diagnostics=(
                                Diagnostic(
                                    code="INTERFACE_INCONSISTENCY",
                                    severity=Severity.ERROR,
                                    stage="topology.interfaces",
                                    message=(
                                        f"Partial sharing detected between faces "
                                        f"{fa_id} and {fb_id} on surface {sid}"
                                    ),
                                ),
                            ),
                        )

        interfaces: list[SharedInterface] = []
        for face_id_int, face_uses in sorted(block_faces.items()):
            face = faces.get(face_id_int)
            if face is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="topology.interfaces",
                            message=f"Shell references unknown FaceId {face_id_int}",
                        ),
                    ),
                )
            if not face.support_surface_ids:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="topology.interfaces",
                            message=f"Face {face_id_int} has no support surface IDs",
                        ),
                    ),
                )
            missing_surfaces = [
                int(sid)
                for sid in face.support_surface_ids
                if int(sid) not in working_surface_by_id
            ]
            if missing_surfaces:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="topology.interfaces",
                            message=(
                                f"Face {face_id_int} references unknown working "
                                f"surfaces: {missing_surfaces}"
                            ),
                        ),
                    ),
                )

            support_surfaces = tuple(
                working_surface_by_id[int(sid)] for sid in face.support_surface_ids
            )
            surface_roles = frozenset().union(
                *(surface.boundary_roles for surface in support_surfaces)
            )
            surface_source_ids = tuple(
                dict.fromkeys(
                    source_id
                    for surface in support_surfaces
                    for source_id in surface.source.source_ids
                )
            )
            if any(src not in set(surface_source_ids) for src in face.source.source_ids):
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="topology.interfaces",
                            message=(
                                f"Face {face_id_int} provenance does not match its "
                                "working support surface"
                            ),
                        ),
                    ),
                )
            resolved_source_ids = face.source.source_ids or surface_source_ids

            if len(face_uses) == 1:
                if (
                    BoundaryRole.ORIGINAL_EXTERIOR not in surface_roles
                    and BoundaryRole.EXCAVATION_FREE_FACE not in surface_roles
                ):
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="topology.interfaces",
                                message=(
                                    f"Single-sided face {face_id_int} lacks "
                                    "ORIGINAL_EXTERIOR or "
                                    "EXCAVATION_FREE_FACE boundary role"
                                ),
                            ),
                        ),
                    )
                if (
                    BoundaryRole.ORIGINAL_EXTERIOR in surface_roles
                    and BoundaryRole.EXCAVATION_FREE_FACE in surface_roles
                ):
                    return OperationResult.stop(
                        OperationStatus.UNCERTAIN,
                        diagnostics=(
                            Diagnostic(
                                code="UNCERTAIN_GEOMETRIC_PREDICATE",
                                severity=Severity.WARNING,
                                stage="topology.interfaces",
                                message=(
                                    f"Single-sided face {face_id_int} has "
                                    "conflicting exterior and excavation-free roles"
                                ),
                            ),
                        ),
                    )
                block_id, _ = face_uses[0]
                boundary_role = (
                    BoundaryRole.EXCAVATION_FREE_FACE
                    if BoundaryRole.EXCAVATION_FREE_FACE in surface_roles
                    else BoundaryRole.ORIGINAL_EXTERIOR
                )
                interfaces.append(
                    SharedInterface(
                        face_id=FaceId(face_id_int),
                        side_a=RegionSide(
                            block_id=block_id,
                            exterior_region_ref=None,
                        ),
                        side_b=RegionSide(
                            block_id=None,
                            exterior_region_ref="exterior",
                        ),
                        boundary_roles=frozenset((boundary_role,)),
                        source_ids=resolved_source_ids,
                    )
                )
                continue

            if len(face_uses) == 2:
                (block_a, orientation_a), (block_b, orientation_b) = face_uses
                if int(block_a) == int(block_b):
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="topology.interfaces",
                                message="Same block uses a face patch twice",
                            ),
                        ),
                    )
                if orientation_a == orientation_b:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="topology.interfaces",
                                message="Shared face has inconsistent orientations",
                            ),
                        ),
                    )
                if BoundaryRole.ORIGINAL_EXTERIOR in surface_roles:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="topology.interfaces",
                                message="Original exterior boundary face cannot be shared between two blocks",
                            ),
                        ),
                    )
                if BoundaryRole.EXCAVATION_FREE_FACE in surface_roles:
                    return OperationResult.stop(
                        OperationStatus.FAILED,
                        diagnostics=(
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="topology.interfaces",
                                message=(
                                    "Excavation-free boundary face cannot be "
                                    "shared between two blocks"
                                ),
                            ),
                        ),
                    )
                interfaces.append(
                    SharedInterface(
                        face_id=FaceId(face_id_int),
                        side_a=RegionSide(
                            block_id=block_a,
                            exterior_region_ref=None,
                        ),
                        side_b=RegionSide(
                            block_id=block_b,
                            exterior_region_ref=None,
                        ),
                        boundary_roles=frozenset((BoundaryRole.JOINT_INTERFACE,)),
                        source_ids=resolved_source_ids,
                    )
                )
                continue

            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="topology.interfaces",
                        message="Face patch cannot be used by more than two blocks",
                    ),
                ),
            )

        return OperationResult.ok(tuple(interfaces))
