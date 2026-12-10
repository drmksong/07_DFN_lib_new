"""Independent P4-03 system verification tests for post-excavation validation and fracture embedding (SV-X05)."""

from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import (
    excavate_and_validate,
    excavate_sequence,
    reconstruct,
)
from rockblocks.domain.enums import BoundaryRole, FracturePatchRole, OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceBoundaryFace, SourceJoint, SourceModel, SourceSolid
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.assertions import block_volumes
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p4_config(*, fracture_embedding: bool = True, multiple_shells: bool = False):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            excavation=True,
            fracture_embedding=fracture_embedding,
            multiple_shells=multiple_shells,
            concave_polygons=True,
            faces_with_holes=True,
        ),
    )


def _box_solid(
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    zmin: float,
    zmax: float,
    *,
    prefix: str = "exc",
) -> SourceSolid:
    def _face(sid: str, origin, u_axis, v_axis, w_axis, u_len: float, v_len: float):
        basis = np.column_stack([u_axis, v_axis, w_axis]).astype(float)
        loop = np.array(
            [[0.0, 0.0], [u_len, 0.0], [u_len, v_len], [0.0, v_len]],
            dtype=float,
        )
        return SourceBoundaryFace(
            source_id=SourceId(sid),
            region=PolygonRegion(
                frame=LocalFrame(origin_xyz=np.asarray(origin, dtype=float), basis_xyz=basis),
                outer_loop_uv=loop,
            ),
        )

    dx, dy, dz = xmax - xmin, ymax - ymin, zmax - zmin
    faces = (
        _face(f"{prefix}-xmin", [xmin, ymin, zmin], [0, 0, 1], [0, 1, 0], [-1, 0, 0], dz, dy),
        _face(f"{prefix}-xmax", [xmax, ymin, zmin], [0, 1, 0], [0, 0, 1], [1, 0, 0], dy, dz),
        _face(f"{prefix}-ymin", [xmin, ymin, zmin], [1, 0, 0], [0, 0, 1], [0, -1, 0], dx, dz),
        _face(f"{prefix}-ymax", [xmin, ymax, zmin], [0, 0, 1], [1, 0, 0], [0, 1, 0], dz, dx),
        _face(f"{prefix}-zmin", [xmin, ymin, zmin], [0, 1, 0], [1, 0, 0], [0, 0, -1], dy, dx),
        _face(f"{prefix}-zmax", [xmin, ymin, zmax], [1, 0, 0], [0, 1, 0], [0, 0, 1], dx, dy),
    )
    return SourceSolid(boundary_faces=faces)


def _z_joint(source_id: str, loop_uv: list[tuple[float, float]], *, z: float = 0.5) -> SourceJoint:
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


def _x_joint(source_id: str, *, x: float = 0.5) -> SourceJoint:
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([x, 0.5, 0.5], dtype=float),
                basis_xyz=np.array(
                    [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
                    dtype=float,
                ),
            ),
            outer_loop_uv=np.array(
                [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]],
                dtype=float,
            ),
        ),
    )


def _polygon_area(region: PolygonRegion) -> float:
    loop = np.asarray(region.outer_loop_uv, dtype=float)
    x, y = loop[:, 0], loop[:, 1]
    return 0.5 * abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))


def test_sv_x05_excavation_removes_joint_interface_separates_free_faces_and_embeds_internal_fracture(
    tmp_path: Path,
) -> None:
    cfg = _p4_config(fracture_embedding=True)
    solid = reference_case("T01").solid
    through_joint = _x_joint("J_THROUGH", x=0.5)
    # Finite internal joint [0.1, 0.9]^2 on z=0.5 (area 0.64)
    # After excavating x in [0.25, 0.75], remaining pieces are [0.1, 0.25]x[0.1, 0.9] (0.12) and [0.75, 0.9]x[0.1, 0.9] (0.12)
    internal_joint = _z_joint("J_INT", [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)], z=0.5)

    rec = reconstruct(
        SourceModel(solid=solid, joints=(through_joint,), length_unit="m", metadata={"case": "SV-X05"}),
        cfg,
        output_directory=tmp_path / "rec",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    exc_req = ExcavationRequest(
        stage_id="slot_x",
        excavation_solid=_box_solid(0.25, 0.75, -0.1, 1.1, -0.1, 1.1),
        length_unit="m",
    )
    full_source = SourceModel(
        solid=solid,
        joints=(through_joint, internal_joint),
        length_unit="m",
        metadata={"case": "SV-X05"},
    )
    out_dir = tmp_path / "exc_val"
    res = excavate_and_validate(
        rec.validated_system,
        exc_req,
        cfg,
        rec.working_model,
        output_directory=out_dir,
        source=full_source,
        embed_fractures_after=True,
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None

    val = res.value.validated_system
    # Two remaining blocks [0, 0.25] and [0.75, 1.0], each volume 0.25
    assert len(val.candidate_system.blocks) == 2
    volumes = sorted(
        block_volumes(
            replace(rec, validated_system=val, working_model=res.value.working_model),
            cfg,
        )
    )
    assert volumes == pytest.approx([0.25, 0.25], abs=1e-9)

    # Through joint x=0.5 completely removed -> zero JOINT_INTERFACE, two EXCAVATION_FREE_FACEs
    joint_ifaces = [
        iface for iface in val.interfaces if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
    ]
    free_ifaces = [
        iface for iface in val.interfaces if BoundaryRole.EXCAVATION_FREE_FACE in iface.boundary_roles
    ]
    assert len(joint_ifaces) == 0
    assert len(free_ifaces) == 2

    # Post-excavation fracture embedding
    emb = res.value.embedding
    assert emb is not None
    int_patches = [p for p in emb.patches if p.source_joint_id == SourceId("J_INT")]
    assert len(int_patches) >= 2
    assert all(p.role == FracturePatchRole.INTERNAL for p in int_patches)
    assert sum(_polygon_area(p.region) for p in int_patches) == pytest.approx(0.24, abs=1e-9)
    through_patches = [p for p in emb.patches if p.source_joint_id == SourceId("J_THROUGH")]
    assert len(through_patches) == 0


def test_p4_03_partial_interface_resplit_when_top_half_excavated(tmp_path: Path) -> None:
    cfg = _p4_config(fracture_embedding=False)
    solid = reference_case("T01").solid
    through_joint = _x_joint("J_THROUGH", x=0.5)

    rec_source = SourceModel(solid=solid, joints=(through_joint,), length_unit="m", metadata={})
    rec = reconstruct(
        rec_source,
        cfg,
        output_directory=tmp_path / "rec",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    # Excavate top-center slot [0.25, 0.75] x [-0.1, 1.1] x [0.5, 1.1]
    # Note: z=0.5..1.0 is removed around x=0.5, leaving bottom bridge z=0..0.5 with x=0.5 interface intact (area 0.5)
    exc_req = ExcavationRequest(
        stage_id="top_notch",
        excavation_solid=_box_solid(0.25, 0.75, -0.1, 1.1, 0.5, 1.1),
        length_unit="m",
    )
    res = excavate_and_validate(
        rec.validated_system,
        exc_req,
        cfg,
        rec.working_model,
        output_directory=tmp_path / "exc_partial",
        source=rec_source,
        embed_fractures_after=False,
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None

    val = res.value.validated_system
    assert len(val.candidate_system.blocks) == 2
    joint_ifaces = [
        iface for iface in val.interfaces if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
    ]
    assert len(joint_ifaces) == 1
    free_ifaces = [
        iface for iface in val.interfaces if BoundaryRole.EXCAVATION_FREE_FACE in iface.boundary_roles
    ]
    assert len(free_ifaces) >= 4


def test_p4_03_sequential_tunnel_excavation_with_directory_isolation_and_embedding(
    tmp_path: Path,
) -> None:
    cfg = _p4_config(fracture_embedding=True, multiple_shells=True)
    solid = reference_case("T01").solid
    # [0,1]^3 divided by x=0.5 into two blocks (0.5 each)
    through_joint = _x_joint("J_THROUGH", x=0.5)
    source = SourceModel(solid=solid, joints=(through_joint,), length_unit="m", metadata={"seq": "tunnel"})
    rec = reconstruct(source, cfg, output_directory=tmp_path / "rec")
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    # Advance a 12-sided tunnel (radius=0.15) along y in two contiguous stages: [0.0, 0.4] then [0.4, 0.8]
    t1 = tunnel_profile_to_solid(
        radius=0.15,
        n_sides=12,
        length=0.4,
        axis="y",
        center=(0.5, 0.2, 0.5),
    )
    t2 = tunnel_profile_to_solid(
        radius=0.15,
        n_sides=12,
        length=0.4,
        axis="y",
        center=(0.5, 0.6, 0.5),
    )
    seq_dir = tmp_path / "seq"
    seq_res = excavate_sequence(
        rec.validated_system,
        (
            ExcavationRequest(stage_id="advance_1", excavation_solid=t1, length_unit="m"),
            ExcavationRequest(stage_id="advance_2", excavation_solid=t2, length_unit="m"),
        ),
        cfg,
        rec.working_model,
        output_directory=seq_dir,
        source=source,
        embed_fractures_after=True,
    )
    assert seq_res.status == OperationStatus.SUCCESS
    assert seq_res.value is not None
    assert len(seq_res.value.steps) == 2

    # Check directory isolation
    assert (seq_dir / "step_001_advance_1").is_dir()
    assert (seq_dir / "step_002_advance_2").is_dir()

    final_step = seq_res.value.steps[-1]
    assert final_step.embedding is not None
    # Verify total remaining volume = 1.0 - 2 * 0.4 * (12 * 0.15^2 * sin(2*pi/12)/2)
    tunnel_area = 12 * (0.15**2) * np.sin(2.0 * np.pi / 12) / 2.0
    expected_total_vol = 1.0 - 0.8 * tunnel_area
    actual_total_vol = sum(
        block_volumes(
            replace(rec, validated_system=final_step.validated_system, working_model=final_step.working_model),
            cfg,
        )
    )
    assert actual_total_vol == pytest.approx(expected_total_vol, abs=1e-6)


def test_p4_03_disabled_excavation_capability_remains_unsupported(tmp_path: Path) -> None:
    cfg_off = system_config()
    solid = reference_case("T01").solid
    rec = reconstruct(
        SourceModel(solid=solid, joints=(), length_unit="m", metadata={}),
        cfg_off,
        output_directory=tmp_path / "rec",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    req = ExcavationRequest(
        stage_id="disabled",
        excavation_solid=_box_solid(0.2, 0.8, 0.2, 0.8, 0.2, 0.8),
        length_unit="m",
    )
    res = excavate_and_validate(
        rec.validated_system,
        req,
        cfg_off,
        rec.working_model,
        output_directory=tmp_path / "exc_disabled",
    )
    assert res.status == OperationStatus.UNSUPPORTED
