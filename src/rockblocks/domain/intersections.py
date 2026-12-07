"""Intersection and clipping result types."""

from dataclasses import dataclass

import numpy as np

from rockblocks.domain._arrays import readonly_float_array
from rockblocks.domain.geometry import SurfaceRegion
from rockblocks.domain.ids import GeometryRef, SurfaceId, TraceId


@dataclass(frozen=True, slots=True)
class IntersectionTrace:
    trace_id: TraceId
    start_xyz: np.ndarray
    end_xyz: np.ndarray
    surface_ids: tuple[SurfaceId, ...]
    geometry_ref: GeometryRef | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "start_xyz",
            readonly_float_array(self.start_xyz, expected_shape=(3,)),
        )
        object.__setattr__(
            self,
            "end_xyz",
            readonly_float_array(self.end_xyz, expected_shape=(3,)),
        )


@dataclass(frozen=True, slots=True)
class PointContact:
    xyz: np.ndarray
    surface_ids: tuple[SurfaceId, ...]
    geometry_ref: GeometryRef | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "xyz",
            readonly_float_array(self.xyz, expected_shape=(3,)),
        )


@dataclass(frozen=True, slots=True)
class CoplanarOverlap:
    surface_ids: tuple[SurfaceId, ...]
    region: SurfaceRegion


@dataclass(frozen=True, slots=True)
class SurfaceIntersectionSet:
    traces: tuple[IntersectionTrace, ...]
    point_contacts: tuple[PointContact, ...]
    coplanar_overlaps: tuple[CoplanarOverlap, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class IntersectionEvent:
    xyz: np.ndarray
    incident_surface_ids: tuple[SurfaceId, ...]
    incident_trace_ids: tuple[TraceId, ...]
    geometry_ref: GeometryRef | None = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "xyz",
            readonly_float_array(self.xyz, expected_shape=(3,)),
        )


@dataclass(frozen=True, slots=True)
class TraceNetwork:
    traces: tuple[IntersectionTrace, ...]
    events: tuple[IntersectionEvent, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class SurfaceClipResult:
    area_regions: tuple[SurfaceRegion, ...]
    line_contacts_xyz: tuple[np.ndarray, ...]
    point_contacts_xyz: tuple[np.ndarray, ...]

    def __post_init__(self) -> None:
        lines = tuple(
            readonly_float_array(line, expected_shape=(None, 3))
            for line in self.line_contacts_xyz
        )
        for line in lines:
            if line.shape[0] < 2:
                raise ValueError("Line contact must contain at least two points")
        points = tuple(
            readonly_float_array(point, expected_shape=(3,))
            for point in self.point_contacts_xyz
        )
        object.__setattr__(self, "line_contacts_xyz", lines)
        object.__setattr__(self, "point_contacts_xyz", points)
