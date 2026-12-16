"""Phase R1 tests: MLX broad-phase helpers, CPU fallback equivalence, and hotspots."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import OperationStatus
from rockblocks.geometry.backend import mlx_ops
from tests.fixtures.builders import reference_case, system_config


def test_r1_batch_aabb_overlap_pairs_matches_cpu_and_handles_tiling(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = np.random.default_rng(42)
    # Use > 256 items so MLX tiling (_TILE_SIZE=256) is exercised.
    mins = rng.uniform(-50.0, 50.0, size=(310, 3))
    spans = rng.uniform(0.5, 4.0, size=(310, 3))
    maxs = mins + spans

    mlx_ops.mlx_availability.cache_clear()
    mlx_pairs = mlx_ops.batch_aabb_overlap_pairs(mins, maxs, margin=1e-4)

    monkeypatch.setenv("ROCKBLOCKS_DISABLE_MLX", "1")
    mlx_ops.mlx_availability.cache_clear()
    cpu_pairs = mlx_ops.batch_aabb_overlap_pairs(mins, maxs, margin=1e-4)
    mlx_ops.mlx_availability.cache_clear()

    assert len(mlx_pairs) == len(set(mlx_pairs))
    assert all(i < j for i, j in mlx_pairs)
    # Conservative float32 GPU broad-phase must be a superset of float64 CPU pairs
    # (and for well-separated random boxes, identical).
    assert set(cpu_pairs).issubset(set(mlx_pairs))
    assert set(mlx_pairs) == set(cpu_pairs)


def test_r1_batch_points_in_aabb_candidates_matches_cpu_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rng = np.random.default_rng(7)
    block_mins = rng.uniform(-10.0, 10.0, size=(40, 3))
    block_maxs = block_mins + rng.uniform(1.0, 5.0, size=(40, 3))
    points = rng.uniform(-12.0, 14.0, size=(60, 3))

    mlx_ops.mlx_availability.cache_clear()
    mlx_cands = mlx_ops.batch_points_in_aabb_candidates(
        points, block_mins, block_maxs, margin=1e-4
    )

    monkeypatch.setenv("ROCKBLOCKS_DISABLE_MLX", "1")
    mlx_ops.mlx_availability.cache_clear()
    cpu_cands = mlx_ops.batch_points_in_aabb_candidates(
        points, block_mins, block_maxs, margin=1e-4
    )
    mlx_ops.mlx_availability.cache_clear()

    assert len(mlx_cands) == len(cpu_cands) == 60
    for gpu_list, cpu_list in zip(mlx_cands, cpu_cands):
        assert set(cpu_list).issubset(set(gpu_list))
        assert gpu_list == sorted(gpu_list)


def test_r1_batch_plane_polygon_distance_filter_keeps_intersecting_and_drops_separated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    poly0 = np.array([[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 2.0, 0.0], [0.0, 2.0, 0.0]])
    poly1 = np.array([[1.0, -1.0, -1.0], [1.0, 3.0, -1.0], [1.0, 3.0, 1.0], [1.0, -1.0, 1.0]])
    poly2 = np.array([[0.0, 0.0, 5.0], [2.0, 0.0, 5.0], [2.0, 2.0, 5.0], [0.0, 2.0, 5.0]])
    normals = np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]])
    offsets = np.array([0.0, 1.0, 5.0])

    mlx_ops.mlx_availability.cache_clear()
    kept_mlx = mlx_ops.batch_plane_polygon_distance_filter(
        [poly0, poly1, poly2], normals, offsets, margin=1e-4
    )

    monkeypatch.setenv("ROCKBLOCKS_DISABLE_MLX", "1")
    mlx_ops.mlx_availability.cache_clear()
    kept_cpu = mlx_ops.batch_plane_polygon_distance_filter(
        [poly0, poly1, poly2], normals, offsets, margin=1e-4
    )
    mlx_ops.mlx_availability.cache_clear()

    assert (0, 1) in kept_mlx
    assert (0, 2) not in kept_mlx
    assert set(kept_mlx) == set(kept_cpu)


@pytest.mark.parametrize("case_id", ("T02", "T04", "T05"))
def test_r1_reconstruct_equivalence_with_and_without_mlx(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    case_id: str,
) -> None:
    cfg = system_config()
    src = reference_case(case_id)

    mlx_ops.mlx_availability.cache_clear()
    res_mlx = reconstruct(src, cfg, output_directory=tmp_path / f"{case_id}_mlx")

    monkeypatch.setenv("ROCKBLOCKS_DISABLE_MLX", "1")
    mlx_ops.mlx_availability.cache_clear()
    res_cpu = reconstruct(src, cfg, output_directory=tmp_path / f"{case_id}_cpu")
    mlx_ops.mlx_availability.cache_clear()

    assert res_mlx.status == OperationStatus.SUCCESS
    assert res_cpu.status == OperationStatus.SUCCESS
    assert len(res_mlx.candidate_system.blocks) == len(res_cpu.candidate_system.blocks)
    assert len(res_mlx.candidate_system.arrangement.faces) == len(
        res_cpu.candidate_system.arrangement.faces
    )
