"""M2 tests: merged finite-joint 3D CandidateBlockSystem extraction vs Method 2 B-Rep."""

from __future__ import annotations

from pathlib import Path

import pytest

from rockblocks.adapters.input.model_io import JsonModelReader
from rockblocks.api.public import _context, _prepare_backend, reconstruct
from rockblocks.application.paper_pipeline import load_paper_run_config
from rockblocks.domain.enums import CheckStatus, OperationStatus
from rockblocks.normalization.service import NormalizationService
from rockblocks.topology.interfaces import InterfaceBuilder
from rockblocks.verification.block_checks import check_block_volumes
from rockblocks.verification.reference_oracle import (
    build_merged_finite_candidate_system,
    compute_reference_oracle,
)
from rockblocks.verification.service import VerificationService
from tests.fixtures.builders import reference_case, system_config


def _block_volumes(system, config, tmp_dir: Path) -> list[float]:
    ctx = _context(config, tmp_dir)
    backend = _prepare_backend(config).value
    assert backend is not None
    res = check_block_volumes(system, ctx, backend=backend)
    assert res.status == OperationStatus.SUCCESS or res.status == CheckStatus.PASS
    shells_by_id = {int(s.shell_id): s for s in system.shells}
    out: list[float] = []
    for block in system.blocks:
        vol = float(
            backend.measure_shell(
                shells_by_id[int(block.outer_shell_id)],
                system.arrangement,
            ).value.value
        )
        for cav_id in block.cavity_shell_ids:
            vol += float(
                backend.measure_shell(
                    shells_by_id[int(cav_id)],
                    system.arrangement,
                ).value.value
            )
        out.append(vol)
    return sorted(out)


@pytest.mark.parametrize("case_id", ("T00", "T01", "T02", "T03", "T04", "T05", "T06"))
def test_m2_method1_merged_finite_matches_method2_brep(
    tmp_path: Path,
    case_id: str,
) -> None:
    cfg = system_config()
    src = reference_case(case_id)

    # Method 2: finite B-Rep reconstruct
    recon = reconstruct(src, cfg, output_directory=tmp_path / f"{case_id}_m2")
    assert recon.status == OperationStatus.SUCCESS
    assert recon.candidate_system is not None

    # Method 1: infinite BSP + finite-extent merge -> 3D CandidateBlockSystem
    ctx = _context(cfg, tmp_path / f"{case_id}_m1")
    backend = _prepare_backend(cfg).value
    assert backend is not None
    working = NormalizationService(backend).prepare(src, cfg.normalization_policy, ctx).value
    assert working is not None

    cs_m1 = build_merged_finite_candidate_system(
        working,
        tolerance=cfg.tolerances.position_residual_m,
        volume_tolerance=cfg.tolerances.degenerate_volume_m3,
    )
    ifaces = InterfaceBuilder().build(cs_m1, working, ctx)
    assert ifaces.status == OperationStatus.SUCCESS, ifaces.diagnostics
    assert ifaces.value is not None

    report = VerificationService(backend).verify(
        cs_m1,
        ifaces.value,
        working,
        cfg.verification_profile,
        ctx,
        source_model=src,
    )
    failed = [c for c in report.checks if c.status != CheckStatus.PASS]
    assert not failed, [(c.check_id, c.status, c.diagnostics) for c in failed]

    assert len(cs_m1.blocks) == len(recon.candidate_system.blocks)
    vols_m1 = _block_volumes(cs_m1, cfg, tmp_path / f"{case_id}_v1")
    vols_m2 = _block_volumes(recon.candidate_system, cfg, tmp_path / f"{case_id}_v2")
    assert vols_m1 == pytest.approx(vols_m2, rel=1e-6, abs=1e-9)


def test_m2_tundemo_204_merged_finite_matches_oracle_count_and_interfaces(
    tmp_path: Path,
) -> None:
    cfg = load_paper_run_config(None)
    bundle = JsonModelReader().read_bundle(
        Path("examples/example_hdcloudjnt_tundemo_204.json")
    ).value
    assert bundle is not None
    src = bundle.source_model

    oracle = compute_reference_oracle(
        src.solid,
        src.joints,
        length_unit=src.length_unit,
    )

    ctx = _context(cfg, tmp_path / "m2_204")
    backend = _prepare_backend(cfg).value
    assert backend is not None
    working = NormalizationService(backend).prepare(src, cfg.normalization_policy, ctx).value
    assert working is not None

    cs_m1 = build_merged_finite_candidate_system(
        working,
        tolerance=cfg.tolerances.position_residual_m,
        volume_tolerance=cfg.tolerances.degenerate_volume_m3,
    )
    assert len(cs_m1.blocks) == oracle.expected_block_count
    ifaces = InterfaceBuilder().build(cs_m1, working, ctx)
    assert ifaces.status == OperationStatus.SUCCESS, ifaces.diagnostics
