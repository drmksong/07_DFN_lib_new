"""Phase R0 tests: single-pass OCCT carving and --fast-verify profile."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rockblocks.api.public import reconstruct
from rockblocks.application.config import (
    FAST_DEV_VERIFICATION_CHECK_IDS,
    create_fast_verification_profile,
)
from rockblocks.application.paper_pipeline import (
    PAPER_VERIFICATION_CHECK_IDS,
    create_paper_run_config,
    run_paper_experiment,
)
from rockblocks.cli import build_parser
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.geometry.backend import occt_carving
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.builders import reference_case, system_config


def test_r0_fast_verification_profile_and_default_unchanged() -> None:
    fast = create_fast_verification_profile()
    assert fast.profile_id == "fast_dev"
    assert fast.required_check_ids == FAST_DEV_VERIFICATION_CHECK_IDS
    for excluded in ("system.coverage", "system.interior_overlaps", "system.volume_balance"):
        assert excluded not in fast.required_check_ids
    for required in (
        "input.source_model",
        "geometry.incidence",
        "geometry.self_intersections",
        "topology.edge_reversals",
        "topology.shell_closure",
        "topology.vertex_neighborhoods",
        "block.volumes",
        "block.connectedness",
        "block.shell_orientation",
        "system.duplicate_blocks",
        "system.interface_consistency",
    ):
        assert required in fast.required_check_ids

    default_cfg = create_paper_run_config()
    assert default_cfg.verification_profile.profile_id == "paper-p4"
    assert default_cfg.verification_profile.required_check_ids == PAPER_VERIFICATION_CHECK_IDS

    fast_cfg = create_paper_run_config(fast_verify=True)
    assert fast_cfg.verification_profile.profile_id == "fast_dev"


def test_r0_cli_parses_fast_verify_flag(tmp_path: Path) -> None:
    parser = build_parser()
    default_args = parser.parse_args(["model.json", "--output", str(tmp_path / "out")])
    assert default_args.fast_verify is False

    fast_args = parser.parse_args(
        ["model.json", "--output", str(tmp_path / "out"), "--fast-verify"]
    )
    assert fast_args.fast_verify is True


def test_r0_carve_with_occt_single_cut_per_block(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    if not occt_carving.occt_availability().available:
        pytest.skip("OCP/CadQuery unavailable")

    recon = reconstruct(
        reference_case("T02"),
        system_config(),
        output_directory=tmp_path / "t02",
    )
    assert recon.validated_system is not None
    validated = recon.validated_system
    tunnel = tunnel_profile_to_solid(
        radius=0.15,
        n_sides=12,
        length=1.2,
        axis="y",
        center=(0.5, 0.5, 0.5),
    )
    request = ExcavationRequest(
        stage_id="stage_001",
        excavation_solid=tunnel,
        length_unit="m",
    )

    cut_calls = 0
    real_ocp_cut = occt_carving._ocp_cut

    def counting_cut(block_shape, excavation_shape):
        nonlocal cut_calls
        cut_calls += 1
        return real_ocp_cut(block_shape, excavation_shape)

    monkeypatch.setattr(occt_carving, "_ocp_cut", counting_cut)
    result = occt_carving.carve_with_occt(
        validated,
        request,
        tolerance=1e-9,
        volume_tolerance=1e-12,
    )
    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    # T02 has 2 blocks both overlapping the tunnel; single-pass means <= 1 cut per block.
    assert cut_calls == len(validated.candidate_system.blocks)


def test_r0_existing_face_source_precompute_preserves_matching(
    tmp_path: Path,
) -> None:
    recon = reconstruct(
        reference_case("T02"),
        system_config(),
        output_directory=tmp_path / "t02_source_cache",
    )
    assert recon.validated_system is not None
    candidate = recon.validated_system.candidate_system
    cached = occt_carving._precompute_existing_face_sources(candidate)

    for face in candidate.arrangement.faces:
        points = occt_carving._face_loop_points(candidate, face.face_id)
        if len(points) < 3:
            continue
        assert occt_carving._existing_face_source(
            candidate,
            points,
            1e-9,
            existing_face_sources=cached,
        ) == occt_carving._existing_face_source(
            candidate,
            points,
            1e-9,
        )


def test_r0_run_paper_experiment_with_fast_verify(tmp_path: Path) -> None:
    model_path = tmp_path / "mini_model.json"
    model_path.write_text(
        json.dumps(
            {
                "case_name": "R0 Fast Verify Mini",
                "length_unit": "m",
                "geometry": {
                    "domain": {
                        "x_min": 0.0,
                        "y_min": 0.0,
                        "z_min": 0.0,
                        "x_length": 2.0,
                        "y_length": 2.0,
                        "z_length": 2.0,
                    },
                    "known_joints": [
                        {
                            "center_x": 1.0,
                            "center_y": 1.0,
                            "center_z": 1.0,
                            "dip_deg": 90.0,
                            "dip_direction_deg": 90.0,
                            "radius": 5.0,
                        }
                    ],
                },
            }
        ),
        encoding="utf-8",
    )
    out_dir = tmp_path / "out_fast"
    res = run_paper_experiment(
        model_path,
        create_paper_run_config(),
        output_directory=out_dir,
        fast_verify=True,
    )
    assert res.is_success
    report = json.loads(
        (out_dir / "reconstruct" / "verification_report.json").read_text(encoding="utf-8")
    )
    assert report["profile_id"] == "fast_dev"
    check_ids = {c["check_id"] for c in report["checks"]}
    assert "system.coverage" not in check_ids
    assert "block.volumes" in check_ids
