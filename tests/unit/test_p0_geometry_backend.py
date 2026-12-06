import math
from dataclasses import replace

import numpy as np
import pytest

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
                [1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0],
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
                        [1.0, 0.0, 0.0],
                        [0.0, 0.0, 1.0],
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
    assert len(network.value.events) == 1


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
                [1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0],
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
