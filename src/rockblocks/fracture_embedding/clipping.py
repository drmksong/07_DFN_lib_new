"""Finite polygon clipping against block systems."""

from dataclasses import dataclass
from typing import Callable, TypeVar

import numpy as np

from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.geometry import EllipseRegion, PolygonRegion, SurfaceRegion
from rockblocks.domain.ids import EdgeId, FaceId
from rockblocks.domain.intersections import SurfaceClipResult
from rockblocks.domain.results import OperationResult
from rockblocks.geometry._exact_predicates import point_in_polygon_exact
from rockblocks.geometry._triangulation import (
    _triangulate_polygon_3d,
    triangulate_polygon_2d,
    triangulate_polygon_with_holes_2d,
)
from rockblocks.normalization.coplanar import convex_polygon_intersection


@dataclass(frozen=True, slots=True)
class BlockFaceMesh:
    face_id: FaceId
    outer_vertices_xyz: tuple[np.ndarray, ...]
    triangles_xyz: tuple[np.ndarray, ...]
    has_holes: bool


PointInBlock = Callable[
    [np.ndarray, BlockCandidate, CandidateBlockSystem],
    OperationResult[int],
]
T = TypeVar("T")


def _diagnostic_result(
    status: OperationStatus,
    code: str,
    message: str,
    stage: str = "fracture_embedding.clipping",
) -> OperationResult[T]:
    severity = Severity.ERROR if status == OperationStatus.FAILED else Severity.WARNING
    return OperationResult.stop(
        status,
        diagnostics=(
            Diagnostic(
                code=code,
                severity=severity,
                stage=stage,
                message=message,
            ),
        ),
    )


def _extract_loop(
    edge_ids: tuple[EdgeId, ...],
    orientation: int,
    edges: dict,
    vertices: dict,
) -> list[np.ndarray] | None:
    ordered = edge_ids if orientation == 1 else tuple(reversed(edge_ids))
    coordinates: list[np.ndarray] = []
    for edge_id in ordered:
        edge = edges.get(edge_id)
        if edge is None:
            return None
        vertex_id = (
            edge.start_vertex_id if orientation == 1 else edge.end_vertex_id
        )
        vertex = vertices.get(vertex_id)
        if vertex is None:
            return None
        coordinates.append(np.asarray(vertex, dtype=np.float64))
    return coordinates if len(coordinates) >= 3 else None


def block_face_meshes(
    block: BlockCandidate,
    system: CandidateBlockSystem,
    *,
    faces_with_holes: bool,
) -> OperationResult[tuple[BlockFaceMesh, ...]]:
    shells = {shell.shell_id: shell for shell in system.shells}
    shell_ids = (block.outer_shell_id, *block.cavity_shell_ids)
    if any(shell_id not in shells for shell_id in shell_ids):
        return _diagnostic_result(
            OperationStatus.FAILED,
            "INVALID_EDGE_INCIDENCE",
            "Block references an unknown shell",
        )

    vertices = {
        vertex.vertex_id: vertex.xyz
        for vertex in system.arrangement.network.vertices.vertices
    }
    edges = {
        edge.edge_id: edge
        for edge in system.arrangement.network.edges
    }
    faces = {face.face_id: face for face in system.arrangement.faces}
    result: list[BlockFaceMesh] = []
    seen: set[tuple[FaceId, int]] = set()

    for shell_id in shell_ids:
        for face_use in shells[shell_id].face_uses:
            key = (face_use.face_id, face_use.orientation)
            if key in seen:
                continue
            seen.add(key)
            face = faces.get(face_use.face_id)
            if face is None:
                return _diagnostic_result(
                    OperationStatus.FAILED,
                    "INVALID_EDGE_INCIDENCE",
                    "Block shell references an unknown face",
                )
            if face.inner_loops and not faces_with_holes:
                return _diagnostic_result(
                    OperationStatus.UNSUPPORTED,
                    "UNSUPPORTED_GEOMETRY",
                    "Block clipping requires faces_with_holes for holed faces",
                )

            outer = _extract_loop(
                face.outer_loop.edge_ids,
                face_use.orientation,
                edges,
                vertices,
            )
            if outer is None:
                return _diagnostic_result(
                    OperationStatus.FAILED,
                    "INVALID_EDGE_INCIDENCE",
                    "Unable to resolve a block face outer loop",
                )
            holes: list[list[np.ndarray]] = []
            for inner_loop in face.inner_loops:
                hole = _extract_loop(
                    inner_loop.edge_ids,
                    face_use.orientation,
                    edges,
                    vertices,
                )
                if hole is None:
                    return _diagnostic_result(
                        OperationStatus.FAILED,
                        "INVALID_EDGE_INCIDENCE",
                        "Unable to resolve a block face inner loop",
                    )
                holes.append(hole)

            triangles = _triangulate_polygon_3d(outer, hole_coords_list=holes)
            if triangles is None:
                return _diagnostic_result(
                    OperationStatus.FAILED,
                    "DEGENERATE_FACE",
                    "Unable to triangulate a block face for clipping",
                )
            result.append(
                BlockFaceMesh(
                    face_id=face.face_id,
                    outer_vertices_xyz=tuple(outer),
                    triangles_xyz=tuple(
                        np.asarray(triangle, dtype=np.float64)
                        for triangle in triangles
                    ),
                    has_holes=bool(face.inner_loops),
                )
            )

    return OperationResult.ok(tuple(result))


def _signed_area(polygon: np.ndarray) -> float:
    if len(polygon) < 3:
        return 0.0
    return 0.5 * float(
        np.sum(
            polygon[:, 0] * np.roll(polygon[:, 1], -1)
            - np.roll(polygon[:, 0], -1) * polygon[:, 1]
        )
    )


def _polygon_area(polygon: np.ndarray) -> float:
    return abs(_signed_area(polygon))


def _clean_polygon(points: np.ndarray, epsilon: float) -> np.ndarray:
    cleaned: list[np.ndarray] = []
    for point in np.asarray(points, dtype=np.float64):
        if not cleaned or float(np.linalg.norm(point - cleaned[-1])) > epsilon:
            cleaned.append(point.copy())
    if len(cleaned) > 1 and float(np.linalg.norm(cleaned[0] - cleaned[-1])) <= epsilon:
        cleaned.pop()
    return np.asarray(cleaned, dtype=np.float64).reshape(-1, 2)


def _surface_triangles(
    surface: PolygonRegion,
    area_tolerance: float,
) -> list[np.ndarray] | None:
    triangles = triangulate_polygon_with_holes_2d(
        surface.outer_loop_uv,
        surface.hole_loops_uv,
        area_tol=area_tolerance,
    )
    if triangles is None:
        return None
    return [np.asarray(triangle, dtype=np.float64) for triangle in triangles]


def _to_xyz(surface: PolygonRegion, points_uv: np.ndarray) -> np.ndarray:
    return (
        points_uv @ surface.frame.basis_xyz[:, :2].T
        + surface.frame.origin_xyz
    )


def _append_contact(
    polygon_uv: np.ndarray,
    surface: PolygonRegion,
    epsilon: float,
    lines: list[np.ndarray],
    points: list[np.ndarray],
) -> None:
    if len(polygon_uv) == 1:
        candidate = _to_xyz(surface, polygon_uv)[0]
        if not any(
            float(np.linalg.norm(candidate - item)) <= epsilon for item in points
        ):
            points.append(candidate)
        return
    if len(polygon_uv) < 2:
        return
    distances = [
        (
            float(np.linalg.norm(polygon_uv[first] - polygon_uv[second])),
            first,
            second,
        )
        for first in range(len(polygon_uv))
        for second in range(first + 1, len(polygon_uv))
    ]
    if not distances:
        return
    distance, first, second = max(distances)
    xyz = _to_xyz(surface, polygon_uv[[first, second]])
    if distance <= epsilon:
        candidate = xyz[0]
        if not any(
            float(np.linalg.norm(candidate - item)) <= epsilon for item in points
        ):
            points.append(candidate)
        return
    for existing in lines:
        same = (
            float(np.linalg.norm(xyz[0] - existing[0])) <= epsilon
            and float(np.linalg.norm(xyz[1] - existing[1])) <= epsilon
        )
        reverse = (
            float(np.linalg.norm(xyz[0] - existing[1])) <= epsilon
            and float(np.linalg.norm(xyz[1] - existing[0])) <= epsilon
        )
        if same or reverse:
            return
    lines.append(xyz)


def _append_intersection(
    first: np.ndarray,
    second: np.ndarray,
    surface: PolygonRegion,
    epsilon: float,
    area_tolerance: float,
    area_regions: list[PolygonRegion],
    lines: list[np.ndarray],
    points: list[np.ndarray],
) -> None:
    intersection = convex_polygon_intersection(first, second, 0.0)
    intersection = _clean_polygon(intersection, epsilon)
    if len(intersection) >= 3 and _polygon_area(intersection) > area_tolerance:
        if _signed_area(intersection) < 0.0:
            intersection = intersection[::-1].copy()
        area_regions.append(
            PolygonRegion(
                frame=surface.frame,
                outer_loop_uv=intersection,
                geometry_ref=surface.geometry_ref,
            )
        )
    elif len(intersection):
        _append_contact(intersection, surface, epsilon, lines, points)


def clip_surface_to_face_triangles(
    surface: PolygonRegion,
    triangles_xyz: tuple[np.ndarray, ...],
    *,
    position_tolerance: float,
    area_tolerance: float,
) -> OperationResult[SurfaceClipResult]:
    source_triangles = _surface_triangles(surface, area_tolerance)
    if source_triangles is None:
        return _diagnostic_result(
            OperationStatus.FAILED,
            "INPUT_DEGENERATE_FACE",
            "Unable to triangulate the source fracture polygon",
        )

    normal = surface.frame.basis_xyz[:, 2]
    area_regions: list[PolygonRegion] = []
    lines: list[np.ndarray] = []
    points: list[np.ndarray] = []
    for triangle_xyz in triangles_xyz:
        triangle = np.asarray(triangle_xyz, dtype=np.float64)
        signed_distances = (triangle - surface.frame.origin_xyz) @ normal
        if (
            float(np.max(signed_distances) - np.min(signed_distances))
            > position_tolerance
        ):
            continue
        offset = float(np.max(np.abs(signed_distances)))
        if position_tolerance < offset <= 10.0 * position_tolerance:
            return _diagnostic_result(
                OperationStatus.UNCERTAIN,
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "Block face lies in the positional uncertainty band",
            )
        if offset > position_tolerance:
            continue
        triangle_uv = (
            triangle - surface.frame.origin_xyz
        ) @ surface.frame.basis_xyz[:, :2]
        for source_triangle in source_triangles:
            _append_intersection(
                source_triangle,
                triangle_uv,
                surface,
                position_tolerance,
                area_tolerance,
                area_regions,
                lines,
                points,
            )

    return OperationResult.ok(
        SurfaceClipResult(
            area_regions=tuple(area_regions),
            line_contacts_xyz=tuple(lines),
            point_contacts_xyz=tuple(points),
        )
    )


def _face_normal(face: BlockFaceMesh) -> np.ndarray | None:
    points = np.asarray(face.outer_vertices_xyz, dtype=np.float64)
    anchor = points[0]
    normal = np.zeros(3, dtype=np.float64)
    for index in range(len(points)):
        normal += np.cross(
            points[index] - anchor,
            points[(index + 1) % len(points)] - anchor,
        )
    norm = float(np.linalg.norm(normal))
    if norm == 0.0:
        return None
    return normal / norm


def _convex_halfspaces(
    block: BlockCandidate,
    faces: tuple[BlockFaceMesh, ...],
    position_tolerance: float,
) -> tuple[tuple[np.ndarray, np.ndarray], ...] | None:
    if block.cavity_shell_ids or not faces or any(face.has_holes for face in faces):
        return None
    all_vertices = np.vstack(
        [np.asarray(face.outer_vertices_xyz, dtype=np.float64) for face in faces]
    )
    unique_vertices = np.unique(all_vertices, axis=0)
    interior = np.mean(unique_vertices, axis=0)
    planes: list[tuple[np.ndarray, np.ndarray]] = []
    for face in faces:
        normal = _face_normal(face)
        if normal is None:
            return None
        point = np.asarray(face.outer_vertices_xyz[0], dtype=np.float64)
        if float(np.dot(normal, interior - point)) > 0.0:
            normal = -normal
        signed_distances = (unique_vertices - point) @ normal
        if float(np.max(signed_distances)) > position_tolerance:
            return None
        planes.append((normal, point))
    return tuple(planes)


def _clip_to_halfspace(
    polygon: np.ndarray,
    surface: PolygonRegion,
    normal: np.ndarray,
    plane_point: np.ndarray,
    epsilon: float,
) -> np.ndarray | None:
    if len(polygon) == 0:
        return polygon
    origin = surface.frame.origin_xyz
    basis = surface.frame.basis_xyz[:, :2]

    def signed_distance(point_uv: np.ndarray) -> float | None:
        distance = float(np.dot(normal, origin + basis @ point_uv - plane_point))
        if epsilon < abs(distance) <= 10.0 * epsilon:
            return None
        return 0.0 if abs(distance) <= epsilon else distance

    output: list[np.ndarray] = []
    previous = polygon[-1]
    previous_distance = signed_distance(previous)
    if previous_distance is None:
        return None
    for current in polygon:
        current_distance = signed_distance(current)
        if current_distance is None:
            return None
        previous_inside = previous_distance <= 0.0
        current_inside = current_distance <= 0.0
        if previous_inside != current_inside:
            denominator = previous_distance - current_distance
            if denominator == 0.0:
                return np.empty((0, 2), dtype=np.float64)
            parameter = previous_distance / denominator
            output.append(previous + parameter * (current - previous))
        if current_inside:
            output.append(current.copy())
        previous = current
        previous_distance = current_distance
    if not output:
        return np.empty((0, 2), dtype=np.float64)
    return _clean_polygon(np.asarray(output), epsilon)


def _fast_convex_clip(
    surface: PolygonRegion,
    source_triangles: list[np.ndarray],
    planes: tuple[tuple[np.ndarray, np.ndarray], ...],
    position_tolerance: float,
    area_tolerance: float,
) -> OperationResult[SurfaceClipResult]:
    regions: list[PolygonRegion] = []
    lines: list[np.ndarray] = []
    points: list[np.ndarray] = []
    for source_triangle in source_triangles:
        clipped = source_triangle.copy()
        for normal, plane_point in planes:
            clipped = _clip_to_halfspace(
                clipped,
                surface,
                normal,
                plane_point,
                position_tolerance,
            )
            if clipped is None:
                return _diagnostic_result(
                    OperationStatus.UNCERTAIN,
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    "Fracture vertex lies in a block-plane uncertainty band",
                )
            if len(clipped) == 0:
                break
        if len(clipped) >= 3 and _polygon_area(clipped) > area_tolerance:
            if _signed_area(clipped) < 0.0:
                clipped = clipped[::-1].copy()
            regions.append(
                PolygonRegion(
                    frame=surface.frame,
                    outer_loop_uv=clipped,
                    geometry_ref=surface.geometry_ref,
                )
            )
        elif len(clipped):
            _append_contact(clipped, surface, position_tolerance, lines, points)
    return OperationResult.ok(
        SurfaceClipResult(
            area_regions=tuple(regions),
            line_contacts_xyz=tuple(lines),
            point_contacts_xyz=tuple(points),
        )
    )


def _slice_triangle(
    triangle: np.ndarray,
    surface: PolygonRegion,
    epsilon: float,
) -> tuple[np.ndarray, ...] | None:
    normal = surface.frame.basis_xyz[:, 2]
    origin = surface.frame.origin_xyz
    distances = (triangle - origin) @ normal
    if np.any((np.abs(distances) > epsilon) & (np.abs(distances) <= 10.0 * epsilon)):
        return None
    distances[np.abs(distances) <= epsilon] = 0.0
    if np.all(distances == 0.0):
        return ()

    points: list[np.ndarray] = []
    for index in range(3):
        following = (index + 1) % 3
        first_distance = float(distances[index])
        second_distance = float(distances[following])
        if first_distance == 0.0:
            points.append(triangle[index])
        if second_distance == 0.0 and first_distance != 0.0:
            points.append(triangle[following])
        if first_distance * second_distance < 0.0:
            parameter = first_distance / (first_distance - second_distance)
            points.append(
                triangle[index]
                + parameter * (triangle[following] - triangle[index])
            )

    unique: list[np.ndarray] = []
    for point in points:
        if not any(
            float(np.linalg.norm(point - existing)) <= epsilon for existing in unique
        ):
            unique.append(np.asarray(point, dtype=np.float64))
    if not unique:
        return ()
    if len(unique) == 1:
        return (np.asarray(unique, dtype=np.float64),)
    if len(unique) > 2:
        return None
    return (np.asarray(unique, dtype=np.float64),)


def _planar_face_loops_xyz(
    nodes: list[np.ndarray],
    edges: set[tuple[int, int]],
    basis_uv: np.ndarray,
) -> tuple[list[np.ndarray], list[np.ndarray]] | None:
    """Extract minimal bounded 2D planar face loops when vertices have degree > 2."""
    import math

    if not edges:
        return [], []
    points_uv = np.vstack(nodes) @ basis_uv
    adjacency: dict[int, list[int]] = {}
    for first, second in edges:
        adjacency.setdefault(first, []).append(second)
        adjacency.setdefault(second, []).append(first)

    # Peel degree-1 dangling chains first.
    active_edges = set(edges)
    dangling_chains: list[np.ndarray] = []
    deg1 = [node for node, nbrs in adjacency.items() if len(nbrs) == 1]
    while deg1:
        start = deg1.pop()
        nbrs = [
            n
            for n in adjacency.get(start, ())
            if (min(start, n), max(start, n)) in active_edges
        ]
        if not nbrs:
            continue
        nxt = nbrs[0]
        active_edges.remove((min(start, nxt), max(start, nxt)))
        dangling_chains.append(np.vstack((nodes[start], nodes[nxt])))
        rem = [
            n
            for n in adjacency.get(nxt, ())
            if (min(nxt, n), max(nxt, n)) in active_edges
        ]
        if len(rem) == 1:
            deg1.append(nxt)

    if not active_edges:
        return [], dangling_chains

    active_adj: dict[int, list[int]] = {}
    for first, second in active_edges:
        active_adj.setdefault(first, []).append(second)
        active_adj.setdefault(second, []).append(first)

    sorted_nbrs: dict[int, list[int]] = {}
    for node, nbrs in active_adj.items():
        sorted_nbrs[node] = sorted(
            nbrs,
            key=lambda nbr: math.atan2(
                float(points_uv[nbr, 1] - points_uv[node, 1]),
                float(points_uv[nbr, 0] - points_uv[node, 0]),
            ),
        )

    half_edges = {
        (first, second) for first, second in active_edges
    } | {
        (second, first) for first, second in active_edges
    }
    used: set[tuple[int, int]] = set()
    loops: list[np.ndarray] = []
    for start_edge in sorted(half_edges):
        if start_edge in used:
            continue
        cycle: list[int] = []
        curr = start_edge
        while curr not in used:
            used.add(curr)
            u_idx, v_idx = curr
            cycle.append(u_idx)
            nbrs = sorted_nbrs[v_idx]
            back_idx = nbrs.index(u_idx)
            next_v = nbrs[(back_idx - 1) % len(nbrs)]
            curr = (v_idx, next_v)
            if len(cycle) > len(half_edges) + 2:
                return None
        if curr != start_edge or len(cycle) < 3:
            continue
        ring_uv = points_uv[cycle]
        area = _signed_area(ring_uv)
        if area > 1e-12:
            loops.append(np.vstack([nodes[idx] for idx in cycle]))
    return loops, dangling_chains


def _section_graph(
    segments_xyz: list[np.ndarray],
    isolated_points_xyz: list[np.ndarray],
    epsilon: float,
    *,
    basis_uv: np.ndarray | None = None,
) -> tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray]] | None:
    nodes: list[np.ndarray] = []
    edges: set[tuple[int, int]] = set()
    initial_isolated = [point.copy() for point in isolated_points_xyz]
    isolated_points_xyz.clear()

    def node_for(point: np.ndarray) -> int | None:
        distances = [float(np.linalg.norm(point - node)) for node in nodes]
        if not distances:
            nodes.append(point.copy())
            return 0
        nearest = min(range(len(distances)), key=distances.__getitem__)
        if distances[nearest] <= epsilon:
            return nearest
        if distances[nearest] <= 10.0 * epsilon:
            return None
        nodes.append(point.copy())
        return len(nodes) - 1

    for segment in segments_xyz:
        first = node_for(segment[0])
        second = node_for(segment[1])
        if first is None or second is None:
            return None
        if first == second:
            isolated_points_xyz.append(nodes[first])
            continue
        edges.add((min(first, second), max(first, second)))
    for point in initial_isolated:
        if node_for(point) is None:
            return None

    adjacency: dict[int, set[int]] = {index: set() for index in range(len(nodes))}
    for first, second in edges:
        adjacency[first].add(second)
        adjacency[second].add(first)
    if any(len(neighbours) > 2 for neighbours in adjacency.values()):
        if basis_uv is None:
            return None
        planar = _planar_face_loops_xyz(nodes, edges, basis_uv)
        if planar is None:
            return None
        planar_loops, planar_chains = planar
        return planar_loops, planar_chains, isolated_points_xyz

    unused = set(edges)
    loops: list[np.ndarray] = []
    chains: list[np.ndarray] = []
    while unused:
        active_nodes = {node for edge in unused for node in edge}
        endpoints = sorted(
            node
            for node in active_nodes
            if sum(
                (min(node, neighbor), max(node, neighbor)) in unused
                for neighbor in adjacency[node]
            )
            == 1
        )
        start = endpoints[0] if endpoints else min(active_nodes)
        path = [start]
        current = start
        closed = False
        while True:
            options = sorted(
                neighbor
                for neighbor in adjacency[current]
                if (min(current, neighbor), max(current, neighbor)) in unused
            )
            if not options:
                break
            following = options[0]
            unused.remove((min(current, following), max(current, following)))
            path.append(following)
            if following == start:
                closed = True
                break
            current = following
            if len(path) > len(edges) + 2:
                return None
        coordinates = np.vstack([nodes[index] for index in path])
        if closed:
            loops.append(coordinates[:-1])
        elif len(coordinates) >= 2:
            chains.append(coordinates)

    for node, neighbours in adjacency.items():
        if not neighbours:
            if not any(
                float(np.linalg.norm(nodes[node] - existing)) <= epsilon
                for existing in isolated_points_xyz
            ):
                isolated_points_xyz.append(nodes[node])

    return loops, chains, isolated_points_xyz


def _ring_sample(ring_uv: np.ndarray, area_tolerance: float) -> np.ndarray | None:
    triangles = triangulate_polygon_2d(ring_uv, area_tol=area_tolerance)
    if not triangles:
        return None
    triangle = triangles[0]
    return (triangle[0] + triangle[1] + triangle[2]) / 3.0


def _same_uv_polygon(
    first: np.ndarray,
    second: np.ndarray,
    epsilon: float,
) -> bool:
    first = np.asarray(first, dtype=np.float64).reshape(-1, 2)
    second = np.asarray(second, dtype=np.float64).reshape(-1, 2)
    if len(first) != len(second):
        return False
    for reversed_second in (False, True):
        ordered = second[::-1].copy() if reversed_second else second
        for offset in range(len(ordered)):
            shifted = np.roll(ordered, offset, axis=0)
            if all(
                float(np.linalg.norm(first[index] - shifted[index])) <= epsilon
                for index in range(len(first))
            ):
                return True
    return False


def _section_triangles(
    surface: PolygonRegion,
    block: BlockCandidate,
    system: CandidateBlockSystem,
    faces: tuple[BlockFaceMesh, ...],
    point_in_block: PointInBlock,
    position_tolerance: float,
    area_tolerance: float,
) -> OperationResult[tuple[tuple[np.ndarray, np.ndarray, np.ndarray], ...]]:
    segments_xyz: list[np.ndarray] = []
    isolated: list[np.ndarray] = []
    for face in faces:
        for triangle in face.triangles_xyz:
            intersections = _slice_triangle(
                np.asarray(triangle, dtype=np.float64),
                surface,
                position_tolerance,
            )
            if intersections is None:
                return _diagnostic_result(
                    OperationStatus.UNCERTAIN,
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    "Block-face section lies in the positional uncertainty band",
                )
            for intersection in intersections:
                if len(intersection) == 1:
                    isolated.append(intersection[0])
                else:
                    segments_xyz.append(intersection)

    graph = _section_graph(
        segments_xyz,
        isolated,
        position_tolerance,
        basis_uv=surface.frame.basis_xyz[:, :2],
    )
    if graph is None:
        return _diagnostic_result(
            OperationStatus.UNCERTAIN,
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "Block-plane section has ambiguous vertex or edge incidence",
        )
    loops_xyz, chains_xyz, point_contacts_xyz = graph
    frame = surface.frame
    loops_uv = [
        (loop - frame.origin_xyz) @ frame.basis_xyz[:, :2]
        for loop in loops_xyz
    ]

    signed_area = [_signed_area(loop) for loop in loops_uv]
    ring_areas = [abs(area) for area in signed_area]
    samples = [
        _ring_sample(loop, area_tolerance)
        for loop in loops_uv
    ]
    if any(sample is None for sample in samples):
        return _diagnostic_result(
            OperationStatus.UNCERTAIN,
            "UNCERTAIN_GEOMETRIC_PREDICATE",
            "Unable to find an interior sample for a block-plane section loop",
        )

    classifications: list[int] = []
    for sample in samples:
        xyz = _to_xyz(surface, np.asarray(sample).reshape(1, 2))[0]
        classification = point_in_block(xyz, block, system)
        if not classification.is_success or classification.value is None:
            return OperationResult.stop(
                classification.status,
                diagnostics=classification.diagnostics,
            )
        value = classification.value
        if value == 0:
            value = 0
        if value not in (-1, 1):
            classifications.append(value)
            continue
        classifications.append(value)

    parents: list[int | None] = [None] * len(loops_uv)
    for index, sample in enumerate(samples):
        containing: list[int] = []
        for other, loop in enumerate(loops_uv):
            if index == other or ring_areas[other] <= ring_areas[index]:
                continue
            relation = point_in_polygon_exact(
                tuple(np.asarray(sample)),
                tuple(tuple(point) for point in loop),
            )
            if relation == 0:
                return _diagnostic_result(
                    OperationStatus.UNCERTAIN,
                    "UNCERTAIN_GEOMETRIC_PREDICATE",
                    "Block-plane section loops have ambiguous containment",
                )
            if relation > 0:
                containing.append(other)
        if containing:
            parents[index] = min(containing, key=ring_areas.__getitem__)

    boundary_extra_rings: list[np.ndarray] = []
    for index, classification in enumerate(classifications):
        if classification != 0:
            continue
        parent = parents[index]
        if block.cavity_shell_ids:
            classifications[index] = -1 if parent is not None else 1
            if parent is not None:
                boundary_extra_rings.append(loops_uv[index])
        else:
            classifications[index] = 1 if parent is not None else -1

    section_triangles: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for boundary in boundary_extra_rings:
        triangles = triangulate_polygon_2d(
            boundary,
            area_tol=area_tolerance,
        )
        if triangles is None:
            return _diagnostic_result(
                OperationStatus.UNCERTAIN,
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "Unable to triangulate a block boundary section",
            )
        section_triangles.extend(
            tuple(np.asarray(point, dtype=np.float64) for point in triangle)
            for triangle in triangles
        )

    for outer_index, outer in enumerate(loops_uv):
        if classifications[outer_index] != 1:
            continue
        hole_indices: list[int] = []
        for index, classification in enumerate(classifications):
            if classification != -1:
                continue
            parent = parents[index]
            while parent is not None and classifications[parent] != 1:
                parent = parents[parent]
            if parent == outer_index:
                hole_indices.append(index)
        holes = [loops_uv[index] for index in hole_indices]
        triangles = triangulate_polygon_with_holes_2d(
            outer,
            holes,
            area_tol=area_tolerance,
        )
        if triangles is None:
            return _diagnostic_result(
                OperationStatus.UNCERTAIN,
                "UNCERTAIN_GEOMETRIC_PREDICATE",
                "Unable to triangulate a block-plane section with its holes",
            )
        section_triangles.extend(
            tuple(np.asarray(point, dtype=np.float64) for point in triangle)
            for triangle in triangles
        )

    contacts = SurfaceClipResult(
        area_regions=(),
        line_contacts_xyz=tuple(chains_xyz),
        point_contacts_xyz=tuple(point_contacts_xyz),
    )
    return OperationResult.ok((tuple(section_triangles), contacts))


def _intersect_triangle_sets(
    surface: PolygonRegion,
    source_triangles: list[np.ndarray],
    section_triangles: tuple[tuple[np.ndarray, np.ndarray, np.ndarray], ...],
    section_contacts: SurfaceClipResult,
    position_tolerance: float,
    area_tolerance: float,
) -> OperationResult[SurfaceClipResult]:
    regions: list[PolygonRegion] = []
    lines = list(section_contacts.line_contacts_xyz)
    points = list(section_contacts.point_contacts_xyz)
    for source_triangle in source_triangles:
        for section_triangle in section_triangles:
            _append_intersection(
                source_triangle,
                np.asarray(section_triangle, dtype=np.float64),
                surface,
                position_tolerance,
                area_tolerance,
                regions,
                lines,
                points,
            )
    unique_regions: list[PolygonRegion] = []
    for region in regions:
        if any(
            _same_uv_polygon(
                region.outer_loop_uv,
                existing.outer_loop_uv,
                position_tolerance,
            )
            for existing in unique_regions
        ):
            continue
        unique_regions.append(region)
    return OperationResult.ok(
        SurfaceClipResult(
            area_regions=tuple(unique_regions),
            line_contacts_xyz=tuple(lines),
            point_contacts_xyz=tuple(points),
        )
    )


def clip_surface_to_block(
    surface: SurfaceRegion,
    block: BlockCandidate,
    system: CandidateBlockSystem,
    *,
    faces_with_holes: bool,
    multiple_shells: bool,
    position_tolerance: float,
    area_tolerance: float,
    point_in_block: PointInBlock,
) -> OperationResult[SurfaceClipResult]:
    if isinstance(surface, EllipseRegion):
        return _diagnostic_result(
            OperationStatus.UNSUPPORTED,
            "UNSUPPORTED_GEOMETRY",
            "EllipseRegion clipping is unsupported; polygonize the ellipse first",
        )
    if block.cavity_shell_ids and not multiple_shells:
        return _diagnostic_result(
            OperationStatus.UNSUPPORTED,
            "UNSUPPORTED_MULTIPLE_SHELLS",
            "Clipping blocks with cavity shells requires multiple_shells",
        )

    faces_result = block_face_meshes(
        block,
        system,
        faces_with_holes=faces_with_holes,
    )
    if not faces_result.is_success or faces_result.value is None:
        return OperationResult.stop(
            faces_result.status,
            diagnostics=faces_result.diagnostics,
        )
    faces = faces_result.value
    source_triangles = _surface_triangles(surface, area_tolerance)
    if source_triangles is None:
        return _diagnostic_result(
            OperationStatus.FAILED,
            "INPUT_DEGENERATE_FACE",
            "Unable to triangulate the source fracture polygon",
        )

    planes = _convex_halfspaces(block, faces, position_tolerance)
    if planes is not None:
        return _fast_convex_clip(
            surface,
            source_triangles,
            planes,
            position_tolerance,
            area_tolerance,
        )

    section_result = _section_triangles(
        surface,
        block,
        system,
        faces,
        point_in_block,
        position_tolerance,
        area_tolerance,
    )
    if not section_result.is_success or section_result.value is None:
        return OperationResult.stop(
            section_result.status,
            diagnostics=section_result.diagnostics,
        )
    section_triangles, contacts = section_result.value
    return _intersect_triangle_sets(
        surface,
        source_triangles,
        section_triangles,
        contacts,
        position_tolerance,
        area_tolerance,
    )
