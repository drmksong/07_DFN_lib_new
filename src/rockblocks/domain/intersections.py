"""Intersection and clipping result types."""

from dataclasses import dataclass

import numpy as np

from rockblocks.domain.geometry import SurfaceRegion
from rockblocks.domain.ids import GeometryRef, SurfaceId, TraceId
from rockblocks.geometry.arrays import readonly_float_array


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
