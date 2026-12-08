"""Working geometry types."""

from dataclasses import dataclass
import math

from rockblocks.domain.enums import BoundaryRole
from rockblocks.domain.geometry import SurfaceRegion
from rockblocks.domain.ids import SurfaceId
from rockblocks.domain.provenance import ChangeRecord, SourceReference


@dataclass(frozen=True, slots=True)
class CuttingSurface:
    surface_id: SurfaceId
    region: SurfaceRegion
    source: SourceReference
    boundary_roles: frozenset[BoundaryRole]


@dataclass(frozen=True, slots=True)
class WorkingModel:
    model_revision: str
    surfaces: tuple[CuttingSurface, ...]
    source_model_ref: str
    change_records: tuple[ChangeRecord, ...]
    origin_shift_xyz: tuple[float, float, float] | None = None

    def __post_init__(self) -> None:
        if self.origin_shift_xyz is None:
            return
        try:
            if len(self.origin_shift_xyz) != 3:
                raise ValueError
            if not all(
                math.isfinite(float(component))
                for component in self.origin_shift_xyz
            ):
                raise ValueError
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "origin_shift_xyz must contain three finite coordinates"
            ) from exc
