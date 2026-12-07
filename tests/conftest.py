"""Shared pytest fixtures for the P0 test and verification suites."""

from pathlib import Path

import pytest

from rockblocks.application.config import RunConfig
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.domain.source import SourceModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from tests.fixtures.builders import p0_config, reference_model, system_config


@pytest.fixture
def p0_run_config() -> RunConfig:
    return p0_config()


@pytest.fixture
def p0_system_config() -> RunConfig:
    return system_config()


@pytest.fixture
def python_backend(p0_run_config: RunConfig) -> PythonGeometryBackend:
    return PythonGeometryBackend(p0_run_config.tolerances)


@pytest.fixture
def artifact_store(tmp_path: Path) -> FileArtifactStore:
    return FileArtifactStore(tmp_path / "run_artifacts")


@pytest.fixture
def run_context(
    p0_run_config: RunConfig,
    artifact_store: FileArtifactStore,
) -> RunContext:
    return RunContext(
        run_id="pytest-run",
        config=p0_run_config,
        artifact_store=artifact_store,
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )


@pytest.fixture
def unit_cube_source() -> SourceModel:
    return reference_model()
