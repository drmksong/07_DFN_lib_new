"""Independent S3 unit tests for VTK XML visualization export and Qt viewer adapter."""

import sys
from dataclasses import replace
from pathlib import Path
import xml.etree.ElementTree as ET

import numpy as np
import pytest

from rockblocks import (
    VtkVisualizationExporter,
    build_qt_viewer_bundle,
    build_visualization_mesh_bundle,
    export_vtk_visualization,
    launch_qt_viewer,
)
from rockblocks.api.public import embed_fractures, excavate_and_validate, reconstruct
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _p3_p4_config(*, excavation: bool = False, fracture_embedding: bool = False, multiple_shells: bool = False):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            excavation=excavation,
            fracture_embedding=fracture_embedding,
            multiple_shells=multiple_shells,
            concave_polygons=True,
            faces_with_holes=True,
        ),
    )


def _triangle_mesh_area(points: np.ndarray, triangles) -> float:
    tris = np.asarray(triangles, dtype=int)
    if len(tris) == 0:
        return 0.0
    v0 = points[tris[:, 0]]
    v1 = points[tris[:, 1]]
    v2 = points[tris[:, 2]]
    return float(0.5 * np.sum(np.linalg.norm(np.cross(v1 - v0, v2 - v0), axis=1)))


def test_s3_vtk_export_t02_with_fracture_patches_and_pyvista_read(tmp_path: Path) -> None:
    model = reference_case("T02")
    cfg = _p3_p4_config(fracture_embedding=True)
    recon = reconstruct(model, cfg, output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    assert recon.working_model is not None
    emb = embed_fractures(
        model,
        recon.working_model,
        recon.validated_system,
        cfg,
        output_directory=tmp_path / "emb",
    )
    assert emb.is_success and emb.value is not None

    out_dir = tmp_path / "vtk_out"
    res = export_vtk_visualization(
        recon.validated_system,
        out_dir,
        embedding=emb.value,
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    assert (out_dir / "visualization.vtm").exists()
    assert (out_dir / "blocks.vtp").exists()
    assert (out_dir / "boundary_interfaces.vtp").exists()
    assert (out_dir / "fracture_patches.vtp").exists()

    # Validate XML structure for all exported VTK files
    for fname in ("visualization.vtm", "blocks.vtp", "boundary_interfaces.vtp", "fracture_patches.vtp"):
        ET.parse(out_dir / fname)

    bundle = build_visualization_mesh_bundle(recon.validated_system, embedding=emb.value)
    layers = {layer.name: layer for layer in bundle.layers}
    assert len(layers["blocks"].triangles) > 0
    assert set(layers["blocks"].cell_scalars["block_id"]) == {0, 1}
    assert all(v == pytest.approx(0.5, abs=1e-7) for v in layers["blocks"].cell_scalars["block_volume_m3"])
    assert "JOINT_INTERFACE" in set(layers["boundary_interfaces"].cell_scalars["boundary_role"])
    assert "SHARED" in set(layers["fracture_patches"].cell_scalars["fracture_patch_role"])
    # 2 blocks * 1.0 m^2 = 2.0 m^2 patch mesh area
    assert _triangle_mesh_area(layers["fracture_patches"].points, layers["fracture_patches"].triangles) == pytest.approx(
        2.0, abs=1e-7
    )

    pv = pytest.importorskip("pyvista")
    multi = pv.read(out_dir / "visualization.vtm")
    assert len(multi) == 3
    blocks_poly = pv.read(out_dir / "blocks.vtp")
    assert blocks_poly.n_cells == len(layers["blocks"].triangles)


def test_s3_vtk_export_cavity_block_and_excavation_lineage(tmp_path: Path) -> None:
    model = reference_case("T00")
    cfg = _p3_p4_config(excavation=True, multiple_shells=True)
    recon = reconstruct(model, cfg, output_directory=tmp_path / "recon")
    assert recon.validated_system is not None

    cavity = tunnel_profile_to_solid(
        tunnel_polygon_xz_m=np.array([[-0.25, -0.25], [0.25, -0.25], [0.25, 0.25], [-0.25, 0.25]], dtype=float),
        length=0.5,
        axis="y",
        center=(0.5, 0.5, 0.5),
    )
    exc_res = excavate_and_validate(
        recon.validated_system,
        ExcavationRequest(stage_id="sv-x04", excavation_solid=cavity, length_unit="m"),
        cfg,
        output_directory=tmp_path / "exc",
    )
    assert exc_res.is_success and exc_res.value is not None
    val_system = exc_res.value.validated_system

    bundle = build_qt_viewer_bundle(val_system, lineage=exc_res.value.lineage)
    layers = {layer.name: layer for layer in bundle.layers}
    assert set(layers["blocks"].cell_scalars["shell_kind_name"]) == {"outer", "cavity"}
    assert all(v == pytest.approx(0.875, abs=1e-7) for v in layers["blocks"].cell_scalars["block_volume_m3"])
    assert set(layers["blocks"].cell_scalars["lineage_change"]) == {"modified"}
    assert "EXCAVATION_FREE_FACE" in set(layers["boundary_interfaces"].cell_scalars["boundary_role"])

    exporter = VtkVisualizationExporter()
    manifest_res = exporter.export(val_system, tmp_path / "vtk_cavity", lineage=exc_res.value.lineage)
    assert manifest_res.status == OperationStatus.SUCCESS


def test_s3_qt_viewer_missing_dependencies_fail_cleanly(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), _p3_p4_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    bundle = build_qt_viewer_bundle(recon.validated_system)

    for blocked, expected_codes in (
        ("PyQt6", {"QT_DEPENDENCY_MISSING"}),
        ("pyvistaqt", {"PYVISTAQT_DEPENDENCY_MISSING"}),
        ("pyvista", {"PYVISTAQT_DEPENDENCY_MISSING", "PYVISTA_DEPENDENCY_MISSING"}),
    ):
        with monkeypatch.context() as mp:
            for mod_name in list(sys.modules):
                if mod_name == blocked or mod_name.startswith(f"{blocked}."):
                    mp.delitem(sys.modules, mod_name, raising=False)
            mp.setitem(sys.modules, blocked, None)
            res = launch_qt_viewer(bundle, show=False, run_app=False)
            assert res.status == OperationStatus.FAILED
            assert any(diag.code in expected_codes for diag in res.diagnostics)
