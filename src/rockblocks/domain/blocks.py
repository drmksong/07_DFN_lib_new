"""Block, shell, and adjacency types."""

from dataclasses import dataclass

from rockblocks.domain.enums import BoundaryRole
from rockblocks.domain.ids import (
    BlockId,
    FaceId,
    ShellId,
    SourceId,
)
from rockblocks.domain.topology import FaceArrangement, FaceUse


@dataclass(frozen=True, slots=True)
class Shell:
    shell_id: ShellId
    face_uses: tuple[FaceUse, ...]


@dataclass(frozen=True, slots=True)
class BlockCandidate:
    block_id: BlockId
    outer_shell_id: ShellId
    cavity_shell_ids: tuple[ShellId, ...]


@dataclass(frozen=True, slots=True)
class CandidateBlockSystem:
    arrangement: FaceArrangement
    shells: tuple[Shell, ...]
    blocks: tuple[BlockCandidate, ...]
    model_revision: str


@dataclass(frozen=True, slots=True)
class RegionSide:
    block_id: BlockId | None
    exterior_region_ref: str | None

    def __post_init__(self) -> None:
        if (self.block_id is None) == (self.exterior_region_ref is None):
            raise ValueError("RegionSide must specify exactly one region")


@dataclass(frozen=True, slots=True)
class SharedInterface:
    face_id: FaceId
    side_a: RegionSide
    side_b: RegionSide
    boundary_roles: frozenset[BoundaryRole]
    source_ids: tuple[SourceId, ...]


@dataclass(frozen=True, slots=True)
class ValidatedBlockSystem:
    candidate_system: CandidateBlockSystem
    interfaces: tuple[SharedInterface, ...]
    verification_report_ref: str
    verification_profile_id: str
