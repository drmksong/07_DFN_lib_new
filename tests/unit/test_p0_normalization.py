from dataclasses import replace

import numpy as np
import pytest

from rockblocks.application.context import RunContext
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.domain.geometry import EllipseRegion, LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId, SurfaceId, TraceId
from rockblocks.domain.intersections import IntersectionEvent
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.source import (
    SourceBoundaryFace,
    SourceJoint,
    SourceModel,
    SourceSolid,
)
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.normalization.service import (
    NormalizationService,
    VertexMergeProposal,
)
from tests.fixtures.builders import cube_boundaries, reference_model

pytestmark = [pytest.mark.unit, pytest.mark.p0]


def _make_source_in_unit(length_unit: str, factor: float) -> SourceModel:
    base = reference_model()
    scaled_boundaries = tuple(
        SourceBoundaryFace(
            source_id=boundary.source_id,
            region=PolygonRegion(
                frame=LocalFrame(
                    origin_xyz=boundary.region.frame.origin_xyz * factor,
                    basis_xyz=boundary.region.frame.basis_xyz,
                ),
                outer_loop_uv=boundary.region.outer_loop_uv * factor,
                hole_loops_uv=(),
                geometry_ref=boundary.region.geometry_ref,
            ),
        )
        for boundary in base.solid.boundary_faces
    )
    scaled_joints = tuple(
        SourceJoint(
            source_id=joint.source_id,
            region=PolygonRegion(
                frame=LocalFrame(
                    origin_xyz=joint.region.frame.origin_xyz * factor,
                    basis_xyz=joint.region.frame.basis_xyz,
                ),
                outer_loop_uv=joint.region.outer_loop_uv * factor,
                hole_loops_uv=(),
                geometry_ref=joint.region.geometry_ref,
            ),
        )
        for joint in base.joints
    )
    return SourceModel(
        solid=SourceSolid(
            boundary_faces=scaled_boundaries,
        ),
        joints=scaled_joints,
        length_unit=length_unit,
        metadata={},
    )


def _surface_region_with_hole() -> PolygonRegion:
    return PolygonRegion(
        frame=LocalFrame(
            origin_xyz=np.array([0.0, 0.0, 0.5]),
            basis_xyz=np.eye(3),
        ),
        outer_loop_uv=np.array(
            [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
            dtype=float,
        ),
        hole_loops_uv=(
            np.array([[0.25, 0.25], [0.75, 0.25], [0.5, 0.75]], dtype=float),
        ),
    )


def _dummy_working(revision: str = "working-v1") -> WorkingModel:
    return WorkingModel(
        model_revision=revision,
        surfaces=(
            CuttingSurface(
                surface_id=SurfaceId(1),
                region=PolygonRegion(
                    frame=LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.eye(3)),
                    outer_loop_uv=np.array(
                        [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]],
                        dtype=float,
                    ),
                    hole_loops_uv=(),
                ),
                source=SourceReference(source_ids=(SourceId("joint-1"),)),
                boundary_roles=frozenset(),
            ),
        ),
        source_model_ref="source",
        change_records=(),
    )


def test_ut_nrm_001_input_preservation_and_validation(
    run_context: RunContext,
    python_backend: PythonGeometryBackend,
) -> None:
    service = NormalizationService(python_backend)
    source = reference_model()
    before_origins = [j.region.frame.origin_xyz.copy() for j in source.joints]

    result = service.prepare(source, run_context.config.normalization_policy, run_context)
    assert result.status == OperationStatus.SUCCESS
    assert result.value is not None
    assert len(result.value.surfaces) == len(source.joints) + len(source.solid.boundary_faces)
    assert result.value.change_records == ()
    for joint, orig_copy in zip(source.joints, before_origins, strict=True):
        np.testing.assert_array_equal(joint.region.frame.origin_xyz, orig_copy)
        assert not joint.region.frame.origin_xyz.flags.writeable

    # Disallowed policies in P0
    for kwargs in (
        {"allow_coordinate_changes": True},
        {"allow_vertex_snapping": True},
        {"allow_coplanar_consolidation": True},
    ):
        bad_policy = replace(run_context.config.normalization_policy, **kwargs)
        bad_res = service.prepare(source, bad_policy, run_context)
        assert bad_res.status == OperationStatus.UNSUPPORTED
        assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in bad_res.diagnostics)

    # EllipseRegion joint blocked
    ellipse_source = SourceModel(
        solid=source.solid,
        joints=(
            SourceJoint(
                source_id=SourceId("ellipse-1"),
                region=EllipseRegion(
                    frame=LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.eye(3)),
                    semi_major_m=1.0,
                    semi_minor_m=0.5,
                ),
            ),
        ),
        length_unit="m",
        metadata={},
    )
    ell_res = service.prepare(
        ellipse_source,
        run_context.config.normalization_policy,
        run_context,
    )
    assert ell_res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in ell_res.diagnostics)

    # P3-01: Hole loops blocked on BOTH joint and boundary
    hole_joint_source = SourceModel(
        solid=source.solid,
        joints=(SourceJoint(SourceId("hole-j"), _surface_region_with_hole()),),
        length_unit="m",
        metadata={},
    )
    res_hj = service.prepare(
        hole_joint_source,
        run_context.config.normalization_policy,
        run_context,
    )
    assert res_hj.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in res_hj.diagnostics)

    hole_boundary = SourceBoundaryFace(SourceId("hole-b"), _surface_region_with_hole())
    hole_bound_source = SourceModel(
        solid=SourceSolid(
            (hole_boundary, *source.solid.boundary_faces[1:]),
        ),
        joints=(),
        length_unit="m",
        metadata={},
    )
    res_hb = service.prepare(
        hole_bound_source,
        run_context.config.normalization_policy,
        run_context,
    )
    assert res_hb.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in res_hb.diagnostics)


def test_ut_nrm_001_loop_orientation_convexity_and_self_intersection(
    run_context: RunContext,
    python_backend: PythonGeometryBackend,
) -> None:
    service = NormalizationService(python_backend)
    policy = run_context.config.normalization_policy
    boundaries = cube_boundaries()

    # CW input loop is normalized to CCW without changing LocalFrame
    cw_joint = SourceJoint(
        source_id=SourceId("cw-joint"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.array([0.0, 0.0, 0.5]), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [1.0, 0.0]],
                dtype=float,
            ),
            hole_loops_uv=(),
        ),
    )
    cw_res = service.prepare(
        SourceModel(SourceSolid(boundaries), (cw_joint,), "m", {}),
        policy,
        run_context,
    )
    assert cw_res.status == OperationStatus.SUCCESS
    assert cw_res.value is not None
    norm_loop = cw_res.value.surfaces[0].region.outer_loop_uv
    x = norm_loop[:, 0]
    y = norm_loop[:, 1]
    signed_area = 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))
    assert signed_area > 0.0

    # Zero-area degenerate polygon
    degen_joint = SourceJoint(
        source_id=SourceId("degen"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0]], dtype=float),
        ),
    )
    degen_res = service.prepare(
        SourceModel(SourceSolid(boundaries), (degen_joint,), "m", {}),
        policy,
        run_context,
    )
    assert degen_res.status == OperationStatus.FAILED
    assert any(d.code == "INPUT_DEGENERATE_FACE" for d in degen_res.diagnostics)

    # Bowtie self-intersecting polygon (non-zero signed area so it reaches self-intersection check)
    bowtie_joint = SourceJoint(
        source_id=SourceId("bowtie"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [2.0, 1.0], [2.0, 0.0], [0.0, 0.5]],
                dtype=float,
            ),
        ),
    )
    bowtie_res = service.prepare(
        SourceModel(SourceSolid(boundaries), (bowtie_joint,), "m", {}),
        policy,
        run_context,
    )
    assert bowtie_res.status == OperationStatus.FAILED
    assert any(d.code == "INPUT_SELF_INTERSECTING_FACE" for d in bowtie_res.diagnostics)

    # Concave polygon unsupported in P0
    concave_joint = SourceJoint(
        source_id=SourceId("concave"),
        region=PolygonRegion(
            frame=LocalFrame(origin_xyz=np.zeros(3), basis_xyz=np.eye(3)),
            outer_loop_uv=np.array(
                [[0.0, 0.0], [2.0, 0.0], [0.6, 0.6], [0.0, 2.0]],
                dtype=float,
            ),
        ),
    )
    concave_res = service.prepare(
        SourceModel(SourceSolid(boundaries), (concave_joint,), "m", {}),
        policy,
        run_context,
    )
    assert concave_res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in concave_res.diagnostics)


def test_ut_nrm_002_unit_conversion_cm_and_mm_consistency_and_change_record(
    run_context: RunContext,
    python_backend: PythonGeometryBackend,
) -> None:
    service = NormalizationService(python_backend)
    policy = run_context.config.normalization_policy

    src_m = _make_source_in_unit("m", 1.0)
    src_cm = _make_source_in_unit("cm", 100.0)
    src_mm = _make_source_in_unit("mm", 1000.0)

    res_m = service.prepare(src_m, policy, run_context)
    res_cm = service.prepare(src_cm, policy, run_context)
    res_mm = service.prepare(src_mm, policy, run_context)

    assert res_m.status == OperationStatus.SUCCESS
    assert res_cm.status == OperationStatus.SUCCESS
    assert res_mm.status == OperationStatus.SUCCESS
    assert res_m.value is not None and res_cm.value is not None and res_mm.value is not None

    for s_m, s_cm, s_mm in zip(
        res_m.value.surfaces,
        res_cm.value.surfaces,
        res_mm.value.surfaces,
        strict=True,
    ):
        np.testing.assert_allclose(
            s_cm.region.frame.origin_xyz,
            s_m.region.frame.origin_xyz,
            atol=1e-12,
        )
        np.testing.assert_allclose(
            s_mm.region.frame.origin_xyz,
            s_m.region.frame.origin_xyz,
            atol=1e-12,
        )
        np.testing.assert_allclose(
            s_cm.region.outer_loop_uv,
            s_m.region.outer_loop_uv,
            atol=1e-12,
        )
        np.testing.assert_allclose(
            s_mm.region.outer_loop_uv,
            s_m.region.outer_loop_uv,
            atol=1e-12,
        )
        # Basis vectors remain unit-length orthonormal
        np.testing.assert_allclose(
            s_mm.region.frame.basis_xyz.T @ s_mm.region.frame.basis_xyz,
            np.eye(3),
            atol=1e-12,
        )

    # Original unit remains untouched
    assert src_mm.length_unit == "mm"
    assert len(res_mm.value.change_records) == 1
    record = res_mm.value.change_records[0]
    assert record.operation_code == "UNIT_CONVERSION"
    assert "0.001" in record.description
    expected_sources = {
        *(j.source_id for j in src_mm.joints),
        *(b.source_id for b in src_mm.solid.boundary_faces),
    }
    assert set(record.source_ids) == expected_sources
    assert len(record.affected_object_refs) == len(res_mm.value.surfaces)

    # P3-03: Boundary-only solid in mm still logs boundary source_ids
    no_joint_mm = SourceModel(solid=src_mm.solid, joints=(), length_unit="mm", metadata={})
    res_no_joint = service.prepare(no_joint_mm, policy, run_context)
    assert res_no_joint.status == OperationStatus.SUCCESS
    assert res_no_joint.value is not None
    assert len(res_no_joint.value.change_records) == 1
    assert set(res_no_joint.value.change_records[0].source_ids) == {
        b.source_id for b in src_mm.solid.boundary_faces
    }


def test_ut_nrm_003_propose_vertex_merge_three_outcomes_and_chain_rejection(
    run_context: RunContext,
    python_backend: PythonGeometryBackend,
) -> None:
    service = NormalizationService(python_backend)
    working = _dummy_working()

    # 1. No repair needed -> empty tuple SUCCESS
    clean_events = (
        IntersectionEvent(
            xyz=np.array([0.0, 0.0, 0.0]),
            incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
            incident_trace_ids=(TraceId(1),),
        ),
        IntersectionEvent(
            xyz=np.array([0.0, 0.0, 0.0]),
            incident_surface_ids=(SurfaceId(1), SurfaceId(2)),
            incident_trace_ids=(TraceId(1),),
        ),
        IntersectionEvent(
            xyz=np.array([1.0, 0.0, 0.0]),
            incident_surface_ids=(SurfaceId(4), SurfaceId(5), SurfaceId(6)),
            incident_trace_ids=(TraceId(2),),
        ),
    )
    ok_res = service.propose_vertex_merge(clean_events, working, run_context)
    assert ok_res.status == OperationStatus.SUCCESS
    assert ok_res.value == ()

    # 2. A-B-C chain proximity under input preservation -> FAILED (VERTEX_MERGE_CONFLICT)
    eps = run_context.config.tolerances.position_residual_m
    chain_events = (
        IntersectionEvent(
            xyz=np.array([0.1 * eps, -0.8 * eps, 0.0]),
            incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
            incident_trace_ids=(TraceId(1),),
        ),
        IntersectionEvent(
            xyz=np.array([0.0, 0.0, 0.0]),
            incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
            incident_trace_ids=(TraceId(2),),
        ),
        IntersectionEvent(
            xyz=np.array([0.1 * eps, 0.8 * eps, 0.0]),
            incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
            incident_trace_ids=(TraceId(3),),
        ),
    )
    chain_res = service.propose_vertex_merge(chain_events, working, run_context)
    assert chain_res.status == OperationStatus.FAILED
    assert any(d.code == "VERTEX_MERGE_CONFLICT" for d in chain_res.diagnostics)

    # 3. Gray Zone proximity -> UNCERTAIN
    gray_events = (
        IntersectionEvent(
            xyz=np.array([0.0, 0.0, 0.0]),
            incident_surface_ids=(SurfaceId(1),),
            incident_trace_ids=(TraceId(1),),
        ),
        IntersectionEvent(
            xyz=np.array([5.0 * eps, 0.0, 0.0]),
            incident_surface_ids=(SurfaceId(2),),
            incident_trace_ids=(TraceId(2),),
        ),
    )
    gray_res = service.propose_vertex_merge(gray_events, working, run_context)
    assert gray_res.status == OperationStatus.UNCERTAIN
    assert any(d.code == "UNCERTAIN_GEOMETRIC_PREDICATE" for d in gray_res.diagnostics)

    # 4. Repair requested via policy -> UNSUPPORTED (not implemented in P0)
    repair_cfg = replace(
        run_context.config,
        normalization_policy=NormalizationPolicy(
            policy_id="snap",
            allow_coordinate_changes=True,
            allow_vertex_snapping=True,
            allow_coplanar_consolidation=False,
            require_source_compatibility=True,
        ),
    )
    repair_ctx = RunContext(
        run_id=run_context.run_id,
        config=repair_cfg,
        artifact_store=run_context.artifact_store,
        event_sink=run_context.event_sink,
        cancellation=run_context.cancellation,
    )
    unsup_res = service.propose_vertex_merge(chain_events, working, repair_ctx)
    assert unsup_res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in unsup_res.diagnostics)


def test_ut_nrm_004_apply_vertex_merge_disabled_in_p0(
    run_context: RunContext,
    python_backend: PythonGeometryBackend,
) -> None:
    service = NormalizationService(python_backend)
    working = _dummy_working()
    proposal = VertexMergeProposal(
        proposal_id="p1",
        event_indices=(0, 1),
        proposed_xyz=np.array([0.0, 0.0, 0.0]),
        incident_surface_ids=(SurfaceId(1), SurfaceId(2), SurfaceId(3)),
        maximum_displacement_m=1e-11,
        constraint_residual_m=0.0,
        policy_id="p0-input-preservation",
    )
    res = service.apply_vertex_merge(proposal, working, run_context)
    assert res.status == OperationStatus.UNSUPPORTED
    assert any(d.code == "UNSUPPORTED_GEOMETRY" for d in res.diagnostics)
    assert res.value is None
