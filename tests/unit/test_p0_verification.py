from dataclasses import replace
import json

import numpy as np
import pytest

from rockblocks.application.config import RunConfig
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    RegionSide,
    SharedInterface,
    Shell,
)
from rockblocks.domain.enums import (
    BoundaryRole,
    CheckStatus,
    OperationStatus,
)
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import (
    BlockId,
    EdgeId,
    FaceId,
    FaceUseId,
    ShellId,
    SourceId,
    SurfaceId,
    VertexId,
)
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.source import (
    SourceBoundaryFace,
    SourceJoint,
    SourceModel,
    SourceSolid,
)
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
from rockblocks.domain.verification import (
    CheckResult,
    VerificationProfile,
    VerificationReport,
)
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.verification.block_checks import (
    check_block_connectedness,
    check_block_volumes,
    check_shell_orientation,
)
from rockblocks.verification.geometry_checks import (
    check_geometric_incidence,
    check_self_intersections,
)
from rockblocks.verification.input_checks import check_source_model
from rockblocks.verification.service import VerificationService
from rockblocks.verification.system_checks import (
    check_coverage,
    check_duplicate_blocks,
    check_interface_consistency,
    check_interior_overlaps,
    check_volume_balance,
)
from rockblocks.verification.topology_checks import (
    check_edge_reversals,
    check_shell_closure,
    check_vertex_neighborhoods,
)
from tests.fixtures.builders import (
    P0_REQUIRED_CHECK_IDS,
    cube_boundaries,
    p0_config,
    reference_model,
    reverse_model_orientation,
)
from tests.unit.test_p0_geometry_backend import make_cube_candidate_system

pytestmark = [pytest.mark.unit, pytest.mark.p0]


class TempArtifactStore:
    def __init__(self, root) -> None:
        self.root = root

    def write_json(self, relative_path, payload):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, allow_nan=False),
            encoding="utf-8",
        )
        return relative_path

    def write_arrays(self, relative_path, arrays):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez(path, **arrays)
        return relative_path

    def write_text(self, relative_path, text):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return relative_path


class NullEventSink:
    def emit(self, event):
        del event


def make_context(
    tmp_path,
    *,
    config: RunConfig | None = None,
) -> RunContext:
    return RunContext(
        run_id="verification-test",
        config=config or p0_config(),
        artifact_store=TempArtifactStore(tmp_path),
        event_sink=NullEventSink(),
        cancellation=CancellationToken(),
    )


def cube_working(system: CandidateBlockSystem) -> WorkingModel:
    boundaries = cube_boundaries()
    surfaces = tuple(
        CuttingSurface(
            surface_id=SurfaceId(index),
            region=boundary.region,
            source=SourceReference(source_ids=(boundary.source_id,)),
            boundary_roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
        )
        for index, boundary in enumerate(boundaries)
    )
    return WorkingModel(
        model_revision=system.model_revision,
        surfaces=surfaces,
        source_model_ref="source",
        change_records=(),
    )


def cube_source_model() -> SourceModel:
    return reference_model()


def cube_system_working_interfaces() -> (
    tuple[CandidateBlockSystem, WorkingModel, tuple[SharedInterface, ...]]
):
    base = make_cube_candidate_system()
    working = cube_working(base)
    surface_by_id = {int(s.surface_id): s for s in working.surfaces}
    # Map faces 0..5 (bottom, top, left, right, front, back) to cube_boundaries indices
    surf_map = (4, 5, 0, 1, 2, 3)
    faces = tuple(
        replace(
            face,
            support_surface_ids=(SurfaceId(surf_map[idx]),),
            source=surface_by_id[surf_map[idx]].source,
        )
        for idx, face in enumerate(base.arrangement.faces)
    )
    system = replace(
        base,
        arrangement=replace(base.arrangement, faces=faces),
    )
    interfaces = tuple(
        SharedInterface(
            face_id=face.face_id,
            side_a=RegionSide(block_id=BlockId(1), exterior_region_ref=None),
            side_b=RegionSide(block_id=None, exterior_region_ref="exterior"),
            boundary_roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
            source_ids=surface_by_id[surf_map[idx]].source.source_ids,
        )
        for idx, face in enumerate(faces)
    )
    return system, working, interfaces


def _make_boxes_system(
    boxes: tuple[tuple[float, float, float, float, float, float], ...],
    *,
    revision: str = "test",
) -> CandidateBlockSystem:
    vertices: list[Vertex] = []
    edges: list[DirectedEdge] = []
    faces: list[FacePatch] = []
    shells: list[Shell] = []
    blocks: list[BlockCandidate] = []

    for box_idx, (x0, x1, y0, y1, z0, z1) in enumerate(boxes):
        corners = (
            np.array([x0, y0, z0]),
            np.array([x1, y0, z0]),
            np.array([x1, y1, z0]),
            np.array([x0, y1, z0]),
            np.array([x0, y0, z1]),
            np.array([x1, y0, z1]),
            np.array([x1, y1, z1]),
            np.array([x0, y1, z1]),
        )
        v_offset = len(vertices)
        for offset, pt in enumerate(corners):
            vertices.append(Vertex(VertexId(v_offset + offset), pt, (), ()))

        pair_fwd: dict[tuple[int, int], EdgeId] = {}
        pair_rev: dict[tuple[int, int], EdgeId] = {}

        def _dir(u: int, v: int) -> EdgeId:
            if u < v:
                key = (u, v)
                if key not in pair_fwd:
                    fwd = EdgeId(len(edges))
                    rev = EdgeId(len(edges) + 1)
                    pair_fwd[key] = fwd
                    pair_rev[key] = rev
                    edges.append(
                        DirectedEdge(
                            fwd,
                            VertexId(v_offset + u),
                            VertexId(v_offset + v),
                            rev,
                            (),
                        )
                    )
                    edges.append(
                        DirectedEdge(
                            rev,
                            VertexId(v_offset + v),
                            VertexId(v_offset + u),
                            fwd,
                            (),
                        )
                    )
                return pair_fwd[key]
            _dir(v, u)
            return pair_rev[(v, u)]

        quads = (
            (0, 3, 2, 1),
            (4, 5, 6, 7),
            (0, 1, 5, 4),
            (2, 3, 7, 6),
            (3, 0, 4, 7),
            (1, 2, 6, 5),
        )
        shell_uses: list[FaceUse] = []
        for quad in quads:
            fid = FaceId(len(faces))
            loop = EdgeLoop(
                tuple(_dir(quad[i], quad[(i + 1) % 4]) for i in range(4))
            )
            faces.append(
                FacePatch(fid, (), loop, (), SourceReference(source_ids=()))
            )
            shell_uses.append(
                FaceUse(FaceUseId(len(shell_uses) + box_idx * 6), fid, 1)
            )
        sid = ShellId(box_idx)
        shells.append(Shell(sid, tuple(shell_uses)))
        blocks.append(BlockCandidate(BlockId(box_idx), sid, ()))

    arrangement = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(tuple(vertices), revision),
            edges=tuple(edges),
            trace_edge_ids={},
            model_revision=revision,
        ),
        faces=tuple(faces),
        model_revision=revision,
    )
    return CandidateBlockSystem(
        arrangement=arrangement,
        shells=tuple(shells),
        blocks=tuple(blocks),
        model_revision=revision,
    )


def _xy_quad_boundary(source_id: str, z: float = 0.0) -> SourceBoundaryFace:
    return SourceBoundaryFace(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, z]),
                basis_xyz=np.eye(3),
            ),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
                dtype=float,
            ),
        ),
    )


# ---------------------------------------------------------------------------
# Input checks (P5-01 .. P5-03)
# ---------------------------------------------------------------------------


def test_input_check_accepts_p0_polygon_source_and_sv_i03_full_reversal() -> None:
    src = cube_source_model()
    assert check_source_model(src).status == CheckStatus.PASS
    reversed_src = reverse_model_orientation(src)
    assert check_source_model(reversed_src).status == CheckStatus.PASS


def test_input_check_rejects_defective_solids_and_polygons() -> None:
    valid = cube_source_model()

    # P5-01: Six coplanar squares stacked at z=0 (zero volume, unclosed) -> FAIL
    stacked = SourceModel(
        solid=SourceSolid(
            tuple(_xy_quad_boundary(f"b-{i}", z=0.0) for i in range(6))
        ),
        joints=(),
        length_unit="m",
        metadata={},
    )
    res_stacked = check_source_model(stacked)
    assert res_stacked.status == CheckStatus.FAIL
    assert any(d.code == "INPUT_OPEN_BOUNDARY" for d in res_stacked.diagnostics)

    # P5-01: Open box missing top face -> FAIL(INPUT_OPEN_BOUNDARY)
    open_solid = SourceModel(
        solid=SourceSolid(valid.solid.boundary_faces[:-1]),
        joints=(),
        length_unit="m",
        metadata={},
    )
    res_open = check_source_model(open_solid)
    assert res_open.status == CheckStatus.FAIL
    assert any(d.code == "INPUT_OPEN_BOUNDARY" for d in res_open.diagnostics)

    # P5-01: Single flipped boundary normal -> FAIL(INPUT_OPEN_BOUNDARY)
    b0 = valid.solid.boundary_faces[0]
    flipped_basis = np.column_stack(
        (-b0.region.frame.basis_xyz[:, 0], b0.region.frame.basis_xyz[:, 1], -b0.region.frame.basis_xyz[:, 2])
    )
    flipped_b0 = replace(
        b0,
        region=replace(
            b0.region,
            frame=LocalFrame(b0.region.frame.origin_xyz, flipped_basis),
        ),
    )
    single_flipped = replace(
        valid,
        solid=SourceSolid((flipped_b0, *valid.solid.boundary_faces[1:])),
    )
    assert check_source_model(single_flipped).status == CheckStatus.FAIL

    # P5-01: Repeated 2-point degenerate quad [A, B, A, B] -> FAIL
    pinched_joint = SourceJoint(
        source_id=SourceId("ab-ab"),
        region=PolygonRegion(
            frame=LocalFrame(np.zeros(3), np.eye(3)),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [1.0, 0.0], [0.0, 0.0], [1.0, 0.0]],
                dtype=float,
            ),
        ),
    )
    assert (
        check_source_model(replace(valid, joints=(pinched_joint,))).status
        == CheckStatus.FAIL
    )

    # P5-01: Bowtie joint -> FAIL(INPUT_SELF_INTERSECTION)
    bowtie_joint = SourceJoint(
        source_id=SourceId("bowtie"),
        region=PolygonRegion(
            frame=LocalFrame(np.zeros(3), np.eye(3)),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [2.0, 1.0], [2.0, 0.0], [0.0, 0.5]],
                dtype=float,
            ),
        ),
    )
    res_bowtie = check_source_model(replace(valid, joints=(bowtie_joint,)))
    assert res_bowtie.status == CheckStatus.FAIL
    assert any(d.code == "INPUT_SELF_INTERSECTION" for d in res_bowtie.diagnostics)

    # P5-01: Concave joint -> INDETERMINATE(UNSUPPORTED_GEOMETRY)
    concave_joint = SourceJoint(
        source_id=SourceId("concave"),
        region=PolygonRegion(
            frame=LocalFrame(np.zeros(3), np.eye(3)),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [2.0, 0.0], [0.6, 0.6], [0.0, 2.0]],
                dtype=float,
            ),
        ),
    )
    res_concave = check_source_model(replace(valid, joints=(concave_joint,)))
    assert res_concave.status == CheckStatus.INDETERMINATE
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in res_concave.diagnostics)

    # P5-02: Duplicate SourceId -> FAIL(INPUT_DUPLICATE_SOURCE_ID)
    dup_id_joint = SourceJoint(
        source_id=valid.solid.boundary_faces[0].source_id,
        region=valid.solid.boundary_faces[0].region,
    )
    res_dup = check_source_model(replace(valid, joints=(dup_id_joint,)))
    assert res_dup.status == CheckStatus.FAIL
    assert any(d.code == "INPUT_DUPLICATE_SOURCE_ID" for d in res_dup.diagnostics)


# ---------------------------------------------------------------------------
# All 14 checks valid baseline & individual check failures (P5-04 .. P5-25)
# ---------------------------------------------------------------------------


def test_valid_cube_checks_pass(tmp_path) -> None:
    system, working, interfaces = cube_system_working_interfaces()
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    assert check_geometric_incidence(
        system,
        working,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_self_intersections(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_edge_reversals(
        system.arrangement.network
    ).status == CheckStatus.PASS
    assert check_shell_closure(system).status == CheckStatus.PASS
    assert check_vertex_neighborhoods(system).status == CheckStatus.PASS
    assert check_block_volumes(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS

    # Degenerate zero-height box -> FAIL; tiny sub-threshold box (1e-18 m^3) -> INDETERMINATE; missing shell -> FAIL
    zero_vol_sys = _make_boxes_system(((0.0, 1.0, 0.0, 1.0, 0.5, 0.5),))
    assert (
        check_block_volumes(zero_vol_sys, context, backend=backend).status
        == CheckStatus.FAIL
    )
    tiny_vol_sys = _make_boxes_system(((0.0, 1e-6, 0.0, 1e-6, 0.0, 1e-6),))
    assert (
        check_block_volumes(tiny_vol_sys, context, backend=backend).status
        == CheckStatus.INDETERMINATE
    )
    missing_shell_sys = replace(
        system,
        blocks=(BlockCandidate(BlockId(1), ShellId(999), ()),),
    )
    assert (
        check_block_volumes(missing_shell_sys, context, backend=backend).status
        == CheckStatus.FAIL
    )
    assert check_block_connectedness(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_shell_orientation(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_duplicate_blocks(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_interior_overlaps(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_coverage(
        system,
        working,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_volume_balance(
        system,
        working,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_interface_consistency(
        system,
        interfaces,
        working,
        context,
    ).status == CheckStatus.PASS


def test_p5_04_geometric_incidence_catches_displaced_vertex(tmp_path) -> None:
    system, working, _ = cube_system_working_interfaces()
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    # Displace vertex 0 off its support planes
    bad_verts = list(system.arrangement.network.vertices.vertices)
    bad_verts[0] = replace(bad_verts[0], xyz=np.array([-0.5, -0.5, -0.5]))
    bad_sys = replace(
        system,
        arrangement=replace(
            system.arrangement,
            network=replace(
                system.arrangement.network,
                vertices=VertexTable(tuple(bad_verts), system.model_revision),
            ),
        ),
    )
    res = check_geometric_incidence(bad_sys, working, context, backend=backend)
    assert res.status == CheckStatus.FAIL
    assert any(d.code == "INVALID_EDGE_INCIDENCE" for d in res.diagnostics)


def test_ut_ver_001_open_shell_and_p5_08_pancake_and_edge_reversal() -> None:
    system = make_cube_candidate_system()
    shell = system.shells[0]

    # UT-VER-001: Missing one face -> FAIL
    broken_shell = replace(shell, face_uses=shell.face_uses[:-1])
    broken = replace(system, shells=(broken_shell,))
    assert check_shell_closure(broken).status == CheckStatus.FAIL

    # P5-08: Empty shell & pancake 2-face double-use shell -> FAIL
    assert check_shell_closure(replace(system, shells=())).status == CheckStatus.FAIL
    assert (
        check_shell_closure(
            replace(system, shells=(Shell(ShellId(1), ()),))
        ).status
        == CheckStatus.FAIL
    )
    pancake_shell = Shell(
        ShellId(1),
        (
            FaceUse(FaceUseId(0), FaceId(0), 1),
            FaceUse(FaceUseId(1), FaceId(0), -1),
        ),
    )
    assert check_shell_closure(replace(system, shells=(pancake_shell,))).status == CheckStatus.FAIL

    # P5-07: Self-loop edge / broken reverse relation -> FAIL
    bad_net = replace(
        system.arrangement.network,
        edges=(*system.arrangement.network.edges, system.arrangement.network.edges[0]),
    )
    assert check_edge_reversals(bad_net).status == CheckStatus.FAIL


def test_ut_ver_002_reversed_face_rejected_by_both_closure_and_orientation(tmp_path) -> None:
    system = make_cube_candidate_system()
    shell = system.shells[0]
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    # Reverse top face (face 1: contributes +1/3 to unit cube signed volume -> net volume stays +1/3!)
    reversed_uses = list(shell.face_uses)
    reversed_uses[1] = replace(reversed_uses[1], orientation=-reversed_uses[1].orientation)
    reversed_sys = replace(
        system,
        shells=(replace(shell, face_uses=tuple(reversed_uses)),),
    )

    assert check_shell_closure(reversed_sys).status == CheckStatus.FAIL
    res_orient = check_shell_orientation(reversed_sys, context, backend=backend)
    assert res_orient.status == CheckStatus.FAIL


def test_ut_ver_003_self_intersections_catches_shared_vertex_and_coplanar(tmp_path) -> None:
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    # Case A: Two faces sharing vertex v0=(0,0,0), where face 1 slices directly through face 0!
    verts = (
        Vertex(VertexId(0), np.array([0.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(1), np.array([2.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(2), np.array([0.0, 2.0, 0.0]), (), ()),
        Vertex(VertexId(3), np.array([1.0, 1.0, 1.0]), (), ()),
        Vertex(VertexId(4), np.array([1.0, 1.0, -1.0]), (), ()),
    )
    tri_edges = [
        (0, 1),
        (1, 2),
        (2, 0),
        (0, 3),
        (3, 4),
        (4, 0),
    ]
    dir_edges = []
    for idx, (u, v) in enumerate(tri_edges):
        fwd = EdgeId(2 * idx)
        rev = EdgeId(2 * idx + 1)
        dir_edges.append(DirectedEdge(fwd, VertexId(u), VertexId(v), rev, ()))
        dir_edges.append(DirectedEdge(rev, VertexId(v), VertexId(u), fwd, ()))
    arr = FaceArrangement(
        EdgeNetwork(VertexTable(verts, "si"), tuple(dir_edges), {}, "si"),
        (
            FacePatch(FaceId(0), (), EdgeLoop((EdgeId(0), EdgeId(2), EdgeId(4))), (), SourceReference(())),
            FacePatch(FaceId(1), (), EdgeLoop((EdgeId(6), EdgeId(8), EdgeId(10))), (), SourceReference(())),
        ),
        "si",
    )
    sys_pierce = CandidateBlockSystem(arr, (), (), "si")
    res_pierce = check_self_intersections(sys_pierce, context, backend=backend)
    assert res_pierce.status == CheckStatus.FAIL
    assert any(d.code == "SELF_INTERSECTION" for d in res_pierce.diagnostics)

    # Case B: Coplanar overlapping triangles -> FAIL
    verts_cop = (
        Vertex(VertexId(0), np.array([0.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(1), np.array([2.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(2), np.array([0.0, 2.0, 0.0]), (), ()),
        Vertex(VertexId(3), np.array([0.2, 0.2, 0.0]), (), ()),
        Vertex(VertexId(4), np.array([1.5, 0.2, 0.0]), (), ()),
        Vertex(VertexId(5), np.array([0.2, 1.5, 0.0]), (), ()),
    )
    cop_edges = []
    for idx, (u, v) in enumerate(((0, 1), (1, 2), (2, 0), (3, 4), (4, 5), (5, 3))):
        fwd = EdgeId(2 * idx)
        rev = EdgeId(2 * idx + 1)
        cop_edges.append(DirectedEdge(fwd, VertexId(u), VertexId(v), rev, ()))
        cop_edges.append(DirectedEdge(rev, VertexId(v), VertexId(u), fwd, ()))
    sys_cop = CandidateBlockSystem(
        FaceArrangement(
            EdgeNetwork(VertexTable(verts_cop, "cop"), tuple(cop_edges), {}, "cop"),
            (
                FacePatch(FaceId(0), (), EdgeLoop((EdgeId(0), EdgeId(2), EdgeId(4))), (), SourceReference(())),
                FacePatch(FaceId(1), (), EdgeLoop((EdgeId(6), EdgeId(8), EdgeId(10))), (), SourceReference(())),
            ),
            "cop",
        ),
        (),
        (),
        "cop",
    )
    assert check_self_intersections(sys_cop, context, backend=backend).status == CheckStatus.FAIL


def test_ut_ver_004_duplicate_blocks_and_interior_overlaps(tmp_path) -> None:
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    # 1. Duplicate via identical outer_shell_id
    system = make_cube_candidate_system()
    duplicate_shell = replace(
        system,
        blocks=(
            system.blocks[0],
            BlockCandidate(BlockId(2), system.blocks[0].outer_shell_id, ()),
        ),
    )
    assert check_duplicate_blocks(duplicate_shell, context, backend=backend).status == CheckStatus.FAIL
    assert check_interior_overlaps(duplicate_shell, context, backend=backend).status == CheckStatus.FAIL

    # 2. P5-17: Distinct FaceId / ShellId covering exact same [0,1]^3 geometry
    two_same = _make_boxes_system(((0.0, 1.0, 0.0, 1.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)))
    assert check_duplicate_blocks(two_same, context, backend=backend).status == CheckStatus.FAIL
    assert check_interior_overlaps(two_same, context, backend=backend).status == CheckStatus.FAIL

    # 3. P5-15 counterexample: Half-overlapping shifted slabs [0, 0.6] and [0.4, 1.0]
    slab_overlap = _make_boxes_system(((0.0, 0.6, 0.0, 1.0, 0.0, 1.0), (0.4, 1.0, 0.0, 1.0, 0.0, 1.0)))
    ov_res = check_interior_overlaps(slab_overlap, context, backend=backend)
    assert ov_res.status == CheckStatus.FAIL
    assert any(d.code == "OVERLAPPING_BLOCKS" for d in ov_res.diagnostics)

    # 4. P5-15 counterexample 2: Two convex tetrahedra whose AABB midpoint (0.5,0.5,0.5) is outside tet A
    tet_verts = (
        Vertex(VertexId(0), np.array([0.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(1), np.array([1.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(2), np.array([0.0, 1.0, 0.0]), (), ()),
        Vertex(VertexId(3), np.array([0.0, 0.0, 1.0]), (), ()),
        Vertex(VertexId(4), np.array([1.0, 1.0, 1.0]), (), ()),
    )
    tet_pairs = (
        (0, 1), (1, 2), (2, 0),  # base 0,1,2
        (0, 3), (1, 3), (2, 3),  # tet A apex 3
        (0, 4), (1, 4), (2, 4),  # tet B apex 4
    )
    t_edges = []
    for i, (u, v) in enumerate(tet_pairs):
        f, r = EdgeId(2 * i), EdgeId(2 * i + 1)
        t_edges.append(DirectedEdge(f, VertexId(u), VertexId(v), r, ()))
        t_edges.append(DirectedEdge(r, VertexId(v), VertexId(u), f, ()))
    # Helper to get directed edge ID
    dir_lookup = {(int(e.start_vertex_id), int(e.end_vertex_id)): e.edge_id for e in t_edges}

    def _tri_face(fid: int, a: int, b: int, c: int) -> FacePatch:
        return FacePatch(
            FaceId(fid),
            (),
            EdgeLoop((dir_lookup[(a, b)], dir_lookup[(b, c)], dir_lookup[(c, a)])),
            (),
            SourceReference(()),
        )

    # Tet A outward: (0,2,1), (0,1,3), (1,2,3), (2,0,3)
    # Tet B outward (apex (1,1,1)): (0,2,1)? Wait (1,1,1) is at z=1 side of z=0 base, so outward is (0,2,1), (0,1,4), (1,2,4), (2,0,4)
    tet_faces = (
        _tri_face(0, 0, 2, 1),
        _tri_face(1, 0, 1, 3),
        _tri_face(2, 1, 2, 3),
        _tri_face(3, 2, 0, 3),
        _tri_face(4, 0, 1, 4),
        _tri_face(5, 1, 2, 4),
        _tri_face(6, 2, 0, 4),
    )
    tet_sys = CandidateBlockSystem(
        FaceArrangement(
            EdgeNetwork(VertexTable(tet_verts, "tets"), tuple(t_edges), {}, "tets"),
            tet_faces,
            "tets",
        ),
        (
            Shell(ShellId(0), tuple(FaceUse(FaceUseId(i), FaceId(i), 1) for i in range(4))),
            Shell(
                ShellId(1),
                (
                    FaceUse(FaceUseId(4), FaceId(0), 1),
                    FaceUse(FaceUseId(5), FaceId(4), 1),
                    FaceUse(FaceUseId(6), FaceId(5), 1),
                    FaceUse(FaceUseId(7), FaceId(6), 1),
                ),
            ),
        ),
        (
            BlockCandidate(BlockId(0), ShellId(0), ()),
            BlockCandidate(BlockId(1), ShellId(1), ()),
        ),
        "tets",
    )
    tet_res = check_interior_overlaps(tet_sys, context, backend=backend)
    assert tet_res.status == CheckStatus.FAIL
    assert any(d.code == "OVERLAPPING_BLOCKS" for d in tet_res.diagnostics)


def test_ut_ver_005_and_006_half_block_and_matched_volume_gap_overlap(tmp_path) -> None:
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)
    cube_sys = make_cube_candidate_system()
    working = cube_working(cube_sys)

    # UT-VER-005: Only left half [0, 0.5] x [0,1]^2 output -> coverage & volume_balance FAIL
    half_sys = _make_boxes_system(((0.0, 0.5, 0.0, 1.0, 0.0, 1.0),))
    cov_half = check_coverage(half_sys, working, context, backend=backend)
    vol_half = check_volume_balance(half_sys, working, context, backend=backend)
    assert cov_half.status == CheckStatus.FAIL
    assert any(d.code == "UNCOVERED_REGION" for d in cov_half.diagnostics)
    assert vol_half.status == CheckStatus.FAIL
    assert any(d.code == "UNCOVERED_REGION" for d in vol_half.diagnostics)

    # UT-VER-006 (MANDATORY, P5-14): [0, 0.6] + [0.4, 0.8] has sum 0.6 + 0.4 = 1.0 (fools volume_balance!)
    # while missing [0.8, 1.0] and overlapping [0.4, 0.6]; coverage and interior_overlaps MUST FAIL.
    ut006_sys = _make_boxes_system(
        ((0.0, 0.6, 0.0, 1.0, 0.0, 1.0), (0.4, 0.8, 0.0, 1.0, 0.0, 1.0))
    )
    cov_006 = check_coverage(ut006_sys, working, context, backend=backend)
    ov_006 = check_interior_overlaps(ut006_sys, context, backend=backend)
    vol_006 = check_volume_balance(ut006_sys, working, context, backend=backend)
    assert vol_006.status == CheckStatus.PASS
    assert cov_006.status == CheckStatus.FAIL
    assert ov_006.status == CheckStatus.FAIL


def test_p5_09_and_p5_11_pinch_vertex_fails_neighborhoods_and_connectedness(tmp_path) -> None:
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    # Two closed cubes sharing ONLY vertex (0,0,0): [0,1]^3 and [-1,0]^3 packed into ONE Shell!
    boxes = _make_boxes_system(((-1.0, 0.0, -1.0, 0.0, -1.0, 0.0), (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)), revision="pinch")
    # Merge vertices touching (0,0,0): vertex 6 of box 0 is (0,0,0), vertex 0 of box 1 is (0,0,0)
    old_edges = list(boxes.arrangement.network.edges)
    remapped_edges = tuple(
        replace(
            e,
            start_vertex_id=VertexId(6) if int(e.start_vertex_id) == 8 else e.start_vertex_id,
            end_vertex_id=VertexId(6) if int(e.end_vertex_id) == 8 else e.end_vertex_id,
        )
        for e in old_edges
    )
    pinched_arr = replace(
        boxes.arrangement,
        network=replace(
            boxes.arrangement.network,
            edges=remapped_edges,
        ),
    )
    combined_uses = boxes.shells[0].face_uses + boxes.shells[1].face_uses
    pinch_shell = Shell(ShellId(0), combined_uses)
    pinch_sys = CandidateBlockSystem(
        pinched_arr,
        (pinch_shell,),
        (BlockCandidate(BlockId(0), ShellId(0), ()),),
        "pinch",
    )

    assert check_shell_closure(pinch_sys).status == CheckStatus.PASS
    res_nbr = check_vertex_neighborhoods(pinch_sys)
    assert res_nbr.status == CheckStatus.FAIL
    assert any(d.code == "NONMANIFOLD_BOUNDARY" for d in res_nbr.diagnostics)

    res_conn = check_block_connectedness(pinch_sys, context, backend=backend)
    assert res_conn.status == CheckStatus.FAIL


def test_p5_13_through_joint_undivided_block_and_p5_14_protrusion_and_p5_16_18(tmp_path) -> None:
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)
    cube_sys = make_cube_candidate_system()
    base_working = cube_working(cube_sys)

    # P5-13: Through-going joint x=0.5 in working, but detector outputs undivided [0,1]^3 cube
    through_joint = CuttingSurface(
        surface_id=SurfaceId(6),
        region=PolygonRegion(
            LocalFrame(
                np.array([0.5, 0.0, 0.0]),
                np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
            ),
            np.array([[-1.0, -1.0], [2.0, -1.0], [2.0, 2.0], [-1.0, 2.0]], dtype=float),
        ),
        source=SourceReference((SourceId("j-x"),)),
        boundary_roles=frozenset(),
    )
    split_working = replace(base_working, surfaces=(*base_working.surfaces, through_joint))
    res_undivided = check_coverage(cube_sys, split_working, context, backend=backend)
    assert res_undivided.status == CheckStatus.FAIL

    # P5-14: Candidate protrudes outside [0,1]^3 -> FAIL(OVERLAPPING_BLOCKS)
    protruding_sys = _make_boxes_system(((-0.5, 1.5, -0.5, 1.5, -0.5, 1.5),))
    res_prot = check_coverage(protruding_sys, base_working, context, backend=backend)
    assert res_prot.status == CheckStatus.FAIL
    assert any(d.code == "OVERLAPPING_BLOCKS" for d in res_prot.diagnostics)

    # P5-18: Excess volume uses OVERLAPPING_BLOCKS
    res_excess = check_volume_balance(protruding_sys, base_working, context, backend=backend)
    assert res_excess.status == CheckStatus.FAIL
    assert any(d.code == "OVERLAPPING_BLOCKS" for d in res_excess.diagnostics)

    # P5-16a: Shifted frame origin on cube boundary passes check_volume_balance & check_coverage
    b0 = base_working.surfaces[0]
    shifted_b0 = replace(
        b0,
        region=PolygonRegion(
            LocalFrame(
                origin_xyz=np.array([0.0, -5.0, -5.0]),
                basis_xyz=b0.region.frame.basis_xyz,
            ),
            outer_loop_uv=np.array(
                [[5.0, 5.0], [6.0, 5.0], [6.0, 6.0], [5.0, 6.0]],
                dtype=float,
            ),
        ),
    )
    shifted_working = replace(
        base_working,
        surfaces=(shifted_b0, *base_working.surfaces[1:]),
    )
    assert check_volume_balance(cube_sys, shifted_working, context, backend=backend).status == CheckStatus.PASS
    assert check_coverage(cube_sys, shifted_working, context, backend=backend).status == CheckStatus.PASS

    # P5-16b: 10 parallel joints must NOT hit RESOURCE_LIMIT
    parallel_joints = tuple(
        CuttingSurface(
            surface_id=SurfaceId(6 + k),
            region=PolygonRegion(
                LocalFrame(
                    np.array([(k + 1) / 11.0, 0.0, 0.0]),
                    np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
                ),
                np.array([[-1.0, -1.0], [2.0, -1.0], [2.0, 2.0], [-1.0, 2.0]], dtype=float),
            ),
            source=SourceReference((SourceId(f"par-{k}"),)),
            boundary_roles=frozenset(),
        )
        for k in range(10)
    )
    par_working = replace(base_working, surfaces=(*base_working.surfaces, *parallel_joints))
    par_vol = check_volume_balance(cube_sys, par_working, context, backend=backend)
    assert par_vol.status == CheckStatus.PASS


def test_p5_19_interface_consistency_rejects_empty_and_mismatched(tmp_path) -> None:
    system, working, interfaces = cube_system_working_interfaces()
    context = make_context(tmp_path)

    # Empty interfaces on 6-face cube -> FAIL(INTERFACE_INCONSISTENCY)
    res_empty = check_interface_consistency(system, (), working, context)
    assert res_empty.status == CheckStatus.FAIL
    assert any(d.code == "INTERFACE_INCONSISTENCY" for d in res_empty.diagnostics)

    # Wrong role (JOINT_INTERFACE on 1-sided face) -> FAIL
    bad_role = (
        replace(interfaces[0], boundary_roles=frozenset((BoundaryRole.JOINT_INTERFACE,))),
        *interfaces[1:],
    )
    assert check_interface_consistency(system, bad_role, working, context).status == CheckStatus.FAIL

    # Valid 6 exterior interfaces -> PASS
    assert check_interface_consistency(system, interfaces, working, context).status == CheckStatus.PASS


def test_full_14_check_p0_approval_and_full_report_schema(tmp_path) -> None:
    from rockblocks.observability.artifacts import FileArtifactStore

    system, working, interfaces = cube_system_working_interfaces()
    full_ids = P0_REQUIRED_CHECK_IDS
    profile = VerificationProfile(
        profile_id="p0-full-14",
        required_check_ids=full_ids,
        maximum_reference_cells=1000,
    )
    config = replace(p0_config(), verification_profile=profile)
    run_root = tmp_path / "full_14_run"
    context = RunContext(
        run_id="verification-full-14",
        config=config,
        artifact_store=FileArtifactStore(run_root),
        event_sink=NullEventSink(),
        cancellation=CancellationToken(),
    )
    backend = PythonGeometryBackend(config.tolerances)
    service = VerificationService(backend)

    report = service.verify(
        system,
        interfaces=interfaces,
        working=working,
        profile=profile,
        context=context,
        source_model=cube_source_model(),
    )
    assert len(report.checks) == 14
    assert all(check.status == CheckStatus.PASS for check in report.checks)

    approval = service.approve(
        system,
        interfaces=interfaces,
        report=report,
        context=context,
    )
    assert approval.status == OperationStatus.SUCCESS
    assert approval.value is not None
    report_path = run_root / approval.value.verification_report_ref
    assert report_path.is_file()

    # P5-20 / P6-01: JSON report preserves artifact_schema_version, run_id, diagnostics, and evidence_refs
    payload = json.loads(report_path.read_text(encoding="utf-8"))
    assert payload["artifact_schema_version"] == "p0.v1"
    assert payload["run_id"] == context.run_id
    assert payload["profile_id"] == "p0-full-14"
    assert len(payload["checks"]) == 14
    assert all(
        "diagnostics" in entry and "evidence_refs" in entry
        for entry in payload["checks"]
    )


def test_ut_ver_007_008_009_and_p5_21_approval_hardening(tmp_path) -> None:
    system, working, interfaces = cube_system_working_interfaces()
    profile = VerificationProfile(
        profile_id="p0-required",
        required_check_ids=("topology.shell_closure", "system.interface_consistency"),
        maximum_reference_cells=100,
    )
    config = replace(p0_config(), verification_profile=profile)
    context = make_context(tmp_path, config=config)
    service = VerificationService(PythonGeometryBackend(config.tolerances))

    # UT-VER-007: NOT_RUN -> FAILED(INCOMPLETE_VERIFICATION)
    not_run = VerificationReport(
        profile_id=profile.profile_id,
        model_revision=system.model_revision,
        checks=(
            CheckResult("topology.shell_closure", CheckStatus.NOT_RUN, "not executed"),
            CheckResult("system.interface_consistency", CheckStatus.PASS, "ok"),
        ),
    )
    app_nr = service.approve(system, interfaces, not_run, context)
    assert app_nr.status == OperationStatus.FAILED
    assert any(d.code == "INCOMPLETE_VERIFICATION" for d in app_nr.diagnostics)

    # UT-VER-008: INDETERMINATE -> FAILED
    indet = VerificationReport(
        profile_id=profile.profile_id,
        model_revision=system.model_revision,
        checks=(
            CheckResult("topology.shell_closure", CheckStatus.INDETERMINATE, "indet"),
            CheckResult("system.interface_consistency", CheckStatus.PASS, "ok"),
        ),
    )
    assert service.approve(system, interfaces, indet, context).status == OperationStatus.FAILED

    # UT-VER-009: REVISION_MISMATCH (both in approve() and verify() without unlisted ID)
    mismatch = VerificationReport(
        profile_id=profile.profile_id,
        model_revision="other-revision",
        checks=(
            CheckResult("topology.shell_closure", CheckStatus.PASS, "ok"),
            CheckResult("system.interface_consistency", CheckStatus.PASS, "ok"),
        ),
    )
    app_mm = service.approve(system, interfaces, mismatch, context)
    assert app_mm.status == OperationStatus.FAILED
    assert any(d.code == "REVISION_MISMATCH" for d in app_mm.diagnostics)

    verify_mm = service.verify(
        system,
        interfaces,
        replace(working, model_revision="other"),
        profile,
        context,
    )
    assert all(c.check_id in profile.required_check_ids for c in verify_mm.checks)
    assert any(c.status == CheckStatus.FAIL for c in verify_mm.checks)

    # P5-21a: Duplicate check_id (FAIL followed by PASS) must be REJECTED by approve()!
    dup_checks_report = VerificationReport(
        profile_id=profile.profile_id,
        model_revision=system.model_revision,
        checks=(
            CheckResult("topology.shell_closure", CheckStatus.FAIL, "fail"),
            CheckResult("topology.shell_closure", CheckStatus.PASS, "pass"),
            CheckResult("system.interface_consistency", CheckStatus.PASS, "ok"),
        ),
    )
    assert service.approve(system, interfaces, dup_checks_report, context).status == OperationStatus.FAILED

    # P5-21b: Tampered empty interfaces=() paired with PASS report must be REJECTED by approve()!
    pass_report = VerificationReport(
        profile_id=profile.profile_id,
        model_revision=system.model_revision,
        checks=(
            CheckResult("topology.shell_closure", CheckStatus.PASS, "ok"),
            CheckResult("system.interface_consistency", CheckStatus.PASS, "ok"),
        ),
    )
    assert service.approve(system, (), pass_report, context).status == OperationStatus.FAILED

    # P5-21c: Unknown check ID -> FAIL(INVALID_CONFIGURATION), and prerequisite NOT_RUN gating
    gated_profile = VerificationProfile(
        profile_id="p0-gated",
        required_check_ids=(
            "topology.shell_closure",
            "topology.vertex_neighborhoods",
            "nonexistent.check",
        ),
        maximum_reference_cells=100,
    )
    broken_sys = replace(system, shells=(replace(system.shells[0], face_uses=system.shells[0].face_uses[:-1]),))
    gated_report = service.verify(broken_sys, (), working, gated_profile, context)
    by_id = {c.check_id: c for c in gated_report.checks}
    assert by_id["topology.shell_closure"].status == CheckStatus.FAIL
    assert by_id["topology.vertex_neighborhoods"].status == CheckStatus.NOT_RUN
    assert by_id["nonexistent.check"].status == CheckStatus.FAIL
    assert any(d.code == "INVALID_CONFIGURATION" for d in by_id["nonexistent.check"].diagnostics)
