"""Conservative MLX broad-phase helpers for Apple Silicon."""

from __future__ import annotations

from functools import lru_cache
import os
from collections.abc import Sequence

import numpy as np


MLX_MIN_MARGIN_M = 1e-4
_TILE_SIZE = 256


@lru_cache(maxsize=1)
def mlx_availability() -> bool:
    """Return whether MLX is available and can create float32 arrays."""
    if os.environ.get("ROCKBLOCKS_DISABLE_MLX", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }:
        return False
    try:
        import mlx.core as mx

        mx.array(np.zeros((1, 3), dtype=np.float32))
        if hasattr(mx, "metal") and hasattr(mx.metal, "is_available"):
            if not bool(mx.metal.is_available()):
                return False
        return True
    except (ImportError, AttributeError, RuntimeError, TypeError, ValueError):
        return False


def _conservative_margin(margin: float) -> float:
    value = float(margin)
    if not np.isfinite(value) or value < 0.0:
        raise ValueError("margin must be finite and non-negative")
    return max(value, MLX_MIN_MARGIN_M)


def _cpu_aabb_overlap_pairs(
    mins: np.ndarray,
    maxs: np.ndarray,
    *,
    margin: float,
) -> list[tuple[int, int]]:
    pairs: list[tuple[int, int]] = []
    for first in range(mins.shape[0]):
        for second in range(first + 1, mins.shape[0]):
            if np.all(maxs[first] + margin >= mins[second]) and np.all(
                maxs[second] + margin >= mins[first]
            ):
                pairs.append((first, second))
    return pairs


def batch_aabb_overlap_pairs(
    mins: np.ndarray,
    maxs: np.ndarray,
    *,
    margin: float = MLX_MIN_MARGIN_M,
) -> list[tuple[int, int]]:
    """Return conservative AABB overlap pairs using MLX when available."""
    minimum = np.asarray(mins, dtype=np.float64)
    maximum = np.asarray(maxs, dtype=np.float64)
    if minimum.ndim != 2 or maximum.ndim != 2 or minimum.shape != maximum.shape:
        raise ValueError("mins and maxs must have the same (N, 3) shape")
    if minimum.shape[1] != 3:
        raise ValueError("mins and maxs must have shape (N, 3)")
    conservative_margin = _conservative_margin(margin)
    if minimum.shape[0] < 2:
        return []
    if not mlx_availability():
        return _cpu_aabb_overlap_pairs(
            minimum,
            maximum,
            margin=conservative_margin,
        )

    try:
        import mlx.core as mx

        minimum32 = minimum.astype(np.float32)
        maximum32 = maximum.astype(np.float32)
        minimum_mx = mx.array(minimum32)
        maximum_mx = mx.array(maximum32)
        pairs: list[tuple[int, int]] = []
        count = minimum.shape[0]
        for first_start in range(0, count, _TILE_SIZE):
            first_stop = min(first_start + _TILE_SIZE, count)
            first_indices = np.arange(first_start, first_stop)
            for second_start in range(first_start + 1, count, _TILE_SIZE):
                second_stop = min(second_start + _TILE_SIZE, count)
                second_indices = np.arange(second_start, second_stop)
                first_mins = minimum_mx[first_start:first_stop]
                second_mins = minimum_mx[second_start:second_stop]
                first_maxs = maximum_mx[first_start:first_stop]
                second_maxs = maximum_mx[second_start:second_stop]
                overlap = (
                    np.asarray(
                        mx.all(
                            first_maxs[:, None, :] + conservative_margin
                            >= second_mins[None, :, :],
                            axis=-1,
                        )
                    )
                    & np.asarray(
                        mx.all(
                            second_maxs[None, :, :] + conservative_margin
                            >= first_mins[:, None, :],
                            axis=-1,
                        )
                    )
                )
                local_rows, local_cols = np.where(overlap)
                for row, col in zip(local_rows.tolist(), local_cols.tolist()):
                    first = first_start + row
                    second = second_start + col
                    if first < second:
                        pairs.append((first, second))
        return pairs
    except (ImportError, AttributeError, RuntimeError, TypeError, ValueError):
        return _cpu_aabb_overlap_pairs(
            minimum,
            maximum,
            margin=conservative_margin,
        )


def batch_points_in_aabb_candidates(
    points_xyz: np.ndarray,
    block_mins: np.ndarray,
    block_maxs: np.ndarray,
    *,
    margin: float = MLX_MIN_MARGIN_M,
) -> list[list[int]]:
    """Return conservative AABB candidate block indices for every point."""
    points = np.asarray(points_xyz, dtype=np.float64)
    minimum = np.asarray(block_mins, dtype=np.float64)
    maximum = np.asarray(block_maxs, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("points_xyz must have shape (P, 3)")
    if minimum.ndim != 2 or maximum.ndim != 2 or minimum.shape != maximum.shape:
        raise ValueError("block_mins and block_maxs must have the same (N, 3) shape")
    if minimum.shape[1] != 3:
        raise ValueError("block_mins and block_maxs must have shape (N, 3)")
    conservative_margin = _conservative_margin(margin)
    if points.shape[0] == 0:
        return []

    candidates = [
        [] for _ in range(points.shape[0])
    ]
    if not mlx_availability():
        for point_index, point in enumerate(points):
            candidates[point_index] = [
                block_index
                for block_index in range(minimum.shape[0])
                if np.all(point + conservative_margin >= minimum[block_index])
                and np.all(point - conservative_margin <= maximum[block_index])
            ]
        return candidates

    try:
        import mlx.core as mx

        points_mx = mx.array(points.astype(np.float32))
        minimum_mx = mx.array(minimum.astype(np.float32))
        maximum_mx = mx.array(maximum.astype(np.float32))
        for point_start in range(0, points.shape[0], _TILE_SIZE):
            point_stop = min(point_start + _TILE_SIZE, points.shape[0])
            for block_start in range(0, minimum.shape[0], _TILE_SIZE):
                block_stop = min(block_start + _TILE_SIZE, minimum.shape[0])
                overlap = (
                    np.asarray(
                        mx.all(
                            points_mx[point_start:point_stop, None, :]
                            + conservative_margin
                            >= minimum_mx[block_start:block_stop][None, :, :],
                            axis=-1,
                        )
                    )
                    & np.asarray(
                        mx.all(
                            points_mx[point_start:point_stop, None, :]
                            - conservative_margin
                            <= maximum_mx[block_start:block_stop][None, :, :],
                            axis=-1,
                        )
                    )
                )
                local_rows, local_cols = np.where(overlap)
                for row, col in zip(local_rows.tolist(), local_cols.tolist()):
                    candidates[point_start + row].append(block_start + col)
        for point_candidates in candidates:
            point_candidates.sort()
        return candidates
    except (ImportError, AttributeError, RuntimeError, TypeError, ValueError):
        candidates = [
            [] for _ in range(points.shape[0])
        ]
        for point_index, point in enumerate(points):
            candidates[point_index] = [
                block_index
                for block_index in range(minimum.shape[0])
                if np.all(point + conservative_margin >= minimum[block_index])
                and np.all(point - conservative_margin <= maximum[block_index])
            ]
        return candidates


def batch_plane_polygon_distance_filter(
    points_xyz: np.ndarray | Sequence[np.ndarray] | None = None,
    plane_normals: np.ndarray | None = None,
    plane_offsets: np.ndarray | None = None,
    *,
    candidate_pairs: Sequence[tuple[int, int]] | None = None,
    margin: float = MLX_MIN_MARGIN_M,
    polygon_points: np.ndarray | Sequence[np.ndarray] | None = None,
    points: np.ndarray | Sequence[np.ndarray] | None = None,
    normals: np.ndarray | None = None,
    offsets: np.ndarray | None = None,
    pairs: Sequence[tuple[int, int]] | None = None,
) -> list[tuple[int, int]]:
    """Filter plane-separated polygon pairs conservatively."""
    conservative_margin = _conservative_margin(margin)
    if polygon_points is not None:
        points_xyz = polygon_points
    elif points is not None:
        points_xyz = points
    if normals is not None:
        plane_normals = normals
    if offsets is not None:
        plane_offsets = offsets
    if pairs is not None and candidate_pairs is None:
        candidate_pairs = pairs
    if points_xyz is None or plane_normals is None or plane_offsets is None:
        raise ValueError(
            "points_xyz, plane_normals, and plane_offsets are required"
        )

    if isinstance(points_xyz, np.ndarray) and points_xyz.ndim == 3:
        polygons = [
            np.asarray(points_xyz[index], dtype=np.float64)
            for index in range(points_xyz.shape[0])
        ]
    elif isinstance(points_xyz, Sequence) and not isinstance(points_xyz, np.ndarray):
        polygons = [
            np.asarray(points, dtype=np.float64)
            for points in points_xyz
        ]
    elif isinstance(points_xyz, np.ndarray) and points_xyz.ndim == 2:
        polygons = [np.asarray(points_xyz, dtype=np.float64)]
    else:
        raise ValueError("points_xyz must be polygon points or a (G, K, 3) array")

    normals = np.asarray(plane_normals, dtype=np.float64)
    offsets = np.asarray(plane_offsets, dtype=np.float64).reshape(-1)
    if normals.ndim != 2 or normals.shape[1] != 3:
        raise ValueError("plane_normals must have shape (G, 3)")
    if offsets.shape[0] != normals.shape[0]:
        raise ValueError("plane_offsets must have one value per plane normal")

    plane_count = normals.shape[0]
    if len(polygons) == 0 or plane_count == 0:
        return []

    if candidate_pairs is None:
        pairs = [
            (first, second)
            for first in range(min(len(polygons), plane_count))
            for second in range(first + 1, min(len(polygons), plane_count))
        ]
    else:
        pairs = [
            (int(first), int(second))
            for first, second in candidate_pairs
            if 0 <= int(first) < len(polygons)
            and 0 <= int(second) < len(polygons)
        ]

    valid_pairs = [
        (first, second)
        for first, second in pairs
        if first < len(polygons)
        and second < len(polygons)
        and first < plane_count
        and second < plane_count
        and polygons[first].size
        and polygons[second].size
    ]
    if not valid_pairs:
        return []

    k_max = max(
        (polygons[first].shape[0] for first, _second in valid_pairs),
        default=0,
    )
    k_max = max(
        k_max,
        max(
            (polygons[second].shape[0] for _first, second in valid_pairs),
            default=0,
        ),
    )
    if k_max == 0:
        return list(valid_pairs)

    padded = np.zeros((len(polygons), k_max, 3), dtype=np.float64)
    valid_mask = np.zeros((len(polygons), k_max), dtype=bool)
    for polygon_index, polygon in enumerate(polygons):
        point_count = polygon.shape[0]
        if point_count == 0:
            continue
        point_count = min(point_count, k_max)
        padded[polygon_index, :point_count] = polygon[:point_count]
        valid_mask[polygon_index, :point_count] = True

    def cpu_chunk(first_indices: np.ndarray, second_indices: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
        first_points = padded[first_indices]
        second_points = padded[second_indices]
        first_masks = valid_mask[first_indices]
        second_masks = valid_mask[second_indices]

        first_distances = (
            np.einsum(
                "bkd,bd->bk",
                first_points,
                normals[second_indices],
                optimize=True,
            )
            - offsets[second_indices][:, None]
        )
        second_distances = (
            np.einsum(
                "bkd,bd->bk",
                second_points,
                normals[first_indices],
                optimize=True,
            )
            - offsets[first_indices][:, None]
        )
        first_max = np.where(
            first_masks,
            first_distances,
            np.float64(-np.inf),
        ).max(axis=1)
        first_min = np.where(
            first_masks,
            first_distances,
            np.float64(np.inf),
        ).min(axis=1)
        second_max = np.where(
            second_masks,
            second_distances,
            np.float64(-np.inf),
        ).max(axis=1)
        second_min = np.where(
            second_masks,
            second_distances,
            np.float64(np.inf),
        ).min(axis=1)
        return first_min, first_max, second_min, second_max

    remaining: list[tuple[int, int]] = []
    pair_array = np.asarray(valid_pairs, dtype=np.int64)
    use_mlx = mlx_availability()
    if use_mlx:
        try:
            import mlx.core as mx

            padded_mx = mx.array(padded.astype(np.float32))
            normals_mx = mx.array(normals.astype(np.float32))
            offsets_mx = mx.array(offsets.astype(np.float32))
            valid_mask_mx = mx.array(valid_mask)

            for chunk_start in range(0, pair_array.shape[0], _TILE_SIZE):
                chunk_end = min(chunk_start + _TILE_SIZE, pair_array.shape[0])
                chunk = pair_array[chunk_start:chunk_end]
                first_indices = chunk[:, 0]
                second_indices = chunk[:, 1]

                first_mx_indices = mx.array(first_indices)
                second_mx_indices = mx.array(second_indices)
                first_points = mx.take(padded_mx, first_mx_indices, axis=0)
                second_points = mx.take(padded_mx, second_mx_indices, axis=0)
                first_masks = mx.take(valid_mask_mx, first_mx_indices, axis=0)
                second_masks = mx.take(valid_mask_mx, second_mx_indices, axis=0)
                second_normals = mx.take(normals_mx, second_mx_indices, axis=0)
                first_normals = mx.take(normals_mx, first_mx_indices, axis=0)
                second_offsets = mx.take(offsets_mx, second_mx_indices, axis=0)
                first_offsets = mx.take(offsets_mx, first_mx_indices, axis=0)

                first_distances = (
                    mx.sum(first_points * second_normals[:, None, :], axis=-1)
                    - second_offsets[:, None]
                )
                second_distances = (
                    mx.sum(second_points * first_normals[:, None, :], axis=-1)
                    - first_offsets[:, None]
                )
                neg_inf = mx.array(np.float32(-np.inf))
                pos_inf = mx.array(np.float32(np.inf))
                first_max = mx.max(
                    mx.where(first_masks, first_distances, neg_inf),
                    axis=1,
                )
                first_min = mx.min(
                    mx.where(first_masks, first_distances, pos_inf),
                    axis=1,
                )
                second_max = mx.max(
                    mx.where(second_masks, second_distances, neg_inf),
                    axis=1,
                )
                second_min = mx.min(
                    mx.where(second_masks, second_distances, pos_inf),
                    axis=1,
                )

                first_min_np = np.asarray(first_min)
                first_max_np = np.asarray(first_max)
                second_min_np = np.asarray(second_min)
                second_max_np = np.asarray(second_max)
                for local_index, (first, second) in enumerate(valid_pairs[chunk_start:chunk_end]):
                    separated_opposite = (
                        float(first_max_np[local_index]) < -conservative_margin
                        and float(second_min_np[local_index]) > conservative_margin
                    ) or (
                        float(first_min_np[local_index]) > conservative_margin
                        and float(second_max_np[local_index]) < -conservative_margin
                    )
                    if not separated_opposite:
                        remaining.append((first, second))
            return remaining
        except (ImportError, AttributeError, RuntimeError, TypeError, ValueError):
            use_mlx = False

    for chunk_start in range(0, pair_array.shape[0], _TILE_SIZE):
        chunk_end = min(chunk_start + _TILE_SIZE, pair_array.shape[0])
        chunk = pair_array[chunk_start:chunk_end]
        first_indices = chunk[:, 0]
        second_indices = chunk[:, 1]
        first_min_np, first_max_np, second_min_np, second_max_np = cpu_chunk(
            first_indices,
            second_indices,
        )
        for local_index, (first, second) in enumerate(valid_pairs[chunk_start:chunk_end]):
            separated_opposite = (
                float(first_max_np[local_index]) < -conservative_margin
                and float(second_min_np[local_index]) > conservative_margin
            ) or (
                float(first_min_np[local_index]) > conservative_margin
                and float(second_max_np[local_index]) < -conservative_margin
            )
            if not separated_opposite:
                remaining.append((first, second))
    return remaining
