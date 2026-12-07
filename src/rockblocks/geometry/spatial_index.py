"""Spatial index for conservative candidate search."""

from dataclasses import dataclass
from typing import Protocol, Sequence

import numpy as np

from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem
from rockblocks.domain.geometry import EllipseRegion, PolygonRegion
from rockblocks.domain.ids import BlockId, SurfaceId
from rockblocks.domain.working import CuttingSurface


@dataclass(frozen=True, slots=True)
class BoundingBox:
    minimum: tuple[float, float, float]
    maximum: tuple[float, float, float]

    def intersects(self, other: "BoundingBox") -> bool:
        return all(
            self.maximum[i] >= other.minimum[i]
            and self.minimum[i] <= other.maximum[i]
            for i in range(3)
        )

    def expanded(self, expansion_m: float) -> "BoundingBox":
        if expansion_m == 0.0:
            return self
        return BoundingBox(
            minimum=(
                self.minimum[0] - expansion_m,
                self.minimum[1] - expansion_m,
                self.minimum[2] - expansion_m,
            ),
            maximum=(
                self.maximum[0] + expansion_m,
                self.maximum[1] + expansion_m,
                self.maximum[2] + expansion_m,
            ),
        )


def _surface_bounding_box(surface: CuttingSurface) -> BoundingBox:
    region = surface.region
    if isinstance(region, PolygonRegion):
        points = (
            region.outer_loop_uv @ region.frame.basis_xyz[:, :2].T
            + region.frame.origin_xyz
        )
        minimum = np.min(points, axis=0)
        maximum = np.max(points, axis=0)
        return BoundingBox(
            minimum=(float(minimum[0]), float(minimum[1]), float(minimum[2])),
            maximum=(float(maximum[0]), float(maximum[1]), float(maximum[2])),
        )
    assert isinstance(region, EllipseRegion)
    origin = region.frame.origin_xyz
    radius = float(region.semi_major_m)
    return BoundingBox(
        minimum=(
            float(origin[0]) - radius,
            float(origin[1]) - radius,
            float(origin[2]) - radius,
        ),
        maximum=(
            float(origin[0]) + radius,
            float(origin[1]) + radius,
            float(origin[2]) + radius,
        ),
    )


def _block_bounding_box(
    block: BlockCandidate,
    system: CandidateBlockSystem,
) -> BoundingBox | None:
    shell = next(
        (s for s in system.shells if s.shell_id == block.outer_shell_id),
        None,
    )
    if shell is None:
        return None
    vertices = {v.vertex_id: v.xyz for v in system.arrangement.network.vertices.vertices}
    edges = {e.edge_id: e for e in system.arrangement.network.edges}
    faces = {f.face_id: f for f in system.arrangement.faces}
    coords = []
    for face_use in shell.face_uses:
        face = faces.get(face_use.face_id)
        if face is None:
            continue
        for edge_id in face.outer_loop.edge_ids:
            edge = edges.get(edge_id)
            if edge is None:
                continue
            if edge.start_vertex_id in vertices:
                coords.append(vertices[edge.start_vertex_id])
            if edge.end_vertex_id in vertices:
                coords.append(vertices[edge.end_vertex_id])
    if not coords:
        return None
    stacked = np.vstack(coords)
    minimum = np.min(stacked, axis=0)
    maximum = np.max(stacked, axis=0)
    return BoundingBox(
        minimum=(float(minimum[0]), float(minimum[1]), float(minimum[2])),
        maximum=(float(maximum[0]), float(maximum[1]), float(maximum[2])),
    )


class SpatialIndex(Protocol):
    def query(self, bounds: BoundingBox) -> tuple[int, ...]:
        ...

    def candidate_surface_pairs(
        self,
        surfaces: Sequence[CuttingSurface],
        *,
        expansion_m: float = 0.0,
    ) -> tuple[tuple[SurfaceId, SurfaceId], ...]:
        ...

    def candidate_blocks_for_surface(
        self,
        surface: CuttingSurface,
        system: CandidateBlockSystem,
        *,
        expansion_m: float = 0.0,
    ) -> tuple[BlockId, ...]:
        ...


class BoundingBoxIndex:
    def __init__(self) -> None:
        self._bounds: dict[int, BoundingBox] = {}

    def add(self, identifier: int, bounds: BoundingBox) -> None:
        self._bounds[identifier] = bounds

    def query(self, bounds: BoundingBox) -> tuple[int, ...]:
        return tuple(
            identifier
            for identifier, candidate_bounds in sorted(self._bounds.items())
            if candidate_bounds.intersects(bounds)
        )

    def candidate_surface_pairs(
        self,
        surfaces: Sequence[CuttingSurface],
        *,
        expansion_m: float = 0.0,
    ) -> tuple[tuple[SurfaceId, SurfaceId], ...]:
        boxes = tuple(
            _surface_bounding_box(surface).expanded(expansion_m)
            for surface in surfaces
        )
        pairs: list[tuple[SurfaceId, SurfaceId]] = []
        for first_index, first_surface in enumerate(surfaces):
            first_box = boxes[first_index]
            for second_index in range(first_index + 1, len(surfaces)):
                if first_box.intersects(boxes[second_index]):
                    pairs.append(
                        (first_surface.surface_id, surfaces[second_index].surface_id)
                    )
        return tuple(pairs)

    def candidate_blocks_for_surface(
        self,
        surface: CuttingSurface,
        system: CandidateBlockSystem,
        *,
        expansion_m: float = 0.0,
    ) -> tuple[BlockId, ...]:
        surface_box = _surface_bounding_box(surface).expanded(expansion_m)
        matches: list[BlockId] = []
        for block in system.blocks:
            block_box = _block_bounding_box(block, system)
            if block_box is None or block_box.expanded(expansion_m).intersects(surface_box):
                matches.append(block.block_id)
        return tuple(matches)
