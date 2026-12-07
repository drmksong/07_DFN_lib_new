"""P0 input-order and orientation representation invariance."""

from itertools import permutations
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import BoundaryRole
from tests.fixtures.assertions import block_volumes, require_approved
from tests.fixtures.builders import (
    permute_model,
    reference_case,
    rename_source_ids,
    reverse_model_orientation,
    rotate_polygon_starts,
    system_config,
)

pytestmark = [pytest.mark.system_verification, pytest.mark.p0]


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
        tuple(np.round(block_volumes(result, config), decimals=12)),
        tuple(sorted(degrees.values())),
        len(internal),
    )


@pytest.mark.parametrize(
    ("case_id", "expected_signature"),
    (
        ("T02", ((0.5, 0.5), (1, 1), 1)),
        ("T04", ((0.125,) * 8, (3,) * 8, 12)),
        ("T05", ((0.045, 0.225, 0.275, 0.455), (2, 2, 2, 2), 4)),
    ),
)
def test_sv_i01_joint_order_preserves_partition(
    tmp_path: Path,
    case_id: str,
    expected_signature: tuple,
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

        assert _partition_signature(result, config) == expected_signature


@pytest.mark.parametrize("case_id", ("T02", "T04", "T05"))
def test_sv_i02_polygon_start_preserves_partition(
    tmp_path: Path,
    case_id: str,
) -> None:
    config = system_config()
    source = rotate_polygon_starts(reference_case(case_id), offset=2)
    result = reconstruct(
        source,
        config,
        output_directory=tmp_path / f"{case_id}-loop-shift",
    )

    expected = {
        "T02": ((0.5, 0.5), (1, 1), 1),
        "T04": ((0.125,) * 8, (3,) * 8, 12),
        "T05": ((0.045, 0.225, 0.275, 0.455), (2, 2, 2, 2), 4),
    }
    assert _partition_signature(result, config) == expected[case_id]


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

    expected = {
        "T02": ((0.5, 0.5), (1, 1), 1),
        "T04": ((0.125,) * 8, (3,) * 8, 12),
        "T05": ((0.045, 0.225, 0.275, 0.455), (2, 2, 2, 2), 4),
    }
    assert _partition_signature(result, config) == expected[case_id]


def test_sv_i04_source_id_rename_preserves_partition_and_provenance(
    tmp_path: Path,
) -> None:
    config = system_config()
    source = rename_source_ids(reference_case("T05"))
    result = reconstruct(
        source,
        config,
        output_directory=tmp_path / "T05-renamed",
    )

    assert _partition_signature(
        result,
        config,
    ) == ((0.045, 0.225, 0.275, 0.455), (2, 2, 2, 2), 4)
    require_approved(result)
    assert result.validated_system is not None
    joint_source_ids = {
        str(joint.source_id)
        for joint in source.joints
    }
    interface_source_ids = {
        str(source_id)
        for interface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in interface.boundary_roles
        for source_id in interface.source_ids
    }
    assert interface_source_ids == joint_source_ids
