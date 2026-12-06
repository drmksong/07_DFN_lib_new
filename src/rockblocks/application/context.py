"""Application execution context."""

from dataclasses import dataclass
from threading import Event

from rockblocks.application.config import RunConfig
from rockblocks.observability.artifacts import ArtifactStore
from rockblocks.observability.events import EventSink


class CancellationToken:
    def __init__(self) -> None:
        self._cancelled = Event()

    def cancel(self) -> None:
        self._cancelled.set()

    @property
    def is_cancelled(self) -> bool:
        return self._cancelled.is_set()


@dataclass(slots=True)
class RunContext:
    run_id: str
    config: RunConfig
    artifact_store: ArtifactStore
    event_sink: EventSink
    cancellation: CancellationToken
