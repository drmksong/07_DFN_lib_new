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
from rockblocks.geometry.backend.mlx_ops import batch_aabb_overlap_pairs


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
            dot_signed = float(np.dot(candidate_normal, existing_normal))
            existing_offset = float(
                np.dot(existing_normal, existing.origin)
            )
            same_offset = abs(candidate_offset - existing_offset) <= tolerance
            opposite_offset = abs(candidate_offset + existing_offset) <= tolerance
            if dot_signed >= 1.0 - tolerance and same_offset:
                duplicate = True
                break
            if dot_signed <= -(1.0 - tolerance) and opposite_offset:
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
    if not coplanar:
        return []
    intersection = points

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
    bsp_entries = _bsp_split_cells(
        bsp_cells,
        joint_planes,
        tolerance=position_tolerance,
        volume_tolerance=0.0,
        initial_vertices=(rock_vertices,),
    )
    bsp_cells = [entry[0] for entry in bsp_entries]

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
    cell_vertices: dict[int, tuple[np.ndarray, ...]] = {}
    cell_aabbs: dict[int, tuple[np.ndarray, np.ndarray]] = {}
    cell_volumes: dict[int, float] = {}
    eligible_indices: list[int] = []
    for cell_index, residual_cell in enumerate(residual_cells):
        vertices = _enumerate_vertices(
            residual_cell,
            position_tolerance,
        )
        if len(vertices) < 4:
            continue
        cell_vertices[cell_index] = vertices
        vertices_array = np.vstack(vertices)
        cell_aabbs[cell_index] = (
            np.min(vertices_array, axis=0),
            np.max(vertices_array, axis=0),
        )
        cell_volumes[cell_index] = _polyhedron_volume(
            vertices,
            position_tolerance,
        )
        eligible_indices.append(cell_index)

    aabb_mins: list[np.ndarray] = []
    aabb_maxs: list[np.ndarray] = []
    for cell_index in eligible_indices:
        minimum, maximum = cell_aabbs[cell_index]
        aabb_mins.append(minimum)
        aabb_maxs.append(maximum)

    aabb_pairs: set[tuple[int, int]] = set()
    if eligible_indices:
        broad_pairs = batch_aabb_overlap_pairs(
            np.vstack(aabb_mins),
            np.vstack(aabb_maxs),
            margin=max(1e-4, position_tolerance),
        )
        for broad_first, broad_second in broad_pairs:
            aabb_pairs.add(
                (
                    eligible_indices[broad_first],
                    eligible_indices[broad_second],
                )
            )

    plane_buckets: dict[tuple[float, float, float, float], set[int]] = {}
    for cell_index in eligible_indices:
        for plane in residual_cells[cell_index]:
            normal = np.asarray(plane.normal, dtype=np.float64)
            normal_norm = float(np.linalg.norm(normal))
            if normal_norm <= position_tolerance:
                continue
            normal = normal / normal_norm
            key = (
                round(float(normal[0]), 8),
                round(float(normal[1]), 8),
                round(float(normal[2]), 8),
                round(float(plane.offset), 8),
            )
            plane_buckets.setdefault(key, set()).add(cell_index)

    adjacent_pairs: set[tuple[int, int]] = set()
    for first in eligible_indices:
        for plane in residual_cells[first]:
            normal = np.asarray(plane.normal, dtype=np.float64)
            normal_norm = float(np.linalg.norm(normal))
            if normal_norm <= position_tolerance:
                continue
            normal = normal / normal_norm
            opposite_key = (
                round(float(-normal[0]), 8),
                round(float(-normal[1]), 8),
                round(float(-normal[2]), 8),
                round(float(-plane.offset), 8),
            )
            for second in plane_buckets.get(opposite_key, set()):
                if first == second:
                    continue
                pair = (min(first, second), max(first, second))
                if pair in aabb_pairs:
                    adjacent_pairs.add(pair)

    for first, second in sorted(adjacent_pairs):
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
            if cell_index not in cell_volumes:
                continue
            group_volume += cell_volumes[cell_index]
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


def _bsp_split_cells(
    initial_cells: Sequence[Sequence[OraclePlane]],
    split_planes: Sequence[OraclePlane],
    *,
    tolerance: float,
    volume_tolerance: float = 0.0,
    initial_vertices: Sequence[Sequence[np.ndarray]] | None = None,
) -> tuple[tuple[tuple[OraclePlane, ...], tuple[np.ndarray, ...]], ...]:
    """Split convex cells with a vertex-distance filter and active-plane pruning."""
    cells: list[tuple[tuple[OraclePlane, ...], tuple[np.ndarray, ...]]] = []
    for initial_index, initial_cell in enumerate(initial_cells):
        initial_halfspaces = tuple(initial_cell)
        if initial_vertices is None:
            initial_vertices_tuple = _enumerate_vertices(
                initial_halfspaces,
                tolerance,
            )
        else:
            if initial_index >= len(initial_vertices):
                initial_vertices_tuple = ()
            else:
                initial_vertices_tuple = tuple(initial_vertices[initial_index])
        initial_vertices_tuple = tuple(initial_vertices_tuple)
        if len(initial_vertices_tuple) >= 4:
            cells.append(
                (
                    _active_halfspaces(
                        initial_halfspaces,
                        initial_vertices_tuple,
                        tolerance,
                    ),
                    initial_vertices_tuple,
                )
            )

    for split_plane in split_planes:
        next_cells: list[
            tuple[tuple[OraclePlane, ...], tuple[np.ndarray, ...]]
        ] = []
        for halfspaces, vertices in cells:
            vertices_array = np.vstack(vertices)
            distances = vertices_array @ split_plane.normal - split_plane.offset
            if bool(np.all(distances >= -tolerance)):
                next_cells.append((halfspaces, vertices))
                continue
            if bool(np.all(distances <= tolerance)):
                next_cells.append((halfspaces, vertices))
                continue
            for sign in (1, -1):
                split = (
                    OraclePlane(
                        normal=-split_plane.normal,
                        offset=-split_plane.offset,
                        origin=split_plane.origin,
                    )
                    if sign > 0
                    else split_plane
                )
                candidate = tuple((*halfspaces, split))
                candidate_vertices = _enumerate_vertices(candidate, tolerance)
                if len(candidate_vertices) < 4:
                    continue
                if volume_tolerance > 0.0:
                    volume = _polyhedron_volume(candidate_vertices, tolerance)
                    if volume <= volume_tolerance:
                        continue
                next_cells.append(
                    (
                        _active_halfspaces(
                            candidate,
                            candidate_vertices,
                            tolerance,
                        ),
                        candidate_vertices,
                    )
                )
        cells = next_cells
    return tuple(cells)


def _canonical_plane_key(
    normal: np.ndarray,
    offset: float,
) -> tuple[tuple[float, float, float], float]:
    normal_array = np.asarray(normal, dtype=np.float64)
    normal_norm = float(np.linalg.norm(normal_array))
    if normal_norm <= 1e-15:
        return ((0.0, 0.0, 0.0), 0.0)
    normal_array = normal_array / normal_norm
    forward = tuple(round(float(value), 12) for value in normal_array)
    reverse = tuple(round(float(-value), 12) for value in normal_array)
    if forward <= reverse:
        return (forward, round(float(offset), 12))
    return (reverse, round(float(-offset), 12))


def _point_key(
    point: np.ndarray,
    tolerance: float,
) -> tuple[float, float, float]:
    digits = max(6, min(12, int(abs(round(-math.log10(max(tolerance, 1e-12)))))))
    return tuple(
        round(float(value), digits)
        for value in np.asarray(point, dtype=np.float64)
    )


def _facet_polygon_points(
    vertices: Sequence[np.ndarray],
    facet: OraclePlane,
    tolerance: float,
) -> tuple[np.ndarray, ...]:
    on_plane = [
        np.asarray(point, dtype=np.float64)
        for point in vertices
        if abs(float(np.dot(point, facet.normal) - facet.offset))
        <= max(tolerance, 1e-7)
    ]
    on_plane = list(_deduplicate_points(on_plane, tolerance))
    if len(on_plane) < 3:
        return ()
    u, v, _ = _plane_basis(facet.normal)
    origin = np.mean(np.vstack(on_plane), axis=0)
    uv_points = [
        (
            float(np.dot(point - origin, u)),
            float(np.dot(point - origin, v)),
        )
        for point in on_plane
    ]
    center = (
        sum(value[0] for value in uv_points) / len(uv_points),
        sum(value[1] for value in uv_points) / len(uv_points),
    )
    uv_points.sort(
        key=lambda value: math.atan2(
            value[1] - center[1],
            value[0] - center[0],
        )
    )
    result: list[np.ndarray] = []
    for uv in uv_points:
        point = origin + uv[0] * u + uv[1] * v
        result.append(np.asarray(point, dtype=np.float64))
    return tuple(_deduplicate_points(result, tolerance))


def _plane_matches(
    first: OraclePlane,
    second: OraclePlane,
    tolerance: float,
) -> bool:
    first_normal = np.asarray(first.normal, dtype=np.float64)
    second_normal = np.asarray(second.normal, dtype=np.float64)
    first_norm = float(np.linalg.norm(first_normal))
    second_norm = float(np.linalg.norm(second_normal))
    if first_norm <= tolerance or second_norm <= tolerance:
        return False
    first_normal /= first_norm
    second_normal /= second_norm
    dot = float(np.dot(first_normal, second_normal))
    if dot >= 1.0 - tolerance:
        return abs(float(first.offset - second.offset)) <= tolerance
    if dot <= -1.0 + tolerance:
        return abs(float(first.offset + second.offset)) <= tolerance
    return False


def _point_in_polygon_2d(
    point: tuple[float, float],
    polygon: Sequence[tuple[float, float]],
) -> bool:
    inside = False
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        if (
            (first[1] > point[1]) != (second[1] > point[1])
            and point[0]
            < (second[0] - first[0])
            * (point[1] - first[1])
            / (second[1] - first[1])
            + first[0]
        ):
            inside = not inside
    return inside


def _convex_overlap_area_2d(
    first: Sequence[tuple[float, float]],
    second: Sequence[tuple[float, float]],
    tolerance: float,
) -> float:
    if len(first) < 3 or len(second) < 3:
        return 0.0
    first_ccw = _normalize_polygon_ccw(list(first))
    second_ccw = _normalize_polygon_ccw(list(second))
    clipped = list(first_ccw)
    for index in range(len(second_ccw)):
        following = second_ccw[(index + 1) % len(second_ccw)]
        current = second_ccw[index]
        normal_x = following[1] - current[1]
        normal_y = current[0] - following[0]
        offset = normal_x * current[0] + normal_y * current[1]
        clipped = _clip_convex_polygon_2d(
            clipped,
            (normal_x, normal_y),
            offset,
            tolerance,
        )
        if len(clipped) < 3:
            return 0.0
    return _polygon_area_2d(clipped)


def _exact_edge_match_2d(
    first: Sequence[tuple[float, float]],
    second: Sequence[tuple[float, float]],
    tolerance: float,
) -> bool:
    for first_index, first_start in enumerate(first):
        first_end = first[(first_index + 1) % len(first)]
        first_delta = (
            first_end[0] - first_start[0],
            first_end[1] - first_start[1],
        )
        first_length = math.hypot(first_delta[0], first_delta[1])
        if first_length <= tolerance:
            continue
        for second_index, second_start in enumerate(second):
            second_end = second[(second_index + 1) % len(second)]
            second_delta = (
                second_end[0] - second_start[0],
                second_end[1] - second_start[1],
            )
            second_length = math.hypot(second_delta[0], second_delta[1])
            if second_length <= tolerance:
                continue
            if abs(first_length - second_length) > tolerance:
                continue
            cross_a = (
                (second_start[0] - first_start[0]) * first_delta[1]
                - (second_start[1] - first_start[1]) * first_delta[0]
            )
            cross_b = (
                (second_end[0] - first_start[0]) * first_delta[1]
                - (second_end[1] - first_start[1]) * first_delta[0]
            )
            if (
                abs(cross_a) > tolerance * first_length
                or abs(cross_b) > tolerance * first_length
            ):
                continue
            endpoint_forward = (
                math.hypot(
                    second_start[0] - first_start[0],
                    second_start[1] - first_start[1],
                )
                <= tolerance
                and math.hypot(
                    second_end[0] - first_end[0],
                    second_end[1] - first_end[1],
                )
                <= tolerance
            )
            endpoint_reverse = (
                math.hypot(
                    second_start[0] - first_end[0],
                    second_start[1] - first_end[1],
                )
                <= tolerance
                and math.hypot(
                    second_end[0] - first_start[0],
                    second_end[1] - first_start[1],
                )
                <= tolerance
            )
            if endpoint_forward or endpoint_reverse:
                return True
    return False


def _edge_canceled_loops(
    polygons: Sequence[Sequence[np.ndarray]],
    plane_origin: np.ndarray,
    u_axis: np.ndarray,
    v_axis: np.ndarray,
    tolerance: float,
) -> list[list[np.ndarray]]:
    directed_counts: dict[
        tuple[tuple[float, float], tuple[float, float]],
        int,
    ] = {}
    xyz_by_uv: dict[tuple[float, float], np.ndarray] = {}

    digits = max(6, min(12, int(abs(round(-math.log10(max(tolerance, 1e-12)))))))

    def uv_key(point: np.ndarray) -> tuple[float, float]:
        relative = np.asarray(point, dtype=np.float64) - plane_origin
        uv = (
            round(float(np.dot(relative, u_axis)), digits),
            round(float(np.dot(relative, v_axis)), digits),
        )
        xyz_by_uv[uv] = (
            plane_origin + uv[0] * u_axis + uv[1] * v_axis
        )
        return uv

    for polygon in polygons:
        if len(polygon) < 3:
            continue
        uv_polygon = [uv_key(point) for point in polygon]
        uv_polygon = _deduplicate_polygon_2d(uv_polygon, tolerance)
        if len(uv_polygon) < 3:
            continue
        for index, start in enumerate(uv_polygon):
            end = uv_polygon[(index + 1) % len(uv_polygon)]
            edge = (start, end)
            directed_counts[edge] = directed_counts.get(edge, 0) + 1

    remaining_edges: dict[
        tuple[tuple[float, float], tuple[float, float]],
        int,
    ] = {}
    for edge, count in directed_counts.items():
        start, end = edge
        reverse_count = directed_counts.get((end, start), 0)
        remaining = max(count - reverse_count, 0)
        if remaining > 0:
            remaining_edges[(start, end)] = remaining

    adjacency: dict[
        tuple[float, float],
        list[tuple[float, float]],
    ] = {}
    for edge, count in remaining_edges.items():
        for _ in range(count):
            adjacency.setdefault(edge[0], []).append(edge[1])

    loops: list[list[np.ndarray]] = []
    while True:
        start = next(
            (
                point
                for point, following_points in adjacency.items()
                if following_points
            ),
            None,
        )
        if start is None:
            break
        following = adjacency[start].pop(0)
        loop_uv = [start, following]
        current = following
        while current != start:
            candidates = adjacency.get(current, [])
            if not candidates:
                break
            next_point = candidates.pop(0)
            loop_uv.append(next_point)
            current = next_point
        if loop_uv[-1] != start:
            continue
        if len(loop_uv) >= 4:
            loop_uv.pop()
        if len(loop_uv) >= 3:
            loops.append(
                [
                    xyz_by_uv.get(
                        uv,
                        np.asarray(
                            plane_origin + uv[0] * u_axis + uv[1] * v_axis,
                            dtype=np.float64,
                        ),
                    )
                    for uv in loop_uv
                ]
            )

    return loops


def build_merged_finite_candidate_system(
    working,
    *,
    tolerance: float = 1e-9,
    volume_tolerance: float = 1e-12,
):
    """Merge finite-joint BSP cells and extract outer/cavity CandidateBlockSystem shells."""
    from rockblocks.domain.enums import BoundaryRole
    from rockblocks.domain.source import SourceJoint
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
            _plane_matches(plane, existing, pos_tol)
            for existing in rock_halfspaces
        ):
            rock_halfspaces.append(plane)
        surface_entries.append((plane, surf))

    joint_planes: list[OraclePlane] = []
    finite_joints: list[SourceJoint] = []
    for surf in joint_surfaces:
        normal = np.asarray(surf.region.frame.basis_xyz[:, 2], dtype=np.float64)
        normal_norm = float(np.linalg.norm(normal))
        if normal_norm <= pos_tol:
            continue
        normal = normal / normal_norm
        origin = np.asarray(surf.region.frame.origin_xyz, dtype=np.float64)
        plane = OraclePlane(
            normal=normal,
            offset=float(np.dot(normal, origin)),
            origin=origin,
        )
        surface_entries.append((plane, surf))
        finite_source_id = (
            surf.source.source_ids[0]
            if surf.source.source_ids
            else f"working-joint-{int(surf.surface_id)}"
        )
        finite_joints.append(
            SourceJoint(
                source_id=finite_source_id,
                region=surf.region,
            )
        )
        if not any(
            abs(float(np.dot(plane.normal, existing.normal))) >= 1.0 - pos_tol
            and abs(
                float(np.dot(plane.normal, origin - existing.origin))
            ) <= pos_tol
            for existing in joint_planes
        ):
            joint_planes.append(plane)

    rock_vertices = _enumerate_vertices(rock_halfspaces, pos_tol)
    if len(rock_vertices) < 4:
        raise ValueError("Exterior surfaces do not bound a valid convex domain")

    bsp_entries = _bsp_split_cells(
        (tuple(rock_halfspaces),),
        joint_planes,
        tolerance=pos_tol,
        volume_tolerance=volume_tolerance,
        initial_vertices=(rock_vertices,),
    )
    cells = [entry[0] for entry in bsp_entries]
    cell_vertices = [entry[1] for entry in bsp_entries]

    union_find = _UnionFind(len(cells))
    cell_aabbs: list[tuple[np.ndarray, np.ndarray] | None] = []
    eligible_indices: list[int] = []
    for cell_index, vertices in enumerate(cell_vertices):
        if len(vertices) < 4:
            cell_aabbs.append(None)
            continue
        vertices_array = np.vstack(vertices)
        minimum = np.min(vertices_array, axis=0)
        maximum = np.max(vertices_array, axis=0)
        cell_aabbs.append((minimum, maximum))
        eligible_indices.append(cell_index)

    if eligible_indices:
        aabb_mins = np.vstack(
            [cell_aabbs[index][0] for index in eligible_indices]
        )
        aabb_maxs = np.vstack(
            [cell_aabbs[index][1] for index in eligible_indices]
        )
        broad_pairs = batch_aabb_overlap_pairs(
            aabb_mins,
            aabb_maxs,
            margin=max(1e-4, pos_tol),
        )
        aabb_pairs = {
            (
                eligible_indices[first],
                eligible_indices[second],
            )
            for first, second in broad_pairs
        }
    else:
        aabb_pairs = set()

    plane_buckets: dict[
        tuple[float, float, float, float],
        set[int],
    ] = {}
    for cell_index in eligible_indices:
        for plane in cells[cell_index]:
            normal = np.asarray(plane.normal, dtype=np.float64)
            normal_norm = float(np.linalg.norm(normal))
            if normal_norm <= pos_tol:
                continue
            normal = normal / normal_norm
            key = (
                round(float(normal[0]), 12),
                round(float(normal[1]), 12),
                round(float(normal[2]), 12),
                round(float(plane.offset), 12),
            )
            plane_buckets.setdefault(key, set()).add(cell_index)

    adjacent_pairs: set[tuple[int, int]] = set()
    for first in eligible_indices:
        for plane in cells[first]:
            normal = np.asarray(plane.normal, dtype=np.float64)
            normal_norm = float(np.linalg.norm(normal))
            if normal_norm <= pos_tol:
                continue
            normal = normal / normal_norm
            opposite_key = (
                round(float(-normal[0]), 12),
                round(float(-normal[1]), 12),
                round(float(-normal[2]), 12),
                round(float(-plane.offset), 12),
            )
            for second in plane_buckets.get(opposite_key, set()):
                if first == second:
                    continue
                pair = (min(first, second), max(first, second))
                if pair in aabb_pairs:
                    adjacent_pairs.add(pair)

    area_tolerance = pos_tol * pos_tol
    for first, second in sorted(adjacent_pairs):
        shared_plane = _opposite_shared_plane(
            cells[first],
            cells[second],
            pos_tol,
        )
        if shared_plane is None:
            continue
        _covered_area, shared_area, covered = _shared_plane_coverage(
            cells[first],
            cells[second],
            shared_plane,
            rock_vertices,
            finite_joints,
            scale=1.0,
            tolerance=pos_tol,
            area_tolerance=area_tolerance,
        )
        del _covered_area
        if shared_area > area_tolerance and not covered:
            union_find.union(first, second)

    def _match_surface(facet: OraclePlane) -> object | None:
        for plane, surf in surface_entries:
            if _plane_matches(facet, plane, pos_tol):
                return surf
        return None

    def _facet_edge_keys(polygon: Sequence[np.ndarray]) -> set[tuple]:
        edge_keys: set[tuple] = set()
        polygon_keys = [_point_key(point, pos_tol) for point in polygon]
        for index, start in enumerate(polygon_keys):
            end = polygon_keys[(index + 1) % len(polygon_keys)]
            edge_keys.add(
                (
                    tuple(start),
                    tuple(end),
                )
                if tuple(start) <= tuple(end)
                else (
                    tuple(end),
                    tuple(start),
                )
            )
        return edge_keys

    global_face_roots: dict[
        tuple[object, object],
        set[int],
    ] = {}
    for group in union_find.groups():
        group_root = union_find.find(group[0])
        for cell_index in group:
            vertices = cell_vertices[cell_index]
            if len(vertices) < 4:
                continue
            for facet in _facet_planes(vertices, (), pos_tol):
                polygon = _facet_polygon_points(vertices, facet, pos_tol)
                if len(polygon) < 3:
                    continue
                matched = _match_surface(facet)
                support_surface_id = (
                    int(matched.surface_id)
                    if matched is not None
                    else None
                )
                normal_key, offset_key = _canonical_plane_key(
                    facet.normal,
                    facet.offset,
                )
                plane_key = (normal_key, offset_key)
                global_face_roots.setdefault(
                    (support_surface_id, plane_key),
                    set(),
                ).add(group_root)

    outer_groups: list[tuple[PolyhedronChunk, ...]] = []
    cavities_by_group: list[tuple[PolyhedronChunk, ...]] = []
    for group in union_find.groups():
        face_records: list[dict[str, object]] = []
        for cell_index in group:
            vertices = cell_vertices[cell_index]
            if len(vertices) < 4:
                continue
            facets = _facet_planes(vertices, (), pos_tol)
            for facet in facets:
                polygon = _facet_polygon_points(vertices, facet, pos_tol)
                if len(polygon) < 3:
                    continue
                matched = _match_surface(facet)
                if matched is None:
                    support_surface_id = None
                    source_ids = ()
                    parent_object_refs = ()
                else:
                    support_surface_id = int(matched.surface_id)
                    source_ids = tuple(matched.source.source_ids)
                    parent_object_refs = tuple(
                        matched.source.parent_object_refs
                    )
                normal_key, offset_key = _canonical_plane_key(
                    facet.normal,
                    facet.offset,
                )
                plane_key = (normal_key, offset_key)
                face_records.append(
                    {
                        "polygon": polygon,
                        "plane": facet,
                        "plane_key": plane_key,
                        "support_surface_id": support_surface_id,
                        "source_ids": source_ids,
                        "parent_object_refs": parent_object_refs,
                    }
                )

        removed_indices: set[int] = set()
        for first_index, first_record in enumerate(face_records):
            if first_index in removed_indices:
                continue
            for second_index in range(first_index + 1, len(face_records)):
                if second_index in removed_indices:
                    continue
                second_record = face_records[second_index]
                if first_record["plane_key"] != second_record["plane_key"]:
                    continue
                first_plane = first_record["plane"]
                second_plane = second_record["plane"]
                normal_dot = float(
                    np.dot(
                        np.asarray(first_plane.normal, dtype=np.float64)
                        / np.linalg.norm(first_plane.normal),
                        np.asarray(second_plane.normal, dtype=np.float64)
                        / np.linalg.norm(second_plane.normal),
                    )
                )
                if normal_dot > -1.0 + pos_tol:
                    continue
                first_polygon = first_record["polygon"]
                second_polygon = second_record["polygon"]
                if _facet_edge_keys(first_polygon) != _facet_edge_keys(
                    second_polygon
                ):
                    continue
                removed_indices.add(first_index)
                removed_indices.add(second_index)
                break

        face_records = [
            record
            for index, record in enumerate(face_records)
            if index not in removed_indices
        ]

        merge_groups: dict[
            tuple[object, object],
            list[dict[str, object]],
        ] = {}
        for record in face_records:
            key = (
                record["support_surface_id"],
                record["plane_key"],
            )
            merge_groups.setdefault(key, []).append(record)

        merged_face_chunks: list[ChunkFace] = []
        for (_support_id, _plane_key), records in merge_groups.items():
            merge_key = (_support_id, _plane_key)
            if len(global_face_roots.get(merge_key, set())) > 1:
                for record in records:
                    polygon_xyz = tuple(
                        np.asarray(point, dtype=np.float64)
                        for point in record["polygon"]
                    )
                    merged_face_chunks.append(
                        ChunkFace(
                            points=polygon_xyz,
                            source_ids=tuple(record["source_ids"]),
                            parent_object_refs=tuple(
                                record["parent_object_refs"]
                            ),
                            inner_loops=(),
                            support_surface_id=(
                                int(record["support_surface_id"])
                                if record["support_surface_id"] is not None
                                else None
                            ),
                        )
                    )
                continue

            first_plane = records[0]["plane"]
            u, v, normal = _plane_basis(first_plane.normal)
            plane_origin = np.asarray(first_plane.origin, dtype=np.float64)

            uv_records: list[
                tuple[dict[str, object], list[tuple[float, float]]]
            ] = []
            for record in records:
                uv_polygon = [
                    (
                        float(np.dot(point - plane_origin, u)),
                        float(np.dot(point - plane_origin, v)),
                    )
                    for point in record["polygon"]
                ]
                uv_records.append((record, uv_polygon))

            merge_union = _UnionFind(len(uv_records))
            for first_index in range(len(uv_records)):
                first_record, first_uv = uv_records[first_index]
                first_normal = np.asarray(
                    first_record["plane"].normal,
                    dtype=np.float64,
                )
                first_normal /= np.linalg.norm(first_normal)
                for second_index in range(first_index + 1, len(uv_records)):
                    second_record, second_uv = uv_records[second_index]
                    second_normal = np.asarray(
                        second_record["plane"].normal,
                        dtype=np.float64,
                    )
                    second_normal /= np.linalg.norm(second_normal)
                    if float(np.dot(first_normal, second_normal)) < 1.0 - pos_tol:
                        continue
                    if (
                        _convex_overlap_area_2d(
                            first_uv,
                            second_uv,
                            pos_tol,
                        )
                        > pos_tol * pos_tol
                    ):
                        continue
                    if _exact_edge_match_2d(
                        first_uv,
                        second_uv,
                        pos_tol,
                    ):
                        merge_union.union(first_index, second_index)

            conformal_components: dict[int, list[int]] = {}
            for record_index in range(len(uv_records)):
                root = merge_union.find(record_index)
                conformal_components.setdefault(root, []).append(record_index)

            for component_indices in conformal_components.values():
                component_records = [
                    uv_records[index][0]
                    for index in component_indices
                ]

                if len(component_records) == 1:
                    record = component_records[0]
                    polygon_xyz = tuple(
                        np.asarray(point, dtype=np.float64)
                        for point in record["polygon"]
                    )
                    merged_face_chunks.append(
                        ChunkFace(
                            points=polygon_xyz,
                            source_ids=tuple(record["source_ids"]),
                            parent_object_refs=tuple(
                                record["parent_object_refs"]
                            ),
                            inner_loops=(),
                            support_surface_id=(
                                int(record["support_surface_id"])
                                if record["support_surface_id"] is not None
                                else None
                            ),
                        )
                    )
                    continue

                polygons = [
                    tuple(record["polygon"])
                    for record in component_records
                ]
                loop_xyz = _edge_canceled_loops(
                    polygons,
                    plane_origin,
                    u,
                    v,
                    pos_tol,
                )
                uv_loops: list[list[tuple[float, float]]] = []
                for loop in loop_xyz:
                    uv_loop = [
                        (
                            float(np.dot(point - plane_origin, u)),
                            float(np.dot(point - plane_origin, v)),
                        )
                        for point in loop
                    ]
                    if len(uv_loop) >= 3:
                        uv_loops.append(uv_loop)

                outer_uv_loops: list[list[tuple[float, float]]] = []
                hole_uv_loops: list[list[tuple[float, float]]] = []
                for uv_loop in uv_loops:
                    signed_area = _signed_polygon_area_2d(uv_loop)
                    if signed_area >= -pos_tol * pos_tol:
                        outer_uv_loops.append(
                            _normalize_polygon_ccw(uv_loop)
                        )
                    else:
                        hole_uv_loops.append(uv_loop)

                if not outer_uv_loops and hole_uv_loops:
                    largest_hole = max(hole_uv_loops, key=_polygon_area_2d)
                    outer_uv_loops = [
                        _normalize_polygon_ccw(largest_hole)
                    ]
                    hole_uv_loops = [
                        loop
                        for loop in hole_uv_loops
                        if loop is not largest_hole
                    ]

                source_ids: list[object] = []
                parent_object_refs: list[str] = []
                for record in component_records:
                    for source_id in record["source_ids"]:
                        if source_id not in source_ids:
                            source_ids.append(source_id)
                    for parent_ref in record["parent_object_refs"]:
                        if parent_ref not in parent_object_refs:
                            parent_object_refs.append(parent_ref)

                for outer_uv in outer_uv_loops:
                    inner_loops: list[tuple[np.ndarray, ...]] = []
                    for hole_uv in hole_uv_loops:
                        if not hole_uv:
                            continue
                        if not _point_in_polygon_2d(hole_uv[0], outer_uv):
                            continue
                        if _signed_polygon_area_2d(hole_uv) > 0.0:
                            hole_uv = list(reversed(hole_uv))
                        inner_loops.append(
                            tuple(
                                np.asarray(
                                    plane_origin
                                    + uv[0] * u
                                    + uv[1] * v,
                                    dtype=np.float64,
                                )
                                for uv in hole_uv
                            )
                        )

                    outer_xyz = tuple(
                        np.asarray(
                            plane_origin + uv[0] * u + uv[1] * v,
                            dtype=np.float64,
                        )
                        for uv in outer_uv
                    )
                    merged_face_chunks.append(
                        ChunkFace(
                            points=outer_xyz,
                            source_ids=tuple(source_ids),
                            parent_object_refs=tuple(parent_object_refs),
                            inner_loops=tuple(inner_loops),
                            support_surface_id=(
                                int(component_records[0]["support_surface_id"])
                                if component_records[0]["support_surface_id"]
                                is not None
                                else None
                            ),
                        )
                    )

        if not merged_face_chunks:
            continue

        component_union = _UnionFind(len(merged_face_chunks))
        point_owner: dict[tuple[float, float, float], int] = {}
        for face_index, face in enumerate(merged_face_chunks):
            face_points = list(face.points)
            for inner_loop in face.inner_loops:
                face_points.extend(inner_loop)
            for point in face_points:
                key = _point_key(point, pos_tol)
                previous = point_owner.get(key)
                if previous is None:
                    point_owner[key] = face_index
                else:
                    component_union.union(face_index, previous)

        component_indices: dict[int, list[int]] = {}
        for face_index in range(len(merged_face_chunks)):
            root = component_union.find(face_index)
            component_indices.setdefault(root, []).append(face_index)

        components: list[PolyhedronChunk] = []
        component_volumes: list[float] = []
        for face_indices in component_indices.values():
            face_points: list[np.ndarray] = []
            chunk_faces: list[ChunkFace] = []
            for face_index in face_indices:
                face = merged_face_chunks[face_index]
                chunk_faces.append(face)
                face_points.extend(face.points)
                for inner_loop in face.inner_loops:
                    face_points.extend(inner_loop)
            if not face_points:
                continue
            points_array = np.vstack(face_points)
            minimum = np.min(points_array, axis=0)
            maximum = np.max(points_array, axis=0)
            bbox_volume = float(
                np.prod(maximum - minimum)
            )
            components.append(
                PolyhedronChunk(faces=tuple(chunk_faces))
            )
            component_volumes.append(bbox_volume)

        if not components:
            continue
        outer_component_index = max(
            range(len(components)),
            key=lambda index: component_volumes[index],
        )
        outer_chunk = components[outer_component_index]
        cavity_chunks = tuple(
            component
            for index, component in enumerate(components)
            if index != outer_component_index
        )
        outer_groups.append((outer_chunk,))
        cavities_by_group.append(cavity_chunks)

    return _build_candidate_system(
        tuple(outer_groups),
        tuple(cavities_by_group),
        model_revision=working.model_revision,
        tolerance=pos_tol,
        cavities_already_inward=True,
        canonicalize_axis_aligned=False,
    )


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

    cells = list(
        _bsp_split_cells(
            (tuple(rock_halfspaces),),
            joint_planes,
            tolerance=pos_tol,
            volume_tolerance=volume_tolerance,
            initial_vertices=(rock_verts,),
        )
    )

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
