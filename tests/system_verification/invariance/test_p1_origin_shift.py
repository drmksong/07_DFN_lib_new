"""P1-02 system verification tests for large-coordinate work-origin shift (SV-R02)."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import OperationStatus
from rockblocks.normalization.policy import NormalizationPolicy
from tests.fixtures.assertions import (
    REFERENCE_REGIONS,
    assert_approved_artifacts,
    assert_case,
    assert_partition_equivalent,
)
from tests.fixtures.builders import (
    permute_model,
    reference_case,
    system_config,
    transform_model,
)

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p1_origin_shift_config():
    base = system_config()
    return replace(
        base,
        normalization_policy=replace(
            base.normalization_policy,
            allow_coordinate_changes=True,
            allow_origin_shift=True,
        ),
    )


def test_sv_r02_p1_origin_shift_approves_large_translation(tmp_path: Path) -> None:
    cfg = _p1_origin_shift_config()
    translation = (1.0e6, -1.0e6, 1.0e6)
    model = transform_model(reference_case("T02"), translation=translation)
    out_dir = tmp_path / "sv_r02_p1_t02"

    result = reconstruct(model, cfg, output_directory=out_dir)

    assert_case(result, expected_volumes=[0.5, 0.5], expected_interfaces=1, config=cfg)
    assert result.working_model is not None
    assert result.working_model.origin_shift_xyz == pytest.approx(
        (1.0e6 + 0.5, -1.0e6 + 0.5, 1.0e6 + 0.5)
    )
    assert any(
        rec.operation_code == "ORIGIN_SHIFT"
        for rec in result.working_model.change_records
    )

    shift = np.asarray(result.working_model.origin_shift_xyz, dtype=float)
    t_vec = np.asarray(translation, dtype=float)
    assert_partition_equivalent(
        result,
        REFERENCE_REGIONS["T02"],
        transform_point=lambda p: p + t_vec - shift,
    )
    assert_approved_artifacts(result, out_dir)


def test_sv_r02_p1_origin_shift_rotated_translated_t05(tmp_path: Path) -> None:
    cfg = _p1_origin_shift_config()
    translation = (1.0e6, -1.0e6, 1.0e6)
    angle = 0.45
    rot = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=float,
    )
    model = transform_model(
        reference_case("T05"),
        rotation=rot,
        translation=translation,
    )
    out_dir = tmp_path / "sv_r02_p1_t05"

    result = reconstruct(model, cfg, output_directory=out_dir)

    assert_case(
        result,
        expected_volumes=[0.045, 0.225, 0.275, 0.455],
        expected_interfaces=4,
        config=cfg,
    )
    assert result.working_model is not None
    assert result.working_model.origin_shift_xyz is not None
    assert any(
        rec.operation_code == "ORIGIN_SHIFT"
        for rec in result.working_model.change_records
    )

    shift = np.asarray(result.working_model.origin_shift_xyz, dtype=float)
    t_vec = np.asarray(translation, dtype=float)
    assert_partition_equivalent(
        result,
        REFERENCE_REGIONS["T05"],
        transform_point=lambda p: (rot @ p) + t_vec - shift,
    )
    assert_approved_artifacts(result, out_dir)


def test_sv_r02_p1_origin_shift_invariant_to_boundary_order(tmp_path: Path) -> None:
    cfg = _p1_origin_shift_config()
    translation = (1.0e6, -1.0e6, 1.0e6)
    base_model = transform_model(reference_case("T02"), translation=translation)
    permuted = permute_model(
        base_model,
        boundary_order=(5, 4, 3, 2, 1, 0),
        joint_order=(0,),
    )

    res_a = reconstruct(base_model, cfg, output_directory=tmp_path / "order_a")
    res_b = reconstruct(permuted, cfg, output_directory=tmp_path / "order_b")

    assert_case(res_a, expected_volumes=[0.5, 0.5], expected_interfaces=1, config=cfg)
    assert_case(res_b, expected_volumes=[0.5, 0.5], expected_interfaces=1, config=cfg)
    assert res_a.working_model is not None
    assert res_b.working_model is not None
    assert res_a.working_model.origin_shift_xyz == pytest.approx(
        res_b.working_model.origin_shift_xyz, abs=1e-12
    )


def test_sv_r02_p1_excessive_relative_span_remains_uncertain(tmp_path: Path) -> None:
    cfg = _p1_origin_shift_config()
    huge = transform_model(
        reference_case("T02"),
        scale=2.5e4,
        translation=(1.0e6, 0.0, 0.0),
    )

    result = reconstruct(huge, cfg, output_directory=tmp_path / "sv_r02_p1_huge")

    assert result.status == OperationStatus.UNCERTAIN
    assert any(d.code == "UNCERTAIN_COORDINATE_RANGE" for d in result.diagnostics)
