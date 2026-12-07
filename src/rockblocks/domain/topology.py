"""Topology data types."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

import numpy as np

from rockblocks.domain._arrays import readonly_float_array
from rockblocks.domain.ids import (
    EdgeId,
    FaceId,
    FaceUseId,
    GeometryRef,
    SurfaceId,
    TraceId,
    VertexId,
)
from rockblocks.domain.provenance import SourceReference


@dataclass(frozen=True, slots=True)
class Vertex:
    vertex_id: VertexId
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
class VertexTable:
    vertices: tuple[Vertex, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class DirectedEdge:
    edge_id: EdgeId
    start_vertex_id: VertexId
    end_vertex_id: VertexId
    reverse_edge_id: EdgeId
    incident_surface_ids: tuple[SurfaceId, ...]

    def __post_init__(self) -> None:
        if self.start_vertex_id == self.end_vertex_id:
            raise ValueError("DirectedEdge start and end vertices must differ")
        if self.edge_id == self.reverse_edge_id:
            raise ValueError("DirectedEdge reverse_edge_id must differ from edge_id")


@dataclass(frozen=True, slots=True)
class EdgeLoop:
    edge_ids: tuple[EdgeId, ...]


@dataclass(frozen=True, slots=True)
class FacePatch:
    face_id: FaceId
    support_surface_ids: tuple[SurfaceId, ...]
    outer_loop: EdgeLoop
    inner_loops: tuple[EdgeLoop, ...]
    source: SourceReference


@dataclass(frozen=True, slots=True)
class FaceUse:
    face_use_id: FaceUseId
    face_id: FaceId
    orientation: int

    def __post_init__(self) -> None:
        if isinstance(self.orientation, bool) or self.orientation not in (-1, 1):
            raise ValueError("FaceUse.orientation must be -1 or 1")


@dataclass(frozen=True, slots=True)
class EdgeNetwork:
    vertices: VertexTable
    edges: tuple[DirectedEdge, ...]
    trace_edge_ids: Mapping[TraceId, tuple[EdgeId, ...]]
    model_revision: str

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "trace_edge_ids",
            MappingProxyType(dict(self.trace_edge_ids)),
        )


@dataclass(frozen=True, slots=True)
class SurfaceEdgeView:
    network: EdgeNetwork
    active_edge_ids_by_surface: Mapping[SurfaceId, tuple[EdgeId, ...]]
    excluded_edge_ids_by_surface: Mapping[SurfaceId, tuple[EdgeId, ...]]

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "active_edge_ids_by_surface",
            MappingProxyType(dict(self.active_edge_ids_by_surface)),
        )
        object.__setattr__(
            self,
            "excluded_edge_ids_by_surface",
            MappingProxyType(dict(self.excluded_edge_ids_by_surface)),
        )


@dataclass(frozen=True, slots=True)
class FaceArrangement:
    network: EdgeNetwork
    faces: tuple[FacePatch, ...]
    model_revision: str
