"""Internal array validation and read-only enforcement helpers for domain models."""

import numpy as np
from numpy.typing import ArrayLike


def _require_shape(
    array: np.ndarray,
    expected_shape: tuple[int | None, ...],
) -> np.ndarray:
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
    """Copy real numeric array data into a finite read-only float64 array."""
    source = np.asarray(value)
    if source.dtype.kind not in ("f", "i", "u"):
        raise ValueError("Floating-point array must contain numeric real values")
    try:
        array = np.array(source, dtype=np.float64, copy=True)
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
    """Copy exact integer array data into a read-only int64 array without truncation or overflow."""
    source = np.asarray(value)
    int64_info = np.iinfo(np.int64)
    if source.dtype.kind == "f":
        if not np.all(np.isfinite(source)):
            raise ValueError("Index array contains a non-finite value")
        if not np.all(source == np.trunc(source)):
            raise ValueError("Floating-point values cannot be converted to indices")
        if np.any(
            (source < float(int64_info.min)) | (source >= float(2**63))
        ):
            raise ValueError("Floating-point index overflows int64")
    elif source.dtype.kind == "u":
        if np.any(source > int64_info.max):
            raise ValueError("Unsigned integer index overflows int64")
    elif source.dtype.kind != "i":
        raise ValueError("Index array must contain integers")

    try:
        array = np.array(source, dtype=np.int64, copy=True)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Index array conversion failed") from exc
    _require_shape(array, expected_shape)
    array.setflags(write=False)
    return array


def require_finite(array: np.ndarray, *, name: str) -> None:
    """Verify all entries in a NumPy array are finite."""
    if not np.all(np.isfinite(array)):
        raise ValueError(f"{name} contains a non-finite value")
