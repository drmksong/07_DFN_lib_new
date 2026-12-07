"""Execution event recording."""

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from typing import Mapping, Protocol

__all__ = ["StageEvent", "EventSink", "LoggingEventSink"]


@dataclass(frozen=True, slots=True)
class StageEvent:
    run_id: str
    stage_name: str
    event_type: str
    timestamp_utc: str
    model_revision: str | None
    object_counts: Mapping[str, int]
    duration_seconds: float | None
    diagnostic_codes: tuple[str, ...]


class EventSink(Protocol):
    def emit(self, event: StageEvent) -> None:
        ...


class LoggingEventSink:
    def __init__(self) -> None:
        self._logger = logging.getLogger("rockblocks")

    def emit(self, event: StageEvent) -> None:
        duration_text = (
            "unmeasured"
            if event.duration_seconds is None
            else f"{event.duration_seconds:.6f}s"
        )
        counts_text = ",".join(
            f"{key}={value}" for key, value in sorted(event.object_counts.items())
        )
        codes_text = ",".join(event.diagnostic_codes)
        self._logger.info(
            "stage_event run_id=%s stage=%s event_type=%s timestamp=%s "
            "model_revision=%s duration=%s object_counts={%s} diagnostic_codes=[%s]",
            event.run_id,
            event.stage_name,
            event.event_type,
            event.timestamp_utc,
            event.model_revision,
            duration_text,
            counts_text,
            codes_text,
        )


def _stage_event(
    *,
    run_id: str,
    stage_name: str,
    event_type: str,
    model_revision: str | None,
    object_counts: Mapping[str, int],
    duration_seconds: float | None,
    diagnostic_codes: tuple[str, ...],
) -> StageEvent:
    return StageEvent(
        run_id=run_id,
        stage_name=stage_name,
        event_type=event_type,
        timestamp_utc=datetime.now(timezone.utc).isoformat(),
        model_revision=model_revision,
        object_counts=dict(object_counts),
        duration_seconds=duration_seconds,
        diagnostic_codes=diagnostic_codes,
    )
