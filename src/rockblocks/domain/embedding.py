"""Fracture embedding result types."""

from dataclasses import dataclass

from rockblocks.domain.enums import FracturePatchRole
from rockblocks.domain.geometry import SurfaceRegion
from rockblocks.domain.ids import BlockId, FaceId, SourceId


@dataclass(frozen=True, slots=True)
class EmbeddedFracturePatch:
    patch_ref: str
    block_id: BlockId
    source_joint_id: SourceId
    region: SurfaceRegion
    role: FracturePatchRole
    interface_face_id: FaceId | None


@dataclass(frozen=True, slots=True)
class FractureEmbeddingResult:
    model_revision: str
    patches: tuple[EmbeddedFracturePatch, ...]
    lower_dimensional_contact_refs: tuple[str, ...]
