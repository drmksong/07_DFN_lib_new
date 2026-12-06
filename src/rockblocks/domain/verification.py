"""Verification contract types."""

from dataclasses import dataclass

from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus


@dataclass(frozen=True, slots=True)
class CheckResult:
    check_id: str
    status: CheckStatus
    method: str
    diagnostics: tuple[Diagnostic, ...] = ()
    evidence_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class VerificationProfile:
    profile_id: str
    required_check_ids: tuple[str, ...]
    maximum_reference_cells: int

    def __post_init__(self) -> None:
        if not self.profile_id:
            raise ValueError("VerificationProfile.profile_id must not be empty")
        if len(set(self.required_check_ids)) != len(self.required_check_ids):
            raise ValueError("VerificationProfile has duplicate check IDs")
        if self.maximum_reference_cells < 0:
            raise ValueError("maximum_reference_cells must be non-negative")


@dataclass(frozen=True, slots=True)
class VerificationReport:
    profile_id: str
    model_revision: str
    checks: tuple[CheckResult, ...]
