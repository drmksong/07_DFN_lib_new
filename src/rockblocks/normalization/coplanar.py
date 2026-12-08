"""P1 coplanar polygon overlay and convex decomposition."""

from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np

from rockblocks.domain.enums import BoundaryRole, OperationStatus, PlaneRelation, Severity
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.geometry import LocalFrame, Plane, PolygonRegion
from rockblocks.domain.ids import SurfaceId
from rockblocks.domain.provenance import ChangeRecord, SourceReference
from rockblocks.domain.results import OperationResult
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.arrays import readonly_float_array
from rockblocks.geometry.backend.protocol import GeometryBackend
from rockblocks.geometry._exact_predicates import ccw_exact, point_in_polygon_exact


@dataclass(frozen=True, slots=True)
class _PolygonInput:
    surface: CuttingSurface
    polygon_uv: np.ndarray


def _plane_of(surface: CuttingSurface) -> Plane:
    region = surface.region
    if not isinstance(region, PolygonRegion):
        raise TypeError("P1 coplanar overlay requires PolygonRegion")
    return Plane(
        origin_xyz=region.frame.origin_xyz,
        unit_normal_xyz=region.frame.basis_xyz[:, 2],
    )


def _polygon_global_vertices(region: PolygonRegion) -> np.ndarray:
    loop = readonly_float_array(region.outer_loop_uv, expected_shape=(None, 2))
    basis = readonly_float_array(region.frame.basis_xyz, expected_shape=(3, 3))
    origin = readonly_float_array(region.frame.origin_xyz, expected_shape=(3,))
    return loop @ basis[:, :2].T + origin


def _point_segment_distance(point: np.ndarray, start: np.ndarray, end: np.ndarray) -> float:
    segment = end - start
    length_sq = float(np.dot(segment, segment))
    if length_sq == 0.0:
        return float(np.linalg.norm(point - start))
    parameter = min(max(float(np.dot(point - start, segment)) / length_sq, 0.0), 1.0)
    closest = start + parameter * segment
    return float(np.linalg.norm(point - closest))


def _segment_intersection(
    first_start: np.ndarray,
    first_end: np.ndarray,
    second_start: np.ndarray,
    second_end: np.ndarray,
    epsilon: float,
) -> tuple[np.ndarray, ...]:
    first_delta = first_end - first_start
    second_delta = second_end - second_start
    denominator = float(
        first_delta[0] * second_delta[1]
        - first_delta[1] * second_delta[0]
    )
    offset = second_start - first_start
    if abs(denominator) <= epsilon:
        points: list[np.ndarray] = []
        for point in (second_start, second_end):
            if _point_segment_distance(point, first_start, first_end) <= epsilon:
                points.append(point.copy())
        for point in (first_start, first_end):
            if _point_segment_distance(point, second_start, second_end) <= epsilon:
                points.append(point.copy())
        return tuple(points)

    first_parameter = float(
        offset[0] * second_delta[1] - offset[1] * second_delta[0]
    ) / denominator
    second_parameter = float(
        offset[0] * first_delta[1] - offset[1] * first_delta[0]
    ) / denominator
    if (
        -epsilon <= first_parameter <= 1.0 + epsilon
        and -epsilon <= second_parameter <= 1.0 + epsilon
    ):
        return (first_start + first_parameter * first_delta,)
    return ()


def _snap_point(point: np.ndarray, epsilon: float) -> np.ndarray:
    scale = max(1.0, float(np.max(np.abs(point))))
    quantum = max(epsilon, 1e-12 * scale)
    return np.round(point / quantum) * quantum


def _segments_from_polygons(
    polygons: Sequence[np.ndarray],
    epsilon: float,
) -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    raw_segments: list[tuple[np.ndarray, np.ndarray]] = []
    for polygon in polygons:
        for index, start in enumerate(polygon):
            end = polygon[(index + 1) % len(polygon)]
            raw_segments.append((start.copy(), end.copy()))

    split_points: list[list[np.ndarray]] = [[] for _ in raw_segments]
    for segment_index, (first_start, first_end) in enumerate(raw_segments):
        split_points[segment_index].extend((first_start, first_end))
    for first_index, (first_start, first_end) in enumerate(raw_segments):
        for second_index in range(first_index + 1, len(raw_segments)):
            second_start, second_end = raw_segments[second_index]
            intersections = _segment_intersection(
                first_start,
                first_end,
                second_start,
                second_end,
                epsilon,
            )
            if intersections:
                for point in intersections:
                    split_points[first_index].append(point)
                    split_points[second_index].append(point)

    segments: list[tuple[np.ndarray, np.ndarray]] = []
    for segment_index, (start, end) in enumerate(raw_segments):
        delta = end - start
        length = float(np.linalg.norm(delta))
        if length <= epsilon:
            continue
        unit = delta / length
        parameterized: list[tuple[float, np.ndarray]] = []
        for point in split_points[segment_index]:
            parameter = float(np.dot(point - start, unit))
            snapped = _snap_point(start + parameter * unit, epsilon)
            parameterized.append((float(np.dot(snapped - start, unit)), snapped))
        parameterized.sort(key=lambda item: item[0])

        unique: list[np.ndarray] = []
        for _, point in parameterized:
            if not unique or float(np.linalg.norm(point - unique[-1])) > epsilon:
                unique.append(point)
        for first, second in zip(unique, unique[1:]):
            if float(np.linalg.norm(second - first)) > epsilon:
                key_first = tuple(float(value) for value in first)
                key_second = tuple(float(value) for value in second)
                if key_first != key_second:
                    segments.append((first.copy(), second.copy()))
    return tuple(segments)


def _point_in_polygon(point: np.ndarray, polygon: np.ndarray) -> bool:
    location = point_in_polygon_exact(
        (float(point[0]), float(point[1])) ,
        tuple((float(vertex[0]), float(vertex[1])) for vertex in polygon),
    )
    return location >= 0


def _coverage_count(point: np.ndarray, polygons: Sequence[np.ndarray]) -> int:
    return sum(1 for polygon in polygons if _point_in_polygon(point, polygon))


def _boundary_segments(
    polygons: Sequence[np.ndarray],
    epsilon: float,
) -> tuple[tuple[np.ndarray, np.ndarray], ...]:
    segments = _segments_from_polygons(polygons, epsilon)
    unique: dict[tuple[tuple[float, float], tuple[float, float]], tuple[np.ndarray, np.ndarray]] = {}
    for start, end in segments:
        start_key = tuple(float(value) for value in _snap_point(start, epsilon))
        end_key = tuple(float(value) for value in _snap_point(end, epsilon))
        key = (start_key, end_key) if start_key <= end_key else (end_key, start_key)
        unique[key] = (_snap_point(start, epsilon), _snap_point(end, epsilon))

    boundary: list[tuple[np.ndarray, np.ndarray]] = []
    offset = max(10.0 * epsilon, 1e-10)
    for start, end in unique.values():
        delta = end - start
        length = float(np.linalg.norm(delta))
        if length <= epsilon:
            continue
        normal = np.array([-delta[1], delta[0]]) / length
        midpoint = 0.5 * (start + end)
        left_count = _coverage_count(midpoint + offset * normal, polygons)
        right_count = _coverage_count(midpoint - offset * normal, polygons)
        if (left_count == 0 and right_count > 0) or (
            right_count == 0 and left_count > 0
        ):
            boundary.append((start.copy(), end.copy()))
    return tuple(boundary)


def _remove_collinear(polygon: Sequence[np.ndarray], epsilon: float) -> list[np.ndarray]:
    result = [point.copy() for point in polygon]
    changed = True
    while changed:
        changed = False
        for index in range(len(result)):
            previous = result[(index - 1) % len(result)]
            current = result[index]
            following = result[(index + 1) % len(result)]
            cross = float(
                (current - previous)[0] * (following - current)[1]
                - (current - previous)[1] * (following - current)[0]
            )
            if abs(cross) <= epsilon * epsilon:
                del result[index]
                changed = True
                break
    return result


def _trace_cycles(
    segments: Sequence[tuple[np.ndarray, np.ndarray]],
    epsilon: float,
) -> list[list[np.ndarray]]:
    adjacency: dict[tuple[float, float], list[tuple[np.ndarray, np.ndarray]]] = {}
    for start, end in segments:
        start_key = tuple(float(value) for value in _snap_point(start, epsilon))
        end_key = tuple(float(value) for value in _snap_point(end, epsilon))
        adjacency.setdefault(start_key, []).append((start.copy(), end.copy()))
        adjacency.setdefault(end_key, []).append((end.copy(), start.copy()))

    cycles: list[list[np.ndarray]] = []
    used: set[tuple[tuple[float, float], tuple[float, float]]] = set()
    for start_key in sorted(adjacency):
        if not adjacency[start_key]:
            continue
        for first_start, first_end in sorted(
            adjacency[start_key],
            key=lambda edge: (
                float(np.arctan2(edge[1][1] - edge[0][1], edge[1][0] - edge[0][0]))
            ),
        ):
            edge_key = (
                tuple(float(value) for value in _snap_point(first_start, epsilon)),
                tuple(float(value) for value in _snap_point(first_end, epsilon)),
            )
            reverse_key = (edge_key[1], edge_key[0])
            if edge_key in used or reverse_key in used:
                continue

            cycle = [first_start.copy()]
            current = first_end.copy()
            used.add(edge_key)
            while float(np.linalg.norm(current - cycle[0])) > epsilon:
                cycle.append(current.copy())
                current_key = tuple(float(value) for value in _snap_point(current, epsilon))
                incoming = cycle[-1] - cycle[-2]
                candidates = []
                for candidate_start, candidate_end in adjacency.get(current_key, []):
                    candidate_key = (
                        tuple(float(value) for value in _snap_point(candidate_start, epsilon)),
                        tuple(float(value) for value in _snap_point(candidate_end, epsilon)),
                    )
                    reverse_candidate = (candidate_key[1], candidate_key[0])
                    if candidate_key in used or reverse_candidate in used:
                        continue
                    outgoing = candidate_end - candidate_start
                    cross = float(incoming[0] * outgoing[1] - incoming[1] * outgoing[0])
                    dot = float(np.dot(incoming, outgoing))
                    angle = float(np.arctan2(cross, dot))
                    candidates.append((angle, candidate_start, candidate_end))
                if not candidates:
                    break
                _, candidate_start, candidate_end = max(candidates, key=lambda item: item[0])
                candidate_edge = (
                    tuple(float(value) for value in _snap_point(candidate_start, epsilon)),
                    tuple(float(value) for value in _snap_point(candidate_end, epsilon)),
                )
                used.add(candidate_edge)
                current = candidate_end.copy()

            cleaned = _remove_collinear(cycle, epsilon)
            if len(cleaned) >= 3:
                cycles.append(cleaned)
    return cycles


def _signed_area(polygon: Sequence[np.ndarray]) -> float:
    return 0.5 * float(
        sum(
            point[0] * following[1] - following[0] * point[1]
            for point, following in zip(polygon, list(polygon)[1:] + list(polygon)[:1])
        )
    )


def _point_in_triangle(
    point: np.ndarray,
    first: np.ndarray,
    second: np.ndarray,
    third: np.ndarray,
) -> bool:
    p = (float(point[0]), float(point[1]))
    a = (float(first[0]), float(first[1]))
    b = (float(second[0]), float(second[1]))
    c = (float(third[0]), float(third[1]))
    first_sign = ccw_exact(a, b, p)
    second_sign = ccw_exact(b, c, p)
    third_sign = ccw_exact(c, a, p)
    return (
        (first_sign >= 0 and second_sign >= 0 and third_sign >= 0)
        or (first_sign <= 0 and second_sign <= 0 and third_sign <= 0)
    )


def _ear_clip(polygon: Sequence[np.ndarray], epsilon: float) -> list[np.ndarray]:
    points = [point.copy() for point in polygon]
    if len(points) < 3:
        return []
    orientation = 1.0 if _signed_area(points) > 0.0 else -1.0
    triangles: list[np.ndarray] = []

    while len(points) > 3:
        ear_found = False
        for index in range(len(points)):
            previous = points[(index - 1) % len(points)]
            current = points[index]
            following = points[(index + 1) % len(points)]
            cross = float(
                (current - previous)[0] * (following - current)[1]
                - (current - previous)[1] * (following - current)[0]
            )
            if orientation * cross <= epsilon * epsilon:
                continue
            triangle = (previous, current, following)
            if any(
                point is not previous
                and point is not current
                and point is not following
                and _point_in_triangle(point, previous, current, following)
                for point in points
            ):
                continue
            triangles.append(np.asarray(triangle, dtype=np.float64))
            del points[index]
            ear_found = True
            break
        if not ear_found:
            break
    if len(points) == 3:
        triangles.append(np.asarray(points, dtype=np.float64))
    return triangles


def convex_polygon_intersection(
    first: np.ndarray,
    second: np.ndarray,
    epsilon: float,
) -> np.ndarray:
    """Sutherland-Hodgman intersection for two convex polygons."""
    first_ccw = _normalize_ccw(np.asarray(first, dtype=np.float64))
    second_ccw = _normalize_ccw(np.asarray(second, dtype=np.float64))
    clipped = first_ccw.copy()
    for second_index in range(len(second_ccw)):
        start = second_ccw[second_index]
        end = second_ccw[(second_index + 1) % len(second_ccw)]
        edge = end - start
        normal = np.array([-edge[1], edge[0]], dtype=np.float64)

        if not clipped.size:
            break
        output: list[np.ndarray] = []
        previous = clipped[-1]
        previous_value = float(np.dot(normal, previous - start))
        for current in clipped:
            current_value = float(np.dot(normal, current - start))
            if (current_value >= -epsilon) != (previous_value >= -epsilon):
                denominator = previous_value - current_value
                if abs(denominator) <= epsilon:
                    intersection = current.copy()
                else:
                    parameter = previous_value / denominator
                    intersection = previous + parameter * (current - previous)
                output.append(intersection)
            if current_value >= -epsilon:
                output.append(current.copy())
            previous = current
            previous_value = current_value
        clipped = np.asarray(output, dtype=np.float64).reshape(-1, 2)
    return clipped


def _polygon_area(polygon: np.ndarray) -> float:
    if len(polygon) < 3:
        return 0.0
    return abs(float(
        sum(
            point[0] * following[1] - following[0] * point[1]
            for point, following in zip(
                polygon,
                list(polygon)[1:] + list(polygon)[:1],
            )
        )
    )) / 2.0


def _normalize_ccw(polygon: np.ndarray) -> np.ndarray:
    result = np.asarray(polygon, dtype=np.float64).copy()
    if len(result) < 3:
        return result
    area = float(
        sum(
            point[0] * following[1] - following[0] * point[1]
            for point, following in zip(
                result,
                list(result)[1:] + list(result)[:1],
            )
        )
    )
    if area < 0.0:
        result = result[::-1].copy()
    return result


def _edge_overlap_length(
    first_start: np.ndarray,
    first_end: np.ndarray,
    second_start: np.ndarray,
    second_end: np.ndarray,
    epsilon: float,
) -> float:
    first_delta = first_end - first_start
    first_length = float(np.linalg.norm(first_delta))
    if first_length <= epsilon:
        return 0.0
    unit = first_delta / first_length
    normal = np.array([-unit[1], unit[0]])
    if abs(float(np.dot(second_start - first_start, normal))) > epsilon:
        return 0.0
    if abs(float(np.dot(second_end - first_start, normal))) > epsilon:
        return 0.0
    first_min = 0.0
    first_max = first_length
    second_min = float(np.dot(second_start - first_start, unit))
    second_max = float(np.dot(second_end - first_start, unit))
    if second_min > second_max:
        second_min, second_max = second_max, second_min
    overlap = max(0.0, min(first_max, second_max) - max(first_min, second_min))
    return float(overlap)


def _has_edge_contact(
    first: np.ndarray,
    second: np.ndarray,
    epsilon: float,
) -> bool:
    for first_index, first_start in enumerate(first):
        first_end = first[(first_index + 1) % len(first)]
        for second_index, second_start in enumerate(second):
            second_end = second[(second_index + 1) % len(second)]
            if _edge_overlap_length(
                first_start,
                first_end,
                second_start,
                second_end,
                epsilon,
            ) > epsilon:
                return True
    return False


def overlay_coplanar_surfaces(
    surfaces: Sequence[CuttingSurface],
    backend: GeometryBackend,
    epsilon: float,
) -> OperationResult[tuple[CuttingSurface, ...]]:
    if len(surfaces) < 2:
        return OperationResult.ok(tuple(surfaces))

    polygon_surfaces = [
        surface for surface in surfaces
        if isinstance(surface.region, PolygonRegion)
    ]
    if len(polygon_surfaces) < 2:
        return OperationResult.ok(tuple(surfaces))

    groups: list[list[CuttingSurface]] = []
    for surface in polygon_surfaces:
        placed = False
        for group in groups:
            relation = backend.classify_planes(
                _plane_of(surface),
                _plane_of(group[0]),
            )
            if relation.is_success and relation.value == PlaneRelation.COPLANAR:
                group.append(surface)
                placed = True
                break
        if not placed:
            groups.append([surface])

    output = [
        surface for surface in surfaces
        if not isinstance(surface.region, PolygonRegion)
    ]
    next_surface_id = max(
        (int(surface.surface_id) for surface in surfaces),
        default=-1,
    ) + 1
    for group in groups:
        if len(group) < 2:
            output.extend(group)
            continue

        common_frame = group[0].region.frame
        common_origin = readonly_float_array(
            common_frame.origin_xyz,
            expected_shape=(3,),
        )
        common_basis = readonly_float_array(
            common_frame.basis_xyz,
            expected_shape=(3, 3),
        )
        inputs: list[_PolygonInput] = []
        for surface in group:
            global_polygon = _polygon_global_vertices(surface.region)
            polygon_uv = (
                global_polygon - common_origin
            ) @ common_basis[:, :2]
            polygon_uv = _normalize_ccw(polygon_uv)
            inputs.append(_PolygonInput(surface, polygon_uv))

        polygons = [item.polygon_uv for item in inputs]
        overlay_needed = False
        area_overlap_needed = False
        edge_contact_needed = False
        for first_index, first in enumerate(polygons):
            for second_index in range(first_index + 1, len(polygons)):
                second = polygons[second_index]
                if _has_edge_contact(first, second, epsilon):
                    edge_contact_needed = True
                intersection = convex_polygon_intersection(first, second, epsilon)
                if len(intersection) >= 3:
                    area = _polygon_area(intersection)
                    if area > epsilon * epsilon:
                        area_overlap_needed = True
                    overlay_needed = True
                    if area_overlap_needed:
                        break
            if area_overlap_needed:
                break

        overlay_needed = area_overlap_needed or edge_contact_needed
        if not overlay_needed:
            output.extend(group)
            continue
        if edge_contact_needed and not area_overlap_needed:
            boundary_segments = _boundary_segments(polygons, epsilon)
            cycles = _trace_cycles(boundary_segments, epsilon)
            for cycle in cycles:
                merged_cycle = np.asarray(
                    _normalize_ccw(np.asarray(cycle, dtype=np.float64)),
                    dtype=np.float64,
                )
                centroid = np.mean(merged_cycle, axis=0)
                source_ids: list[SourceId] = []
                boundary_roles: set[BoundaryRole] = set()
                for item in inputs:
                    if _point_in_polygon(centroid, item.polygon_uv):
                        source_ids.extend(item.surface.source.source_ids)
                        boundary_roles.update(item.surface.boundary_roles)
                unique_source_ids = tuple(sorted(set(source_ids), key=str))
                output.append(
                    CuttingSurface(
                        surface_id=SurfaceId(next_surface_id),
                        region=PolygonRegion(
                            frame=LocalFrame(
                                origin_xyz=common_origin,
                                basis_xyz=common_basis,
                            ),
                            outer_loop_uv=merged_cycle,
                        ),
                        source=SourceReference(source_ids=unique_source_ids),
                        boundary_roles=frozenset(boundary_roles),
                    )
                )
                next_surface_id += 1
            if cycles:
                continue
            for item in inputs:
                output.append(
                    CuttingSurface(
                        surface_id=SurfaceId(next_surface_id),
                        region=PolygonRegion(
                            frame=LocalFrame(
                                origin_xyz=common_origin,
                                basis_xyz=common_basis,
                            ),
                            outer_loop_uv=_normalize_ccw(item.polygon_uv),
                        ),
                        source=item.surface.source,
                        boundary_roles=item.surface.boundary_roles,
                    )
                )
                next_surface_id += 1
            continue

        first_polygon = polygons[0]
        first_area = _polygon_area(first_polygon)
        merged_polygon: np.ndarray | None = None
        for polygon in polygons[1:]:
            polygon_area = _polygon_area(polygon)
            intersection = convex_polygon_intersection(
                first_polygon,
                polygon,
                epsilon,
            )
            intersection_area = _polygon_area(intersection)
            if (
                abs(intersection_area - first_area) <= epsilon * epsilon
                and abs(intersection_area - polygon_area) <= epsilon * epsilon
            ):
                merged_polygon = first_polygon
                break
            if abs(intersection_area - min(first_area, polygon_area)) <= epsilon * epsilon:
                merged_polygon = (
                    first_polygon
                    if first_area >= polygon_area
                    else polygon
                )
                break
        if merged_polygon is not None:
            source_ids = tuple(sorted(
                set(
                    source_id
                    for item in inputs
                    for source_id in item.surface.source.source_ids
                ),
                key=str,
            ))
            boundary_roles = frozenset(
                role
                for item in inputs
                for role in item.surface.boundary_roles
            )
            output.append(
                CuttingSurface(
                    surface_id=SurfaceId(next_surface_id),
                    region=PolygonRegion(
                        frame=LocalFrame(
                            origin_xyz=common_origin,
                            basis_xyz=common_basis,
                        ),
                        outer_loop_uv=merged_polygon,
                    ),
                    source=SourceReference(source_ids=source_ids),
                    boundary_roles=boundary_roles,
                )
            )
            next_surface_id += 1
            continue

        boundary_segments = _boundary_segments(polygons, epsilon)
        cycles = _trace_cycles(boundary_segments, epsilon)

        for cycle in cycles:
            triangles = _ear_clip(cycle, epsilon)
            for triangle in triangles:
                centroid = np.mean(triangle, axis=0)
                source_ids = []
                boundary_roles: set[BoundaryRole] = set()
                for item in inputs:
                    if _point_in_polygon(centroid, item.polygon_uv):
                        source_ids.extend(item.surface.source.source_ids)
                        boundary_roles.update(item.surface.boundary_roles)
                unique_source_ids = tuple(sorted(set(source_ids), key=str))
                output.append(
                    CuttingSurface(
                        surface_id=SurfaceId(next_surface_id),
                        region=PolygonRegion(
                            frame=LocalFrame(
                                origin_xyz=common_origin,
                                basis_xyz=common_basis,
                            ),
                            outer_loop_uv=triangle,
                        ),
                        source=SourceReference(source_ids=unique_source_ids),
                        boundary_roles=frozenset(boundary_roles),
                    )
                )
                next_surface_id += 1

    return OperationResult.ok(tuple(output))
