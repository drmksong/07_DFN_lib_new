"""P2-03 system/unit verification tests for nonmanifold contacts and volume connectedness."""

from dataclasses import replace

import numpy as np
import pytest

from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem, Shell
from rockblocks.domain.enums import CheckStatus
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
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.verification.block_checks import check_block_connectedness
from rockblocks.verification.topology_checks import check_vertex_neighborhoods
from tests.fixtures.builders import system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _p2_nm_context(tmp_path, name: str, *, nonmanifold: bool) -> RunContext:
    base = system_config()
    cfg = replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            multiple_shells=True,
            nonmanifold_contacts=nonmanifold,
        ),
    )
    return RunContext(
        run_id=name,
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / name),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )


def _add_box(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    *,
    verts: list[Vertex],
    edges: list[DirectedEdge],
    faces: list[FacePatch],
    vert_map: dict[tuple[float, float, float], VertexId],
    edge_map: dict[tuple[int, int], EdgeId],
    reverse_faces: bool = False,
) -> Shell:
    def _vid(pt: tuple[float, float, float]) -> VertexId:
        if pt not in vert_map:
            vid = VertexId(len(verts))
            verts.append(Vertex(vid, np.array(pt, dtype=float), (SurfaceId(0),), (TraceId(0),)))
            vert_map[pt] = vid
        return vert_map[pt]

    def _eid(u: VertexId, v: VertexId) -> EdgeId:
        key = (int(u), int(v))
        if key not in edge_map:
            fid = EdgeId(len(edges))
            rid = EdgeId(len(edges) + 1)
            edges.append(DirectedEdge(fid, u, v, rid, (SurfaceId(0),)))
            edges.append(DirectedEdge(rid, v, u, fid, (SurfaceId(0),)))
            edge_map[(int(u), int(v))] = fid
            edge_map[(int(v), int(u))] = rid
        return edge_map[key]

    corners = [
        _vid((x0, y0, z0)),
        _vid((x1, y0, z0)),
        _vid((x1, y1, z0)),
        _vid((x0, y1, z0)),
        _vid((x0, y0, z1)),
        _vid((x1, y0, z1)),
        _vid((x1, y1, z1)),
        _vid((x0, y1, z1)),
    ]
    quads = [
        (0, 3, 2, 1),
        (4, 5, 6, 7),
        (0, 1, 5, 4),
        (1, 2, 6, 5),
        (2, 3, 7, 6),
        (3, 0, 4, 7),
    ]
    face_uses: list[FaceUse] = []
    for quad in quads:
        loop_vs = [corners[i] for i in (reversed(quad) if reverse_faces else quad)]
        eids = tuple(_eid(loop_vs[i], loop_vs[(i + 1) % 4]) for i in range(4))
        fid = FaceId(len(faces))
        faces.append(
            FacePatch(fid, (SurfaceId(0),), EdgeLoop(eids), (), SourceReference(source_ids=(SourceId("b"),)))
        )
        face_uses.append(FaceUse(FaceUseId(len(faces) - 1), fid, 1))
    return Shell(ShellId(len(faces)), tuple(face_uses))


def _add_tet(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    p3: tuple[float, float, float],
    *,
    verts: list[Vertex],
    edges: list[DirectedEdge],
    faces: list[FacePatch],
    vert_map: dict[tuple[float, float, float], VertexId],
    edge_map: dict[tuple[int, int], EdgeId],
    shell_id: int,
    reverse_faces: bool = False,
    reuse_faces: list[FacePatch] | None = None,
) -> tuple[Shell, list[FacePatch]]:
    def _vid(pt: tuple[float, float, float]) -> VertexId:
        if pt not in vert_map:
            vid = VertexId(len(verts))
            verts.append(Vertex(vid, np.array(pt, dtype=float), (SurfaceId(0),), (TraceId(0),)))
            vert_map[pt] = vid
        return vert_map[pt]

    def _eid(u: VertexId, v: VertexId) -> EdgeId:
        key = (int(u), int(v))
        if key not in edge_map:
            fid = EdgeId(len(edges))
            rid = EdgeId(len(edges) + 1)
            edges.append(DirectedEdge(fid, u, v, rid, (SurfaceId(0),)))
            edges.append(DirectedEdge(rid, v, u, fid, (SurfaceId(0),)))
            edge_map[(int(u), int(v))] = fid
            edge_map[(int(v), int(u))] = rid
        return edge_map[key]

    if reuse_faces is not None:
        face_uses = tuple(
            FaceUse(FaceUseId(100 + idx), face.face_id, -1 if reverse_faces else 1)
            for idx, face in enumerate(reuse_faces)
        )
        return Shell(ShellId(shell_id), face_uses), reuse_faces

    c = [_vid(p) for p in (p0, p1, p2, p3)]
    tris = [(0, 2, 1), (0, 1, 3), (0, 3, 2), (1, 2, 3)]
    created: list[FacePatch] = []
    face_uses_list: list[FaceUse] = []
    for tri in tris:
        eids = tuple(_eid(c[tri[i]], c[tri[(i + 1) % 3]]) for i in range(3))
        fid = FaceId(len(faces))
        fp = FacePatch(fid, (SurfaceId(0),), EdgeLoop(eids), (), SourceReference(source_ids=(SourceId("tet"),)))
        faces.append(fp)
        created.append(fp)
        face_uses_list.append(FaceUse(FaceUseId(len(faces) - 1), fid, -1 if reverse_faces else 1))
    return Shell(ShellId(shell_id), tuple(face_uses_list)), created


def test_p2_03_inter_block_vertex_contact_allowed_but_self_pinch_blocked(tmp_path) -> None:
    verts: list[Vertex] = []
    edges: list[DirectedEdge] = []
    faces: list[FacePatch] = []
    vmap: dict = {}
    emap: dict = {}

    # Outer [0,1]^3 with an internal tetrahedron whose apex touches corner (0,0,0).
    s_outer = _add_box(0.0, 1.0, 0.0, 1.0, 0.0, 1.0, verts=verts, edges=edges, faces=faces, vert_map=vmap, edge_map=emap)
    tet_pts = ((0.0, 0.0, 0.0), (0.3, 0.1, 0.4), (0.1, 0.3, 0.4), (0.2, 0.2, 0.5))
    s_inner, tet_faces = _add_tet(*tet_pts, verts=verts, edges=edges, faces=faces, vert_map=vmap, edge_map=emap, shell_id=2, reverse_faces=False)
    s_cav, _ = _add_tet(*tet_pts, verts=verts, edges=edges, faces=faces, vert_map=vmap, edge_map=emap, shell_id=1, reverse_faces=True, reuse_faces=tet_faces)

    system = CandidateBlockSystem(
        arrangement=FaceArrangement(
            network=EdgeNetwork(VertexTable(tuple(verts), "nm-1"), tuple(edges), {}, "nm-1"),
            faces=tuple(faces),
            model_revision="nm-1",
        ),
        shells=(
            Shell(ShellId(0), s_outer.face_uses),
            Shell(ShellId(1), s_cav.face_uses),
            Shell(ShellId(2), s_inner.face_uses),
        ),
        blocks=(
            BlockCandidate(BlockId(0), ShellId(0), (ShellId(1),)),
            BlockCandidate(BlockId(1), ShellId(2), ()),
        ),
        model_revision="nm-1",
    )

    # Without nonmanifold_contacts -> outer/cavity contact is rejected.
    ctx_off = _p2_nm_context(tmp_path, "nm-off", nonmanifold=False)
    b_off = PythonGeometryBackend(ctx_off.config.tolerances, multiple_shells=True, nonmanifold_contacts=False)
    res_off = check_block_connectedness(system, ctx_off, backend=b_off)
    assert res_off.status != CheckStatus.PASS

    # With nonmanifold_contacts=True -> allowed!
    ctx_on = _p2_nm_context(tmp_path, "nm-on", nonmanifold=True)
    b_on = PythonGeometryBackend(ctx_on.config.tolerances, multiple_shells=True, nonmanifold_contacts=True)
    assert check_vertex_neighborhoods(system).status == CheckStatus.PASS
    assert check_block_connectedness(system, ctx_on, backend=b_on).status == CheckStatus.PASS


def test_p2_03_single_shell_pinch_edge_rejected_by_volume_connectedness(tmp_path) -> None:
    verts: list[Vertex] = []
    edges: list[DirectedEdge] = []
    faces: list[FacePatch] = []
    vmap: dict = {}
    emap: dict = {}

    # Two boxes [0,0.5]x[0,0.5]x[0,1] and [0.5,1]x[0.5,1]x[0,1] touching ONLY along edge (0.5,0.5,z)
    # combined into a SINGLE shell -> must FAIL check_block_connectedness!
    s_a = _add_box(0.0, 0.5, 0.0, 0.5, 0.0, 1.0, verts=verts, edges=edges, faces=faces, vert_map=vmap, edge_map=emap)
    s_b = _add_box(0.5, 1.0, 0.5, 1.0, 0.0, 1.0, verts=verts, edges=edges, faces=faces, vert_map=vmap, edge_map=emap)
    combined_shell = Shell(ShellId(0), s_a.face_uses + s_b.face_uses)
    system = CandidateBlockSystem(
        arrangement=FaceArrangement(
            network=EdgeNetwork(VertexTable(tuple(verts), "pinch-e"), tuple(edges), {}, "pinch-e"),
            faces=tuple(faces),
            model_revision="pinch-e",
        ),
        shells=(combined_shell,),
        blocks=(BlockCandidate(BlockId(0), ShellId(0), ()),),
        model_revision="pinch-e",
    )
    ctx = _p2_nm_context(tmp_path, "pinch-edge", nonmanifold=True)
    backend = PythonGeometryBackend(ctx.config.tolerances, multiple_shells=True, nonmanifold_contacts=True)
    res = check_block_connectedness(system, ctx, backend=backend)
    assert res.status == CheckStatus.FAIL
    assert any(d.code == "NONMANIFOLD_BOUNDARY" for d in res.diagnostics)
