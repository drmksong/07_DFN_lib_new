"""Backend equivalence verification placeholders (SV-B01..SV-B04).

Per spec/04_Test_Verification.md §18 and spec/99. 정합성 검토결과.md §3,
the current release runs on the single PythonGeometryBackend profile
(float64_residual_guarded). These tests remain explicitly SKIPPED until the
Phase 5 (Gate G) C++ native backend / exact predicate backend is introduced.

Do NOT interpret SKIPPED as backend equivalence PASS.
"""

from __future__ import annotations

import pytest

pytestmark = [
    pytest.mark.system_verification,
    pytest.mark.extension,
    pytest.mark.native,
]

_SKIP_REASON = (
    "Phase 5 (Gate G) C++ native backend not yet implemented; "
    "current release uses PythonGeometryBackend single-backend profile. "
    "Do not interpret SKIPPED as backend equivalence PASS."
)


@pytest.mark.skip(reason=_SKIP_REASON)
def test_sv_b01_basic_geometry_operations_equivalence() -> None:
    """SV-B01: Compare basic geometry operations across Python and C++ backends.

    Spec: spec/04_Test_Verification.md §18 (SV-B01 — 기본 연산).
    Checks plane relations, finite intersections, point/line contacts,
    point-in-block classification, shell measurements, and failure/uncertain
    status consistency once the Phase 5 native backend is registered.
    """


@pytest.mark.skip(reason=_SKIP_REASON)
def test_sv_b02_reference_cases_equivalence() -> None:
    """SV-B02: Compare all shared reference cases across Python and C++ backends.

    Spec: spec/04_Test_Verification.md §18 (SV-B02 — 전체 기준 사례).
    Checks identical volume partitions, adjacency graphs, source-attribution
    semantics, and measurements within tolerance (independent of raw IDs or
    array ordering).
    """


@pytest.mark.skip(reason=_SKIP_REASON)
def test_sv_b03_numerical_predicate_divergence_policy() -> None:
    """SV-B03: Verify divergence recording and UNCERTAIN guard across backends.

    Spec: spec/04_Test_Verification.md §18 (SV-B03 — 의미가 다른 수치 판정).
    P0/single-backend skip policy: skipped explicitly while no exact predicate
    or C++ native backend is registered. Once enabled (Gate E/G), floating-point
    disagreements on boundary cases (UT-GEO-011, SV-C03, SV-D01, SV-D02) must
    return UNCERTAIN rather than approving an inconsistent SUCCESS partition.
    """


@pytest.mark.skip(reason=_SKIP_REASON)
def test_sv_b04_native_memory_contract() -> None:
    """SV-B04: Verify C++ native array ownership and ABI memory contract.

    Spec: spec/04_Test_Verification.md §18 (SV-B04 — 메모리 계약).
    Checks input immutability, returned array lifetime, invalid shape/dtype
    rejection, empty array handling, exception translation, and non-contiguous
    array copy/reject policy once the Phase 5 C++ binding exists.
    """
