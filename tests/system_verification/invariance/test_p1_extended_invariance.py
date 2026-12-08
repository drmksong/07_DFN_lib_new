"""P1 extended invariance tests (SV-I01..I04 on coplanar and multi-surface cases)."""

from dataclasses import replace
from itertools import permutations
from pathlib import Path

import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from tests.fixtures.assertions import block_volumes, require_approved
from tests.fixtures.builders import (
    permute_model,
    rename_source_ids,
    reverse_model_orientation,
    rotate_polygon_starts,
    system_config,
)
from tests.system_verification.coplanar.test_p1_coplanar_cases import _z_joint
from tests.system_verification.multi_surface.test_p1_multi_surface_cases import (
    _p1_multi_config,
    _plane_joint,
)
from tests.fixtures.builders import reference_case
from rockblocks.domain.source import SourceModel

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p1_full_config():
    base = _p1_multi_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            coplanar_overlaps=True,
        ),
        normalization_policy=replace(
            base.normalization_policy,
            allow_coordinate_changes=True,
            allow_coplanar_consolidation=True,
        ),
    )


def _make_sv_d01_model() -> SourceModel:
    return SourceModel(
        solid=reference_case("T01").solid,
        joints=(
            _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
            _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
            _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
            _plane_joint("J3", (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
        ),
        length_unit="m",
        metadata={"case": "SV-D01-invariance"},
    )


def _sv_c02_model() -> SourceModel:
    base_solid = reference_case("T01").solid
    j0 = _z_joint("J0", [(0.0, 0.0), (0.7, 0.0), (0.7, 1.0), (0.0, 1.0)], z=0.5)
    j1 = _z_joint("J1", [(0.3, 0.0), (1.0, 0.0), (1.0, 1.0), (0.3, 1.0)], z=0.5)
    return SourceModel(
        solid=base_solid,
        joints=(j0, j1),
        length_unit="m",
        metadata={"case": "SV-C02-invariance"},
    )


def test_p1_sv_i01_joint_order_invariance_coplanar_and_multi_surface(
    tmp_path: Path,
) -> None:
    cfg = _p1_full_config()

    c02_base = _sv_c02_model()
    for idx, order in enumerate(permutations(range(len(c02_base.joints)))):
        res = reconstruct(
            permute_model(c02_base, joint_order=order),
            cfg,
            output_directory=tmp_path / f"c02-perm-{idx}",
        )
        require_approved(res)
        assert sorted(block_volumes(res, cfg)) == pytest.approx([0.5, 0.5], abs=1e-9)

    d01_base = _make_sv_d01_model()
    ref_res = reconstruct(d01_base, cfg, output_directory=tmp_path / "d01-ref")
    require_approved(ref_res)
    ref_vols = sorted(block_volumes(ref_res, cfg))
    assert len(ref_vols) == 14

    for idx, order in enumerate(((3, 2, 1, 0), (1, 3, 0, 2))):
        res = reconstruct(
            permute_model(d01_base, joint_order=order),
            cfg,
            output_directory=tmp_path / f"d01-perm-{idx}",
        )
        require_approved(res)
        assert sorted(block_volumes(res, cfg)) == pytest.approx(ref_vols, abs=1e-9)


def test_p1_sv_i02_i03_i04_coplanar_and_multi_surface_invariance(
    tmp_path: Path,
) -> None:
    cfg = _p1_full_config()

    for name, model, expected_vols in (
        ("c02", _sv_c02_model(), [0.5, 0.5]),
        ("d01", _make_sv_d01_model(), None),
    ):
        if expected_vols is None:
            ref = reconstruct(model, cfg, output_directory=tmp_path / f"{name}-ref")
            require_approved(ref)
            expected_vols = sorted(block_volumes(ref, cfg))

        # SV-I02: polygon start rotation
        rot = reconstruct(
            rotate_polygon_starts(model, offset=2),
            cfg,
            output_directory=tmp_path / f"{name}-rot",
        )
        require_approved(rot)
        assert sorted(block_volumes(rot, cfg)) == pytest.approx(expected_vols, abs=1e-9)

        # SV-I03: full orientation reversal
        rev = reconstruct(
            reverse_model_orientation(model),
            cfg,
            output_directory=tmp_path / f"{name}-rev",
        )
        require_approved(rev)
        assert sorted(block_volumes(rev, cfg)) == pytest.approx(expected_vols, abs=1e-9)

        # SV-I04: source ID rename
        renamed_model = rename_source_ids(model)
        ren = reconstruct(
            renamed_model,
            cfg,
            output_directory=tmp_path / f"{name}-ren",
        )
        require_approved(ren)
        assert sorted(block_volumes(ren, cfg)) == pytest.approx(expected_vols, abs=1e-9)
        expected_joint_ids = {str(j.source_id) for j in renamed_model.joints}
        actual_joint_ids = {
            str(sid)
            for iface in ren.validated_system.interfaces
            if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
            for sid in iface.source_ids
        }
        assert actual_joint_ids == expected_joint_ids
