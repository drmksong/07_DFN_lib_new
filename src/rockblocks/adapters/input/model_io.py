"""Input model I/O adapters."""

from pathlib import Path
from typing import Protocol

from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceModel


class ModelReader(Protocol):
    def read(
        self,
        path: Path,
    ) -> OperationResult[SourceModel]:
        ...
