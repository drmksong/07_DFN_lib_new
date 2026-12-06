"""Local and global coordinate transforms."""

import numpy as np

from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.geometry import LocalFrame, Plane
from rockblocks.domain.results import OperationResult
from rockblocks.geometry.arrays import readonly_float_array


def _normalized(value: np.ndarray, name: str) -> np.ndarray:
    array = readonly_float_array(value, expected_shape=(3,))
    norm = float(np.linalg.norm(array))
    if norm == 0.0:
        raise ValueError(f"{name} must be non-zero")
    result = np.array(array / norm, dtype=np.float64)
    result.setflags(write=False)
    return result


def build_frame(
    plane: Plane,
    preferred_axis: np.ndarray | None = None,
) -> OperationResult[LocalFrame]:
    normal = readonly_float_array(
        plane.unit_normal_xyz,
        expected_shape=(3,),
    )
    normal_norm = float(np.linalg.norm(normal))
    if normal_norm == 0.0:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(),
        )
    normal = readonly_float_array(normal / normal_norm, expected_shape=(3,))

    if preferred_axis is not None:
        preferred = readonly_float_array(preferred_axis, expected_shape=(3,))
        candidate = preferred - float(np.dot(preferred, normal)) * normal
        candidate_norm = float(np.linalg.norm(candidate))
        if candidate_norm > 1e-12:
            u = readonly_float_array(candidate / candidate_norm, expected_shape=(3,))
        else:
            u = None
    else:
        u = None

    if u is None:
        coordinate_axes = (
            np.array([1.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0]),
            np.array([0.0, 0.0, 1.0]),
        )
        candidates = [
            axis - float(np.dot(axis, normal)) * normal
            for axis in coordinate_axes
        ]
        u = readonly_float_array(
            max(candidates, key=np.linalg.norm),
            expected_shape=(3,),
        )
        u_norm = float(np.linalg.norm(u))
        if u_norm <= 1e-12:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(),
            )
        u = readonly_float_array(u / u_norm, expected_shape=(3,))

    v = np.cross(normal, u)
    v_norm = float(np.linalg.norm(v))
    if v_norm <= 1e-12:
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(),
        )
    v = readonly_float_array(v / v_norm, expected_shape=(3,))

    basis = np.column_stack((u, v, normal)).astype(np.float64, copy=True)
    basis.setflags(write=False)
    frame = LocalFrame(
        origin_xyz=readonly_float_array(plane.origin_xyz, expected_shape=(3,)),
        basis_xyz=basis,
    )
    return OperationResult.ok(frame)


def points_to_local(
    points_xyz: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    points = readonly_float_array(points_xyz, expected_shape=(None, 3))
    origin = readonly_float_array(frame.origin_xyz, expected_shape=(3,))
    basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
    result = (points - origin) @ basis
    result.setflags(write=False)
    return result


def points_to_global(
    points_local: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    points = readonly_float_array(points_local, expected_shape=(None, 3))
    origin = readonly_float_array(frame.origin_xyz, expected_shape=(3,))
    basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
    result = points @ basis.T + origin
    result.setflags(write=False)
    return result


def vectors_to_local(
    vectors_xyz: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    vectors = readonly_float_array(vectors_xyz, expected_shape=(None, 3))
    basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
    result = vectors @ basis
    result.setflags(write=False)
    return result


def vectors_to_global(
    vectors_local: np.ndarray,
    frame: LocalFrame,
) -> np.ndarray:
    vectors = readonly_float_array(vectors_local, expected_shape=(None, 3))
    basis = readonly_float_array(frame.basis_xyz, expected_shape=(3, 3))
    result = vectors @ basis.T
    result.setflags(write=False)
    return result
