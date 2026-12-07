"""Source attribution and change history types."""

from dataclasses import dataclass
import math

from rockblocks.domain.ids import SourceId


@dataclass(frozen=True, slots=True)
class SourceReference:
    source_ids: tuple[SourceId, ...]
    parent_object_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ChangeRecord:
    change_id: str
    policy_id: str
    operation_code: str
    source_ids: tuple[SourceId, ...]
    affected_object_refs: tuple[str, ...]
    before_artifact_ref: str | None
    after_artifact_ref: str | None
    max_displacement_m: float
    description: str

    def __post_init__(self) -> None:
        if not math.isfinite(self.max_displacement_m) or self.max_displacement_m < 0.0:
            raise ValueError("ChangeRecord max_displacement_m must be finite and non-negative")
