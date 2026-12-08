"""P0 input-order and orientation representation invariance."""

from itertools import permutations
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import BoundaryRole
from tests.fixtures.assertions import (
    REFERENCE_REGIONS,
    assert_partition_equivalent,
    block_volumes,
    face_polygons,
    polygon_area_vector,
    require_approved,
)
from tests.fixtures.builders import (
    permute_model,
    reference_case,
    rename_source_ids,
    reverse_joint_orientations,
    reverse_model_orientation,
    rotate_polygon_starts,
    system_config,
)

pytestmark = [pytest.mark.system_verification, pytest.mark.p0]


EXPECTED_SIGNATURES = {
    "T02": ((0.5, 0.5), (1, 1), 1),
    "T04": ((0.125,) * 8, (3,) * 8, 12),
    "T05": ((0.045, 0.225, 0.275, 0.455), (2, 2, 2, 2), 4),
}


def _partition_signature(result, config) -> tuple:
    require_approved(result)
    assert result.validated_system is not None
    candidate = result.validated_system.candidate_system
    block_ids = tuple(int(block.block_id) for block in candidate.blocks)
    degrees = {block_id: 0 for block_id in block_ids}
    internal = tuple(
        interface
        for interface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in interface.boundary_roles
    )
    for interface in internal:
        assert interface.side_a.block_id is not None
        assert interface.side_b.block_id is not None
        degrees[int(interface.side_a.block_id)] += 1
        degrees[int(interface.side_b.block_id)] += 1
    return (
        tuple(float(v) for v in block_volumes(result, config)),
        tuple(sorted(degrees.values())),
        len(internal),
    )


def _assert_signature_close(actual: tuple, expected: tuple) -> None:
    actual_vols, actual_deg, actual_len = actual
    exp_vols, exp_deg, exp_len = expected
    assert actual_deg == exp_deg
    assert actual_len == exp_len
    np.testing.assert_allclose(actual_vols, exp_vols, rtol=1e-9, atol=1e-12)


def _assert_outward_shells(result) -> None:
    """Every approved block shell has positive signed volume (outward normals)."""
    system = result.validated_system.candidate_system
    polygons = face_polygons(result)
    shells = {int(shell.shell_id): shell for shell in system.shells}
    for block in system.blocks:
        shell = shells[int(block.outer_shell_id)]
        ref = polygons[int(shell.face_uses[0].face_id)][0]
        signed = 0.0
        for face_use in shell.face_uses:
            pts = polygons[int(face_use.face_id)]
            signed += face_use.orientation * float(
                np.dot(polygon_area_vector(pts), pts[0] - ref)
            ) / 3.0
        assert signed > 0.0, f"Block {int(block.block_id)} shell is not outward"


@pytest.mark.parametrize("case_id", ("T02", "T04", "T05"))
def test_sv_i01_joint_order_preserves_partition(
    tmp_path: Path,
    case_id: str,
) -> None:
    config = system_config()
    base = reference_case(case_id)

    for run_index, joint_order in enumerate(
        permutations(range(len(base.joints)))
    ):
        source = permute_model(
            base,
            boundary_order=tuple(reversed(range(6))),
            joint_order=joint_order,
        )
        result = reconstruct(
            source,
            config,
            output_directory=tmp_path / f"{case_id}-order-{run_index}",
        )

        _assert_signature_close(
            _partition_signature(result, config),
            EXPECTED_SIGNATURES[case_id],
        )
        assert_partition_equivalent(result, REFERENCE_REGIONS[case_id])


@pytest.mark.parametrize("offset", (1, 2, 3))
@pytest.mark.parametrize("case_id", ("T02", "T04", "T05"))
def test_sv_i02_polygon_start_preserves_partition(
    tmp_path: Path,
    case_id: str,
    offset: int,
) -> None:
    config = system_config()
    source = rotate_polygon_starts(reference_case(case_id), offset=offset)
    result = reconstruct(
        source,
        config,
        output_directory=tmp_path / f"{case_id}-loop-shift-{offset}",
    )

    _assert_signature_close(
        _partition_signature(result, config),
        EXPECTED_SIGNATURES[case_id],
    )
    assert_partition_equivalent(result, REFERENCE_REGIONS[case_id])


@pytest.mark.parametrize("case_id", ("T02", "T04", "T05"))
def test_sv_i03_orientation_reversal_preserves_partition(
    tmp_path: Path,
    case_id: str,
) -> None:
    config = system_config()
    source = reverse_model_orientation(reference_case(case_id))
    result = reconstruct(
        source,
        config,
        output_directory=tmp_path / f"{case_id}-orientation",
    )

    _assert_signature_close(
        _partition_signature(result, config),
        EXPECTED_SIGNATURES[case_id],
    )
    assert_partition_equivalent(result, REFERENCE_REGIONS[case_id])
    _assert_outward_shells(result)


@pytest.mark.parametrize("case_id", ("T02", "T04", "T05"))
def test_sv_i03_partial_joint_reversal_preserves_partition(
    tmp_path: Path,
    case_id: str,
) -> None:
    """Mixed input: only a subset of joints is reversed (04 §14)."""
    config = system_config()
    source = reverse_joint_orientations(reference_case(case_id), (0,))
    result = reconstruct(
        source,
        config,
        output_directory=tmp_path / f"{case_id}-partial-orientation",
    )

    _assert_signature_close(
        _partition_signature(result, config),
        EXPECTED_SIGNATURES[case_id],
    )
    assert_partition_equivalent(result, REFERENCE_REGIONS[case_id])
    _assert_outward_shells(result)


@pytest.mark.parametrize("case_id", ("T02", "T05"))
def test_sv_i04_source_id_rename_preserves_partition_and_provenance(
    tmp_path: Path,
    case_id: str,
) -> None:
    config = system_config()
    source = rename_source_ids(reference_case(case_id))
    result = reconstruct(
        source,
        config,
        output_directory=tmp_path / f"{case_id}-renamed",
    )

    _assert_signature_close(
        _partition_signature(result, config),
        EXPECTED_SIGNATURES[case_id],
    )
    assert_partition_equivalent(result, REFERENCE_REGIONS[case_id])
    require_approved(result)
    assert result.validated_system is not None
    joint_source_ids = {str(joint.source_id) for joint in source.joints}
    boundary_source_ids = {
        str(face.source_id) for face in source.solid.boundary_faces
    }
    interface_joint_ids = {
        str(source_id)
        for interface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in interface.boundary_roles
        for source_id in interface.source_ids
    }
    interface_exterior_ids = {
        str(source_id)
        for interface in result.validated_system.interfaces
        if BoundaryRole.ORIGINAL_EXTERIOR in interface.boundary_roles
        for source_id in interface.source_ids
    }
    assert interface_joint_ids == joint_source_ids
    assert interface_exterior_ids == boundary_source_ids
