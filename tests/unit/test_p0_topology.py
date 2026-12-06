import numpy as np

from rockblocks.application.config import ToleranceConfig
from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    Shell,
)
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.ids import (
    BlockId,
    EdgeId,
    FaceId,
    FaceUseId,
    ShellId,
)
from rockblocks.domain.intersections import (
    IntersectionEvent,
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
    VertexTable,
)
from rockblocks.domain.working import WorkingModel
from rockblocks.domain.ids import SurfaceId, TraceId
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.normalization.service import NormalizationService
from rockblocks.topology.vertices import VertexRegistry
from rockblocks.topology.edges import EdgeNetworkBuilder
from rockblocks.topology.interfaces import InterfaceBuilder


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


def working_model() -> WorkingModel:
    return WorkingModel(
        model_revision="test",
        surfaces=(),
        source_model_ref="source",
        change_records=(),
    )


def test_vertex_registry_merges_exact_shared_events() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(
        backend=backend,
        normalization=NormalizationService(backend),
    )
    network = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(1),),
            ),
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
                incident_trace_ids=(TraceId(2),),
            ),
        ),
        model_revision="test",
    )

    result = registry.build(network, working_model())

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value.vertices) == 1
    assert set(result.value.vertices[0].incident_trace_ids) == {1, 2}
    np.testing.assert_allclose(
        result.value.vertices[0].xyz,
        np.array([0.25, 0.5, 0.75]),
    )


def test_vertex_registry_rejects_nearby_different_sources() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(
        backend=backend,
        normalization=NormalizationService(backend),
    )
    network = TraceNetwork(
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

    result = registry.build(network, working_model())

    assert result.status == OperationStatus.UNSUPPORTED


def test_vertex_registry_rejects_single_four_surface_event() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(
        backend=backend,
        normalization=NormalizationService(backend),
    )
    network = TraceNetwork(
        traces=(),
        events=(
            IntersectionEvent(
                xyz=np.array([0.25, 0.5, 0.75]),
                incident_surface_ids=tuple(
                    SurfaceId(index)
                    for index in range(1, 5)
                ),
                incident_trace_ids=(TraceId(1), TraceId(2)),
            ),
        ),
        model_revision="test",
    )

    result = registry.build(network, working_model())

    assert result.status == OperationStatus.UNSUPPORTED
    assert any(
        diagnostic.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for diagnostic in result.diagnostics
    )


def test_vertex_registry_rejects_merging_to_four_surface_event() -> None:
    backend = PythonGeometryBackend(tolerances())
    registry = VertexRegistry(
        backend=backend,
        normalization=NormalizationService(backend),
    )
    network = TraceNetwork(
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

    result = registry.build(network, working_model())

    assert result.status == OperationStatus.UNSUPPORTED
    assert any(
        diagnostic.code == "UNSUPPORTED_MULTI_SURFACE_EVENT"
        for diagnostic in result.diagnostics
    )


def test_edge_network_reverse_pairs_and_duplicate_trace_pair() -> None:
    backend = PythonGeometryBackend(tolerances())
    builder = EdgeNetworkBuilder()
    network = TraceNetwork(
        traces=(
            type(
                "Trace",
                (),
                {
                    "trace_id": TraceId(1),
                    "start_xyz": np.array([0.0, 0.0, 0.0]),
                    "end_xyz": np.array([1.0, 0.0, 0.0]),
                    "surface_ids": (SurfaceId(1), SurfaceId(2)),
                },
            )(),
            type(
                "Trace",
                (),
                {
                    "trace_id": TraceId(2),
                    "start_xyz": np.array([0.0, 0.0, 0.0]),
                    "end_xyz": np.array([1.0, 0.0, 0.0]),
                    "surface_ids": (SurfaceId(1), SurfaceId(2)),
                },
            )(),
        ),
        events=(),
        model_revision="test",
    )
    vertices = VertexTable(
        vertices=(
            type(
                "Vertex",
                (),
                {
                    "vertex_id": 0,
                    "xyz": np.array([0.0, 0.0, 0.0]),
                },
            )(),
            type(
                "Vertex",
                (),
                {
                    "vertex_id": 1,
                    "xyz": np.array([1.0, 0.0, 0.0]),
                },
            )(),
        ),
        model_revision="test",
    )

    result = builder.build(network, vertices)

    assert result.status == OperationStatus.UNSUPPORTED


def test_edge_network_builds_reverse_edge_pair() -> None:
    backend = PythonGeometryBackend(tolerances())
    builder = EdgeNetworkBuilder()
    network = TraceNetwork(
        traces=(
            type(
                "Trace",
                (),
                {
                    "trace_id": TraceId(1),
                    "start_xyz": np.array([0.0, 0.0, 0.0]),
                    "end_xyz": np.array([1.0, 0.0, 0.0]),
                    "surface_ids": (SurfaceId(1), SurfaceId(2)),
                },
            )(),
        ),
        events=(),
        model_revision="test",
    )
    vertices = VertexTable(
        vertices=(
            type(
                "Vertex",
                (),
                {
                    "vertex_id": 0,
                    "xyz": np.array([0.0, 0.0, 0.0]),
                },
            )(),
            type(
                "Vertex",
                (),
                {
                    "vertex_id": 1,
                    "xyz": np.array([1.0, 0.0, 0.0]),
                },
            )(),
        ),
        model_revision="test",
    )

    result = builder.build(network, vertices)

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value.edges) == 2
    forward = result.value.edges[0]
    reverse = result.value.edges[1]
    assert reverse.start_vertex_id == forward.end_vertex_id
    assert reverse.end_vertex_id == forward.start_vertex_id
    assert reverse.reverse_edge_id == forward.edge_id
    assert forward.reverse_edge_id == reverse.edge_id


def test_interface_builder_builds_shared_and_external_interfaces() -> None:
    source = SourceReference(source_ids=("joint-1",))
    face_0 = FacePatch(
        face_id=FaceId(0),
        support_surface_ids=(SurfaceId(1),),
        outer_loop=EdgeLoop(edge_ids=(EdgeId(0), EdgeId(1))),
        inner_loops=(),
        source=source,
    )
    arrangement = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(vertices=(), model_revision="test"),
            edges=(),
            trace_edge_ids={},
            model_revision="test",
        ),
        faces=(face_0,),
        model_revision="test",
    )
    shell_a = Shell(
        shell_id=ShellId(1),
        face_uses=(FaceUse(FaceUseId(1), FaceId(0), 1),),
    )
    shell_b = Shell(
        shell_id=ShellId(2),
        face_uses=(FaceUse(FaceUseId(2), FaceId(0), -1),),
    )
    system = CandidateBlockSystem(
        arrangement=arrangement,
        shells=(shell_a, shell_b),
        blocks=(
            BlockCandidate(BlockId(1), ShellId(1), ()),
            BlockCandidate(BlockId(2), ShellId(2), ()),
        ),
        model_revision="test",
    )

    builder = InterfaceBuilder()
    result = builder.build(system, working_model())

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value) == 1
    interface = result.value[0]
    assert interface.side_a.block_id == BlockId(1)
    assert interface.side_b.block_id == BlockId(2)
