"""Independent P4-02 system verification tests for SV-X01~SV-X04, lineage, and sequential carving."""

from dataclasses import replace
import math
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import excavate, reconstruct
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.domain.ids import SourceId
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.builders import p0_config, reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _excavation_config():
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(base.requested_capabilities, excavation=True),
    )


def _axis_box_solid(
    xmin: float,
    xmax: float,
    ymin: float,
    ymax: float,
    zmin: float,
    zmax: float,
):
    cx = 0.5 * (xmin + xmax)
    cy = 0.5 * (ymin + ymax)
    cz = 0.5 * (zmin + zmax)
    hx = 0.5 * (xmax - xmin)
    hz = 0.5 * (zmax - zmin)
    profile = np.array(
        [(-hx, -hz), (hx, -hz), (hx, hz), (-hx, hz)],
        dtype=np.float64,
    )
    return tunnel_profile_to_solid(
        tunnel_polygon_xz_m=profile,
        length=(ymax - ymin),
        axis="y",
        center=(cx, cy, cz),
    )


def _block_signed_volume(system, block) -> float:
    vertices = {v.vertex_id: np.asarray(v.xyz, dtype=float) for v in system.arrangement.network.vertices.vertices}
    edges = {e.edge_id: e for e in system.arrangement.network.edges}
    faces = {f.face_id: f for f in system.arrangement.faces}
    shells = {s.shell_id: s for s in system.shells}

    def shell_signed_vol(shell_id) -> float:
        shell = shells[shell_id]
        total = 0.0
        for fu in shell.face_uses:
            face = faces[fu.face_id]
            pts = [vertices[edges[eid].start_vertex_id] for eid in face.outer_loop.edge_ids]
            if fu.orientation < 0:
                pts = list(reversed(pts))
            p0 = pts[0]
            for i in range(1, len(pts) - 1):
                total += float(np.dot(p0, np.cross(pts[i], pts[i + 1]))) / 6.0
        return total

    vol = shell_signed_vol(block.outer_shell_id)
    for cid in block.cavity_shell_ids:
        vol += shell_signed_vol(cid)
    return vol


def test_p4_02_sv_x01_no_excavation_intersection(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    disjoint = _axis_box_solid(2.0, 3.0, 2.0, 3.0, 2.0, 3.0)
    res = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="sv-x01", excavation_solid=disjoint, length_unit="m"),
        _excavation_config(),
        output_directory=tmp_path / "exc",
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    cand = res.value.candidate_system
    assert len(cand.blocks) == 1
    assert math.isclose(_block_signed_volume(cand, cand.blocks[0]), 1.0, abs_tol=1e-9)
    assert len(res.value.lineage) == 1
    entry = res.value.lineage[0]
    assert entry.change_type == "unchanged"
    assert entry.child_block_ids == (cand.blocks[0].block_id,)
    assert not any(
        SourceId("EXCAVATION_FREE_FACE") in face.source.source_ids
        for face in cand.arrangement.faces
    )


def test_p4_02_sv_x02_complete_removal(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    enclosing = _axis_box_solid(-0.5, 1.5, -0.5, 1.5, -0.5, 1.5)
    res = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="sv-x02", excavation_solid=enclosing, length_unit="m"),
        _excavation_config(),
        output_directory=tmp_path / "exc",
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    assert len(res.value.candidate_system.blocks) == 0
    assert len(res.value.lineage) == 1
    assert res.value.lineage[0].change_type == "removed"
    assert res.value.lineage[0].child_block_ids == ()


def test_p4_02_sv_x03_slab_excavation_split(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    slab = _axis_box_solid(0.4, 0.6, -0.25, 1.25, -0.25, 1.25)
    res = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="sv-x03", excavation_solid=slab, length_unit="m"),
        _excavation_config(),
        output_directory=tmp_path / "exc",
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    cand = res.value.candidate_system
    assert len(cand.blocks) == 2
    vols = sorted(_block_signed_volume(cand, b) for b in cand.blocks)
    assert vols == pytest.approx([0.4, 0.4], abs=1e-9)
    assert len(res.value.lineage) == 1
    entry = res.value.lineage[0]
    assert entry.change_type == "split"
    assert set(entry.child_block_ids) == {b.block_id for b in cand.blocks}
    free_faces = [
        face for face in cand.arrangement.faces
        if SourceId("EXCAVATION_FREE_FACE") in face.source.source_ids
    ]
    assert len(free_faces) == 2


def test_p4_02_sv_x04_internal_cavity(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    cavity = _axis_box_solid(0.25, 0.75, 0.25, 0.75, 0.25, 0.75)
    res = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="sv-x04", excavation_solid=cavity, length_unit="m"),
        _excavation_config(),
        output_directory=tmp_path / "exc",
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    cand = res.value.candidate_system
    assert len(cand.blocks) == 1
    block = cand.blocks[0]
    assert len(block.cavity_shell_ids) == 1
    assert math.isclose(_block_signed_volume(cand, block), 0.875, abs_tol=1e-9)
    assert res.value.lineage[0].change_type == "modified"
    assert res.value.lineage[0].child_block_ids == (block.block_id,)


def test_p4_02_corner_notch_stays_single_connected_block_and_preserves_provenance(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    notch = _axis_box_solid(0.5, 1.5, 0.5, 1.5, -0.5, 1.5)
    res = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="corner-notch", excavation_solid=notch, length_unit="m"),
        _excavation_config(),
        output_directory=tmp_path / "exc",
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    cand = res.value.candidate_system
    # Remaining L-shaped block is a single connected component of volume 0.75
    assert len(cand.blocks) == 1
    assert res.value.lineage[0].change_type == "modified"
    assert math.isclose(_block_signed_volume(cand, cand.blocks[0]), 0.75, abs_tol=1e-9)
    # Original exterior faces that were merely trimmed must NOT be relabeled as EXCAVATION_FREE_FACE
    exterior_faces = [
        face for face in cand.arrangement.faces
        if SourceId("EXCAVATION_FREE_FACE") not in face.source.source_ids
    ]
    assert len(exterior_faces) >= 6


def test_p4_02_polygonal_tunnel_through_block_preserves_topology_and_volume(tmp_path: Path) -> None:
    recon = reconstruct(reference_case("T00"), p0_config(), output_directory=tmp_path / "recon")
    assert recon.validated_system is not None
    radius = 0.2
    n_sides = 12
    tunnel = tunnel_profile_to_solid(
        radius=radius,
        n_sides=n_sides,
        length=2.0,
        axis="y",
        center=(0.5, 0.5, 0.5),
    )
    res = excavate(
        recon.validated_system,
        ExcavationRequest(stage_id="tunnel-12", excavation_solid=tunnel, length_unit="m"),
        _excavation_config(),
        output_directory=tmp_path / "exc",
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    cand = res.value.candidate_system
    # Tunnel passes through the middle of the cube without splitting it -> 1 connected block
    assert len(cand.blocks) == 1
    expected_tunnel_area = 0.5 * n_sides * (radius ** 2) * math.sin(2.0 * math.pi / n_sides)
    expected_vol = 1.0 - expected_tunnel_area * 1.0
    assert math.isclose(_block_signed_volume(cand, cand.blocks[0]), expected_vol, abs_tol=1e-7)
