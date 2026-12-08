"""P1-06 unit tests for generalized system_checks (coplanar 2D union, resource limit, non-convex)."""

from dataclasses import replace

import numpy as np
import pytest

from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem, Shell
from rockblocks.domain.enums import CheckStatus, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import (
    BlockId,
    EdgeId,
    FaceId,
    FaceUseId,
    ShellId,
    SourceId,
    SurfaceId,
    TraceId,
    VertexId,
)
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.topology import (
    DirectedEdge,
    EdgeLoop,
    EdgeNetwork,
    FaceArrangement,
    FacePatch,
    FaceUse,
    Vertex,
    VertexTable,
)
from rockblocks.domain.verification import VerificationProfile
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.normalization.service import NormalizationService
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.verification.system_checks import (
    check_coverage,
    check_interior_overlaps,
)
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _make_context(tmp_path, name: str, *, max_cells: int = 1000) -> RunContext:
    base = system_config()
    cfg = replace(
        base,
        verification_profile=VerificationProfile(
            profile_id="p1-system",
            required_check_ids=base.verification_profile.required_check_ids,
            maximum_reference_cells=max_cells,
        ),
    )
    return RunContext(
        run_id=name,
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / name),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )


def _box_shell_and_faces(
    *,
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    v_offset: int,
    e_offset: int,
    f_offset: int,
    s_offset: int,
):
    coords = [
        (x0, y0, z0),
        (x1, y0, z0),
        (x1, y1, z0),
        (x0, y1, z0),
        (x0, y0, z1),
        (x1, y0, z1),
        (x1, y1, z1),
        (x0, y1, z1),
    ]
    vertices = [
        Vertex(VertexId(v_offset + idx), np.array(pt), (SurfaceId(0),), (TraceId(0),))
        for idx, pt in enumerate(coords)
    ]
    quads = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]
    edges: list[DirectedEdge] = []
    faces: list[FacePatch] = []
    face_uses: list[FaceUse] = []
    eid = e_offset
    for q_idx, quad in enumerate(quads):
        loop_eids = []
        for k in range(4):
            u = v_offset + quad[k]
            v = v_offset + quad[(k + 1) % 4]
            fwd = DirectedEdge(
                EdgeId(eid), VertexId(u), VertexId(v), EdgeId(eid + 1), (SurfaceId(0),)
            )
            rev = DirectedEdge(
                EdgeId(eid + 1), VertexId(v), VertexId(u), EdgeId(eid), (SurfaceId(0),)
            )
            edges.extend((fwd, rev))
            loop_eids.append(EdgeId(eid))
            eid += 2
        fid = FaceId(f_offset + q_idx)
        faces.append(
            FacePatch(
                face_id=fid,
                support_surface_ids=(SurfaceId(0),),
                outer_loop=EdgeLoop(tuple(loop_eids)),
                inner_loops=(),
                source=SourceReference(source_ids=(SourceId("b"),)),
            )
        )
        face_uses.append(FaceUse(FaceUseId(f_offset + q_idx), fid, 1))
    shell = Shell(ShellId(s_offset), tuple(face_uses))
    return vertices, edges, faces, shell


def test_p1_06_coplanar_2d_union_does_not_double_count_overlapping_patches(
    tmp_path,
) -> None:
    """Overlapping coplanar patches that leave a 1e-6 rock bridge must NOT appear closed."""
    ctx = _make_context(tmp_path, "coplanar-union")
    backend = PythonGeometryBackend(ctx.config.tolerances, coplanar_overlaps=True)
    base_working = NormalizationService(backend).prepare(
        reference_case("T00"), ctx.config.normalization_policy, ctx
    ).value
    assert base_working is not None

    frame = LocalFrame(
        origin_xyz=np.array([0.5, 0.0, 0.0]),
        basis_xyz=np.array(
            [[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]
        ),
    )
    # Two overlapping patches on x=0.5, both covering y in [0, 0.999999] (leaving 1e-6 bridge!).
    # Naive area summation would give 0.999999 + 0.999999 > 1.0 and falsely claim closed!
    j1 = CuttingSurface(
        surface_id=SurfaceId(100),
        region=PolygonRegion(
            frame=frame,
            outer_loop_uv=np.array([[0.0, 0.0], [0.999999, 0.0], [0.999999, 1.0], [0.0, 1.0]]),
        ),
        source=SourceReference(source_ids=(SourceId("j1"),)),
        boundary_roles=frozenset(),
    )
    j2 = CuttingSurface(
        surface_id=SurfaceId(101),
        region=PolygonRegion(
            frame=frame,
            outer_loop_uv=np.array([[0.0, 0.0], [0.999999, 0.0], [0.999999, 1.0], [0.0, 1.0]]),
        ),
        source=SourceReference(source_ids=(SourceId("j2"),)),
        boundary_roles=frozenset(),
    )
    working_with_bridge = replace(
        base_working,
        surfaces=base_working.surfaces + (j1, j2),
    )
    # Single unit-cube candidate block (from T00) matches the single bridged region.
    from rockblocks.application.pipeline import ReconstructionPipeline
    from rockblocks.geometry.spatial_index import BoundingBoxIndex

    t00_res = ReconstructionPipeline(backend, BoundingBoxIndex()).run(
        reference_case("T00"), _make_context(tmp_path, "t00-base")
    )
    assert t00_res.candidate_system is not None
    cov = check_coverage(
        t00_res.candidate_system,
        working_with_bridge,
        ctx,
        backend=backend,
    )
    assert cov.status == CheckStatus.PASS, cov.diagnostics


def test_p1_06_maximum_reference_cells_exceeded_returns_indeterminate_resource_limit(
    tmp_path,
) -> None:
    ctx = _make_context(tmp_path, "resource-limit", max_cells=2)
    backend = PythonGeometryBackend(ctx.config.tolerances)
    from rockblocks.application.pipeline import ReconstructionPipeline
    from rockblocks.geometry.spatial_index import BoundingBoxIndex

    res = ReconstructionPipeline(backend, BoundingBoxIndex()).run(
        reference_case("T04"), ctx
    )
    assert res.status != OperationStatus.SUCCESS
    assert res.validated_system is None
    assert any(d.code == "RESOURCE_LIMIT" for d in res.diagnostics)


def test_p1_06_nonconvex_aabb_overlapping_blocks_return_indeterminate(tmp_path) -> None:
    ctx = _make_context(tmp_path, "nonconvex-overlap")
    backend = PythonGeometryBackend(ctx.config.tolerances)

    # Build an L-shaped non-convex block (not overlapping a second small box inside its notch)
    # by taking a box and indenting one vertex inward so it is non-convex.
    v1, e1, f1, s1 = _box_shell_and_faces(
        x0=0.0, x1=1.0, y0=0.0, y1=1.0, z0=0.0, z1=1.0,
        v_offset=0, e_offset=0, f_offset=0, s_offset=0,
    )
    # Perturb vertex 2 (1, 1, 0) inward to (0.3, 0.3, 0) to make block 0 non-convex.
    v1[2] = Vertex(VertexId(2), np.array([0.3, 0.3, 0.0]), (SurfaceId(0),), (TraceId(0),))
    # Block 1 lies in [0.6, 0.9] x [0.6, 0.9] x [0.1, 0.4] (inside block 0's AABB!).
    v2, e2, f2, s2 = _box_shell_and_faces(
        x0=0.6, x1=0.9, y0=0.6, y1=0.9, z0=0.1, z1=0.4,
        v_offset=8, e_offset=48, f_offset=6, s_offset=1,
    )
    system = CandidateBlockSystem(
        arrangement=FaceArrangement(
            network=EdgeNetwork(
                vertices=VertexTable(tuple(v1 + v2), "rev-1"),
                edges=tuple(e1 + e2),
                trace_edge_ids={},
                model_revision="rev-1",
            ),
            faces=tuple(f1 + f2),
            model_revision="rev-1",
        ),
        shells=(s1, s2),
        blocks=(
            BlockCandidate(BlockId(0), ShellId(0), ()),
            BlockCandidate(BlockId(1), ShellId(1), ()),
        ),
        model_revision="rev-1",
    )
    overlap_res = check_interior_overlaps(system, ctx, backend=backend)
    assert overlap_res.status == CheckStatus.INDETERMINATE
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in overlap_res.diagnostics)
