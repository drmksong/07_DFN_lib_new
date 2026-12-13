"""Independent S4 end-to-end integration tests for the paper pipeline and CLI."""

import json
from pathlib import Path

import pytest

from rockblocks import (
    create_paper_run_config,
    import_result_bundle,
    run_paper_experiment,
)
from rockblocks.cli import main as cli_main
from rockblocks.domain.enums import OperationStatus

pytestmark = [pytest.mark.integration, pytest.mark.extension]


def test_s4_scenario_1_joints_embedding_metrics_vtk_and_bundle(tmp_path: Path) -> None:
    scenario = {
        "length_unit": "m",
        "box3d": {"min_xyz": [0.0, 0.0, 0.0], "max_xyz": [1.0, 1.0, 1.0]},
        "joints": [
            {
                "id": "j_ortho",
                "shape": "rectangle",
                "center": [0.5, 0.5, 0.5],
                "normal_xyz": [1.0, 0.0, 0.0],
                "width": 2.0,
                "height": 2.0,
            },
            {
                "id": "j_internal",
                "shape": "rectangle",
                "center": [0.25, 0.5, 0.5],
                "normal_xyz": [0.0, 0.0, 1.0],
                "width": 0.4,
                "height": 0.4,
            },
        ],
    }
    in_path = tmp_path / "scenario1.json"
    in_path.write_text(json.dumps(scenario), encoding="utf-8")

    out_dir = tmp_path / "out_s1"
    res = run_paper_experiment(
        in_path,
        create_paper_run_config(),
        output_directory=out_dir,
        export_result_bundle=True,
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    pipe = res.value
    assert pipe.failed_stage is None
    assert (out_dir / "paper_pipeline_manifest.json").exists()
    assert (out_dir / "paper_metrics" / "metrics.json").exists()
    assert (out_dir / "paper_metrics" / "metrics.csv").exists()
    assert (out_dir / "vtk" / "visualization.vtm").exists()
    assert (out_dir / "vtk" / "blocks.vtp").exists()
    assert (out_dir / "vtk" / "boundary_interfaces.vtp").exists()
    assert (out_dir / "vtk" / "fracture_patches.vtp").exists()
    assert (out_dir / "result_bundle" / "manifest.json").exists()

    metrics_payload = json.loads((out_dir / "paper_metrics" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics_payload["block_count"] == 2
    assert metrics_payload["verification_gate_pass"] is True
    assert metrics_payload["block_volume_statistics"]["total_m3"] == pytest.approx(1.0, abs=1e-9)
    assert "reconstruct" in metrics_payload["stage_durations_s"]

    bundle_read = import_result_bundle(out_dir / "result_bundle")
    assert bundle_read.status == OperationStatus.SUCCESS


def test_s4_scenario_2_circular_and_elliptical_discs_pipeline(tmp_path: Path) -> None:
    scenario = {
        "length_unit": "m",
        "box3d": {"min_xyz": [0.0, 0.0, 0.0], "max_xyz": [1.0, 1.0, 1.0]},
        "joints": [
            {
                "id": "j_disc",
                "shape": "circle",
                "center": [0.5, 0.5, 0.5],
                "normal_xyz": [1.0, 0.0, 0.0],
                "radius": 0.35,
                "segments": 16,
            },
            {
                "id": "j_ellipse",
                "shape": "ellipse",
                "center": [0.5, 0.5, 0.5],
                "normal_xyz": [0.0, 0.0, 1.0],
                "semi_major": 0.3,
                "semi_minor": 0.2,
                "segments": 16,
            },
        ],
    }
    in_path = tmp_path / "scenario2.json"
    in_path.write_text(json.dumps(scenario), encoding="utf-8")

    out_dir = tmp_path / "out_s2"
    res = run_paper_experiment(
        in_path,
        create_paper_run_config(),
        output_directory=out_dir,
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    metrics_payload = json.loads((out_dir / "paper_metrics" / "metrics.json").read_text(encoding="utf-8"))
    assert metrics_payload["block_count"] == 1
    assert metrics_payload["verification_gate_pass"] is True
    assert metrics_payload["fracture_reembedding_area_balance"]["patch_area_total_m2"] > 0.0


def test_s4_scenario_3_sequential_tunnel_excavation_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scenario = {
        "length_unit": "m",
        "box3d": {"min_xyz": [0.0, 0.0, 0.0], "max_xyz": [1.0, 1.0, 1.0]},
        "joints": [
            {
                "id": "j_cross",
                "shape": "rectangle",
                "center": [0.5, 0.5, 0.5],
                "normal_xyz": [1.0, 0.0, 0.0],
                "width": 2.0,
                "height": 2.0,
            }
        ],
        "excavation_sequence": [
            {
                "stage_id": "step_1",
                "radius": 0.15,
                "n_sides": 12,
                "length": 0.4,
                "axis": "y",
                "center": [0.5, 0.2, 0.5],
            },
            {
                "stage_id": "step_2",
                "radius": 0.15,
                "n_sides": 12,
                "length": 0.4,
                "axis": "y",
                "center": [0.5, 0.6, 0.5],
            },
        ],
    }
    in_path = tmp_path / "scenario3.json"
    in_path.write_text(json.dumps(scenario), encoding="utf-8")
    out_dir = tmp_path / "out_cli"

    exit_code = cli_main([str(in_path), "--output", str(out_dir), "--export-result-bundle"])
    assert exit_code == 0
    stdout_payload = json.loads(capsys.readouterr().out)
    assert stdout_payload["status"] == "success"
    assert (out_dir / "paper_metrics" / "metrics.json").exists()
    assert (out_dir / "vtk" / "visualization.vtm").exists()
    assert (out_dir / "result_bundle" / "manifest.json").exists()

    metrics_payload = json.loads((out_dir / "paper_metrics" / "metrics.json").read_text(encoding="utf-8"))
    # 1.0 m^3 cube minus 2 * 0.4 * (12 * 0.15^2 * sin(pi/6) / 2) = 1.0 - 0.8 * 0.0675 = 0.946 m^3
    assert metrics_payload["block_count"] == 2
    assert metrics_payload["block_volume_statistics"]["total_m3"] == pytest.approx(0.946, abs=1e-6)
    assert metrics_payload["boundary_roles"]["EXCAVATION_FREE_FACE"]["face_count"] > 0
    assert metrics_payload["verification_gate_pass"] is True


def test_s4_missing_input_returns_failed_and_cli_nonzero(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.json"
    res = run_paper_experiment(missing, create_paper_run_config(), output_directory=tmp_path / "out")
    assert res.status == OperationStatus.FAILED
    assert any(d.code == "MODEL_FILE_NOT_FOUND" for d in res.diagnostics)

    code = cli_main([str(missing), "--output", str(tmp_path / "out_cli")])
    assert code == 1
    err_payload = json.loads(capsys.readouterr().err)
    assert err_payload["status"] == "failed"
