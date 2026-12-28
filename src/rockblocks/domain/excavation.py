"""Excavation request and lineage types."""

from dataclasses import dataclass
import math

from rockblocks.domain.blocks import CandidateBlockSystem, ValidatedBlockSystem
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.ids import BlockId
from rockblocks.domain.source import SourceSolid
from rockblocks.domain.working import WorkingModel


@dataclass(frozen=True, slots=True)
class ExcavationRequest:
    stage_id: str
    excavation_solid: SourceSolid
    length_unit: str
    origin_shift_xyz: tuple[float, float, float] | None = None

    def __post_init__(self) -> None:
        if self.length_unit not in {"m", "mm", "cm"}:
            raise ValueError(f"Unsupported length unit: {self.length_unit}")
        if self.origin_shift_xyz is not None:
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
    stage_durations_s: tuple[tuple[str, float], ...] = ()


@dataclass(frozen=True, slots=True)
class ExcavationValidationResult:
    candidate_result: ExcavationCandidateResult
    validated_system: ValidatedBlockSystem
    working_model: WorkingModel
    embedding: FractureEmbeddingResult | None = None

    @property
    def candidate(self) -> ExcavationCandidateResult:
        return self.candidate_result

    @property
    def lineage(self) -> tuple[BlockLineageEntry, ...]:
        return self.candidate_result.lineage


@dataclass(frozen=True, slots=True)
class ExcavationSequenceResult:
    steps: tuple[ExcavationValidationResult, ...]

    @property
    def final_validated_system(self) -> ValidatedBlockSystem:
        if not self.steps:
            raise ValueError("Excavation sequence contains no steps")
        return self.steps[-1].validated_system

    @property
    def validated_system(self) -> ValidatedBlockSystem:
        return self.final_validated_system

    def __len__(self) -> int:
        return len(self.steps)

    def __iter__(self):
        return iter(self.steps)

    def __getitem__(self, index):
        return self.steps[index]
