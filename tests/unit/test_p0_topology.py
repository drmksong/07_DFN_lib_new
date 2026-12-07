import numpy as np
import pytest

from rockblocks.application.config import ToleranceConfig
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    Shell,
)
from rockblocks.domain.enums import BoundaryRole, OperationStatus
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
from rockblocks.domain.intersections import (
    IntersectionEvent,
    IntersectionTrace,
    PointContact,
    SurfaceIntersectionSet,
    TraceNetwork,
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
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.intersections.trace_network import TraceNetworkBuilder
from rockblocks.normalization.service import NormalizationService
from rockblocks.topology.edges import EdgeNetworkBuilder
from rockblocks.topology.interfaces import InterfaceBuilder
from rockblocks.topology.vertices import VertexRegistry

pytestmark = [pytest.mark.unit, pytest.mark.p0]


def tolerances() -> ToleranceConfig:
    return ToleranceConfig(
        position_residual_m=1e-10,
        angle_rad=1e-10,
        degenerate_area_m2=1e-14,
        degenerate_volume_m3=1e-14,
        snap_limit_m=1e-6,
        volume_comparison_abs_m3=1e-10,
        volume_comparison_rel=1e-9,
    )


def _plane_surface(
    surface_id: int,
    origin: tuple[float, float, float],
    basis: tuple[tuple[float, float, float], ...],
    *,
    u_bounds: tuple[float, float] = (-2.0, 2.0),
    v_bounds: tuple[float, float] = (-2.0, 2.0),
    roles: frozenset[BoundaryRole] = frozenset(),
    source_id: str | None = None,
) -> CuttingSurface:
    u0, u1 = u_bounds
    v0, v1 = v_bounds
    return CuttingSurface(
        surface_id=SurfaceId(surface_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array(origin, dtype=float),
                basis_xyz=np.array(basis, dtype=float),
            ),
            outer_loop_uv=np.array(
                [[u0, v0], [u1, v0], [u1, v1], [u0, v1]],
                dtype=float,
            ),
            hole_loops_uv=(),
        ),
        source=SourceReference(
            source_ids=(SourceId(source_id or f"surface-{surface_id}"),)
        ),
        boundary_roles=roles,
    )


def _ortho_triple_working(revision: str = "test") -> WorkingModel:
    # Surface 1: x = 0.25 (normal along +x: u=y, v=z, n=x)
    # Surface 2: y = 0.50 (normal along +y: u=z, v=x, n=y)
    # Surface 3: z = 0.75 (normal along +z: u=x, v=y, n=z)
    return WorkingModel(
        model_revision=revision,
        surfaces=(
            _plane_surface(
                1,
                (0.25, 0.0, 0.0),
                ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            ),
            _plane_surface(
                2,
                (0.0, 0.5, 0.0),
                ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
            ),
            _plane_surface(
                3,
                (0.0, 0.0, 0.75),
                ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            ),
        ),
        source_model_ref="source",
        change_records=(),
    )


def _empty_working(revision: str = "test") -> WorkingModel:
    return WorkingModel(
        model_revision=revision,
        surfaces=(),
        source_model_ref="source",
        change_records=(),
    )


# ---------------------------------------------------------------------------
# VertexRegistry tests (UT-VTX-001 .. 004, P3-05 .. P3-08)
# ---------------------------------------------------------------------------


def test_ut_vtx_001_three_plane_solution_and_conflict_bands() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(backend=backend, normalization=NormalizationService(backend))
    working = _ortho_triple_working()

    # Jitter within position_residual_m resolves cleanly to exact analytical (0.25, 0.5, 0.75)
    ok_network = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25 + 4e-11, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([0.25 - 3e-11, 0.5 + 2e-11, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    ok_res = registry.build(ok_network, working)
    assert ok_res.status == OperationStatus.SUCCESS
    assert ok_res.value is not None
    assert len(ok_res.value.vertices) == 1
    assert set(ok_res.value.vertices[0].incident_trace_ids) == {TraceId(1), TraceId(2)}
    np.testing.assert_allclose(
        ok_res.value.vertices[0].xyz,
        np.array([0.25, 0.5, 0.75]),
        atol=1e-13,
    )

    # Gray Zone residual in (eps, 10*eps] -> UNCERTAIN
    gray_network = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25 + 5e-10, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
        ),
        model_revision="test",
    )
    gray_res = registry.build(gray_network, working)
    assert gray_res.status == OperationStatus.UNCERTAIN
    assert any(d.code == "UNCERTAIN_GEOMETRIC_PREDICATE" for d in gray_res.diagnostics)

    # Exceeds 10*eps -> FAILED (VERTEX_MERGE_CONFLICT)
    conflict_network = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([0.25 + 1e-6, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    conflict_res = registry.build(conflict_network, working)
    assert conflict_res.status == OperationStatus.FAILED
    assert any(d.code == "VERTEX_MERGE_CONFLICT" for d in conflict_res.diagnostics)


def test_ut_vtx_002_distinct_sources_common_surface_and_endpoint_attachment() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(backend=backend, normalization=NormalizationService(backend))
    empty = _empty_working()

    # Completely disjoint single-surface events within eps -> UNSUPPORTED
    disjoint = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.0, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1),),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([5e-11, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(2),),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    res_disjoint = registry.build(disjoint, empty)
    assert res_disjoint.status == OperationStatus.UNSUPPORTED
    assert any(
        d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for d in res_disjoint.diagnostics
    )

    # P3-07: Distinct 2-surface endpoints sharing 1 common surface (1,2) vs (1,3) within eps -> UNSUPPORTED!
    shared_one = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.0, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([5e-11, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(3)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    res_shared_one = registry.build(shared_one, empty)
    assert res_shared_one.status == OperationStatus.UNSUPPORTED
    assert any(
        d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for d in res_shared_one.diagnostics
    )

    # Gray Zone between distinct sources -> UNCERTAIN
    gray_distinct = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.0, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([5e-10, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(3)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    res_gray = registry.build(gray_distinct, empty)
    assert res_gray.status == OperationStatus.UNCERTAIN

    # > 10*eps apart -> preserved as distinct vertices
    separated = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.0, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([2e-9, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(3)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    res_sep = registry.build(separated, empty)
    assert res_sep.status == OperationStatus.SUCCESS
    assert res_sep.value is not None
    assert len(res_sep.value.vertices) == 2

    # 2-surface endpoint DOES attach to its containing 3-surface triple (1,2,3)
    working = _ortho_triple_working()
    attach_net = TraceNetwork(
        traces=(
            IntersectionTrace(
                trace_id=TraceId(1),
                surface_ids=(SurfaceId(1), SurfaceId(2)),
                start_xyz=np.array([0.25, 0.5, 0.0]),
                end_xyz=np.array([0.25, 0.5, 0.75]),
            ),
        ),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
        ),
        model_revision="test",
    )
    attach_res = registry.build(attach_net, working)
    assert attach_res.status == OperationStatus.SUCCESS
    assert attach_res.value is not None
    assert len(attach_res.value.vertices) == 2


def test_ut_vtx_003_non_independent_three_planes() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(backend=backend, normalization=NormalizationService(backend))

    # Three planes sharing the z-axis: x = 0, y = 0, and (x + y)/sqrt(2) = 0
    s = 1.0 / np.sqrt(2.0)
    working_line = WorkingModel(
        model_revision="test",
        surfaces=(
            _plane_surface(
                1,
                (0.0, 0.0, 0.0),
                ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            ),
            _plane_surface(
                2,
                (0.0, 0.0, 0.0),
                ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0), (1.0, 0.0, 0.0)),
            ),
            _plane_surface(
                3,
                (0.0, 0.0, 0.0),
                ((0.0, s, s), (0.0, -s, s), (1.0, 0.0, 0.0)),
            ),
        ),
        source_model_ref="source",
        change_records=(),
    )
    net_line = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.0, 0.0, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([0.0, 0.0, 1e-11]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    res_line = registry.build(net_line, working_line)
    assert res_line.status == OperationStatus.UNSUPPORTED
    assert any(
        d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for d in res_line.diagnostics
    )

    # Parallel distinct planes -> FAILED
    working_parallel = WorkingModel(
        model_revision="test",
        surfaces=(
            _plane_surface(
                1,
                (0.0, 0.0, 0.0),
                ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            ),
            _plane_surface(
                2,
                (0.0, 0.0, 1.0),
                ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
            ),
            _plane_surface(
                3,
                (0.0, 0.0, 0.0),
                ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
            ),
        ),
        source_model_ref="source",
        change_records=(),
    )
    res_parallel = registry.build(net_line, working_parallel)
    assert res_parallel.status == OperationStatus.FAILED


def test_ut_vtx_004_four_surface_events_and_fourth_surface_crossing() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(backend=backend, normalization=NormalizationService(backend))
    empty = _empty_working()

    # Single 4-surface event
    single_four = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=tuple(SurfaceId(i) for i in range(1, 5)),
                incident_trace_ids=(TraceId(1), TraceId(2)),
            ),
        ),
        model_revision="test",
    )
    res_single = registry.build(single_four, empty)
    assert res_single.status == OperationStatus.UNSUPPORTED
    assert any(
        d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for d in res_single.diagnostics
    )

    # Merging 3-surface triples that form 4 surfaces
    merge_four = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(4)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )
    res_merge = registry.build(merge_four, empty)
    assert res_merge.status == OperationStatus.UNSUPPORTED
    assert any(
        d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for d in res_merge.diagnostics
    )

    # P3-06: 4th surface in working.surfaces passing through (0.25, 0.5, 0.75) -> UNSUPPORTED
    ortho = _ortho_triple_working()
    s4_through = _plane_surface(
        4,
        (0.25, 0.5, 0.75),
        ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        u_bounds=(-1.0, 1.0),
        v_bounds=(-1.0, 1.0),
    )
    triple_only_net = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
        ),
        model_revision="test",
    )
    res_4th_hit = registry.build(
        triple_only_net,
        WorkingModel(
            model_revision="test",
            surfaces=(*ortho.surfaces, s4_through),
            source_model_ref="source",
            change_records=(),
        ),
    )
    assert res_4th_hit.status == OperationStatus.UNSUPPORTED
    assert any(
        d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for d in res_4th_hit.diagnostics
    )

    # P3-06: 4th surface grazing within (eps, 10*eps] -> UNCERTAIN
    s4_gray = _plane_surface(
        4,
        (0.25 + 5e-10, 0.5, 0.75),
        ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        u_bounds=(-1.0, 1.0),
        v_bounds=(-1.0, 1.0),
    )
    res_4th_gray = registry.build(
        triple_only_net,
        WorkingModel(
            model_revision="test",
            surfaces=(*ortho.surfaces, s4_gray),
            source_model_ref="source",
            change_records=(),
        ),
    )
    assert res_4th_gray.status == OperationStatus.UNCERTAIN

    # 4th coplanar plane outside its finite polygon (rock bridge) -> SUCCESS
    s4_distant_patch = _plane_surface(
        4,
        (0.25, 0.5, 0.75),
        ((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
        u_bounds=(1.0, 2.0),
        v_bounds=(1.0, 2.0),
    )
    res_bridge = registry.build(
        triple_only_net,
        WorkingModel(
            model_revision="test",
            surfaces=(*ortho.surfaces, s4_distant_patch),
            source_model_ref="source",
            change_records=(),
        ),
    )
    assert res_bridge.status == OperationStatus.SUCCESS


def test_p3_08_rotation_invariant_chain_rejection_and_revision_mismatch() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(backend=backend, normalization=NormalizationService(backend))
    eps = tolerances().position_residual_m

    pts = np.array(
        [
            [0.1 * eps, -0.8 * eps, 0.0],
            [0.0, 0.0, 0.0],
            [0.1 * eps, 0.8 * eps, 0.0],
        ],
        dtype=float,
    )
    rot_z_90 = np.array(
        [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]],
        dtype=float,
    )

    for coords in (pts, pts @ rot_z_90.T):
        net = TraceNetwork(
            traces=(),
            events=tuple(
                IntersectionEvent(
                    xyz=row,
                    incident_surface_ids=(SurfaceId(1), SurfaceId(2)),
                    incident_trace_ids=(TraceId(idx + 1),),
                )
                for idx, row in enumerate(coords)
            ),
            model_revision="test",
        )
        res = registry.build(net, _empty_working())
        assert res.status == OperationStatus.UNCERTAIN

    mismatch = TraceNetwork(traces=(), events=(), model_revision="other")
    res_mm = registry.build(mismatch, _empty_working("test"))
    assert res_mm.status == OperationStatus.FAILED
    assert any(d.code == "REVISION_MISMATCH" for d in res_mm.diagnostics)


# ---------------------------------------------------------------------------
# EdgeNetworkBuilder tests (UT-EDG-001 .. 004, P3-09 .. P3-10, P3-16)
# ---------------------------------------------------------------------------


def test_ut_edg_001_vertical_trace_direction_ordering() -> None:
    builder = EdgeNetworkBuilder()
    # Vertical trace where dx = dy = 0, split by two interior events supplied out of order
    network = TraceNetwork(
        traces=(
            IntersectionTrace(
                trace_id=TraceId(1),
                surface_ids=(SurfaceId(1), SurfaceId(2)),
                start_xyz=np.array([0.5, 0.5, 0.0]),
                end_xyz=np.array([0.5, 0.5, 1.0]),
            ),
        ),
        events=(
            IntersectionEvent(
                xyz=np.array([0.5, 0.5, 0.8]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(4)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([0.5, 0.5, 0.2]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
        ),
        model_revision="test",
    )
    vertices = VertexTable(
        vertices=(
            Vertex(VertexId(0), np.array([0.5, 0.5, 0.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
            Vertex(VertexId(1), np.array([0.5, 0.5, 0.2]), (SurfaceId(1), SurfaceId(2), SurfaceId(3)), (TraceId(1),)),
            Vertex(VertexId(2), np.array([0.5, 0.5, 0.8]), (SurfaceId(1), SurfaceId(2), SurfaceId(4)), (TraceId(1),)),
            Vertex(VertexId(3), np.array([0.5, 0.5, 1.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
        ),
        model_revision="test",
    )

    res = builder.build(network, vertices)
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    assert len(res.value.edges) == 6
    assert len(res.value.trace_edge_ids[TraceId(1)]) == 6
    forward_pairs = [
        (int(edge.start_vertex_id), int(edge.end_vertex_id))
        for edge in res.value.edges[0::2]
    ]
    assert forward_pairs == [(0, 1), (1, 2), (2, 3)]


def test_ut_edg_002_reverse_pairs_and_duplicate_trace_pair() -> None:
    builder = EdgeNetworkBuilder()
    vertices = VertexTable(
        vertices=(
            Vertex(VertexId(0), np.array([0.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
            Vertex(VertexId(1), np.array([1.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
        ),
        model_revision="test",
    )

    single_net = TraceNetwork(
        traces=(
            IntersectionTrace(
                trace_id=TraceId(1),
                surface_ids=(SurfaceId(1), SurfaceId(2)),
                start_xyz=np.array([0.0, 0.0, 0.0]),
                end_xyz=np.array([1.0, 0.0, 0.0]),
            ),
        ),
        events=(),
        model_revision="test",
    )
    ok_res = builder.build(single_net, vertices)
    assert ok_res.status == OperationStatus.SUCCESS
    assert ok_res.value is not None
    assert len(ok_res.value.edges) == 2
    forward, reverse = ok_res.value.edges
    assert reverse.start_vertex_id == forward.end_vertex_id
    assert reverse.end_vertex_id == forward.start_vertex_id
    assert reverse.reverse_edge_id == forward.edge_id
    assert forward.reverse_edge_id == reverse.edge_id
    assert ok_res.value.trace_edge_ids[TraceId(1)] == (forward.edge_id, reverse.edge_id)

    dup_net = TraceNetwork(
        traces=(
            IntersectionTrace(
                trace_id=TraceId(1),
                surface_ids=(SurfaceId(1), SurfaceId(2)),
                start_xyz=np.array([0.0, 0.0, 0.0]),
                end_xyz=np.array([1.0, 0.0, 0.0]),
            ),
            IntersectionTrace(
                trace_id=TraceId(2),
                surface_ids=(SurfaceId(1), SurfaceId(2)),
                start_xyz=np.array([0.0, 0.0, 0.0]),
                end_xyz=np.array([1.0, 0.0, 0.0]),
            ),
        ),
        events=(),
        model_revision="test",
    )
    dup_res = builder.build(dup_net, vertices)
    assert dup_res.status == OperationStatus.UNSUPPORTED
    assert any(
        d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for d in dup_res.diagnostics
    )


def test_ut_edg_003_point_contact_and_unlisted_vertex_splitting_and_off_trace_events() -> None:
    builder = EdgeNetworkBuilder()

    # PointContact vertex in VertexTable (incident_trace_ids=()) splits trace automatically
    pc_trace = IntersectionTrace(
        trace_id=TraceId(1),
        start_xyz=np.array([0.0, 0.0, 0.0]),
        end_xyz=np.array([1.0, 0.0, 0.0]),
        surface_ids=(SurfaceId(1), SurfaceId(2)),
    )
    working_support_1 = _plane_surface(
        1,
        (0.0, 0.0, 0.0),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    )
    working_support_2 = _plane_surface(
        2,
        (0.0, 0.0, 0.0),
        ((1.0, 0.0, 0.0), (0.0, 0.0, -1.0), (0.0, 1.0, 0.0)),
    )
    backend = PythonGeometryBackend(tolerances())
    tnb = TraceNetworkBuilder(backend)
    tn_res = tnb.build(
        WorkingModel("test", (working_support_1, working_support_2), "source", ()),
        SurfaceIntersectionSet(
            traces=(pc_trace,),
            point_contacts=(
                PointContact(
                    xyz=np.array([0.4, 0.0, 0.0]),
                    surface_ids=(SurfaceId(1), SurfaceId(3)),
                ),
            ),
            coplanar_overlaps=(),
            model_revision="test",
        ),
    )
    assert tn_res.status == OperationStatus.SUCCESS
    assert tn_res.value is not None

    vertices = VertexTable(
        vertices=(
            Vertex(VertexId(0), np.array([0.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
            Vertex(VertexId(1), np.array([0.4, 0.0, 0.0]), (SurfaceId(1), SurfaceId(3)), ()),
            Vertex(VertexId(2), np.array([1.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
        ),
        model_revision="test",
    )
    edge_res = builder.build(tn_res.value, vertices)
    assert edge_res.status == OperationStatus.SUCCESS
    assert edge_res.value is not None
    assert [(int(e.start_vertex_id), int(e.end_vertex_id)) for e in edge_res.value.edges[0::2]] == [
        (0, 1),
        (1, 2),
    ]

    # Off-trace explicit event -> FAILED (no silent skip)
    off_net = TraceNetwork(
        traces=(pc_trace,),
        events=(
            IntersectionEvent(
                xyz=np.array([0.4, 1e-3, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
        ),
        model_revision="test",
    )
    off_res = builder.build(off_net, vertices)
    assert off_res.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_EDGE_INCIDENCE" for d in off_res.diagnostics)

    # Transverse Gray-Zone event -> UNCERTAIN
    gray_net = TraceNetwork(
        traces=(pc_trace,),
        events=(
            IntersectionEvent(
                xyz=np.array([0.4, 5e-10, 0.0]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
        ),
        model_revision="test",
    )
    gray_res = builder.build(gray_net, vertices)
    assert gray_res.status == OperationStatus.UNCERTAIN


def test_ut_edg_004_zero_length_gray_and_duplicate_trace_id_checks() -> None:
    builder = EdgeNetworkBuilder()
    vertices = VertexTable(
        vertices=(
            Vertex(VertexId(0), np.array([0.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
            Vertex(VertexId(1), np.array([1.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2)), (TraceId(1),)),
        ),
        model_revision="test",
    )

    # Zero-length trace -> FAILED
    zero_net = TraceNetwork(
        traces=(
            IntersectionTrace(
                TraceId(1),
                np.zeros(3),
                np.array([5e-11, 0.0, 0.0]),
                (SurfaceId(1), SurfaceId(2)),
            ),
        ),
        events=(),
        model_revision="test",
    )
    res_zero = builder.build(zero_net, vertices)
    assert res_zero.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_EDGE_INCIDENCE" for d in res_zero.diagnostics)

    # Gray-Zone short trace -> UNCERTAIN
    gray_net = TraceNetwork(
        traces=(
            IntersectionTrace(
                TraceId(1),
                np.zeros(3),
                np.array([5e-10, 0.0, 0.0]),
                (SurfaceId(1), SurfaceId(2)),
            ),
        ),
        events=(),
        model_revision="test",
    )
    res_gray = builder.build(gray_net, vertices)
    assert res_gray.status == OperationStatus.UNCERTAIN

    # Duplicate trace_id -> FAILED
    dup_id_net = TraceNetwork(
        traces=(
            IntersectionTrace(TraceId(1), np.zeros(3), np.array([1.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2))),
            IntersectionTrace(TraceId(1), np.zeros(3), np.array([1.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(3))),
        ),
        events=(),
        model_revision="test",
    )
    res_dup_id = builder.build(dup_id_net, vertices)
    assert res_dup_id.status == OperationStatus.FAILED

    # Missing endpoint vertex -> FAILED
    missing_net = TraceNetwork(
        traces=(
            IntersectionTrace(TraceId(1), np.zeros(3), np.array([2.0, 0.0, 0.0]), (SurfaceId(1), SurfaceId(2))),
        ),
        events=(),
        model_revision="test",
    )
    assert builder.build(missing_net, vertices).status == OperationStatus.FAILED

    # Revision mismatch -> FAILED
    assert (
        builder.build(
            dup_id_net,
            VertexTable(vertices=(), model_revision="other"),
        ).status
        == OperationStatus.FAILED
    )


# ---------------------------------------------------------------------------
# InterfaceBuilder tests (UT-IFC-001 .. 003, P3-11 .. P3-13, P3-16)
# ---------------------------------------------------------------------------


def _quad_face_network(
    squares: tuple[tuple[int, np.ndarray], ...],
    surface_id: int,
) -> tuple[EdgeNetwork, dict[int, FacePatch]]:
    # Each entry: (face_id, 4x3 vertices in 3D)
    verts: list[Vertex] = []
    edges: list[DirectedEdge] = []
    faces: dict[int, FacePatch] = {}
    vid_counter = 0
    eid_counter = 0
    for fid, pts in squares:
        loop_vids: list[VertexId] = []
        for pt in pts:
            vid = VertexId(vid_counter)
            vid_counter += 1
            verts.append(Vertex(vid, pt, (SurfaceId(surface_id),), ()))
            loop_vids.append(vid)
        loop_eids: list[EdgeId] = []
        for i in range(4):
            fwd = EdgeId(eid_counter)
            rev = EdgeId(eid_counter + 1)
            eid_counter += 2
            v0 = loop_vids[i]
            v1 = loop_vids[(i + 1) % 4]
            edges.append(DirectedEdge(fwd, v0, v1, rev, (SurfaceId(surface_id),)))
            edges.append(DirectedEdge(rev, v1, v0, fwd, (SurfaceId(surface_id),)))
            loop_eids.append(fwd)
        faces[fid] = FacePatch(
            face_id=FaceId(fid),
            support_surface_ids=(SurfaceId(surface_id),),
            outer_loop=EdgeLoop(edge_ids=tuple(loop_eids)),
            inner_loops=(),
            source=SourceReference(source_ids=(SourceId(f"surface-{surface_id}"),)),
        )
    network = EdgeNetwork(
        vertices=VertexTable(vertices=tuple(verts), model_revision="test"),
        edges=tuple(edges),
        trace_edge_ids={},
        model_revision="test",
    )
    return network, faces


def test_ut_ifc_001_shared_and_external_interfaces_with_real_surfaces() -> None:
    joint_surface = _plane_surface(
        1,
        (0.0, 0.0, 0.5),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        roles=frozenset(),
        source_id="joint-1",
    )
    exterior_surface = _plane_surface(
        2,
        (0.0, 0.0, 0.0),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
        source_id="boundary-0",
    )
    working = WorkingModel(
        model_revision="test",
        surfaces=(joint_surface, exterior_surface),
        source_model_ref="source",
        change_records=(),
    )

    face_0 = FacePatch(
        face_id=FaceId(0),
        support_surface_ids=(SurfaceId(1),),
        outer_loop=EdgeLoop(edge_ids=(EdgeId(0), EdgeId(1))),
        inner_loops=(),
        source=SourceReference(source_ids=(SourceId("joint-1"),)),
    )
    face_1 = FacePatch(
        face_id=FaceId(1),
        support_surface_ids=(SurfaceId(2),),
        outer_loop=EdgeLoop(edge_ids=(EdgeId(2), EdgeId(3))),
        inner_loops=(),
        source=SourceReference(source_ids=(SourceId("boundary-0"),)),
    )
    arrangement = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(vertices=(), model_revision="test"),
            edges=(),
            trace_edge_ids={},
            model_revision="test",
        ),
        faces=(face_0, face_1),
        model_revision="test",
    )
    system = CandidateBlockSystem(
        arrangement=arrangement,
        shells=(
            Shell(
                shell_id=ShellId(1),
                face_uses=(
                    FaceUse(FaceUseId(1), FaceId(0), 1),
                    FaceUse(FaceUseId(2), FaceId(1), 1),
                ),
            ),
            Shell(
                shell_id=ShellId(2),
                face_uses=(FaceUse(FaceUseId(3), FaceId(0), -1),),
            ),
        ),
        blocks=(
            BlockCandidate(BlockId(1), ShellId(1), ()),
            BlockCandidate(BlockId(2), ShellId(2), ()),
        ),
        model_revision="test",
    )

    res = InterfaceBuilder().build(system, working)
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    assert len(res.value) == 2

    by_face = {int(iface.face_id): iface for iface in res.value}
    shared = by_face[0]
    assert shared.boundary_roles == frozenset((BoundaryRole.JOINT_INTERFACE,))
    assert shared.side_a.block_id == BlockId(1)
    assert shared.side_b.block_id == BlockId(2)
    assert shared.source_ids == (SourceId("joint-1"),)

    external = by_face[1]
    assert external.boundary_roles == frozenset((BoundaryRole.ORIGINAL_EXTERIOR,))
    assert external.side_a.block_id == BlockId(1)
    assert external.side_b.block_id is None
    assert external.side_b.exterior_region_ref == "exterior"
    assert external.source_ids == (SourceId("boundary-0"),)


def test_ut_ifc_002_and_p3_11_12_13_inconsistency_rejections() -> None:
    joint_surface = _plane_surface(
        1,
        (0.0, 0.0, 0.5),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        roles=frozenset(),
        source_id="joint-1",
    )
    exterior_surface = _plane_surface(
        2,
        (0.0, 0.0, 0.0),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
        source_id="boundary-0",
    )
    working = WorkingModel("test", (joint_surface, exterior_surface), "source", ())

    face_joint = FacePatch(
        FaceId(0),
        (SurfaceId(1),),
        EdgeLoop((EdgeId(0), EdgeId(1))),
        (),
        SourceReference((SourceId("joint-1"),)),
    )
    face_ext = FacePatch(
        FaceId(1),
        (SurfaceId(2),),
        EdgeLoop((EdgeId(2), EdgeId(3))),
        (),
        SourceReference((SourceId("boundary-0"),)),
    )
    empty_net = EdgeNetwork(VertexTable((), "test"), (), {}, "test")
    builder = InterfaceBuilder()

    # UT-IFC-002: same orientation between two blocks -> FAILED(INTERFACE_INCONSISTENCY)
    same_orient_sys = CandidateBlockSystem(
        arrangement=FaceArrangement(empty_net, (face_joint,), "test"),
        shells=(
            Shell(ShellId(1), (FaceUse(FaceUseId(1), FaceId(0), 1),)),
            Shell(ShellId(2), (FaceUse(FaceUseId(2), FaceId(0), 1),)),
        ),
        blocks=(
            BlockCandidate(BlockId(1), ShellId(1), ()),
            BlockCandidate(BlockId(2), ShellId(2), ()),
        ),
        model_revision="test",
    )
    res_orient = builder.build(same_orient_sys, working)
    assert res_orient.status == OperationStatus.FAILED
    assert any(d.code == "INTERFACE_INCONSISTENCY" for d in res_orient.diagnostics)

    # P3-11: single-sided interior joint without ORIGINAL_EXTERIOR -> FAILED
    one_sided_joint_sys = CandidateBlockSystem(
        arrangement=FaceArrangement(empty_net, (face_joint,), "test"),
        shells=(Shell(ShellId(1), (FaceUse(FaceUseId(1), FaceId(0), 1),)),),
        blocks=(BlockCandidate(BlockId(1), ShellId(1), ()),),
        model_revision="test",
    )
    res_one_sided = builder.build(one_sided_joint_sys, working)
    assert res_one_sided.status == OperationStatus.FAILED
    assert any(d.code == "INTERFACE_INCONSISTENCY" for d in res_one_sided.diagnostics)

    # P3-11: exterior boundary shared between 2 blocks -> FAILED
    two_sided_ext_sys = CandidateBlockSystem(
        arrangement=FaceArrangement(empty_net, (face_ext,), "test"),
        shells=(
            Shell(ShellId(1), (FaceUse(FaceUseId(1), FaceId(1), 1),)),
            Shell(ShellId(2), (FaceUse(FaceUseId(2), FaceId(1), -1),)),
        ),
        blocks=(
            BlockCandidate(BlockId(1), ShellId(1), ()),
            BlockCandidate(BlockId(2), ShellId(2), ()),
        ),
        model_revision="test",
    )
    res_two_ext = builder.build(two_sided_ext_sys, working)
    assert res_two_ext.status == OperationStatus.FAILED
    assert any(d.code == "INTERFACE_INCONSISTENCY" for d in res_two_ext.diagnostics)

    # P3-12: same block uses the same face twice with +1/-1 -> FAILED
    self_slit_sys = CandidateBlockSystem(
        arrangement=FaceArrangement(empty_net, (face_joint,), "test"),
        shells=(
            Shell(
                ShellId(1),
                (
                    FaceUse(FaceUseId(1), FaceId(0), 1),
                    FaceUse(FaceUseId(2), FaceId(0), -1),
                ),
            ),
        ),
        blocks=(BlockCandidate(BlockId(1), ShellId(1), ()),),
        model_revision="test",
    )
    res_self = builder.build(self_slit_sys, working)
    assert res_self.status == OperationStatus.FAILED
    assert any(d.code == "INTERFACE_INCONSISTENCY" for d in res_self.diagnostics)

    # P3-13: 3 blocks share same face -> FAILED(INTERFACE_INCONSISTENCY)
    three_block_sys = CandidateBlockSystem(
        arrangement=FaceArrangement(empty_net, (face_joint,), "test"),
        shells=(
            Shell(ShellId(1), (FaceUse(FaceUseId(1), FaceId(0), 1),)),
            Shell(ShellId(2), (FaceUse(FaceUseId(2), FaceId(0), -1),)),
            Shell(ShellId(3), (FaceUse(FaceUseId(3), FaceId(0), 1),)),
        ),
        blocks=(
            BlockCandidate(BlockId(1), ShellId(1), ()),
            BlockCandidate(BlockId(2), ShellId(2), ()),
            BlockCandidate(BlockId(3), ShellId(3), ()),
        ),
        model_revision="test",
    )
    res_three = builder.build(three_block_sys, working)
    assert res_three.status == OperationStatus.FAILED
    assert any(d.code == "INTERFACE_INCONSISTENCY" for d in res_three.diagnostics)

    # P3-13: cavity shells rejected in P0 with UNSUPPORTED_MULTIPLE_SHELLS
    cavity_sys = CandidateBlockSystem(
        arrangement=FaceArrangement(empty_net, (face_ext,), "test"),
        shells=(Shell(ShellId(1), (FaceUse(FaceUseId(1), FaceId(1), 1),)),),
        blocks=(BlockCandidate(BlockId(1), ShellId(1), (ShellId(99),)),),
        model_revision="test",
    )
    res_cav = builder.build(cavity_sys, working)
    assert res_cav.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_MULTIPLE_SHELLS" for d in res_cav.diagnostics)


def test_ut_ifc_003_partial_sharing_detected_without_mutating_geometry() -> None:
    surface = _plane_surface(
        1,
        (0.0, 0.0, 0.0),
        ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
        roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
        source_id="surface-1",
    )
    working = WorkingModel("test", (surface,), "source", ())

    # Face 0 covers [0,1]x[0,1]; Face 1 covers [0,0.5]x[0,1] on the same surface
    full_quad = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]])
    half_quad = np.array([[0.0, 0.0, 0.0], [0.5, 0.0, 0.0], [0.5, 1.0, 0.0], [0.0, 1.0, 0.0]])
    network, face_map = _quad_face_network(((0, full_quad), (1, half_quad)), surface_id=1)

    system = CandidateBlockSystem(
        arrangement=FaceArrangement(network, (face_map[0], face_map[1]), "test"),
        shells=(
            Shell(ShellId(1), (FaceUse(FaceUseId(1), FaceId(0), 1),)),
            Shell(ShellId(2), (FaceUse(FaceUseId(2), FaceId(1), -1),)),
        ),
        blocks=(
            BlockCandidate(BlockId(1), ShellId(1), ()),
            BlockCandidate(BlockId(2), ShellId(2), ()),
        ),
        model_revision="test",
    )
    res = InterfaceBuilder().build(system, working)
    assert res.status == OperationStatus.FAILED
    assert res.value is None
    assert any(d.code == "INTERFACE_INCONSISTENCY" for d in res.diagnostics)
