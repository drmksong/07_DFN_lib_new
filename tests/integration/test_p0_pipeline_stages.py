"""P0 module-to-module integration tests (IT-001 .. IT-005, UT-RPR-001)."""

from dataclasses import replace
import json
from pathlib import Path

import pytest

from rockblocks.api.public import reconstruct
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.domain.diagnostics import Diagnostic
from rockblocks.domain.enums import (
    BoundaryRole,
    CheckStatus,
    OperationStatus,
    Severity,
)
from rockblocks.domain.ids import SourceId
from rockblocks.domain.results import OperationResult
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.repair.policy import RepairPolicy
from rockblocks.repair.service import RepairProposal, RepairService
from tests.fixtures.builders import reference_case, system_config

pytestmark = [pytest.mark.integration, pytest.mark.p0]


def _make_pipeline_and_context(tmp_path: Path, run_id: str = "it-run"):
    config = system_config()
    backend = PythonGeometryBackend(config.tolerances)
    pipeline = ReconstructionPipeline(backend, BoundingBoxIndex())
    context = RunContext(
        run_id=run_id,
        config=config,
        artifact_store=FileArtifactStore(tmp_path / run_id),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    return pipeline, context


def test_it_001_intersections_to_edge_network(tmp_path: Path) -> None:
    pipeline, context = _make_pipeline_and_context(tmp_path, "it-001")
    source = reference_case("T04")

    prepared = pipeline.normalization.prepare(
        source,
        context.config.normalization_policy,
        context,
    )
    assert prepared.is_success and prepared.value is not None
    working = prepared.value

    intersections = pipeline.surface_intersections.build(working)
    assert intersections.is_success and intersections.value is not None
    assert intersections.value.model_revision == working.model_revision

    traces = pipeline.trace_network.build(working, intersections.value)
    assert traces.is_success and traces.value is not None
    assert traces.value.model_revision == working.model_revision

    vertices = pipeline.vertices.build(traces.value, working, context)
    assert vertices.is_success and vertices.value is not None
    assert vertices.value.model_revision == working.model_revision

    edges = pipeline.edges.build(traces.value, vertices.value, context)
    assert edges.is_success and edges.value is not None
    network = edges.value
    assert network.model_revision == working.model_revision

    vertex_ids = {vertex.vertex_id for vertex in network.vertices.vertices}
    edge_by_id = {edge.edge_id: edge for edge in network.edges}
    assert network.edges
    for edge in network.edges:
        assert edge.start_vertex_id in vertex_ids
        assert edge.end_vertex_id in vertex_ids
        assert edge.start_vertex_id != edge.end_vertex_id
        reverse = edge_by_id[edge.reverse_edge_id]
        assert reverse.reverse_edge_id == edge.edge_id
        assert reverse.start_vertex_id == edge.end_vertex_id
        assert reverse.end_vertex_id == edge.start_vertex_id
        assert edge.incident_surface_ids


def test_it_002_edge_network_to_candidate_blocks(tmp_path: Path) -> None:
    pipeline, context = _make_pipeline_and_context(tmp_path, "it-002")
    source = reference_case("T02")

    working = pipeline.normalization.prepare(
        source,
        context.config.normalization_policy,
        context,
    ).value
    assert working is not None
    intersections = pipeline.surface_intersections.build(working).value
    assert intersections is not None
    traces = pipeline.trace_network.build(working, intersections).value
    assert traces is not None
    vertices = pipeline.vertices.build(traces, working, context).value
    assert vertices is not None
    network = pipeline.edges.build(traces, vertices, context).value
    assert network is not None

    active = pipeline.edge_cleanup.build_active_view(network, context)
    assert active.is_success and active.value is not None

    faces = pipeline.face_tracer.trace(active.value, working, context)
    assert faces.is_success and faces.value is not None

    face_cleanup = pipeline.face_cleanup.classify(faces.value)
    assert face_cleanup.is_success and face_cleanup.value is not None

    shells = pipeline.block_tracer.trace_shells(
        face_cleanup.value,
        working,
        context,
    )
    assert shells.is_success and shells.value is not None
    assert len(shells.value) >= 2

    grouped = pipeline.shell_grouper.group(
        shells.value,
        face_cleanup.value.arrangement,
        working,
        context,
    )
    assert grouped.is_success and grouped.value is not None

    classified = pipeline.region_classifier.classify(
        grouped.value,
        face_cleanup.value.arrangement,
        working,
        context,
    )
    assert classified.is_success and classified.value is not None
    candidate = classified.value
    assert len(candidate.blocks) == 2
    assert len(shells.value) > len(candidate.blocks)
    assert len(candidate.shells) == len(candidate.blocks)


def test_it_003_interfaces_and_verification_approval(tmp_path: Path) -> None:
    pipeline, context = _make_pipeline_and_context(tmp_path, "it-003")
    source = reference_case("T02")

    working = pipeline.normalization.prepare(
        source,
        context.config.normalization_policy,
        context,
    ).value
    assert working is not None
    intersections = pipeline.surface_intersections.build(working).value
    assert intersections is not None
    traces = pipeline.trace_network.build(working, intersections).value
    assert traces is not None
    vertices = pipeline.vertices.build(traces, working, context).value
    assert vertices is not None
    network = pipeline.edges.build(traces, vertices, context).value
    assert network is not None
    active = pipeline.edge_cleanup.build_active_view(network, context).value
    assert active is not None
    faces = pipeline.face_tracer.trace(active, working, context).value
    assert faces is not None
    face_cleanup = pipeline.face_cleanup.classify(faces).value
    assert face_cleanup is not None
    shells = pipeline.block_tracer.trace_shells(
        face_cleanup,
        working,
        context,
    ).value
    assert shells is not None
    grouped = pipeline.shell_grouper.group(
        shells,
        face_cleanup.arrangement,
        working,
        context,
    ).value
    assert grouped is not None
    candidate = pipeline.region_classifier.classify(
        grouped,
        face_cleanup.arrangement,
        working,
        context,
    ).value
    assert candidate is not None

    interfaces = pipeline.interfaces.build(candidate, working, context)
    assert interfaces.is_success and interfaces.value is not None
    joint_interfaces = [
        iface
        for iface in interfaces.value
        if BoundaryRole.JOINT_INTERFACE in iface.boundary_roles
    ]
    assert len(joint_interfaces) == 1
    joint_iface = joint_interfaces[0]
    assert joint_iface.side_a.block_id is not None
    assert joint_iface.side_b.block_id is not None
    assert joint_iface.side_a.block_id != joint_iface.side_b.block_id
    shells_by_id = {shell.shell_id: shell for shell in candidate.shells}
    blocks_by_id = {block.block_id: block for block in candidate.blocks}
    orientations = []
    for block_id in (joint_iface.side_a.block_id, joint_iface.side_b.block_id):
        shell = shells_by_id[blocks_by_id[block_id].outer_shell_id]
        face_use = next(
            fu for fu in shell.face_uses if fu.face_id == joint_iface.face_id
        )
        orientations.append(face_use.orientation)
    assert orientations[0] == -orientations[1]

    report = pipeline.verification.verify(
        candidate,
        interfaces.value,
        working,
        context.config.verification_profile,
        context,
        source_model=source,
    )
    assert report.model_revision == candidate.model_revision
    assert all(check.status == CheckStatus.PASS for check in report.checks)

    approval = pipeline.verification.approve(
        candidate,
        interfaces.value,
        report,
        context,
    )
    assert approval.is_success and approval.value is not None
    assert (tmp_path / "it-003" / approval.value.verification_report_ref).is_file()


def test_it_004_stage_failure_halts_downstream_and_records_diagnostics(
    tmp_path: Path,
) -> None:
    pipeline, context = _make_pipeline_and_context(tmp_path, "it-004")
    called_downstream: list[str] = []

    def failing_face_trace(*args, **kwargs):
        del args, kwargs
        return OperationResult.stop(
            OperationStatus.FAILED,
            diagnostics=(
                Diagnostic(
                    code="INJECTED_STAGE_FAILURE",
                    severity=Severity.ERROR,
                    stage="reconstruction.face_tracing",
                    message="Injected failure at face_tracing",
                ),
            ),
        )

    def forbidden_block_trace(*args, **kwargs):
        del args, kwargs
        called_downstream.append("block_tracer")
        raise AssertionError("Downstream stage must not run after failure")

    pipeline.face_tracer.trace = failing_face_trace  # type: ignore[method-assign]
    pipeline.block_tracer.trace_shells = forbidden_block_trace  # type: ignore[method-assign]

    result = pipeline.run(reference_case("T02"), context)

    assert result.status == OperationStatus.FAILED
    assert result.validated_system is None
    assert not called_downstream
    assert any(d.code == "INJECTED_STAGE_FAILURE" for d in result.diagnostics)
    manifest = json.loads(
        (tmp_path / "it-004" / "manifest.json").read_text(encoding="utf-8")
    )
    assert manifest["final_status"] == OperationStatus.FAILED.value
    assert manifest["validated_present"] is False
    assert (tmp_path / "it-004" / "checkpoints" / "face_tracing.json").is_file()


def test_it_005_and_ut_rpr_001_repair_disabled_and_p0_controls(
    tmp_path: Path,
) -> None:
    pipeline, context = _make_pipeline_and_context(tmp_path, "it-005")
    working = pipeline.normalization.prepare(
        reference_case("T02"),
        context.config.normalization_policy,
        context,
    ).value
    assert working is not None

    repair = RepairService(pipeline.backend, pipeline.normalization)
    disabled_proposal = repair.propose(
        working,
        diagnostics=(),
        policy=context.config.repair_policy,
        context=context,
    )
    assert disabled_proposal.is_success
    assert disabled_proposal.value == ()

    proposal = RepairProposal(
        proposal_id="prop-1",
        operation_code="SNAP_VERTEX",
        affected_object_refs=("vertex:0",),
        source_ids=(SourceId("joint-full-x"),),
        change_artifact_ref="repair_1.json",
        affected_stage_names=("vertices",),
        maximum_displacement_m=0.0,
        rationale="test",
    )
    apply_disabled = repair.apply(proposal, working, context)
    assert apply_disabled.status == OperationStatus.FAILED
    assert any(d.code == "REPAIR_POLICY_VIOLATION" for d in apply_disabled.diagnostics)

    enabled_policy = RepairPolicy(
        policy_id="enabled-test",
        enabled=True,
        maximum_attempts=1,
        maximum_displacement_m=1e-6,
        allowed_operation_codes=("SNAP_VERTEX",),
    )
    enabled_proposal = repair.propose(
        working,
        diagnostics=(),
        policy=enabled_policy,
        context=context,
    )
    assert enabled_proposal.status == OperationStatus.UNSUPPORTED

    enabled_config = replace(system_config(), repair_policy=enabled_policy)
    run_result = reconstruct(
        reference_case("T02"),
        enabled_config,
        output_directory=tmp_path / "repair-enabled-run",
    )
    assert run_result.status == OperationStatus.UNSUPPORTED
    assert run_result.validated_system is None
