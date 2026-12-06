"""Diagnostic result types."""

from dataclasses import dataclass
from rockblocks.domain.enums import Severity
from rockblocks.domain.ids import SourceId


@dataclass(frozen=True, slots=True)
class Diagnostic:
    code: str
    severity: Severity
    stage: str
    message: str
    object_refs: tuple[str, ...] = ()
    source_ids: tuple[SourceId, ...] = ()
    evidence_refs: tuple[str, ...] = ()
    suggested_actions: tuple[str, ...] = ()
