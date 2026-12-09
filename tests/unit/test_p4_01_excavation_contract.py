"""Independent P4-01 unit tests for excavation capability, solid validation, and tunnel profile helper."""

from dataclasses import replace
import json
import math
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import excavate, reconstruct
from rockblocks.application.config import Capabilities, validate_capabilities
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceBoundaryFace, SourceSolid
from rockblocks.excavation.service import (
    align_excavation_solid_to_working,
    validate_excavation_solid,
)
from rockblocks.geometry.backend.python_backend import P0_CAPABILITIES, PythonGeometryBackend
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.builders import p0_config, reference_case, system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _signed_volume_from_solid(solid: SourceSolid) -> float:
    volume = 0.0
    for face in solid.boundary_faces:
        region = face.region
        assert isinstance(region, PolygonRegion)
        points = region.outer_loop_uv @ region.frame.basis_xyz[:, :2].T + region.frame.origin_xyz
        origin = points[0]
        for idx in range(1, len(points) - 1):
            volume += float(np.dot(origin, np.cross(points[idx], points[idx + 1]))) / 6.0
    return volume


def _solid_centroid(solid: SourceSolid) -> np.ndarray:
    all_pts = []
    for face in solid.boundary_faces:
        region = face.region
        assert isinstance(region, PolygonRegion)
        pts = region.outer_loop_uv @ region.frame.basis_xyz[:, :2].T + region.frame.origin_xyz
        all_pts.append(pts)
    stacked = np.vstack(all_pts)
    return 0.5 * (stacked.min(axis=0) + stacked.max(axis=0))


def _excavation_config():
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(base.requested_capabilities, excavation=True),
    )


def test_p4_01_capabilities_excavation_default_and_stage_b(tmp_path: Path) -> None:
    assert P0_CAPABILITIES.excavation is False
    default_caps = Capabilities(
        analytic_discs=False,
        concave_polygons=False,
        coplanar_overlaps=False,
        multi_surface_vertices=False,
        multi_surface_edges=False,
        faces_with_holes=False,
        multiple_shells=False,
        nonmanifold_contacts=False,
    )
    assert default_caps.excavation is False

    cfg = _excavation_config()
    backend = create_geometry_backend(cfg).value
    assert backend is not None
    assert backend.capabilities.excavation is True

    disabled_backend = PythonGeometryBackend(cfg.tolerances, excavation=False)
    mismatch = validate_capabilities(cfg.requested_capabilities, disabled_backend.capabilities)
    assert any(diag.code == "UNSUPPORTED_GEOMETRY" and "excavation" in diag.message for diag in mismatch)

    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None

    tunnel = tunnel_profile_to_solid(radius=0.2, n_sides=12, length=1.2, axis="y", center=(0.5, 0.5, 0.5))
    req = ExcavationRequest(stage_id="s1", excavation_solid=tunnel, length_unit="m")

    disabled_res = excavate(recon.validated_system, req, p0_config(), output_directory=tmp_path / "exc_off")
    assert disabled_res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in disabled_res.diagnostics)

    enabled_res = excavate(recon.validated_system, req, cfg, output_directory=tmp_path / "exc_on")
    assert enabled_res.status == OperationStatus.SUCCESS
    assert enabled_res.value is not None
    manifest = json.loads((tmp_path / "exc_on" / "excavation_manifest.json").read_text(encoding="utf-8"))
    assert manifest["stage_id"] == "s1"


def test_p4_01_tunnel_profile_circular_and_polygon_with_rotation() -> None:
    radius = 2.0
    n_sides = 36
    length = 10.0
    center = (30.0, 0.0, -2.0)
    circular = tunnel_profile_to_solid(
        radius=radius,
        n_sides=n_sides,
        length=length,
        axis="y",
        center=center,
    )
    assert len(circular.boundary_faces) == n_sides + 2
    assert validate_excavation_solid(
        circular,
        position_tolerance=1e-9,
        area_tolerance=1e-12,
        volume_tolerance=1e-12,
    ) == ()
    expected_vol = length * 0.5 * n_sides * (radius ** 2) * math.sin(2.0 * math.pi / n_sides)
    assert math.isclose(_signed_volume_from_solid(circular), expected_vol, rel_tol=1e-9)
    assert np.allclose(_solid_centroid(circular), np.asarray(center, dtype=float), atol=1e-9)

    # Concave horseshoe-like 2D profile with axis_angle_deg rotation and individual center_x/y/z
    horseshoe = np.array(
        [
            (-2.0, -1.5),
            (2.0, -1.5),
            (2.0, 1.0),
            (0.8, 1.0),
            (0.0, 2.2),
            (-0.8, 1.0),
            (-2.0, 1.0),
        ],
        dtype=np.float64,
    )
    poly_area = 0.5 * abs(
        float(np.sum(horseshoe[:, 0] * np.roll(horseshoe[:, 1], -1) - np.roll(horseshoe[:, 0], -1) * horseshoe[:, 1]))
    )
    poly_tunnel = tunnel_profile_to_solid(
        tunnel_polygon_xz_m=horseshoe,
        length=8.0,
        axis="y",
        axis_angle_deg=25.0,
        center_x=30.0,
        center_y=1.5,
        center_z=-2.0,
    )
    assert len(poly_tunnel.boundary_faces) == len(horseshoe) + 2
    assert validate_excavation_solid(
        poly_tunnel,
        position_tolerance=1e-9,
        area_tolerance=1e-12,
        volume_tolerance=1e-12,
    ) == ()
    assert math.isclose(_signed_volume_from_solid(poly_tunnel), poly_area * 8.0, rel_tol=1e-9)


def test_p4_01_tunnel_profile_invalid_inputs_rejected() -> None:
    with pytest.raises(ValueError):
        tunnel_profile_to_solid(
            tunnel_polygon_xz_m=np.array([[0, 0], [1, 0], [0, 1]], dtype=float),
            radius=1.0,
            n_sides=8,
            length=5.0,
        )
    with pytest.raises(ValueError):
        tunnel_profile_to_solid(length=5.0)
    with pytest.raises(ValueError):
        tunnel_profile_to_solid(radius=1.0, n_sides=2, length=5.0)
    with pytest.raises(ValueError):
        tunnel_profile_to_solid(radius=1.0, n_sides=8, length=-1.0)
    # Self-intersecting bowtie 2D profile
    bowtie = np.array([[0.0, 0.0], [2.0, 2.0], [2.0, 0.0], [0.0, 2.0]], dtype=float)
    with pytest.raises(ValueError):
        tunnel_profile_to_solid(tunnel_polygon_xz_m=bowtie, length=4.0)


def test_p4_01_excavation_solid_validation_rejects_defects(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    cfg = _excavation_config()

    valid_solid = tunnel_profile_to_solid(radius=0.25, n_sides=6, length=0.5, axis="z", center=(0.5, 0.5, 0.5))

    # 1. Unclosed solid (drop one face)
    unclosed = SourceSolid(boundary_faces=valid_solid.boundary_faces[:-1])
    res_unclosed = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="unclosed", excavation_solid=unclosed, length_unit="m"),
        cfg,
        output_directory=tmp_path / "unclosed",
    )
    assert res_unclosed.status == OperationStatus.FAILED
    assert any(d.code == "INPUT_UNCLOSED_SOLID" for d in res_unclosed.diagnostics)

    # 2. Inward solid (reverse every face loop)
    inward_faces = []
    for face in valid_solid.boundary_faces:
        assert isinstance(face.region, PolygonRegion)
        inward_faces.append(
            SourceBoundaryFace(
                source_id=face.source_id,
                region=replace(face.region, outer_loop_uv=face.region.outer_loop_uv[::-1].copy()),
            )
        )
    inward = SourceSolid(boundary_faces=tuple(inward_faces))
    res_inward = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="inward", excavation_solid=inward, length_unit="m"),
        cfg,
        output_directory=tmp_path / "inward",
    )
    assert res_inward.status == OperationStatus.FAILED
    assert any(d.code == "INPUT_INWARD_SOLID" for d in res_inward.diagnostics)

    # 3. Self-intersecting face loop (asymmetric bowtie with non-zero net area)
    bowtie_face = SourceBoundaryFace(
        source_id=SourceId("BOWTIE"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array([[0.0, 0.0], [2.0, 2.0], [1.0, 0.0], [0.0, 1.0]], dtype=float),
        ),
    )
    res_self = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="self", excavation_solid=SourceSolid(boundary_faces=(bowtie_face,)), length_unit="m"),
        cfg,
        output_directory=tmp_path / "self",
    )
    assert res_self.status == OperationStatus.FAILED
    assert any(d.code == "INPUT_SELF_INTERSECTION" for d in res_self.diagnostics)

    # 4. Unsupported unit / invalid origin_shift_xyz
    with pytest.raises(ValueError):
        ExcavationRequest(stage_id="bad_unit", excavation_solid=valid_solid, length_unit="km")
    with pytest.raises(ValueError):
        ExcavationRequest(
            stage_id="bad_shift",
            excavation_solid=valid_solid,
            length_unit="m",
            origin_shift_xyz=(math.nan, 0.0, 0.0),
        )


def test_p4_01_unit_scaling_and_origin_shift_alignment(tmp_path: Path) -> None:
    shift = (10_000.0, -10_000.0, 10_000.0)
    # 1000 mm = 1 m, centered at shift + (0.5, 0.5, 0.5) m in mm
    center_mm = (
        (shift[0] + 0.5) * 1000.0,
        (shift[1] + 0.5) * 1000.0,
        (shift[2] + 0.5) * 1000.0,
    )
    solid_mm = tunnel_profile_to_solid(
        radius=200.0,
        n_sides=12,
        length=500.0,
        axis="y",
        center=center_mm,
    )
    aligned = align_excavation_solid_to_working(
        solid_mm,
        length_unit="mm",
        origin_shift_xyz=shift,
    )
    assert validate_excavation_solid(
        aligned,
        position_tolerance=1e-9,
        area_tolerance=1e-12,
        volume_tolerance=1e-12,
    ) == ()
    assert np.allclose(_solid_centroid(aligned), np.array([0.5, 0.5, 0.5]), atol=1e-9)

    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    req = ExcavationRequest(
        stage_id="mm_shifted",
        excavation_solid=solid_mm,
        length_unit="mm",
        origin_shift_xyz=shift,
    )
    res = excavate(recon.validated_system, req, _excavation_config(), output_directory=tmp_path / "exc_mm")
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
