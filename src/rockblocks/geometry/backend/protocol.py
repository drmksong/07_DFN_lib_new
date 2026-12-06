"""Geometry backend protocol."""

from typing import Protocol

import numpy as np

from rockblocks.application.config import Capabilities
from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem, Shell
from rockblocks.domain.enums import PlaneRelation
from rockblocks.domain.geometry import (
    GeometryMeasure,
    Plane,
    SurfaceRegion,
)
from rockblocks.domain.intersections import (
    IntersectionEvent,
    IntersectionTrace,
    SurfaceClipResult,
    SurfaceIntersectionSet,
)
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement, FaceUse
from rockblocks.domain.working import CuttingSurface


class GeometryBackend(Protocol):
    @property
    def name(self) -> str:
        ...

    @property
    def version(self) -> str:
        ...

    @property
    def capabilities(self) -> Capabilities:
        ...

    def classify_planes(
        self,
        first: Plane,
        second: Plane,
    ) -> OperationResult[PlaneRelation]:
        ...

    def intersect_surface_pair(
        self,
        first: CuttingSurface,
        second: CuttingSurface,
        *,
        model_revision: str,
    ) -> OperationResult[SurfaceIntersectionSet]:
        ...

    def intersect_traces(
        self,
        first: IntersectionTrace,
        second: IntersectionTrace,
        support: CuttingSurface,
    ) -> OperationResult[tuple[IntersectionEvent, ...]]:
        ...

    def solve_three_planes(
        self,
        planes: tuple[Plane, Plane, Plane],
    ) -> OperationResult[np.ndarray]:
        ...

    def point_in_surface(
        self,
        point_xyz: np.ndarray,
        surface: SurfaceRegion,
    ) -> OperationResult[int]:
        ...

    def measure_shell(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
    ) -> OperationResult[GeometryMeasure]:
        ...

    def point_in_block(
        self,
        point_xyz: np.ndarray,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[int]:
        ...

    def clip_surface_to_block(
        self,
        surface: SurfaceRegion,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[SurfaceClipResult]:
        ...
