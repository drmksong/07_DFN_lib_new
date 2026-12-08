"""P1-05 system verification & integration tests for bounded repair (SV-G01..G05, IT-005)."""

from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import OperationStatus, Severity
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.results import OperationResult
from rockblocks.domain.source import SourceJoint, SourceModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.repair.policy import RepairPolicy
from rockblocks.repair.service import RepairProposal, RepairService
from tests.fixtures.assertions import (
    assert_approved_artifacts,
    assert_case,
)
from tests.fixtures.builders import reference_case, reference_model, system_config

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _p1_repair_config(
    *,
    allow_coordinate_changes: bool = True,
    allow_vertex_snapping: bool = True,
    allow_coplanar_consolidation: bool = True,
    repair_enabled: bool = True,
    maximum_attempts: int = 2,
    maximum_displacement_m: float = 1e-6,
    allowed_operation_codes: tuple[str, ...] = (
        "RECOMPUTE_SHARED_VERTEX",
        "ALIGN_COPLANAR_BOUNDARY",
    ),
):
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            coplanar_overlaps=True,
            multi_surface_vertices=True,
            multi_surface_edges=True,
        ),
        normalization_policy=replace(
            base.normalization_policy,
            allow_coordinate_changes=allow_coordinate_changes,
            allow_vertex_snapping=allow_vertex_snapping,
            allow_coplanar_consolidation=allow_coplanar_consolidation,
        ),
        repair_policy=RepairPolicy(
            policy_id="p1-bounded-repair",
            enabled=repair_enabled,
            maximum_attempts=maximum_attempts,
            maximum_displacement_m=maximum_displacement_m,
            allowed_operation_codes=allowed_operation_codes,
        ),
    )


def _make_context(tmp_path: Path, name: str, config) -> RunContext:
    return RunContext(
        run_id=name,
        config=config,
        artifact_store=FileArtifactStore(tmp_path / name),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )


def _coplanar_gapped_joints(gap_m: float) -> SourceModel:
    half = 0.5 * gap_m
    frame = LocalFrame(
        origin_xyz=np.array([0.5, 0.0, 0.0]),
        basis_xyz=np.array(
            [
                [0.0, 0.0, 1.0],
                [1.0, 0.0, 0.0],
                [0.0, 1.0, 0.0],
            ]
        ),
    )
    joint_a = SourceJoint(
        source_id=SourceId("joint-bridge-a"),
        region=PolygonRegion(
            frame=frame,
            outer_loop_uv=np.array(
                [
                    [-0.25, -0.25],
                    [0.5 - half, -0.25],
                    [0.5 - half, 1.25],
                    [-0.25, 1.25],
                ]
            ),
        ),
    )
    joint_b = SourceJoint(
        source_id=SourceId("joint-bridge-b"),
        region=PolygonRegion(
            frame=frame,
            outer_loop_uv=np.array(
                [
                    [0.5 + half, -0.25],
                    [1.25, -0.25],
                    [1.25, 1.25],
                    [0.5 + half, 1.25],
                ]
            ),
        ),
    )
    return reference_model((joint_a, joint_b))


def test_sv_g01_preserves_real_rock_bridge_under_input_preservation(
    tmp_path: Path,
) -> None:
    source = _coplanar_gapped_joints(1.0e-6)
    config = _p1_repair_config(
        allow_coordinate_changes=False,
        allow_vertex_snapping=False,
        allow_coplanar_consolidation=False,
        repair_enabled=False,
    )
    output = tmp_path / "sv-g01"
    result = reconstruct(source, config, output_directory=output)

    assert_case(result, expected_volumes=(1.0,), expected_interfaces=0, config=config)
    assert_approved_artifacts(result, output)


@pytest.mark.parametrize("factor", (0.1, 0.5, 1.0, 1.1))
def test_sv_g02_shared_event_discrepancy_and_displacement_bounds(
    tmp_path: Path,
    factor: float,
) -> None:
    config = _p1_repair_config()
    context = _make_context(tmp_path, f"sv-g02-{factor:g}", config)
    backend = PythonGeometryBackend(
        config.tolerances,
        coplanar_overlaps=True,
        multi_surface_vertices=True,
        multi_surface_edges=True,
    )
    pipeline = ReconstructionPipeline(backend, BoundingBoxIndex())
    working = pipeline.normalization.prepare(
        reference_case("T02"),
        config.normalization_policy,
        context,
    ).value
    assert working is not None

    repair = RepairService(backend, pipeline.normalization)
    displacement = factor * config.tolerances.snap_limit_m
    proposal = RepairProposal(
        proposal_id=f"recompute-{factor:g}",
        operation_code="RECOMPUTE_SHARED_VERTEX",
        affected_object_refs=("surface:0", "surface:1", "surface:2"),
        source_ids=(SourceId("joint-full-x"),),
        change_artifact_ref="repairs/g02.json",
        affected_stage_names=("surface_intersections", "trace_network", "vertices", "edges"),
        maximum_displacement_m=displacement,
        rationale="Recompute shared intersection vertex from supporting planes",
    )
    applied = repair.apply(proposal, working, context)
    if factor <= 1.0:
        assert applied.is_success and applied.value is not None
        assert applied.value.model_revision != working.model_revision
        assert applied.value.change_records[-1].operation_code == "RECOMPUTE_SHARED_VERTEX"
    else:
        assert applied.status == OperationStatus.FAILED
        assert any(d.code == "REPAIR_POLICY_VIOLATION" for d in applied.diagnostics)


def test_sv_g03_distinguishes_real_gap_from_computation_discrepancy(
    tmp_path: Path,
) -> None:
    config = _p1_repair_config()
    context = _make_context(tmp_path, "sv-g03", config)
    backend = PythonGeometryBackend(
        config.tolerances,
        coplanar_overlaps=True,
        multi_surface_vertices=True,
        multi_surface_edges=True,
    )
    pipeline = ReconstructionPipeline(backend, BoundingBoxIndex())
    working = pipeline.normalization.prepare(
        _coplanar_gapped_joints(5.0e-7),
        config.normalization_policy,
        context,
    ).value
    assert working is not None

    repair = RepairService(backend, pipeline.normalization)
    # 1. Real gap between distinct-source joints: no merge proposal emitted.
    real_gap_diag = Diagnostic(
        code="VERTEX_MERGE_CONFLICT",
        severity=Severity.ERROR,
        stage="topology.vertices",
        message="Distinct-source joints separated by physical gap",
        source_ids=(SourceId("joint-bridge-a"), SourceId("joint-bridge-b")),
        object_refs=("surface:0", "surface:1"),
    )
    real_gap_prop = repair.propose(
        working, (real_gap_diag,), config.repair_policy, context
    )
    assert real_gap_prop.is_success
    assert real_gap_prop.value == ()

    # 2. Same-event discrepancy: RECOMPUTE_SHARED_VERTEX proposal emitted & applied.
    discrepancy_diag = Diagnostic(
        code="VERTEX_MERGE_CONFLICT",
        severity=Severity.ERROR,
        stage="topology.vertices",
        message="Duplicate computation discrepancy for identical event",
        source_ids=(SourceId("joint-bridge-a"),),
        object_refs=("surface:0", "surface:2", "surface:3"),
        suggested_actions=("RECOMPUTE_SHARED_VERTEX",),
    )
    discrepancy_prop = repair.propose(
        working, (discrepancy_diag,), config.repair_policy, context
    )
    assert discrepancy_prop.is_success
    assert len(discrepancy_prop.value) == 1
    assert discrepancy_prop.value[0].operation_code == "RECOMPUTE_SHARED_VERTEX"
    applied = repair.apply(discrepancy_prop.value[0], working, context)
    assert applied.is_success and applied.value is not None
    assert (tmp_path / "sv-g03" / discrepancy_prop.value[0].change_artifact_ref).is_file()


def test_sv_g04_repair_re_runs_from_intersections_and_re_verifies(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _p1_repair_config()
    context = _make_context(tmp_path, "sv-g04", config)
    backend = PythonGeometryBackend(
        config.tolerances,
        coplanar_overlaps=True,
        multi_surface_vertices=True,
        multi_surface_edges=True,
    )
    pipeline = ReconstructionPipeline(backend, BoundingBoxIndex())
    original_vertices_build = pipeline.vertices.build
    calls = {"count": 0}

    def flaky_vertices(trace_network, working, ctx):
        calls["count"] += 1
        if calls["count"] == 1:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="VERTEX_MERGE_CONFLICT",
                        severity=Severity.ERROR,
                        stage="topology.vertices",
                        message="Injected shared-vertex computation discrepancy",
                        source_ids=(SourceId("joint-full-x"),),
                        object_refs=("surface:0", "surface:1", "surface:2"),
                        suggested_actions=("RECOMPUTE_SHARED_VERTEX",),
                    ),
                ),
            )
        return original_vertices_build(trace_network, working, ctx)

    monkeypatch.setattr(pipeline.vertices, "build", flaky_vertices)
    result = pipeline.run(reference_case("T02"), context)

    assert calls["count"] == 2
    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    assert result.working_model is not None
    assert result.working_model.model_revision == "working-v1-r1"
    assert any(
        rec.operation_code == "RECOMPUTE_SHARED_VERTEX"
        for rec in result.working_model.change_records
    )
    assert_approved_artifacts(result, tmp_path / "sv-g04", expect_checkpoints=False)

    manifest = json.loads((tmp_path / "sv-g04" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["repair_history_ref"] == "repair_history.json"
    history = json.loads((tmp_path / "sv-g04" / "repair_history.json").read_text(encoding="utf-8"))
    assert len(history["entries"]) == 1
    assert history["entries"][0]["applied"] is True
    assert history["entries"][0]["after_revision"] == "working-v1-r1"


def test_sv_g05_blocks_destructive_repair_proposals_and_records_history(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = _p1_repair_config()
    context = _make_context(tmp_path, "sv-g05-direct", config)
    backend = PythonGeometryBackend(
        config.tolerances,
        coplanar_overlaps=True,
        multi_surface_vertices=True,
        multi_surface_edges=True,
    )
    pipeline = ReconstructionPipeline(backend, BoundingBoxIndex())
    working = pipeline.normalization.prepare(
        reference_case("T02"), config.normalization_policy, context
    ).value
    assert working is not None

    repair = RepairService(backend, pipeline.normalization)
    destructive = RepairProposal(
        proposal_id="close-rock-bridge-1",
        operation_code="RECOMPUTE_SHARED_VERTEX",
        affected_object_refs=("surface:0",),
        source_ids=(SourceId("joint-full-x"),),
        change_artifact_ref="repairs/destructive.json",
        affected_stage_names=("surface_intersections",),
        maximum_displacement_m=1e-7,
        rationale="CLOSE_ROCK_BRIDGE by snapping across distinct joints",
    )
    rejected = repair.apply(destructive, working, context)
    assert rejected.status == OperationStatus.FAILED
    assert any(d.code == "REPAIR_POLICY_VIOLATION" for d in rejected.diagnostics)

    # Also verify pipeline post-repair destructive gate blocks block-count reduction.
    ctx2 = _make_context(tmp_path, "sv-g05-gate", config)
    pipeline2 = ReconstructionPipeline(backend, BoundingBoxIndex())
    orig_interfaces = pipeline2.interfaces.build
    orig_region = pipeline2.region_classifier.classify
    calls = {"iface": 0}

    def fail_first_iface(candidate_system, w, c):
        calls["iface"] += 1
        if calls["iface"] == 1:
            return OperationResult.stop(
                OperationStatus.FAILED,
                diagnostics=(
                    Diagnostic(
                        code="VERTEX_MERGE_CONFLICT",
                        severity=Severity.ERROR,
                        stage="topology.interfaces",
                        message="Injected discrepancy",
                        source_ids=(SourceId("joint-full-x"),),
                        object_refs=("surface:0",),
                        suggested_actions=("RECOMPUTE_SHARED_VERTEX",),
                    ),
                ),
            )
        return orig_interfaces(candidate_system, w, c)

    def collapse_block_after_repair(grouping, arrangement, w, c):
        res = orig_region(grouping, arrangement, w, c)
        if calls["iface"] >= 1 and res.is_success and res.value is not None:
            collapsed = replace(res.value, blocks=res.value.blocks[:1])
            return OperationResult.ok(collapsed)
        return res

    monkeypatch.setattr(pipeline2.interfaces, "build", fail_first_iface)
    monkeypatch.setattr(pipeline2.region_classifier, "classify", collapse_block_after_repair)

    gate_res = pipeline2.run(reference_case("T02"), ctx2)
    assert gate_res.status == OperationStatus.FAILED
    assert gate_res.validated_system is None
    assert any(d.code == "REPAIR_POLICY_VIOLATION" for d in gate_res.diagnostics)
    assert (tmp_path / "sv-g05-gate" / "repair_history.json").is_file()


def test_it_005_p1_repair_iteration_control(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 1. Repeated identical failure stops immediately without exhausting attempts.
    config = _p1_repair_config(maximum_attempts=2)
    ctx_rep = _make_context(tmp_path, "it-005-repeat", config)
    backend = PythonGeometryBackend(
        config.tolerances,
        coplanar_overlaps=True,
        multi_surface_vertices=True,
        multi_surface_edges=True,
    )
    pipeline_rep = ReconstructionPipeline(backend, BoundingBoxIndex())
    rep_calls = {"count": 0}

    def always_same_failure(trace_network, w, c):
        rep_calls["count"] += 1
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="VERTEX_MERGE_CONFLICT",
                    severity=Severity.ERROR,
                    stage="topology.vertices",
                    message="Persistent discrepancy",
                    source_ids=(SourceId("joint-full-x"),),
                    object_refs=("surface:0",),
                    suggested_actions=("RECOMPUTE_SHARED_VERTEX",),
                ),
            ),
        )

    monkeypatch.setattr(pipeline_rep.vertices, "build", always_same_failure)
    rep_result = pipeline_rep.run(reference_case("T02"), ctx_rep)
    assert rep_result.status == OperationStatus.FAILED
    assert rep_result.validated_system is None
    assert rep_calls["count"] == 2
    assert any(d.code == "REPAIR_REPEATED_FAILURE" for d in rep_result.diagnostics)
    assert (tmp_path / "it-005-repeat" / "repair_history.json").is_file()

    # 2. Distinct failure codes stop at maximum_attempts=2.
    ctx_max = _make_context(tmp_path, "it-005-max", config)
    pipeline_max = ReconstructionPipeline(backend, BoundingBoxIndex())
    max_calls = {"count": 0}
    codes = (
        "VERTEX_MERGE_CONFLICT",
        "UNCERTAIN_GEOMETRIC_PREDICATE",
        "INVALID_EDGE_INCIDENCE",
    )

    def distinct_failures(trace_network, w, c):
        idx = max_calls["count"]
        max_calls["count"] += 1
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code=codes[idx],
                    severity=Severity.ERROR,
                    stage="topology.vertices",
                    message=f"Discrepancy {idx}",
                    source_ids=(SourceId("joint-full-x"),),
                    object_refs=("surface:0",),
                    suggested_actions=("RECOMPUTE_SHARED_VERTEX",),
                ),
            ),
        )

    monkeypatch.setattr(pipeline_max.vertices, "build", distinct_failures)
    max_result = pipeline_max.run(reference_case("T02"), ctx_max)
    assert max_result.status == OperationStatus.FAILED
    assert max_result.validated_system is None
    assert max_calls["count"] == 3  # initial + 2 repair attempts
    assert any(d.code == "REPAIR_MAX_ATTEMPTS_EXCEEDED" for d in max_result.diagnostics)
    history = json.loads((tmp_path / "it-005-max" / "repair_history.json").read_text(encoding="utf-8"))
    assert len(history["entries"]) == 3
