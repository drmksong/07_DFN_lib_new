from dataclasses import replace

import numpy as np
import pytest

from rockblocks.application.config import (
    Capabilities,
    RunConfig,
    ToleranceConfig,
    validate_config,
)
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.results import ReconstructionRunResult
from rockblocks.domain.blocks import CandidateBlockSystem, ValidatedBlockSystem
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import CheckStatus, OperationStatus, Severity
from rockblocks.domain.geometry import (
    GeometryMeasure,
    LocalFrame,
    Plane,
    PolygonRegion,
)
from rockblocks.domain.ids import (
    EdgeId,
    FaceUseId,
    FaceId,
    SourceId,
    SurfaceId,
    TraceId,
    VertexId,
)
from rockblocks.domain.intersections import (
    IntersectionEvent,
    IntersectionTrace,
    PointContact,
    SurfaceClipResult,
    SurfaceIntersectionSet,
)
from rockblocks.domain.provenance import ChangeRecord
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceBoundaryFace, SourceJoint, SourceModel, SourceSolid
from rockblocks.domain.topology import (
    DirectedEdge,
    EdgeNetwork,
    FaceArrangement,
    FaceUse,
    SurfaceEdgeView,
    Vertex,
    VertexTable,
)
from rockblocks.geometry.arrays import (
    readonly_float_array,
    readonly_index_array,
    require_finite,
)
from rockblocks.geometry.transforms import (
    build_frame,
    points_to_global,
    points_to_local,
    vectors_to_global,
    vectors_to_local,
)
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy
from rockblocks.verification.input_checks import check_source_model
from tests.fixtures.builders import cube_boundaries, p0_config, reference_model

pytestmark = [pytest.mark.unit, pytest.mark.p0]


def _make_minimal_validated_system() -> ValidatedBlockSystem:
    arrangement = FaceArrangement(
        network=EdgeNetwork(
            vertices=VertexTable(vertices=(), model_revision="rev-1"),
            edges=(),
            trace_edge_ids={},
            model_revision="rev-1",
        ),
        faces=(),
        model_revision="rev-1",
    )
    candidate = CandidateBlockSystem(
        arrangement=arrangement,
        shells=(),
        blocks=(),
        model_revision="rev-1",
    )
    return ValidatedBlockSystem(
        candidate_system=candidate,
        interfaces=(),
        verification_report_ref="verification_report.json",
        verification_profile_id="p0",
    )


def test_ut_dom_001_domain_objects_isolate_ownership_and_immutability() -> None:
    origin = np.array([1.0, 2.0, 3.0])
    normal = np.array([0.0, 0.0, 1.0])
    plane = Plane(origin_xyz=origin, unit_normal_xyz=normal)
    origin[0] = 99.0
    normal[2] = -1.0
    np.testing.assert_array_equal(plane.origin_xyz, [1.0, 2.0, 3.0])
    np.testing.assert_array_equal(plane.unit_normal_xyz, [0.0, 0.0, 1.0])
    with pytest.raises(ValueError):
        plane.origin_xyz[0] = 0.0

    basis = np.eye(3)
    frame = LocalFrame(origin_xyz=np.array([0.0, 0.0, 0.0]), basis_xyz=basis)
    basis[0, 0] = 5.0
    np.testing.assert_array_equal(frame.basis_xyz, np.eye(3))
    with pytest.raises(ValueError):
        frame.basis_xyz[0, 0] = 2.0

    uv = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
    region = PolygonRegion(frame=frame, outer_loop_uv=uv)
    uv[0, 0] = -10.0
    assert region.outer_loop_uv[0, 0] == 0.0
    with pytest.raises(ValueError):
        region.outer_loop_uv[0, 0] = 3.0

    xyz = np.array([4.0, 5.0, 6.0])
    vertex = Vertex(VertexId(0), xyz, (SurfaceId(1),), (TraceId(0),))
    trace = IntersectionTrace(TraceId(0), xyz, np.array([5.0, 5.0, 6.0]), (SurfaceId(1),))
    contact = PointContact(xyz, (SurfaceId(1),))
    event = IntersectionEvent(xyz, (SurfaceId(1),), (TraceId(0),))
    line_contact = np.array([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
    clip = SurfaceClipResult(
        area_regions=(),
        line_contacts_xyz=(line_contact,),
        point_contacts_xyz=(xyz,),
    )
    xyz[0] = -99.0
    line_contact[0, 0] = -99.0
    assert vertex.xyz[0] == 4.0
    assert trace.start_xyz[0] == 4.0
    assert contact.xyz[0] == 4.0
    assert event.xyz[0] == 4.0
    assert clip.line_contacts_xyz[0][0, 0] == 0.0
    assert clip.point_contacts_xyz[0][0] == 4.0
    with pytest.raises(ValueError):
        clip.point_contacts_xyz[0][0] = 1.0
    with pytest.raises(ValueError):
        clip.line_contacts_xyz[0][0, 0] = 1.0

    trace_map = {TraceId(0): (EdgeId(0),)}
    edge_network = EdgeNetwork(
        vertices=VertexTable(vertices=(vertex,), model_revision="rev"),
        edges=(),
        trace_edge_ids=trace_map,
        model_revision="rev",
    )
    trace_map[TraceId(99)] = (EdgeId(99),)
    assert TraceId(99) not in edge_network.trace_edge_ids
    with pytest.raises(TypeError):
        edge_network.trace_edge_ids[TraceId(1)] = ()  # type: ignore[index]

    active_map = {SurfaceId(1): (EdgeId(0),)}
    excluded_map: dict[SurfaceId, tuple[EdgeId, ...]] = {}
    edge_view = SurfaceEdgeView(edge_network, active_map, excluded_map)
    active_map[SurfaceId(2)] = ()
    excluded_map[SurfaceId(1)] = (EdgeId(0),)
    assert SurfaceId(2) not in edge_view.active_edge_ids_by_surface
    assert SurfaceId(1) not in edge_view.excluded_edge_ids_by_surface

    metadata = {"origin": "test"}
    source = SourceModel(
        solid=SourceSolid(boundary_faces=cube_boundaries()),
        joints=(),
        length_unit="m",
        metadata=metadata,
    )
    metadata["origin"] = "mutated"
    assert source.metadata["origin"] == "test"
    with pytest.raises(TypeError):
        source.metadata["new"] = "x"  # type: ignore[index]


def test_ut_dom_002_duplicate_source_id_is_rejected() -> None:
    base = reference_model()
    dup_joint = SourceJoint(
        source_id=base.solid.boundary_faces[0].source_id,
        region=base.solid.boundary_faces[0].region,
    )
    duplicate_model = SourceModel(
        solid=base.solid,
        joints=(dup_joint,),
        length_unit="m",
        metadata={},
    )
    result = check_source_model(duplicate_model)
    assert result.status == CheckStatus.FAIL
    assert result.diagnostics


def test_ut_res_001_to_004_operation_and_run_result_contracts() -> None:
    # UT-RES-001: value success
    success_val = OperationResult.ok(123)
    assert success_val.status == OperationStatus.SUCCESS
    assert success_val.is_success
    assert success_val.value == 123

    # UT-RES-002: empty value success
    success_none: OperationResult[int] = OperationResult.ok()
    assert success_none.status == OperationStatus.SUCCESS
    assert success_none.is_success
    assert success_none.value is None

    # UT-RES-003: empty intersection vs FAILED vs UNSUPPORTED
    empty_intersection = OperationResult.ok(
        SurfaceIntersectionSet(
            traces=(),
            point_contacts=(),
            coplanar_overlaps=(),
            model_revision="rev",
        )
    )
    failed = OperationResult.stop(
        OperationStatus.FAILED,
        diagnostics=(
            Diagnostic(
                code="INPUT_SELF_INTERSECTION",
                severity=Severity.ERROR,
                stage="test",
                message="invalid",
            ),
        ),
    )
    unsupported = OperationResult.stop(
        OperationStatus.UNSUPPORTED,
        diagnostics=(
            Diagnostic(
                code="UNSUPPORTED_COPLANAR_OVERLAP",
                severity=Severity.WARNING,
                stage="test",
                message="unsupported",
            ),
        ),
    )
    assert empty_intersection.is_success
    assert not empty_intersection.value.traces  # type: ignore[union-attr]
    assert not failed.is_success and failed.status == OperationStatus.FAILED
    assert failed.value is None
    assert not unsupported.is_success and unsupported.status == OperationStatus.UNSUPPORTED
    assert unsupported.value is None

    # UT-RES-004: stop(SUCCESS) forbidden and non-SUCCESS with value forbidden
    with pytest.raises(ValueError):
        OperationResult.stop(OperationStatus.SUCCESS, diagnostics=())
    with pytest.raises(ValueError):
        OperationResult(status=OperationStatus.FAILED, value=42)

    with pytest.raises(ValueError):
        ReconstructionRunResult(
            status=OperationStatus.SUCCESS,
            working_model=None,
            candidate_system=None,
            validated_system=None,
            diagnostics=(),
            verification_report_ref="verification_report.json",
            run_manifest_ref="manifest.json",
        )
    validated = _make_minimal_validated_system()
    with pytest.raises(ValueError):
        ReconstructionRunResult(
            status=OperationStatus.SUCCESS,
            working_model=None,
            candidate_system=None,
            validated_system=validated,
            diagnostics=(),
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )
    with pytest.raises(ValueError):
        ReconstructionRunResult(
            status=OperationStatus.FAILED,
            working_model=None,
            candidate_system=None,
            validated_system=validated,
            diagnostics=(),
            verification_report_ref=None,
            run_manifest_ref="manifest.json",
        )


def test_ut_arr_001_to_003_array_validation_contracts() -> None:
    source = np.array([1.0, 2.0, 3.0])
    array = readonly_float_array(source, expected_shape=(3,))
    source[0] = 99.0
    assert array[0] == 1.0
    assert not array.flags.writeable

    # UT-ARR-001: shape checks (no implicit flatten/reshape)
    with pytest.raises(ValueError):
        readonly_float_array([[1.0, 2.0, 3.0]], expected_shape=(3,))
    with pytest.raises(ValueError):
        readonly_float_array([[1.0, 2.0], [3.0, 4.0]], expected_shape=(None, 3))
    with pytest.raises(ValueError):
        readonly_index_array([[1, 2]], expected_shape=(2,))

    # UT-ARR-002: fractional float & overflow & non-integer rejections
    idx = readonly_index_array([1, 2], expected_shape=(2,))
    assert idx.dtype == np.int64
    assert not idx.flags.writeable
    with pytest.raises(ValueError):
        readonly_index_array([1.2, 2.0], expected_shape=(2,))
    with pytest.raises(ValueError):
        readonly_index_array([1e30, 2.0], expected_shape=(2,))
    with pytest.raises(ValueError):
        readonly_index_array(
            np.array([2**63 + 1], dtype=np.uint64),
            expected_shape=(1,),
        )
    with pytest.raises(ValueError):
        readonly_float_array([1 + 2j, 3 + 0j], expected_shape=(2,))  # type: ignore[list-item]
    with pytest.raises(ValueError):
        readonly_float_array([True, False], expected_shape=(2,))

    # UT-ARR-003: non-finite values (NaN, +inf, -inf)
    for bad in (np.nan, np.inf, -np.inf):
        with pytest.raises(ValueError):
            readonly_float_array([1.0, bad], expected_shape=(2,))
        with pytest.raises(ValueError):
            readonly_index_array([1.0, bad], expected_shape=(2,))
        with pytest.raises(ValueError):
            require_finite(np.array([bad]), name="bad")
    require_finite(np.array([0.0, 1.0]), name="ok")


def test_ut_cfg_001_to_003_config_and_domain_invariants() -> None:
    config = p0_config()
    assert validate_config(config) == ()

    # UT-CFG-001: each tolerance field negative / non-finite
    tolerance_fields = (
        "position_residual_m",
        "angle_rad",
        "degenerate_area_m2",
        "degenerate_volume_m3",
        "snap_limit_m",
        "volume_comparison_abs_m3",
        "volume_comparison_rel",
    )
    for field_name in tolerance_fields:
        with pytest.raises(ValueError):
            replace(config.tolerances, **{field_name: -1.0})
        with pytest.raises(ValueError):
            replace(config.tolerances, **{field_name: float("nan")})
        bypassed = p0_config()
        object.__setattr__(bypassed.tolerances, field_name, -1.0)
        assert any(
            d.code == "INVALID_CONFIGURATION" for d in validate_config(bypassed)
        )

    # UT-CFG-002: contradictory normalization/repair policies
    contradictory = replace(
        config,
        normalization_policy=replace(
            config.normalization_policy,
            allow_coordinate_changes=False,
            allow_vertex_snapping=True,
        ),
    )
    assert any(
        d.code == "INVALID_CONFIGURATION" for d in validate_config(contradictory)
    )
    coplanar = replace(
        config,
        normalization_policy=replace(
            config.normalization_policy,
            allow_coplanar_consolidation=True,
        ),
    )
    assert any(
        d.code == "INVALID_CONFIGURATION" for d in validate_config(coplanar)
    )
    negative_attempts = replace(config, repair_policy=RepairPolicy("r", False, 0, 0.0, ()))
    object.__setattr__(negative_attempts.repair_policy, "maximum_attempts", -1)
    assert any(
        d.code == "INVALID_CONFIGURATION" for d in validate_config(negative_attempts)
    )
    with pytest.raises(ValueError):
        RepairPolicy("r", False, -1, 0.0, ())
    with pytest.raises(ValueError):
        RepairPolicy("r", False, 0, float("nan"), ())
    with pytest.raises(ValueError):
        RepairPolicy("r", False, 0, float("inf"), ())

    # UT-CFG-003: unsupported backend ("unknown", blank)
    for bad_backend in ("unknown", "   "):
        bad_cfg = replace(config, geometry_backend=bad_backend)
        assert any(
            d.code == "INVALID_CONFIGURATION" for d in validate_config(bad_cfg)
        )

    invalid_steps = replace(config, maximum_trace_steps=0)
    assert any(
        d.code == "INVALID_CONFIGURATION" for d in validate_config(invalid_steps)
    )

    # Additional domain invariants
    with pytest.raises(ValueError):
        LocalFrame(
            origin_xyz=np.zeros(3),
            basis_xyz=np.diag([1.0, 1.0, -1.0]),
        )
    with pytest.raises(ValueError):
        DirectedEdge(EdgeId(0), VertexId(1), VertexId(1), EdgeId(1), ())
    with pytest.raises(ValueError):
        DirectedEdge(EdgeId(0), VertexId(0), VertexId(1), EdgeId(0), ())
    with pytest.raises(ValueError):
        FaceUse(FaceUseId(0), FaceId(0), True)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        GeometryMeasure(value=np.nan, unit="m^3", method="test")
    with pytest.raises(ValueError):
        GeometryMeasure(
            value=1.0,
            unit="m^3",
            method="test",
            estimated_abs_error=-1e-5,
        )
    with pytest.raises(ValueError):
        GeometryMeasure(
            value=1.0,
            unit="m^3",
            method="test",
            estimated_abs_error=float("nan"),
        )
    with pytest.raises(ValueError):
        ChangeRecord(
            change_id="c1",
            policy_id="p0",
            operation_code="SCALE",
            source_ids=(),
            affected_object_refs=(),
            before_artifact_ref=None,
            after_artifact_ref=None,
            max_displacement_m=-0.1,
            description="bad",
        )


def test_ut_trf_001_to_004_coordinate_transforms() -> None:
    # UT-TRF-001: point vs vector translation difference
    frame_translated = LocalFrame(
        origin_xyz=np.array([10.0, 20.0, 30.0]),
        basis_xyz=np.eye(3),
    )
    pts_in = np.array([[10.0, 20.0, 30.0]])
    vecs_in = np.array([[1.0, 0.0, 0.0]])
    pts_local = points_to_local(pts_in, frame_translated)
    vecs_local = vectors_to_local(vecs_in, frame_translated)
    np.testing.assert_allclose(pts_local, [[0.0, 0.0, 0.0]], atol=1e-12)
    np.testing.assert_allclose(vecs_local, [[1.0, 0.0, 0.0]], atol=1e-12)
    assert not pts_local.flags.writeable
    assert not vecs_local.flags.writeable

    # UT-TRF-002: roundtrip and input immutability + 1D rejection
    pts_copy = pts_in.copy()
    vecs_copy = vecs_in.copy()
    pts_rec = points_to_global(pts_local, frame_translated)
    vecs_rec = vectors_to_global(vecs_local, frame_translated)
    np.testing.assert_allclose(pts_rec, pts_copy, atol=1e-12)
    np.testing.assert_allclose(vecs_rec, vecs_copy, atol=1e-12)
    np.testing.assert_array_equal(pts_in, pts_copy)
    np.testing.assert_array_equal(vecs_in, vecs_copy)
    with pytest.raises(ValueError):
        points_to_local(np.array([1.0, 2.0, 3.0]), frame_translated)

    # UT-TRF-003: rotated frame, orthogonality, right-handedness, length preservation, preferred_axis scaling
    tilted_normal = np.array([1.0, 2.0, 3.0]) / np.sqrt(14.0)
    tilted_plane = Plane(
        origin_xyz=np.array([5.0, -3.0, 2.0]),
        unit_normal_xyz=tilted_normal,
    )
    frame_res = build_frame(tilted_plane)
    assert frame_res.status == OperationStatus.SUCCESS
    assert frame_res.value is not None
    rot_frame = frame_res.value
    np.testing.assert_allclose(rot_frame.basis_xyz.T @ rot_frame.basis_xyz, np.eye(3), atol=1e-12)
    np.testing.assert_allclose(np.linalg.det(rot_frame.basis_xyz), 1.0, atol=1e-12)

    test_pts = np.array([[5.0, -3.0, 2.0], [7.5, 1.2, -4.3]])
    test_vecs = np.array([[3.0, -4.0, 12.0], [-1.5, 2.5, 0.5]])
    loc_v = vectors_to_local(test_vecs, rot_frame)
    np.testing.assert_allclose(
        np.linalg.norm(loc_v, axis=1),
        np.linalg.norm(test_vecs, axis=1),
        atol=1e-12,
    )
    np.testing.assert_allclose(points_to_global(points_to_local(test_pts, rot_frame), rot_frame), test_pts, atol=1e-12)
    np.testing.assert_allclose(vectors_to_global(loc_v, rot_frame), test_vecs, atol=1e-12)

    z_plane = Plane(origin_xyz=np.zeros(3), unit_normal_xyz=np.array([0.0, 0.0, 1.0]))
    small_orth = build_frame(z_plane, preferred_axis=np.array([0.0, 1e-13, 0.0]))
    assert small_orth.is_success and small_orth.value is not None
    np.testing.assert_allclose(small_orth.value.basis_xyz[:, 0], [0.0, 1.0, 0.0], atol=1e-12)

    huge_parallel = build_frame(z_plane, preferred_axis=np.array([0.0, 1e-11, 1.0e6]))
    assert huge_parallel.is_success and huge_parallel.value is not None
    np.testing.assert_allclose(huge_parallel.value.basis_xyz[:, 0], [1.0, 0.0, 0.0], atol=1e-12)

    # UT-TRF-004: invalid / zero normal
    with pytest.raises(ValueError):
        Plane(origin_xyz=np.zeros(3), unit_normal_xyz=np.zeros(3))
    with pytest.raises(ValueError):
        Plane(origin_xyz=np.zeros(3), unit_normal_xyz=np.array([np.nan, 0.0, 1.0]))
    bypassed_plane = Plane(origin_xyz=np.zeros(3), unit_normal_xyz=np.array([0.0, 0.0, 1.0]))
    object.__setattr__(bypassed_plane, "unit_normal_xyz", np.zeros(3))
    bad_frame = build_frame(bypassed_plane)
    assert bad_frame.status == OperationStatus.FAILED
    assert bad_frame.value is None
    assert bad_frame.diagnostics


def test_cancellation_token_and_run_context() -> None:
    class DummyArtifactStore:
        def write_json(self, relative_path, payload):
            return relative_path

        def write_arrays(self, relative_path, arrays):
            return relative_path

        def write_text(self, relative_path, text):
            return relative_path

    class DummyEventSink:
        def emit(self, event):
            return None

    token = CancellationToken()
    context = RunContext(
        run_id="test",
        config=p0_config(),
        artifact_store=DummyArtifactStore(),
        event_sink=DummyEventSink(),
        cancellation=token,
    )
    assert not context.cancellation.is_cancelled
    context.cancellation.cancel()
    assert context.cancellation.is_cancelled
