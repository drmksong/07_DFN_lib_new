"""Regression test REG-001: SV-M01 with allow_multi_pair=True and multi_surface_edges=False.

Verifies that BlockTracer.trace_shells does not leak the reverse use of
source_face_use into primary edge candidates when nonmanifold_contacts=True
activates allow_multi_pair while multi_surface_edges remains False.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.enums import CheckStatus, OperationStatus
from tests.fixtures.assertions import block_volumes
from tests.fixtures.builders import system_config
from tests.system_verification.multiple_shells.test_p2_multiple_shells import (
    _sv_m01_model,
)

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def test_reg_001_sv_m01_nonmanifold_without_multi_surface_edges_succeeds(
    tmp_path: Path,
) -> None:
    """REG-001: SV-M01 must return SUCCESS (2 blocks, total 1.0 m^3), not UNSUPPORTED."""
    base = system_config()
    cfg = replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            multiple_shells=True,
            nonmanifold_contacts=True,
            multi_surface_edges=False,
        ),
    )
    out_dir = tmp_path / "reg_001_sv_m01"

    result = reconstruct(_sv_m01_model(), cfg, output_directory=out_dir)

    assert result.status == OperationStatus.SUCCESS, result.diagnostics
    assert not any(
        d.code == "UNSUPPORTED_COPLANAR_OVERLAP" for d in result.diagnostics
    )
    assert result.validated_system is not None
    assert result.verification_report_ref is not None
    report_data = json.loads(
        (out_dir / result.verification_report_ref).read_text(encoding="utf-8")
    )
    assert report_data["checks"]
    assert all(
        check["status"] == CheckStatus.PASS.value
        for check in report_data["checks"]
    )

    blocks = result.validated_system.candidate_system.blocks
    assert len(blocks) == 2
    cavity_blocks = [b for b in blocks if b.cavity_shell_ids]
    assert len(cavity_blocks) == 1
    assert len(cavity_blocks[0].cavity_shell_ids) == 1

    vols = sorted(block_volumes(result, cfg))
    assert vols == pytest.approx([1.0 / 48.0, 47.0 / 48.0], abs=1e-9)
    assert sum(vols) == pytest.approx(1.0, abs=1e-9)
