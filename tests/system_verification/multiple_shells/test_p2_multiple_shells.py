"""P2-02 system verification tests for multiple shells and cavity blocks (SV-M01, SV-M02)."""

from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.domain.enums import BoundaryRole, CheckStatus, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceJoint, SourceModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.geometry.transforms import build_frame
from rockblocks.domain.geometry import Plane
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.verification.block_checks import (
    check_block_connectedness,
    check_block_volumes,
    check_shell_orientation,
)
from rockblocks.verification.system_checks import (
    check_interface_consistency,
    check_volume_balance,
)
from tests.fixtures.builders import reference_model, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p2_multi_shell_config(*, enabled: bool = True):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            multiple_shells=enabled,
        ),
    )


def _triangle_joint(
    source_id: str,
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
) -> SourceJoint:
    a = np.asarray(p0, dtype=float)
    b = np.asarray(p1, dtype=float)
    c = np.asarray(p2, dtype=float)
    normal = np.cross(b - a, c - a)
    normal = normal / np.linalg.norm(normal)
    frame_res = build_frame(
        Plane(origin_xyz=a, unit_normal_xyz=normal),
        preferred_axis=b - a,
    )
    assert frame_res.is_success and frame_res.value is not None
    frame = frame_res.value
    uv = np.array(
        [
            [
                float(np.dot(pt - frame.origin_xyz, frame.basis_xyz[:, 0])),
                float(np.dot(pt - frame.origin_xyz, frame.basis_xyz[:, 1])),
            ]
            for pt in (a, b, c)
        ],
        dtype=float,
    )
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(frame=frame, outer_loop_uv=uv),
    )


def _sv_m01_model() -> SourceModel:
    # 04 §11 SV-M01: A=(0.25,0.25,0.25), B=(0.75,0.25,0.25), C=(0.25,0.75,0.25), D=(0.25,0.25,0.75)
    a = (0.25, 0.25, 0.25)
    b = (0.75, 0.25, 0.25)
    c = (0.25, 0.75, 0.25)
    d = (0.25, 0.25, 0.75)
    return reference_model(
        (
            _triangle_joint("tri-abc", a, c, b),
            _triangle_joint("tri-abd", a, b, d),
            _triangle_joint("tri-acd", a, d, c),
            _triangle_joint("tri-bcd", b, c, d),
        )
    )


def _sv_m02_model() -> SourceModel:
    # 04 §11 SV-M02: remove triangle BCD from SV-M01
    a = (0.25, 0.25, 0.25)
    b = (0.75, 0.25, 0.25)
    c = (0.25, 0.75, 0.25)
    d = (0.25, 0.25, 0.75)
    return reference_model(
        (
            _triangle_joint("tri-abc", a, c, b),
            _triangle_joint("tri-abd", a, b, d),
            _triangle_joint("tri-acd", a, d, c),
        )
    )


def test_sv_m01_internal_tetrahedron_and_cavity_host_block(tmp_path: Path) -> None:
    cfg = _p2_multi_shell_config(enabled=True)
    ctx = RunContext(
        run_id="sv-m01",
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / "sv-m01"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    backend = PythonGeometryBackend(cfg.tolerances, multiple_shells=True)
    pipe = ReconstructionPipeline(backend, BoundingBoxIndex())

    w = pipe.normalization.prepare(_sv_m01_model(), cfg.normalization_policy, ctx).value
    assert w is not None
    si = pipe.surface_intersections.build(w, context=ctx).value
    tn = pipe.trace_network.build(w, si, context=ctx).value
    vt = pipe.vertices.build(tn, w, ctx).value
    en = pipe.edges.build(tn, vt, ctx).value
    ev = pipe.edge_cleanup.build_active_view(en, ctx).value
    fa = pipe.face_tracer.trace(ev, w, ctx).value
    fc = pipe.face_cleanup.classify(fa, ctx).value
    sh = pipe.block_tracer.trace_shells(fc, w, ctx).value
    sg = pipe.shell_grouper.group(sh, fa, w, ctx).value
    assert sg is not None
    cand_res = pipe.region_classifier.classify(sg, fa, w, ctx)
    assert cand_res.status == OperationStatus.SUCCESS and cand_res.value is not None
    cand = cand_res.value
    assert len(cand.blocks) == 2

    cavity_blocks = [b for b in cand.blocks if b.cavity_shell_ids]
    assert len(cavity_blocks) == 1
    assert len(cavity_blocks[0].cavity_shell_ids) == 1

    # Measure block volumes: 1/48 and 47/48, total = 1.0
    shells = {s.shell_id: s for s in cand.shells}
    vols = []
    for block in cand.blocks:
        v = backend.measure_shell(shells[block.outer_shell_id], cand.arrangement).value.value
        for cid in block.cavity_shell_ids:
            v += backend.measure_shell(shells[cid], cand.arrangement).value.value
        vols.append(v)
    assert sorted(vols) == pytest.approx([1.0 / 48.0, 47.0 / 48.0], abs=1e-10)

    # point_in_block distinguishes cavity interior from host block
    host_block = cavity_blocks[0]
    inner_block = [b for b in cand.blocks if not b.cavity_shell_ids][0]
    tet_center = np.array([0.375, 0.375, 0.375])
    assert backend.point_in_block(tet_center, inner_block, cand).value == 1
    assert backend.point_in_block(tet_center, host_block, cand).value == -1
    assert backend.point_in_block(np.array([0.1, 0.1, 0.1]), host_block, cand).value == 1

    # Interfaces and block/system checks
    ifaces_res = pipe.interfaces.build(cand, w, ctx)
    assert ifaces_res.is_success and ifaces_res.value is not None
    joint_ifaces = [i for i in ifaces_res.value if BoundaryRole.JOINT_INTERFACE in i.boundary_roles]
    assert len(joint_ifaces) == 4
    assert check_block_volumes(cand, ctx, backend=backend).status == CheckStatus.PASS
    assert check_block_connectedness(cand, ctx, backend=backend).status == CheckStatus.PASS
    assert check_shell_orientation(cand, ctx, backend=backend).status == CheckStatus.PASS
    assert check_volume_balance(cand, w, ctx, backend=backend).status == CheckStatus.PASS
    assert check_interface_consistency(cand, ifaces_res.value, w, ctx).status == CheckStatus.PASS

    # End-to-end reconstruct() approval with all 14 checks (Gate E2)
    e2e = reconstruct(_sv_m01_model(), cfg, output_directory=tmp_path / "sv-m01-e2e")
    assert e2e.status == OperationStatus.SUCCESS, e2e.diagnostics
    assert e2e.validated_system is not None
    assert len(e2e.validated_system.candidate_system.blocks) == 2


def test_sv_m02_missing_tetrahedron_face_leaves_single_unit_block(tmp_path: Path) -> None:
    cfg = _p2_multi_shell_config(enabled=True)
    res = reconstruct(_sv_m02_model(), cfg, output_directory=tmp_path / "sv-m02")
    assert res.status == OperationStatus.SUCCESS, res.diagnostics
    assert res.validated_system is not None
    assert len(res.validated_system.candidate_system.blocks) == 1


def test_sv_m01_p0_mode_rejects_multiple_shells(tmp_path: Path) -> None:
    cfg = _p2_multi_shell_config(enabled=False)
    res = reconstruct(_sv_m01_model(), cfg, output_directory=tmp_path / "sv-m01-p0")
    assert res.status == OperationStatus.UNSUPPORTED
    assert res.validated_system is None
    assert any(d.code == "UNSUPPORTED_MULTIPLE_SHELLS" for d in res.diagnostics)
