"""Phase R2 tests: profiling benchmark runner and report generation."""

from __future__ import annotations

import json
from pathlib import Path
import shutil

import pytest

from rockblocks.application import benchmark


def test_r2_benchmark_rejects_tmp_and_root_output() -> None:
    with pytest.raises(ValueError):
        benchmark._validate_output_directory("/tmp/rockblocks_bench")
    with pytest.raises(ValueError):
        benchmark._validate_output_directory("/")


def test_r2_benchmark_compare_mlx_writes_summary_and_report() -> None:
    work_dir = Path("out/_test_r2_benchmark")
    shutil.rmtree(work_dir, ignore_errors=True)
    model_path = work_dir / "mini_model.json"
    out_dir = work_dir / "bench"
    work_dir.mkdir(parents=True, exist_ok=True)
    try:
        model_path.write_text(
            json.dumps(
                {
                    "case_name": "R2 Bench Mini",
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
        rc = benchmark.main([
            str(model_path),
            "--output",
            str(out_dir),
            "--compare-mlx",
            "--top-n",
            "10",
        ])
        assert rc == 0
        summary = json.loads(
            (out_dir / "benchmark_summary.json").read_text(encoding="utf-8")
        )
        assert len(summary["runs"]) == 2
        assert summary["mlx_speed_ratio"] is not None
        for run in summary["runs"]:
            assert run["status"] == "success"
            assert run["check_timings_s"]
            assert len(run["hotspots"]["rockblocks"]) > 0
        report_md = (out_dir / "benchmark_report.md").read_text(encoding="utf-8")
        assert "RockBlocks R2 Phase Benchmark" in report_md
        assert "MLX Speed Ratio" in report_md
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
