"""Regression tests for real multi-disc DFN + tunnel case (example_hdcloudjnt_tundemo_204)."""

import json
from pathlib import Path

import pytest

from rockblocks import (
    JsonModelReader,
    create_paper_run_config,
    occt_available,
    run_paper_experiment,
)
from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import OperationStatus

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]

_EXAMPLE_204 = Path(__file__).resolve().parents[2] / "examples" / "example_hdcloudjnt_tundemo_204.json"


def test_regression_dead_end_joint_degree2_edge_vertex(tmp_path: Path) -> None:
    """Dead-end joint touching a box edge leaves a valid degree-2 vertex shared by 2 faces."""
    assert _EXAMPLE_204.exists()
    data = json.loads(_EXAMPLE_204.read_text(encoding="utf-8"))
    all_joints = data["geometry"]["known_joints"]
    data["geometry"]["known_joints"] = all_joints[:6] + [all_joints[7]]

    in_path = tmp_path / "j7_subset.json"
    in_path.write_text(json.dumps(data), encoding="utf-8")

    model_res = JsonModelReader().read(in_path)
    assert model_res.status == OperationStatus.SUCCESS and model_res.value is not None

    recon = reconstruct(model_res.value, create_paper_run_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None, f"Diagnostics: {recon.diagnostics}"


def test_regression_example_tundemo_204_full_26_joints_and_tunnel(tmp_path: Path) -> None:
    """Full 26-joint multi-disc DFN + 38-sided concave tunnel must reconstruct, carve via OCCT, and export."""
    if not occt_available():
        pytest.skip("OCCT/CadQuery backend is required for concave 38-sided tunnel carving")
    assert _EXAMPLE_204.exists()
    out_dir = tmp_path / "out_204"
    res = run_paper_experiment(
        _EXAMPLE_204,
        create_paper_run_config(),
        output_directory=out_dir,
        occt_excavation=True,
        export_result_bundle=True,
    )
    assert res.status == OperationStatus.SUCCESS, f"Diagnostics: {res.diagnostics}"
    assert res.value is not None
    assert res.value.metrics is not None
    assert res.value.metrics.verification_gate_pass is True
    assert res.value.metrics.block_count >= 1
    assert 0.0 < res.value.metrics.block_volumes.total_m3 < 8000.0
    assert (out_dir / "vtk" / "visualization.vtm").exists()
    assert (out_dir / "paper_metrics" / "metrics.json").exists()
