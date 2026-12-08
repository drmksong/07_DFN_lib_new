import json
from dataclasses import replace
from pathlib import Path

import pytest

from rockblocks.api.public import embed_fractures, excavate, reconstruct, verify
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.domain.enums import CheckStatus, OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.domain.verification import VerificationProfile
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import StageEvent
from tests.fixtures.builders import (
    p0_config,
    reference_case,
    reference_model,
    system_config,
)

pytestmark = [pytest.mark.integration, pytest.mark.p0]


def test_public_reconstruct_writes_manifest_and_approves_valid_case(
    tmp_path: Path,
) -> None:
    output_directory = tmp_path / "run"
    result = reconstruct(
        reference_case("T02"),
        system_config(),
        output_directory=output_directory,
    )

    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    assert (output_directory / "manifest.json").exists()
    assert (output_directory / "verification_report.json").exists()
    assert (output_directory / "checkpoints").is_dir()


def test_public_output_directory_is_not_overwritten(tmp_path: Path) -> None:
    output_directory = tmp_path / "run"
    output_directory.mkdir()

    with pytest.raises(FileExistsError):
        reconstruct(
            reference_model(),
            p0_config(),
            output_directory=output_directory,
        )


def test_public_reconstruct_manifest_contract(tmp_path: Path) -> None:
    output_directory = tmp_path / "run"
    result = reconstruct(
        reference_case("T02"),
        system_config(),
        output_directory=output_directory,
    )
    manifest = json.loads(
        (output_directory / "manifest.json").read_text(
            encoding="utf-8",
        )
    )
    assert manifest["artifact_schema_version"] == "p0.v1"
    assert manifest["run_id"]
    assert manifest["run_manifest_ref"] == "manifest.json"
    assert result.status.value == manifest["final_status"]
    assert manifest["validated_present"] is True


def test_p0_extension_apis_are_explicitly_unsupported(tmp_path: Path) -> None:
    source = reference_case("T02")
    base_result = reconstruct(
        source,
        system_config(),
        output_directory=tmp_path / "base",
    )
    assert base_result.status == OperationStatus.SUCCESS
    assert base_result.working_model is not None
    assert base_result.validated_system is not None
    blocks_before = base_result.validated_system.candidate_system.blocks

    embed_dir = tmp_path / "embed"
    embed_result = embed_fractures(
        source=source,
        working=base_result.working_model,
        validated=base_result.validated_system,
        config=p0_config(),
        output_directory=embed_dir,
    )
    assert embed_result.status == OperationStatus.UNSUPPORTED
    assert (embed_dir / "embedding_manifest.json").is_file()

    excavate_dir = tmp_path / "excavate"
    excavate_result = excavate(
        validated=base_result.validated_system,
        request=ExcavationRequest(
            stage_id="stage-1",
            excavation_solid=reference_model().solid,
            length_unit="m",
        ),
        config=p0_config(),
        output_directory=excavate_dir,
    )
    assert excavate_result.status == OperationStatus.UNSUPPORTED
    assert (excavate_dir / "excavation_manifest.json").is_file()
    assert base_result.validated_system.candidate_system.blocks == blocks_before


def test_ut_api_001_reconstruct_does_not_succeed_without_approval(
    tmp_path: Path,
) -> None:
    base = system_config()
    config = replace(
        base,
        verification_profile=VerificationProfile(
            profile_id="p0-invalid-profile",
            required_check_ids=("nonexistent.check",),
            maximum_reference_cells=100,
        ),
    )
    output_directory = tmp_path / "unapproved"
    result = reconstruct(
        reference_model(),
        config,
        output_directory=output_directory,
    )

    assert result.status != OperationStatus.SUCCESS
    assert result.validated_system is None
    assert result.candidate_system is not None
    manifest = json.loads(
        (output_directory / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["validated_present"] is False


def test_ut_api_002_verify_succeeds_when_report_contains_fail(
    tmp_path: Path,
) -> None:
    config = system_config()
    base_result = reconstruct(
        reference_model(),
        config,
        output_directory=tmp_path / "base",
    )
    assert base_result.status == OperationStatus.SUCCESS
    assert base_result.working_model is not None
    assert base_result.validated_system is not None

    candidate = base_result.validated_system.candidate_system
    broken_shell = replace(
        candidate.shells[0],
        face_uses=candidate.shells[0].face_uses[:-1],
    )
    broken_candidate = replace(candidate, shells=(broken_shell,))

    verify_dir = tmp_path / "verify_fail"
    verify_result = verify(
        broken_candidate,
        base_result.working_model,
        config,
        output_directory=verify_dir,
    )

    assert verify_result.status == OperationStatus.SUCCESS
    assert verify_result.value is not None
    assert any(
        check.status == CheckStatus.FAIL
        for check in verify_result.value.checks
    )
    assert (verify_dir / "verification_report.json").is_file()


def test_ut_api_003_mid_pipeline_cancellation_stops_with_record(
    tmp_path: Path,
) -> None:
    token = CancellationToken()
    seen_stages: list[str] = []

    class CancellingEventSink:
        def emit(self, event: StageEvent) -> None:
            seen_stages.append(event.stage_name)
            if len(seen_stages) >= 1:
                token.cancel()

    config = system_config()
    output_directory = tmp_path / "cancelled"
    context = RunContext(
        run_id="cancel-mid-run",
        config=config,
        artifact_store=FileArtifactStore(output_directory),
        event_sink=CancellingEventSink(),
        cancellation=token,
    )
    pipeline = ReconstructionPipeline(
        PythonGeometryBackend(config.tolerances),
        BoundingBoxIndex(),
    )
    result = pipeline.run(reference_case("T02"), context)

    assert result.status == OperationStatus.CANCELLED
    assert result.validated_system is None
    assert (output_directory / "manifest.json").is_file()
    manifest = json.loads(
        (output_directory / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["final_status"] == OperationStatus.CANCELLED.value
