from pathlib import Path

from dataclasses import replace

import numpy as np
import pytest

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
    assert grouping.status in (
        OperationStatus.SUCCESS,
        OperationStatus.UNCERTAIN,
        OperationStatus.UNSUPPORTED,
    )

    if grouping.status == OperationStatus.SUCCESS:
        classification = RegionClassifier(backend).classify(
            grouping.value,
            arrangement,
            working,
            context=None,
        )
        assert classification.status == OperationStatus.SUCCESS
        assert classification.value is not None
        assert len(classification.value.blocks) == 1


def test_tetrahedron_block_trace_grouping_and_classification() -> None:
    working, arrangement = make_tetrahedron_system_inputs()
    face_cleanup = FaceCleanupService().classify(arrangement)
    assert face_cleanup.status == OperationStatus.SUCCESS
    assert face_cleanup.value is not None
    assert face_cleanup.value.active_face_ids == tuple(
        face.face_id for face in arrangement.faces
    )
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
