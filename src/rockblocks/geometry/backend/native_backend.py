"""Optional native C++ geometry backend stub (unsupported in P0)."""

import numpy as np

from rockblocks.application.config import Capabilities, ToleranceConfig
from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem, Shell
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, PlaneRelation, Severity
from rockblocks.domain.geometry import GeometryMeasure, Plane, SurfaceRegion
from rockblocks.domain.intersections import (
    IntersectionEvent,
    IntersectionTrace,
    SurfaceClipResult,
    SurfaceIntersectionSet,
)
from rockblocks.domain.results import OperationResult
from rockblocks.domain.topology import FaceArrangement
from rockblocks.domain.working import CuttingSurface
from rockblocks.geometry.backend.python_backend import P0_CAPABILITIES


def _unsupported(stage: str) -> OperationResult:
    return OperationResult.stop(
        OperationStatus.UNSUPPORTED,
        diagnostics=(
            Diagnostic(
                code="UNSUPPORTED_GEOMETRY",
                severity=Severity.WARNING,
                stage=stage,
                message="NativeGeometryBackend is not implemented in P0",
            ),
        ),
    )


class NativeGeometryBackend:
    """Placeholder for the optional P5 C++ backend."""

    def __init__(self, tolerances: ToleranceConfig) -> None:
        self._tolerances = tolerances
        self._name = "native"
        self._version = "0.0.0"
        self._capabilities = P0_CAPABILITIES

    @property
    def name(self) -> str:
        return self._name

    @property
    def version(self) -> str:
        return self._version

    @property
    def capabilities(self) -> Capabilities:
        return self._capabilities

    def classify_planes(
        self,
        first: Plane,
        second: Plane,
    ) -> OperationResult[PlaneRelation]:
        del first, second
        return _unsupported("geometry.backend.native.classify_planes")

    def intersect_surface_pair(
        self,
        first: CuttingSurface,
        second: CuttingSurface,
        *,
        model_revision: str,
    ) -> OperationResult[SurfaceIntersectionSet]:
        del first, second, model_revision
        return _unsupported("geometry.backend.native.intersect_surface_pair")

    def intersect_traces(
        self,
        first: IntersectionTrace,
        second: IntersectionTrace,
        support: CuttingSurface,
    ) -> OperationResult[tuple[IntersectionEvent, ...]]:
        del first, second, support
        return _unsupported("geometry.backend.native.intersect_traces")

    def solve_three_planes(
        self,
        planes: tuple[Plane, Plane, Plane],
    ) -> OperationResult[np.ndarray]:
        del planes
        return _unsupported("geometry.backend.native.solve_three_planes")

    def point_in_surface(
        self,
        point_xyz: np.ndarray,
        surface: SurfaceRegion,
    ) -> OperationResult[int]:
        del point_xyz, surface
        return _unsupported("geometry.backend.native.point_in_surface")

    def measure_shell(
        self,
        shell: Shell,
        arrangement: FaceArrangement,
    ) -> OperationResult[GeometryMeasure]:
        del shell, arrangement
        return _unsupported("geometry.backend.native.measure_shell")

    def point_in_block(
        self,
        point_xyz: np.ndarray,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[int]:
        del point_xyz, block, system
        return _unsupported("geometry.backend.native.point_in_block")

    def clip_surface_to_block(
        self,
        surface: SurfaceRegion,
        block: BlockCandidate,
        system: CandidateBlockSystem,
    ) -> OperationResult[SurfaceClipResult]:
        del surface, block, system
        return _unsupported("geometry.backend.native.clip_surface_to_block")
