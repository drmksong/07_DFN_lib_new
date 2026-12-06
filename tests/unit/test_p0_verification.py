import json

import numpy as np
import pytest

from tests.unit.test_p0_common_contracts import p0_config
from tests.unit.test_p0_geometry_backend import make_cube_candidate_system
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.config import RunConfig
from rockblocks.domain.blocks import BlockCandidate, CandidateBlockSystem
from rockblocks.domain.enums import (
    BoundaryRole,
    CheckStatus,
    OperationStatus,
)
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import BlockId, SourceId
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.source import (
    SourceBoundaryFace,
    SourceModel,
    SourceSolid,
)
from rockblocks.domain.topology import FaceUse
from rockblocks.domain.verification import (
    CheckResult,
    VerificationProfile,
    VerificationReport,
)
from rockblocks.domain.working import CuttingSurface, WorkingModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.verification.block_checks import check_block_volumes
from rockblocks.verification.geometry_checks import (
    check_geometric_incidence,
    check_self_intersections,
)
from rockblocks.verification.input_checks import check_source_model
from rockblocks.verification.service import VerificationService
from rockblocks.verification.system_checks import (
    check_coverage,
    check_duplicate_blocks,
    check_interior_overlaps,
    check_volume_balance,
)
from rockblocks.verification.topology_checks import (
    check_edge_reversals,
    check_shell_closure,
)


class TempArtifactStore:
    def __init__(self, root) -> None:
        self.root = root

    def write_json(self, relative_path, payload):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            json.dumps(payload, allow_nan=False),
            encoding="utf-8",
        )
        return relative_path

    def write_arrays(self, relative_path, arrays):
        path = self.root / relative_path
        np.savez(path, **arrays)
        return relative_path

    def write_text(self, relative_path, text):
        path = self.root / relative_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return relative_path


class NullEventSink:
    def emit(self, event):
        del event


def make_context(
    tmp_path,
    *,
    config: RunConfig | None = None,
) -> RunContext:
    return RunContext(
        run_id="verification-test",
        config=config or p0_config(),
        artifact_store=TempArtifactStore(tmp_path),
        event_sink=NullEventSink(),
        cancellation=CancellationToken(),
    )


def cube_working(system: CandidateBlockSystem) -> WorkingModel:
    loop = np.array(
        [
            [0.0, 0.0],
            [1.0, 0.0],
            [1.0, 1.0],
            [0.0, 1.0],
        ]
    )
    surface_specs = (
        (
            np.array([0.0, 0.0, 0.0]),
            np.array(
                [
                    [0.0, 0.0, -1.0],
                    [1.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0],
                ]
            ),
        ),
        (
            np.array([1.0, 0.0, 0.0]),
            np.array(
                [
                    [0.0, 0.0, 1.0],
                    [1.0, 0.0, 0.0],
                    [0.0, 1.0, 0.0],
                ]
            ),
        ),
        (
            np.array([0.0, 0.0, 0.0]),
            np.array(
                [
                    [1.0, 0.0, 0.0],
                    [0.0, 0.0, -1.0],
                    [0.0, 1.0, 0.0],
                ]
            ),
        ),
        (
            np.array([0.0, 1.0, 0.0]),
            np.array(
                [
                    [1.0, 0.0, 0.0],
                    [0.0, 0.0, 1.0],
                    [0.0, 1.0, 0.0],
                ]
            ),
        ),
        (
            np.array([0.0, 0.0, 0.0]),
            np.array(
                [
                    [1.0, 0.0, 0.0],
                    [0.0, -1.0, 0.0],
                    [0.0, 0.0, -1.0],
                ]
            ),
        ),
        (
            np.array([0.0, 0.0, 1.0]),
            np.eye(3),
        ),
    )
    surfaces = tuple(
        CuttingSurface(
            surface_id=index,
            region=PolygonRegion(
                frame=LocalFrame(
                    origin_xyz=origin,
                    basis_xyz=basis,
                ),
                outer_loop_uv=loop,
            ),
            source=SourceReference(source_ids=(SourceId(f"face-{index}"),)),
            boundary_roles=frozenset(
                (BoundaryRole.ORIGINAL_EXTERIOR,)
            ),
        )
        for index, (origin, basis) in enumerate(surface_specs)
    )
    return WorkingModel(
        model_revision=system.model_revision,
        surfaces=surfaces,
        source_model_ref="source",
        change_records=(),
    )


def cube_source_model() -> SourceModel:
    basis = np.eye(3, dtype=float)
    frame = LocalFrame(
        origin_xyz=np.array([0.0, 0.0, 0.0]),
        basis_xyz=basis,
    )
    square = np.array(
        [
            [0.0, 0.0],
            [1.0, 0.0],
            [1.0, 1.0],
            [0.0, 1.0],
        ]
    )
    faces = tuple(
        SourceBoundaryFace(
            source_id=SourceId(f"face-{index}"),
            region=PolygonRegion(
                frame=frame,
                outer_loop_uv=square,
            ),
        )
        for index in range(6)
    )
    return SourceModel(
        solid=SourceSolid(boundary_faces=faces),
        joints=(),
        length_unit="m",
        metadata={},
    )


def test_input_check_accepts_p0_polygon_source() -> None:
    result = check_source_model(cube_source_model())
    assert result.status == CheckStatus.PASS


def test_valid_cube_checks_pass(tmp_path) -> None:
    system = make_cube_candidate_system()
    working = cube_working(system)
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    assert check_geometric_incidence(
        system,
        working,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_edge_reversals(
        system.arrangement.network
    ).status == CheckStatus.PASS
    assert check_shell_closure(system).status == CheckStatus.PASS
    assert check_block_volumes(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_duplicate_blocks(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS
    assert check_interior_overlaps(
        system,
        context,
        backend=backend,
    ).status == CheckStatus.PASS


def test_open_shell_is_rejected(tmp_path) -> None:
    system = make_cube_candidate_system()
    shell = system.shells[0]
    broken_shell = type(shell)(
        shell_id=shell.shell_id,
        face_uses=shell.face_uses[:-1],
    )
    broken = type(system)(
        arrangement=system.arrangement,
        shells=(broken_shell,),
        blocks=system.blocks,
        model_revision=system.model_revision,
    )

    result = check_shell_closure(broken)
    assert result.status == CheckStatus.FAIL


def test_reversed_face_orientation_is_rejected() -> None:
    system = make_cube_candidate_system()
    shell = system.shells[0]
    reversed_face_uses = list(shell.face_uses)
    reversed_face_uses[0] = FaceUse(
        face_use_id=reversed_face_uses[0].face_use_id,
        face_id=reversed_face_uses[0].face_id,
        orientation=-reversed_face_uses[0].orientation,
    )
    reversed_shell = type(shell)(
        shell_id=shell.shell_id,
        face_uses=tuple(reversed_face_uses),
    )
    reversed_system = type(system)(
        arrangement=system.arrangement,
        shells=(reversed_shell,),
        blocks=system.blocks,
        model_revision=system.model_revision,
    )

    result = check_shell_closure(reversed_system)
    assert result.status == CheckStatus.FAIL


def test_duplicate_block_is_rejected(tmp_path) -> None:
    system = make_cube_candidate_system()
    duplicate = CandidateBlockSystem(
        arrangement=system.arrangement,
        shells=system.shells,
        blocks=(
            system.blocks[0],
            BlockCandidate(
                block_id=BlockId(2),
                outer_shell_id=system.blocks[0].outer_shell_id,
                cavity_shell_ids=(),
            ),
        ),
        model_revision=system.model_revision,
    )
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    result = check_duplicate_blocks(
        duplicate,
        context,
        backend=backend,
    )
    assert result.status == CheckStatus.FAIL


def test_reference_cell_coverage_and_volume_balance(tmp_path) -> None:
    system = make_cube_candidate_system()
    working = cube_working(system)
    context = make_context(tmp_path)
    backend = PythonGeometryBackend(context.config.tolerances)

    coverage = check_coverage(
        system,
        working,
        context,
        backend=backend,
    )
    balance = check_volume_balance(
        system,
        working,
        context,
        backend=backend,
    )

    assert coverage.status == CheckStatus.PASS
    assert balance.status == CheckStatus.PASS


def test_verification_approval_requires_all_checks_pass(tmp_path) -> None:
    system = make_cube_candidate_system()
    context = make_context(tmp_path)
    context_config = p0_config()
    profile = VerificationProfile(
        profile_id="p0-subset",
        required_check_ids=(
            "topology.edge_reversals",
            "topology.shell_closure",
            "block.volumes",
        ),
        maximum_reference_cells=1000,
    )
    object.__setattr__(context_config, "verification_profile", profile)
    context = make_context(tmp_path, config=context_config)
    backend = PythonGeometryBackend(context.config.tolerances)
    service = VerificationService(backend)
    report = service.verify(
        system,
        interfaces=(),
        working=cube_working(system),
        profile=profile,
        context=context,
    )

    approval = service.approve(
        system,
        interfaces=(),
        report=report,
        context=context,
    )
    assert approval.status == OperationStatus.SUCCESS
    assert approval.value is not None
    assert (tmp_path / approval.value.verification_report_ref).exists()


def test_full_p0_system_checks_approve_unit_cube(tmp_path) -> None:
    system = make_cube_candidate_system()
    required_check_ids = (
        "geometry.incidence",
        "geometry.self_intersections",
        "topology.edge_reversals",
        "topology.shell_closure",
        "topology.vertex_neighborhoods",
        "block.volumes",
        "block.connectedness",
        "block.shell_orientation",
        "system.duplicate_blocks",
        "system.interior_overlaps",
        "system.coverage",
        "system.volume_balance",
        "system.interface_consistency",
    )
    config = p0_config()
    profile = VerificationProfile(
        profile_id="p0-system",
        required_check_ids=required_check_ids,
        maximum_reference_cells=1000,
    )
    object.__setattr__(config, "verification_profile", profile)
    context = make_context(tmp_path, config=config)
    backend = PythonGeometryBackend(config.tolerances)
    service = VerificationService(backend)
    report = service.verify(
        system,
        interfaces=(),
        working=cube_working(system),
        profile=profile,
        context=context,
    )
    assert all(check.status == CheckStatus.PASS for check in report.checks)

    approval = service.approve(
        system,
        interfaces=(),
        report=report,
        context=context,
    )
    assert approval.status == OperationStatus.SUCCESS


def test_verification_approval_rejects_not_run_and_revision_mismatch(tmp_path) -> None:
    system = make_cube_candidate_system()
    config = p0_config()
    profile = VerificationProfile(
        profile_id="p0-required",
        required_check_ids=("topology.shell_closure",),
        maximum_reference_cells=100,
    )
    object.__setattr__(config, "verification_profile", profile)
    context = make_context(tmp_path, config=config)
    backend = PythonGeometryBackend(config.tolerances)
    service = VerificationService(backend)

    not_run = VerificationReport(
        profile_id=profile.profile_id,
        model_revision=system.model_revision,
        checks=(
            CheckResult(
                check_id="topology.shell_closure",
                status=CheckStatus.NOT_RUN,
                method="not executed",
            ),
        ),
    )
    approval = service.approve(
        system,
        interfaces=(),
        report=not_run,
        context=context,
    )
    assert approval.status == OperationStatus.FAILED
    assert any(
        diagnostic.code == "INCOMPLETE_VERIFICATION"
        for diagnostic in approval.diagnostics
    )

    mismatch = VerificationReport(
        profile_id=profile.profile_id,
        model_revision="other-revision",
        checks=(
            CheckResult(
                check_id="topology.shell_closure",
                status=CheckStatus.PASS,
                method="test",
            ),
        ),
    )
    approval = service.approve(
        system,
        interfaces=(),
        report=mismatch,
        context=context,
    )
    assert approval.status == OperationStatus.FAILED
    assert any(
        diagnostic.code == "REVISION_MISMATCH"
        for diagnostic in approval.diagnostics
    )


def test_verification_approval_rejects_indeterminate(tmp_path) -> None:
    system = make_cube_candidate_system()
    config = p0_config()
    profile = VerificationProfile(
        profile_id="p0-required-indeterminate",
        required_check_ids=("geometry.self_intersections",),
        maximum_reference_cells=100,
    )
    object.__setattr__(config, "verification_profile", profile)
    context = make_context(tmp_path, config=config)
    service = VerificationService(PythonGeometryBackend(config.tolerances))
    report = VerificationReport(
        profile_id=profile.profile_id,
        model_revision=system.model_revision,
        checks=(
            CheckResult(
                check_id="geometry.self_intersections",
                status=CheckStatus.INDETERMINATE,
                method="test indeterminate",
            ),
        ),
    )

    approval = service.approve(
        system,
        interfaces=(),
        report=report,
        context=context,
    )
    assert approval.status == OperationStatus.FAILED
