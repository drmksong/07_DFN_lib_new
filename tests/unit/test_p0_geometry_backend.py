import math
from dataclasses import replace

import numpy as np
import pytest

pytestmark = [pytest.mark.unit, pytest.mark.p0]

from rockblocks.domain.blocks import (
    BlockCandidate,
    CandidateBlockSystem,
    Shell,
)
from rockblocks.domain.enums import OperationStatus, PlaneRelation
from rockblocks.domain.geometry import (
    LocalFrame,
    Plane,
    PolygonRegion,
)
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
    Vertex,
    VertexTable,
)
from rockblocks.domain.working import CuttingSurface
from rockblocks.geometry.backend.native_backend import NativeGeometryBackend
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry.spatial_index import BoundingBox, BoundingBoxIndex
from rockblocks.intersections.surface_pairs import SurfaceIntersectionService
from rockblocks.intersections.trace_network import TraceNetworkBuilder
from rockblocks.application.config import (
    Capabilities,
    ToleranceConfig,
    RunConfig,
)
from rockblocks.domain.verification import VerificationProfile
from rockblocks.domain.intersections import (
    IntersectionTrace,
    SurfaceIntersectionSet,
)
from rockblocks.domain.ids import TraceId
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy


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


def make_polygon(
    origin: np.ndarray,
    basis_xyz: np.ndarray,
    outer_loop_uv: np.ndarray,
) -> PolygonRegion:
    frame = LocalFrame(
        origin_xyz=origin,
        basis_xyz=basis_xyz,
    )
    return PolygonRegion(
        frame=frame,
        outer_loop_uv=outer_loop_uv,
    )


def make_cutting_surface(
    surface_id: SurfaceId,
    origin: np.ndarray,
    basis_xyz: np.ndarray,
    outer_loop_uv: np.ndarray,
) -> CuttingSurface:
    return CuttingSurface(
        surface_id=surface_id,
        region=make_polygon(origin, basis_xyz, outer_loop_uv),
        source=SourceReference(source_ids=()),
        boundary_roles=frozenset(),
    )


@pytest.mark.native
def test_registry_and_native_contract() -> None:
    config = RunConfig(
        geometry_backend="python",
        requested_capabilities=Capabilities(
            analytic_discs=False,
            concave_polygons=False,
            coplanar_overlaps=False,
            multi_surface_vertices=False,
            multi_surface_edges=False,
            faces_with_holes=False,
            multiple_shells=False,
            nonmanifold_contacts=False,
            excavation=False,
        ),
        tolerances=tolerances(),
        normalization_policy=NormalizationPolicy(
            policy_id="p0",
            allow_coordinate_changes=False,
            allow_vertex_snapping=False,
            allow_coplanar_consolidation=False,
            require_source_compatibility=True,
        ),
        repair_policy=RepairPolicy(
            policy_id="p0",
            enabled=False,
            maximum_attempts=0,
            maximum_displacement_m=0.0,
            allowed_operation_codes=(),
        ),
        verification_profile=VerificationProfile(
            profile_id="p0",
            required_check_ids=("system.coverage",),
            maximum_reference_cells=100,
        ),
        save_checkpoints=False,
        maximum_trace_steps=100,
    )
    result = create_geometry_backend(config)
    assert result.is_success
    assert result.value is not None
    assert result.value.name == "python"

    native_config = RunConfig(
        geometry_backend="native",
        requested_capabilities=config.requested_capabilities,
        tolerances=config.tolerances,
        normalization_policy=config.normalization_policy,
        repair_policy=config.repair_policy,
        verification_profile=config.verification_profile,
        save_checkpoints=config.save_checkpoints,
        maximum_trace_steps=config.maximum_trace_steps,
    )
    native = create_geometry_backend(native_config)
    assert native.status == OperationStatus.UNSUPPORTED


def test_parallel_and_coplanar_plane_classification() -> None:
    backend = PythonGeometryBackend(tolerances())
    horizontal_a = Plane(
        origin_xyz=np.array([0.0, 0.0, 0.0]),
        unit_normal_xyz=np.array([0.0, 0.0, 1.0]),
    )
    horizontal_b = Plane(
        origin_xyz=np.array([0.0, 0.0, 1.0]),
        unit_normal_xyz=np.array([0.0, 0.0, 1.0]),
    )
    coplanar = backend.classify_planes(horizontal_a, horizontal_a)
    parallel = backend.classify_planes(horizontal_a, horizontal_b)
    assert coplanar.status == OperationStatus.SUCCESS
    assert coplanar.value == PlaneRelation.COPLANAR
    assert parallel.status == OperationStatus.SUCCESS
    assert parallel.value == PlaneRelation.PARALLEL_DISJOINT


def test_three_plane_point() -> None:
    backend = PythonGeometryBackend(tolerances())
    planes = (
        Plane(
            origin_xyz=np.array([0.25, 0.0, 0.0]),
            unit_normal_xyz=np.array([1.0, 0.0, 0.0]),
        ),
        Plane(
            origin_xyz=np.array([0.0, 0.50, 0.0]),
            unit_normal_xyz=np.array([0.0, 1.0, 0.0]),
        ),
        Plane(
            origin_xyz=np.array([0.0, 0.0, 0.75]),
            unit_normal_xyz=np.array([0.0, 0.0, 1.0]),
        ),
    )
    result = backend.solve_three_planes(planes)
    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    np.testing.assert_allclose(
        result.value,
        np.array([0.25, 0.50, 0.75]),
        rtol=1e-12,
        atol=1e-12,
    )


def test_point_in_surface() -> None:
    backend = PythonGeometryBackend(tolerances())
    region = make_polygon(
        origin=np.array([0.0, 0.0, 0.0]),
        basis_xyz=np.array(
            [
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ]
        ),
        outer_loop_uv=np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )

    inside = backend.point_in_surface(
        np.array([0.5, 0.5, 0.0]),
        region,
    )
    outside = backend.point_in_surface(
        np.array([1.5, 0.5, 0.0]),
        region,
    )
    boundary = backend.point_in_surface(
        np.array([0.0, 0.5, 0.0]),
        region,
    )
    clearly_off_plane = backend.point_in_surface(
        np.array([0.5, 0.5, 2e-9]),
        region,
    )

    assert inside.status == OperationStatus.SUCCESS
    assert inside.value == 1
    assert outside.status == OperationStatus.SUCCESS
    assert outside.value == -1
    assert boundary.status == OperationStatus.SUCCESS
    assert boundary.value == 0
    assert clearly_off_plane.status == OperationStatus.SUCCESS
    assert clearly_off_plane.value == -1


def test_coplanar_overlap_is_unsupported_and_separation_is_success() -> None:
    backend = PythonGeometryBackend(tolerances())
    square_basis = np.array(
        [
            [1.0, 0.0, 0.0],
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    first = make_cutting_surface(
        SurfaceId(1),
        np.array([0.0, 0.0, 0.0]),
        square_basis,
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    overlapping = make_cutting_surface(
        SurfaceId(2),
        np.array([0.0, 0.0, 0.0]),
        square_basis,
        np.array(
            [
                [0.5, 0.0],
                [1.5, 0.0],
                [1.5, 1.0],
                [0.5, 1.0],
            ]
        ),
    )
    separated_lower = make_cutting_surface(
        SurfaceId(3),
        np.array([0.0, 0.0, 0.0]),
        square_basis,
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 0.499],
                [0.0, 0.499],
            ]
        ),
    )
    separated_upper = make_cutting_surface(
        SurfaceId(4),
        np.array([0.0, 0.0, 0.0]),
        square_basis,
        np.array(
            [
                [0.0, 0.501],
                [1.0, 0.501],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )

    overlap_result = backend.intersect_surface_pair(
        first,
        overlapping,
        model_revision="test",
    )
    separation_result = backend.intersect_surface_pair(
        separated_lower,
        separated_upper,
        model_revision="test",
    )

    assert overlap_result.status == OperationStatus.UNSUPPORTED
    assert separation_result.status == OperationStatus.SUCCESS
    assert separation_result.value is not None
    assert not separation_result.value.traces


def test_surface_pair_nonparallel_intersection() -> None:
    backend = PythonGeometryBackend(tolerances())
    x_plane = make_cutting_surface(
        SurfaceId(1),
        np.array([0.5, 0.0, 0.0]),
        np.array(
            [
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
            ]
        ),
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    y_plane = make_cutting_surface(
        SurfaceId(2),
        np.array([0.0, 0.5, 0.0]),
        np.array(
            [
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
            ]
        ),
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    result = backend.intersect_surface_pair(
        x_plane,
        y_plane,
        model_revision="test",
    )
    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value.traces) == 1
    trace = result.value.traces[0]
    np.testing.assert_allclose(
        trace.start_xyz,
        np.array([0.5, 0.5, 0.0]),
        rtol=1e-12,
        atol=1e-12,
    )
    np.testing.assert_allclose(
        trace.end_xyz,
        np.array([0.5, 0.5, 1.0]),
        rtol=1e-12,
        atol=1e-12,
    )


def test_plane_and_three_plane_uncertainty_bands() -> None:
    backend = PythonGeometryBackend(tolerances())
    theta = 5e-11

    tilted_plane = Plane(
        origin_xyz=np.array([0.0, 0.0, 0.0]),
        unit_normal_xyz=np.array(
            [
                math.sin(theta),
                0.0,
                math.cos(theta),
            ]
        ),
    )
    relation = backend.classify_planes(
        Plane(
            origin_xyz=np.array([0.0, 0.0, 0.0]),
            unit_normal_xyz=np.array([0.0, 0.0, 1.0]),
        ),
        tilted_plane,
    )
    assert relation.status == OperationStatus.UNCERTAIN

    ill_conditioned = backend.solve_three_planes(
        (
            Plane(
                origin_xyz=np.array([0.0, 0.0, 0.0]),
                unit_normal_xyz=np.array([1.0, 0.0, 0.0]),
            ),
            Plane(
                origin_xyz=np.array([1e-3, 0.0, 0.0]),
                unit_normal_xyz=np.array(
                    [
                        math.cos(theta),
                        math.sin(theta),
                        0.0,
                    ]
                ),
            ),
            Plane(
                origin_xyz=np.array([0.0, 0.0, 0.0]),
                unit_normal_xyz=np.array([0.0, 0.0, 1.0]),
            ),
        )
    )
    assert ill_conditioned.status == OperationStatus.UNCERTAIN


def test_intersect_traces_returns_event() -> None:
    backend = PythonGeometryBackend(tolerances())
    support = make_cutting_surface(
        SurfaceId(9),
        np.array([0.0, 0.0, 0.0]),
        np.array(
            [
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ]
        ),
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    first = IntersectionTrace(
        trace_id=TraceId(0),
        start_xyz=np.array([0.0, 0.5, 0.0]),
        end_xyz=np.array([1.0, 0.5, 0.0]),
        surface_ids=(SurfaceId(9), SurfaceId(1)),
    )
    second = IntersectionTrace(
        trace_id=TraceId(1),
        start_xyz=np.array([0.5, 0.0, 0.0]),
        end_xyz=np.array([0.5, 1.0, 0.0]),
        surface_ids=(SurfaceId(9), SurfaceId(2)),
    )
    result = backend.intersect_traces(first, second, support)

    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value) == 1
    np.testing.assert_allclose(
        result.value[0].xyz,
        np.array([0.5, 0.5, 0.0]),
        rtol=1e-12,
        atol=1e-12,
    )

    working = WorkingModel(
        model_revision="test",
        surfaces=(
            support,
            make_cutting_surface(
                SurfaceId(1),
                np.array([0.0, 0.0, 0.0]),
                np.array(
                    [
                        [0.0, 1.0, 0.0],
                        [0.0, 0.0, 1.0],
                        [1.0, 0.0, 0.0],
                    ]
                ),
                np.array(
                    [
                        [0.0, 0.0],
                        [1.0, 0.0],
                        [1.0, 1.0],
                        [0.0, 1.0],
                    ]
                ),
            ),
            make_cutting_surface(
                SurfaceId(2),
                np.array([0.0, 0.0, 0.0]),
                np.array(
                    [
                        [0.0, 1.0, 0.0],
                        [0.0, 0.0, 1.0],
                        [1.0, 0.0, 0.0],
                    ]
                ),
                np.array(
                    [
                        [0.0, 0.0],
                        [1.0, 0.0],
                        [1.0, 1.0],
                        [0.0, 1.0],
                    ]
                ),
            ),
        ),
        source_model_ref="source",
        change_records=(),
    )
    network = TraceNetworkBuilder(backend).build(
        working,
        SurfaceIntersectionSet(
            traces=(first, second),
            point_contacts=(),
            coplanar_overlaps=(),
            model_revision="test",
        ),
    )
    assert network.status == OperationStatus.SUCCESS
    assert network.value is not None
    assert len(network.value.events) == 5
    crossing_events = [
        ev for ev in network.value.events if len(ev.incident_trace_ids) == 2
    ]
    assert len(crossing_events) == 1
    assert crossing_events[0].incident_surface_ids == (
        SurfaceId(9),
        SurfaceId(1),
        SurfaceId(2),
    )
    assert crossing_events[0].incident_trace_ids == (TraceId(0), TraceId(1))


def test_intersect_traces_uses_robust_separation_before_angle_uncertainty() -> None:
    backend = PythonGeometryBackend(tolerances())
    support = make_cutting_surface(
        SurfaceId(9),
        np.array([9000.0, -9000.0, 0.0]),
        np.eye(3),
        np.array(
            [
                [-1.0, -1.0],
                [2.0, -1.0],
                [2.0, 2.0],
                [-1.0, 2.0],
            ]
        ),
    )
    first = IntersectionTrace(
        trace_id=TraceId(0),
        start_xyz=np.array([9000.0, -8999.5, 0.0]),
        end_xyz=np.array([9001.0, -8999.5, 0.0]),
        surface_ids=(SurfaceId(9), SurfaceId(1)),
    )
    delta = 5e-11
    second = IntersectionTrace(
        trace_id=TraceId(1),
        start_xyz=np.array([9000.0, -8999.0, 0.0]),
        end_xyz=np.array([9001.0, -8999.0 + delta, 0.0]),
        surface_ids=(SurfaceId(9), SurfaceId(2)),
    )

    result = backend.intersect_traces(first, second, support)

    assert result.status == OperationStatus.SUCCESS
    assert result.value == ()


def test_intersect_traces_keeps_overlapping_angle_gray_zone_uncertain() -> None:
    backend = PythonGeometryBackend(tolerances())
    support = make_cutting_surface(
        SurfaceId(9),
        np.array([0.0, 0.0, 0.0]),
        np.eye(3),
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    first = IntersectionTrace(
        trace_id=TraceId(0),
        start_xyz=np.array([0.0, 0.5, 0.0]),
        end_xyz=np.array([1.0, 0.5, 0.0]),
        surface_ids=(SurfaceId(9), SurfaceId(1)),
    )
    second = IntersectionTrace(
        trace_id=TraceId(1),
        start_xyz=np.array([0.0, 0.5, 0.0]),
        end_xyz=np.array([1.0, 0.5 + 5e-11, 0.0]),
        surface_ids=(SurfaceId(9), SurfaceId(2)),
    )

    result = backend.intersect_traces(first, second, support)

    assert result.status == OperationStatus.UNCERTAIN
    assert any(
        diagnostic.code == "UNCERTAIN_GEOMETRIC_PREDICATE"
        for diagnostic in result.diagnostics
    )


def test_clip_surface_is_unsupported() -> None:
    backend = PythonGeometryBackend(tolerances())
    region = make_polygon(
        origin=np.array([0.0, 0.0, 0.0]),
        basis_xyz=np.array(
            [
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
            ]
        ),
        outer_loop_uv=np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    result = backend.clip_surface_to_block(
        region,
        BlockCandidate(
            block_id=BlockId(1),
            outer_shell_id=ShellId(1),
            cavity_shell_ids=(),
        ),
        CandidateBlockSystem(
            arrangement=FaceArrangement(
                network=EdgeNetwork(
                    vertices=VertexTable(vertices=(), model_revision="test"),
                    edges=(),
                    trace_edge_ids={},
                    model_revision="test",
                ),
                faces=(),
                model_revision="test",
            ),
            shells=(),
            blocks=(),
            model_revision="test",
        ),
    )
    assert result.status == OperationStatus.UNSUPPORTED


def make_cube_candidate_system() -> CandidateBlockSystem:
    coordinates = (
        np.array([0.0, 0.0, 0.0]),
        np.array([1.0, 0.0, 0.0]),
        np.array([1.0, 1.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
        np.array([1.0, 0.0, 1.0]),
        np.array([1.0, 1.0, 1.0]),
        np.array([0.0, 1.0, 1.0]),
    )
    vertices = tuple(
        Vertex(
            vertex_id=vertex_id,
            xyz=coordinate,
            incident_surface_ids=(),
            incident_trace_ids=(),
        )
        for vertex_id, coordinate in enumerate(coordinates)
    )

    edge_pairs = (
        (0, 1),
        (1, 2),
        (2, 3),
        (3, 0),
        (4, 5),
        (5, 6),
        (6, 7),
        (7, 4),
        (0, 4),
        (1, 5),
        (2, 6),
        (3, 7),
    )
    directed_edges = []
    for edge_id, (start, end) in enumerate(edge_pairs):
        directed_edges.append(
            DirectedEdge(
                edge_id=EdgeId(edge_id),
                start_vertex_id=vertex_id(start),
                end_vertex_id=vertex_id(end),
                reverse_edge_id=EdgeId(edge_id + 12),
                incident_surface_ids=(),
            )
        )
    for edge_id, (start, end) in enumerate(edge_pairs):
        directed_edges.append(
            DirectedEdge(
                edge_id=EdgeId(edge_id + 12),
                start_vertex_id=vertex_id(end),
                end_vertex_id=vertex_id(start),
                reverse_edge_id=EdgeId(edge_id),
                incident_surface_ids=(),
            )
        )

    source = SourceReference(source_ids=())
    face_loops = (
        (15, 14, 13, 12),
        (4, 5, 6, 7),
        (8, 19, 23, 3),
        (1, 10, 17, 21),
        (0, 9, 16, 20),
        (11, 18, 22, 2),
    )
    faces = tuple(
        FacePatch(
            face_id=FaceId(face_id),
            support_surface_ids=(),
            outer_loop=EdgeLoop(edge_ids=tuple(EdgeId(edge_id) for edge_id in edge_loop)),
            inner_loops=(),
            source=source,
        )
        for face_id, edge_loop in enumerate(face_loops)
    )

    network = EdgeNetwork(
        vertices=VertexTable(
            vertices=vertices,
            model_revision="test",
        ),
        edges=tuple(directed_edges),
        trace_edge_ids={},
        model_revision="test",
    )
    arrangement = FaceArrangement(
        network=network,
        faces=faces,
        model_revision="test",
    )

    face_uses = tuple(
        FaceUse(
            face_use_id=FaceUseId(face_id),
            face_id=FaceId(face_id),
            orientation=1,
        )
        for face_id in range(6)
    )
    shell = Shell(
        shell_id=ShellId(1),
        face_uses=face_uses,
    )
    block = BlockCandidate(
        block_id=BlockId(1),
        outer_shell_id=ShellId(1),
        cavity_shell_ids=(),
    )
    return CandidateBlockSystem(
        arrangement=arrangement,
        shells=(shell,),
        blocks=(block,),
        model_revision="test",
    )


def vertex_id(value: int) -> VertexId:
    return VertexId(value)


def test_point_in_block_and_measure_shell() -> None:
    backend = PythonGeometryBackend(tolerances())
    system = make_cube_candidate_system()
    block = system.blocks[0]

    center = backend.point_in_block(
        np.array([0.5, 0.5, 0.5]),
        block,
        system,
    )
    outside = backend.point_in_block(
        np.array([1.5, 0.5, 0.5]),
        block,
        system,
    )
    boundary = backend.point_in_block(
        np.array([0.0, 0.5, 0.5]),
        block,
        system,
    )
    volume = backend.measure_shell(
        system.shells[0],
        system.arrangement,
    )

    assert center.status == OperationStatus.SUCCESS
    assert center.value == 1
    assert outside.status == OperationStatus.SUCCESS
    assert outside.value == -1
    assert boundary.status == OperationStatus.SUCCESS
    assert boundary.value == 0
    assert volume.status == OperationStatus.SUCCESS
    assert volume.value is not None
    np.testing.assert_allclose(volume.value.value, 1.0, rtol=1e-12, atol=1e-12)


def test_measure_shell_is_translation_invariant_at_p0_coordinate_bound() -> None:
    backend = PythonGeometryBackend(tolerances())
    system = make_cube_candidate_system()
    translation = np.array([9000.0, -9000.0, 3000.0])
    translated_vertices = tuple(
        replace(vertex, xyz=vertex.xyz + translation)
        for vertex in system.arrangement.network.vertices.vertices
    )
    translated_arrangement = replace(
        system.arrangement,
        network=replace(
            system.arrangement.network,
            vertices=replace(
                system.arrangement.network.vertices,
                vertices=translated_vertices,
            ),
        ),
    )
    translated_system = replace(system, arrangement=translated_arrangement)

    volume = backend.measure_shell(
        translated_system.shells[0],
        translated_system.arrangement,
    )

    assert volume.status == OperationStatus.SUCCESS
    assert volume.value is not None
    np.testing.assert_allclose(
        volume.value.value,
        1.0,
        rtol=1e-12,
        atol=1e-12,
    )


def test_surface_intersection_service_and_trace_network() -> None:
    backend = PythonGeometryBackend(tolerances())
    index = BoundingBoxIndex()
    index.add(1, BoundingBox((-1.0, -1.0, -1.0), (1.0, 1.0, 1.0)))
    service = SurfaceIntersectionService(backend, index)

    x_plane = make_cutting_surface(
        SurfaceId(1),
        np.array([0.5, 0.0, 0.0]),
        np.array(
            [
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
            ]
        ),
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    y_plane = make_cutting_surface(
        SurfaceId(2),
        np.array([0.0, 0.5, 0.0]),
        np.array(
            [
                [0.0, 1.0, 0.0],
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
            ]
        ),
        np.array(
            [
                [0.0, 0.0],
                [1.0, 0.0],
                [1.0, 1.0],
                [0.0, 1.0],
            ]
        ),
    )
    working = WorkingModel(
        model_revision="test",
        surfaces=(x_plane, y_plane),
        source_model_ref="source",
        change_records=(),
    )
    intersections = service.build(working)
    assert intersections.status == OperationStatus.SUCCESS
    assert intersections.value is not None
    assert len(intersections.value.traces) == 1

    builder = TraceNetworkBuilder(backend)
    network = builder.build(
        working,
        intersections.value,
    )
    assert network.status == OperationStatus.SUCCESS
    assert network.value is not None
    assert network.value.model_revision == "test"
    assert intersections.value.traces[0].trace_id == TraceId(0)


def _rotation_z(angle_deg: float) -> np.ndarray:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])


def _rotation_x(angle_deg: float) -> np.ndarray:
    rad = math.radians(angle_deg)
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[1.0, 0.0, 0.0], [0.0, c, -s], [0.0, s, c]])


def _make_l_prism_system() -> CandidateBlockSystem:
    base_pts = [
        (0.0, 0.0),
        (2.0, 0.0),
        (2.0, 1.0),
        (1.0, 1.0),
        (1.0, 2.0),
        (0.0, 2.0),
    ]
    coords = [np.array([x, y, 0.0]) for x, y in base_pts] + [
        np.array([x, y, 1.0]) for x, y in base_pts
    ]
    vertices = tuple(
        Vertex(VertexId(i), pt, (), ()) for i, pt in enumerate(coords)
    )
    face_vertex_loops = [
        [0, 5, 4, 3, 2, 1],
        [7, 8, 9, 10, 11, 6],
    ]
    for i in range(6):
        j = (i + 1) % 6
        face_vertex_loops.append([i, j, j + 6, i + 6])

    directed_edges: list[DirectedEdge] = []
    pair_to_edge: dict[tuple[int, int], EdgeId] = {}
    next_eid = 0
    for loop in face_vertex_loops:
        for k in range(len(loop)):
            a = loop[k]
            b = loop[(k + 1) % len(loop)]
            if (a, b) in pair_to_edge:
                continue
            fwd = EdgeId(next_eid)
            rev = EdgeId(next_eid + 1)
            next_eid += 2
            pair_to_edge[(a, b)] = fwd
            pair_to_edge[(b, a)] = rev
            directed_edges.append(DirectedEdge(fwd, VertexId(a), VertexId(b), rev, ()))
            directed_edges.append(DirectedEdge(rev, VertexId(b), VertexId(a), fwd, ()))

    source = SourceReference(source_ids=())
    faces = tuple(
        FacePatch(
            face_id=FaceId(f_idx),
            support_surface_ids=(),
            outer_loop=EdgeLoop(
                tuple(
                    pair_to_edge[(loop[k], loop[(k + 1) % len(loop)])]
                    for k in range(len(loop))
                )
            ),
            inner_loops=(),
            source=source,
        )
        for f_idx, loop in enumerate(face_vertex_loops)
    )
    arrangement = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(vertices=vertices, model_revision="l-prism"),
            edges=tuple(directed_edges),
            trace_edge_ids={},
            model_revision="l-prism",
        ),
        faces=faces,
        model_revision="l-prism",
    )
    shell = Shell(
        shell_id=ShellId(0),
        face_uses=tuple(
            FaceUse(FaceUseId(i), FaceId(i), 1) for i in range(len(faces))
        ),
    )
    return CandidateBlockSystem(
        arrangement=arrangement,
        shells=(shell,),
        blocks=(BlockCandidate(BlockId(0), ShellId(0), ()),),
        model_revision="l-prism",
    )


def test_ut_geo_001_to_003_and_006_007_surface_pair_intersections() -> None:
    backend = PythonGeometryBackend(tolerances())
    square = np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0]])

    # UT-GEO-002: y=2 and z=3 -> (t, 2, 3), z=0 unusable
    y_eq_2 = make_cutting_surface(
        SurfaceId(1),
        np.array([0.0, 2.0, 0.0]),
        np.array([[1.0, 0.0, 0.0], [0.0, 0.0, -1.0], [0.0, 1.0, 0.0]]),
        np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 4.0], [0.0, 4.0]]),
    )
    z_eq_3 = make_cutting_surface(
        SurfaceId(2),
        np.array([0.0, 0.0, 3.0]),
        np.eye(3),
        np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 3.0], [0.0, 3.0]]),
    )
    res_002 = backend.intersect_surface_pair(y_eq_2, z_eq_3, model_revision="t")
    assert res_002.is_success and res_002.value is not None
    assert len(res_002.value.traces) == 1
    tr2 = res_002.value.traces[0]
    np.testing.assert_allclose(tr2.start_xyz[1:], [2.0, 3.0], atol=1e-10)
    np.testing.assert_allclose(tr2.end_xyz[1:], [2.0, 3.0], atol=1e-10)

    # UT-GEO-003: x=1 and z=0 -> intersection line lies in z=0
    x_eq_1 = make_cutting_surface(
        SurfaceId(3),
        np.array([1.0, 0.0, -1.0]),
        np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
        square,
    )
    z_eq_0 = make_cutting_surface(
        SurfaceId(4),
        np.array([0.0, 0.0, 0.0]),
        np.eye(3),
        square,
    )
    res_003 = backend.intersect_surface_pair(x_eq_1, z_eq_0, model_revision="t")
    assert res_003.is_success and res_003.value is not None
    assert len(res_003.value.traces) == 1
    tr3 = res_003.value.traces[0]
    np.testing.assert_allclose(
        sorted([tr3.start_xyz.tolist(), tr3.end_xyz.tolist()]),
        [[1.0, 0.0, 0.0], [1.0, 2.0, 0.0]],
        atol=1e-10,
    )

    # UT-GEO-004: parallel disjoint via intersect_surface_pair & opposite normals
    z_eq_1_flipped = make_cutting_surface(
        SurfaceId(5),
        np.array([0.0, 0.0, 1.0]),
        np.array([[1.0, 0.0, 0.0], [0.0, -1.0, 0.0], [0.0, 0.0, -1.0]]),
        square,
    )
    res_004 = backend.intersect_surface_pair(z_eq_0, z_eq_1_flipped, model_revision="t")
    assert res_004.is_success and res_004.value is not None
    assert not res_004.value.traces and not res_004.value.point_contacts

    # UT-GEO-006: non-parallel planes whose finite polygons do not intersect
    far_x = make_cutting_surface(
        SurfaceId(6),
        np.array([1.0, 10.0, -1.0]),
        np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
        square,
    )
    res_006 = backend.intersect_surface_pair(far_x, z_eq_0, model_revision="t")
    assert res_006.is_success and res_006.value is not None
    assert not res_006.value.traces and not res_006.value.point_contacts

    # UT-GEO-007: single-point corner contact (including rotated) -> PointContact
    rot = _rotation_x(20.0) @ _rotation_z(30.0)
    corner_a = make_cutting_surface(
        SurfaceId(7),
        rot @ np.array([0.0, 0.0, 0.0]),
        rot @ np.eye(3),
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]),
    )
    corner_b = make_cutting_surface(
        SurfaceId(8),
        rot @ np.array([1.0, 1.0, 0.0]),
        rot @ np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]),
    )
    res_007 = backend.intersect_surface_pair(corner_a, corner_b, model_revision="t")
    assert res_007.is_success and res_007.value is not None
    assert not res_007.value.traces
    assert len(res_007.value.point_contacts) == 1
    np.testing.assert_allclose(
        res_007.value.point_contacts[0].xyz,
        rot @ np.array([1.0, 1.0, 0.0]),
        atol=1e-10,
    )


def test_ut_geo_005_coplanar_cross_edge_vertex_and_gray_zone() -> None:
    backend = PythonGeometryBackend(tolerances())
    eye = np.eye(3)
    origin = np.zeros(3)

    # Cross overlap (+): segments intersect even though no vertex is inside the other
    horiz = make_cutting_surface(
        SurfaceId(1),
        origin,
        eye,
        np.array([[-1.0, -0.1], [1.0, -0.1], [1.0, 0.1], [-1.0, 0.1]]),
    )
    vert = make_cutting_surface(
        SurfaceId(2),
        origin,
        eye,
        np.array([[-0.1, -1.0], [0.1, -1.0], [0.1, 1.0], [-0.1, 1.0]]),
    )
    cross_res = backend.intersect_surface_pair(horiz, vert, model_revision="t")
    assert cross_res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_COPLANAR_OVERLAP" for d in cross_res.diagnostics)

    # Case B: edge touch
    left = make_cutting_surface(
        SurfaceId(3),
        origin,
        eye,
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 0.5], [0.0, 0.5]]),
    )
    right = make_cutting_surface(
        SurfaceId(4),
        origin,
        eye,
        np.array([[0.0, 0.5], [1.0, 0.5], [1.0, 1.0], [0.0, 1.0]]),
    )
    edge_touch = backend.intersect_surface_pair(left, right, model_revision="t")
    assert edge_touch.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_COPLANAR_OVERLAP" for d in edge_touch.diagnostics)

    # Case C: vertex touch
    box_a = make_cutting_surface(
        SurfaceId(5),
        origin,
        eye,
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]),
    )
    box_b = make_cutting_surface(
        SurfaceId(6),
        origin,
        eye,
        np.array([[1.0, 1.0], [2.0, 1.0], [2.0, 2.0], [1.0, 2.0]]),
    )
    vertex_touch = backend.intersect_surface_pair(box_a, box_b, model_revision="t")
    assert vertex_touch.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_COPLANAR_OVERLAP" for d in vertex_touch.diagnostics)

    # Gray Zone separation: 5 * epsilon
    eps = tolerances().position_residual_m
    box_gray = make_cutting_surface(
        SurfaceId(7),
        origin,
        eye,
        np.array([[0.0, 0.5 + 5.0 * eps], [1.0, 0.5 + 5.0 * eps], [1.0, 1.0], [0.0, 1.0]]),
    )
    gray_res = backend.intersect_surface_pair(left, box_gray, model_revision="t")
    assert gray_res.status == OperationStatus.UNCERTAIN
    assert any(d.code == "UNCERTAIN_GEOMETRIC_PREDICATE" for d in gray_res.diagnostics)


def test_ut_geo_009_three_planes_degenerate_and_parallel_incompatible() -> None:
    backend = PythonGeometryBackend(tolerances())
    # Three planes sharing the z-axis -> UNSUPPORTED
    shared_line = backend.solve_three_planes(
        (
            Plane(np.zeros(3), np.array([1.0, 0.0, 0.0])),
            Plane(np.zeros(3), np.array([0.0, 1.0, 0.0])),
            Plane(
                np.zeros(3),
                np.array([1.0 / math.sqrt(2.0), 1.0 / math.sqrt(2.0), 0.0]),
            ),
        )
    )
    assert shared_line.status == OperationStatus.UNSUPPORTED

    # Tiny tilt (5e-13 rad) separated by 1.0 m -> incompatible -> FAILED (not UNSUPPORTED)
    phi = 5e-13
    incompatible = backend.solve_three_planes(
        (
            Plane(np.zeros(3), np.array([1.0, 0.0, 0.0])),
            Plane(
                np.array([1.0, 0.0, 0.0]),
                np.array([math.cos(phi), math.sin(phi), 0.0]),
            ),
            Plane(np.zeros(3), np.array([0.0, 0.0, 1.0])),
        )
    )
    assert incompatible.status == OperationStatus.FAILED


def test_ut_geo_010_and_011_block_surface_gray_zones_and_scale() -> None:
    backend = PythonGeometryBackend(tolerances())
    eps = tolerances().position_residual_m
    cube = make_cube_candidate_system()

    # UT-GEO-010: cube edge & vertex -> 0
    assert backend.point_in_block(np.array([0.0, 0.0, 0.5]), cube.blocks[0], cube).value == 0
    assert backend.point_in_block(np.array([0.0, 0.0, 0.0]), cube.blocks[0], cube).value == 0

    # UT-GEO-010: concave L-shaped single shell -> external notch point = -1, interior = +1
    l_prism = _make_l_prism_system()
    ext_pt = backend.point_in_block(np.array([1.4, 1.4, 1.0]), l_prism.blocks[0], l_prism)
    int_pt = backend.point_in_block(np.array([0.5, 1.5, 0.5]), l_prism.blocks[0], l_prism)
    assert ext_pt.status == OperationStatus.SUCCESS and ext_pt.value == -1
    assert int_pt.status == OperationStatus.SUCCESS and int_pt.value == 1

    # UT-GEO-010: defective open shell -> UNCERTAIN
    open_shell = Shell(cube.shells[0].shell_id, cube.shells[0].face_uses[:-1])
    open_sys = replace(cube, shells=(open_shell,))
    open_res = backend.point_in_block(np.array([0.5, 0.5, 0.5]), open_sys.blocks[0], open_sys)
    assert open_res.status == OperationStatus.UNCERTAIN

    # P2-04: scale=1e-3 block face boundary & Gray Zone (determinant ~ 1e-13 < 1e-12)
    small_vertices = tuple(
        replace(v, xyz=v.xyz * 1e-3)
        for v in cube.arrangement.network.vertices.vertices
    )
    small_sys = replace(
        cube,
        arrangement=replace(
            cube.arrangement,
            network=replace(
                cube.arrangement.network,
                vertices=replace(cube.arrangement.network.vertices, vertices=small_vertices),
            ),
        ),
    )
    small_face = backend.point_in_block(np.array([5e-4, 5e-4, 0.0]), small_sys.blocks[0], small_sys)
    small_gray = backend.point_in_block(np.array([5e-4, 5e-4, 5.0 * eps]), small_sys.blocks[0], small_sys)
    assert small_face.status == OperationStatus.SUCCESS and small_face.value == 0
    assert small_gray.status == OperationStatus.UNCERTAIN

    # UT-GEO-011 Case 2 (parallel separation 5*eps) & Case 4 (rotated parallel z=0, z=1)
    case2 = backend.classify_planes(
        Plane(np.zeros(3), np.array([0.0, 0.0, 1.0])),
        Plane(np.array([0.0, 0.0, 5.0 * eps]), np.array([0.0, 0.0, 1.0])),
    )
    assert case2.status == OperationStatus.UNCERTAIN
    assert any(d.code == "UNCERTAIN_GEOMETRIC_PREDICATE" for d in case2.diagnostics)

    rot = _rotation_x(20.0) @ _rotation_z(30.0)
    case4 = backend.classify_planes(
        Plane(rot @ np.zeros(3), rot @ np.array([0.0, 0.0, 1.0])),
        Plane(rot @ np.array([0.0, 0.0, 1.0]), rot @ np.array([0.0, 0.0, 1.0])),
    )
    assert case4.status == OperationStatus.SUCCESS and case4.value == PlaneRelation.PARALLEL_DISJOINT

    # UT-GEO-011 Case 5a & 5b
    unit_sq = make_polygon(
        np.zeros(3),
        np.eye(3),
        np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]),
    )
    surf_plane_gz = backend.point_in_surface(np.array([0.5, 0.5, 5.0 * eps]), unit_sq)
    surf_edge_gz = backend.point_in_surface(np.array([-5.0 * eps, 0.5, 0.0]), unit_sq)
    blk_gz = backend.point_in_block(np.array([0.5, 0.5, 5.0 * eps]), cube.blocks[0], cube)
    assert surf_plane_gz.status == OperationStatus.UNCERTAIN
    assert surf_edge_gz.status == OperationStatus.UNCERTAIN
    assert blk_gz.status == OperationStatus.UNCERTAIN


def test_intersect_traces_physical_scale_and_3d_residuals() -> None:
    backend = PythonGeometryBackend(tolerances())
    eps = tolerances().position_residual_m
    support = make_cutting_surface(
        SurfaceId(9),
        np.zeros(3),
        np.eye(3),
        np.array([[-10.0, -10.0], [1200.0, -10.0], [1200.0, 10.0], [-10.0, 10.0]]),
    )
    # 100m collinear traces overlapping by 5e-9 m (> 10*eps) -> UNSUPPORTED
    t1 = IntersectionTrace(TraceId(0), np.array([0.0, 0.0, 0.0]), np.array([100.0, 0.0, 0.0]), (SurfaceId(9), SurfaceId(1)))
    t2 = IntersectionTrace(TraceId(1), np.array([100.0 - 5e-9, 0.0, 0.0]), np.array([200.0, 0.0, 0.0]), (SurfaceId(9), SurfaceId(2)))
    assert backend.intersect_traces(t1, t2, support).status == OperationStatus.UNSUPPORTED

    # 100m collinear traces separated by 5e-9 m (> 10*eps) -> empty SUCCESS
    t3 = IntersectionTrace(TraceId(2), np.array([100.0 + 5e-9, 0.0, 0.0]), np.array([200.0, 0.0, 0.0]), (SurfaceId(9), SurfaceId(2)))
    res_sep = backend.intersect_traces(t1, t3, support)
    assert res_sep.status == OperationStatus.SUCCESS and res_sep.value == ()

    # 100m collinear traces separated by 5*eps -> UNCERTAIN
    t4 = IntersectionTrace(TraceId(3), np.array([100.0 + 5.0 * eps, 0.0, 0.0]), np.array([200.0, 0.0, 0.0]), (SurfaceId(9), SurfaceId(2)))
    assert backend.intersect_traces(t1, t4, support).status == OperationStatus.UNCERTAIN

    # 1000m non-parallel trace overshooting by 5e-8 m -> empty SUCCESS
    long_a = IntersectionTrace(TraceId(4), np.array([0.0, 0.0, 0.0]), np.array([1000.0, 0.0, 0.0]), (SurfaceId(9), SurfaceId(1)))
    long_b = IntersectionTrace(TraceId(5), np.array([1000.0 + 5e-8, -1.0, 0.0]), np.array([1000.0 + 5e-8, 1.0, 0.0]), (SurfaceId(9), SurfaceId(2)))
    res_over = backend.intersect_traces(long_a, long_b, support)
    assert res_over.status == OperationStatus.SUCCESS and res_over.value == ()

    # Skew 3D trace floating off support plane -> UNCERTAIN
    skew_b = IntersectionTrace(TraceId(6), np.array([0.5, -1.0, 1.0]), np.array([0.5, 1.0, 1.0]), (SurfaceId(9), SurfaceId(2)))
    assert backend.intersect_traces(t1, skew_b, support).status == OperationStatus.UNCERTAIN


def test_measure_shell_signed_volume_and_unsupported_holes_cavities() -> None:
    backend = PythonGeometryBackend(tolerances())
    cube = make_cube_candidate_system()
    measure = backend.measure_shell(cube.shells[0], cube.arrangement)
    assert measure.is_success and measure.value is not None
    assert measure.value.unit == "m^3"
    assert measure.value.method == "float64_ear_clipping_signed_tetrahedra"
    assert measure.value.estimated_abs_error is None
    np.testing.assert_allclose(measure.value.value, 1.0, atol=1e-12)

    inverted_shell = Shell(
        cube.shells[0].shell_id,
        tuple(replace(fu, orientation=-fu.orientation) for fu in cube.shells[0].face_uses),
    )
    inv_measure = backend.measure_shell(inverted_shell, cube.arrangement)
    assert inv_measure.is_success and inv_measure.value is not None
    np.testing.assert_allclose(inv_measure.value.value, -1.0, atol=1e-12)

    cavity_block = replace(cube.blocks[0], cavity_shell_ids=(ShellId(99),))
    assert backend.point_in_block(np.array([0.5, 0.5, 0.5]), cavity_block, cube).status == OperationStatus.UNSUPPORTED


@pytest.mark.native
def test_ut_spa_001_to_003_and_native_unknown_backend() -> None:
    index = BoundingBoxIndex()
    s1 = make_cutting_surface(SurfaceId(1), np.zeros(3), np.eye(3), np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]))
    s2 = make_cutting_surface(SurfaceId(2), np.array([1.0, 0.0, 0.0]), np.eye(3), np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]))
    s3 = make_cutting_surface(SurfaceId(3), np.array([5.0, 0.0, 0.0]), np.eye(3), np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]))
    pairs = index.candidate_surface_pairs((s1, s2, s3), expansion_m=0.0)
    assert pairs == ((SurfaceId(1), SurfaceId(2)),)

    # UT-SPA-001 & 002: candidate pairs are a superset of all true geometric intersections with no self/duplicate pairs
    backend = PythonGeometryBackend(tolerances())
    rot = _rotation_x(25.0) @ _rotation_z(35.0)
    surfaces = (
        s1,
        make_cutting_surface(SurfaceId(10), np.array([0.5, 0.0, -0.5]), np.array([[0.0, 0.0, 1.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]), np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])),
        make_cutting_surface(SurfaceId(11), np.array([0.0, 0.5, -0.5]), rot @ np.eye(3), np.array([[-0.5, -0.5], [1.5, -0.5], [1.5, 1.5], [-0.5, 1.5]])),
        s3,
    )
    cand_pairs = index.candidate_surface_pairs(surfaces, expansion_m=1e-6)
    assert len(cand_pairs) == len(set(cand_pairs))
    assert all(a < b for a, b in cand_pairs)
    for i, sa in enumerate(surfaces):
        for sb in surfaces[i + 1 :]:
            inter = backend.intersect_surface_pair(sa, sb, model_revision="spa")
            if inter.is_success and inter.value is not None and (inter.value.traces or inter.value.point_contacts):
                assert (sa.surface_id, sb.surface_id) in cand_pairs

    native = NativeGeometryBackend(tolerances())
    assert native.name == "native"
    assert native.classify_planes(Plane(np.zeros(3), np.array([0.0, 0.0, 1.0])), Plane(np.zeros(3), np.array([1.0, 0.0, 0.0]))).status == OperationStatus.UNSUPPORTED

    bad_cfg = RunConfig(
        geometry_backend="unknown",
        requested_capabilities=P0_CAPABILITIES_FOR_TEST,
        tolerances=tolerances(),
        normalization_policy=NormalizationPolicy("p0", False, False, False, True),
        repair_policy=RepairPolicy("p0", False, 0, 0.0, ()),
        verification_profile=VerificationProfile("p0", ("system.coverage",), 100),
        save_checkpoints=False,
        maximum_trace_steps=100,
    )
    bad_backend = create_geometry_backend(bad_cfg)
    assert bad_backend.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_CONFIGURATION" for d in bad_backend.diagnostics)


P0_CAPABILITIES_FOR_TEST = Capabilities(
    analytic_discs=False,
    concave_polygons=False,
    coplanar_overlaps=False,
    multi_surface_vertices=False,
    multi_surface_edges=False,
    faces_with_holes=False,
    multiple_shells=False,
    nonmanifold_contacts=False,
    excavation=False,
)
