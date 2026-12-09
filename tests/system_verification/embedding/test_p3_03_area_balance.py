"""Independent P3-03 tests for SV-E04 area balance, shape history, and approval immutability."""

from dataclasses import replace
import json
import math
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import embed_fractures, reconstruct
from rockblocks.domain.enums import FracturePatchRole, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import GeometryRef, SourceId
from rockblocks.domain.source import SourceBoundaryFace, SourceJoint, SourceModel, SourceSolid
from rockblocks.geometry.shapes import (
    circle_to_polygon_region,
    ellipse_to_polygon_region,
    rectangle_to_polygon_region,
)
from tests.fixtures.builders import reference_case, system_config, transform_model

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p3_config(*, allow_origin_shift: bool = False, allow_coordinate_changes: bool = False):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            fracture_embedding=True,
        ),
        normalization_policy=replace(
            base.normalization_policy,
            allow_coordinate_changes=allow_coordinate_changes,
            allow_origin_shift=allow_origin_shift,
        ),
    )


def _z_joint(
    source_id: str,
    loop_uv: list[tuple[float, float]],
    *,
    z: float = 0.5,
    geometry_ref: GeometryRef | None = None,
) -> SourceJoint:
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, z], dtype=float),
                basis_xyz=np.eye(3, dtype=float),
            ),
            outer_loop_uv=np.asarray(loop_uv, dtype=float),
            geometry_ref=geometry_ref,
        ),
    )


def _x_joint(source_id: str, *, x: float = 0.5) -> SourceJoint:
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
                [[-0.5, -0.5], [0.5, -0.5], [0.5, 0.5], [-0.5, 0.5]],
                dtype=float,
            ),
        ),
    )


def test_sv_e04_area_balance_across_shared_internal_exposed_and_exterior_joints(
    tmp_path: Path,
) -> None:
    cfg = _p3_config()
    solid = reference_case("T01").solid
    # Through-going shared interface x=0.5 (area 1.0 inside -> block_sum 2.0)
    j_shared = _x_joint("J_SHARED", x=0.5)
    # Straddling internal joint [0.5, 1.5] x [0.0, 1.0] on z=0.5 (inside 0.5, outside 0.5, total 1.0)
    j_mixed = _z_joint("J_MIXED", [(0.5, 0.0), (1.5, 0.0), (1.5, 1.0), (0.5, 1.0)], z=0.5)
    # Straddling exposed joint [0.0, 1.5] x [0.0, 1.0] on z=0.0 (exposed 1.0, outside 0.5, total 1.5)
    j_exposed = _z_joint("J_EXPOSED", [(0.0, 0.0), (1.5, 0.0), (1.5, 1.0), (0.0, 1.0)], z=0.0)
    # Completely exterior joint [2.0, 3.0] x [0.0, 1.0] on z=0.5 (inside 0.0, outside 1.0, total 1.0)
    j_exterior = _z_joint("J_EXTERIOR", [(2.0, 0.0), (3.0, 0.0), (3.0, 1.0), (2.0, 1.0)], z=0.5)

    rec_dir = tmp_path / "rec"
    rec = reconstruct(
        SourceModel(solid=solid, joints=(j_shared,), length_unit="m", metadata={"case": "SV-E04"}),
        cfg,
        output_directory=rec_dir,
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None
    report_before = (rec_dir / "verification_report.json").read_text(encoding="utf-8")

    emb_dir = tmp_path / "emb"
    emb = embed_fractures(
        SourceModel(
            solid=solid,
            joints=(j_shared, j_mixed, j_exposed, j_exterior),
            length_unit="m",
            metadata={"project": "dfn-p3", "case": "SV-E04"},
        ),
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=emb_dir,
    )
    assert emb.status == OperationStatus.SUCCESS
    assert "embedding_summary.json" in emb.artifact_refs

    summary = json.loads((emb_dir / "embedding_summary.json").read_text(encoding="utf-8"))
    assert summary["area_balance_passed"] is True
    assert summary["source_metadata"] == {"project": "dfn-p3", "case": "SV-E04"}

    by_id = {row["source_joint_id"]: row for row in summary["joints"]}
    assert by_id["J_SHARED"]["source_joint_area_m2"] == pytest.approx(1.0, abs=1e-9)
    assert by_id["J_SHARED"]["unique_embedded_area_m2"] == pytest.approx(1.0, abs=1e-9)
    assert by_id["J_SHARED"]["block_patch_area_sum_m2"] == pytest.approx(2.0, abs=1e-9)
    assert by_id["J_SHARED"]["exterior_excluded_area_m2"] == pytest.approx(0.0, abs=1e-9)

    assert by_id["J_MIXED"]["source_joint_area_m2"] == pytest.approx(1.0, abs=1e-9)
    assert by_id["J_MIXED"]["unique_embedded_area_m2"] == pytest.approx(0.5, abs=1e-9)
    assert by_id["J_MIXED"]["block_patch_area_sum_m2"] == pytest.approx(0.5, abs=1e-9)
    assert by_id["J_MIXED"]["exterior_excluded_area_m2"] == pytest.approx(0.5, abs=1e-9)

    assert by_id["J_EXPOSED"]["source_joint_area_m2"] == pytest.approx(1.5, abs=1e-9)
    assert by_id["J_EXPOSED"]["unique_embedded_area_m2"] == pytest.approx(1.0, abs=1e-9)
    assert by_id["J_EXPOSED"]["block_patch_area_sum_m2"] == pytest.approx(1.0, abs=1e-9)
    assert by_id["J_EXPOSED"]["exterior_excluded_area_m2"] == pytest.approx(0.5, abs=1e-9)

    assert by_id["J_EXTERIOR"]["source_joint_area_m2"] == pytest.approx(1.0, abs=1e-9)
    assert by_id["J_EXTERIOR"]["unique_embedded_area_m2"] == pytest.approx(0.0, abs=1e-9)
    assert by_id["J_EXTERIOR"]["block_patch_area_sum_m2"] == pytest.approx(0.0, abs=1e-9)
    assert by_id["J_EXTERIOR"]["exterior_excluded_area_m2"] == pytest.approx(1.0, abs=1e-9)

    totals = summary["totals"]
    assert totals["source_joint_area_m2"] == pytest.approx(4.5, abs=1e-9)
    assert totals["unique_embedded_area_m2"] == pytest.approx(2.5, abs=1e-9)
    assert totals["block_patch_area_sum_m2"] == pytest.approx(3.5, abs=1e-9)
    assert totals["exterior_excluded_area_m2"] == pytest.approx(2.0, abs=1e-9)
    assert totals["area_balance_residual_m2"] == pytest.approx(0.0, abs=1e-9)

    # Approval report must remain untouched
    assert (rec_dir / "verification_report.json").read_text(encoding="utf-8") == report_before


def test_p3_03_shape_history_preservation_and_nonstandard_refs(tmp_path: Path) -> None:
    cfg = _p3_config()
    solid = reference_case("T01").solid
    rec = reconstruct(
        SourceModel(solid=solid, joints=(), length_unit="m", metadata={}),
        cfg,
        output_directory=tmp_path / "rec",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    frame_c = LocalFrame(origin_xyz=np.array([0.5, 0.5, 0.25]), basis_xyz=np.eye(3))
    frame_e = LocalFrame(origin_xyz=np.array([0.5, 0.5, 0.50]), basis_xyz=np.eye(3))
    frame_r = LocalFrame(origin_xyz=np.array([0.5, 0.5, 0.75]), basis_xyz=np.eye(3))

    j_circle = SourceJoint(SourceId("J_CIRCLE"), circle_to_polygon_region(frame_c, 0.2, 16))
    j_ellipse = SourceJoint(SourceId("J_ELLIPSE"), ellipse_to_polygon_region(frame_e, 0.3, 0.15, 20))
    j_rect = SourceJoint(SourceId("J_RECT"), rectangle_to_polygon_region(frame_r, 0.4, 0.2))
    j_plain = _z_joint("J_PLAIN", [(0.1, 0.1), (0.3, 0.1), (0.3, 0.3), (0.1, 0.3)], z=0.35)
    j_custom = _z_joint(
        "J_CUSTOM",
        [(0.6, 0.6), (0.8, 0.6), (0.8, 0.8), (0.6, 0.8)],
        z=0.65,
        geometry_ref=GeometryRef("custom:dfn-ref-42"),
    )

    emb_dir = tmp_path / "emb"
    emb = embed_fractures(
        SourceModel(
            solid=solid,
            joints=(j_circle, j_ellipse, j_rect, j_plain, j_custom),
            length_unit="m",
            metadata={"origin": "shape-test"},
        ),
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=emb_dir,
    )
    assert emb.status == OperationStatus.SUCCESS
    summary = json.loads((emb_dir / "embedding_summary.json").read_text(encoding="utf-8"))
    by_id = {row["source_joint_id"]: row for row in summary["joints"]}

    assert by_id["J_CIRCLE"]["shape_history"]["shape"] == "circle"
    assert by_id["J_CIRCLE"]["shape_history"]["segments"] == 16
    assert by_id["J_ELLIPSE"]["shape_history"]["shape"] == "ellipse"
    assert by_id["J_ELLIPSE"]["shape_history"]["semi_major_m"] == 0.3
    assert by_id["J_RECT"]["shape_history"]["shape"] == "rectangle"
    assert by_id["J_PLAIN"]["shape_history"] is None or by_id["J_PLAIN"]["shape_history"].get("geometry_ref") is None
    assert by_id["J_CUSTOM"]["shape_history"] is not None


def test_p3_03_unit_mm_and_origin_shift_area_balance_in_m2(tmp_path: Path) -> None:
    cfg = _p3_config(allow_origin_shift=True, allow_coordinate_changes=True)
    # Create [0, 1000]^3 mm cube shifted by (1e9, -1e9, 1e9) mm = (1e6, -1e6, 1e6) m
    t01_m = reference_case("T01")
    shifted_m = transform_model(t01_m, translation=(1.0e6, -1.0e6, 1.0e6))
    boundary_mm = tuple(
        SourceBoundaryFace(
            source_id=face.source_id,
            region=PolygonRegion(
                frame=LocalFrame(
                    origin_xyz=face.region.frame.origin_xyz * 1000.0,
                    basis_xyz=face.region.frame.basis_xyz,
                ),
                outer_loop_uv=face.region.outer_loop_uv * 1000.0,
            ),
        )
        for face in shifted_m.solid.boundary_faces
    )
    joint_mm = SourceJoint(
        source_id=SourceId("J_MM"),
        region=rectangle_to_polygon_region(
            LocalFrame(
                origin_xyz=np.array([1.0e9 + 500.0, -1.0e9 + 500.0, 1.0e9 + 500.0]),
                basis_xyz=np.eye(3),
            ),
            width_m=500.0,
            height_m=500.0,
        ),
    )
    model_mm = SourceModel(
        solid=SourceSolid(boundary_faces=boundary_mm),
        joints=(joint_mm,),
        length_unit="mm",
        metadata={"unit": "mm"},
    )
    rec = reconstruct(
        SourceModel(solid=model_mm.solid, joints=(), length_unit="mm", metadata={}),
        cfg,
        output_directory=tmp_path / "rec_mm",
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None

    emb_dir = tmp_path / "emb_mm"
    emb = embed_fractures(
        model_mm,
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=emb_dir,
    )
    assert emb.status == OperationStatus.SUCCESS
    summary = json.loads((emb_dir / "embedding_summary.json").read_text(encoding="utf-8"))
    assert summary["source_length_unit"] == "mm"
    assert summary["totals"]["source_joint_area_m2"] == pytest.approx(0.25, abs=1e-9)
    assert summary["totals"]["unique_embedded_area_m2"] == pytest.approx(0.25, abs=1e-9)
    assert summary["area_balance_passed"] is True


def test_p3_03_failure_and_uncertain_preserve_existing_approval_and_record_failure_summary(
    tmp_path: Path,
) -> None:
    cfg = _p3_config()
    solid = reference_case("T01").solid
    j_shared = _x_joint("J_SHARED", x=0.5)
    rec_dir = tmp_path / "rec"
    rec = reconstruct(
        SourceModel(solid=solid, joints=(j_shared,), length_unit="m", metadata={}),
        cfg,
        output_directory=rec_dir,
    )
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None and rec.validated_system is not None
    report_before = (rec_dir / "verification_report.json").read_text(encoding="utf-8")

    # Tamper a patch in _build_embedding_summary or drop one block to simulate mismatch -> AREA_BALANCE_FAILED
    from rockblocks.application.context import CancellationToken, RunContext
    from rockblocks.fracture_embedding.service import _build_embedding_summary

    bad_source = SourceModel(
        solid=solid,
        joints=(
            _z_joint("J_DUP", [(0.1, 0.1), (0.6, 0.1), (0.6, 0.6), (0.1, 0.6)], z=0.5),
        ),
        length_unit="m",
        metadata={},
    )
    # Create an invalid duplicated patch area exceeding source area
    from rockblocks.domain.embedding import EmbeddedFracturePatch
    from rockblocks.domain.ids import BlockId

    oversized_patch = EmbeddedFracturePatch(
        patch_ref="J_DUP:0:0",
        block_id=BlockId(0),
        source_joint_id=SourceId("J_DUP"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.array([0.0, 0.0, 0.5]), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array([(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)]),
        ),
        role=FracturePatchRole.INTERNAL,
        interface_face_id=None,
    )
    summary_payload, diags = _build_embedding_summary(
        bad_source,
        {SourceId("J_DUP"): bad_source.joints[0].region},
        (oversized_patch,),
        run_id="bad-balance",
        model_revision=rec.working_model.model_revision,
        area_tolerance=cfg.tolerances.degenerate_area_m2,
    )
    assert summary_payload["area_balance_passed"] is False
    assert any(d.code == "AREA_BALANCE_FAILED" for d in diags)

    # Uncertain embedding must also leave verification_report.json untouched
    eps = cfg.tolerances.position_residual_m
    emb_unc = embed_fractures(
        SourceModel(
            solid=solid,
            joints=(_z_joint("J_UNC", [(0.1, 0.1), (0.5, 0.1), (0.5, 0.5), (0.1, 0.5)], z=5.0 * eps),),
            length_unit="m",
            metadata={},
        ),
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "emb_unc",
    )
    assert emb_unc.status == OperationStatus.UNCERTAIN
    assert (rec_dir / "verification_report.json").read_text(encoding="utf-8") == report_before
