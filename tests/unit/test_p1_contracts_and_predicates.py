"""Independent P1-01 unit tests for P1 contracts, config validation, and exact predicates."""

from dataclasses import replace
import math
from pathlib import Path

import numpy as np
import pytest

from rockblocks.application.config import validate_config
from rockblocks.domain.working import WorkingModel
from rockblocks.geometry._exact_predicates import (
    ccw_exact,
    ccw_hybrid,
    plane_sign_exact,
    point_in_polygon_exact,
    segment_intersect_exact,
)
from rockblocks.normalization.policy import NormalizationPolicy
from rockblocks.repair.policy import RepairPolicy
from tests.fixtures.builders import p0_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def test_p1_01_exact_predicates_collinear_rotated_and_large_coords() -> None:
    # Collinear, CCW, CW
    assert ccw_exact((0.0, 0.0), (1.0, 1.0), (2.0, 2.0)) == 0
    assert ccw_exact((0.0, 0.0), (1.0, 0.0), (0.0, 1.0)) == 1
    assert ccw_exact((0.0, 0.0), (0.0, 1.0), (1.0, 0.0)) == -1

    # Rotated near-collinear precision check
    angle = math.radians(37.0)
    ux, uy = math.cos(angle), math.sin(angle)
    a = (0.0, 0.0)
    b = (ux, uy)
    c_left = (2.0 * ux - 1e-13 * uy, 2.0 * uy + 1e-13 * ux)
    c_right = (2.0 * ux + 1e-13 * uy, 2.0 * uy - 1e-13 * ux)
    assert ccw_exact(a, b, c_left) == 1
    assert ccw_exact(a, b, c_right) == -1

    # Adversarial [P1-01-E3]: large coordinate offset + tiny triangle where float64 subtraction loses precision
    base = 9000.0
    la = (base, base)
    lb = (base + 1e-3, base + 1e-3)
    lc = (base + 2e-3, base + 2e-3 + 1e-11)
    assert ccw_hybrid(la, lb, lc, 1e-12) == ccw_exact(la, lb, lc)

    # Segment intersection exact
    assert segment_intersect_exact((0.0, 0.0), (2.0, 2.0), (0.0, 2.0), (2.0, 0.0))
    assert segment_intersect_exact((0.0, 0.0), (1.0, 0.0), (1.0, 0.0), (2.0, 0.0))
    assert not segment_intersect_exact((0.0, 0.0), (1.0, 0.0), (1.5, 0.0), (2.5, 0.0))

    # Point in polygon exact
    square = ((0.0, 0.0), (2.0, 0.0), (2.0, 2.0), (0.0, 2.0))
    assert point_in_polygon_exact((1.0, 1.0), square) == 1
    assert point_in_polygon_exact((0.0, 1.0), square) == 0
    assert point_in_polygon_exact((0.0, 0.0), square) == 0
    assert point_in_polygon_exact((3.0, 1.0), square) == -1

    # Plane sign exact
    assert plane_sign_exact((0.0, 0.0, 1.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)) == 1
    assert plane_sign_exact((5.0, -3.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)) == 0
    assert plane_sign_exact((0.0, 0.0, -1e-14), (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)) == -1


def test_p1_01_normalization_policy_and_working_model_origin_shift() -> None:
    p0_norm = NormalizationPolicy("p0", False, False, False, True)
    assert p0_norm.allow_origin_shift is False

    p1_norm = NormalizationPolicy(
        "p1-shift",
        allow_coordinate_changes=True,
        allow_vertex_snapping=False,
        allow_coplanar_consolidation=False,
        require_source_compatibility=True,
        allow_origin_shift=True,
    )
    assert p1_norm.allow_origin_shift is True

    wm_default = WorkingModel("rev-1", (), "source", ())
    assert wm_default.origin_shift_xyz is None

    wm_shifted = WorkingModel(
        "rev-1",
        (),
        "source",
        (),
        origin_shift_xyz=(1.0e6, -1.0e6, 1.0e6),
    )
    assert wm_shifted.origin_shift_xyz == (1.0e6, -1.0e6, 1.0e6)

    # [P1-01-E5]: non-finite or invalid-length origin_shift_xyz must be rejected
    with pytest.raises(ValueError):
        WorkingModel(
            "rev-1",
            (),
            "source",
            (),
            origin_shift_xyz=(float("nan"), 0.0, 0.0),
        )
    with pytest.raises(ValueError):
        WorkingModel(
            "rev-1",
            (),
            "source",
            (),
            origin_shift_xyz=(1.0, 2.0),  # type: ignore[arg-type]
        )


def test_p1_01_validate_config_p1_rules() -> None:
    base = p0_config()

    # allow_origin_shift=True requires allow_coordinate_changes=True
    bad_shift = replace(
        base,
        normalization_policy=replace(
            base.normalization_policy,
            allow_coordinate_changes=False,
            allow_origin_shift=True,
        ),
    )
    assert any(d.code == "INVALID_CONFIGURATION" for d in validate_config(bad_shift))

    ok_shift = replace(
        base,
        normalization_policy=replace(
            base.normalization_policy,
            allow_coordinate_changes=True,
            allow_origin_shift=True,
        ),
    )
    assert validate_config(ok_shift) == ()

    # [P1-01-E2a]: allow_coplanar_consolidation=True with coplanar_overlaps=True must be valid in P1
    ok_coplanar = replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            coplanar_overlaps=True,
        ),
        normalization_policy=replace(
            base.normalization_policy,
            allow_coplanar_consolidation=True,
        ),
    )
    assert validate_config(ok_coplanar) == ()

    # P0 profile (coplanar_overlaps=False) still rejects allow_coplanar_consolidation=True
    bad_p0_coplanar = replace(
        base,
        normalization_policy=replace(
            base.normalization_policy,
            allow_coplanar_consolidation=True,
        ),
    )
    assert any(d.code == "INVALID_CONFIGURATION" for d in validate_config(bad_p0_coplanar))

    # P1 RepairPolicy: maximum_attempts > 2 and unknown op codes rejected
    p1_caps = replace(base.requested_capabilities, multi_surface_vertices=True)
    bad_attempts = replace(
        base,
        requested_capabilities=p1_caps,
        repair_policy=RepairPolicy(
            "p1-r",
            enabled=True,
            maximum_attempts=3,
            maximum_displacement_m=1e-6,
            allowed_operation_codes=("RECOMPUTE_SHARED_VERTEX",),
        ),
    )
    assert any(d.code == "INVALID_CONFIGURATION" for d in validate_config(bad_attempts))

    bad_ops = replace(
        base,
        requested_capabilities=p1_caps,
        repair_policy=RepairPolicy(
            "p1-r",
            enabled=True,
            maximum_attempts=2,
            maximum_displacement_m=1e-6,
            allowed_operation_codes=("SNAP_ALL",),
        ),
    )
    assert any(d.code == "INVALID_CONFIGURATION" for d in validate_config(bad_ops))

    # [P1-01-E2b]: maximum_displacement_m > snap_limit_m must be rejected in P1
    bad_disp = replace(
        base,
        requested_capabilities=p1_caps,
        repair_policy=RepairPolicy(
            "p1-r",
            enabled=True,
            maximum_attempts=2,
            maximum_displacement_m=base.tolerances.snap_limit_m * 2.0,
            allowed_operation_codes=("RECOMPUTE_SHARED_VERTEX",),
        ),
    )
    assert any(d.code == "INVALID_CONFIGURATION" for d in validate_config(bad_disp))

    ok_repair = replace(
        base,
        requested_capabilities=p1_caps,
        repair_policy=RepairPolicy(
            "p1-r",
            enabled=True,
            maximum_attempts=2,
            maximum_displacement_m=base.tolerances.snap_limit_m,
            allowed_operation_codes=("RECOMPUTE_SHARED_VERTEX", "ALIGN_COPLANAR_BOUNDARY"),
        ),
    )
    assert validate_config(ok_repair) == ()


def test_check_source_model_origin_shift_accepts_large_translation_and_rejects_large_span(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    from rockblocks.application.context import CancellationToken, RunContext
    from rockblocks.domain.enums import CheckStatus
    from rockblocks.normalization.policy import NormalizationPolicy
    from rockblocks.observability.artifacts import FileArtifactStore
    from rockblocks.observability.events import LoggingEventSink
    from rockblocks.verification.input_checks import check_source_model
    from tests.fixtures.builders import p0_config, reference_case, transform_model

    t02 = reference_case("T02")
    shifted = transform_model(t02, translation=(1.0e6, -1.0e6, 1.0e6))

    p0_check = check_source_model(shifted)
    assert p0_check.status == CheckStatus.INDETERMINATE
    assert any(d.code == "UNCERTAIN_COORDINATE_RANGE" for d in p0_check.diagnostics)

    base_cfg = p0_config()
    cfg = replace(
        base_cfg,
        normalization_policy=replace(
            base_cfg.normalization_policy,
            allow_coordinate_changes=True,
            allow_origin_shift=True,
        ),
    )
    context = RunContext(
        run_id="p1-02-check",
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / "artifacts_pass"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    p1_check = check_source_model(shifted, context)
    assert p1_check.status == CheckStatus.PASS

    huge = transform_model(t02, scale=2.5e4, translation=(1.0e6, 0.0, 0.0))
    huge_context = RunContext(
        run_id="p1-02-check-huge",
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / "artifacts_huge"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    huge_check = check_source_model(huge, huge_context)
    assert huge_check.status == CheckStatus.INDETERMINATE
    assert any(d.code == "UNCERTAIN_COORDINATE_RANGE" for d in huge_check.diagnostics)


def test_normalization_service_origin_shift_records_center_and_change_record(
    tmp_path: Path,
) -> None:
    from dataclasses import replace

    from rockblocks.application.context import CancellationToken, RunContext
    from rockblocks.domain.enums import OperationStatus
    from rockblocks.geometry.backend.registry import create_geometry_backend
    from rockblocks.normalization.policy import NormalizationPolicy
    from rockblocks.normalization.service import NormalizationService
    from rockblocks.observability.artifacts import FileArtifactStore
    from rockblocks.observability.events import LoggingEventSink
    from tests.fixtures.builders import p0_config, reference_case, transform_model

    t02 = reference_case("T02")
    shifted = transform_model(t02, translation=(1.0e6, -1.0e6, 1.0e6))
    base_cfg = p0_config()
    policy = replace(
        base_cfg.normalization_policy,
        allow_coordinate_changes=True,
        allow_origin_shift=True,
    )
    cfg = replace(base_cfg, normalization_policy=policy)
    backend_res = create_geometry_backend(cfg)
    assert backend_res.value is not None
    service = NormalizationService(backend_res.value)

    ctx_shifted = RunContext(
        run_id="p1-02-norm-shifted",
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / "norm_shifted"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    res_shifted = service.prepare(shifted, policy, ctx_shifted)
    assert res_shifted.status == OperationStatus.SUCCESS
    assert res_shifted.value is not None
    working = res_shifted.value
    assert working.origin_shift_xyz == pytest.approx((1.0e6 + 0.5, -1.0e6 + 0.5, 1.0e6 + 0.5))
    assert any(rec.operation_code == "ORIGIN_SHIFT" for rec in working.change_records)
    for surface in working.surfaces:
        assert max(abs(float(v)) for v in surface.region.frame.origin_xyz) <= 1.0

    ctx_local = RunContext(
        run_id="p1-02-norm-local",
        config=cfg,
        artifact_store=FileArtifactStore(tmp_path / "norm_local"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    res_local = service.prepare(t02, policy, ctx_local)
    assert res_local.status == OperationStatus.SUCCESS
    assert res_local.value is not None
    assert res_local.value.origin_shift_xyz is None
    assert not any(
        rec.operation_code == "ORIGIN_SHIFT" for rec in res_local.value.change_records
    )

    bad_policy = replace(
        base_cfg.normalization_policy,
        allow_coordinate_changes=False,
        allow_origin_shift=True,
    )
    bad_cfg = replace(base_cfg, normalization_policy=bad_policy)
    ctx_bad = RunContext(
        run_id="p1-02-norm-bad",
        config=bad_cfg,
        artifact_store=FileArtifactStore(tmp_path / "norm_bad"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    res_bad = service.prepare(shifted, bad_policy, ctx_bad)
    assert res_bad.status == OperationStatus.FAILED
    assert any(d.code == "INVALID_CONFIGURATION" for d in res_bad.diagnostics)
