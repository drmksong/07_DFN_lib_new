"""System-level partition checks."""

from collections.abc import Sequence
from itertools import combinations
import math

import numpy as np

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import CandidateBlockSystem, SharedInterface, Shell
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import BoundaryRole, CheckStatus, OperationStatus, Severity
from rockblocks.domain.geometry import PolygonRegion
from rockblocks.domain.source import SourceSolid
from rockblocks.domain.topology import FacePatch
from rockblocks.domain.verification import CheckResult
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry._triangulation import (
    _triangulate_polygon_3d,
    triangulate_polygon_2d,
    triangulate_polygon_with_holes_2d,
)
from rockblocks.geometry.backend.mlx_ops import (
    batch_aabb_overlap_pairs,
    batch_points_in_aabb_candidates,
    mlx_availability,
)
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.verification.geometry_checks import check_self_intersections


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


def _quantize_point(point: np.ndarray, grid: float) -> tuple[int, int, int] | tuple[float, float, float]:
    raw = tuple(0.0 if float(c) == 0.0 else float(c) for c in point)
    if grid > 0.0 and 1.0 / grid <= float(2**52) and all(
        abs(c) / grid <= float(2**52) for c in raw
    ):
        return (
            int(math.floor(raw[0] / grid + 0.5)),
            int(math.floor(raw[1] / grid + 0.5)),
            int(math.floor(raw[2] / grid + 0.5)),
        )
    return raw


def _plane_basis(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    unit_n = normal / float(np.linalg.norm(normal))
    axes = (
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    )
    best_axis = max(axes, key=lambda ax: float(np.linalg.norm(np.cross(ax, unit_n))))
    u = best_axis - float(np.dot(best_axis, unit_n)) * unit_n
    u /= float(np.linalg.norm(u))
    v = np.cross(unit_n, u)
    return u, v


def _clip_convex_2d(
    subject: list[np.ndarray],
    clip: list[np.ndarray],
) -> list[np.ndarray]:
    output = list(subject)
    count = len(clip)
    for idx in range(count):
        if not output:
            return []
        a = clip[idx]
        b = clip[(idx + 1) % count]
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


def _area_2d(pts: Sequence[np.ndarray]) -> float:
    if len(pts) < 3:
        return 0.0
    total = 0.0
    count = len(pts)
    for i in range(count):
        p = pts[i]
        q = pts[(i + 1) % count]
        total += float(p[0] * q[1] - q[0] * p[1])
    return 0.5 * total


def _deduplicate_planes(
    planes: Sequence[tuple[np.ndarray, np.ndarray]],
    pos_tol: float,
    angle_tol: float,
) -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    cos_thresh = math.cos(max(angle_tol, 1e-7))
    unique: list[tuple[np.ndarray, np.ndarray]] = []
    for raw_n, origin in planes:
        n_norm = float(np.linalg.norm(raw_n))
        if n_norm == 0.0:
            continue
        unit_n = raw_n / n_norm
        if any(
            float(np.dot(unit_n, ex_n)) >= cos_thresh
            and abs(float(np.dot(unit_n, origin - ex_o))) <= 10.0 * pos_tol
            for ex_n, ex_o in unique
        ):
            continue
        unique.append((unit_n, origin))
    return tuple(unique)


def _block_shell_vertices(
    system: CandidateBlockSystem,
    block,
) -> tuple[list[np.ndarray] | None, CheckResult | None]:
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
        return None, _result(
            "system.block_reference",
            CheckStatus.FAIL,
            "block shell reference",
            (
                Diagnostic(
                    code="INVALID_EDGE_INCIDENCE",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Block references an unknown outer shell",
                ),
            ),
        )
    points: list[np.ndarray] = []
    for face_use in shell.face_uses:
        face = faces.get(face_use.face_id)
        if face is None:
            return None, _result(
                "system.block_reference",
                CheckStatus.FAIL,
                "shell face reference",
                (
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Shell references an unknown face",
                    ),
                ),
            )
        for edge_id in face.outer_loop.edge_ids:
            edge = edges.get(edge_id)
            if edge is None:
                return None, _result(
                    "system.block_reference",
                    CheckStatus.FAIL,
                    "face edge reference",
                    (
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Face references an unknown edge",
                        ),
                    ),
                )
            start_pt = vertices.get(edge.start_vertex_id)
            end_pt = vertices.get(edge.end_vertex_id)
            if start_pt is None or end_pt is None:
                return None, _result(
                    "system.block_reference",
                    CheckStatus.FAIL,
                    "edge vertex reference",
                    (
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Edge references an unknown vertex",
                        ),
                    ),
                )
            points.append(start_pt)
            points.append(end_pt)
    if not points:
        return None, _result(
            "system.block_reference",
            CheckStatus.FAIL,
            "block vertex presence",
            (
                Diagnostic(
                    code="INVALID_EDGE_INCIDENCE",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Block shell contains no vertices",
                ),
            ),
        )
    return points, None


def _block_shell_bounds(
    system: CandidateBlockSystem,
    block,
) -> tuple[tuple[np.ndarray, np.ndarray] | None, CheckResult | None]:
    points, failure = _block_shell_vertices(system, block)
    if failure is not None or points is None:
        return None, failure
    array = np.vstack(points)
    return (np.min(array, axis=0), np.max(array, axis=0)), None


def _block_outward_planes(
    system: CandidateBlockSystem,
    block,
    pos_tol: float,
    angle_tol: float,
) -> tuple[tuple[tuple[np.ndarray, np.ndarray], ...] | None, bool]:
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
        return None, False

    raw_planes: list[tuple[np.ndarray, np.ndarray]] = []
    all_pts: list[np.ndarray] = []
    for face_use in shell.face_uses:
        face = faces.get(face_use.face_id)
        if face is None:
            return None, False
        ordered = face.outer_loop.edge_ids
        if face_use.orientation == -1:
            ordered = tuple(reversed(ordered))
        pts: list[np.ndarray] = []
        for eid in ordered:
            edge = edges.get(eid)
            if edge is None:
                return None, False
            vid = edge.start_vertex_id if face_use.orientation == 1 else edge.end_vertex_id
            pt = vertices.get(vid)
            if pt is None:
                return None, False
            pts.append(pt)
            all_pts.append(pt)
        if len(pts) < 3:
            return None, False
        anchor = pts[0]
        normal = np.zeros(3, dtype=np.float64)
        for i in range(len(pts)):
            normal += np.cross(pts[i] - anchor, pts[(i + 1) % len(pts)] - anchor)
        norm_len = float(np.linalg.norm(normal))
        if norm_len == 0.0:
            return None, False
        raw_planes.append((normal / norm_len, anchor))

    planes = _deduplicate_planes(raw_planes, pos_tol, angle_tol)
    if len(planes) < 4:
        return None, False
    is_convex = all(
        float(np.dot(n, pt - o)) <= 10.0 * pos_tol
        for n, o in planes
        for pt in all_pts
    )
    return planes, is_convex


def _cell_vertices(
    planes: tuple[tuple[np.ndarray, np.ndarray], ...],
    tolerance_m: float,
) -> tuple[np.ndarray, ...]:
    if len(planes) < 4:
        return ()
    candidate_vertices: list[np.ndarray] = []
    dedup_tol = max(tolerance_m, 1e-12)
    for first, second, third in combinations(planes, 3):
        matrix = np.vstack((first[0], second[0], third[0]))
        _, singular_values, _ = np.linalg.svd(matrix, full_matrices=False)
        if singular_values[0] == 0.0 or singular_values[2] <= 1e-10 * singular_values[0]:
            continue
        ref = np.mean(np.vstack((first[1], second[1], third[1])), axis=0)
        rhs = np.array(
            [
                float(np.dot(first[0], first[1] - ref)),
                float(np.dot(second[0], second[1] - ref)),
                float(np.dot(third[0], third[1] - ref)),
            ],
            dtype=float,
        )
        try:
            dx = np.linalg.solve(matrix, rhs)
        except np.linalg.LinAlgError:
            continue
        point = ref + dx
        if all(
            float(np.dot(normal, point - origin)) <= 10.0 * tolerance_m
            for normal, origin in planes
        ):
            if not any(
                float(np.linalg.norm(point - existing)) <= dedup_tol
                for existing in candidate_vertices
            ):
                candidate_vertices.append(point)
    return tuple(candidate_vertices)


def _cell_volume(
    vertices: tuple[np.ndarray, ...],
    planes: tuple[tuple[np.ndarray, np.ndarray], ...],
    tolerance_m: float,
    angle_tol: float = 1e-10,
) -> float:
    if len(vertices) < 4:
        return 0.0
    unique_planes = _deduplicate_planes(planes, tolerance_m, angle_tol)
    interior = np.mean(np.vstack(vertices), axis=0)
    volume = 0.0
    for normal, origin in unique_planes:
        on_plane = [
            point
            for point in vertices
            if abs(float(np.dot(normal, point - origin))) <= 10.0 * tolerance_m
        ]
        if len(on_plane) < 3:
            continue
        face_center = np.mean(np.vstack(on_plane), axis=0)
        axis_x, axis_y = _plane_basis(normal)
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


def _surface_polygon_centroid(surface: CuttingSurface) -> np.ndarray | None:
    if not isinstance(surface.region, PolygonRegion):
        return None
    pts = (
        surface.region.outer_loop_uv @ surface.region.frame.basis_xyz[:, :2].T
        + surface.region.frame.origin_xyz
    )
    if pts.shape[0] < 3:
        return None
    return np.mean(pts, axis=0)


def _extract_boundary_and_cut_planes(
    working: WorkingModel,
    context: RunContext,
) -> tuple[
    tuple[tuple[np.ndarray, np.ndarray], ...],
    tuple[tuple[np.ndarray, np.ndarray], ...],
    tuple[CuttingSurface, ...],
    CheckResult | None,
]:
    tolerance_m = context.config.tolerances.position_residual_m
    angle_tol = context.config.tolerances.angle_rad
    boundary_surfaces = tuple(
        surface
        for surface in working.surfaces
        if BoundaryRole.ORIGINAL_EXTERIOR in surface.boundary_roles
        and isinstance(surface.region, PolygonRegion)
    )
    boundary_centroids = [
        _surface_polygon_centroid(surface)
        for surface in boundary_surfaces
    ]
    if any(c is None for c in boundary_centroids):
        return (), (), (), _result(
            "system.reference_cells",
            CheckStatus.INDETERMINATE,
            "P0 convex exterior polygon centroid construction",
            (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Exterior boundary faces must be valid PolygonRegions",
                ),
            ),
        )
    has_excavation_free_faces = any(
        BoundaryRole.EXCAVATION_FREE_FACE in surface.boundary_roles
        for surface in working.surfaces
    )
    valid_boundary_centroids = [
        centroid
        for centroid in boundary_centroids
        if centroid is not None
    ]
    boundary_region_centroid = (
        np.mean(np.vstack(valid_boundary_centroids), axis=0)
        if valid_boundary_centroids
        else None
    )

    boundary_planes: list[tuple[np.ndarray, np.ndarray]] = []
    cut_planes: list[tuple[np.ndarray, np.ndarray]] = []
    joint_surfaces: list[CuttingSurface] = []
    b_idx = 0
    for surface in working.surfaces:
        if not hasattr(surface.region, "frame"):
            continue
        normal = surface.region.frame.basis_xyz[:, 2]
        origin = surface.region.frame.origin_xyz
        if BoundaryRole.ORIGINAL_EXTERIOR in surface.boundary_roles:
            support_centroid = boundary_centroids[b_idx]
            if has_excavation_free_faces and boundary_region_centroid is not None:
                normal = np.asarray(normal, dtype=np.float64)
                if (
                    float(
                        np.dot(
                            normal,
                            np.asarray(support_centroid, dtype=np.float64)
                            - boundary_region_centroid,
                        )
                    )
                    < 0.0
                ):
                    normal = -normal
                boundary_planes.append(
                    (
                        normal / float(np.linalg.norm(normal)),
                        support_centroid,
                    )
                )
                b_idx += 1
                continue
            relative_directions = tuple(
                float(np.dot(normal, other_centroid - support_centroid))
                for candidate_index, other_centroid in enumerate(boundary_centroids)
                if candidate_index != b_idx and other_centroid is not None
            )
            b_idx += 1
            meaningful = tuple(
                value
                for value in relative_directions
                if abs(value) > 10.0 * tolerance_m
            )
            if not meaningful:
                return (), (), (), _result(
                    "system.reference_cells",
                    CheckStatus.INDETERMINATE,
                    "P0 convex exterior half-space construction",
                    (
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="verification.system_checks",
                            message="Exterior boundary centroids collapse to a single plane",
                        ),
                    ),
                )
            if all(value > 0.0 for value in meaningful):
                normal = -normal
            elif not all(value < 0.0 for value in meaningful):
                return (), (), (), _result(
                    "system.reference_cells",
                    CheckStatus.INDETERMINATE,
                    "P0 convex exterior half-space construction",
                    (
                        Diagnostic(
                            code="UNSUPPORTED_GEOMETRY",
                            severity=Severity.WARNING,
                            stage="verification.system_checks",
                            message="Boundary centroids do not define one convex supporting half-space",
                        ),
                    ),
                )
            boundary_planes.append((normal / float(np.linalg.norm(normal)), support_centroid))
        elif not surface.boundary_roles:
            cut_planes.append((normal / float(np.linalg.norm(normal)), origin))
            joint_surfaces.append(surface)

    if len(boundary_planes) < 4:
        return (), (), (), _result(
            "system.reference_cells",
            CheckStatus.INDETERMINATE,
            "P0 convex exterior half-space construction",
            (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Working model does not provide enough exterior boundary planes",
                ),
            ),
        )

    return (
        _deduplicate_planes(boundary_planes, tolerance_m, angle_tol),
        _deduplicate_planes(cut_planes, tolerance_m, angle_tol),
        tuple(joint_surfaces),
        None,
    )


def _split_convex_cells(
    initial_cells: list[tuple[tuple[tuple[np.ndarray, np.ndarray], ...], tuple[np.ndarray, ...], float, int]],
    cut_planes: Sequence[tuple[np.ndarray, np.ndarray]],
    context: RunContext,
) -> tuple[
    list[tuple[tuple[tuple[np.ndarray, np.ndarray], ...], tuple[np.ndarray, ...], float, int]],
    CheckResult | None,
]:
    tolerance_m = context.config.tolerances.position_residual_m
    angle_tol = context.config.tolerances.angle_rad
    vol_tol = context.config.tolerances.degenerate_volume_m3
    max_cells = context.config.verification_profile.maximum_reference_cells

    cells = list(initial_cells)
    for normal, origin in cut_planes:
        if context.cancellation.is_cancelled:
            return [], _result(
                "system.reference_cells",
                CheckStatus.INDETERMINATE,
                "cancellation check",
                (
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Reference cell construction cancelled",
                    ),
                ),
            )
        next_cells: list[tuple[tuple[tuple[np.ndarray, np.ndarray], ...], tuple[np.ndarray, ...], float, int]] = []
        for constraints, verts, vol, tag in cells:
            dists = [float(np.dot(normal, pt - origin)) for pt in verts]
            min_d = min(dists)
            max_d = max(dists)
            if max_d <= 10.0 * tolerance_m:
                next_cells.append((constraints, verts, vol, tag))
                continue
            if min_d >= -10.0 * tolerance_m:
                next_cells.append((constraints, verts, vol, tag))
                continue

            for half_n in (normal, -normal):
                child_constraints = _deduplicate_planes(
                    (*constraints, (half_n, origin)),
                    tolerance_m,
                    angle_tol,
                )
                child_verts = _cell_vertices(child_constraints, tolerance_m)
                if len(child_verts) < 4:
                    continue
                child_vol = _cell_volume(child_verts, child_constraints, tolerance_m, angle_tol)
                if child_vol <= vol_tol:
                    continue
                next_cells.append((child_constraints, child_verts, child_vol, tag))

        cells = next_cells
        if len(cells) > max_cells:
            return [], _result(
                "system.reference_cells",
                CheckStatus.INDETERMINATE,
                "P0 convex plane-cell enumeration",
                (
                    Diagnostic(
                        code="RESOURCE_LIMIT",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Reference cell count exceeded maximum_reference_cells",
                    ),
                ),
            )

    return cells, None


def _cell_face_polygon_2d(
    verts: tuple[np.ndarray, ...],
    normal: np.ndarray,
    origin: np.ndarray,
    axis_x: np.ndarray,
    axis_y: np.ndarray,
    tolerance_m: float,
) -> list[np.ndarray] | None:
    on_plane = [
        pt for pt in verts
        if abs(float(np.dot(normal, pt - origin))) <= 10.0 * tolerance_m
    ]
    if len(on_plane) < 3:
        return None
    center = np.mean(np.vstack(on_plane), axis=0)
    ordered = sorted(
        on_plane,
        key=lambda pt: math.atan2(
            float(np.dot(pt - center, axis_y)),
            float(np.dot(pt - center, axis_x)),
        ),
    )
    pts2 = [
        np.array([float(np.dot(pt - origin, axis_x)), float(np.dot(pt - origin, axis_y))])
        for pt in ordered
    ]
    if _area_2d(pts2) < 0.0:
        pts2.reverse()
    return pts2


def _clip_half_plane_2d(
    poly: Sequence[np.ndarray],
    edge_a: np.ndarray,
    edge_b: np.ndarray,
    *,
    keep_left: bool,
) -> list[np.ndarray]:
    if len(poly) < 3:
        return []
    edge_vec = edge_b - edge_a
    sign = 1.0 if keep_left else -1.0

    def _side(pt: np.ndarray) -> float:
        rel = pt - edge_a
        return sign * float(edge_vec[0] * rel[1] - edge_vec[1] * rel[0])

    output: list[np.ndarray] = []
    prev = poly[-1]
    prev_val = _side(prev)
    for curr in poly:
        curr_val = _side(curr)
        if curr_val >= 0.0:
            if prev_val < 0.0:
                denom = prev_val - curr_val
                t = 0.0 if abs(denom) <= 1e-30 else prev_val / denom
                output.append(prev + t * (curr - prev))
            output.append(curr)
        elif prev_val >= 0.0:
            denom = prev_val - curr_val
            t = 0.0 if abs(denom) <= 1e-30 else prev_val / denom
            output.append(prev + t * (curr - prev))
        prev, prev_val = curr, curr_val
    return output


def _subtract_triangle_2d(
    poly: list[np.ndarray],
    tri: tuple[np.ndarray, np.ndarray, np.ndarray],
    area_tol: float,
) -> list[list[np.ndarray]]:
    a, b, c = tri
    if _area_2d([a, b, c]) < 0.0:
        b, c = c, b
    outside_pieces: list[list[np.ndarray]] = []
    current: list[np.ndarray] = poly
    for ea, eb in ((a, b), (b, c), (c, a)):
        outside = _clip_half_plane_2d(current, ea, eb, keep_left=False)
        if len(outside) >= 3 and abs(_area_2d(outside)) > area_tol:
            outside_pieces.append(outside)
        current = _clip_half_plane_2d(current, ea, eb, keep_left=True)
        if len(current) < 3 or abs(_area_2d(current)) <= area_tol:
            break
    return outside_pieces


def _build_reference_regions(
    working: WorkingModel,
    context: RunContext,
) -> tuple[
    list[tuple[tuple[tuple[np.ndarray, np.ndarray], ...], tuple[np.ndarray, ...], float, int]],
    tuple[tuple[np.ndarray, np.ndarray], ...],
    CheckResult | None,
]:
    tolerance_m = context.config.tolerances.position_residual_m
    angle_tol = context.config.tolerances.angle_rad
    area_tol = context.config.tolerances.degenerate_area_m2
    vol_tol = context.config.tolerances.degenerate_volume_m3

    boundary_planes, cut_planes, joint_surfaces, failure = _extract_boundary_and_cut_planes(
        working,
        context,
    )
    if failure is not None:
        return [], (), failure

    init_verts = _cell_vertices(boundary_planes, tolerance_m)
    init_vol = _cell_volume(init_verts, boundary_planes, tolerance_m, angle_tol)
    if len(init_verts) < 4 or init_vol <= vol_tol:
        return [], (), _result(
            "system.reference_cells",
            CheckStatus.INDETERMINATE,
            "P0 convex exterior rock volume construction",
            (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Exterior boundary does not enclose a non-degenerate convex volume",
                ),
            ),
        )

    cells, split_failure = _split_convex_cells(
        [(boundary_planes, init_verts, init_vol, 0)],
        cut_planes,
        context,
    )
    if split_failure is not None:
        return [], (), split_failure
    if not cells:
        return [], (), _result(
            "system.reference_cells",
            CheckStatus.INDETERMINATE,
            "P0 convex plane-cell enumeration",
            (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="No non-degenerate reference cells were constructed",
                ),
            ),
        )

    num_cells = len(cells)
    parent = list(range(num_cells))

    def _find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def _union(a: int, b: int) -> None:
        ra, rb = _find(a), _find(b)
        if ra != rb:
            parent[rb] = ra

    cos_thresh = math.cos(max(angle_tol, 1e-7))
    bounds = [
        (np.min(np.vstack(verts), axis=0), np.max(np.vstack(verts), axis=0))
        for _c, verts, _v, _t in cells
    ]
    margin = 10.0 * tolerance_m

    for i in range(num_cells):
        min_i, max_i = bounds[i]
        planes_i, verts_i, _vol_i, _tag_i = cells[i]
        for j in range(i + 1, num_cells):
            if _find(i) == _find(j):
                continue
            min_j, max_j = bounds[j]
            if np.any(max_i + margin < min_j) or np.any(max_j + margin < min_i):
                continue
            planes_j, verts_j, _vol_j, _tag_j = cells[j]

            shared_plane: tuple[np.ndarray, np.ndarray] | None = None
            for ni, oi in planes_i:
                for nj, oj in planes_j:
                    if (
                        float(np.dot(ni, nj)) <= -cos_thresh
                        and abs(float(np.dot(ni, oj - oi))) <= margin
                    ):
                        shared_plane = (ni, oi)
                        break
                if shared_plane is not None:
                    break
            if shared_plane is None:
                continue

            sep_n, sep_o = shared_plane
            axis_x, axis_y = _plane_basis(sep_n)
            face_i = _cell_face_polygon_2d(verts_i, sep_n, sep_o, axis_x, axis_y, tolerance_m)
            face_j = _cell_face_polygon_2d(verts_j, -sep_n, sep_o, axis_x, axis_y, tolerance_m)
            if face_i is None or face_j is None:
                continue
            common_poly = _clip_convex_2d(face_i, face_j)
            common_area = abs(_area_2d(common_poly))
            if common_area <= area_tol:
                continue

            uncovered_pieces: list[list[np.ndarray]] = [common_poly]
            for js in joint_surfaces:
                if not uncovered_pieces:
                    break
                if not isinstance(js.region, PolygonRegion):
                    continue
                jn = js.region.frame.basis_xyz[:, 2]
                jo = js.region.frame.origin_xyz
                if (
                    abs(float(np.dot(jn, sep_n))) < cos_thresh
                    or abs(float(np.dot(sep_n, jo - sep_o))) > margin
                ):
                    continue
                pts3 = (
                    js.region.outer_loop_uv @ js.region.frame.basis_xyz[:, :2].T
                    + jo
                )
                j_pts2 = [
                    np.array([float(np.dot(pt - sep_o, axis_x)), float(np.dot(pt - sep_o, axis_y))])
                    for pt in pts3
                ]
                j_holes2 = [
                    [
                        np.array([float(np.dot(pt - sep_o, axis_x)), float(np.dot(pt - sep_o, axis_y))])
                        for pt in (
                            np.asarray(hole_uv, dtype=float)
                            @ js.region.frame.basis_xyz[:, :2].T
                            + jo
                        )
                    ]
                    for hole_uv in js.region.hole_loops_uv
                ]
                j_tris = triangulate_polygon_with_holes_2d(
                    j_pts2,
                    j_holes2,
                    area_tol=area_tol,
                )
                if not j_tris:
                    continue
                for tri in j_tris:
                    next_pieces: list[list[np.ndarray]] = []
                    for piece in uncovered_pieces:
                        next_pieces.extend(
                            _subtract_triangle_2d(piece, (tri[0], tri[1], tri[2]), area_tol)
                        )
                    uncovered_pieces = next_pieces
                    if not uncovered_pieces:
                        break

            uncovered_area = sum(abs(_area_2d(piece)) for piece in uncovered_pieces)
            if uncovered_area > max(area_tol, 1e-12 * common_area):
                _union(i, j)

    roots = sorted({_find(i) for i in range(num_cells)})
    root_to_region = {root: idx for idx, root in enumerate(roots)}
    tagged_cells = [
        (constraints, verts, vol, root_to_region[_find(idx)])
        for idx, (constraints, verts, vol, _tag) in enumerate(cells)
    ]
    return tagged_cells, boundary_planes, None


def check_duplicate_blocks(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    del backend
    if context.cancellation.is_cancelled:
        return _result(
            "system.duplicate_blocks",
            CheckStatus.INDETERMINATE,
            "cancellation check",
            (
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Duplicate block check cancelled",
                ),
            ),
        )

    pos_tol = context.config.tolerances.position_residual_m
    area_tol = context.config.tolerances.degenerate_area_m2
    quant_grid = max(pos_tol, 1e-12)

    shells = {shell.shell_id: shell for shell in system.shells}
    faces = {face.face_id: face for face in system.arrangement.faces}
    edges = {edge.edge_id: edge for edge in system.arrangement.network.edges}
    vertices = {
        vertex.vertex_id: vertex.xyz
        for vertex in system.arrangement.network.vertices.vertices
    }

    face_signatures: dict[tuple, int] = {}
    geom_signatures: dict[tuple, int] = {}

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

        cavity_sig = tuple(sorted(int(cid) for cid in block.cavity_shell_ids))
        face_sig = (
            tuple(sorted(int(face_use.face_id) for face_use in shell.face_uses)),
            cavity_sig,
        )
        if face_sig in face_signatures:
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
        face_signatures[face_sig] = int(block.block_id)

        shell_tri_keys: list[tuple] = []
        shell_vert_keys: set[tuple] = set()
        for face_use in shell.face_uses:
            face = faces.get(face_use.face_id)
            if face is None:
                return _result(
                    "system.duplicate_blocks",
                    CheckStatus.FAIL,
                    "shell face reference",
                    (
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Shell references an unknown face",
                        ),
                    ),
                )
            ordered_edges = face.outer_loop.edge_ids
            if face_use.orientation == -1:
                ordered_edges = tuple(reversed(ordered_edges))
            poly_pts: list[np.ndarray] = []
            for eid in ordered_edges:
                edge = edges.get(eid)
                if edge is None:
                    return _result(
                        "system.duplicate_blocks",
                        CheckStatus.FAIL,
                        "face edge reference",
                        (
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Face references an unknown edge",
                            ),
                        ),
                    )
                vid = edge.start_vertex_id if face_use.orientation == 1 else edge.end_vertex_id
                pt = vertices.get(vid)
                if pt is None:
                    return _result(
                        "system.duplicate_blocks",
                        CheckStatus.FAIL,
                        "edge vertex reference",
                        (
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Edge references an unknown vertex",
                            ),
                        ),
                    )
                poly_pts.append(pt)
                shell_vert_keys.add(_quantize_point(pt, quant_grid))
            tris = _triangulate_polygon_3d(poly_pts, area_tol=area_tol)
            if tris:
                for a, b, c in tris:
                    shell_tri_keys.append(
                        tuple(
                            sorted(
                                (
                                    _quantize_point(a, quant_grid),
                                    _quantize_point(b, quant_grid),
                                    _quantize_point(c, quant_grid),
                                )
                            )
                        )
                    )
            else:
                shell_tri_keys.append(
                    tuple(sorted(_quantize_point(p, quant_grid) for p in poly_pts))
                )

        geom_sig = (
            tuple(sorted(shell_vert_keys)),
            tuple(sorted(shell_tri_keys)),
            cavity_sig,
        )
        if geom_sig in geom_signatures:
            return _result(
                "system.duplicate_blocks",
                CheckStatus.FAIL,
                "normalized geometric boundary duplicate candidate",
                (
                    Diagnostic(
                        code="OVERLAPPING_BLOCKS",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Two block candidates share identical boundary geometry",
                    ),
                ),
            )
        geom_signatures[geom_sig] = int(block.block_id)

    return _result(
        "system.duplicate_blocks",
        CheckStatus.PASS,
        "candidate face-set and geometric boundary uniqueness",
    )


def _block_interior_probes(
    block,
    system: CandidateBlockSystem,
    area_tol: float,
    pos_tol: float,
    backend: GeometryBackend,
) -> list[np.ndarray]:
    shells_by_id = {shell.shell_id: shell for shell in system.shells}
    faces_by_id = {face.face_id: face for face in system.arrangement.faces}
    edges_by_id = {edge.edge_id: edge for edge in system.arrangement.network.edges}
    verts_by_id = {
        v.vertex_id: np.asarray(v.xyz, dtype=float)
        for v in system.arrangement.network.vertices.vertices
    }
    probes: list[np.ndarray] = []
    for shell_id in (block.outer_shell_id, *block.cavity_shell_ids):
        shell = shells_by_id.get(shell_id)
        if shell is None:
            continue
        for face_use in shell.face_uses:
            face = faces_by_id.get(face_use.face_id)
            if face is None:
                continue
            ordered = (
                face.outer_loop.edge_ids
                if face_use.orientation == 1
                else tuple(reversed(face.outer_loop.edge_ids))
            )
            coords = [
                verts_by_id[
                    edges_by_id[eid].start_vertex_id
                    if face_use.orientation == 1
                    else edges_by_id[eid].end_vertex_id
                ]
                for eid in ordered
                if eid in edges_by_id
            ]
            hole_coords_list = []
            for inner_loop in face.inner_loops:
                i_ordered = (
                    inner_loop.edge_ids
                    if face_use.orientation == 1
                    else tuple(reversed(inner_loop.edge_ids))
                )
                hole_coords_list.append(
                    [
                        verts_by_id[
                            edges_by_id[eid].start_vertex_id
                            if face_use.orientation == 1
                            else edges_by_id[eid].end_vertex_id
                        ]
                        for eid in i_ordered
                        if eid in edges_by_id
                    ]
                )
            tris = _triangulate_polygon_3d(
                coords,
                area_tol=area_tol,
                hole_coords_list=hole_coords_list,
            )
            if not tris:
                continue
            for a, b, c in tris:
                cross = np.cross(b - a, c - a)
                norm = float(np.linalg.norm(cross))
                if 0.5 * norm <= area_tol:
                    continue
                n = cross / norm
                perim = float(
                    np.linalg.norm(b - a) + np.linalg.norm(c - b) + np.linalg.norm(a - c)
                )
                inradius = norm / perim if perim > 0.0 else 0.0
                centroid = (a + b + c) / 3.0
                for step in (min(0.25 * inradius, 1e-2), 1e-4, 1e-6):
                    if step <= 10.0 * pos_tol:
                        continue
                    candidate = centroid - step * n
                    loc = backend.point_in_block(candidate, block, system)
                    if loc.is_success and loc.value == 1:
                        probes.append(candidate)
                        break
                if len(probes) >= 24:
                    return probes
    return probes


def check_interior_overlaps(
    system: CandidateBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return _result(
            "system.interior_overlaps",
            CheckStatus.INDETERMINATE,
            "cancellation check",
            (
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Interior overlap check cancelled",
                ),
            ),
        )

    pos_tol = context.config.tolerances.position_residual_m
    angle_tol = context.config.tolerances.angle_rad
    vol_tol = context.config.tolerances.degenerate_volume_m3

    bounds: list[tuple[np.ndarray, np.ndarray]] = []
    block_polyhedra: list[tuple[tuple[tuple[np.ndarray, np.ndarray], ...] | None, bool]] = []
    for block in system.blocks:
        bound, bound_failure = _block_shell_bounds(system, block)
        if bound_failure is not None or bound is None:
            return bound_failure or _result(
                "system.interior_overlaps",
                CheckStatus.FAIL,
                "block AABB construction",
                (
                    Diagnostic(
                        code="INVALID_EDGE_INCIDENCE",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Block bounds could not be constructed",
                    ),
                ),
            )
        bounds.append(bound)
        block_polyhedra.append(_block_outward_planes(system, block, pos_tol, angle_tol))

    if mlx_availability():
        block_mins = np.vstack([bound_minimum for bound_minimum, _bound_maximum in bounds])
        block_maxs = np.vstack([bound_maximum for _bound_minimum, bound_maximum in bounds])
        block_pairs = batch_aabb_overlap_pairs(
            block_mins,
            block_maxs,
            margin=max(1e-4, pos_tol),
        )
    else:
        block_pairs = [
            (first_index, second_index)
            for first_index in range(len(bounds))
            for second_index in range(first_index + 1, len(bounds))
        ]

    cached_self_inter: CheckResult | None = None
    for first_index, second_index in block_pairs:
        first_minimum, first_maximum = bounds[first_index]
        second_minimum, second_maximum = bounds[second_index]
        first_planes, first_convex = block_polyhedra[first_index]
        if context.cancellation.is_cancelled:
            return _result(
                "system.interior_overlaps",
                CheckStatus.INDETERMINATE,
                "cancellation check",
                (
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Interior overlap check cancelled",
                    ),
                ),
            )
        overlap_minimum = np.maximum(first_minimum, second_minimum)
        overlap_maximum = np.minimum(first_maximum, second_maximum)
        if np.any(overlap_maximum - overlap_minimum <= pos_tol):
            continue
        second_planes, second_convex = block_polyhedra[second_index]

        if (
            first_convex
            and second_convex
            and first_planes is not None
            and second_planes is not None
            and not system.blocks[first_index].cavity_shell_ids
            and not system.blocks[second_index].cavity_shell_ids
        ):
            cos_thresh = math.cos(max(angle_tol, 1e-7))
            if any(
                float(np.dot(na, nb)) <= -cos_thresh
                and float(np.dot(na, oa - ob)) <= 10.0 * pos_tol
                for na, oa in first_planes
                for nb, ob in second_planes
            ):
                continue
            combined_planes = _deduplicate_planes(
                (*first_planes, *second_planes),
                pos_tol,
                angle_tol,
            )
            inter_verts = _cell_vertices(combined_planes, pos_tol)
            if len(inter_verts) < 4:
                continue
            inter_vol = _cell_volume(inter_verts, combined_planes, pos_tol, angle_tol)
            if inter_vol <= vol_tol:
                continue
            witness = np.mean(np.vstack(inter_verts), axis=0)
            first_loc = backend.point_in_block(witness, system.blocks[first_index], system)
            second_loc = backend.point_in_block(witness, system.blocks[second_index], system)
            if not first_loc.is_success or not second_loc.is_success:
                return _result(
                    "system.interior_overlaps",
                    CheckStatus.INDETERMINATE,
                    "convex polyhedron overlap point-in-block witness",
                    (*first_loc.diagnostics, *second_loc.diagnostics),
                )
            if first_loc.value == 1 and second_loc.value == 1:
                return _result(
                    "system.interior_overlaps",
                    CheckStatus.FAIL,
                    "convex half-space intersection witness",
                    (
                        Diagnostic(
                            code="OVERLAPPING_BLOCKS",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Two blocks share a positive-volume interior overlap",
                        ),
                    ),
                )
            return _result(
                "system.interior_overlaps",
                CheckStatus.INDETERMINATE,
                "convex half-space overlap ambiguity",
                (
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Overlap polyhedron witness lies on block boundary",
                    ),
                ),
            )

        center = (overlap_minimum + overlap_maximum) * 0.5
        first_location = backend.point_in_block(center, system.blocks[first_index], system)
        second_location = backend.point_in_block(center, system.blocks[second_index], system)
        if not first_location.is_success or not second_location.is_success:
            return _result(
                "system.interior_overlaps",
                CheckStatus.INDETERMINATE,
                "non-convex overlap point-in-block validation",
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

        allow_p2_nonconvex = (
            context.config.requested_capabilities.concave_polygons
            or context.config.requested_capabilities.faces_with_holes
            or context.config.requested_capabilities.multiple_shells
        )
        if not allow_p2_nonconvex:
            return _result(
                "system.interior_overlaps",
                CheckStatus.INDETERMINATE,
                "non-convex AABB overlap ambiguity",
                (
                    Diagnostic(
                        code="UNSUPPORTED_GEOMETRY",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Cannot prove non-overlap for non-convex blocks with overlapping bounds",
                    ),
                ),
            )

        if cached_self_inter is None:
            cached_self_inter = check_self_intersections(
                system,
                context,
                backend=backend,
            )
        if cached_self_inter.status != CheckStatus.PASS:
            return _result(
                "system.interior_overlaps",
                cached_self_inter.status,
                f"prerequisite ({cached_self_inter.check_id})",
                cached_self_inter.diagnostics,
            )

        area_tol = context.config.tolerances.degenerate_area_m2
        first_probes = _block_interior_probes(
            system.blocks[first_index], system, area_tol, pos_tol, backend
        )
        second_probes = _block_interior_probes(
            system.blocks[second_index], system, area_tol, pos_tol, backend
        )
        if not first_probes or not second_probes:
            return _result(
                "system.interior_overlaps",
                CheckStatus.INDETERMINATE,
                "non-convex interior probe generation",
                (
                    Diagnostic(
                        code="UNCERTAIN_GEOMETRIC_PREDICATE",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Could not generate strict interior probes for non-convex blocks",
                    ),
                ),
            )
        for probe in first_probes:
            loc_b = backend.point_in_block(probe, system.blocks[second_index], system)
            if loc_b.is_success and loc_b.value == 1:
                return _result(
                    "system.interior_overlaps",
                    CheckStatus.FAIL,
                    "non-convex interior probe overlap witness",
                    (
                        Diagnostic(
                            code="OVERLAPPING_BLOCKS",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="First block interior probe lies strictly inside second block",
                        ),
                    ),
                )
        for probe in second_probes:
            loc_a = backend.point_in_block(probe, system.blocks[first_index], system)
            if loc_a.is_success and loc_a.value == 1:
                return _result(
                    "system.interior_overlaps",
                    CheckStatus.FAIL,
                    "non-convex interior probe overlap witness",
                    (
                        Diagnostic(
                            code="OVERLAPPING_BLOCKS",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Second block interior probe lies strictly inside first block",
                        ),
                    ),
                )

    return _result(
        "system.interior_overlaps",
        CheckStatus.PASS,
        "deterministic convex half-space intersection and interior witness overlap check",
    )


def _point_strictly_inside_solid(
    point: np.ndarray,
    solid: SourceSolid,
    tolerance_m: float,
) -> bool:
    face_points: list[np.ndarray] = []
    plane_terms: list[
        tuple[np.ndarray, np.ndarray, np.ndarray]
    ] = []
    for face in solid.boundary_faces:
        if not isinstance(face.region, PolygonRegion):
            return True
        origin = np.asarray(face.region.frame.origin_xyz, dtype=np.float64)
        basis = np.asarray(face.region.frame.basis_xyz, dtype=np.float64)
        outer = np.asarray(face.region.outer_loop_uv, dtype=np.float64)
        points = outer @ basis[:, :2].T + origin
        if len(points) < 3:
            return True
        face_points.extend(points)
        normal = np.sum(
            np.cross(points, np.roll(points, -1, axis=0)),
            axis=0,
        )
        normal_norm = float(np.linalg.norm(normal))
        if normal_norm <= tolerance_m:
            return True
        plane_terms.append(
            (
                points[0],
                normal / normal_norm,
                np.mean(points, axis=0),
            )
        )

    if not face_points:
        return True
    solid_centroid = np.mean(
        np.vstack(face_points),
        axis=0,
    )

    distances: list[float] = []
    for plane_origin, normal, face_centroid in plane_terms:
        if (
            float(
                np.dot(
                    normal,
                    face_centroid - solid_centroid,
                )
            )
            < 0.0
        ):
            normal = -normal
        else:
            normal = normal
        distances.append(
            float(np.dot(normal, point - plane_origin))
        )

    return all(distance < -tolerance_m for distance in distances)


def check_coverage(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
    pre_excavation_system: CandidateBlockSystem | None = None,
    excavation_solid: SourceSolid | None = None,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return _result(
            "system.coverage",
            CheckStatus.INDETERMINATE,
            "cancellation check",
            (
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Coverage check cancelled",
                ),
            ),
        )
    if system.model_revision != working.model_revision:
        return _result(
            "system.coverage",
            CheckStatus.FAIL,
            "revision consistency",
            (
                Diagnostic(
                    code="REVISION_MISMATCH",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Candidate and working revisions differ",
                ),
            ),
        )

    if pre_excavation_system is not None and excavation_solid is not None:
        pos_tol = context.config.tolerances.position_residual_m
        boundary_planes, _cut_planes, _joint_surfaces, boundary_failure = (
            _extract_boundary_and_cut_planes(working, context)
        )
        if boundary_failure is not None:
            return _result(
                "system.coverage",
                boundary_failure.status,
                boundary_failure.method,
                boundary_failure.diagnostics,
            )

        for block in system.blocks:
            vertices, vertex_failure = _block_shell_vertices(system, block)
            if vertex_failure is not None or vertices is None:
                return _result(
                    "system.coverage",
                    vertex_failure.status if vertex_failure is not None else CheckStatus.FAIL,
                    vertex_failure.method if vertex_failure is not None else "candidate block vertex lookup",
                    vertex_failure.diagnostics if vertex_failure is not None else (),
                )
            for vertex in vertices:
                if any(
                    float(np.dot(normal, vertex - origin)) > 10.0 * pos_tol
                    for normal, origin in boundary_planes
                ):
                    return _result(
                        "system.coverage",
                        CheckStatus.FAIL,
                        "excavated candidate exterior boundary",
                        (
                            Diagnostic(
                                code="OVERLAPPING_BLOCKS",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Candidate block vertex protrudes outside the original source solid",
                            ),
                        ),
                    )
                if _point_strictly_inside_solid(
                    vertex,
                    excavation_solid,
                    pos_tol,
                ):
                    return _result(
                        "system.coverage",
                        CheckStatus.FAIL,
                        "excavated candidate exclusion",
                        (
                            Diagnostic(
                                code="UNCOVERED_REGION",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Candidate block contains a vertex strictly inside excavation_solid",
                            ),
                        ),
                    )

        return _result(
            "system.coverage",
            CheckStatus.PASS,
            "excavation-aware candidate boundary and exclusion validation",
        )

    pos_tol = context.config.tolerances.position_residual_m
    angle_tol = context.config.tolerances.angle_rad

    regions, boundary_planes, failure = _build_reference_regions(working, context)
    if failure is not None:
        return _result(
            "system.coverage",
            failure.status,
            failure.method,
            failure.diagnostics,
        )

    if not system.blocks:
        return _result(
            "system.coverage",
            CheckStatus.FAIL,
            "candidate block presence",
            (
                Diagnostic(
                    code="UNCOVERED_REGION",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="No candidate blocks exist to cover reference regions",
                ),
            ),
        )

    # Check candidate blocks do not protrude outside original rock solid exterior half-spaces
    candidate_cut_planes: list[tuple[np.ndarray, np.ndarray]] = []
    for block in system.blocks:
        verts, v_fail = _block_shell_vertices(system, block)
        if v_fail is not None or verts is None:
            return _result(
                "system.coverage",
                CheckStatus.FAIL,
                v_fail.method if v_fail else "block vertex lookup",
                v_fail.diagnostics if v_fail else (),
            )
        for v_pt in verts:
            for b_norm, b_orig in boundary_planes:
                if float(np.dot(b_norm, v_pt - b_orig)) > 10.0 * pos_tol:
                    return _result(
                        "system.coverage",
                        CheckStatus.FAIL,
                        "exterior protrusion validation",
                        (
                            Diagnostic(
                                code="OVERLAPPING_BLOCKS",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Candidate block protrudes outside the original source solid",
                            ),
                        ),
                    )
        b_planes, _ = _block_outward_planes(system, block, pos_tol, angle_tol)
        if b_planes:
            candidate_cut_planes.extend(b_planes)

    unique_cand_planes = _deduplicate_planes(candidate_cut_planes, pos_tol, angle_tol)
    refined_cells, refine_fail = _split_convex_cells(regions, unique_cand_planes, context)
    if refine_fail is not None:
        return _result(
            "system.coverage",
            refine_fail.status,
            refine_fail.method,
            refine_fail.diagnostics,
        )
    if not refined_cells:
        return _result(
            "system.coverage",
            CheckStatus.INDETERMINATE,
            "refined reference cell enumeration",
            (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Refined reference cells collapsed to empty set",
                ),
            ),
        )

    region_owners: dict[int, set[int]] = {}
    block_regions: dict[int, set[int]] = {}
    block_mins: np.ndarray | None = None
    block_maxs: np.ndarray | None = None
    block_bounds: list[tuple[np.ndarray, np.ndarray] | None] = []
    for block in system.blocks:
        bound, bound_failure = _block_shell_bounds(system, block)
        block_bounds.append(bound if bound_failure is None else None)

    use_mlx_coverage_broad_phase = mlx_availability()
    if use_mlx_coverage_broad_phase:
        if any(bound is None for bound in block_bounds):
            use_mlx_coverage_broad_phase = False
        else:
            block_bounds_available = [
                bound
                for bound in block_bounds
                if bound is not None
            ]
        if use_mlx_coverage_broad_phase:
            block_mins = np.vstack([
                bound_minimum
                for bound_minimum, _bound_maximum in block_bounds_available
            ])
            block_maxs = np.vstack([
                bound_maximum
                for _bound_minimum, bound_maximum in block_bounds_available
            ])

    centroids = [
        np.mean(np.vstack(verts), axis=0)
        for _constraints, verts, _vol, _region_id in refined_cells
    ]
    all_candidates: list[list[int]] | None = None
    if use_mlx_coverage_broad_phase:
        assert block_mins is not None
        assert block_maxs is not None
        all_candidates = batch_points_in_aabb_candidates(
            np.asarray(centroids, dtype=np.float64),
            block_mins,
            block_maxs,
            margin=max(1e-4, pos_tol),
        )

    cell_index = 0
    for _constraints, verts, _vol, region_id in refined_cells:
        if context.cancellation.is_cancelled:
            return _result(
                "system.coverage",
                CheckStatus.INDETERMINATE,
                "cancellation check",
                (
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Coverage check cancelled",
                    ),
                ),
            )
        centroid = centroids[cell_index]
        owners: list[int] = []
        if all_candidates is not None:
            candidate_indices = all_candidates[cell_index]
        else:
            candidate_indices = list(range(len(system.blocks)))
        for block_index in candidate_indices:
            block = system.blocks[block_index]
            block_bound = block_bounds[block_index]
            if block_bound is not None:
                bound_minimum, bound_maximum = block_bound
                if (
                    np.any(centroid < bound_minimum - pos_tol)
                    or np.any(centroid > bound_maximum + pos_tol)
                ):
                    continue
            location = backend.point_in_block(centroid, block, system)
            if location.status == OperationStatus.FAILED:
                return _result(
                    "system.coverage",
                    CheckStatus.FAIL,
                    "refined cell ownership check",
                    location.diagnostics,
                )
            if not location.is_success or location.value is None:
                return _result(
                    "system.coverage",
                    CheckStatus.INDETERMINATE,
                    "refined cell ownership check",
                    location.diagnostics,
                )
            if location.value == 0:
                return _result(
                    "system.coverage",
                    CheckStatus.INDETERMINATE,
                    "refined cell ownership check",
                    (
                        Diagnostic(
                            code="UNCERTAIN_GEOMETRIC_PREDICATE",
                            severity=Severity.WARNING,
                            stage="verification.system_checks",
                            message="Refined reference cell centroid lies on a candidate boundary",
                        ),
                    ),
                )
            if location.value == 1:
                owners.append(int(block.block_id))

        if not owners:
            return _result(
                "system.coverage",
                CheckStatus.FAIL,
                "subdivided convex reference-cell coverage",
                (
                    Diagnostic(
                        code="UNCOVERED_REGION",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="At least one reference sub-cell is not covered by a candidate block",
                    ),
                ),
            )
        if len(owners) > 1:
            return _result(
                "system.coverage",
                CheckStatus.FAIL,
                "subdivided convex reference-cell exclusivity",
                (
                    Diagnostic(
                        code="OVERLAPPING_BLOCKS",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="At least one reference sub-cell belongs to multiple candidate blocks",
                    ),
                ),
            )
        owner_id = owners[0]
        region_owners.setdefault(region_id, set()).add(owner_id)
        block_regions.setdefault(owner_id, set()).add(region_id)
        cell_index += 1

    for region_id, owner_ids in region_owners.items():
        if len(owner_ids) != 1:
            return _result(
                "system.coverage",
                CheckStatus.FAIL,
                "1:1 reference-region to candidate-block bijection",
                (
                    Diagnostic(
                        code="UNCOVERED_REGION",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message=f"Reference region {region_id} maps to multiple candidate blocks",
                    ),
                ),
            )

    for block_id, mapped_regions in block_regions.items():
        if len(mapped_regions) != 1:
            return _result(
                "system.coverage",
                CheckStatus.FAIL,
                "1:1 reference-region to candidate-block bijection",
                (
                    Diagnostic(
                        code="UNCOVERED_REGION",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message=(
                            f"Candidate block {block_id} incorrectly spans multiple "
                            "joint-separated reference regions"
                        ),
                    ),
                ),
            )

    expected_block_ids = {int(block.block_id) for block in system.blocks}
    if set(block_regions) != expected_block_ids:
        return _result(
            "system.coverage",
            CheckStatus.FAIL,
            "1:1 reference-region to candidate-block bijection",
            (
                Diagnostic(
                    code="OVERLAPPING_BLOCKS",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Some candidate blocks do not own any distinct reference region",
                ),
            ),
        )

    return _result(
        "system.coverage",
        CheckStatus.PASS,
        "subdivided finite-joint reference regions establish 1:1 coverage with candidate blocks",
    )


def check_volume_balance(
    system: CandidateBlockSystem,
    working: WorkingModel,
    context: RunContext,
    *,
    backend: GeometryBackend,
    pre_excavation_system: CandidateBlockSystem | None = None,
    excavation_solid: SourceSolid | None = None,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return _result(
            "system.volume_balance",
            CheckStatus.INDETERMINATE,
            "cancellation check",
            (
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Volume balance check cancelled",
                ),
            ),
        )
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

    if pre_excavation_system is not None:
        shells_before = {
            shell.shell_id: shell
            for shell in pre_excavation_system.shells
        }
        before_volume = 0.0
        for block in pre_excavation_system.blocks:
            outer_shell = shells_before.get(block.outer_shell_id)
            if outer_shell is None:
                return _result(
                    "system.volume_balance",
                    CheckStatus.FAIL,
                    "pre-excavation shell lookup",
                    (
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Pre-excavation block references an unknown outer shell",
                        ),
                    ),
                )
            measure = backend.measure_shell(
                outer_shell,
                pre_excavation_system.arrangement,
            )
            if not measure.is_success or measure.value is None:
                return _result(
                    "system.volume_balance",
                    measure.status,
                    "pre-excavation outer shell volume",
                    measure.diagnostics,
                )
            before_volume += float(measure.value.value)
            for cavity_id in block.cavity_shell_ids:
                cavity_shell = shells_before.get(cavity_id)
                if cavity_shell is None:
                    return _result(
                        "system.volume_balance",
                        CheckStatus.FAIL,
                        "pre-excavation cavity lookup",
                        (
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Pre-excavation block references an unknown cavity shell",
                            ),
                        ),
                    )
                cavity_measure = backend.measure_shell(
                    cavity_shell,
                    pre_excavation_system.arrangement,
                )
                if not cavity_measure.is_success or cavity_measure.value is None:
                    return _result(
                        "system.volume_balance",
                        cavity_measure.status,
                        "pre-excavation cavity shell volume",
                        cavity_measure.diagnostics,
                    )
                before_volume += float(cavity_measure.value.value)

        shells_after = {
            shell.shell_id: shell
            for shell in system.shells
        }
        after_volume = 0.0
        for block in system.blocks:
            outer_shell = shells_after.get(block.outer_shell_id)
            if outer_shell is None:
                return _result(
                    "system.volume_balance",
                    CheckStatus.FAIL,
                    "post-excavation shell lookup",
                    (
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Post-excavation block references an unknown outer shell",
                        ),
                    ),
                )
            measure = backend.measure_shell(
                outer_shell,
                system.arrangement,
            )
            if not measure.is_success or measure.value is None:
                return _result(
                    "system.volume_balance",
                    measure.status,
                    "post-excavation outer shell volume",
                    measure.diagnostics,
                )
            after_volume += float(measure.value.value)
            for cavity_id in block.cavity_shell_ids:
                cavity_shell = shells_after.get(cavity_id)
                if cavity_shell is None:
                    return _result(
                        "system.volume_balance",
                        CheckStatus.FAIL,
                        "post-excavation cavity lookup",
                        (
                            Diagnostic(
                                code="INVALID_EDGE_INCIDENCE",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Post-excavation block references an unknown cavity shell",
                            ),
                        ),
                    )
                cavity_measure = backend.measure_shell(
                    cavity_shell,
                    system.arrangement,
                )
                if not cavity_measure.is_success or cavity_measure.value is None:
                    return _result(
                        "system.volume_balance",
                        cavity_measure.status,
                        "post-excavation cavity shell volume",
                        cavity_measure.diagnostics,
                    )
                after_volume += float(cavity_measure.value.value)

        vol_tol = context.config.tolerances.volume_comparison_abs_m3
        if (
            not np.isfinite(before_volume)
            or not np.isfinite(after_volume)
            or after_volume < -vol_tol
            or after_volume > before_volume + vol_tol
        ):
            return _result(
                "system.volume_balance",
                CheckStatus.FAIL,
                "excavation-aware block volume comparison",
                (
                    Diagnostic(
                        code="VOLUME_MISMATCH",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Post-excavation block volume is invalid or exceeds the pre-excavation volume",
                    ),
                ),
            )
        return _result(
            "system.volume_balance",
            CheckStatus.PASS,
            "excavation-aware pre/post block volume balance",
        )

    pos_tol = context.config.tolerances.position_residual_m
    angle_tol = context.config.tolerances.angle_rad
    vol_tol = context.config.tolerances.degenerate_volume_m3

    boundary_planes, _cuts, _joints, reference_failure = _extract_boundary_and_cut_planes(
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

    source_verts = _cell_vertices(boundary_planes, pos_tol)
    source_volume = _cell_volume(source_verts, boundary_planes, pos_tol, angle_tol)
    if len(source_verts) < 4 or source_volume <= vol_tol:
        return _result(
            "system.volume_balance",
            CheckStatus.INDETERMINATE,
            "source exterior rock solid volume calculation",
            (
                Diagnostic(
                    code="UNSUPPORTED_GEOMETRY",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Exterior boundary faces do not enclose a non-degenerate volume",
                ),
            ),
        )

    allow_multiple = context.config.requested_capabilities.multiple_shells
    shells = {shell.shell_id: shell for shell in system.shells}
    block_volume = 0.0
    for block in system.blocks:
        if block.cavity_shell_ids and not allow_multiple:
            return _result(
                "system.volume_balance",
                CheckStatus.INDETERMINATE,
                "P0 single-shell volume balance",
                (
                    Diagnostic(
                        code="UNSUPPORTED_MULTIPLE_SHELLS",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Cavity shells are outside P0",
                    ),
                ),
            )
        shell = shells.get(block.outer_shell_id)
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
        if measure.status == OperationStatus.FAILED:
            return _result(
                "system.volume_balance",
                CheckStatus.FAIL,
                "candidate shell measurement",
                measure.diagnostics,
            )
        if not measure.is_success or measure.value is None:
            return _result(
                "system.volume_balance",
                CheckStatus.INDETERMINATE,
                "candidate shell measurement",
                measure.diagnostics,
            )
        vol = float(measure.value.value)
        for cav_id in block.cavity_shell_ids:
            cav_shell = shells.get(cav_id)
            if cav_shell is None:
                return _result(
                    "system.volume_balance",
                    CheckStatus.FAIL,
                    "candidate cavity shell references",
                    (
                        Diagnostic(
                            code="INVALID_EDGE_INCIDENCE",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Block references an unknown cavity shell",
                        ),
                    ),
                )
            cav_measure = backend.measure_shell(cav_shell, system.arrangement)
            if cav_measure.status == OperationStatus.FAILED:
                return _result(
                    "system.volume_balance",
                    CheckStatus.FAIL,
                    "candidate cavity shell measurement",
                    cav_measure.diagnostics,
                )
            if not cav_measure.is_success or cav_measure.value is None:
                return _result(
                    "system.volume_balance",
                    CheckStatus.INDETERMINATE,
                    "candidate cavity shell measurement",
                    cav_measure.diagnostics,
                )
            vol += float(cav_measure.value.value)
        if not np.isfinite(vol) or vol <= 0.0:
            return _result(
                "system.volume_balance",
                CheckStatus.FAIL,
                "positive block volume requirement",
                (
                    Diagnostic(
                        code="NONMANIFOLD_BOUNDARY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Candidate block has non-positive or non-finite signed volume",
                    ),
                ),
            )
        block_volume += vol

    tolerance = (
        context.config.tolerances.volume_comparison_abs_m3
        + context.config.tolerances.volume_comparison_rel * source_volume
    )
    if abs(block_volume - source_volume) <= tolerance:
        return _result(
            "system.volume_balance",
            CheckStatus.PASS,
            "block total versus P0 exterior source solid volume",
        )
    if block_volume > source_volume + tolerance:
        return _result(
            "system.volume_balance",
            CheckStatus.FAIL,
            "block total versus P0 exterior source solid volume",
            (
                Diagnostic(
                    code="OVERLAPPING_BLOCKS",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Block volume sum exceeds the source solid volume",
                ),
            ),
        )
    return _result(
        "system.volume_balance",
        CheckStatus.FAIL,
        "block total versus P0 exterior source solid volume",
        (
            Diagnostic(
                code="UNCOVERED_REGION",
                severity=Severity.ERROR,
                stage="verification.system_checks",
                message="Block volume sum is smaller than the source solid volume",
            ),
        ),
    )


def check_interface_consistency(
    system: CandidateBlockSystem,
    interfaces: Sequence[SharedInterface],
    working: WorkingModel,
    context: RunContext,
) -> CheckResult:
    if context.cancellation.is_cancelled:
        return _result(
            "system.interface_consistency",
            CheckStatus.INDETERMINATE,
            "cancellation check",
            (
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="verification.system_checks",
                    message="Interface consistency check cancelled",
                ),
            ),
        )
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

    faces_by_id: dict[int, FacePatch] = {
        int(face.face_id): face
        for face in system.arrangement.faces
    }
    shells_by_id: dict[int, Shell] = {
        int(shell.shell_id): shell
        for shell in system.shells
    }
    block_ids = {int(block.block_id) for block in system.blocks}
    working_surfaces = {
        int(surface.surface_id): surface
        for surface in working.surfaces
    }

    allow_multiple = context.config.requested_capabilities.multiple_shells
    uses_by_face: dict[int, list[tuple[int, int]]] = {}
    for block in system.blocks:
        if block.cavity_shell_ids and not allow_multiple:
            return _result(
                "system.interface_consistency",
                CheckStatus.INDETERMINATE,
                "P0 single-shell interface profile",
                (
                    Diagnostic(
                        code="UNSUPPORTED_MULTIPLE_SHELLS",
                        severity=Severity.WARNING,
                        stage="verification.system_checks",
                        message="Cavity shells are outside P0",
                    ),
                ),
            )
        shell = shells_by_id.get(int(block.outer_shell_id))
        if shell is None:
            return _result(
                "system.interface_consistency",
                CheckStatus.FAIL,
                "block shell reference",
                (
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Block references an unknown outer shell",
                    ),
                ),
            )
        active_shells = [shell]
        for cav_id in block.cavity_shell_ids:
            cav_shell = shells_by_id.get(int(cav_id))
            if cav_shell is None:
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "block cavity shell reference",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message="Block references an unknown cavity shell",
                        ),
                    ),
                )
            active_shells.append(cav_shell)
        for active_shell in active_shells:
            for face_use in active_shell.face_uses:
                fid = int(face_use.face_id)
                if fid not in faces_by_id:
                    return _result(
                        "system.interface_consistency",
                        CheckStatus.FAIL,
                        "shell face reference",
                        (
                            Diagnostic(
                                code="INTERFACE_INCONSISTENCY",
                                severity=Severity.ERROR,
                                stage="verification.system_checks",
                                message="Shell references an unknown FaceId",
                            ),
                        ),
                    )
                uses_by_face.setdefault(fid, []).append(
                    (int(block.block_id), face_use.orientation)
                )

    seen_interface_faces: set[int] = set()
    for interface in interfaces:
        fid = int(interface.face_id)
        if fid in seen_interface_faces:
            return _result(
                "system.interface_consistency",
                CheckStatus.FAIL,
                "interface face uniqueness",
                (
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message=f"Duplicate SharedInterface for FaceId {fid}",
                    ),
                ),
            )
        seen_interface_faces.add(fid)

        face = faces_by_id.get(fid)
        if face is None:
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
            if side.block_id is not None and int(side.block_id) not in block_ids:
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

        if interface.side_a.block_id is None and interface.side_b.block_id is None:
            return _result(
                "system.interface_consistency",
                CheckStatus.FAIL,
                "interface region side validation",
                (
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Interface cannot connect exterior to exterior",
                    ),
                ),
            )

        if (
            interface.side_a.block_id is not None
            and interface.side_b.block_id is not None
            and int(interface.side_a.block_id) == int(interface.side_b.block_id)
        ):
            return _result(
                "system.interface_consistency",
                CheckStatus.FAIL,
                "distinct block interface requirement",
                (
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message="Interface cannot have the same block on both sides",
                    ),
                ),
            )

        uses = uses_by_face.get(fid)
        if not uses:
            return _result(
                "system.interface_consistency",
                CheckStatus.FAIL,
                "interface face-use match",
                (
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message=f"Interface for unused FaceId {fid}",
                    ),
                ),
            )

        if working_surfaces:
            if not face.support_surface_ids or any(
                int(sid) not in working_surfaces for sid in face.support_surface_ids
            ):
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "interface support surface provenance",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=f"Face {fid} lacks valid working support surfaces",
                        ),
                    ),
                )
            support_surfs = tuple(
                working_surfaces[int(sid)] for sid in face.support_surface_ids
            )
            surf_roles = frozenset().union(*(s.boundary_roles for s in support_surfs))
            surf_sources = {
                src
                for s in support_surfs
                for src in s.source.source_ids
            }
            if any(src not in surf_sources for src in interface.source_ids):
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "interface source provenance",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=f"Interface for FaceId {fid} carries invalid source IDs",
                        ),
                    ),
                )
        else:
            surf_roles = None

        if len(uses) == 1:
            used_bid, _orient = uses[0]
            sides = (interface.side_a, interface.side_b)
            block_sides = [s for s in sides if s.block_id is not None]
            ext_sides = [s for s in sides if s.exterior_region_ref is not None]
            allowed_roles = (
                frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
                frozenset((BoundaryRole.EXCAVATION_FREE_FACE,)),
            )
            if (
                len(block_sides) != 1
                or len(ext_sides) != 1
                or int(block_sides[0].block_id) != used_bid
                or ext_sides[0].exterior_region_ref != "exterior"
                or interface.boundary_roles not in allowed_roles
            ):
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "single-sided exterior interface contract",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=(
                                f"Single-used FaceId {fid} must have "
                                "ORIGINAL_EXTERIOR or EXCAVATION_FREE_FACE "
                                "and exterior side"
                            ),
                        ),
                    ),
                )
            if (
                surf_roles is not None
                and not (
                    (
                        BoundaryRole.ORIGINAL_EXTERIOR
                        in interface.boundary_roles
                        and BoundaryRole.ORIGINAL_EXTERIOR in surf_roles
                    )
                    or (
                        BoundaryRole.EXCAVATION_FREE_FACE
                        in interface.boundary_roles
                        and BoundaryRole.EXCAVATION_FREE_FACE in surf_roles
                    )
                )
            ):
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "single-sided exterior working provenance",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=(
                                f"Single-used FaceId {fid} lacks the matching "
                                "ORIGINAL_EXTERIOR or EXCAVATION_FREE_FACE "
                                "working surface role"
                            ),
                        ),
                    ),
                )
        elif len(uses) == 2:
            (b0, o0), (b1, o1) = uses
            if b0 == b1 or o0 != -o1:
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "shared face opposite orientation check",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=f"Shared FaceId {fid} lacks opposite orientations between distinct blocks",
                        ),
                    ),
                )
            if (
                interface.side_a.block_id is None
                or interface.side_b.block_id is None
                or {int(interface.side_a.block_id), int(interface.side_b.block_id)} != {b0, b1}
                or interface.boundary_roles != frozenset((BoundaryRole.JOINT_INTERFACE,))
            ):
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "two-sided joint interface contract",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=f"Two-used FaceId {fid} interface sides or role mismatch",
                        ),
                    ),
                )
            if surf_roles is not None and BoundaryRole.ORIGINAL_EXTERIOR in surf_roles:
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "shared joint working provenance",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=f"Exterior boundary FaceId {fid} cannot be shared between two blocks",
                        ),
                    ),
                )
            if surf_roles is not None and BoundaryRole.EXCAVATION_FREE_FACE in surf_roles:
                return _result(
                    "system.interface_consistency",
                    CheckStatus.FAIL,
                    "shared excavation-free working provenance",
                    (
                        Diagnostic(
                            code="INTERFACE_INCONSISTENCY",
                            severity=Severity.ERROR,
                            stage="verification.system_checks",
                            message=(
                                f"Excavation-free boundary FaceId {fid} "
                                "cannot be shared between two blocks"
                            ),
                        ),
                    ),
                )
        else:
            return _result(
                "system.interface_consistency",
                CheckStatus.FAIL,
                "manifold face-use multiplicity",
                (
                    Diagnostic(
                        code="INTERFACE_INCONSISTENCY",
                        severity=Severity.ERROR,
                        stage="verification.system_checks",
                        message=f"FaceId {fid} is used by more than two blocks",
                    ),
                ),
            )

    if seen_interface_faces != set(uses_by_face):
        return _result(
            "system.interface_consistency",
            CheckStatus.FAIL,
            "complete block face interface coverage",
            (
                Diagnostic(
                    code="INTERFACE_INCONSISTENCY",
                    severity=Severity.ERROR,
                    stage="verification.system_checks",
                    message="Every block shell face use must have a matching SharedInterface",
                ),
            ),
        )

    return _result(
        "system.interface_consistency",
        CheckStatus.PASS,
        "1:1 face-use matching, opposite orientations, role/side consistency, and working provenance",
    )
