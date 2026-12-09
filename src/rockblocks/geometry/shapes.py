"""Polygonization helpers for analytic source shapes."""

import json
import math
from numbers import Integral, Real

import numpy as np

from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import GeometryRef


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
