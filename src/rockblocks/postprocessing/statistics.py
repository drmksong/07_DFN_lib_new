"""Block statistics."""

from dataclasses import dataclass
import math
import statistics
from types import MappingProxyType
from typing import Mapping

from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.ids import BlockId
from rockblocks.domain.results import OperationResult
from rockblocks.geometry.backend.protocol import GeometryBackend


@dataclass(frozen=True, slots=True)
class BlockStatistics:
    model_revision: str
    block_count: int
    volume_m3_by_block: Mapping[BlockId, float]
    total_volume_m3: float
    minimum_volume_m3: float | None
    maximum_volume_m3: float | None
    median_volume_m3: float | None

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "volume_m3_by_block",
            MappingProxyType(dict(self.volume_m3_by_block)),
        )


def summarize_blocks(
    validated: ValidatedBlockSystem,
    context: RunContext,
    *,
    backend: GeometryBackend,
) -> OperationResult[BlockStatistics]:
    """Compute block volume statistics without mutating the validated system."""
    if context.cancellation.is_cancelled:
        return OperationResult.stop(
            OperationStatus.CANCELLED,
            diagnostics=(
                Diagnostic(
                    code="CANCELLED",
                    severity=Severity.WARNING,
                    stage="postprocessing.statistics",
                    message="Block statistics computation cancelled",
                ),
            ),
        )

    candidate = validated.candidate_system
    shells_by_id = {shell.shell_id: shell for shell in candidate.shells}
    volumes_by_block: dict[BlockId, float] = {}
    ordered_volumes: list[float] = []

    for block in candidate.blocks:
        if context.cancellation.is_cancelled:
            return OperationResult.stop(
                OperationStatus.CANCELLED,
                diagnostics=(
                    Diagnostic(
                        code="CANCELLED",
                        severity=Severity.WARNING,
                        stage="postprocessing.statistics",
                        message="Block statistics computation cancelled",
                    ),
                ),
            )
        outer_shell = shells_by_id.get(block.outer_shell_id)
        if outer_shell is None:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="OPEN_SHELL",
                        severity=Severity.ERROR,
                        stage="postprocessing.statistics",
                        message=(
                            f"Missing outer shell {block.outer_shell_id} "
                            f"for block {block.block_id}"
                        ),
                    ),
                ),
            )
        measured = backend.measure_shell(outer_shell, candidate.arrangement)
        if not measured.is_success or measured.value is None:
            diagnostics = measured.diagnostics or (
                Diagnostic(
                    code="INTERNAL_EXECUTION_ERROR",
                    severity=Severity.ERROR,
                    stage="postprocessing.statistics",
                    message=f"Volume measurement failed for block {block.block_id}",
                ),
            )
            return OperationResult.stop(measured.status, diagnostics=diagnostics)
        volume = float(measured.value.value)
        for cavity_shell_id in block.cavity_shell_ids:
            cav_shell = shells_by_id.get(cavity_shell_id)
            if cav_shell is None:
                return OperationResult.stop(
                    OperationStatus.FAILED,
                    diagnostics=(
                        Diagnostic(
                            code="OPEN_SHELL",
                            severity=Severity.ERROR,
                            stage="postprocessing.statistics",
                            message=(
                                f"Missing cavity shell {cavity_shell_id} "
                                f"for block {block.block_id}"
                            ),
                        ),
                    ),
                )
            cav_measured = backend.measure_shell(cav_shell, candidate.arrangement)
            if not cav_measured.is_success or cav_measured.value is None:
                return OperationResult.stop(
                    cav_measured.status,
                    diagnostics=cav_measured.diagnostics,
                )
            volume += float(cav_measured.value.value)
        if not math.isfinite(volume) or volume <= 0.0:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="DEGENERATE_VOLUME",
                        severity=Severity.ERROR,
                        stage="postprocessing.statistics",
                        message=(
                            f"Non-positive or non-finite block volume {volume} "
                            f"for block {block.block_id}"
                        ),
                    ),
                ),
            )
        volumes_by_block[block.block_id] = volume
        ordered_volumes.append(volume)

    if not ordered_volumes:
        return OperationResult.ok(
            BlockStatistics(
                model_revision=candidate.model_revision,
                block_count=0,
                volume_m3_by_block={},
                total_volume_m3=0.0,
                minimum_volume_m3=None,
                maximum_volume_m3=None,
                median_volume_m3=None,
            )
        )

    return OperationResult.ok(
        BlockStatistics(
            model_revision=candidate.model_revision,
            block_count=len(ordered_volumes),
            volume_m3_by_block=volumes_by_block,
            total_volume_m3=float(sum(ordered_volumes)),
            minimum_volume_m3=float(min(ordered_volumes)),
            maximum_volume_m3=float(max(ordered_volumes)),
            median_volume_m3=float(statistics.median(ordered_volumes)),
        )
    )
