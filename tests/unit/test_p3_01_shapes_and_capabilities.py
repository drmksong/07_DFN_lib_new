"""Independent P3-01 unit tests for fracture_embedding capability and polygonized shape helpers."""

from dataclasses import replace
import json
import math
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import embed_fractures, reconstruct
from rockblocks.application.config import Capabilities, validate_capabilities
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.geometry import EllipseRegion, LocalFrame
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceJoint, SourceModel
from rockblocks.geometry.backend.python_backend import P0_CAPABILITIES, PythonGeometryBackend
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.geometry.shapes import (
    circle_to_polygon_region,
    ellipse_to_polygon_region,
    rectangle_to_polygon_region,
)
from tests.fixtures.builders import p0_config, reference_case, system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _signed_area_2d(loop_uv: np.ndarray) -> float:
    x = loop_uv[:, 0]
    y = loop_uv[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _default_frame(origin: tuple[float, float, float] = (0.5, 0.5, 0.5)) -> LocalFrame:
    return LocalFrame(
        origin_xyz=np.asarray(origin, dtype=float),
        basis_xyz=np.eye(3, dtype=float),
    )


def test_p3_01_capabilities_default_false_and_stage_b_propagation() -> None:
    p0_cfg = p0_config()
    assert p0_cfg.requested_capabilities.fracture_embedding is False
    assert P0_CAPABILITIES.fracture_embedding is False

    default_caps = Capabilities(
        analytic_discs=False,
        concave_polygons=False,
        coplanar_overlaps=False,
        multi_surface_vertices=False,
        multi_surface_edges=False,
        faces_with_holes=False,
        multiple_shells=False,
        nonmanifold_contacts=False,
        excavation=False,
    )
    assert default_caps.fracture_embedding is False

    p0_backend = create_geometry_backend(p0_cfg).value
    assert p0_backend is not None
    assert p0_backend.capabilities.fracture_embedding is False

    p3_cfg = replace(
        system_config(),
        requested_capabilities=replace(
            system_config().requested_capabilities,
            fracture_embedding=True,
        ),
    )
    p3_backend = create_geometry_backend(p3_cfg).value
    assert p3_backend is not None
    assert p3_backend.capabilities.fracture_embedding is True
    assert validate_capabilities(p3_cfg.requested_capabilities, p3_backend.capabilities) == ()

    # Stage B mismatch detection when requested True vs P0 backend False
    mismatch_diags = validate_capabilities(
        p3_cfg.requested_capabilities,
        PythonGeometryBackend(p3_cfg.tolerances, fracture_embedding=False).capabilities,
    )
    assert any(
        d.code == "UNSUPPORTED_GEOMETRY" and "fracture_embedding" in d.message
        for d in mismatch_diags
    )


def test_p3_01_circle_ellipse_rectangle_polygonization_and_history() -> None:
    frame = _default_frame()

    circle = circle_to_polygon_region(frame, radius_m=2.0, segments=16)
    assert circle.outer_loop_uv.shape == (16, 2)
    expected_circle_area = 16 * (2.0**2) * math.sin(2.0 * math.pi / 16) / 2.0
    assert _signed_area_2d(circle.outer_loop_uv) == pytest.approx(expected_circle_area, rel=1e-12)
    assert circle.geometry_ref is not None
    assert str(circle.geometry_ref).startswith("shape-history:")
    c_hist = json.loads(str(circle.geometry_ref).removeprefix("shape-history:"))
    assert c_hist == {
        "schema": "rockblocks.polygonized-shape.v1",
        "shape": "circle",
        "radius_m": 2.0,
        "segments": 16,
    }

    ellipse = ellipse_to_polygon_region(frame, semi_major_m=3.0, semi_minor_m=1.5, segments=24)
    assert ellipse.outer_loop_uv.shape == (24, 2)
    expected_ellipse_area = 24 * 3.0 * 1.5 * math.sin(2.0 * math.pi / 24) / 2.0
    assert _signed_area_2d(ellipse.outer_loop_uv) == pytest.approx(expected_ellipse_area, rel=1e-12)
    assert ellipse.geometry_ref is not None
    e_hist = json.loads(str(ellipse.geometry_ref).removeprefix("shape-history:"))
    assert e_hist == {
        "schema": "rockblocks.polygonized-shape.v1",
        "shape": "ellipse",
        "semi_major_m": 3.0,
        "semi_minor_m": 1.5,
        "segments": 24,
    }

    rect = rectangle_to_polygon_region(frame, width_m=4.0, height_m=2.5)
    assert rect.outer_loop_uv.shape == (4, 2)
    assert _signed_area_2d(rect.outer_loop_uv) == pytest.approx(10.0, rel=1e-12)
    assert rect.geometry_ref is not None
    r_hist = json.loads(str(rect.geometry_ref).removeprefix("shape-history:"))
    assert r_hist == {
        "schema": "rockblocks.polygonized-shape.v1",
        "shape": "rectangle",
        "width_m": 4.0,
        "height_m": 2.5,
    }


@pytest.mark.parametrize(
    ("fn", "args"),
    [
        (circle_to_polygon_region, (0.0, 8)),
        (circle_to_polygon_region, (-1.0, 8)),
        (circle_to_polygon_region, (math.nan, 8)),
        (circle_to_polygon_region, (math.inf, 8)),
        (circle_to_polygon_region, (True, 8)),
        (circle_to_polygon_region, (1.0, 2)),
        (circle_to_polygon_region, (1.0, True)),
        (circle_to_polygon_region, (1.0, 8.5)),
        (ellipse_to_polygon_region, (1.0, 2.0, 8)),
        (ellipse_to_polygon_region, (2.0, 0.0, 8)),
        (ellipse_to_polygon_region, (2.0, 1.0, 2)),
        (rectangle_to_polygon_region, (0.0, 1.0)),
        (rectangle_to_polygon_region, (1.0, -2.0)),
        (rectangle_to_polygon_region, (math.inf, 1.0)),
    ],
)
def test_p3_01_shape_helpers_reject_invalid_inputs(fn, args) -> None:
    frame = _default_frame()
    with pytest.raises(ValueError):
        fn(frame, *args)


def test_p3_01_polygonized_ellipse_works_in_reconstruct_and_embed_remains_unsupported(
    tmp_path: Path,
) -> None:
    cfg = replace(
        system_config(),
        requested_capabilities=replace(
            system_config().requested_capabilities,
            fracture_embedding=True,
        ),
    )
    base_solid = reference_case("T01").solid
    ellipse_joint = SourceJoint(
        source_id=SourceId("J_ELLIPSE"),
        region=ellipse_to_polygon_region(
            _default_frame((0.5, 0.5, 0.5)),
            semi_major_m=3.0,
            semi_minor_m=2.0,
            segments=32,
        ),
    )
    model = SourceModel(
        solid=base_solid,
        joints=(ellipse_joint,),
        length_unit="m",
        metadata={"case": "P3-01-ellipse-polygonized"},
    )
    rec = reconstruct(model, cfg, output_directory=tmp_path / "reconstruct")
    assert rec.status == OperationStatus.SUCCESS
    assert rec.working_model is not None
    assert rec.validated_system is not None
    assert len(rec.validated_system.candidate_system.blocks) == 2

    # P3-02 active: polygonized ellipse clipping succeeds on both blocks
    emb_poly = embed_fractures(
        model,
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "embed_poly",
    )
    assert emb_poly.status == OperationStatus.SUCCESS
    assert emb_poly.value is not None
    assert len(emb_poly.value.patches) >= 2
    assert {p.block_id for p in emb_poly.value.patches} == {
        b.block_id for b in rec.validated_system.candidate_system.blocks
    }

    # Direct EllipseRegion input remains UNSUPPORTED_GEOMETRY
    direct_ellipse_model = SourceModel(
        solid=base_solid,
        joints=(
            SourceJoint(
                source_id=SourceId("J_DIRECT_ELLIPSE"),
                region=EllipseRegion(
                    frame=_default_frame((0.5, 0.5, 0.5)),
                    semi_major_m=3.0,
                    semi_minor_m=2.0,
                ),
            ),
        ),
        length_unit="m",
        metadata={"case": "P3-01-direct-ellipse"},
    )
    emb_direct = embed_fractures(
        direct_ellipse_model,
        rec.working_model,
        rec.validated_system,
        cfg,
        output_directory=tmp_path / "embed_direct",
    )
    assert emb_direct.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in emb_direct.diagnostics)

    # Disabled capability remains UNSUPPORTED
    p0_cfg = system_config()
    emb_disabled = embed_fractures(
        model,
        rec.working_model,
        rec.validated_system,
        p0_cfg,
        output_directory=tmp_path / "embed_disabled",
    )
    assert emb_disabled.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in emb_disabled.diagnostics)
