"""Common operation result types."""

from dataclasses import dataclass
from typing import Generic, TypeVar

from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class OperationResult(Generic[T]):
    status: OperationStatus
    value: T | None
    diagnostics: tuple[Diagnostic, ...] = ()
    artifact_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.status != OperationStatus.SUCCESS and self.value is not None:
            raise ValueError("Non-SUCCESS OperationResult cannot carry a value")

    @property
    def is_success(self) -> bool:
        return self.status == OperationStatus.SUCCESS

    @classmethod
    def ok(
        cls,
        value: T | None = None,
        *,
        diagnostics: tuple[Diagnostic, ...] = (),
        artifact_refs: tuple[str, ...] = (),
    ) -> "OperationResult[T]":
        return cls(
            status=OperationStatus.SUCCESS,
            value=value,
            diagnostics=diagnostics,
            artifact_refs=artifact_refs,
        )

    @classmethod
    def stop(
        cls,
        status: OperationStatus,
        *,
        diagnostics: tuple[Diagnostic, ...],
        artifact_refs: tuple[str, ...] = (),
    ) -> "OperationResult[T]":
        if status == OperationStatus.SUCCESS:
            raise ValueError("stop() cannot use SUCCESS")
        return cls(
            status=status,
            value=None,
            diagnostics=diagnostics,
            artifact_refs=artifact_refs,
        )
