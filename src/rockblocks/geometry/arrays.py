"""Geometry array validation utilities."""

import numpy as np
from numpy.typing import ArrayLike


def _require_shape(array: np.ndarray, expected_shape: tuple[int | None, ...]) -> np.ndarray:
    if array.ndim != len(expected_shape):
        raise ValueError(
            f"Expected {len(expected_shape)} dimensions, got {array.ndim}"
        )
    for axis, expected in enumerate(expected_shape):
        if expected is not None and array.shape[axis] != expected:
            raise ValueError(
                f"Expected axis {axis} length {expected}, got {array.shape[axis]}"
            )
    return array


def readonly_float_array(
    value: ArrayLike,
    *,
    expected_shape: tuple[int | None, ...],
) -> np.ndarray:
    try:
        array = np.array(value, dtype=np.float64, copy=True)
    except (TypeError, ValueError) as exc:
        raise ValueError("Floating-point array conversion failed") from exc
    _require_shape(array, expected_shape)
    if not np.all(np.isfinite(array)):
        raise ValueError("Array contains a non-finite value")
    array.setflags(write=False)
    return array


def readonly_index_array(
    value: ArrayLike,
    *,
    expected_shape: tuple[int | None, ...],
) -> np.ndarray:
    source = np.asarray(value)
    if source.dtype.kind == "f":
        if not np.all(np.isfinite(source)):
            raise ValueError("Index array contains a non-finite value")
        if not np.all(source == np.trunc(source)):
            raise ValueError("Floating-point values cannot be converted to indices")
    elif source.dtype.kind not in ("i", "u"):
        raise ValueError("Index array must contain integers")

    try:
        array = np.array(source, dtype=np.int64, copy=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Index array conversion failed") from exc
    _require_shape(array, expected_shape)
    array.setflags(write=False)
    return array


def require_finite(array: np.ndarray, *, name: str) -> None:
    if not np.all(np.isfinite(array)):
        raise ValueError(f"{name} contains a non-finite value")
