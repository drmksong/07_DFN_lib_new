"""Spatial index for conservative candidate search."""

from dataclasses import dataclass
from typing import Protocol, Sequence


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


class SpatialIndex(Protocol):
    def query(self, bounds: BoundingBox) -> tuple[int, ...]:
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
