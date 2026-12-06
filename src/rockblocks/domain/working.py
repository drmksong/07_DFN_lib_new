"""Working geometry types."""

from dataclasses import dataclass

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
