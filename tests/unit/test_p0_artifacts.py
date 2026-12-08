import json
import os
from pathlib import Path

import numpy as np
import pytest

from rockblocks.adapters.input.model_io import ModelReader
from rockblocks.adapters.output.result_io import ExportManifest, ResultReader, ResultWriter
from rockblocks.adapters.solvers.protocol import CompatibilityReport, SolverAdapter
from rockblocks.adapters.visualization.export import VisualizationExporter
from rockblocks.api.public import reconstruct
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.ids import SourceId
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.postprocessing.statistics import BlockStatistics, summarize_blocks
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.unit, pytest.mark.p0]


def test_file_artifact_store_rejects_path_escape(tmp_path: Path) -> None:
    store = FileArtifactStore(tmp_path / "run")

    with pytest.raises(ValueError):
        store.write_json("../outside.json", {})


def test_file_artifact_store_json_and_npz_contract(tmp_path: Path) -> None:
    store = FileArtifactStore(tmp_path / "run")
    json_ref = store.write_json(
        "checkpoints/stage.json",
        {
            "count": 2,
            "flag": True,
            "status": OperationStatus.SUCCESS,
            "source_id": SourceId("joint-1"),
            "rel_path": Path("checkpoints/stage.npz"),
        },
    )
    array_ref = store.write_arrays(
        "checkpoints/stage.npz",
        {
            "points": np.array([[1.0, 2.0, 3.0]], dtype=np.float64),
            "indices": np.array([0, 1], dtype=np.int64),
        },
    )
    text_ref = store.write_text("notes/summary.md", "# Summary\n")

    assert (tmp_path / "run" / json_ref).is_file()
    assert (tmp_path / "run" / array_ref).is_file()
    assert (tmp_path / "run" / text_ref).is_file()

    payload = json.loads((tmp_path / "run" / json_ref).read_text(encoding="utf-8"))
    assert payload["artifact_schema_version"] == "p0.v1"
    assert payload["status"] == "success"
    assert payload["source_id"] == "joint-1"
    assert payload["rel_path"] == "checkpoints/stage.npz"

    with np.load(tmp_path / "run" / array_ref, allow_pickle=False) as arrays:
        assert arrays["points"].dtype == np.float64
        assert arrays["indices"].dtype == np.int64


def test_file_artifact_store_rejects_nonfinite_ndarray_and_object_arrays(
    tmp_path: Path,
) -> None:
    store = FileArtifactStore(tmp_path / "run")

    for bad_value in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            store.write_json("bad.json", {"value": bad_value})

    with pytest.raises(TypeError):
        store.write_json("array.json", {"points": np.array([1.0, 2.0])})

    with pytest.raises(TypeError):
        store.write_arrays(
            "objects.npz",
            {
                "values": np.array([{"a": 1}], dtype=object),
            },
        )


def test_file_artifact_store_rejects_existing_root(tmp_path: Path) -> None:
    root = tmp_path / "run"
    root.mkdir()
    with pytest.raises(FileExistsError):
        FileArtifactStore(root)


def test_ut_art_003_atomic_write_failure_preserves_existing_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    store = FileArtifactStore(tmp_path / "run")
    target = store.write_json("checkpoints/stage.json", {"version": 1})
    original_bytes = (tmp_path / "run" / target).read_bytes()

    def failing_replace(src, dst):
        del src, dst
        raise OSError("Simulated disk write failure")

    monkeypatch.setattr(os, "replace", failing_replace)
    with pytest.raises(OSError):
        store.write_json("checkpoints/stage.json", {"version": 2})

    assert (tmp_path / "run" / target).read_bytes() == original_bytes


def test_ut_art_005_reconstruct_checkpoints_json_and_npz_consistency(
    tmp_path: Path,
) -> None:
    output_directory = tmp_path / "ckpt_run"
    result = reconstruct(
        reference_case("T02"),
        system_config(),
        output_directory=output_directory,
    )
    assert result.status == OperationStatus.SUCCESS

    checkpoint_jsons = sorted((output_directory / "checkpoints").glob("*.json"))
    assert checkpoint_jsons
    npz_linked = 0
    for json_path in checkpoint_jsons:
        payload = json.loads(json_path.read_text(encoding="utf-8"))
        assert payload["artifact_schema_version"] == "p0.v1"
        array_ref = payload.get("array_ref")
        if array_ref is not None:
            npz_path = output_directory / array_ref
            assert npz_path.is_file()
            with np.load(npz_path, allow_pickle=False) as arrays:
                for key in payload["array_keys"]:
                    assert key in arrays
            npz_linked += 1
    assert npz_linked > 0


def test_postprocessing_summarize_blocks_and_adapter_contracts(
    tmp_path: Path,
) -> None:
    config = system_config()
    result = reconstruct(
        reference_case("T05"),
        config,
        output_directory=tmp_path / "t05",
    )
    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None

    context = RunContext(
        run_id="stats-test",
        config=config,
        artifact_store=FileArtifactStore(tmp_path / "stats"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    backend = PythonGeometryBackend(config.tolerances)
    stats_result = summarize_blocks(
        result.validated_system,
        context,
        backend=backend,
    )
    assert stats_result.is_success
    assert isinstance(stats_result.value, BlockStatistics)
    assert stats_result.value.block_count == 4
    assert np.isclose(stats_result.value.total_volume_m3, 1.0, atol=1e-9)
    assert np.isclose(stats_result.value.minimum_volume_m3, 0.045, atol=1e-9)
    assert np.isclose(stats_result.value.maximum_volume_m3, 0.455, atol=1e-9)

    context.cancellation.cancel()
    cancelled = summarize_blocks(
        result.validated_system,
        context,
        backend=backend,
    )
    assert cancelled.status == OperationStatus.CANCELLED

    export_manifest = ExportManifest(
        format_name="rockblocks-json",
        format_version="p0.v1",
        model_revision=result.validated_system.candidate_system.model_revision,
        file_refs=("manifest.json",),
        limitations=(),
    )
    compat = CompatibilityReport(
        compatible=True,
        diagnostics=(),
        required_transformations=(),
        unsupported_features=(),
    )
    assert export_manifest.format_name == "rockblocks-json"
    assert compat.compatible is True
    assert ModelReader is not None
    assert ResultReader is not None
    assert ResultWriter is not None
    assert SolverAdapter is not None
    assert VisualizationExporter is not None
