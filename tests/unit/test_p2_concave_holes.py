from dataclasses import replace

import numpy as np
import pytest

pytestmark = [pytest.mark.unit, pytest.mark.extension]

from rockblocks.application.context import RunContext
from rockblocks.domain.enums import CheckStatus, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId, SurfaceId
from rockblocks.domain.source import (
    SourceBoundaryFace,
    SourceJoint,
    SourceModel,
    SourceSolid,
)
from rockblocks.domain.working import CuttingSurface
from rockblocks.domain.provenance import SourceReference
from rockblocks.geometry._triangulation import (
    triangulate_polygon_2d,
    triangulate_polygon_with_holes_2d,
)
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.normalization.service import NormalizationService
from rockblocks.verification.input_checks import check_source_model
from tests.fixtures.builders import cube_boundaries, p0_config


def tolerances():
    config = p0_config()
    return config.tolerances


def p2_config(*, concave: bool = True, holes: bool = True):
    config = p0_config()
    return replace(
        config,
        requested_capabilities=replace(
            config.requested_capabilities,
            concave_polygons=concave,
            faces_with_holes=holes,
        ),
    )


def p2_context(p2_config_value, run_context: RunContext) -> RunContext:
    return replace(run_context, config=p2_config_value)


def l_joint(source_id: str = "concave-joint") -> SourceJoint:
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, 0.5]),
                basis_xyz=np.eye(3),
            ),
            outer_loop_uv=np.array(
                [
                    [0.0, 0.0],
                    [3.0, 0.0],
                    [3.0, 1.0],
                    [1.0, 1.0],
                    [1.0, 3.0],
                    [0.0, 3.0],
                ],
                dtype=float,
            ),
        ),
    )


def hole_region(
    *,
    hole_loops: tuple[np.ndarray, ...] | None = None,
) -> PolygonRegion:
    holes = (
        hole_loops
        if hole_loops is not None
        else (
            np.array(
                [[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]],
                dtype=float,
            ),
        )
    )
    return PolygonRegion(
        frame=LocalFrame(
            origin_xyz=np.array([0.0, 0.0, 0.5]),
            basis_xyz=np.eye(3),
        ),
        outer_loop_uv=np.array(
            [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
            dtype=float,
        ),
        hole_loops_uv=holes,
    )


def triangle_area(triangles) -> float:
    total = 0.0
    for first, second, third in triangles:
        total += 0.5 * abs(
            float(
                (second[0] - first[0]) * (third[1] - first[1])
                - (second[1] - first[1]) * (third[0] - first[0])
            )
        )
    return total


def test_p2_ut01_l_polygon_triangulates_with_exactly_preserved_area() -> None:
    l_outer = np.array(
        [
            [0.0, 0.0],
            [3.0, 0.0],
            [3.0, 1.0],
            [1.0, 1.0],
            [1.0, 3.0],
            [0.0, 3.0],
        ],
        dtype=float,
    )

    triangles = triangulate_polygon_2d(l_outer)

    assert triangles is not None
    assert len(triangles) >= 3
    assert triangle_area(triangles) == pytest.approx(5.0, abs=1e-12)


def test_p2_ut02_square_with_hole_preserves_outer_minus_hole_area() -> None:
    outer = np.array(
        [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]],
        dtype=float,
    )
    hole = np.array(
        [[3.0, 3.0], [7.0, 3.0], [7.0, 7.0], [3.0, 7.0]],
        dtype=float,
    )

    triangles = triangulate_polygon_with_holes_2d(outer, (hole,))

    assert triangles is not None
    assert triangle_area(triangles) == pytest.approx(84.0, abs=1e-10)


def test_p2_ut03_multiple_holes_preserve_difference_area() -> None:
    outer = np.array(
        [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]],
        dtype=float,
    )
    holes = (
        np.array([[1.0, 1.0], [3.0, 1.0], [3.0, 3.0], [1.0, 3.0]], dtype=float),
        np.array([[7.0, 7.0], [9.0, 7.0], [9.0, 9.0], [7.0, 9.0]], dtype=float),
    )

    triangles = triangulate_polygon_with_holes_2d(outer, holes)

    assert triangles is not None
    assert triangle_area(triangles) == pytest.approx(92.0, abs=1e-10)


def test_p2_ut04_point_in_surface_distinguishes_hole_interior_and_boundary() -> None:
    backend = PythonGeometryBackend(tolerances(), faces_with_holes=True)

    inside_outer = backend.point_in_surface(
        np.array([0.10, 0.10, 0.5]),
        hole_region(),
    )
    inside_hole = backend.point_in_surface(
        np.array([0.50, 0.50, 0.5]),
        hole_region(),
    )
    hole_boundary = backend.point_in_surface(
        np.array([0.25, 0.50, 0.5]),
        hole_region(),
    )

    assert inside_outer.status == OperationStatus.SUCCESS
    assert inside_outer.value == 1
    assert inside_hole.status == OperationStatus.SUCCESS
    assert inside_hole.value == -1
    assert hole_boundary.status == OperationStatus.SUCCESS
    assert hole_boundary.value == 0


def test_p2_ut05_concave_joint_is_allowed_but_concave_solid_boundary_is_blocked(
    run_context: RunContext,
) -> None:
    boundaries = cube_boundaries()
    config = p2_config(concave=True, holes=True)
    context = p2_context(config, run_context)

    joint_source = SourceModel(
        solid=source_solid_from_boundaries(boundaries),
        joints=(l_joint(),),
        length_unit="m",
        metadata={},
    )
    joint_result = check_source_model(joint_source, context)
    assert joint_result.status == CheckStatus.PASS
    assert not any(
        diagnostic.code == "UNSUPPORTED_GEOMETRY"
        for diagnostic in joint_result.diagnostics
    )

    first = boundaries[0]
    concave_boundary = SourceBoundaryFace(
        source_id=first.source_id,
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=first.region.frame.origin_xyz,
                basis_xyz=first.region.frame.basis_xyz,
            ),
            outer_loop_uv=np.array(
                [
                    [0.0, 0.0],
                    [3.0, 0.0],
                    [3.0, 1.0],
                    [1.0, 1.0],
                    [1.0, 3.0],
                    [0.0, 3.0],
                ],
                dtype=float,
            ),
        ),
    )
    solid_source = SourceModel(
        solid=SourceSolid((concave_boundary, *boundaries[1:])),
        joints=(),
        length_unit="m",
        metadata={},
    )
    solid_result = check_source_model(solid_source, context)
    assert solid_result.status == CheckStatus.INDETERMINATE
    assert any(
        diagnostic.code == "UNSUPPORTED_GEOMETRY"
        for diagnostic in solid_result.diagnostics
    )


def source_solid_from_boundaries(boundaries):
    return SourceSolid(boundaries)


def test_p2_ut06_hole_outside_outer_loop_is_failed(
    run_context: RunContext,
) -> None:
    boundaries = cube_boundaries()
    config = p2_config(concave=True, holes=True)
    context = p2_context(config, run_context)
    outside_hole = np.array(
        [[0.75, 0.75], [1.25, 0.75], [1.25, 1.25], [0.75, 1.25]],
        dtype=float,
    )
    source = SourceModel(
        solid=source_solid_from_boundaries(boundaries),
        joints=(
            SourceJoint(
                source_id=SourceId("outside-hole"),
                region=hole_region(hole_loops=(outside_hole,)),
            ),
        ),
        length_unit="m",
        metadata={},
    )

    result = check_source_model(source, context)

    assert result.status == CheckStatus.FAIL
    assert any(
        diagnostic.code == "INPUT_SELF_INTERSECTION"
        for diagnostic in result.diagnostics
    )


def test_p2_ut07_overlapping_holes_are_failed(
    run_context: RunContext,
) -> None:
    boundaries = cube_boundaries()
    config = p2_config(concave=True, holes=True)
    context = p2_context(config, run_context)
    holes = (
        np.array([[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]], dtype=float),
        np.array([[0.50, 0.50], [0.90, 0.50], [0.90, 0.90], [0.50, 0.90]], dtype=float),
    )
    source = SourceModel(
        solid=source_solid_from_boundaries(boundaries),
        joints=(
            SourceJoint(
                source_id=SourceId("overlap-holes"),
                region=hole_region(hole_loops=holes),
            ),
        ),
        length_unit="m",
        metadata={},
    )

    result = check_source_model(source, context)

    assert result.status == CheckStatus.FAIL
    assert any(
        diagnostic.code == "INPUT_SELF_INTERSECTION"
        for diagnostic in result.diagnostics
    )


def test_p2_ut08_shared_hole_edge_is_failed(
    run_context: RunContext,
) -> None:
    boundaries = cube_boundaries()
    config = p2_config(concave=True, holes=True)
    context = p2_context(config, run_context)
    shared_edge_hole = np.array(
        [[0.0, 0.25], [0.25, 0.25], [0.25, 0.75], [0.0, 0.75]],
        dtype=float,
    )
    source = SourceModel(
        solid=source_solid_from_boundaries(boundaries),
        joints=(
            SourceJoint(
                source_id=SourceId("shared-edge-hole"),
                region=hole_region(hole_loops=(shared_edge_hole,)),
            ),
        ),
        length_unit="m",
        metadata={},
    )

    result = check_source_model(source, context)

    assert result.status == CheckStatus.FAIL
    assert any(
        diagnostic.code == "INPUT_SELF_INTERSECTION"
        for diagnostic in result.diagnostics
    )


def test_p2_ut09_normalization_normalizes_outer_ccw_and_hole_cw(
    run_context: RunContext,
) -> None:
    config = p2_config(concave=True, holes=True)
    context = p2_context(config, run_context)
    backend = PythonGeometryBackend(
        config.tolerances,
        concave_polygons=True,
        faces_with_holes=True,
    )
    service = NormalizationService(backend)
    source = SourceModel(
        solid=source_solid_from_boundaries(cube_boundaries()),
        joints=(SourceJoint(SourceId("hole-normalization"), hole_region()),),
        length_unit="m",
        metadata={},
    )

    result = service.prepare(
        source,
        config.normalization_policy,
        context,
    )

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    normalized_surfaces = [
        surface.region
        for surface in result.value.surfaces
        if surface.region.hole_loops_uv
    ]
    assert len(normalized_surfaces) == 1
    normalized = normalized_surfaces[0]
    outer_area = 0.5 * sum(
        float(
            normalized.outer_loop_uv[index][0] * normalized.outer_loop_uv[(index + 1) % 4][1]
            - normalized.outer_loop_uv[(index + 1) % 4][0] * normalized.outer_loop_uv[index][1]
        )
        for index in range(4)
    )
    hole_area = 0.5 * sum(
        float(
            normalized.hole_loops_uv[0][index][0]
            * normalized.hole_loops_uv[0][(index + 1) % 4][1]
            - normalized.hole_loops_uv[0][(index + 1) % 4][0]
            * normalized.hole_loops_uv[0][index][1]
        )
        for index in range(4)
    )
    assert outer_area > 0.0
    assert hole_area < 0.0


def test_p2_ut10_concave_and_hole_stage_b_remain_unsupported_when_disabled(
    run_context: RunContext,
) -> None:
    tol = tolerances()
    config = p2_config(concave=False, holes=False)
    context = p2_context(config, run_context)

    backend = PythonGeometryBackend(tol, concave_polygons=False)
    normalization = NormalizationService(backend)
    source = SourceModel(
        solid=source_solid_from_boundaries(cube_boundaries()),
        joints=(l_joint(),),
        length_unit="m",
        metadata={},
    )
    concave_result = normalization.prepare(
        source,
        config.normalization_policy,
        context,
    )
    assert concave_result.status == OperationStatus.UNSUPPORTED
    assert any(
        diagnostic.code == "UNSUPPORTED_GEOMETRY"
        for diagnostic in concave_result.diagnostics
    )

    hole_backend = PythonGeometryBackend(tol, faces_with_holes=False)
    hole_result = hole_backend.point_in_surface(
        np.array([0.5, 0.5, 0.5]),
        hole_region(),
    )
    assert hole_result.status == OperationStatus.UNSUPPORTED
    assert any(
        diagnostic.code == "UNSUPPORTED_GEOMETRY"
        for diagnostic in hole_result.diagnostics
    )


def test_p2_ut11_concave_u_surface_pair_creates_two_separated_traces() -> None:
    backend = PythonGeometryBackend(tolerances(), concave_polygons=True)
    u_outer = np.array(
        [
            [0.0, 0.0],
            [3.0, 0.0],
            [3.0, 3.0],
            [2.0, 3.0],
            [2.0, 1.0],
            [1.0, 1.0],
            [1.0, 3.0],
            [0.0, 3.0],
        ],
        dtype=float,
    )
    first = CuttingSurface(
        surface_id=SurfaceId(1),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, 0.5]),
                basis_xyz=np.eye(3),
            ),
            outer_loop_uv=u_outer,
        ),
        source=SourceReference(source_ids=()),
        boundary_roles=frozenset(),
    )
    second = CuttingSurface(
        surface_id=SurfaceId(2),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 2.0, 0.0]),
                basis_xyz=np.array(
                    [
                        [1.0, 0.0, 0.0],
                        [0.0, 0.0, -1.0],
                        [0.0, 1.0, 0.0],
                    ],
                    dtype=float,
                ),
            ),
            outer_loop_uv=np.array(
                [[-1.0, -1.0], [4.0, -1.0], [4.0, 4.0], [-1.0, 4.0]],
                dtype=float,
            ),
        ),
        source=SourceReference(source_ids=()),
        boundary_roles=frozenset(),
    )

    result = backend.intersect_surface_pair(
        first,
        second,
        model_revision="p2-u-concave",
    )

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value.traces) == 2


def test_p2_ut12_hole_pierced_surface_pair_splits_traces_and_uncertainty_band() -> None:
    tol = tolerances()
    backend = PythonGeometryBackend(tol, faces_with_holes=True)
    holed_square = CuttingSurface(
        surface_id=SurfaceId(1),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, 0.5]),
                basis_xyz=np.eye(3),
            ),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [3.0, 0.0], [3.0, 3.0], [0.0, 3.0]],
                dtype=float,
            ),
            hole_loops_uv=(
                np.array(
                    [[1.0, 1.0], [2.0, 1.0], [2.0, 2.0], [1.0, 2.0]],
                    dtype=float,
                ),
            ),
        ),
        source=SourceReference(source_ids=()),
        boundary_roles=frozenset(),
    )
    cutter = CuttingSurface(
        surface_id=SurfaceId(2),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 1.5, 0.0]),
                basis_xyz=np.array(
                    [[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]],
                    dtype=float,
                ),
            ),
            outer_loop_uv=np.array(
                [[-1.0, -1.0], [4.0, -1.0], [4.0, 4.0], [-1.0, 4.0]],
                dtype=float,
            ),
        ),
        source=SourceReference(source_ids=()),
        boundary_roles=frozenset(),
    )

    pair_res = backend.intersect_surface_pair(
        holed_square,
        cutter,
        model_revision="p2-hole-split",
    )
    assert pair_res.status == OperationStatus.SUCCESS
    assert pair_res.value is not None
    assert len(pair_res.value.traces) == 2

    # Point inside the (epsilon, 10 * epsilon] band of a hole edge -> UNCERTAIN.
    uncertain = backend.point_in_surface(
        np.array([1.0 + 5.0 * tol.position_residual_m, 1.5, 0.5]),
        holed_square.region,
    )
    assert uncertain.status == OperationStatus.UNCERTAIN
    assert any(d.code == "UNCERTAIN_GEOMETRIC_PREDICATE" for d in uncertain.diagnostics)


def test_p2_ut13_face_tracer_inner_loops_and_shell_measure_point_in_block(
    run_context: RunContext,
) -> None:
    from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem, Shell
    from rockblocks.domain.ids import BlockId, EdgeId, FaceId, FaceUseId, ShellId, TraceId, VertexId
    from rockblocks.domain.topology import (
        DirectedEdge,
        EdgeLoop,
        EdgeNetwork,
        FaceArrangement,
        FacePatch,
        FaceUse,
        SurfaceEdgeView,
        Vertex,
        VertexTable,
    )
    from rockblocks.domain.working import WorkingModel
    from rockblocks.reconstruction.face_tracing import FaceTracer

    config = p2_config(concave=True, holes=True)
    ctx = p2_context(config, run_context)
    backend = PythonGeometryBackend(
        config.tolerances, concave_polygons=True, faces_with_holes=True
    )

    # 1. FaceTracer assigns CW interior loop as FacePatch.inner_loops.
    v_coords = [
        (0.0, 0.0, 0.5),
        (1.0, 0.0, 0.5),
        (1.0, 1.0, 0.5),
        (0.0, 1.0, 0.5),
        (0.25, 0.25, 0.5),
        (0.75, 0.25, 0.5),
        (0.75, 0.75, 0.5),
        (0.25, 0.75, 0.5),
    ]
    verts = tuple(
        Vertex(VertexId(i), np.array(pt), (SurfaceId(0),), (TraceId(0),))
        for i, pt in enumerate(v_coords)
    )
    edges = []
    eid = 0
    for loop in ((0, 1, 2, 3), (4, 5, 6, 7)):
        for k in range(4):
            u, v = loop[k], loop[(k + 1) % 4]
            edges.append(
                DirectedEdge(EdgeId(eid), VertexId(u), VertexId(v), EdgeId(eid + 1), (SurfaceId(0),))
            )
            edges.append(
                DirectedEdge(EdgeId(eid + 1), VertexId(v), VertexId(u), EdgeId(eid), (SurfaceId(0),))
            )
            eid += 2
    net = EdgeNetwork(
        vertices=VertexTable(verts, "rev-hole"),
        edges=tuple(edges),
        trace_edge_ids={},
        model_revision="rev-hole",
    )
    # Active edges: outer CCW (0,2,4,6) and inner CW (9,15,13,11 -> 4->7->6->5->4).
    # Note: edge 8 is 4->5, rev 9 is 5->4; edge 10 is 5->6, rev 11 is 6->5;
    # edge 12 is 6->7, rev 13 is 7->6; edge 14 is 7->4, rev 15 is 4->7.
    active = {SurfaceId(0): tuple(EdgeId(i) for i in range(16))}
    view = SurfaceEdgeView(net, active, {SurfaceId(0): ()})
    working = WorkingModel(
        model_revision="rev-hole",
        surfaces=(
            CuttingSurface(
                surface_id=SurfaceId(0),
                region=hole_region(),
                source=SourceReference(source_ids=(SourceId("holed"),)),
                boundary_roles=frozenset(),
            ),
        ),
        source_model_ref="src",
        change_records=(),
    )
    traced = FaceTracer(backend).trace(view, working, ctx)
    assert traced.status == OperationStatus.SUCCESS
    assert traced.value is not None
    assert len(traced.value.faces) == 1
    assert len(traced.value.faces[0].inner_loops) == 1

    # 2. Closed prism with a through-going square hole: [0,1]^3 \ [0.25,0.75]^2 x [0,1] -> V = 0.75.
    box_verts = []
    for z in (0.0, 1.0):
        for x, y in ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)):
            box_verts.append((x, y, z))
        for x, y in ((0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75)):
            box_verts.append((x, y, z))
    tube_verts = tuple(
        Vertex(VertexId(i), np.array(pt), (SurfaceId(0),), (TraceId(0),))
        for i, pt in enumerate(box_verts)
    )
    tube_edges: list[DirectedEdge] = []
    edge_lookup: dict[tuple[int, int], EdgeId] = {}

    def _add_edge_pair(u: int, v: int) -> EdgeId:
        if (u, v) in edge_lookup:
            return edge_lookup[(u, v)]
        f_id = EdgeId(len(tube_edges))
        r_id = EdgeId(len(tube_edges) + 1)
        tube_edges.append(DirectedEdge(f_id, VertexId(u), VertexId(v), r_id, (SurfaceId(0),)))
        tube_edges.append(DirectedEdge(r_id, VertexId(v), VertexId(u), f_id, (SurfaceId(0),)))
        edge_lookup[(u, v)] = f_id
        edge_lookup[(v, u)] = r_id
        return f_id

    def _loop(vs: tuple[int, ...]) -> EdgeLoop:
        return EdgeLoop(tuple(_add_edge_pair(vs[i], vs[(i + 1) % len(vs)]) for i in range(len(vs))))

    # Bottom z=0 (outward -z): outer CW (0,3,2,1), inner hole CCW (4,5,6,7)
    # Top z=1 (outward +z): outer CCW (8,9,10,11), inner hole CW (12,15,14,13)
    # Outer side walls (outward), Inner hole walls (pointing into the hole!)
    face_specs = [
        (_loop((0, 3, 2, 1)), (_loop((4, 5, 6, 7)),)),
        (_loop((8, 9, 10, 11)), (_loop((12, 15, 14, 13)),)),
        (_loop((0, 1, 9, 8)), ()),
        (_loop((1, 2, 10, 9)), ()),
        (_loop((2, 3, 11, 10)), ()),
        (_loop((3, 0, 8, 11)), ()),
        (_loop((4, 12, 13, 5)), ()),
        (_loop((5, 13, 14, 6)), ()),
        (_loop((6, 14, 15, 7)), ()),
        (_loop((7, 15, 12, 4)), ()),
    ]
    tube_faces = tuple(
        FacePatch(FaceId(i), (SurfaceId(0),), outer, inners, SourceReference(source_ids=(SourceId("tube"),)))
        for i, (outer, inners) in enumerate(face_specs)
    )
    tube_shell = Shell(
        ShellId(0),
        tuple(FaceUse(FaceUseId(i), FaceId(i), 1) for i in range(len(tube_faces))),
    )
    tube_system = CandidateBlockSystem(
        arrangement=FaceArrangement(
            network=EdgeNetwork(VertexTable(tube_verts, "tube"), tuple(tube_edges), {}, "tube"),
            faces=tube_faces,
            model_revision="tube",
        ),
        shells=(tube_shell,),
        blocks=(BlockCandidate(BlockId(0), ShellId(0), ()),),
        model_revision="tube",
    )
    vol = backend.measure_shell(tube_shell, tube_system.arrangement)
    assert vol.status == OperationStatus.SUCCESS and vol.value is not None
    assert vol.value.value == pytest.approx(0.75, abs=1e-12)

    inside_solid = backend.point_in_block(np.array([0.1, 0.1, 0.5]), tube_system.blocks[0], tube_system)
    inside_hole = backend.point_in_block(np.array([0.5, 0.5, 0.5]), tube_system.blocks[0], tube_system)
    assert inside_solid.status == OperationStatus.SUCCESS and inside_solid.value == 1
    assert inside_hole.status == OperationStatus.SUCCESS and inside_hole.value == -1


def test_p2_ut14_reconstruct_concave_u_joint_and_hole_joint_end_to_end(
    tmp_path,
) -> None:
    from rockblocks.api.public import reconstruct
    from tests.fixtures.builders import reference_model, system_config

    base = system_config()
    cfg = replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            concave_polygons=True,
            faces_with_holes=True,
        ),
    )

    # 1. Concave U-shaped joint on z=0.5 leaving a rock bridge in [0.25,0.75]x[0.25,1.0].
    u_joint = SourceJoint(
        source_id=SourceId("joint-u-concave"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.array([0.0, 0.0, 0.5]), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array(
                [
                    [-0.25, -0.25],
                    [1.25, -0.25],
                    [1.25, 1.25],
                    [0.75, 1.25],
                    [0.75, 0.25],
                    [0.25, 0.25],
                    [0.25, 1.25],
                    [-0.25, 1.25],
                ],
                dtype=float,
            ),
        ),
    )
    res_u = reconstruct(
        reference_model((u_joint,)),
        cfg,
        output_directory=tmp_path / "u-joint-e2e",
    )
    assert res_u.status == OperationStatus.SUCCESS, res_u.diagnostics
    assert res_u.validated_system is not None
    assert len(res_u.validated_system.candidate_system.blocks) == 1

    # 2. Square joint with an interior hole on z=0.5 leaving a central rock bridge:
    # FaceTracer must not falsely split the rock mass across the uncut hole.
    from rockblocks.application.context import CancellationToken
    from rockblocks.application.pipeline import ReconstructionPipeline
    from rockblocks.geometry.spatial_index import BoundingBoxIndex
    from rockblocks.observability.artifacts import FileArtifactStore
    from rockblocks.observability.events import LoggingEventSink

    holed_joint = SourceJoint(
        source_id=SourceId("joint-with-hole"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.array([0.0, 0.0, 0.5]), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array(
                [[-0.25, -0.25], [1.25, -0.25], [1.25, 1.25], [-0.25, 1.25]],
                dtype=float,
            ),
            hole_loops_uv=(
                np.array([[0.25, 0.25], [0.75, 0.25], [0.75, 0.75], [0.25, 0.75]], dtype=float),
            ),
        ),
    )
    hole_ctx = RunContext(
        run_id="hole-bridge-check",
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / "hole-joint-e2e"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    pipe = ReconstructionPipeline(
        PythonGeometryBackend(cfg.tolerances, concave_polygons=True, faces_with_holes=True),
        BoundingBoxIndex(),
    )
    w = pipe.normalization.prepare(reference_model((holed_joint,)), cfg.normalization_policy, hole_ctx).value
    assert w is not None
    si = pipe.surface_intersections.build(w, context=hole_ctx).value
    tn = pipe.trace_network.build(w, si, context=hole_ctx).value
    vt = pipe.vertices.build(tn, w, hole_ctx).value
    en = pipe.edges.build(tn, vt, hole_ctx).value
    ev = pipe.edge_cleanup.build_active_view(en, hole_ctx).value
    fa = pipe.face_tracer.trace(ev, w, hole_ctx).value
    fc = pipe.face_cleanup.classify(fa, hole_ctx).value
    sh = pipe.block_tracer.trace_shells(fc, w, hole_ctx).value
    sg = pipe.shell_grouper.group(sh, fa, w, hole_ctx).value
    cand = pipe.region_classifier.classify(sg, fa, w, hole_ctx).value
    assert cand is not None
    assert len(cand.blocks) == 1

    # End-to-end reconstruct() also approves holed_joint as 1 block (P2-04 hole coverage)
    res_hole = reconstruct(
        reference_model((holed_joint,)),
        cfg,
        output_directory=tmp_path / "hole-joint-e2e-full",
    )
    assert res_hole.status == OperationStatus.SUCCESS, res_hole.diagnostics
    assert res_hole.validated_system is not None
    assert len(res_hole.validated_system.candidate_system.blocks) == 1
