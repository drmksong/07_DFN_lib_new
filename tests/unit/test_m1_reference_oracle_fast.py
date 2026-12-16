"""M1 tests: fast BSP split, adjacent-cell indexing, and reference oracle parity."""

from __future__ import annotations

import json
from pathlib import Path
import time

import pytest

from rockblocks.adapters.input.model_io import JsonModelReader
from rockblocks.geometry.backend import mlx_ops
from rockblocks.verification.reference_oracle import compute_reference_oracle
from tests.fixtures.builders import reference_case


@pytest.mark.parametrize("case_id", ("T00", "T01", "T02", "T03", "T04", "T05"))
def test_m1_reference_oracle_mlx_on_off_parity(
    monkeypatch: pytest.MonkeyPatch,
    case_id: str,
) -> None:
    src = reference_case(case_id)

    mlx_ops.mlx_availability.cache_clear()
    res_mlx = compute_reference_oracle(
        src.solid,
        src.joints,
        length_unit=src.length_unit,
    )

    monkeypatch.setenv("ROCKBLOCKS_DISABLE_MLX", "1")
    mlx_ops.mlx_availability.cache_clear()
    res_cpu = compute_reference_oracle(
        src.solid,
        src.joints,
        length_unit=src.length_unit,
    )
    mlx_ops.mlx_availability.cache_clear()

    assert res_mlx.expected_block_count == res_cpu.expected_block_count
    assert res_mlx.bsp_cell_count == res_cpu.bsp_cell_count
    assert res_mlx.retained_separating_wall_count == res_cpu.retained_separating_wall_count
    assert res_mlx.total_volume_m3 == pytest.approx(res_cpu.total_volume_m3, rel=1e-9, abs=1e-9)
    assert res_mlx.block_volumes_m3 == pytest.approx(res_cpu.block_volumes_m3, rel=1e-9, abs=1e-9)


def test_m1_tundemo_204_oracle_fast_and_conserves_volume() -> None:
    model_path = Path("examples/example_hdcloudjnt_tundemo_204.json")
    bundle = JsonModelReader().read_bundle(model_path).value
    assert bundle is not None
    src = bundle.source_model

    started = time.perf_counter()
    res = compute_reference_oracle(
        src.solid,
        src.joints,
        length_unit=src.length_unit,
    )
    elapsed = time.perf_counter() - started

    assert res.bsp_cell_count > 100
    assert res.total_volume_m3 == pytest.approx(8000.0, rel=1e-6, abs=1e-6)
    assert res.expected_block_count >= 1
    assert elapsed < 90.0


def test_m1_tundemo_204_large_finite_matches_infinite_bsp_count(tmp_path: Path) -> None:
    data = json.loads(
        Path("examples/example_hdcloudjnt_tundemo_204.json").read_text(encoding="utf-8")
    )
    for idx, joint in enumerate(data["geometry"]["known_joints"]):
        if idx in (2, 3, 4, 5) and joint.get("center_x") == 0:
            joint["center_x"] = 30.0
        joint["radius"] = 500.0
    large_path = tmp_path / "tundemo_204_large.json"
    large_path.write_text(json.dumps(data), encoding="utf-8")

    bundle = JsonModelReader().read_bundle(large_path).value
    assert bundle is not None
    src = bundle.source_model

    res = compute_reference_oracle(
        src.solid,
        src.joints,
        length_unit=src.length_unit,
    )
    assert res.expected_block_count == res.bsp_cell_count
    assert res.total_volume_m3 == pytest.approx(8000.0, rel=1e-6, abs=1e-6)
