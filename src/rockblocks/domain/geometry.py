"""Common geometry and measurement types."""

from dataclasses import dataclass

import numpy as np

from rockblocks.domain._arrays import readonly_float_array
from rockblocks.domain.ids import GeometryRef


@dataclass(frozen=True, slots=True)
class Plane:
    origin_xyz: np.ndarray
    unit_normal_xyz: np.ndarray
    geometry_ref: GeometryRef | None = None

    def __post_init__(self) -> None:
        origin = readonly_float_array(self.origin_xyz, expected_shape=(3,))
        normal = readonly_float_array(self.unit_normal_xyz, expected_shape=(3,))
        normal_norm = float(np.linalg.norm(normal))
        if normal_norm == 0.0:
            raise ValueError("Plane normal must be non-zero")
        if abs(normal_norm - 1.0) > 1e-9:
            raise ValueError("Plane normal must be unit length")
        object.__setattr__(self, "origin_xyz", origin)
        object.__setattr__(self, "unit_normal_xyz", normal)


@dataclass(frozen=True, slots=True)
class LocalFrame:
    origin_xyz: np.ndarray
    basis_xyz: np.ndarray

    def __post_init__(self) -> None:
        origin = readonly_float_array(self.origin_xyz, expected_shape=(3,))
        basis = readonly_float_array(self.basis_xyz, expected_shape=(3, 3))
        if not np.allclose(basis.T @ basis, np.eye(3), rtol=1e-9, atol=1e-12):
            raise ValueError("LocalFrame basis must be orthonormal")
        if abs(float(np.linalg.det(basis)) - 1.0) > 1e-9:
            raise ValueError("LocalFrame basis must be right-handed")
        object.__setattr__(self, "origin_xyz", origin)
        object.__setattr__(self, "basis_xyz", basis)


@dataclass(frozen=True, slots=True)
class PolygonRegion:
    frame: LocalFrame
    outer_loop_uv: np.ndarray
    hole_loops_uv: tuple[np.ndarray, ...] = ()
    geometry_ref: GeometryRef | None = None

    def __post_init__(self) -> None:
        outer = readonly_float_array(self.outer_loop_uv, expected_shape=(None, 2))
        if outer.shape[0] < 3:
            raise ValueError("Polygon outer loop must contain at least three points")
        holes = tuple(
            readonly_float_array(loop, expected_shape=(None, 2))
            for loop in self.hole_loops_uv
        )
        for loop in holes:
            if loop.shape[0] < 3:
                raise ValueError("Polygon hole loop must contain at least three points")
        object.__setattr__(self, "outer_loop_uv", outer)
        object.__setattr__(self, "hole_loops_uv", holes)


@dataclass(frozen=True, slots=True)
class EllipseRegion:
    frame: LocalFrame
    semi_major_m: float
    semi_minor_m: float
    geometry_ref: GeometryRef | None = None

    def __post_init__(self) -> None:
        if not np.isfinite(self.semi_major_m) or not np.isfinite(self.semi_minor_m):
            raise ValueError("Ellipse dimensions must be finite")
        if self.semi_major_m < self.semi_minor_m or self.semi_minor_m <= 0.0:
            raise ValueError("Ellipse dimensions are invalid")


SurfaceRegion = PolygonRegion | EllipseRegion


@dataclass(frozen=True, slots=True)
class GeometryMeasure:
    value: float
    unit: str
    method: str
    estimated_abs_error: float | None = None

    def __post_init__(self) -> None:
        if not np.isfinite(self.value):
            raise ValueError("Geometry measure must be finite")
        if self.estimated_abs_error is not None and (
            not np.isfinite(self.estimated_abs_error)
            or self.estimated_abs_error < 0.0
        ):
            raise ValueError(
                "Geometry measure estimated_abs_error must be finite and non-negative"
            )
