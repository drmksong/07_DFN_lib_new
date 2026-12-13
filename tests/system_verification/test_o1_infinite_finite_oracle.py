"""Independent O1 tests for infinite-BSP + finite-joint merging oracle and equivalence."""

from pathlib import Path

import numpy as np
import pytest

from rockblocks.api.public import reconstruct
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceJoint, SourceModel
from rockblocks.geometry.shapes import circle_to_polygon_region, tunnel_profile_to_solid
from rockblocks.verification.reference_oracle import compute_reference_oracle
from tests.fixtures.builders import p0_config, reference_case, system_config, x_joint

pytestmark = [pytest.mark.system_verification, pytest.mark.extension]


def _engine_sorted_volumes(model: SourceModel, out_dir: Path) -> list[float]:
    recon = reconstruct(model, system_config(), output_directory=out_dir)
    assert recon.validated_system is not None, f"Diagnostics: {recon.diagnostics}"
    from rockblocks.adapters.output.metrics import generate_paper_metrics

    metrics = generate_paper_metrics(recon.validated_system).value
    assert metrics is not None
    # Reconstruct individual volumes using backend measure_shell
    from rockblocks.geometry.backend.registry import create_geometry_backend

    backend = create_geometry_backend(system_config()).value
    assert backend is not None
    shells = {s.shell_id: s for s in recon.validated_system.candidate_system.shells}
    vols = []
    for block in recon.validated_system.candidate_system.blocks:
        v = float(
            backend.measure_shell(
                shells[block.outer_shell_id],
                recon.validated_system.candidate_system.arrangement,
            ).value.value
        )
        vols.append(v)
    return sorted(vols)


def _oblique_disc_joint(
    jid: str,
    center: tuple[float, float, float],
    normal: tuple[float, float, float],
    radius: float,
    segments: int = 24,
) -> SourceJoint:
    n = np.asarray(normal, dtype=float)
    n /= np.linalg.norm(n)
    ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    u = ref - float(np.dot(ref, n)) * n
    u /= np.linalg.norm(u)
    v = np.cross(n, u)
    basis = np.column_stack((u, v, n))
    frame = LocalFrame(origin_xyz=np.asarray(center, dtype=float), basis_xyz=basis)
    return SourceJoint(
        source_id=SourceId(jid),
        region=circle_to_polygon_region(frame, radius_m=radius, segments=segments),
    )


def test_o1_infinite_vs_large_finite_joint_equivalence(tmp_path: Path) -> None:
    solid = reference_case("T00").solid
    # 3 intersecting oblique/orthogonal planes
    joints_r20 = (
        _oblique_disc_joint("J1", (0.5, 0.5, 0.5), (1.0, 0.2, 0.1), radius=20.0),
        _oblique_disc_joint("J2", (0.5, 0.5, 0.5), (-0.1, 1.0, 0.3), radius=20.0),
        _oblique_disc_joint("J3", (0.5, 0.5, 0.5), (0.2, -0.2, 1.0), radius=20.0),
    )
    joints_r200 = (
        _oblique_disc_joint("J1", (0.5, 0.5, 0.5), (1.0, 0.2, 0.1), radius=200.0),
        _oblique_disc_joint("J2", (0.5, 0.5, 0.5), (-0.1, 1.0, 0.3), radius=200.0),
        _oblique_disc_joint("J3", (0.5, 0.5, 0.5), (0.2, -0.2, 1.0), radius=200.0),
    )

    oracle_r20 = compute_reference_oracle(solid, joints_r20)
    oracle_r200 = compute_reference_oracle(solid, joints_r200)
    assert oracle_r20.expected_block_count == 8
    assert oracle_r20.expected_block_count == oracle_r200.expected_block_count
    assert oracle_r20.block_volumes_m3 == pytest.approx(oracle_r200.block_volumes_m3, abs=1e-7)
    assert oracle_r20.total_volume_m3 == pytest.approx(1.0, abs=1e-9)

    engine_vols = _engine_sorted_volumes(
        SourceModel(solid=solid, joints=joints_r20, length_unit="m", metadata={}),
        tmp_path / "recon_eq",
    )
    assert len(engine_vols) == oracle_r20.expected_block_count
    assert engine_vols == pytest.approx(oracle_r20.block_volumes_m3, abs=1e-7)


@pytest.mark.parametrize("case_id", ["T00", "T01", "T02", "T03", "T04", "T05"])
def test_o1_reference_cases_match_oracle_and_main_engine(case_id: str, tmp_path: Path) -> None:
    model = reference_case(case_id)
    oracle = compute_reference_oracle(model.solid, model.joints, length_unit=model.length_unit)
    engine_vols = _engine_sorted_volumes(model, tmp_path / f"recon_{case_id}")
    assert len(engine_vols) == oracle.expected_block_count
    assert engine_vols == pytest.approx(oracle.block_volumes_m3, abs=1e-7)
    assert oracle.total_volume_m3 == pytest.approx(1.0, abs=1e-9)


def test_o1_coplanar_split_joints_union_and_partial_dead_end_merge() -> None:
    solid = reference_case("T00").solid
    # Two coplanar finite half-joints at x=0.5 covering y in [0, 0.5] and [0.5, 1.0]
    j_left = x_joint("J_LEFT", 0.5, y_limits=(-0.1, 0.5), z_limits=(-0.1, 1.1))
    j_right = x_joint("J_RIGHT", 0.5, y_limits=(0.5, 1.1), z_limits=(-0.1, 1.1))
    oracle_full = compute_reference_oracle(solid, (j_left, j_right))
    assert oracle_full.expected_block_count == 2
    assert oracle_full.block_volumes_m3 == pytest.approx((0.5, 0.5), abs=1e-9)

    # Gap between y=0.4 and y=0.6 leaves rock connected -> merged into 1 block
    j_gap_a = x_joint("J_GAP_A", 0.5, y_limits=(-0.1, 0.4), z_limits=(-0.1, 1.1))
    j_gap_b = x_joint("J_GAP_B", 0.5, y_limits=(0.6, 1.1), z_limits=(-0.1, 1.1))
    oracle_merged = compute_reference_oracle(solid, (j_gap_a, j_gap_b))
    assert oracle_merged.expected_block_count == 1
    assert oracle_merged.block_volumes_m3 == pytest.approx((1.0,), abs=1e-9)


def test_o1_oracle_with_convex_excavation_slab_and_notch() -> None:
    solid = reference_case("T00").solid
    # Slab 0.4 <= x <= 0.6 splits into 2 blocks of 0.4 m^3 each
    slab = tunnel_profile_to_solid(
        tunnel_polygon_xz_m=np.array([[-0.1, -0.75], [0.1, -0.75], [0.1, 0.75], [-0.1, 0.75]], dtype=float),
        length=1.5,
        axis="y",
        center=(0.5, 0.5, 0.5),
    )
    oracle_slab = compute_reference_oracle(solid, (), excavation_solid=slab)
    assert oracle_slab.expected_block_count == 2
    assert oracle_slab.block_volumes_m3 == pytest.approx((0.4, 0.4), abs=1e-9)

    # Corner notch [0.5, 1.5] x [0.5, 1.5] x [-0.5, 1.5] leaves 1 connected L-shaped block of 0.75 m^3
    notch = tunnel_profile_to_solid(
        tunnel_polygon_xz_m=np.array([[-0.5, -1.0], [0.5, -1.0], [0.5, 1.0], [-0.5, 1.0]], dtype=float),
        length=1.0,
        axis="y",
        center=(1.0, 1.0, 0.5),
    )
    oracle_notch = compute_reference_oracle(solid, (), excavation_solid=notch)
    assert oracle_notch.expected_block_count == 1
    assert oracle_notch.block_volumes_m3 == pytest.approx((0.75,), abs=1e-9)
