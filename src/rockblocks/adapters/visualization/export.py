"""Visualization export adapters."""

from pathlib import Path
from typing import Protocol

from rockblocks.adapters.output.result_io import ExportManifest
from rockblocks.domain.blocks import CandidateBlockSystem
from rockblocks.domain.results import OperationResult


class VisualizationExporter(Protocol):
    def export(
        self,
        system: CandidateBlockSystem,
        destination: Path,
    ) -> OperationResult[ExportManifest]:
        ...
