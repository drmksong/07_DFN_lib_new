"""Local and global coordinate transforms."""

import numpy as np

from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.geometry import LocalFrame, Plane
from rockblocks.domain.results import OperationResult
from rockblocks.geometry.arrays import readonly_float_array


def _frame_failure(message: str) -> OperationResult[LocalFrame]:
    return OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code="INPUT_DEGENERATE_FACE",
                severity=Severity.ERROR,
                stage="geometry.transforms",
                message=message,
            ),
        ),
    )


def build_frame(
    plane: Plane,
    preferred_axis: np.ndarray | None = None,
) -> OperationResult[LocalFrame]:
    try:
        origin = readonly_float_array(plane.origin_xyz, expected_shape=(3,))
        normal = readonly_float_array(
            plane.unit_normal_xyz,
            expected_shape=(3,),
        )
    except ValueError as exc:
        return _frame_failure(str(exc))

    normal_norm = float(np.linalg.norm(normal))
    if normal_norm == 0.0:
        return _frame_failure("Plane normal must be non-zero")
    normal = readonly_float_array(normal / normal_norm, expected_shape=(3,))

    if preferred_axis is not None:
        try:
            preferred = readonly_float_array(preferred_axis, expected_shape=(3,))
        except ValueError as exc:
            return _frame_failure(str(exc))
        pref_norm = float(np.linalg.norm(preferred))
        if pref_norm > 0.0:
            preferred_unit = preferred / pref_norm
            candidate = (
                preferred_unit
                - float(np.dot(preferred_unit, normal)) * normal
            )
            candidate_norm = float(np.linalg.norm(candidate))
            if candidate_norm > 1e-12:
                u = readonly_float_array(
                    candidate / candidate_norm,
                    expected_shape=(3,),
                )
            else:
                u = None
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
            return _frame_failure("Could not construct tangent u-axis from plane normal")
        u = readonly_float_array(u / u_norm, expected_shape=(3,))

    v = np.cross(normal, u)
    v_norm = float(np.linalg.norm(v))
    if v_norm <= 1e-12:
        return _frame_failure("Could not construct orthogonal v-axis from plane normal")
    v = readonly_float_array(v / v_norm, expected_shape=(3,))

    basis = np.column_stack((u, v, normal)).astype(np.float64, copy=True)
    basis.setflags(write=False)
    try:
        frame = LocalFrame(
            origin_xyz=origin,
            basis_xyz=basis,
        )
    except ValueError as exc:
        return _frame_failure(str(exc))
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
