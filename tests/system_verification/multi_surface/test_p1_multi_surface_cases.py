"""P1-04 system verification tests for multi-surface vertices and collinear edges (SV-D01, SV-D02)."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceJoint, SourceModel
from tests.fixtures.assertions import (
    assert_approved_artifacts,
    block_adjacency_graph,
    block_volumes,
)
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p1_multi_config():
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            multi_surface_vertices=True,
            multi_surface_edges=True,
        ),
    )


def _plane_joint(
    source_id: str,
    origin: tuple[float, float, float],
    normal: tuple[float, float, float],
    *,
    half_extent: float = 2.0,
) -> SourceJoint:
    n = np.asarray(normal, dtype=float)
    n = n / np.linalg.norm(n)
    ref = np.array([1.0, 0.0, 0.0], dtype=float)
    if abs(float(np.dot(n, ref))) > 0.9:
        ref = np.array([0.0, 1.0, 0.0], dtype=float)
    u = np.cross(n, ref)
    u = u / np.linalg.norm(u)
    v = np.cross(n, u)
    basis = np.column_stack([u, v, n])
    loop = np.array(
        [
            [-half_extent, -half_extent],
            [half_extent, -half_extent],
            [half_extent, half_extent],
            [-half_extent, half_extent],
        ],
        dtype=float,
    )
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.asarray(origin, dtype=float),
                basis_xyz=basis,
            ),
            outer_loop_uv=loop,
        ),
    )


def test_sv_d01_four_plane_concurrence_single_vertex_and_fixed_partition(
    tmp_path: Path,
) -> None:
    cfg = _p1_multi_config()
    base_solid = reference_case("T01").solid
    joints = (
        _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
        _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
        _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
        _plane_joint("J3", (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
    )
    model = SourceModel(
        solid=base_solid,
        joints=joints,
        length_unit="m",
        metadata={"case": "SV-D01"},
    )
    out_dir = tmp_path / "sv_d01"
    result = reconstruct(model, cfg, output_directory=out_dir)

    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    system = result.validated_system.candidate_system

    # Exactly one interior vertex at (0.5, 0.5, 0.5) with >= 4 incident surfaces
    center = np.array([0.5, 0.5, 0.5], dtype=float)
    center_vertices = [
        v
        for v in system.arrangement.network.vertices.vertices
        if float(np.linalg.norm(v.xyz - center)) <= 1e-8
    ]
    assert len(center_vertices) == 1
    assert len(center_vertices[0].incident_surface_ids) >= 4

    # Fixed reference partition: 14 blocks (6 * 1/48 + 6 * 5/48 + 2 * 1/8)
    expected_volumes = sorted([1.0 / 48.0] * 6 + [5.0 / 48.0] * 6 + [0.125] * 2)
    volumes = sorted(block_volumes(result, cfg))
    assert len(volumes) == 14
    assert volumes == pytest.approx(expected_volumes, abs=1e-9)

    # Reversed joint order invariance: no vertex proliferation, identical partition & adjacency
    rev_model = SourceModel(
        solid=base_solid,
        joints=tuple(reversed(joints)),
        length_unit="m",
        metadata={"case": "SV-D01-reversed"},
    )
    rev_res = reconstruct(rev_model, cfg, output_directory=tmp_path / "sv_d01_rev")
    assert rev_res.status == OperationStatus.SUCCESS
    assert rev_res.validated_system is not None
    rev_center_vertices = [
        v
        for v in rev_res.validated_system.candidate_system.arrangement.network.vertices.vertices
        if float(np.linalg.norm(v.xyz - center)) <= 1e-8
    ]
    assert len(rev_center_vertices) == 1
    assert sorted(block_volumes(rev_res, cfg)) == pytest.approx(expected_volumes, abs=1e-9)
    assert len(block_adjacency_graph(result)) == len(
        block_adjacency_graph(rev_res)
    )
    assert_approved_artifacts(result, out_dir)


def test_sv_d02_three_joints_collinear_edge_consolidation_and_order_invariance(
    tmp_path: Path,
) -> None:
    cfg = _p1_multi_config()
    base_solid = reference_case("T01").solid
    joints = (
        _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
        _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
        _plane_joint("J2", (0.5, 0.5, 0.5), (1.0, 1.0, 0.0)),
    )
    model = SourceModel(
        solid=base_solid,
        joints=joints,
        length_unit="m",
        metadata={"case": "SV-D02"},
    )
    out_dir = tmp_path / "sv_d02"
    result = reconstruct(model, cfg, output_directory=out_dir)

    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    system = result.validated_system.candidate_system

    # 6 columnar blocks (no ghost wedge blocks)
    expected_volumes = sorted([0.125] * 4 + [0.25] * 2)
    volumes = sorted(block_volumes(result, cfg))
    assert len(volumes) == 6
    assert volumes == pytest.approx(expected_volumes, abs=1e-9)

    # Collinear edge along x=0.5, y=0.5, z in [0, 1] consolidated with union of J0, J1, J2
    v_by_id = {v.vertex_id: v for v in system.arrangement.network.vertices.vertices}
    collinear_edges = []
    for edge in system.arrangement.network.edges:
        p0 = v_by_id[edge.start_vertex_id].xyz
        p1 = v_by_id[edge.end_vertex_id].xyz
        if (
            abs(float(p0[0]) - 0.5) <= 1e-8
            and abs(float(p0[1]) - 0.5) <= 1e-8
            and abs(float(p1[0]) - 0.5) <= 1e-8
            and abs(float(p1[1]) - 0.5) <= 1e-8
            and min(float(p0[2]), float(p1[2])) >= -1e-8
            and max(float(p0[2]), float(p1[2])) <= 1.0 + 1e-8
        ):
            collinear_edges.append(edge)
    undirected_pairs = {
        tuple(sorted((int(edge.start_vertex_id), int(edge.end_vertex_id))))
        for edge in collinear_edges
    }
    assert len(undirected_pairs) == 1
    assert all(len(edge.incident_surface_ids) >= 3 for edge in collinear_edges)

    # Input order invariance
    rev_model = SourceModel(
        solid=base_solid,
        joints=tuple(reversed(joints)),
        length_unit="m",
        metadata={"case": "SV-D02-reversed"},
    )
    rev_res = reconstruct(rev_model, cfg, output_directory=tmp_path / "sv_d02_rev")
    assert rev_res.status == OperationStatus.SUCCESS
    assert sorted(block_volumes(rev_res, cfg)) == pytest.approx(expected_volumes, abs=1e-9)
    assert_approved_artifacts(result, out_dir)


def test_p0_mode_keeps_four_plane_and_collinear_edge_unsupported(
    tmp_path: Path,
) -> None:
    cfg = system_config()
    base_solid = reference_case("T01").solid

    sv_d01_model = SourceModel(
        solid=base_solid,
        joints=(
            _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
            _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
            _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
            _plane_joint("J3", (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
        ),
        length_unit="m",
        metadata={"case": "SV-D01-P0"},
    )
    res_d01 = reconstruct(sv_d01_model, cfg, output_directory=tmp_path / "d01_p0")
    assert res_d01.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT" for d in res_d01.diagnostics)

    sv_d02_model = SourceModel(
        solid=base_solid,
        joints=(
            _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
            _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
            _plane_joint("J2", (0.5, 0.5, 0.5), (1.0, 1.0, 0.0)),
        ),
        length_unit="m",
        metadata={"case": "SV-D02-P0"},
    )
    res_d02 = reconstruct(sv_d02_model, cfg, output_directory=tmp_path / "d02_p0")
    assert res_d02.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT" for d in res_d02.diagnostics)
