"""Independent O2 tests for OCP/CadQuery 3D boolean tunnel carving."""

from dataclasses import replace
import math
from pathlib import Path
import sys

import numpy as np
import pytest

from rockblocks.api.public import excavate_and_validate, reconstruct
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.domain.ids import SourceId
from rockblocks.geometry.backend.occt_carving import (
    carve_with_occt,
    occt_available,
)
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _occt_config():
    base = system_config()
    return replace(
        base,
        geometry_backend="occt",
        requested_capabilities=replace(
            base.requested_capabilities,
            excavation=True,
            concave_polygons=True,
            faces_with_holes=True,
            multiple_shells=True,
            occt_excavation=True,
        ),
    )


def _measure_total_volume(validated_system, cfg) -> float:
    from rockblocks.adapters.output.metrics import generate_paper_metrics

    m = generate_paper_metrics(validated_system).value
    assert m is not None
    return m.block_volumes.total_m3


def test_o2_occt_carves_concave_tunnel_through_oblique_joint_blocks(tmp_path: Path) -> None:
    if not occt_available():
        pytest.skip("OCP/CadQuery not installed")

    cfg = _occt_config()
    # T05 splits [0,1]^3 with x=0.5 AND an oblique joint -> 4 non-box polyhedral blocks
    model = reference_case("T05")
    recon = reconstruct(model, cfg, output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    assert len(recon.validated_system.candidate_system.blocks) == 4

    # Concave horseshoe-like 2D tunnel profile passing through the oblique blocks along y
    horseshoe = np.array(
        [
            (-0.18, -0.15),
            (0.18, -0.15),
            (0.18, 0.05),
            (0.08, 0.16),
            (-0.08, 0.16),
            (-0.18, 0.05),
        ],
        dtype=float,
    )
    tunnel = tunnel_profile_to_solid(
        tunnel_polygon_xz_m=horseshoe,
        length=2.0,
        axis="y",
        center=(0.5, 0.5, 0.5),
    )
    poly_area = 0.5 * abs(
        float(np.sum(horseshoe[:, 0] * np.roll(horseshoe[:, 1], -1) - np.roll(horseshoe[:, 0], -1) * horseshoe[:, 1]))
    )
    expected_remaining_vol = 1.0 - poly_area * 1.0

    req = ExcavationRequest(stage_id="concave-tunnel", excavation_solid=tunnel, length_unit="m")
    carved = carve_with_occt(
        recon.validated_system,
        req,
        tolerance=cfg.tolerances.position_residual_m,
        volume_tolerance=cfg.tolerances.degenerate_volume_m3,
    )
    assert carved.status == OperationStatus.SUCCESS, f"Diagnostics: {carved.diagnostics}"
    assert carved.value is not None

    # Validate that the carved candidate system actually has the tunnel removed!
    val_res = excavate_and_validate(
        recon.validated_system,
        req,
        cfg,
        output_directory=tmp_path / "exc_val",
    )
    assert val_res.status == OperationStatus.SUCCESS, f"Diagnostics: {val_res.diagnostics}"
    assert val_res.value is not None
    total_vol = _measure_total_volume(val_res.value.validated_system, cfg)
    assert math.isclose(total_vol, expected_remaining_vol, abs_tol=1e-5)

    # Check EXCAVATION_FREE_FACE provenance exists on interfaces
    roles = {
        role
        for iface in val_res.value.validated_system.interfaces
        for role in iface.boundary_roles
    }
    assert BoundaryRole.EXCAVATION_FREE_FACE in roles
    assert BoundaryRole.JOINT_INTERFACE in roles


def test_o2_occt_unavailable_returns_unsupported(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), system_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    tunnel = tunnel_profile_to_solid(radius=0.2, n_sides=12, length=1.2, axis="y", center=(0.5, 0.5, 0.5))
    req = ExcavationRequest(stage_id="s1", excavation_solid=tunnel, length_unit="m")

    with monkeypatch.context() as mp:
        for mod_name in list(sys.modules):
            if mod_name == "OCP" or mod_name.startswith("OCP.") or mod_name == "cadquery" or mod_name.startswith("cadquery."):
                mp.delitem(sys.modules, mod_name, raising=False)
        mp.setitem(sys.modules, "OCP", None)
        mp.setitem(sys.modules, "cadquery", None)
        res = carve_with_occt(recon.validated_system, req, tolerance=1e-9, volume_tolerance=1e-12)
        assert res.status == OperationStatus.UNSUPPORTED
        assert any(d.code == "OCCT_UNAVAILABLE" for d in res.diagnostics)
