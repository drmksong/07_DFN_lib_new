"""Polygonization helpers for analytic source shapes."""

import json
import math
from numbers import Integral, Real

import numpy as np

from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import GeometryRef
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceBoundaryFace, SourceSolid


def _positive_finite(name: str, value: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, Real)
        or not math.isfinite(value)
        or value <= 0.0
    ):
        raise ValueError(f"{name} must be finite and positive")
    return float(value)


def _validated_segments(segments: int) -> int:
    if (
        isinstance(segments, bool)
        or not isinstance(segments, Integral)
        or segments < 3
    ):
        raise ValueError("segments must be an integer of at least 3")
    return int(segments)


def _polygon_region(
    frame: LocalFrame,
    outer_loop_uv: np.ndarray,
    *,
    shape: str,
    shape_parameters: dict[str, float | int],
) -> PolygonRegion:
    history = {
        "schema": "rockblocks.polygonized-shape.v1",
        "shape": shape,
        **shape_parameters,
    }
    geometry_ref = GeometryRef(
        "shape-history:"
        + json.dumps(history, sort_keys=True, separators=(",", ":"), allow_nan=False)
    )
    return PolygonRegion(
        frame=frame,
        outer_loop_uv=outer_loop_uv,
        geometry_ref=geometry_ref,
    )


def circle_to_polygon_region(
    frame: LocalFrame,
    radius_m: float,
    segments: int,
) -> PolygonRegion:
    """Approximate a circle centered at ``frame.origin_xyz`` with a CCW polygon."""
    radius = _positive_finite("radius_m", radius_m)
    count = _validated_segments(segments)
    angles = 2.0 * math.pi * np.arange(count, dtype=np.float64) / count
    outer_loop_uv = np.column_stack((radius * np.cos(angles), radius * np.sin(angles)))
    return _polygon_region(
        frame,
        outer_loop_uv,
        shape="circle",
        shape_parameters={"radius_m": radius, "segments": count},
    )


def ellipse_to_polygon_region(
    frame: LocalFrame,
    semi_major_m: float,
    semi_minor_m: float,
    segments: int,
) -> PolygonRegion:
    """Approximate an ellipse centered at the frame origin, major axis along U."""
    major = _positive_finite("semi_major_m", semi_major_m)
    minor = _positive_finite("semi_minor_m", semi_minor_m)
    if major < minor:
        raise ValueError("semi_major_m must be greater than or equal to semi_minor_m")
    count = _validated_segments(segments)
    angles = 2.0 * math.pi * np.arange(count, dtype=np.float64) / count
    outer_loop_uv = np.column_stack(
        (major * np.cos(angles), minor * np.sin(angles))
    )
    return _polygon_region(
        frame,
        outer_loop_uv,
        shape="ellipse",
        shape_parameters={
            "semi_major_m": major,
            "semi_minor_m": minor,
            "segments": count,
        },
    )


def rectangle_to_polygon_region(
    frame: LocalFrame,
    width_m: float,
    height_m: float,
) -> PolygonRegion:
    """Create a centered CCW rectangle aligned with the frame U and V axes."""
    width = _positive_finite("width_m", width_m)
    height = _positive_finite("height_m", height_m)
    half_width = width / 2.0
    half_height = height / 2.0
    outer_loop_uv = np.array(
        (
            (-half_width, -half_height),
            (half_width, -half_height),
            (half_width, half_height),
            (-half_width, half_height),
        ),
        dtype=np.float64,
    )
    return _polygon_region(
        frame,
        outer_loop_uv,
        shape="rectangle",
        shape_parameters={"width_m": width, "height_m": height},
    )


def _resolve_alias(
    primary_name: str,
    primary: object,
    aliases: tuple[tuple[str, object], ...],
) -> object:
    provided = [(name, value) for name, value in ((primary_name, primary), *aliases) if value is not None]
    if not provided:
        return None
    first_name, first_value = provided[0]
    for name, value in provided[1:]:
        if isinstance(first_value, np.ndarray) or isinstance(value, np.ndarray):
            if not isinstance(first_value, np.ndarray) or not isinstance(value, np.ndarray):
                raise ValueError(f"{primary_name} and {name} must specify the same value")
            if not np.array_equal(first_value, value):
                raise ValueError(f"{primary_name} and {name} must specify the same value")
        elif value != first_value:
            raise ValueError(f"{primary_name} and {name} must specify the same value")
    return first_value


def _finite_value(name: str, value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError(f"{name} must be a finite number")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def _signed_area_2d(loop: np.ndarray) -> float:
    x = loop[:, 0]
    y = loop[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _profile_segments_intersect(first: np.ndarray, second: np.ndarray) -> bool:
    epsilon = 1e-12

    def orient(a: np.ndarray, b: np.ndarray, c: np.ndarray) -> float:
        return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))

    a0, a1 = first
    b0, b1 = second
    if (
        max(a0[0], a1[0]) + epsilon < min(b0[0], b1[0])
        or max(b0[0], b1[0]) + epsilon < min(a0[0], a1[0])
        or max(a0[1], a1[1]) + epsilon < min(b0[1], b1[1])
        or max(b0[1], b1[1]) + epsilon < min(a0[1], a1[1])
    ):
        return False
    o1, o2 = orient(a0, a1, b0), orient(a0, a1, b1)
    o3, o4 = orient(b0, b1, a0), orient(b0, b1, a1)
    proper = ((o1 > epsilon and o2 < -epsilon) or (o1 < -epsilon and o2 > epsilon)) and (
        (o3 > epsilon and o4 < -epsilon) or (o3 < -epsilon and o4 > epsilon)
    )
    if proper:
        return True
    return (
        abs(o1) <= epsilon
        and float(np.dot(b0 - a0, a1 - a0)) >= -epsilon
        and float(np.dot(b0 - a1, a1 - a0)) <= epsilon
    ) or (
        abs(o2) <= epsilon
        and float(np.dot(b1 - a0, a1 - a0)) >= -epsilon
        and float(np.dot(b1 - a1, a1 - a0)) <= epsilon
    )


def _validate_profile_loop(profile: np.ndarray) -> np.ndarray:
    loop = np.asarray(profile, dtype=np.float64)
    if loop.ndim != 2 or loop.shape[1] != 2 or loop.shape[0] < 3:
        raise ValueError("Tunnel 2D profile must contain at least three (x, z) points")
    if not np.all(np.isfinite(loop)):
        raise ValueError("Tunnel 2D profile must contain finite coordinates")
    if any(
        float(np.linalg.norm(loop[index] - loop[(index + 1) % len(loop)])) <= 1e-12
        for index in range(len(loop))
    ):
        raise ValueError("Tunnel 2D profile contains a degenerate edge")
    signed_area = _signed_area_2d(loop)
    if abs(signed_area) <= 1e-14:
        raise ValueError("Tunnel 2D profile has zero area")
    for index in range(len(loop)):
        for other in range(index + 1, len(loop)):
            if other in (index, (index - 1) % len(loop), (index + 1) % len(loop)):
                continue
            if index == (other - 1) % len(loop):
                continue
            if _profile_segments_intersect(
                np.asarray((loop[index], loop[(index + 1) % len(loop)]), dtype=np.float64),
                np.asarray((loop[other], loop[(other + 1) % len(loop)]), dtype=np.float64),
            ):
                raise ValueError("Tunnel 2D profile has a self-intersection")
    if signed_area < 0.0:
        loop = loop[::-1].copy()
    loop.setflags(write=False)
    return loop


def _axis_and_profile_frame(
    axis: str | tuple[float, float, float] | np.ndarray,
    axis_angle_deg: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    angle = _finite_value("axis_angle_deg", axis_angle_deg)
    if isinstance(axis, str):
        name = axis.strip().lower()
        if name in {"x", "+x"}:
            axis_vec = np.array((1.0, 0.0, 0.0), dtype=np.float64)
        elif name in {"y", "+y"}:
            axis_vec = np.array((0.0, 1.0, 0.0), dtype=np.float64)
        elif name in {"z", "+z"}:
            axis_vec = np.array((0.0, 0.0, 1.0), dtype=np.float64)
        else:
            raise ValueError("axis must be 'x', 'y', 'z', or a three-component vector")
    else:
        axis_vec = np.asarray(axis, dtype=np.float64)
        if axis_vec.shape != (3,) or not np.all(np.isfinite(axis_vec)):
            raise ValueError("axis must be 'x', 'y', 'z', or a three-component finite vector")
    axis_norm = float(np.linalg.norm(axis_vec))
    if axis_norm <= 1e-15:
        raise ValueError("axis must be non-zero")
    axis_unit = axis_vec / axis_norm

    if isinstance(axis, str):
        name = axis.strip().lower()
        if name in {"x", "+x"}:
            u_ref = np.array((0.0, 1.0, 0.0), dtype=np.float64)
            v_ref = np.array((0.0, 0.0, 1.0), dtype=np.float64)
        elif name in {"y", "+y"}:
            u_ref = np.array((1.0, 0.0, 0.0), dtype=np.float64)
            v_ref = np.array((0.0, 0.0, -1.0), dtype=np.float64)
        else:
            u_ref = np.array((1.0, 0.0, 0.0), dtype=np.float64)
            v_ref = np.array((0.0, 1.0, 0.0), dtype=np.float64)
    else:
        candidates = (
            np.array((1.0, 0.0, 0.0), dtype=np.float64),
            np.array((0.0, 1.0, 0.0), dtype=np.float64),
            np.array((0.0, 0.0, 1.0), dtype=np.float64),
        )
        u_ref = max(
            (candidate - float(np.dot(candidate, axis_unit)) * axis_unit for candidate in candidates),
            key=lambda candidate: float(np.linalg.norm(candidate)),
        )
        u_ref /= np.linalg.norm(u_ref)
        v_ref = np.cross(axis_unit, u_ref)

    radians = math.radians(angle)
    cosine = math.cos(radians)
    sine = math.sin(radians)
    u_unit = cosine * u_ref + sine * v_ref
    v_unit = -sine * u_ref + cosine * v_ref
    u_unit /= np.linalg.norm(u_unit)
    v_unit /= np.linalg.norm(v_unit)
    if float(np.dot(np.cross(u_unit, v_unit), axis_unit)) < 0.0:
        v_unit = -v_unit
    return u_unit, v_unit, axis_unit


def _tunnel_face(
    points_xyz: np.ndarray,
    normal_hint: np.ndarray,
    source_id: str,
) -> SourceBoundaryFace:
    points = np.asarray(points_xyz, dtype=np.float64)
    if not np.all(np.isfinite(points)) or points.shape != (len(points), 3):
        raise ValueError("Tunnel face points must be finite 3D coordinates")
    if len(points) < 3:
        raise ValueError("Tunnel face must contain at least three points")

    newell_normal = np.sum(
        np.cross(points, np.roll(points, -1, axis=0)),
        axis=0,
    )
    normal_norm = float(np.linalg.norm(newell_normal))
    if normal_norm <= 1e-15:
        raise ValueError("Tunnel face is degenerate")
    if float(np.dot(newell_normal, normal_hint)) < 0.0:
        points = points[::-1].copy()

    hint = np.asarray(normal_hint, dtype=np.float64)
    hint /= np.linalg.norm(hint)
    u = points[1] - points[0]
    u = u - float(np.dot(u, hint)) * hint
    u_norm = float(np.linalg.norm(u))
    if u_norm <= 1e-15:
        raise ValueError("Could not construct a tunnel face frame")
    u /= u_norm
    v = np.cross(hint, u)
    v_norm = float(np.linalg.norm(v))
    if v_norm <= 1e-15:
        raise ValueError("Could not construct a tunnel face frame")
    v /= v_norm
    basis = np.column_stack((u, v, hint)).astype(np.float64, copy=True)
    basis.setflags(write=False)
    origin = np.asarray(points[0], dtype=np.float64).copy()
    origin.setflags(write=False)
    outer_uv = (points - origin) @ basis[:, :2]
    outer_uv.setflags(write=False)
    frame = LocalFrame(origin_xyz=origin, basis_xyz=basis)
    return SourceBoundaryFace(
        source_id=SourceId(source_id),
        region=PolygonRegion(frame=frame, outer_loop_uv=outer_uv),
    )


def tunnel_profile_to_solid(
    tunnel_polygon_xz_m: np.ndarray | None = None,
    *,
    polygon_2d_m: np.ndarray | None = None,
    tunnel_polygon_xz: np.ndarray | None = None,
    polygon_xz_m: np.ndarray | None = None,
    profile_xz_m: np.ndarray | None = None,
    radius: float | None = None,
    radius_m: float | None = None,
    n_sides: int | None = None,
    segments: int | None = None,
    length: float | None = None,
    length_m: float | None = None,
    tunnel_length_m: float | None = None,
    axis: str | tuple[float, float, float] | np.ndarray = "z",
    axis_angle_deg: float = 0.0,
    center: tuple[float, float, float] = (0.0, 0.0, 0.0),
    center_xyz: tuple[float, float, float] | None = None,
    center_x: float | None = None,
    center_y: float | None = None,
    center_z: float | None = None,
) -> SourceSolid:
    """Create a closed, outward SourceSolid for a tunnel profile in meters."""
    profile_value = _resolve_alias(
        "tunnel_polygon_xz_m",
        tunnel_polygon_xz_m,
        (
            ("polygon_2d_m", polygon_2d_m),
            ("tunnel_polygon_xz", tunnel_polygon_xz),
            ("polygon_xz_m", polygon_xz_m),
            ("profile_xz_m", profile_xz_m),
        ),
    )
    radius_value = _resolve_alias(
        "radius",
        radius,
        (("radius_m", radius_m),),
    )
    length_value = _resolve_alias(
        "length",
        length,
        (
            ("length_m", length_m),
            ("tunnel_length_m", tunnel_length_m),
        ),
    )
    sides_value = _resolve_alias(
        "n_sides",
        n_sides,
        (("segments", segments),),
    )

    if profile_value is not None and radius_value is not None:
        raise ValueError("Specify either a tunnel polygon or radius, not both")
    if profile_value is None and radius_value is None:
        raise ValueError("A tunnel polygon or radius must be provided")
    if length_value is None:
        raise ValueError("length must be provided")
    length_result = _finite_value("length", length_value)
    if length_result <= 0.0:
        raise ValueError("length must be finite and positive")

    if profile_value is not None:
        profile = _validate_profile_loop(np.asarray(profile_value, dtype=np.float64))
    else:
        radius_result = _finite_value("radius", radius_value)
        if radius_result <= 0.0:
            raise ValueError("radius must be finite and positive")
        if sides_value is None:
            raise ValueError("n_sides must be provided for a circular tunnel")
        if isinstance(sides_value, bool) or not isinstance(sides_value, Integral):
            raise ValueError("n_sides must be an integer of at least 3")
        count = int(sides_value)
        if count < 3:
            raise ValueError("n_sides must be an integer of at least 3")
        angles = 2.0 * math.pi * np.arange(count, dtype=np.float64) / count
        profile = np.column_stack(
            (radius_result * np.cos(angles), radius_result * np.sin(angles))
        )
        profile.setflags(write=False)

    center_value = center_xyz if center_xyz is not None else center
    center_array = np.asarray(center_value, dtype=np.float64)
    if center_array.shape != (3,) or not np.all(np.isfinite(center_array)):
        raise ValueError("center must contain three finite coordinates")
    if center_x is not None:
        center_array[0] = _finite_value("center_x", center_x)
    if center_y is not None:
        center_array[1] = _finite_value("center_y", center_y)
    if center_z is not None:
        center_array[2] = _finite_value("center_z", center_z)
    center_array.setflags(write=False)

    u_unit, v_unit, axis_unit = _axis_and_profile_frame(axis, axis_angle_deg)
    half_length = length_result / 2.0
    minus_center = center_array - half_length * axis_unit
    plus_center = center_array + half_length * axis_unit
    minus_profile = np.asarray(
        [
            minus_center + point[0] * u_unit + point[1] * v_unit
            for point in profile
        ],
        dtype=np.float64,
    )
    plus_profile = np.asarray(
        [
            plus_center + point[0] * u_unit + point[1] * v_unit
            for point in profile
        ],
        dtype=np.float64,
    )

    faces: list[SourceBoundaryFace] = [
        _tunnel_face(
            minus_profile[::-1].copy(),
            -axis_unit,
            "TUNNEL_END_MINUS",
        ),
        _tunnel_face(
            plus_profile,
            axis_unit,
            "TUNNEL_END_PLUS",
        ),
    ]
    for index in range(len(profile)):
        next_index = (index + 1) % len(profile)
        side_points = np.asarray(
            (
                minus_profile[index],
                minus_profile[next_index],
                plus_profile[next_index],
                plus_profile[index],
            ),
            dtype=np.float64,
        )
        edge_uv = profile[next_index] - profile[index]
        outward_uv = np.array((edge_uv[1], -edge_uv[0]), dtype=np.float64)
        outward_uv /= np.linalg.norm(outward_uv)
        outward_hint = outward_uv[0] * u_unit + outward_uv[1] * v_unit
        faces.append(
            _tunnel_face(
                side_points,
                outward_hint,
                f"TUNNEL_SIDE_{index:03d}",
            )
        )
    return SourceSolid(boundary_faces=tuple(faces))
