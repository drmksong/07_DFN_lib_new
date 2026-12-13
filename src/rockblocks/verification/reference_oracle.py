"""Independent reference oracle for finite-fracture block partitions."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable, Sequence

import numpy as np

from rockblocks.domain.geometry import (
    EllipseRegion,
    PolygonRegion,
)
from rockblocks.domain.source import (
    SourceJoint,
    SourceSolid,
)


@dataclass(frozen=True, slots=True)
class OraclePlane:
    normal: np.ndarray
    offset: float
    origin: np.ndarray


@dataclass(frozen=True, slots=True)
class OracleConvexCell:
    cell_id: int
    vertices: tuple[np.ndarray, ...]
    volume_m3: float
    centroid_xyz: np.ndarray


@dataclass(frozen=True, slots=True)
class ReferenceOracleResult:
    expected_block_count: int
    block_volumes_m3: tuple[float, ...]
    total_volume_m3: float
    merged_groups: tuple[tuple[int, ...], ...]
    bsp_cell_count: int
    residual_cell_count: int
    retained_separating_wall_count: int

    @property
    def block_count(self) -> int:
        return self.expected_block_count

    @property
    def sorted_block_volumes_m3(self) -> tuple[float, ...]:
        return self.block_volumes_m3

    @property
    def merged_cell_groups(self) -> tuple[tuple[int, ...], ...]:
        return self.merged_groups


def _finite_float(value: object, name: str) -> float:
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a finite number") from exc
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def _scale_for_length_unit(length_unit: str) -> float:
    unit = str(length_unit).lower()
    if unit == "m":
        return 1.0
    if unit == "cm":
        return 0.01
    if unit == "mm":
        return 0.001
    raise ValueError(f"Unsupported length unit: {unit}")


def _deduplicate_points(
    points: Iterable[np.ndarray],
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    result: list[np.ndarray] = []
    for point in points:
        candidate = np.asarray(point, dtype=np.float64)
        if not np.all(np.isfinite(candidate)):
            continue
        if not any(
            float(np.linalg.norm(candidate - existing)) <= tolerance
            for existing in result
        ):
            result.append(candidate.copy())
    return tuple(result)


def _polygon_xyz(region: PolygonRegion, scale: float) -> tuple[np.ndarray, ...]:
    origin = np.asarray(region.frame.origin_xyz, dtype=np.float64) * scale
    basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
    uv = np.asarray(region.outer_loop_uv, dtype=np.float64) * scale
    points = tuple(
        np.asarray(
            origin + float(point[0]) * basis[:, 0] + float(point[1]) * basis[:, 1],
            dtype=np.float64,
        )
        for point in uv
    )
    return _deduplicate_points(points, 1e-12)


def _ellipse_polygon_xyz(region: EllipseRegion, scale: float) -> tuple[np.ndarray, ...]:
    origin = np.asarray(region.frame.origin_xyz, dtype=np.float64) * scale
    basis = np.asarray(region.frame.basis_xyz, dtype=np.float64)
    segments = 64
    angles = 2.0 * math.pi * np.arange(segments, dtype=np.float64) / segments
    major = float(region.semi_major_m) * scale
    minor = float(region.semi_minor_m) * scale
    points = tuple(
        np.asarray(
            origin
            + major * math.cos(float(angle)) * basis[:, 0]
            + minor * math.sin(float(angle)) * basis[:, 1],
            dtype=np.float64,
        )
        for angle in angles
    )
    return _deduplicate_points(points, 1e-12)


def _surface_polygon_xyz(region: object, scale: float) -> tuple[np.ndarray, ...]:
    if isinstance(region, PolygonRegion):
        return _polygon_xyz(region, scale)
    if isinstance(region, EllipseRegion):
        return _ellipse_polygon_xyz(region, scale)
    raise ValueError(f"Unsupported source joint region: {type(region).__name__}")


def _newell_normal(points: Sequence[np.ndarray]) -> np.ndarray | None:
    if len(points) < 3:
        return None
    normal = np.zeros(3, dtype=np.float64)
    for index, point in enumerate(points):
        following = points[(index + 1) % len(points)]
        normal += np.cross(point, following)
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm <= 1e-15:
        return None
    return normal / normal_norm


def _boundary_plane(
    points: Sequence[np.ndarray],
    solid_centroid: np.ndarray,
) -> OraclePlane | None:
    normal = _newell_normal(points)
    if normal is None:
        return None
    face_center = np.mean(np.vstack(points), axis=0)
    if float(np.dot(normal, face_center - solid_centroid)) < 0.0:
        normal = -normal
    origin = np.asarray(points[0], dtype=np.float64)
    offset = float(np.dot(normal, origin))
    return OraclePlane(normal=normal, offset=offset, origin=origin)


def _solid_halfspaces(
    solid: SourceSolid,
    *,
    scale: float,
    tolerance: float,
) -> tuple[OraclePlane, ...]:
    face_points: list[tuple[np.ndarray, ...]] = []
    all_points: list[np.ndarray] = []
    for face in solid.boundary_faces:
        points = _polygon_xyz(face.region, scale)
        if len(points) >= 3:
            face_points.append(points)
            all_points.extend(points)
    if not all_points:
        raise ValueError("SourceSolid must contain boundary polygon faces")
    solid_centroid = np.mean(np.vstack(all_points), axis=0)

    planes: list[OraclePlane] = []
    for points in face_points:
        plane = _boundary_plane(points, solid_centroid)
        if plane is not None:
            planes.append(plane)
    if not planes:
        raise ValueError("SourceSolid boundary faces do not define planes")

    unique: list[OraclePlane] = []
    for plane in planes:
        duplicate = False
        for existing in unique:
            if (
                float(np.dot(plane.normal, existing.normal)) >= 1.0 - tolerance
                and abs(plane.offset - existing.offset) <= tolerance
            ):
                duplicate = True
                break
        if not duplicate:
            unique.append(plane)
    return tuple(unique)


def _joint_plane(
    joint: SourceJoint,
    *,
    scale: float,
) -> OraclePlane:
    points = _surface_polygon_xyz(joint.region, scale)
    if len(points) < 3:
        raise ValueError("SourceJoint region must contain at least three points")
    normal = _newell_normal(points)
    if normal is None:
        raise ValueError("SourceJoint region is degenerate")
    origin = np.asarray(points[0], dtype=np.float64)
    offset = float(np.dot(normal, origin))
    return OraclePlane(normal=normal, offset=offset, origin=origin)


def _deduplicate_planes(
    planes: Sequence[OraclePlane],
    tolerance: float,
) -> tuple[OraclePlane, ...]:
    unique: list[OraclePlane] = []
    for plane in planes:
        candidate_normal = np.asarray(plane.normal, dtype=np.float64)
        candidate_normal_norm = float(np.linalg.norm(candidate_normal))
        if candidate_normal_norm <= tolerance:
            continue
        candidate_normal /= candidate_normal_norm
        candidate_offset = float(np.dot(candidate_normal, plane.origin))
        duplicate = False
        for existing in unique:
            existing_normal = np.asarray(existing.normal, dtype=np.float64)
            existing_normal_norm = float(np.linalg.norm(existing_normal))
            if existing_normal_norm <= tolerance:
                continue
            existing_normal /= existing_normal_norm
            dot = abs(float(np.dot(candidate_normal, existing_normal)))
            existing_offset = float(
                np.dot(existing_normal, existing.origin)
            )
            same_offset = abs(candidate_offset - existing_offset) <= tolerance
            opposite_offset = abs(candidate_offset + existing_offset) <= tolerance
            if dot >= 1.0 - tolerance and (same_offset or opposite_offset):
                duplicate = True
                break
        if not duplicate:
            unique.append(
                OraclePlane(
                    normal=candidate_normal,
                    offset=candidate_offset,
                    origin=plane.origin,
                )
            )
    return tuple(unique)


def _satisfied(
    point: np.ndarray,
    plane: OraclePlane,
    tolerance: float,
) -> bool:
    return float(np.dot(plane.normal, point) - plane.offset) <= tolerance


def _enumerate_vertices(
    halfspaces: Sequence[OraclePlane],
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    points: list[np.ndarray] = []
    count = len(halfspaces)
    if count < 3:
        return ()
    matrix = np.empty((3, 3), dtype=np.float64)
    rhs = np.empty(3, dtype=np.float64)
    for first in range(count):
        matrix[0] = halfspaces[first].normal
        rhs[0] = halfspaces[first].offset
        for second in range(first + 1, count):
            matrix[1] = halfspaces[second].normal
            rhs[1] = halfspaces[second].offset
            for third in range(second + 1, count):
                matrix[2] = halfspaces[third].normal
                rhs[2] = halfspaces[third].offset
                try:
                    determinant = float(np.linalg.det(matrix))
                except np.linalg.LinAlgError:
                    continue
                if abs(determinant) <= tolerance:
                    continue
                try:
                    point = np.linalg.solve(matrix, rhs)
                except np.linalg.LinAlgError:
                    continue
                if not np.all(np.isfinite(point)):
                    continue
                if all(
                    float(np.dot(plane.normal, point) - plane.offset)
                    <= tolerance
                    for plane in halfspaces
                ):
                    points.append(np.asarray(point, dtype=np.float64))
    return _deduplicate_points(points, tolerance)


def _plane_basis(normal: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    normal = np.asarray(normal, dtype=np.float64)
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm <= 1e-15:
        raise ValueError("Plane normal must be non-zero")
    normal = normal / normal_norm
    candidates = (
        np.asarray((1.0, 0.0, 0.0), dtype=np.float64),
        np.asarray((0.0, 1.0, 0.0), dtype=np.float64),
        np.asarray((0.0, 0.0, 1.0), dtype=np.float64),
    )
    reference = max(
        candidates,
        key=lambda candidate: float(np.linalg.norm(np.cross(candidate, normal))),
    )
    u = reference - float(np.dot(reference, normal)) * normal
    u_norm = float(np.linalg.norm(u))
    if u_norm <= 1e-15:
        raise ValueError("Could not construct plane basis")
    u /= u_norm
    v = np.cross(normal, u)
    v /= np.linalg.norm(v)
    return u, v, normal


def _facet_planes(
    vertices: Sequence[np.ndarray],
    halfspaces: Sequence[OraclePlane],
    tolerance: float,
) -> tuple[OraclePlane, ...]:
    facets: list[OraclePlane] = []
    count = len(vertices)
    if count < 4:
        return ()
    for first in range(count):
        for second in range(first + 1, count):
            for third in range(second + 1, count):
                a = vertices[first]
                b = vertices[second]
                c = vertices[third]
                normal = np.cross(b - a, c - a)
                normal_norm = float(np.linalg.norm(normal))
                if normal_norm <= tolerance:
                    continue
                normal /= normal_norm
                offset = float(np.dot(normal, a))
                signs = [
                    float(np.dot(normal, point) - offset)
                    for point in vertices
                ]
                if all(sign <= tolerance for sign in signs):
                    facets.append(
                        OraclePlane(
                            normal=normal,
                            offset=offset,
                            origin=a,
                        )
                    )
                elif all(sign >= -tolerance for sign in signs):
                    facets.append(
                        OraclePlane(
                            normal=-normal,
                            offset=-offset,
                            origin=a,
                        )
                    )

    unique: list[OraclePlane] = []
    for facet in facets:
        duplicate = False
        for existing in unique:
            dot = float(np.dot(facet.normal, existing.normal))
            if (
                dot >= 1.0 - tolerance
                and abs(facet.offset - existing.offset) <= tolerance
            ):
                duplicate = True
                break
        if not duplicate:
            unique.append(facet)
    return tuple(unique)


def _polyhedron_volume(
    vertices: Sequence[np.ndarray],
    tolerance: float,
) -> float:
    if len(vertices) < 4:
        return 0.0
    reference = np.mean(np.vstack(vertices), axis=0)
    volume = 0.0
    facets = _facet_planes(vertices, (), tolerance)
    if not facets:
        return 0.0
    for facet in facets:
        u, v, normal = _plane_basis(facet.normal)
        plane_points = [
            np.asarray(point, dtype=np.float64)
            for point in vertices
            if abs(float(np.dot(normal, point) - facet.offset)) <= tolerance
        ]
        plane_points = list(_deduplicate_points(plane_points, tolerance))
        if len(plane_points) < 3:
            continue
        origin = plane_points[0]
        uv_points = [
            (
                float(np.dot(point - origin, u)),
                float(np.dot(point - origin, v)),
            )
            for point in plane_points
        ]
        center_uv = (
            sum(point[0] for point in uv_points) / len(uv_points),
            sum(point[1] for point in uv_points) / len(uv_points),
        )
        uv_points.sort(
            key=lambda point: math.atan2(
                point[1] - center_uv[1],
                point[0] - center_uv[0],
            )
        )
        points_xyz = [
            origin + uv[0] * u + uv[1] * v
            for uv in uv_points
        ]
        for index in range(1, len(points_xyz) - 1):
            first = points_xyz[0]
            second = points_xyz[index]
            third = points_xyz[index + 1]
            volume += abs(
                float(
                    np.dot(
                        first - reference,
                        np.cross(second - reference, third - reference),
                    )
                )
            ) / 6.0
    return abs(float(volume))


def _polyhedron_centroid(
    vertices: Sequence[np.ndarray],
) -> np.ndarray:
    if not vertices:
        raise ValueError("Cannot compute centroid of an empty polyhedron")
    return np.mean(np.vstack(vertices), axis=0)


def _split_halfspace(
    halfspaces: Sequence[OraclePlane],
    plane: OraclePlane,
    *,
    sign: int,
    tolerance: float,
) -> tuple[OraclePlane, ...] | None:
    split_normal = np.asarray(plane.normal, dtype=np.float64)
    split_offset = float(plane.offset)
    if sign > 0:
        split = OraclePlane(
            normal=-split_normal,
            offset=-split_offset,
            origin=plane.origin,
        )
    else:
        split = OraclePlane(
            normal=split_normal,
            offset=split_offset,
            origin=plane.origin,
        )
    candidate = tuple((*halfspaces, split))
    vertices = _enumerate_vertices(candidate, tolerance)
    if len(vertices) < 4:
        return None
    return candidate


def _clip_convex_polygon_2d(
    polygon: Sequence[tuple[float, float]],
    normal: tuple[float, float],
    offset: float,
    tolerance: float,
) -> list[tuple[float, float]]:
    if not polygon:
        return []
    clipped: list[tuple[float, float]] = []
    previous = polygon[-1]
    previous_value = normal[0] * previous[0] + normal[1] * previous[1] - offset
    previous_inside = previous_value <= tolerance
    for current in polygon:
        current_value = normal[0] * current[0] + normal[1] * current[1] - offset
        current_inside = current_value <= tolerance
        if current_inside != previous_inside:
            denominator = previous_value - current_value
            if abs(denominator) <= tolerance:
                intersection = previous
            else:
                parameter = previous_value / denominator
                intersection = (
                    previous[0] + parameter * (current[0] - previous[0]),
                    previous[1] + parameter * (current[1] - previous[1]),
                )
            clipped.append(intersection)
        if current_inside:
            clipped.append(current)
        previous = current
        previous_value = current_value
        previous_inside = current_inside
    return _deduplicate_polygon_2d(clipped, tolerance)


def _deduplicate_polygon_2d(
    polygon: Sequence[tuple[float, float]],
    tolerance: float,
) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for point in polygon:
        if not any(
            abs(point[0] - existing[0]) <= tolerance
            and abs(point[1] - existing[1]) <= tolerance
            for existing in result
        ):
            result.append(point)
    if len(result) >= 2 and (
        abs(result[0][0] - result[-1][0]) <= tolerance
        and abs(result[0][1] - result[-1][1]) <= tolerance
    ):
        result.pop()
    return result


def _polygon_area_2d(
    polygon: Sequence[tuple[float, float]],
) -> float:
    if len(polygon) < 3:
        return 0.0
    area = 0.0
    for index, point in enumerate(polygon):
        following = polygon[(index + 1) % len(polygon)]
        area += point[0] * following[1] - following[0] * point[1]
    return 0.5 * abs(area)


def _signed_polygon_area_2d(
    polygon: Sequence[tuple[float, float]],
) -> float:
    if len(polygon) < 3:
        return 0.0
    area = 0.0
    for index, point in enumerate(polygon):
        following = polygon[(index + 1) % len(polygon)]
        area += point[0] * following[1] - following[0] * point[1]
    return 0.5 * area


def _normalize_polygon_ccw(
    polygon: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    result = list(polygon)
    if _signed_polygon_area_2d(result) < 0.0:
        result.reverse()
    return result


def _polygon_on_plane(
    halfspaces: Sequence[OraclePlane],
    plane: OraclePlane,
    rock_vertices: Sequence[np.ndarray],
    tolerance: float,
) -> list[tuple[float, float]]:
    u, v, normal = _plane_basis(plane.normal)
    plane_origin = np.asarray(plane.origin, dtype=np.float64)
    projected: list[tuple[float, float]] = []
    for point in rock_vertices:
        relative = point - plane_origin
        projected.append(
            (
                float(np.dot(relative, u)),
                float(np.dot(relative, v)),
            )
        )
    if projected:
        u_values = [point[0] for point in projected]
        v_values = [point[1] for point in projected]
        center_u = 0.5 * (min(u_values) + max(u_values))
        center_v = 0.5 * (min(v_values) + max(v_values))
        radius = max(
            max(u_values) - min(u_values),
            max(v_values) - min(v_values),
            1.0,
        ) * 2.0
    else:
        center_u = 0.0
        center_v = 0.0
        radius = 1.0

    polygon = [
        (center_u - radius, center_v - radius),
        (center_u + radius, center_v - radius),
        (center_u + radius, center_v + radius),
        (center_u - radius, center_v + radius),
    ]
    for constraint in halfspaces:
        a = float(np.dot(constraint.normal, u))
        b = float(np.dot(constraint.normal, v))
        c = float(
            constraint.offset
            - np.dot(constraint.normal, plane_origin)
        )
        polygon = _clip_convex_polygon_2d(
            polygon,
            (a, b),
            c,
            tolerance,
        )
        if len(polygon) < 3:
            return []
    return polygon


def _line_segment_plane_intersection(
    first: np.ndarray,
    second: np.ndarray,
    plane: OraclePlane,
    tolerance: float,
) -> np.ndarray | None:
    first_value = float(np.dot(plane.normal, first) - plane.offset)
    second_value = float(np.dot(plane.normal, second) - plane.offset)
    if abs(first_value) <= tolerance:
        return np.asarray(first, dtype=np.float64)
    if abs(second_value) <= tolerance:
        return np.asarray(second, dtype=np.float64)
    if first_value * second_value > tolerance:
        return None
    denominator = first_value - second_value
    if abs(denominator) <= tolerance:
        return None
    parameter = first_value / denominator
    return np.asarray(
        first + parameter * (second - first),
        dtype=np.float64,
    )


def _clip_polygon_by_plane(
    points: Sequence[np.ndarray],
    plane: OraclePlane,
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    if not points:
        return ()
    inside: list[np.ndarray] = []
    previous = np.asarray(points[-1], dtype=np.float64)
    previous_value = float(np.dot(plane.normal, previous) - plane.offset)
    previous_inside = previous_value <= tolerance
    for current in points:
        current = np.asarray(current, dtype=np.float64)
        current_value = float(np.dot(plane.normal, current) - plane.offset)
        current_inside = current_value <= tolerance
        if current_inside != previous_inside:
            intersection = _line_segment_plane_intersection(
                previous,
                current,
                plane,
                tolerance,
            )
            if intersection is not None:
                inside.append(intersection)
        if current_inside:
            inside.append(current)
        previous = current
        previous_value = current_value
        previous_inside = current_inside
    return tuple(_deduplicate_points(inside, tolerance))


def _joint_polygon_in_plane(
    joint: SourceJoint,
    plane: OraclePlane,
    *,
    scale: float,
    tolerance: float,
) -> list[tuple[float, float]]:
    points = _surface_polygon_xyz(joint.region, scale)
    if len(points) < 3:
        return []
    joint_plane = _joint_plane(joint, scale=scale)
    coplanar = all(
        abs(float(np.dot(plane.normal, point) - plane.offset)) <= tolerance
        for point in points
    )
    if coplanar:
        intersection = points
    else:
        normal_dot = abs(float(np.dot(joint_plane.normal, plane.normal)))
        if normal_dot >= 1.0 - tolerance:
            return []
        intersection = _clip_polygon_by_plane(points, plane, tolerance)
        if len(intersection) < 3:
            return []

    u, v, _normal = _plane_basis(plane.normal)
    origin = np.asarray(plane.origin, dtype=np.float64)
    polygon = [
        (
            float(np.dot(np.asarray(point, dtype=np.float64) - origin, u)),
            float(np.dot(np.asarray(point, dtype=np.float64) - origin, v)),
        )
        for point in intersection
    ]
    polygon = _deduplicate_polygon_2d(polygon, tolerance)
    return polygon if len(polygon) >= 3 else []


def _segments_intersect_x(
    a0: tuple[float, float],
    a1: tuple[float, float],
    b0: tuple[float, float],
    b1: tuple[float, float],
    tolerance: float,
) -> list[float]:
    r_x = a1[0] - a0[0]
    r_y = a1[1] - a0[1]
    s_x = b1[0] - b0[0]
    s_y = b1[1] - b0[1]
    cross = r_x * s_y - r_y * s_x
    if abs(cross) <= tolerance:
        return []
    qpx = b0[0] - a0[0]
    qpy = b0[1] - a0[1]
    t = (qpx * s_y - qpy * s_x) / cross
    u = (qpx * r_y - qpy * r_x) / cross
    if -tolerance <= t <= 1.0 + tolerance and -tolerance <= u <= 1.0 + tolerance:
        x = a0[0] + t * r_x
        return [x]
    return []


def _x_events(
    polygons: Sequence[Sequence[tuple[float, float]]],
    tolerance: float,
) -> list[float]:
    events: list[float] = []
    for polygon in polygons:
        for point in polygon:
            events.append(float(point[0]))
    for first_index, first in enumerate(polygons):
        for second in polygons[first_index + 1 :]:
            for first_edge_index, first_point in enumerate(first):
                first_next = first[(first_edge_index + 1) % len(first)]
                for second_edge_index, second_point in enumerate(second):
                    second_next = second[
                        (second_edge_index + 1) % len(second)
                    ]
                    events.extend(
                        _segments_intersect_x(
                            first_point,
                            first_next,
                            second_point,
                            second_next,
                            tolerance,
                        )
                    )
    result: list[float] = []
    for event in sorted(events):
        if not result or abs(event - result[-1]) > tolerance:
            result.append(event)
    return result


def _vertical_polygon_interval(
    polygon: Sequence[tuple[float, float]],
    x: float,
    tolerance: float,
) -> tuple[float, float] | None:
    y_values: list[float] = []
    for index, point in enumerate(polygon):
        following = polygon[(index + 1) % len(polygon)]
        if abs(following[0] - point[0]) <= tolerance:
            if abs(point[0] - x) <= tolerance:
                y_values.append(point[1])
                y_values.append(following[1])
            continue
        low = min(point[0], following[0])
        high = max(point[0], following[0])
        if low - tolerance <= x <= high + tolerance:
            parameter = (x - point[0]) / (following[0] - point[0])
            y_values.append(
                point[1] + parameter * (following[1] - point[1])
            )
    if len(y_values) < 2:
        return None
    return min(y_values), max(y_values)


def _vertical_union_area(
    polygons: Sequence[Sequence[tuple[float, float]]],
    tolerance: float,
) -> float:
    if not polygons:
        return 0.0
    events = _x_events(polygons, tolerance)
    if len(events) < 2:
        return 0.0
    area = 0.0
    for left, right in zip(events, events[1:]):
        width = right - left
        if width <= tolerance:
            continue
        mid = 0.5 * (left + right)
        intervals: list[tuple[float, float]] = []
        for polygon in polygons:
            interval = _vertical_polygon_interval(
                polygon,
                mid,
                tolerance,
            )
            if interval is not None:
                intervals.append(interval)
        if not intervals:
            continue
        intervals.sort(key=lambda item: item[0])
        merged: list[tuple[float, float]] = []
        for low, high in intervals:
            if not merged or low > merged[-1][1] + tolerance:
                merged.append((low, high))
            else:
                merged[-1] = (
                    merged[-1][0],
                    max(merged[-1][1], high),
                )
        area += width * sum(
            high - low
            for low, high in merged
        )
    return abs(float(area))


class _UnionFind:
    def __init__(self, count: int) -> None:
        self._parent = list(range(count))
        self._rank = [0] * count

    def find(self, item: int) -> int:
        if self._parent[item] != item:
            self._parent[item] = self.find(self._parent[item])
        return self._parent[item]

    def union(self, first: int, second: int) -> None:
        first_root = self.find(first)
        second_root = self.find(second)
        if first_root == second_root:
            return
        if self._rank[first_root] < self._rank[second_root]:
            first_root, second_root = second_root, first_root
        self._parent[second_root] = first_root
        if self._rank[first_root] == self._rank[second_root]:
            self._rank[first_root] += 1

    def groups(self) -> tuple[tuple[int, ...], ...]:
        grouped: dict[int, list[int]] = {}
        for item in range(len(self._parent)):
            root = self.find(item)
            grouped.setdefault(root, []).append(item)
        return tuple(
            tuple(sorted(items))
            for _root, items in sorted(
                grouped.items(),
                key=lambda entry: min(entry[1]),
            )
        )


def _opposite_shared_plane(
    first: Sequence[OraclePlane],
    second: Sequence[OraclePlane],
    tolerance: float,
) -> OraclePlane | None:
    matches: list[OraclePlane] = []
    for first_plane in first:
        for second_plane in second:
            first_normal = np.asarray(first_plane.normal, dtype=np.float64)
            second_normal = np.asarray(second_plane.normal, dtype=np.float64)
            first_normal_norm = float(np.linalg.norm(first_normal))
            second_normal_norm = float(np.linalg.norm(second_normal))
            if first_normal_norm <= tolerance or second_normal_norm <= tolerance:
                continue
            first_normal /= first_normal_norm
            second_normal /= second_normal_norm
            if (
                float(np.dot(first_normal, second_normal)) <= -1.0 + tolerance
                and abs(first_plane.offset + second_plane.offset) <= tolerance
            ):
                matches.append(
                    OraclePlane(
                        normal=first_normal,
                        offset=first_plane.offset,
                        origin=first_plane.origin,
                    )
                )
    if not matches:
        return None
    return matches[0]


def _shared_plane_coverage(
    first_halfspaces: Sequence[OraclePlane],
    second_halfspaces: Sequence[OraclePlane],
    plane: OraclePlane,
    rock_vertices: Sequence[np.ndarray],
    joints: Sequence[SourceJoint],
    *,
    scale: float,
    tolerance: float,
    area_tolerance: float,
) -> tuple[float, float, bool]:
    first_polygon = _polygon_on_plane(
        first_halfspaces,
        plane,
        rock_vertices,
        tolerance,
    )
    first_polygon = _normalize_polygon_ccw(first_polygon)
    if _polygon_area_2d(first_polygon) <= area_tolerance:
        return 0.0, 0.0, False

    opposite_plane = OraclePlane(
        normal=-np.asarray(plane.normal, dtype=np.float64),
        offset=-plane.offset,
        origin=plane.origin,
    )
    second_polygon_3d_basis = _polygon_on_plane(
        second_halfspaces,
        plane,
        rock_vertices,
        tolerance,
    )
    second_polygon = _normalize_polygon_ccw(second_polygon_3d_basis)
    if _polygon_area_2d(second_polygon) <= area_tolerance:
        return 0.0, 0.0, False

    shared_polygon: list[tuple[float, float]] = list(first_polygon)
    for index in range(len(second_polygon)):
        following = second_polygon[(index + 1) % len(second_polygon)]
        normal_x = following[1] - second_polygon[index][1]
        normal_y = second_polygon[index][0] - following[0]
        offset = (
            normal_x * second_polygon[index][0]
            + normal_y * second_polygon[index][1]
        )
        shared_polygon = _clip_convex_polygon_2d(
            shared_polygon,
            (normal_x, normal_y),
            offset,
            tolerance,
        )
        if len(shared_polygon) < 3:
            return 0.0, 0.0, False
    shared_polygon = _normalize_polygon_ccw(shared_polygon)
    shared_area = _polygon_area_2d(shared_polygon)
    if shared_area <= area_tolerance:
        return 0.0, shared_area, False
    del opposite_plane

    covered_polygons: list[list[tuple[float, float]]] = []
    for joint in joints:
        joint_polygon = _joint_polygon_in_plane(
            joint,
            plane,
            scale=scale,
            tolerance=tolerance,
        )
        if len(joint_polygon) < 3:
            continue
        joint_polygon = _normalize_polygon_ccw(joint_polygon)
        clipped_by_shared: list[tuple[float, float]] = list(joint_polygon)
        for index in range(len(shared_polygon)):
            following = shared_polygon[(index + 1) % len(shared_polygon)]
            normal_x = following[1] - shared_polygon[index][1]
            normal_y = shared_polygon[index][0] - following[0]
            offset = (
                normal_x * shared_polygon[index][0]
                + normal_y * shared_polygon[index][1]
            )
            clipped_by_shared = _clip_convex_polygon_2d(
                clipped_by_shared,
                (normal_x, normal_y),
                offset,
                tolerance,
            )
            if len(clipped_by_shared) < 3:
                break
        if len(clipped_by_shared) >= 3:
            covered_polygons.append(clipped_by_shared)

    covered_area = _vertical_union_area(covered_polygons, tolerance)
    coverage_tolerance = max(area_tolerance, tolerance * max(1.0, shared_area))
    covered = covered_area + coverage_tolerance >= shared_area
    return covered_area, shared_area, covered


def _subtract_excavation(
    bsp_cells: Sequence[Sequence[OraclePlane]],
    excavation_planes: Sequence[OraclePlane],
    rock_vertices: Sequence[np.ndarray],
    *,
    tolerance: float,
) -> tuple[tuple[OraclePlane, ...], ...]:
    if not excavation_planes:
        return tuple(tuple(cell) for cell in bsp_cells)

    residual: list[tuple[OraclePlane, ...]] = []
    for bsp_cell in bsp_cells:
        pending = [tuple(bsp_cell)]
        for excavation_plane in excavation_planes:
            outside_pending: list[tuple[OraclePlane, ...]] = []
            inside_pending: list[tuple[OraclePlane, ...]] = []
            for cell in pending:
                outside = _split_halfspace(
                    cell,
                    excavation_plane,
                    sign=1,
                    tolerance=tolerance,
                )
                inside = _split_halfspace(
                    cell,
                    excavation_plane,
                    sign=-1,
                    tolerance=tolerance,
                )
                if outside is not None:
                    outside_pending.append(outside)
                if inside is not None:
                    inside_pending.append(inside)
            residual.extend(outside_pending)
            pending = inside_pending
            if not pending:
                break
    residual_deduplicated: list[tuple[OraclePlane, ...]] = []
    seen_keys: set[tuple[tuple[float, float, float, float], ...]] = set()
    for candidate in residual:
        keyed = sorted(
            (
                (
                    round(float(item.normal[0]), 12),
                    round(float(item.normal[1]), 12),
                    round(float(item.normal[2]), 12),
                    round(float(item.offset), 12),
                ),
                item,
            )
            for item in candidate
        )
        key = tuple(item_key for item_key, _ in keyed)
        if key not in seen_keys:
            seen_keys.add(key)
            residual_deduplicated.append(tuple(item for _, item in keyed))
    del rock_vertices
    return tuple(residual_deduplicated)


def compute_reference_oracle(
    solid: SourceSolid,
    joints: Sequence[SourceJoint],
    *,
    excavation_solid: SourceSolid | None = None,
    length_unit: str = "m",
    tolerance: float = 1e-9,
) -> ReferenceOracleResult:
    """Build a finite-fracture reference partition independently of P0-P4 checks."""
    if not isinstance(solid, SourceSolid):
        raise ValueError("solid must be a SourceSolid")
    scale = _scale_for_length_unit(length_unit)
    position_tolerance = max(abs(tolerance), 1e-12) * scale
    area_tolerance = position_tolerance * position_tolerance

    rock_halfspaces = _solid_halfspaces(
        solid,
        scale=scale,
        tolerance=position_tolerance,
    )
    rock_vertices = _enumerate_vertices(
        rock_halfspaces,
        position_tolerance,
    )
    if len(rock_vertices) < 4:
        raise ValueError("SourceSolid must define a bounded convex polyhedron")

    joint_planes: list[OraclePlane] = []
    for joint in joints:
        joint_planes.append(
            _joint_plane(
                joint,
                scale=scale,
            )
        )
    joint_planes = list(
        _deduplicate_planes(joint_planes, position_tolerance)
    )

    bsp_cells: list[tuple[OraclePlane, ...]] = [rock_halfspaces]
    for joint_plane in joint_planes:
        next_cells: list[tuple[OraclePlane, ...]] = []
        for cell in bsp_cells:
            positive = _split_halfspace(
                cell,
                joint_plane,
                sign=1,
                tolerance=position_tolerance,
            )
            negative = _split_halfspace(
                cell,
                joint_plane,
                sign=-1,
                tolerance=position_tolerance,
            )
            if positive is not None:
                next_cells.append(positive)
            if negative is not None:
                next_cells.append(negative)
        bsp_cells = next_cells

    if excavation_solid is not None:
        excavation_planes = _solid_halfspaces(
            excavation_solid,
            scale=scale,
            tolerance=position_tolerance,
        )
        excavation_planes = tuple(
            OraclePlane(
                normal=plane.normal,
                offset=plane.offset,
                origin=plane.origin,
            )
            for plane in excavation_planes
        )
        residual_cells = _subtract_excavation(
            bsp_cells,
            excavation_planes,
            rock_vertices,
            tolerance=position_tolerance,
        )
    else:
        residual_cells = tuple(tuple(cell) for cell in bsp_cells)

    union_find = _UnionFind(len(residual_cells))
    retained_walls = 0
    for first in range(len(residual_cells)):
        first_vertices = _enumerate_vertices(
            residual_cells[first],
            position_tolerance,
        )
        if len(first_vertices) < 4:
            continue
        for second in range(first + 1, len(residual_cells)):
            second_vertices = _enumerate_vertices(
                residual_cells[second],
                position_tolerance,
            )
            if len(second_vertices) < 4:
                continue
            shared_plane = _opposite_shared_plane(
                residual_cells[first],
                residual_cells[second],
                position_tolerance,
            )
            if shared_plane is None:
                continue
            _covered_area, shared_area, covered = _shared_plane_coverage(
                residual_cells[first],
                residual_cells[second],
                shared_plane,
                rock_vertices,
                joints,
                scale=scale,
                tolerance=position_tolerance,
                area_tolerance=area_tolerance,
            )
            if shared_area <= area_tolerance:
                continue
            if covered:
                retained_walls += 1
                continue
            union_find.union(first, second)

    groups = union_find.groups()
    volumes: list[float] = []
    for group in groups:
        group_volume = 0.0
        for cell_index in group:
            vertices = _enumerate_vertices(
                residual_cells[cell_index],
                position_tolerance,
            )
            if len(vertices) < 4:
                continue
            volume_m = _polyhedron_volume(
                vertices,
                position_tolerance,
            )
            group_volume += volume_m
        if group_volume > area_tolerance:
            volumes.append(group_volume)

    volumes.sort()
    block_volumes_m3 = tuple(
        float(volume)
        for volume in volumes
    )
    total_volume_m3 = float(sum(block_volumes_m3))
    return ReferenceOracleResult(
        expected_block_count=len(block_volumes_m3),
        block_volumes_m3=block_volumes_m3,
        total_volume_m3=total_volume_m3,
        merged_groups=groups,
        bsp_cell_count=len(bsp_cells),
        residual_cell_count=len(residual_cells),
        retained_separating_wall_count=retained_walls,
    )


def _active_halfspaces(
    halfspaces: Sequence[OraclePlane],
    vertices: Sequence[np.ndarray],
    tolerance: float,
) -> tuple[OraclePlane, ...]:
    verts = np.vstack(vertices)
    active: list[OraclePlane] = []
    for plane in halfspaces:
        residuals = np.abs(verts @ plane.normal - plane.offset)
        if int(np.sum(residuals <= max(tolerance, 1e-7))) >= 3:
            active.append(plane)
    return tuple(active)


def build_infinite_joint_candidate_system(
    working,
    *,
    tolerance: float = 1e-9,
    volume_tolerance: float = 1e-12,
):
    """Partition working rock mass by infinite joint planes into a CandidateBlockSystem."""
    from rockblocks.domain.enums import BoundaryRole
    from rockblocks.excavation.carving import (
        ChunkFace,
        PolyhedronChunk,
        _build_candidate_system,
    )

    pos_tol = max(abs(tolerance), 1e-12)
    exterior_surfaces = [
        surf
        for surf in working.surfaces
        if BoundaryRole.ORIGINAL_EXTERIOR in surf.boundary_roles
    ]
    joint_surfaces = [
        surf
        for surf in working.surfaces
        if BoundaryRole.ORIGINAL_EXTERIOR not in surf.boundary_roles
    ]
    if not exterior_surfaces:
        raise ValueError("WorkingModel has no ORIGINAL_EXTERIOR surfaces")

    all_ext_pts = np.vstack(
        [
            np.asarray(
                _surface_polygon_xyz(surf.region, 1.0),
                dtype=np.float64,
            )
            for surf in exterior_surfaces
        ]
    )
    rock_centroid = np.mean(all_ext_pts, axis=0)

    surface_entries: list[tuple[OraclePlane, object]] = []
    rock_halfspaces: list[OraclePlane] = []
    for surf in exterior_surfaces:
        pts = _surface_polygon_xyz(surf.region, 1.0)
        plane = _boundary_plane(pts, rock_centroid)
        if plane is None:
            continue
        if not any(
            float(np.dot(plane.normal, ex.normal)) >= 1.0 - pos_tol
            and abs(plane.offset - ex.offset) <= pos_tol
            for ex in rock_halfspaces
        ):
            rock_halfspaces.append(plane)
        surface_entries.append((plane, surf))

    joint_planes: list[OraclePlane] = []
    for surf in joint_surfaces:
        normal = np.asarray(surf.region.frame.basis_xyz[:, 2], dtype=np.float64)
        normal = normal / float(np.linalg.norm(normal))
        origin = np.asarray(surf.region.frame.origin_xyz, dtype=np.float64)
        plane = OraclePlane(
            normal=normal,
            offset=float(np.dot(normal, origin)),
            origin=origin,
        )
        surface_entries.append((plane, surf))
        if not any(
            abs(float(np.dot(plane.normal, ex.normal))) >= 1.0 - pos_tol
            and abs(
                float(np.dot(plane.normal, origin - ex.origin))
            ) <= pos_tol
            for ex in joint_planes
        ):
            joint_planes.append(plane)

    rock_verts = _enumerate_vertices(rock_halfspaces, pos_tol)
    if len(rock_verts) < 4:
        raise ValueError("Exterior surfaces do not bound a valid convex domain")

    cells: list[tuple[tuple[OraclePlane, ...], tuple[np.ndarray, ...]]] = [
        (_active_halfspaces(rock_halfspaces, rock_verts, pos_tol), rock_verts)
    ]

    for jp in joint_planes:
        next_cells: list[tuple[tuple[OraclePlane, ...], tuple[np.ndarray, ...]]] = []
        for halfspaces, verts in cells:
            verts_arr = np.vstack(verts)
            d = verts_arr @ jp.normal - jp.offset
            if bool(np.all(d >= -pos_tol)):
                next_cells.append((halfspaces, verts))
                continue
            if bool(np.all(d <= pos_tol)):
                next_cells.append((halfspaces, verts))
                continue
            for sign in (1, -1):
                split = (
                    OraclePlane(normal=-jp.normal, offset=-jp.offset, origin=jp.origin)
                    if sign > 0
                    else jp
                )
                cand = tuple((*halfspaces, split))
                cand_verts = _enumerate_vertices(cand, pos_tol)
                if len(cand_verts) >= 4:
                    vol = _polyhedron_volume(cand_verts, pos_tol)
                    if vol > volume_tolerance:
                        next_cells.append(
                            (_active_halfspaces(cand, cand_verts, pos_tol), cand_verts)
                        )
        cells = next_cells

    def _surface_key(plane: OraclePlane) -> tuple[float, float, float, float]:
        n = plane.normal
        # canonicalize sign so opposite normals of same plane share key if needed
        return (round(float(n[0]), 9), round(float(n[1]), 9), round(float(n[2]), 9), round(float(plane.offset), 9))

    surf_by_plane: dict[tuple[float, float, float, float], object] = {}
    for plane, surf in surface_entries:
        surf_by_plane.setdefault(_surface_key(plane), surf)
        opp = OraclePlane(normal=-plane.normal, offset=-plane.offset, origin=plane.origin)
        surf_by_plane.setdefault(_surface_key(opp), surf)

    import math

    def _facet_polygon_xyz(
        cell_verts: tuple[np.ndarray, ...],
        facet: OraclePlane,
    ) -> tuple[np.ndarray, ...]:
        on_plane = [
            pt
            for pt in cell_verts
            if abs(float(np.dot(pt, facet.normal) - facet.offset)) <= max(pos_tol, 1e-7)
        ]
        if len(on_plane) < 3:
            return ()
        u, v, _ = _plane_basis(facet.normal)
        origin = np.mean(np.vstack(on_plane), axis=0)
        ordered = sorted(
            on_plane,
            key=lambda pt: math.atan2(
                float(np.dot(pt - origin, v)),
                float(np.dot(pt - origin, u)),
            ),
        )
        return tuple(np.asarray(pt, dtype=np.float64) for pt in ordered)

    outer_groups: list[tuple[PolyhedronChunk, ...]] = []
    for halfspaces, verts in cells:
        chunk_faces: list[ChunkFace] = []
        for facet in halfspaces:
            poly = _facet_polygon_xyz(verts, facet)
            if len(poly) < 3:
                continue
            matched = surf_by_plane.get(_surface_key(facet))
            if matched is None:
                continue
            chunk_faces.append(
                ChunkFace(
                    points=poly,
                    source_ids=tuple(matched.source.source_ids),
                    parent_object_refs=tuple(matched.source.parent_object_refs),
                    support_surface_id=int(matched.surface_id),
                )
            )
        if len(chunk_faces) >= 4:
            outer_groups.append((PolyhedronChunk(faces=tuple(chunk_faces)),))

    return _build_candidate_system(
        tuple(outer_groups),
        tuple(() for _ in outer_groups),
        model_revision=working.model_revision,
        tolerance=pos_tol,
        canonicalize_axis_aligned=False,
    )


ReferenceOracle = compute_reference_oracle
