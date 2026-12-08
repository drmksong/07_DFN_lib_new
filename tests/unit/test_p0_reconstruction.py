from dataclasses import replace
import math
from pathlib import Path

import numpy as np
import pytest

pytestmark = [pytest.mark.unit, pytest.mark.p0]

from rockblocks.application.config import ToleranceConfig
from rockblocks.application.context import RunContext
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    Shell,
)
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import (
    BlockId,
    EdgeId,
    FaceId,
    FaceUseId,
    ShellId,
    SurfaceId,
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
    SurfaceEdgeView,
    Vertex,
    VertexTable,
)
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.domain.results import OperationResult
from rockblocks.reconstruction.block_tracing import (
    BlockTracer,
    EdgeCancellationBucket,
    _coordinate_key,
)
from rockblocks.reconstruction.edge_cleanup import EdgeCleanupService
from rockblocks.reconstruction.face_cleanup import (
    FaceCleanupResult,
    FaceCleanupService,
)
from rockblocks.reconstruction.face_tracing import FaceTracer
from rockblocks.reconstruction.region_classification import RegionClassifier
from rockblocks.reconstruction.shell_grouping import (
    ShellGrouper,
    ShellGroupingResult,
)
from tests.fixtures.builders import reference_case, system_config
from tests.unit.test_p0_verification import make_context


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


def make_square_arrangement() -> tuple[WorkingModel, FaceArrangement]:
    vertices = (
        Vertex(0, np.array([0.0, 0.0, 0.0]), (SurfaceId(1),), (), None),
        Vertex(1, np.array([1.0, 0.0, 0.0]), (SurfaceId(1),), (), None),
        Vertex(2, np.array([1.0, 1.0, 0.0]), (SurfaceId(1),), (), None),
        Vertex(3, np.array([0.0, 1.0, 0.0]), (SurfaceId(1),), (), None),
    )
    directed_edges = (
        DirectedEdge(EdgeId(0), 0, 1, EdgeId(4), (SurfaceId(1),)),
        DirectedEdge(EdgeId(1), 1, 2, EdgeId(5), (SurfaceId(1),)),
        DirectedEdge(EdgeId(2), 2, 3, EdgeId(6), (SurfaceId(1),)),
        DirectedEdge(EdgeId(3), 3, 0, EdgeId(7), (SurfaceId(1),)),
        DirectedEdge(EdgeId(4), 1, 0, EdgeId(0), (SurfaceId(1),)),
        DirectedEdge(EdgeId(5), 2, 1, EdgeId(1), (SurfaceId(1),)),
        DirectedEdge(EdgeId(6), 3, 2, EdgeId(2), (SurfaceId(1),)),
        DirectedEdge(EdgeId(7), 0, 3, EdgeId(3), (SurfaceId(1),)),
    )
    network = EdgeNetwork(
        vertices=VertexTable(vertices=vertices, model_revision="test"),
        edges=directed_edges,
        trace_edge_ids={},
        model_revision="test",
    )
    source = SourceReference(source_ids=("square",))
    face = FacePatch(
        face_id=FaceId(0),
        support_surface_ids=(SurfaceId(1),),
        outer_loop=EdgeLoop(edge_ids=(EdgeId(0), EdgeId(1), EdgeId(2), EdgeId(3))),
        inner_loops=(),
        source=source,
    )
    arrangement = FaceArrangement(
        network=network,
        faces=(face,),
        model_revision="test",
    )
    frame = LocalFrame(
        origin_xyz=np.array([0.0, 0.0, 0.0]),
        basis_xyz=np.array(
            [
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ]
        ),
    )
    region = PolygonRegion(
        frame=frame,
        outer_loop_uv=np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    cutting = CuttingSurface(
        surface_id=SurfaceId(1),
        region=region,
        source=source,
        boundary_roles=frozenset(),
    )
    working = WorkingModel(
        model_revision="test",
        surfaces=(cutting,),
        source_model_ref="source",
        change_records=(),
    )
    return working, arrangement


def make_tetrahedron_system_inputs() -> tuple[
    WorkingModel,
    FaceArrangement,
]:
    coordinates = (
        np.array([0.0, 0.0, 0.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    )
    vertices = tuple(
        Vertex(index, point, (), (), None)
        for index, point in enumerate(coordinates)
    )
    physical_edges = (
        (0, 1),
        (1, 2),
        (2, 0),
        (0, 3),
        (1, 3),
        (2, 3),
    )
    directed_edges = []
    for edge_id, (start, end) in enumerate(physical_edges):
        directed_edges.append(
            DirectedEdge(
                EdgeId(edge_id),
                start,
                end,
                EdgeId(edge_id + 6),
                (),
            )
        )
    for edge_id, (start, end) in enumerate(physical_edges):
        directed_edges.append(
            DirectedEdge(
                EdgeId(edge_id + 6),
                end,
                start,
                EdgeId(edge_id),
                (),
            )
        )

    source = SourceReference(source_ids=("tetrahedron",))
    face_loops = (
        (EdgeId(8), EdgeId(7), EdgeId(6)),
        (EdgeId(3), EdgeId(11), EdgeId(2)),
        (EdgeId(0), EdgeId(4), EdgeId(9)),
        (EdgeId(1), EdgeId(5), EdgeId(10)),
    )
    faces = tuple(
        FacePatch(
            face_id=FaceId(face_index),
            support_surface_ids=(SurfaceId(face_index),),
            outer_loop=EdgeLoop(face_loop),
            inner_loops=(),
            source=source,
        )
        for face_index, face_loop in enumerate(face_loops)
    )
    arrangement = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(vertices=vertices, model_revision="tetra"),
            edges=tuple(directed_edges),
            trace_edge_ids={},
            model_revision="tetra",
        ),
        faces=faces,
        model_revision="tetra",
    )
    working = WorkingModel(
        model_revision="tetra",
        surfaces=(),
        source_model_ref="source",
        change_records=(),
    )
    return working, arrangement


def test_edge_cleanup_keeps_closed_square_edges() -> None:
    working, arrangement = make_square_arrangement()
    del working
    service = EdgeCleanupService()
    result = service.build_active_view(arrangement.network)

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    active = result.value.active_edge_ids_by_surface[SurfaceId(1)]
    assert set(active) == {
        EdgeId(0),
        EdgeId(1),
        EdgeId(2),
        EdgeId(3),
        EdgeId(4),
        EdgeId(5),
        EdgeId(6),
        EdgeId(7),
    }


def test_face_tracer_builds_closed_square_loop() -> None:
    working, arrangement = make_square_arrangement()
    backend = PythonGeometryBackend(tolerances())
    active_view = SurfaceEdgeView(
        network=arrangement.network,
        active_edge_ids_by_surface={
            SurfaceId(1): tuple(edge.edge_id for edge in arrangement.network.edges)
        },
        excluded_edge_ids_by_surface={SurfaceId(1): ()},
    )
    result = FaceTracer(backend).trace(active_view, working)

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value.faces) == 1
    assert len(result.value.faces[0].outer_loop.edge_ids) == 4


def test_face_cleanup_excludes_isolated_face() -> None:
    _, arrangement = make_square_arrangement()
    result = FaceCleanupService().classify(arrangement)

    assert result.status == OperationStatus.FAILED
    assert any(d.code == "FACE_TRACE_FAILED" for d in result.diagnostics)


def test_edge_cancellation_bucket_and_block_tracer() -> None:
    _, arrangement = make_square_arrangement()
    bucket = EdgeCancellationBucket(arrangement.network)
    face_use = FaceUse(
        face_use_id=FaceUseId(1),
        face_id=FaceId(0),
        orientation=1,
    )
    bucket_result = bucket.add_face_use(face_use, arrangement)

    assert bucket_result.status == OperationStatus.SUCCESS
    assert not bucket.is_empty()

    cleanup = FaceCleanupResult(
        arrangement=arrangement,
        active_face_ids=(FaceId(0),),
        excluded_face_ids=(),
        unresolved_face_ids=(),
    )
    backend = PythonGeometryBackend(tolerances())
    tracer_result = BlockTracer(backend).trace_shells(
        cleanup,
        WorkingModel(
            model_revision="test",
            surfaces=(),
            source_model_ref="source",
            change_records=(),
        ),
        context=None,
    )
    assert tracer_result.status == OperationStatus.FAILED
    assert any(d.code == "BLOCK_TRACE_STALLED" for d in tracer_result.diagnostics)


def test_shell_grouping_and_region_classification_square() -> None:
    working, arrangement = make_square_arrangement()
    backend = PythonGeometryBackend(tolerances())
    shell = Shell(
        shell_id=ShellId(1),
        face_uses=(FaceUse(FaceUseId(1), FaceId(0), 1),),
    )

    grouping = ShellGrouper(backend).group(
        (shell,),
        arrangement,
        working,
        context=None,
    )
    assert grouping.status == OperationStatus.UNCERTAIN
    assert any(
        d.code == "UNCERTAIN_GEOMETRIC_PREDICATE" for d in grouping.diagnostics
    )


def test_tetrahedron_block_trace_grouping_and_classification() -> None:
    working, arrangement = make_tetrahedron_system_inputs()
    face_cleanup = FaceCleanupService().classify(arrangement)
    assert face_cleanup.status == OperationStatus.SUCCESS
    assert face_cleanup.value is not None
    assert face_cleanup.value.active_face_ids == tuple(
        face.face_id for face in arrangement.faces
    )
    backend = PythonGeometryBackend(tolerances())

    traced = BlockTracer(backend).trace_shells(
        face_cleanup.value,
        working,
        context=None,
    )
    assert traced.status == OperationStatus.SUCCESS
    assert traced.value is not None
    assert len(traced.value) == 2

    grouping = ShellGrouper(backend).group(
        traced.value,
        arrangement,
        working,
        context=None,
    )
    assert grouping.status == OperationStatus.SUCCESS
    assert grouping.value is not None
    assert np.isclose(
        abs(grouping.value.signed_volume_m3_by_shell[ShellId(0)]),
        1.0 / 6.0,
    )

    classified = RegionClassifier(backend).classify(
        grouping.value,
        arrangement,
        working,
        context=None,
    )
    assert classified.status == OperationStatus.SUCCESS
    assert classified.value is not None
    assert len(classified.value.blocks) == 1
    assert classified.value.blocks[0].cavity_shell_ids == ()


def test_shell_grouping_signed_volume_is_translation_invariant() -> None:
    working, arrangement = make_tetrahedron_system_inputs()
    cleanup = FaceCleanupResult(
        arrangement=arrangement,
        active_face_ids=tuple(face.face_id for face in arrangement.faces),
        excluded_face_ids=(),
        unresolved_face_ids=(),
    )
    backend = PythonGeometryBackend(tolerances())
    traced = BlockTracer(backend).trace_shells(
        cleanup,
        working,
        context=None,
    )
    assert traced.status == OperationStatus.SUCCESS
    assert traced.value is not None

    translation = np.array([9000.0, -9000.0, 3000.0])
    translated_arrangement = replace(
        arrangement,
        network=replace(
            arrangement.network,
            vertices=replace(
                arrangement.network.vertices,
                vertices=tuple(
                    replace(vertex, xyz=vertex.xyz + translation)
                    for vertex in arrangement.network.vertices.vertices
                ),
            ),
        ),
    )
    original_volumes = {
        shell.shell_id: ShellGrouper(backend)._signed_volume(
            shell,
            arrangement,
        )
        for shell in traced.value
    }
    translated_volumes = {
        shell.shell_id: ShellGrouper(backend)._signed_volume(
            shell,
            translated_arrangement,
        )
        for shell in traced.value
    }

    assert {
        shell_id: np.isclose(value, translated_volumes[shell_id])
        for shell_id, value in original_volumes.items()
    } == {
        shell_id: True
        for shell_id in original_volumes
    }


def _renamed_tetrahedron_inputs() -> tuple[
    WorkingModel,
    FaceArrangement,
]:
    working, arrangement = make_tetrahedron_system_inputs()
    vertex_map = {old: VertexId(3 - int(old)) for old in range(4)}
    edge_map = {EdgeId(old): EdgeId(11 - int(old)) for old in range(12)}
    face_map = {FaceId(old): FaceId(3 - int(old)) for old in range(4)}

    edge_by_id = {
        edge.edge_id: edge
        for edge in arrangement.network.edges
    }
    vertices = tuple(
        replace(
            vertex,
            vertex_id=vertex_map[int(vertex.vertex_id)],
        )
        for vertex in reversed(arrangement.network.vertices.vertices)
    )
    edges = tuple(
        DirectedEdge(
            edge_id=edge_map[edge.edge_id],
            start_vertex_id=vertex_map[int(edge.start_vertex_id)],
            end_vertex_id=vertex_map[int(edge.end_vertex_id)],
            reverse_edge_id=edge_map[edge.reverse_edge_id],
            incident_surface_ids=edge.incident_surface_ids,
        )
        for edge in reversed(arrangement.network.edges)
    )
    assert all(
        edge_by_id[edge.edge_id].reverse_edge_id
        in edge_by_id
        for edge in arrangement.network.edges
    )
    faces = tuple(
        FacePatch(
            face_id=face_map[face.face_id],
            support_surface_ids=face.support_surface_ids,
            outer_loop=EdgeLoop(
                edge_ids=tuple(edge_map[edge_id] for edge_id in face.outer_loop.edge_ids)
            ),
            inner_loops=face.inner_loops,
            source=face.source,
        )
        for face in reversed(arrangement.faces)
    )
    renamed = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(
                vertices=vertices,
                model_revision=arrangement.model_revision,
            ),
            edges=edges,
            trace_edge_ids={},
            model_revision=arrangement.model_revision,
        ),
        faces=faces,
        model_revision=arrangement.model_revision,
    )
    return working, renamed


def _shell_geometry(
    shells: tuple[Shell, ...],
    arrangement: FaceArrangement,
) -> tuple:
    return tuple(
        tuple(
            tuple(
                tuple(float(value) for value in point)
                for point in BlockTracer._oriented_points(
                    face_use,
                    arrangement,
                )
            )
            for face_use in shell.face_uses
        )
        for shell in shells
    )


def test_face_use_total_order_is_independent_of_input_and_id_order() -> None:
    backend = PythonGeometryBackend(tolerances())
    arrangements = (
        make_tetrahedron_system_inputs(),
        _renamed_tetrahedron_inputs(),
    )
    traces = []

    for working, arrangement in arrangements:
        cleanup = FaceCleanupResult(
            arrangement=arrangement,
            active_face_ids=tuple(face.face_id for face in arrangement.faces),
            excluded_face_ids=(),
            unresolved_face_ids=(),
        )
        result = BlockTracer(backend).trace_shells(
            cleanup,
            working,
            context=None,
        )
        assert result.status == OperationStatus.SUCCESS
        assert result.value is not None
        traces.append(_shell_geometry(result.value, arrangement))

    assert traces[0] == traces[1]


def test_coordinate_quantization_boundaries_and_zero_normalization() -> None:
    grid = 1e-10
    expected = {
        -1.5: -1,
        -0.5: 0,
        0.5: 1,
        1.5: 2,
    }
    for multiple, quantized in expected.items():
        key = _coordinate_key(
            np.array([multiple * grid, 0.0, -0.0]),
            grid,
            use_quantized=True,
        )
        assert key[0][0] == quantized
        assert key[1][1:] == (0.0, 0.0)

    raw_fallback = _coordinate_key(
        np.array([-0.0, 0.25, 0.5]),
        0.0,
        use_quantized=False,
    )
    assert raw_fallback == (0.0, 0.25, 0.5)


def _candidate_angle_arrangement(
    candidate_points: tuple[np.ndarray, ...],
) -> tuple[FaceArrangement, tuple[FaceUse, ...], EdgeId]:
    source_third = np.array([0.0, 0.0, 1.0])
    vertices = [
        Vertex(VertexId(0), np.array([0.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(1), np.array([1.0, 0.0, 0.0]), (), ()),
        Vertex(VertexId(2), source_third, (), ()),
    ]
    directed_edges = [
        DirectedEdge(EdgeId(0), VertexId(0), VertexId(1), EdgeId(1), ()),
        DirectedEdge(EdgeId(1), VertexId(1), VertexId(0), EdgeId(0), ()),
        DirectedEdge(EdgeId(2), VertexId(0), VertexId(2), EdgeId(3), ()),
        DirectedEdge(EdgeId(3), VertexId(2), VertexId(0), EdgeId(2), ()),
        DirectedEdge(EdgeId(4), VertexId(2), VertexId(1), EdgeId(5), ()),
        DirectedEdge(EdgeId(5), VertexId(1), VertexId(2), EdgeId(4), ()),
    ]
    next_edge_id = 6
    candidate_loops = []
    for candidate_index, candidate_third in enumerate(candidate_points):
        vertex_id = VertexId(3 + candidate_index)
        vertices.append(Vertex(vertex_id, candidate_third, (), ()))
        first_forward = EdgeId(next_edge_id)
        first_reverse = EdgeId(next_edge_id + 1)
        second_forward = EdgeId(next_edge_id + 2)
        second_reverse = EdgeId(next_edge_id + 3)
        next_edge_id += 4
        directed_edges.extend(
            (
                DirectedEdge(
                    first_forward,
                    VertexId(1),
                    vertex_id,
                    first_reverse,
                    (),
                ),
                DirectedEdge(
                    first_reverse,
                    vertex_id,
                    VertexId(1),
                    first_forward,
                    (),
                ),
                DirectedEdge(
                    second_forward,
                    vertex_id,
                    VertexId(0),
                    second_reverse,
                    (),
                ),
                DirectedEdge(
                    second_reverse,
                    VertexId(0),
                    vertex_id,
                    second_forward,
                    (),
                ),
            )
        )
        candidate_loops.append(
            (EdgeId(0), first_forward, second_forward)
        )

    source = SourceReference(source_ids=())
    faces = [
        FacePatch(
            FaceId(0),
            (),
            EdgeLoop((EdgeId(1), EdgeId(2), EdgeId(4))),
            (),
            source,
        )
    ]
    faces.extend(
        FacePatch(
            FaceId(index + 1),
            (),
            EdgeLoop(loop),
            (),
            source,
        )
        for index, loop in enumerate(candidate_loops)
    )
    arrangement = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(tuple(vertices), "candidate-angle"),
            edges=tuple(directed_edges),
            trace_edge_ids={},
            model_revision="candidate-angle",
        ),
        faces=tuple(faces),
        model_revision="candidate-angle",
    )
    return (
        arrangement,
        tuple(
            FaceUse(FaceUseId(index), FaceId(index), 1)
            for index in range(len(faces))
        ),
        EdgeId(0),
    )


def test_structural_angle_tie_is_unsupported() -> None:
    point = np.array([0.0, -1.0, 0.0])
    arrangement, uses, desired_edge = _candidate_angle_arrangement(
        (point, point.copy())
    )
    result = BlockTracer(PythonGeometryBackend(tolerances()))._candidate_result(
        uses[0],
        desired_edge,
        list(uses[1:]),
        arrangement,
        tolerances().angle_rad,
    )
    assert result.status == OperationStatus.UNSUPPORTED


def test_numerical_angle_tie_is_uncertain() -> None:
    delta = 0.5 * tolerances().angle_rad
    arrangement, uses, desired_edge = _candidate_angle_arrangement(
        (
            np.array([0.0, -1.0, 0.0]),
            np.array([0.0, -np.cos(delta), np.sin(delta)]),
        )
    )
    result = BlockTracer(PythonGeometryBackend(tolerances()))._candidate_result(
        uses[0],
        desired_edge,
        list(uses[1:]),
        arrangement,
        tolerances().angle_rad,
    )
    assert result.status == OperationStatus.UNCERTAIN


def test_face_use_key_is_loop_rotation_and_orientation_canonical() -> None:
    _working, arrangement = make_square_arrangement()
    edge_by_id = {
        edge.edge_id: edge
        for edge in arrangement.network.edges
    }
    face = arrangement.faces[0]
    original_key = BlockTracer._face_use_key(
        FaceUse(FaceUseId(0), face.face_id, 1),
        arrangement,
        1e-10,
        use_quantized=True,
    )

    rotated_face = replace(
        face,
        outer_loop=EdgeLoop(
            face.outer_loop.edge_ids[2:] + face.outer_loop.edge_ids[:2]
        ),
    )
    rotated_arrangement = replace(
        arrangement,
        faces=(rotated_face,),
    )
    rotated_key = BlockTracer._face_use_key(
        FaceUse(FaceUseId(0), face.face_id, 1),
        rotated_arrangement,
        1e-10,
        use_quantized=True,
    )

    reversed_face = replace(
        face,
        outer_loop=EdgeLoop(
            tuple(
                edge_by_id[edge_id].reverse_edge_id
                for edge_id in reversed(face.outer_loop.edge_ids)
            )
        ),
    )
    reversed_arrangement = replace(
        arrangement,
        faces=(reversed_face,),
    )
    reversed_key = BlockTracer._face_use_key(
        FaceUse(FaceUseId(0), face.face_id, -1),
        reversed_arrangement,
        1e-10,
        use_quantized=True,
    )

    assert rotated_key == original_key
    assert reversed_key == original_key


def test_complete_face_use_tie_uses_source_contract() -> None:
    working, arrangement = make_square_arrangement()
    duplicate_face = replace(
        arrangement.faces[0],
        face_id=FaceId(1),
        source=SourceReference(source_ids=("different-square",)),
    )
    duplicate_arrangement = replace(
        arrangement,
        faces=(*arrangement.faces, duplicate_face),
    )
    cleanup = FaceCleanupResult(
        arrangement=duplicate_arrangement,
        active_face_ids=(FaceId(0), FaceId(1)),
        excluded_face_ids=(),
        unresolved_face_ids=(),
    )
    result = BlockTracer(PythonGeometryBackend(tolerances())).trace_shells(
        cleanup,
        working,
        context=None,
    )

    assert result.status == OperationStatus.UNSUPPORTED
    assert any(
        diagnostic.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for diagnostic in result.diagnostics
    )


class ExteriorComplementProbeBackend(PythonGeometryBackend):
    def __init__(self, tolerances, *, force_outside: bool = False) -> None:
        super().__init__(tolerances)
        self.point_checks = 0
        self.force_outside = force_outside

    def point_in_surface(self, point_xyz, surface):
        self.point_checks += 1
        if self.force_outside:
            return OperationResult.ok(-1)
        return super().point_in_surface(point_xyz, surface)


def _trace_t02_face_arrangement(
    tmp_path: Path,
    *,
    backend,
) -> OperationResult[FaceArrangement]:
    config = system_config()
    context = make_context(tmp_path, config=config)
    source = reference_case("T02")
    pipeline = ReconstructionPipeline(backend, BoundingBoxIndex())
    working_result = pipeline.normalization.prepare(
        source,
        config.normalization_policy,
        context,
    )
    assert working_result.is_success and working_result.value is not None
    intersections = pipeline.surface_intersections.build(working_result.value)
    assert intersections.is_success and intersections.value is not None
    traces = pipeline.trace_network.build(
        working_result.value,
        intersections.value,
    )
    assert traces.is_success and traces.value is not None
    vertices = pipeline.vertices.build(
        traces.value,
        working_result.value,
        context,
    )
    assert vertices.is_success and vertices.value is not None
    edges = pipeline.edges.build(traces.value, vertices.value, context)
    assert edges.is_success and edges.value is not None
    active = pipeline.edge_cleanup.build_active_view(edges.value, context)
    assert active.is_success and active.value is not None
    return pipeline.face_tracer.trace(
        active.value,
        working_result.value,
        context,
    )


def test_ut_fac_006_validates_exterior_complement(tmp_path: Path) -> None:
    backend = ExteriorComplementProbeBackend(system_config().tolerances)

    result = _trace_t02_face_arrangement(tmp_path, backend=backend)

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert backend.point_checks > 0


def test_ut_fac_006_rejects_uncontained_exterior_complement(
    tmp_path: Path,
) -> None:
    backend = ExteriorComplementProbeBackend(
        system_config().tolerances,
        force_outside=True,
    )

    result = _trace_t02_face_arrangement(tmp_path, backend=backend)

    assert result.status == OperationStatus.UNSUPPORTED
    assert any(
        diagnostic.code == "UNSUPPORTED_GEOMETRY"
        for diagnostic in result.diagnostics
    )



# ---------------------------------------------------------------------------
# Comprehensive Phase 4 UT coverage (P4-01 .. P4-13)
# ---------------------------------------------------------------------------


def _surface_network(
    points_3d: list[np.ndarray],
    undirected_edges: list[tuple[int, int, tuple[int, ...]]],
    *,
    revision: str = "test",
) -> EdgeNetwork:
    vertices = tuple(
        Vertex(VertexId(i), pt, (), ())
        for i, pt in enumerate(points_3d)
    )
    directed: list[DirectedEdge] = []
    next_eid = 0
    for u, v, sids in undirected_edges:
        fwd = EdgeId(next_eid)
        rev = EdgeId(next_eid + 1)
        next_eid += 2
        surf_ids = tuple(SurfaceId(s) for s in sids)
        directed.append(DirectedEdge(fwd, VertexId(u), VertexId(v), rev, surf_ids))
        directed.append(DirectedEdge(rev, VertexId(v), VertexId(u), fwd, surf_ids))
    return EdgeNetwork(
        vertices=VertexTable(vertices=vertices, model_revision=revision),
        edges=tuple(directed),
        trace_edge_ids={},
        model_revision=revision,
    )


def _xy_working(
    *,
    outer: list[list[float]] | None = None,
    hole_loops: tuple[np.ndarray, ...] = (),
    surface_id: int = 1,
    revision: str = "test",
) -> WorkingModel:
    outer_pts = outer or [[0.0, 0.0], [10.0, 0.0], [10.0, 10.0], [0.0, 10.0]]
    return WorkingModel(
        model_revision=revision,
        surfaces=(
            CuttingSurface(
                surface_id=SurfaceId(surface_id),
                region=PolygonRegion(
                    frame=LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.eye(3)),
                    outer_loop_uv=np.array(outer_pts, dtype=float),
                    hole_loops_uv=hole_loops,
                ),
                source=SourceReference(source_ids=(f"s-{surface_id}",)),
                boundary_roles=frozenset(),
            ),
        ),
        source_model_ref="source",
        change_records=(),
    )


def _closed_box_shell(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    z0: float,
    z1: float,
    *,
    inward: bool = False,
    shell_id: int = 0,
    start_vid: int = 0,
    start_eid: int = 0,
    start_fid: int = 0,
) -> tuple[list[Vertex], list[DirectedEdge], list[FacePatch], Shell]:
    corners = [
        np.array([x0, y0, z0]),  # 0
        np.array([x1, y0, z0]),  # 1
        np.array([x1, y1, z0]),  # 2
        np.array([x0, y1, z0]),  # 3
        np.array([x0, y0, z1]),  # 4
        np.array([x1, y0, z1]),  # 5
        np.array([x1, y1, z1]),  # 6
        np.array([x0, y1, z1]),  # 7
    ]
    vertices = [
        Vertex(VertexId(start_vid + idx), pt, (), ())
        for idx, pt in enumerate(corners)
    ]
    edge_pairs: list[tuple[int, int]] = []
    directed_edges: list[DirectedEdge] = []
    pair_to_fwd: dict[tuple[int, int], EdgeId] = {}
    pair_to_rev: dict[tuple[int, int], EdgeId] = {}

    def _get_directed(u: int, v: int) -> EdgeId:
        if u < v:
            key = (u, v)
            if key not in pair_to_fwd:
                fwd = EdgeId(start_eid + len(directed_edges))
                rev = EdgeId(start_eid + len(directed_edges) + 1)
                pair_to_fwd[key] = fwd
                pair_to_rev[key] = rev
                directed_edges.append(
                    DirectedEdge(fwd, VertexId(start_vid + u), VertexId(start_vid + v), rev, ())
                )
                directed_edges.append(
                    DirectedEdge(rev, VertexId(start_vid + v), VertexId(start_vid + u), fwd, ())
                )
                edge_pairs.append(key)
            return pair_to_fwd[key]
        key = (v, u)
        _get_directed(v, u)
        return pair_to_rev[key]

    # Outward-CCW corner quads
    quads = (
        (0, 3, 2, 1),  # z=z0 bottom (-z normal)
        (4, 5, 6, 7),  # z=z1 top (+z normal)
        (0, 1, 5, 4),  # y=y0 front (-y normal)
        (2, 3, 7, 6),  # y=y1 back (+y normal)
        (3, 0, 4, 7),  # x=x0 left (-x normal)
        (1, 2, 6, 5),  # x=x1 right (+x normal)
    )
    faces: list[FacePatch] = []
    face_uses: list[FaceUse] = []
    orient = -1 if inward else 1
    for q_idx, quad in enumerate(quads):
        loop = tuple(_get_directed(quad[i], quad[(i + 1) % 4]) for i in range(4))
        fid = FaceId(start_fid + q_idx)
        faces.append(
            FacePatch(
                fid,
                (),
                EdgeLoop(loop),
                (),
                SourceReference(source_ids=(f"box-{shell_id}",)),
            )
        )
        face_uses.append(FaceUse(FaceUseId(start_fid + q_idx), fid, orient))
    shell = Shell(ShellId(shell_id), tuple(face_uses))
    return vertices, directed_edges, faces, shell


def test_ut_cln_001_002_003_edge_cleanup_pruning_and_isolation() -> None:
    # Closed triangle (0-1-2) with 2-step dangling tail (2-3-4) on surface 1,
    # and an open chain (0-1-3) on surface 2 (UT-CLN-001, UT-CLN-002, UT-CLN-003).
    network = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),
            np.array([1.0, 0.0, 0.0]),
            np.array([0.5, 1.0, 0.0]),
            np.array([2.0, 1.0, 0.0]),
            np.array([3.0, 1.0, 0.0]),
        ],
        [
            (0, 1, (1, 2)),
            (1, 2, (1,)),
            (2, 0, (1,)),
            (2, 3, (1,)),
            (3, 4, (1,)),
            (1, 3, (2,)),
        ],
    )
    res = EdgeCleanupService().build_active_view(network)
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None

    # Surface 1 keeps the 3 undirected edges of triangle 0-1-2 (= 6 directed) and excludes 2-3, 3-4 (= 4 directed)
    assert len(res.value.active_edge_ids_by_surface[SurfaceId(1)]) == 6
    assert len(res.value.excluded_edge_ids_by_surface[SurfaceId(1)]) == 4
    # Surface 2 open chain collapses completely without disturbing Surface 1's active edge (0,1)
    assert res.value.active_edge_ids_by_surface[SurfaceId(2)] == ()
    assert len(res.value.excluded_edge_ids_by_surface[SurfaceId(2)]) == 4


def test_ut_fac_001_002_003_triangle_concave_and_early_vertex_revisit() -> None:
    backend = PythonGeometryBackend(tolerances())
    working = _xy_working(outer=[[-1.0, -1.0], [5.0, -1.0], [5.0, 5.0], [-1.0, 5.0]])

    # UT-FAC-001: Triangle + Square simultaneously on same surface, both positive (CCW) area
    tri_sq_net = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),
            np.array([1.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0]),
            np.array([2.0, 0.0, 0.0]),
            np.array([3.0, 0.0, 0.0]),
            np.array([3.0, 1.0, 0.0]),
            np.array([2.0, 1.0, 0.0]),
        ],
        [
            (0, 1, (1,)),
            (1, 2, (1,)),
            (2, 0, (1,)),
            (3, 4, (1,)),
            (4, 5, (1,)),
            (5, 6, (1,)),
            (6, 3, (1,)),
        ],
    )
    tri_view = EdgeCleanupService().build_active_view(tri_sq_net).value
    assert tri_view is not None
    tri_res = FaceTracer(backend).trace(tri_view, working)
    assert tri_res.status == OperationStatus.SUCCESS
    assert tri_res.value is not None
    assert sorted(len(f.outer_loop.edge_ids) for f in tri_res.value.faces) == [3, 4]
    verts_xyz = {int(v.vertex_id): v.xyz for v in tri_sq_net.vertices.vertices}
    edges_map = {e.edge_id: e for e in tri_sq_net.edges}
    for face in tri_res.value.faces:
        pts = np.array([verts_xyz[int(edges_map[eid].start_vertex_id)][:2] for eid in face.outer_loop.edge_ids])
        signed = 0.5 * float(np.sum(pts[:, 0] * np.roll(pts[:, 1], -1) - np.roll(pts[:, 0], -1) * pts[:, 1]))
        assert signed > 0.0

    # UT-FAC-002: Concave L-shaped simple polygon
    l_net = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),
            np.array([2.0, 0.0, 0.0]),
            np.array([2.0, 1.0, 0.0]),
            np.array([1.0, 1.0, 0.0]),
            np.array([1.0, 2.0, 0.0]),
            np.array([0.0, 2.0, 0.0]),
        ],
        [
            (0, 1, (1,)),
            (1, 2, (1,)),
            (2, 3, (1,)),
            (3, 4, (1,)),
            (4, 5, (1,)),
            (5, 0, (1,)),
        ],
    )
    l_view = EdgeCleanupService().build_active_view(l_net).value
    assert l_view is not None
    l_res = FaceTracer(backend).trace(l_view, working)
    assert l_res.status == OperationStatus.SUCCESS
    assert l_res.value is not None
    assert len(l_res.value.faces) == 1
    assert len(l_res.value.faces[0].outer_loop.edge_ids) == 6

    # UT-FAC-003: Early vertex revisit without edge revisit (square [0,2]^2 with inscribed diamond)
    # Every midpoint vertex (1,0), (2,1), (1,2), (0,1) has degree 4; vertex-only closure would cut short.
    diamond_working = _xy_working(outer=[[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0]])
    diamond_net = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),  # 0
            np.array([1.0, 0.0, 0.0]),  # 1
            np.array([2.0, 0.0, 0.0]),  # 2
            np.array([2.0, 1.0, 0.0]),  # 3
            np.array([2.0, 2.0, 0.0]),  # 4
            np.array([1.0, 2.0, 0.0]),  # 5
            np.array([0.0, 2.0, 0.0]),  # 6
            np.array([0.0, 1.0, 0.0]),  # 7
        ],
        [
            (0, 1, (1,)),
            (1, 2, (1,)),
            (2, 3, (1,)),
            (3, 4, (1,)),
            (4, 5, (1,)),
            (5, 6, (1,)),
            (6, 7, (1,)),
            (7, 0, (1,)),
            (1, 3, (1,)),
            (3, 5, (1,)),
            (5, 7, (1,)),
            (7, 1, (1,)),
        ],
    )
    bt_view = EdgeCleanupService().build_active_view(diamond_net).value
    assert bt_view is not None
    bt_res = FaceTracer(backend).trace(bt_view, diamond_working)
    assert bt_res.status == OperationStatus.SUCCESS
    assert bt_res.value is not None
    edge_counts = sorted(len(f.outer_loop.edge_ids) for f in bt_res.value.faces)
    assert edge_counts == [3, 3, 3, 3, 4]


def test_ut_fac_004_005_006_rejects_hole_self_intersection_and_bridge() -> None:
    backend = PythonGeometryBackend(tolerances())

    # UT-FAC-004a: SurfaceRegion itself has hole_loops_uv -> UNSUPPORTED even when edges form clean square
    hole_working = _xy_working(
        hole_loops=(np.array([[2.0, 2.0], [4.0, 2.0], [3.0, 4.0]], dtype=float),),
    )
    sq_net = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),
            np.array([10.0, 0.0, 0.0]),
            np.array([10.0, 10.0, 0.0]),
            np.array([0.0, 10.0, 0.0]),
        ],
        [(0, 1, (1,)), (1, 2, (1,)), (2, 3, (1,)), (3, 0, (1,))],
    )
    sq_view = EdgeCleanupService().build_active_view(sq_net).value
    assert sq_view is not None
    res_hole_region = FaceTracer(backend).trace(sq_view, hole_working)
    assert res_hole_region.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in res_hole_region.diagnostics)

    # UT-FAC-004b (P4-01 counterexample): Disconnected inner square hole inside outer square -> UNSUPPORTED
    working = _xy_working()
    nested_net = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),
            np.array([10.0, 0.0, 0.0]),
            np.array([10.0, 10.0, 0.0]),
            np.array([0.0, 10.0, 0.0]),
            np.array([2.0, 2.0, 0.0]),
            np.array([6.0, 2.0, 0.0]),
            np.array([6.0, 6.0, 0.0]),
            np.array([2.0, 6.0, 0.0]),
        ],
        [
            (0, 1, (1,)),
            (1, 2, (1,)),
            (2, 3, (1,)),
            (3, 0, (1,)),
            (4, 5, (1,)),
            (5, 6, (1,)),
            (6, 7, (1,)),
            (7, 4, (1,)),
        ],
    )
    nested_view = EdgeCleanupService().build_active_view(nested_net).value
    assert nested_view is not None
    res_nested = FaceTracer(backend).trace(nested_view, working)
    assert res_nested.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in res_nested.diagnostics)

    # UT-FAC-004c: Slit/bridge connecting outer and inner square -> UNSUPPORTED
    bridge_net = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),
            np.array([10.0, 0.0, 0.0]),
            np.array([10.0, 10.0, 0.0]),
            np.array([0.0, 10.0, 0.0]),
            np.array([2.0, 2.0, 0.0]),
            np.array([6.0, 2.0, 0.0]),
            np.array([6.0, 6.0, 0.0]),
            np.array([2.0, 6.0, 0.0]),
        ],
        [
            (0, 1, (1,)),
            (1, 2, (1,)),
            (2, 3, (1,)),
            (3, 0, (1,)),
            (0, 4, (1,)),
            (4, 5, (1,)),
            (5, 6, (1,)),
            (6, 7, (1,)),
            (7, 4, (1,)),
        ],
    )
    bridge_view = EdgeCleanupService().build_active_view(bridge_net).value
    assert bridge_view is not None
    res_bridge = FaceTracer(backend).trace(bridge_view, working)
    assert res_bridge.status == OperationStatus.UNSUPPORTED

    # UT-FAC-005 (P4-04 counterexample): Asymmetric self-intersecting bowtie quad -> FAILED(FACE_TRACE_FAILED)
    bowtie_net = _surface_network(
        [
            np.array([0.0, 0.0, 0.0]),
            np.array([2.0, 2.0, 0.0]),
            np.array([2.0, 0.0, 0.0]),
            np.array([0.0, 1.0, 0.0]),
        ],
        [(0, 1, (1,)), (1, 2, (1,)), (2, 3, (1,)), (3, 0, (1,))],
    )
    bowtie_view = EdgeCleanupService().build_active_view(bowtie_net).value
    assert bowtie_view is not None
    res_bowtie = FaceTracer(backend).trace(bowtie_view, working)
    assert res_bowtie.status == OperationStatus.FAILED
    assert any(d.code == "FACE_TRACE_FAILED" for d in res_bowtie.diagnostics)


def test_ut_fcl_002_chained_face_cleanup_and_unknown_edge_rejection() -> None:
    working, arrangement = make_tetrahedron_system_inputs()
    del working
    # Append an isolated extra edge & two chained isolated faces attached to tetrahedron
    extra_v = Vertex(VertexId(4), np.array([2.0, 0.0, 0.0]), (), ())
    extra_e1_f = EdgeId(12)
    extra_e1_r = EdgeId(13)
    extra_e2_f = EdgeId(14)
    extra_e2_r = EdgeId(15)
    extra_edges = (
        DirectedEdge(extra_e1_f, VertexId(1), VertexId(4), extra_e1_r, ()),
        DirectedEdge(extra_e1_r, VertexId(4), VertexId(1), extra_e1_f, ()),
        DirectedEdge(extra_e2_f, VertexId(4), VertexId(0), extra_e2_r, ()),
        DirectedEdge(extra_e2_r, VertexId(0), VertexId(4), extra_e2_f, ()),
    )
    isolated_face = FacePatch(
        face_id=FaceId(4),
        support_surface_ids=(SurfaceId(4),),
        outer_loop=EdgeLoop((EdgeId(0), extra_e1_f, extra_e2_f)),
        inner_loops=(),
        source=SourceReference(source_ids=("dangling",)),
    )
    extended = replace(
        arrangement,
        network=replace(
            arrangement.network,
            vertices=VertexTable((*arrangement.network.vertices.vertices, extra_v), "tetra"),
            edges=(*arrangement.network.edges, *extra_edges),
        ),
        faces=(*arrangement.faces, isolated_face),
    )
    res = FaceCleanupService().classify(extended)
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    assert res.value.active_face_ids == (FaceId(0), FaceId(1), FaceId(2), FaceId(3))
    assert res.value.excluded_face_ids == (FaceId(4),)

    # P4-10: Face referencing unknown EdgeId must return FAILED (INVALID_EDGE_INCIDENCE)
    bad_face = FacePatch(
        face_id=FaceId(5),
        support_surface_ids=(SurfaceId(5),),
        outer_loop=EdgeLoop((EdgeId(999), EdgeId(998), EdgeId(997))),
        inner_loops=(),
        source=SourceReference(source_ids=("bad",)),
    )
    bad_arr = replace(arrangement, faces=(*arrangement.faces, bad_face))
    bad_res = FaceCleanupService().classify(bad_arr)
    assert bad_res.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_EDGE_INCIDENCE" for d in bad_res.diagnostics)


def test_ut_bkt_001_002_003_edge_cancellation_bucket_contracts() -> None:
    _working, arrangement = make_tetrahedron_system_inputs()
    bucket = EdgeCancellationBucket(arrangement.network)

    # UT-BKT-001: 4 tetrahedron faces cancel to empty and record sources
    for face_idx in range(4):
        res = bucket.add_face_use(
            FaceUse(FaceUseId(face_idx), FaceId(face_idx), 1),
            arrangement,
        )
        assert res.status == OperationStatus.SUCCESS
    assert bucket.is_empty()
    assert len(bucket.sources(EdgeId(0))) == 2

    # UT-BKT-002: duplicate FaceUse or same-direction reuse fails cleanly
    same_dir_bucket = EdgeCancellationBucket(arrangement.network)
    assert (
        same_dir_bucket.add_face_use(FaceUse(FaceUseId(0), FaceId(0), 1), arrangement).status
        == OperationStatus.SUCCESS
    )
    dup_res = same_dir_bucket.add_face_use(
        FaceUse(FaceUseId(1), FaceId(0), 1),
        arrangement,
    )
    assert dup_res.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_EDGE_INCIDENCE" for d in dup_res.diagnostics)

    # UT-BKT-002b: two different faces sharing EdgeId(0) in SAME direction -> FAILED
    shared_dir_bucket = EdgeCancellationBucket(arrangement.network)
    # Face 2 has EdgeId(0) in +1; Face 0 uses reverse EdgeId(6) -> EdgeId(0)'s base edge in -1 with orientation=-1
    assert (
        shared_dir_bucket.add_face_use(FaceUse(FaceUseId(0), FaceId(2), 1), arrangement).status
        == OperationStatus.SUCCESS
    )
    res_same = shared_dir_bucket.add_face_use(
        FaceUse(FaceUseId(1), FaceId(0), -1),
        arrangement,
    )
    assert res_same.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_EDGE_INCIDENCE" for d in res_same.diagnostics)

    # UT-BKT-003 (P4-02 counterexample): 3rd/4th non-manifold use (+1, -1, +1) -> UNSUPPORTED
    _, _, faces, _ = _closed_box_shell(0.0, 1.0, 0.0, 1.0, 0.0, 1.0)
    # Build two faces that BOTH cancel EdgeId(0) along EdgeId(0) (+1, -1) and add a 3rd wing on +1
    wing_arr = replace(
        arrangement,
        faces=(
            *arrangement.faces,
            replace(arrangement.faces[2], face_id=FaceId(4)),
        ),
    )
    nm_bucket = EdgeCancellationBucket(wing_arr.network)
    assert nm_bucket.add_face_use(FaceUse(FaceUseId(0), FaceId(0), 1), wing_arr).is_success
    assert nm_bucket.add_face_use(FaceUse(FaceUseId(1), FaceId(2), 1), wing_arr).is_success
    nm_res = nm_bucket.add_face_use(FaceUse(FaceUseId(2), FaceId(4), 1), wing_arr)
    assert nm_res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_MULTI_SURFACE_EVENT" for d in nm_res.diagnostics)
    del faces


def test_ut_blk_001_003_004_005_wedge_ties_and_degenerate_keys() -> None:
    backend = PythonGeometryBackend(tolerances())
    tracer = BlockTracer(backend)

    # UT-BLK-001: Convex (pi/2) vs Concave (3pi/2) wedge selection order
    arrangement_wedge, uses, desired_edge = _candidate_angle_arrangement(
        (
            np.array([0.0, 1.0, 0.0]),   # candidate 1 -> concave 3pi/2
            np.array([0.0, -1.0, 0.0]),  # candidate 2 -> convex pi/2 (must win!)
        )
    )
    res_wedge = tracer._candidate_result(
        uses[0],
        desired_edge,
        list(uses[1:]),
        arrangement_wedge,
        tolerances().angle_rad,
    )
    assert res_wedge.status == OperationStatus.SUCCESS
    assert res_wedge.value == uses[2]

    # UT-BLK-004b: Coplanar zero-angle -> UNSUPPORTED (UNSUPPORTED_COPLANAR_OVERLAP)
    arr_coplanar, uses_cop, edge_cop = _candidate_angle_arrangement(
        (np.array([0.0, 0.0, 1.0]),)
    )
    res_cop = tracer._candidate_result(
        uses_cop[0],
        edge_cop,
        list(uses_cop[1:]),
        arr_coplanar,
        tolerances().angle_rad,
    )
    assert res_cop.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_COPLANAR_OVERLAP" for d in res_cop.diagnostics)

    # UT-BLK-004c (P4-06 counterexample!): Tiny acute wedge delta = 5e-13 rad (< 1e-2*angle_rad!)
    # With distinct support surfaces, MUST be UNCERTAIN (not UNSUPPORTED_COPLANAR_OVERLAP!)
    delta = 5e-13
    arr_tiny, uses_tiny, edge_tiny = _candidate_angle_arrangement(
        (np.array([0.0, math.sin(delta), math.cos(delta)]),)
    )
    arr_tiny = replace(
        arr_tiny,
        faces=(
            replace(arr_tiny.faces[0], support_surface_ids=(SurfaceId(10),)),
            replace(arr_tiny.faces[1], support_surface_ids=(SurfaceId(11),)),
        ),
    )
    res_tiny = tracer._candidate_result(
        uses_tiny[0],
        edge_tiny,
        list(uses_tiny[1:]),
        arr_tiny,
        tolerances().angle_rad,
    )
    assert res_tiny.status == OperationStatus.UNCERTAIN
    assert any(d.code == "UNCERTAIN_GEOMETRIC_PREDICATE" for d in res_tiny.diagnostics)

    # UT-BLK-004a: Slit/dead-end face cannot self-reverse onto its own opposite FaceUse -> BLOCK_TRACE_STALLED
    slit_working, slit_arr = make_square_arrangement()
    slit_res = tracer.trace_shells(
        FaceCleanupResult(slit_arr, (FaceId(0),), (), ()),
        slit_working,
        context=None,
    )
    assert slit_res.status == OperationStatus.FAILED
    assert any(d.code == "BLOCK_TRACE_STALLED" for d in slit_res.diagnostics)

    # UT-BLK-005c: same-source duplicate FaceUse tie -> FAILED (INVALID_EDGE_INCIDENCE)
    working_sq, arr_sq = make_square_arrangement()
    dup_same_source = replace(
        arr_sq,
        faces=(arr_sq.faces[0], replace(arr_sq.faces[0], face_id=FaceId(1))),
    )
    res_dup_src = tracer.trace_shells(
        FaceCleanupResult(dup_same_source, (FaceId(0), FaceId(1)), (), ()),
        working_sq,
        context=None,
    )
    assert res_dup_src.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_EDGE_INCIDENCE" for d in res_dup_src.diagnostics)


def test_ut_blk_003_resource_limit_and_p4_08_cancellation(tmp_path: Path) -> None:
    backend = PythonGeometryBackend(tolerances())
    working_tetra, arrangement_tetra = make_tetrahedron_system_inputs()
    cleanup_tetra = FaceCleanupService().classify(arrangement_tetra).value
    assert cleanup_tetra is not None

    limit_cfg = replace(system_config(), maximum_trace_steps=2)
    limit_ctx = make_context(tmp_path / "limit_run", config=limit_cfg)
    limit_res = BlockTracer(backend).trace_shells(cleanup_tetra, working_tetra, limit_ctx)
    assert limit_res.status == OperationStatus.RESOURCE_LIMIT
    assert any(d.code == "BLOCK_TRACE_STALLED" for d in limit_res.diagnostics)

    # Cancellation token respected across Wave 4 services (P4-08)
    cancel_ctx = make_context(tmp_path / "cancel_run", config=system_config())
    cancel_ctx.cancellation.cancel()
    assert (
        EdgeCleanupService().build_active_view(arrangement_tetra.network, cancel_ctx).status
        == OperationStatus.CANCELLED
    )
    assert (
        FaceTracer(backend).trace(
            SurfaceEdgeView(arrangement_tetra.network, {}, {}),
            working_tetra,
            cancel_ctx,
        ).status
        == OperationStatus.CANCELLED
    )
    assert (
        FaceCleanupService().classify(arrangement_tetra, cancel_ctx).status
        == OperationStatus.CANCELLED
    )
    assert (
        BlockTracer(backend).trace_shells(cleanup_tetra, working_tetra, cancel_ctx).status
        == OperationStatus.CANCELLED
    )
    assert (
        ShellGrouper(backend).group((), arrangement_tetra, working_tetra, cancel_ctx).status
        == OperationStatus.CANCELLED
    )


def test_ut_shl_002_and_003_concave_prism_and_negative_cavity_shell() -> None:
    backend = PythonGeometryBackend(tolerances())
    grouper = ShellGrouper(backend)

    # UT-SHL-002 (P4-07): Concave L-shaped prism where vertex mean lies OUTSIDE the shell
    # Base footprint: L-shape [0,4]x[0,4] minus [1,4]x[1,4], extruded z in [0, 2]
    l_pts = [
        (0.0, 0.0),
        (4.0, 0.0),
        (4.0, 1.0),
        (1.0, 1.0),
        (1.0, 4.0),
        (0.0, 4.0),
    ]
    verts: list[Vertex] = []
    for z in (0.0, 2.0):
        for x, y in l_pts:
            verts.append(Vertex(VertexId(len(verts)), np.array([x, y, z]), (), ()))
    edges: list[DirectedEdge] = []
    pair_fwd: dict[tuple[int, int], EdgeId] = {}
    pair_rev: dict[tuple[int, int], EdgeId] = {}

    def _edir(u: int, v: int) -> EdgeId:
        if u < v:
            key = (u, v)
            if key not in pair_fwd:
                fwd = EdgeId(len(edges))
                rev = EdgeId(len(edges) + 1)
                pair_fwd[key] = fwd
                pair_rev[key] = rev
                edges.append(DirectedEdge(fwd, VertexId(u), VertexId(v), rev, ()))
                edges.append(DirectedEdge(rev, VertexId(v), VertexId(u), fwd, ()))
            return pair_fwd[key]
        _edir(v, u)
        return pair_rev[(v, u)]

    # Bottom CCW looking from outside (-z): reversed ring (0,5,4,3,2,1)
    face_loops: list[tuple[int, ...]] = [
        (0, 5, 4, 3, 2, 1),
        (6, 7, 8, 9, 10, 11),
    ]
    for i in range(6):
        ni = (i + 1) % 6
        face_loops.append((i, ni, 6 + ni, 6 + i))

    l_faces = tuple(
        FacePatch(
            FaceId(idx),
            (),
            EdgeLoop(tuple(_edir(ring[k], ring[(k + 1) % len(ring)]) for k in range(len(ring)))),
            (),
            SourceReference(("l-prism",)),
        )
        for idx, ring in enumerate(face_loops)
    )
    l_shell = Shell(
        ShellId(0),
        tuple(FaceUse(FaceUseId(idx), FaceId(idx), 1) for idx in range(len(l_faces))),
    )
    l_arr = FaceArrangement(
        EdgeNetwork(VertexTable(tuple(verts), "l"), tuple(edges), {}, "l"),
        l_faces,
        "l",
    )
    l_work = WorkingModel("l", (), "source", ())
    l_res = grouper.group((l_shell,), l_arr, l_work)
    assert l_res.status == OperationStatus.SUCCESS
    assert l_res.value is not None
    # Area of L = 4*1 + 1*3 = 7; height = 2 -> Volume = 14
    assert np.isclose(l_res.value.signed_volume_m3_by_shell[ShellId(0)], 14.0)
    l_pt = l_res.value.interior_point_xyz_by_shell[ShellId(0)]
    pt_check = backend.point_in_block(
        l_pt,
        BlockCandidate(BlockId(0), ShellId(0), ()),
        CandidateBlockSystem(l_arr, (l_shell,), (BlockCandidate(BlockId(0), ShellId(0), ()),), "l"),
    )
    assert pt_check.status == OperationStatus.SUCCESS
    assert pt_check.value == 1

    # UT-SHL-003 (P4-03 counterexample): Outer box [0,10]^3 (+1000) containing negative-volume cavity [3,7]^3 (-64)
    ov, oe, of, outer_shell = _closed_box_shell(0.0, 10.0, 0.0, 10.0, 0.0, 10.0, inward=False, shell_id=0)
    iv, ie, inf, inner_shell = _closed_box_shell(
        3.0,
        7.0,
        3.0,
        7.0,
        3.0,
        7.0,
        inward=True,
        shell_id=1,
        start_vid=len(ov),
        start_eid=len(oe),
        start_fid=len(of),
    )
    cav_arr = FaceArrangement(
        EdgeNetwork(VertexTable(tuple(ov + iv), "cav"), tuple(oe + ie), {}, "cav"),
        tuple(of + inf),
        "cav",
    )
    cav_res = grouper.group(
        (outer_shell, inner_shell),
        cav_arr,
        WorkingModel("cav", (), "source", ()),
    )
    assert cav_res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_MULTIPLE_SHELLS" for d in cav_res.diagnostics)

    # RegionClassifier (P4-11): contiguous BlockId starting from 0 when a negative exterior shell comes first
    ext_shell = Shell(
        ShellId(0),
        tuple(FaceUse(fu.face_use_id, fu.face_id, -1) for fu in outer_shell.face_uses),
    )
    pos_shell = Shell(ShellId(1), outer_shell.face_uses)
    fake_grouping = ShellGroupingResult(
        shells=(ext_shell, pos_shell),
        signed_volume_m3_by_shell={ShellId(0): -1000.0, ShellId(1): 1000.0},
        contained_shell_ids_by_shell={ShellId(0): (), ShellId(1): ()},
        interior_point_xyz_by_shell={
            ShellId(0): np.array([5.0, 5.0, 5.0]),
            ShellId(1): np.array([5.0, 5.0, 5.0]),
        },
        model_revision="cav",
    )
    single_box_arr = FaceArrangement(
        EdgeNetwork(VertexTable(tuple(ov), "cav"), tuple(oe), {}, "cav"),
        tuple(of),
        "cav",
    )
    cls_res = RegionClassifier(backend).classify(
        fake_grouping,
        single_box_arr,
        WorkingModel("cav", (), "source", ()),
    )
    assert cls_res.status == OperationStatus.SUCCESS
    assert cls_res.value is not None
    assert cls_res.value.blocks[0].block_id == BlockId(0)
