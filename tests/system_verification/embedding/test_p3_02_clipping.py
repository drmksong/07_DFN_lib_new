"""Independent P3-02 system verification tests for finite fracture embedding."""

from collections import defaultdict
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import embed_fractures, reconstruct
from rockblocks.domain.enums import FracturePatchRole, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceJoint, SourceModel
from rockblocks.geometry.shapes import rectangle_to_polygon_region
from tests.fixtures.builders import reference_case, system_config, transform_model

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p3_config(
    *,
    allow_origin_shift: bool = False,
    allow_coordinate_changes: bool = False,
    concave_polygons: bool = False,
    faces_with_holes: bool = False,
    multiple_shells: bool = False,
    nonmanifold_contacts: bool = False,
):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            concave_polygons=concave_polygons,
            faces_with_holes=faces_with_holes,
            multiple_shells=multiple_shells,
            nonmanifold_contacts=nonmanifold_contacts,
            fracture_embedding=True,
        ),
        normalization_policy=replace(
            base.normalization_policy,
            allow_coordinate_changes=allow_coordinate_changes,
            allow_origin_shift=allow_origin_shift,
        ),
    )


def _polygon_area_3d(region: PolygonRegion) -> float:
    loop = np.asarray(region.outer_loop_uv, dtype=float)
    x = loop[:, 0]
    y = loop[:, 1]
    area = 0.5 * abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))
    for hole in region.hole_loops_uv:
        h = np.asarray(hole, dtype=float)
        hx = h[:, 0]
        hy = h[:, 1]
        area -= 0.5 * abs(float(np.sum(hx * np.roll(hy, -1) - np.roll(hx, -1) * hy)))
    return area


def _area_by_block(patches) -> dict[int, float]:
    totals: dict[int, float] = defaultdict(float)
    for patch in patches:
        totals[int(patch.block_id)] += _polygon_area_3d(patch.region)
    return dict(totals)


def _z_joint(
    source_id: str,
    loop_uv: list[tuple[float, float]],
    *,
    z: float = 0.5,
    holes_uv: tuple[np.ndarray, ...] = (),
) -> SourceJoint:
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, z], dtype=float),
                basis_xyz=np.eye(3, dtype=float),
            ),
            outer_loop_uv=np.asarray(loop_uv, dtype=float),
            hole_loops_uv=holes_uv,
        ),
    )


def _x_joint(source_id: str, *, x: float = 0.5, extent: float = 2.0) -> SourceJoint:
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([x, 0.5, 0.5], dtype=float),
                basis_xyz=np.array(
                    [
                        [0.0, 0.0, 1.0],
                        [1.0, 0.0, 0.0],
                        [0.0, 1.0, 0.0],
                    ],
                    dtype=float,
                ),
            ),
            outer_loop_uv=np.array(
                [
                    [-extent, -extent],
                    [extent, -extent],
                    [extent, extent],
                    [-extent, extent],
                ],
                dtype=float,
            ),
        ),
    )


def _triangle_joint(source_id: str, p0: np.ndarray, p1: np.ndarray, p2: np.ndarray) -> SourceJoint:
    u = p1 - p0
    u = u / np.linalg.norm(u)
    n = np.cross(p1 - p0, p2 - p0)
    n = n / np.linalg.norm(n)
    v = np.cross(n, u)
    basis = np.column_stack([u, v, n])
    loop_uv = np.array(
        [
            [0.0, 0.0],
            [float(np.dot(p1 - p0, u)), float(np.dot(p1 - p0, v))],
            [float(np.dot(p2 - p0, u)), float(np.dot(p2 - p0, v))],
        ],
        dtype=float,
    )
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=p0.copy(), basis_xyz=basis),
            outer_loop_uv=loop_uv,
        ),
    )


def test_sv_e01_internal_fracture_restoration_without_working_remnants(
    tmp_path: Path,
) -> None:
    cfg = _p3_config()
    solid = reference_case("T01").solid
    empty_model = SourceModel(solid=solid, joints=(), length_unit="m", metadata={"case": "SV-E01"})
    rec = reconstruct(empty_model, cfg, output_directory=tmp_path / "rec")
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None
    assert len(rec.validated_system.candidate_system.blocks) == 1

    internal_joint = _z_joint(
        "J_INT",
        [(0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75)],
        z=0.5,
    )
    full_source = SourceModel(
        solid=solid,
        joints=(internal_joint,),
        length_unit="m",
        metadata={"case": "SV-E01-embed"},
    )
    emb = embed_fractures(
        full_source,
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "emb",
    )
    assert emb.status == OperationStatus.SUCCESS
    assert emb.value is not None
    assert len(emb.value.patches) >= 1
    assert all(p.role == FracturePatchRole.INTERNAL for p in emb.value.patches)
    assert all(p.source_joint_id == SourceId("J_INT") for p in emb.value.patches)
    assert all(p.interface_face_id is None for p in emb.value.patches)
    assert sum(_polygon_area_3d(p.region) for p in emb.value.patches) == pytest.approx(0.25, abs=1e-9)


def test_sv_e02_distinguishes_through_shared_interface_and_internal_fracture(
    tmp_path: Path,
) -> None:
    cfg = _p3_config()
    solid = reference_case("T01").solid
    through_joint = _x_joint("J_THROUGH", x=0.5, extent=2.0)
    internal_joint = _z_joint(
        "J_INT",
        [(0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75)],
        z=0.5,
    )

    rec_model = SourceModel(
        solid=solid,
        joints=(through_joint,),
        length_unit="m",
        metadata={"case": "SV-E02-rec"},
    )
    rec = reconstruct(rec_model, cfg, output_directory=tmp_path / "rec")
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None
    assert len(rec.validated_system.candidate_system.blocks) == 2

    emb_model = SourceModel(
        solid=solid,
        joints=(through_joint, internal_joint),
        length_unit="m",
        metadata={"case": "SV-E02-emb"},
    )
    emb = embed_fractures(
        emb_model,
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "emb",
    )
    assert emb.status == OperationStatus.SUCCESS
    assert emb.value is not None

    through_patches = [p for p in emb.value.patches if p.source_joint_id == SourceId("J_THROUGH")]
    int_patches = [p for p in emb.value.patches if p.source_joint_id == SourceId("J_INT")]

    assert len(through_patches) >= 2
    assert all(p.role == FracturePatchRole.SHARED_INTERFACE for p in through_patches)
    assert all(p.interface_face_id is not None for p in through_patches)
    assert len({p.interface_face_id for p in through_patches}) == 1
    through_areas = _area_by_block(through_patches)
    assert len(through_areas) == 2
    assert sorted(through_areas.values()) == pytest.approx([1.0, 1.0], abs=1e-9)

    assert len(int_patches) >= 2
    assert all(p.role == FracturePatchRole.INTERNAL for p in int_patches)
    assert all(p.interface_face_id is None for p in int_patches)
    int_areas = _area_by_block(int_patches)
    assert len(int_areas) == 2
    assert sorted(int_areas.values()) == pytest.approx([0.125, 0.125], abs=1e-9)


def test_sv_e03_finite_joint_never_extends_beyond_source_bounds_and_handles_exposed_and_1d_contact(
    tmp_path: Path,
) -> None:
    cfg = _p3_config()
    solid = reference_case("T01").solid
    rec = reconstruct(
        SourceModel(solid=solid, joints=(), length_unit="m", metadata={"case": "SV-E03"}),
        cfg,
        output_directory=tmp_path / "rec",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    finite_int = _z_joint("J_FINITE", [(0.2, 0.3), (0.6, 0.3), (0.6, 0.8), (0.2, 0.8)], z=0.5)
    exposed = _z_joint("J_EXPOSED", [(0.1, 0.1), (0.5, 0.1), (0.5, 0.5), (0.1, 0.5)], z=0.0)
    edge_touch = _z_joint("J_EDGE", [(-1.0, 0.0), (0.0, 0.0), (0.0, 1.0), (-1.0, 1.0)], z=0.0)

    emb = embed_fractures(
        SourceModel(
            solid=solid,
            joints=(finite_int, exposed, edge_touch),
            length_unit="m",
            metadata={"case": "SV-E03-emb"},
        ),
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "emb",
    )
    assert emb.status == OperationStatus.SUCCESS
    assert emb.value is not None

    p_fin = [p for p in emb.value.patches if p.source_joint_id == SourceId("J_FINITE")]
    p_exp = [p for p in emb.value.patches if p.source_joint_id == SourceId("J_EXPOSED")]
    p_edg = [p for p in emb.value.patches if p.source_joint_id == SourceId("J_EDGE")]

    assert len(p_fin) >= 1 and all(p.role == FracturePatchRole.INTERNAL for p in p_fin)
    assert sum(_polygon_area_3d(p.region) for p in p_fin) == pytest.approx(0.2, abs=1e-9)

    assert len(p_exp) >= 1 and all(p.role == FracturePatchRole.EXPOSED for p in p_exp)
    assert sum(_polygon_area_3d(p.region) for p in p_exp) == pytest.approx(0.16, abs=1e-9)

    assert len(p_edg) == 0
    assert len(emb.value.lower_dimensional_contact_refs) >= 1


def test_p3_02_origin_shift_and_concave_hole_and_cavity_host_block_clipping(
    tmp_path: Path,
) -> None:
    cfg_shift = _p3_config(allow_origin_shift=True, allow_coordinate_changes=True)
    translation = (1.0e6, -1.0e6, 1.0e6)
    shifted_base = transform_model(reference_case("T01"), translation=translation)
    rec_shift = reconstruct(shifted_base, cfg_shift, output_directory=tmp_path / "rec_shift")
    assert rec_shift.status == OperationStatus.SUCCESS
    assert rec_shift.working_model is not None and rec_shift.validated_system is not None

    shifted_joint = SourceJoint(
        source_id=SourceId("J_SHIFT"),
        region=rectangle_to_polygon_region(
            LocalFrame(
                origin_xyz=np.array([1.0e6 + 0.5, -1.0e6 + 0.5, 1.0e6 + 0.5], dtype=float),
                basis_xyz=np.eye(3, dtype=float),
            ),
            width_m=0.5,
            height_m=0.5,
        ),
    )
    emb_shift = embed_fractures(
        SourceModel(
            solid=shifted_base.solid,
            joints=(shifted_joint,),
            length_unit="m",
            metadata={"case": "P3-02-shift"},
        ),
        rec_shift.working_model,
        rec_shift.validated_system,
        cfg_shift,
        output_directory=tmp_path / "emb_shift",
    )
    assert emb_shift.status == OperationStatus.SUCCESS
    assert emb_shift.value is not None
    assert len(emb_shift.value.patches) >= 1
    assert sum(_polygon_area_3d(p.region) for p in emb_shift.value.patches) == pytest.approx(
        0.25, abs=1e-9
    )
    assert all(np.max(np.abs(p.region.frame.origin_xyz)) <= 1.0 for p in emb_shift.value.patches)

    cfg_p2 = _p3_config(concave_polygons=True, faces_with_holes=True)
    rec_unit = reconstruct(
        SourceModel(solid=reference_case("T01").solid, joints=(), length_unit="m", metadata={}),
        cfg_p2,
        output_directory=tmp_path / "rec_p2",
    )
    assert rec_unit.status == OperationStatus.SUCCESS
    assert rec_unit.working_model is not None and rec_unit.validated_system is not None

    hole_cw = np.array([(0.3, 0.3), (0.3, 0.7), (0.7, 0.7), (0.7, 0.3)], dtype=float)
    holed_joint = _z_joint(
        "J_HOLE",
        [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)],
        z=0.5,
        holes_uv=(hole_cw,),
    )
    emb_hole = embed_fractures(
        SourceModel(
            solid=reference_case("T01").solid,
            joints=(holed_joint,),
            length_unit="m",
            metadata={},
        ),
        rec_unit.working_model,
        rec_unit.validated_system,
        cfg_p2,
        output_directory=tmp_path / "emb_hole",
    )
    assert emb_hole.status == OperationStatus.SUCCESS
    assert emb_hole.value is not None
    assert len(emb_hole.value.patches) >= 1
    assert sum(_polygon_area_3d(p.region) for p in emb_hole.value.patches) == pytest.approx(
        0.48, abs=1e-9
    )


def test_p3_02_cavity_host_block_excludes_cavity_from_internal_fracture(
    tmp_path: Path,
) -> None:
    cfg = _p3_config(multiple_shells=True, nonmanifold_contacts=True)
    solid = reference_case("T01").solid
    a = np.array([0.25, 0.25, 0.25], dtype=float)
    b = np.array([0.75, 0.25, 0.25], dtype=float)
    c = np.array([0.25, 0.75, 0.25], dtype=float)
    d = np.array([0.25, 0.25, 0.75], dtype=float)
    tet_joints = (
        _triangle_joint("J_ABC", a, b, c),
        _triangle_joint("J_ABD", a, b, d),
        _triangle_joint("J_ACD", a, c, d),
        _triangle_joint("J_BCD", b, c, d),
    )
    rec = reconstruct(
        SourceModel(solid=solid, joints=tet_joints, length_unit="m", metadata={"case": "SV-M01"}),
        cfg,
        output_directory=tmp_path / "rec_m01",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None
    assert len(rec.validated_system.candidate_system.blocks) == 2

    z_internal = _z_joint("J_Z375", [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)], z=0.375)
    emb = embed_fractures(
        SourceModel(
            solid=solid,
            joints=(*tet_joints, z_internal),
            length_unit="m",
            metadata={"case": "SV-M01-emb"},
        ),
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "emb_m01",
    )
    assert emb.status == OperationStatus.SUCCESS
    assert emb.value is not None

    z_patches = [p for p in emb.value.patches if p.source_joint_id == SourceId("J_Z375")]
    z_areas = _area_by_block(z_patches)
    assert len(z_areas) == 2
    # At z = 0.375 (similarity ratio 3/4 from apex D=(0.25,0.25,0.75)):
    # Cross-section area = 0.125 * (3/4)^2 = 0.0703125; host cavity block = 0.9296875
    assert sorted(z_areas.values()) == pytest.approx([0.0703125, 0.9296875], abs=1e-7)


def test_p3_02_uncertainty_band_returns_uncertain(tmp_path: Path) -> None:
    cfg = _p3_config()
    solid = reference_case("T01").solid
    rec = reconstruct(
        SourceModel(solid=solid, joints=(), length_unit="m", metadata={}),
        cfg,
        output_directory=tmp_path / "rec_unc",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    eps = cfg.tolerances.position_residual_m
    uncertain_joint = _z_joint(
        "J_UNC",
        [(0.1, 0.1), (0.5, 0.1), (0.5, 0.5), (0.1, 0.5)],
        z=5.0 * eps,
    )
    emb = embed_fractures(
        SourceModel(
            solid=solid,
            joints=(uncertain_joint,),
            length_unit="m",
            metadata={},
        ),
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "emb_unc",
    )
    assert emb.status == OperationStatus.UNCERTAIN
