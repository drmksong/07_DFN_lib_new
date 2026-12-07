"""Authoritative P0 reference-case verification through the public API."""

from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.source import SourceModel
from tests.fixtures.assertions import assert_case
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.p0]


EXPECTED_CASES = (
    ("T00", (1.0,), 0),
    ("T01", (1.0,), 0),
    ("T02", (0.5, 0.5), 1),
    ("T03", (1.0,), 0),
    ("T04", (0.125,) * 8, 12),
    ("T05", (0.045, 0.275, 0.455, 0.225), 4),
    ("T06", (0.5, 0.000001, 0.499999), 2),
)


def _source_geometry(model: SourceModel) -> tuple[np.ndarray, ...]:
    return tuple(
        array
        for source in (*model.solid.boundary_faces, *model.joints)
        for array in (
            source.region.frame.origin_xyz,
            source.region.frame.basis_xyz,
            source.region.outer_loop_uv,
        )
    )


@pytest.mark.parametrize(
    ("case_id", "expected_volumes", "expected_interfaces"),
    EXPECTED_CASES,
)
def test_p0_reference_case(
    tmp_path: Path,
    case_id: str,
    expected_volumes: tuple[float, ...],
    expected_interfaces: int,
) -> None:
    source = reference_case(case_id)
    before = tuple(array.copy() for array in _source_geometry(source))
    config = system_config()
    output = tmp_path / f"result-{case_id}"

    result = reconstruct(source, config, output_directory=output)

    assert_case(
        result,
        expected_volumes=expected_volumes,
        expected_interfaces=expected_interfaces,
        config=config,
        volume_atol=1e-9,
    )
    for actual, expected in zip(_source_geometry(source), before, strict=True):
        np.testing.assert_array_equal(actual, expected)
        assert not actual.flags.writeable
    assert tuple(joint.source_id for joint in source.joints) == tuple(
        joint.source_id for joint in reference_case(case_id).joints
    )
