"""Immutable source model types."""

from dataclasses import dataclass
from types import MappingProxyType
from typing import Mapping

from rockblocks.domain.geometry import PolygonRegion, SurfaceRegion
from rockblocks.domain.ids import SourceId


@dataclass(frozen=True, slots=True)
class SourceJoint:
    source_id: SourceId
    region: SurfaceRegion
    property_ref: str | None = None


@dataclass(frozen=True, slots=True)
class SourceBoundaryFace:
    source_id: SourceId
    region: PolygonRegion


@dataclass(frozen=True, slots=True)
class SourceSolid:
    boundary_faces: tuple[SourceBoundaryFace, ...]


@dataclass(frozen=True, slots=True)
class SourceModel:
    solid: SourceSolid
    joints: tuple[SourceJoint, ...]
    length_unit: str
    metadata: Mapping[str, str]

    def __post_init__(self) -> None:
        if self.length_unit not in {"m", "mm", "cm"}:
            raise ValueError(f"Unsupported length unit: {self.length_unit}")
        object.__setattr__(
            self,
            "metadata",
            MappingProxyType(dict(self.metadata)),
        )
