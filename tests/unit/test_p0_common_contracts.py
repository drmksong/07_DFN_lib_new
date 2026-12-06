import numpy as np
import pytest

from rockblocks.application.config import (
    Capabilities,
    RunConfig,
    ToleranceConfig,
    validate_config,
)
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.geometry import GeometryMeasure, Plane
from rockblocks.domain.results import OperationResult
from rockblocks.domain.verification import VerificationProfile
from rockblocks.geometry.arrays import readonly_float_array, readonly_index_array
from rockblocks.geometry.transforms import (
    build_frame,
    points_to_global,
    points_to_local,
    vectors_to_global,
    vectors_to_local,
)
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy


def p0_config() -> RunConfig:
    return RunConfig(
        geometry_backend="python",
        requested_capabilities=Capabilities(
            analytic_discs=False,
            concave_polygons=False,
            coplanar_overlaps=False,
            multi_surface_vertices=False,
            multi_surface_edges=False,
            faces_with_holes=False,
            multiple_shells=False,
            nonmanifold_contacts=False,
            excavation=False,
        ),
        tolerances=ToleranceConfig(
            position_residual_m=1e-10,
            angle_rad=1e-10,
            degenerate_area_m2=1e-14,
            degenerate_volume_m3=1e-14,
            snap_limit_m=1e-6,
            volume_comparison_abs_m3=1e-10,
            volume_comparison_rel=1e-9,
        ),
        normalization_policy=NormalizationPolicy(
            policy_id="p0-input-preservation",
            allow_coordinate_changes=False,
            allow_vertex_snapping=False,
            allow_coplanar_consolidation=False,
            require_source_compatibility=True,
        ),
        repair_policy=RepairPolicy(
            policy_id="p0-repair-disabled",
            enabled=False,
            maximum_attempts=0,
            maximum_displacement_m=0.0,
            allowed_operation_codes=(),
        ),
        verification_profile=VerificationProfile(
            profile_id="p0",
            required_check_ids=(
                "geometry.incidence",
                "topology.shell_closure",
                "system.coverage",
            ),
            maximum_reference_cells=1000,
        ),
        save_checkpoints=True,
        maximum_trace_steps=100000,
    )


def test_operation_result_status_is_explicit() -> None:
    success = OperationResult.ok(123)
    assert success.status == OperationStatus.SUCCESS
    assert success.is_success
    assert success.value == 123

    failure = OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code="INPUT_SELF_INTERSECTION",
                severity=Severity.ERROR,
                stage="test",
                message="invalid",
            ),
        ),
    )
    assert not failure.is_success
    assert failure.value is None

    with pytest.raises(ValueError):
        OperationResult.stop(OperationStatus.SUCCESS, diagnostics=())


def test_reconstruction_run_result_rejects_success_without_validated_system() -> None:
    with pytest.raises(ValueError):
        ReconstructionRunResult(
            status=OperationStatus.SUCCESS,
            working_model=None,
            candidate_system=None,
            validated_system=None,
            diagnostics=(),
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )


def test_readonly_float_array_copies_and_validates() -> None:
    source = np.array([1.0, 2.0, 3.0])
    array = readonly_float_array(source, expected_shape=(3,))
    source[0] = 99.0

    assert array[0] == 1.0
    assert not array.flags.writeable

    with pytest.raises(ValueError):
        readonly_float_array([1.0, np.nan], expected_shape=(2,))

    with pytest.raises(ValueError):
        readonly_float_array([1.0, 2.0], expected_shape=(3,))


def test_readonly_index_array_rejects_fractional_float() -> None:
    array = readonly_index_array([1, 2], expected_shape=(2,))
    assert array.dtype == np.int64
    assert not array.flags.writeable

    with pytest.raises(ValueError):
        readonly_index_array([1.2, 2.0], expected_shape=(2,))


def test_build_frame_and_coordinate_transforms() -> None:
    plane = Plane(
        origin_xyz=np.array([1.0, 2.0, 3.0]),
        unit_normal_xyz=np.array([0.0, 0.0, 1.0]),
    )
    result = build_frame(plane)
    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None

    frame = result.value
    points = np.array([[1.0, 2.0, 3.0], [2.0, 3.0, 4.0]])
    local = points_to_local(points, frame)
    recovered = points_to_global(local, frame)
    np.testing.assert_allclose(recovered, points, rtol=1e-12, atol=1e-12)

    vectors = np.array([[0.0, 0.0, 2.0]])
    local_vectors = vectors_to_local(vectors, frame)
    recovered_vectors = vectors_to_global(local_vectors, frame)
    np.testing.assert_allclose(recovered_vectors, vectors, rtol=1e-12, atol=1e-12)


def test_p0_config_validation() -> None:
    config = p0_config()
    assert validate_config(config) == ()

    invalid = p0_config()
    object.__setattr__(invalid, "maximum_trace_steps", 0)
    diagnostics = validate_config(invalid)
    assert any(d.code == "INVALID_CONFIGURATION" for d in diagnostics)


def test_geometry_measure_rejects_nonfinite() -> None:
    with pytest.raises(ValueError):
        GeometryMeasure(
            value=np.nan,
            unit="m3",
            method="test",
        )


def test_cancellation_token_and_run_context() -> None:
    class DummyArtifactStore:
        def write_json(self, relative_path, payload):
            return relative_path

        def write_arrays(self, relative_path, arrays):
            return relative_path

        def write_text(self, relative_path, text):
            return relative_path

    class DummyEventSink:
        def emit(self, event):
            return None

    token = CancellationToken()
    context = RunContext(
        run_id="test",
        config=p0_config(),
        artifact_store=DummyArtifactStore(),
        event_sink=DummyEventSink(),
        cancellation=token,
    )
    assert not context.cancellation.is_cancelled
    context.cancellation.cancel()
    assert context.cancellation.is_cancelled
