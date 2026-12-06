"""Excavation request and lineage types."""

from dataclasses import dataclass

from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.ids import BlockId
from rockblocks.domain.source import SourceSolid


@dataclass(frozen=True, slots=True)
class ExcavationRequest:
    stage_id: str
    excavation_solid: SourceSolid
    length_unit: str

    def __post_init__(self) -> None:
        if self.length_unit not in {"m", "mm", "cm"}:
            raise ValueError(f"Unsupported length unit: {self.length_unit}")


@dataclass(frozen=True, slots=True)
class BlockLineageEntry:
    parent_block_ids: tuple[BlockId, ...]
    child_block_ids: tuple[BlockId, ...]
    change_type: str

    def __post_init__(self) -> None:
        if self.change_type not in {"unchanged", "modified", "removed", "split"}:
            raise ValueError(f"Unsupported lineage change_type: {self.change_type}")


@dataclass(frozen=True, slots=True)
class ExcavationCandidateResult:
    candidate_system: CandidateBlockSystem
    lineage: tuple[BlockLineageEntry, ...]
