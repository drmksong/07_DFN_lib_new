"""Result I/O adapters."""

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.embedding import FractureEmbeddingResult
from rockblocks.domain.results import OperationResult


@dataclass(frozen=True, slots=True)
class ExportManifest:
    format_name: str
    format_version: str
    model_revision: str
    file_refs: tuple[str, ...]
    limitations: tuple[str, ...]


class ResultWriter(Protocol):
    def write(
        self,
        validated: ValidatedBlockSystem,
        embedding: FractureEmbeddingResult | None,
        destination: Path,
    ) -> OperationResult[ExportManifest]:
        ...


class ResultReader(Protocol):
    def read(
        self,
        source: Path,
    ) -> OperationResult[ValidatedBlockSystem]:
        ...
