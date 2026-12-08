"""P1-03 system verification tests for coplanar overlay and contact rules (SV-C01..SV-C04)."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.application.config import Capabilities
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceJoint, SourceModel
from tests.fixtures.assertions import (
    assert_approved_artifacts,
    assert_case,
    block_volumes,
)
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p1_coplanar_config():
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            coplanar_overlaps=True,
        ),
        normalization_policy=replace(
            base.normalization_policy,
            allow_coplanar_consolidation=True,
        ),
    )


def _z_joint(
    source_id: str,
    loop_uv: list[tuple[float, float]],
    *,
    z: float = 0.5,
) -> SourceJoint:
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, z], dtype=float),
                basis_xyz=np.eye(3, dtype=float),
            ),
            outer_loop_uv=np.asarray(loop_uv, dtype=float),
        ),
    )


def test_sv_c01_duplicate_coplanar_joints_merge_and_preserve_sources(
    tmp_path: Path,
) -> None:
    cfg = _p1_coplanar_config()
    base_solid = reference_case("T01").solid
    j0 = _z_joint("J0", [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], z=0.5)
    j1 = _z_joint("J1", [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], z=0.5)
    model = SourceModel(
        solid=base_solid,
        joints=(j0, j1),
        length_unit="m",
        metadata={"case": "SV-C01"},
    )
    out_dir = tmp_path / "sv_c01"

    result = reconstruct(model, cfg, output_directory=out_dir)

    assert_case(result, expected_volumes=[0.5, 0.5], expected_interfaces=1, config=cfg)
    assert result.working_model is not None
    assert any(
        rec.operation_code == "COPLANAR_OVERLAY"
        for rec in result.working_model.change_records
    )
    assert result.validated_system is not None
    internal_interfaces = [
        iface
        for iface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
    ]
    assert len(internal_interfaces) == 1
    assert set(str(sid) for sid in internal_interfaces[0].source_ids) == {
        "J0",
        "J1",
    }
    assert_approved_artifacts(result, out_dir)


def test_sv_c02_partial_overlapping_patches_split_equally_and_preserve_sources(
    tmp_path: Path,
) -> None:
    cfg = _p1_coplanar_config()
    base_solid = reference_case("T01").solid
    j0 = _z_joint("J0", [(0.0, 0.0), (0.7, 0.0), (0.7, 1.0), (0.0, 1.0)], z=0.5)
    j1 = _z_joint("J1", [(0.3, 0.0), (1.0, 0.0), (1.0, 1.0), (0.3, 1.0)], z=0.5)
    model = SourceModel(
        solid=base_solid,
        joints=(j0, j1),
        length_unit="m",
        metadata={"case": "SV-C02"},
    )
    out_dir = tmp_path / "sv_c02"

    result = reconstruct(model, cfg, output_directory=out_dir)

    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    volumes = sorted(block_volumes(result, cfg))
    assert volumes == pytest.approx([0.5, 0.5], abs=1e-9)
    internal_sources = {
        str(sid)
        for iface in result.validated_system.interfaces
        if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
        for sid in iface.source_ids
    }
    assert internal_sources == {"J0", "J1"}
    assert_approved_artifacts(result, out_dir)


@pytest.mark.parametrize("gap", [1.0e-3, 1.0e-5, 1.0e-6])
def test_sv_c03_micro_gap_series_preserves_rock_bridge(
    tmp_path: Path,
    gap: float,
) -> None:
    cfg = _p1_coplanar_config()
    base_solid = reference_case("T01").solid
    half_gap = 0.5 * gap
    j0 = _z_joint(
        "J0",
        [(0.0, 0.0), (0.5 - half_gap, 0.0), (0.5 - half_gap, 1.0), (0.0, 1.0)],
        z=0.5,
    )
    j1 = _z_joint(
        "J1",
        [(0.5 + half_gap, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5 + half_gap, 1.0)],
        z=0.5,
    )
    model = SourceModel(
        solid=base_solid,
        joints=(j0, j1),
        length_unit="m",
        metadata={"case": f"SV-C03-{gap}"},
    )
    out_dir = tmp_path / f"sv_c03_{gap}"

    result = reconstruct(model, cfg, output_directory=out_dir)

    # Rock bridge (> 10 * epsilon_p) must be preserved: cube must NOT split into two 0.5 blocks.
    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    volumes = list(block_volumes(result, cfg))
    assert len(volumes) == 1
    assert volumes[0] == pytest.approx(1.0, abs=1e-9)


def test_sv_c04_zero_gap_edge_contact_closes_and_splits_block(
    tmp_path: Path,
) -> None:
    cfg = _p1_coplanar_config()
    base_solid = reference_case("T01").solid
    j0 = _z_joint("J0", [(0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0)], z=0.5)
    j1 = _z_joint("J1", [(0.5, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5, 1.0)], z=0.5)
    model = SourceModel(
        solid=base_solid,
        joints=(j0, j1),
        length_unit="m",
        metadata={"case": "SV-C04"},
    )
    out_dir = tmp_path / "sv_c04"

    result = reconstruct(model, cfg, output_directory=out_dir)

    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    volumes = sorted(block_volumes(result, cfg))
    assert volumes == pytest.approx([0.5, 0.5], abs=1e-9)


def test_sv_c01_p0_mode_rejects_duplicate_coplanar_joints(tmp_path: Path) -> None:
    cfg = system_config()
    base_solid = reference_case("T01").solid
    j0 = _z_joint("J0", [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], z=0.5)
    j1 = _z_joint("J1", [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], z=0.5)
    model = SourceModel(
        solid=base_solid,
        joints=(j0, j1),
        length_unit="m",
        metadata={"case": "SV-C01-P0"},
    )

    result = reconstruct(model, cfg, output_directory=tmp_path / "sv_c01_p0")

    assert result.status != OperationStatus.SUCCESS
