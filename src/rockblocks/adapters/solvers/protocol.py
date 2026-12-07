"""Solver adapter protocol."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from rockblocks.adapters.output.result_io import ExportManifest
from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.results import OperationResult


@dataclass(frozen=True, slots=True)
class CompatibilityReport:
    compatible: bool
    diagnostics: tuple[Diagnostic, ...]
    required_transformations: tuple[str, ...]
    unsupported_features: tuple[str, ...]


class SolverAdapter(Protocol):
    def inspect_compatibility(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
    ) -> CompatibilityReport:
        ...

    def export(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
        destination: Path,
    ) -> OperationResult[ExportManifest]:
        ...
