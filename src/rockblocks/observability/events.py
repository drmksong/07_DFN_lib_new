"""Execution event recording."""

from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from typing import Mapping
from typing import Protocol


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
        self._logger.info(
            "stage_event run_id=%s stage=%s event_type=%s timestamp=%s",
            event.run_id,
            event.stage_name,
            event.event_type,
            event.timestamp_utc,
        )


def stage_event(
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
