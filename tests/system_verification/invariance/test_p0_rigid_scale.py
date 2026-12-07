"""P0 coordinate-transform and scale robustness verification."""

import json
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import OperationStatus
from tests.fixtures.assertions import assert_case, require_approved
from tests.fixtures.builders import reference_case, system_config, transform_model


def _rotation_x(angle_radians: float) -> np.ndarray:
    cosine = np.cos(angle_radians)
    sine = np.sin(angle_radians)
    return np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, cosine, -sine],
            [0.0, sine, cosine],
        ]
    )


def _rotation_z(angle_radians: float) -> np.ndarray:
    cosine = np.cos(angle_radians)
    sine = np.sin(angle_radians)
    return np.array(
        [
            [cosine, -sine, 0.0],
            [sine, cosine, 0.0],
            [0.0, 0.0, 1.0],
        ]
    )


def _assert_approved_report(result, output: Path) -> None:
    require_approved(result)
    report_path = output / result.validated_system.verification_report_ref
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["profile_id"] == "p0-system"
    assert payload["checks"]
    assert all(check["status"] == "pass" for check in payload["checks"])


@pytest.mark.system_verification
@pytest.mark.p0
def test_sv_r01_translation_preserves_partition(tmp_path: Path) -> None:
    source = transform_model(
        reference_case("T02"),
        translation=(10.0, -20.0, 30.0),
    )
    config = system_config()
    output = tmp_path / "r01"

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=(0.5, 0.5),
        expected_interfaces=1,
        config=config,
    )
    _assert_approved_report(result, output)


@pytest.mark.system_verification
@pytest.mark.extension
def test_sv_r02_large_translation_is_uncertain(tmp_path: Path) -> None:
    source = transform_model(
        reference_case("T02"),
        translation=(1.0e6, -1.0e6, 1.0e6),
    )
    output = tmp_path / "r02"

    result = reconstruct(
        source,
        system_config(),
        output_directory=output,
    )

    assert result.status == OperationStatus.UNCERTAIN
    assert result.validated_system is None
    assert any(
        diagnostic.code == "UNCERTAIN_COORDINATE_RANGE"
        for diagnostic in result.diagnostics
    )
    assert (output / "manifest.json").is_file()


@pytest.mark.system_verification
@pytest.mark.p0
def test_sv_r03_rotation_preserves_partition(tmp_path: Path) -> None:
    rotation = _rotation_x(np.deg2rad(20.0)) @ _rotation_z(
        np.deg2rad(30.0)
    )
    source = transform_model(
        reference_case("T05"),
        rotation=rotation,
    )
    config = system_config()
    output = tmp_path / "r03"

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=(0.045, 0.275, 0.455, 0.225),
        expected_interfaces=4,
        config=config,
    )
    _assert_approved_report(result, output)


@pytest.mark.system_verification
@pytest.mark.p0
def test_ut_geo_012_rotation_and_p0_coordinate_bound(tmp_path: Path) -> None:
    rotation = _rotation_x(np.deg2rad(20.0)) @ _rotation_z(
        np.deg2rad(30.0)
    )
    source = transform_model(
        reference_case("T05"),
        rotation=rotation,
        translation=(9000.0, -9000.0, 0.0),
    )
    config = system_config()
    output = tmp_path / "r03-coordinate-bound"

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=(0.045, 0.275, 0.455, 0.225),
        expected_interfaces=4,
        config=config,
        volume_atol=1e-9,
    )
    _assert_approved_report(result, output)


@pytest.mark.system_verification
@pytest.mark.p0
@pytest.mark.parametrize("scale", (1.0e-3, 1.0, 1.0e3))
def test_sv_r04_scaled_tolerance_preserves_partition(
    tmp_path: Path,
    scale: float,
) -> None:
    source = transform_model(reference_case("T04"), scale=scale)
    config = system_config(scale)
    output = tmp_path / f"r04-{scale:g}"
    expected_volumes = tuple(0.125 * scale**3 for _ in range(8))

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=expected_volumes,
        expected_interfaces=12,
        config=config,
        volume_atol=1e-9 * scale**3,
    )
    _assert_approved_report(result, output)
