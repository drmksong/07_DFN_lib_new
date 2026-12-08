"""Independent P1-04 unit tests for multi-surface vertices, collinear edges, and Stage B."""

from dataclasses import replace

import numpy as np
import pytest

from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceJoint, SourceModel
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.api.public import reconstruct
from tests.fixtures.builders import p0_config, reference_case, system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _p1_multi_config():
    base = system_config()
    return replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            multi_surface_vertices=True,
            multi_surface_edges=True,
        ),
    )


def _plane_joint(
    source_id: str,
    origin: tuple[float, float, float],
    normal: tuple[float, float, float],
    *,
    half_extent: float = 2.0,
) -> SourceJoint:
    n = np.asarray(normal, dtype=float)
    n = n / np.linalg.norm(n)
    ref = np.array([1.0, 0.0, 0.0], dtype=float)
    if abs(float(np.dot(n, ref))) > 0.9:
        ref = np.array([0.0, 1.0, 0.0], dtype=float)
    u = np.cross(n, ref)
    u = u / np.linalg.norm(u)
    v = np.cross(n, u)
    basis = np.column_stack([u, v, n])
    loop = np.array(
        [
            [-half_extent, -half_extent],
            [half_extent, -half_extent],
            [half_extent, half_extent],
            [-half_extent, half_extent],
        ],
        dtype=float,
    )
    return SourceJoint(
        source_id=SourceId(source_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.asarray(origin, dtype=float),
                basis_xyz=basis,
            ),
            outer_loop_uv=loop,
        ),
    )


def test_stage_b_propagates_multi_surface_capabilities_to_backend() -> None:
    p0_cfg = p0_config()
    p0_backend = create_geometry_backend(p0_cfg).value
    assert p0_backend is not None
    p0_caps = p0_backend.capabilities
    assert not p0_caps.multi_surface_vertices
    assert not p0_caps.multi_surface_edges

    p1_cfg = _p1_multi_config()
    p1_backend = create_geometry_backend(p1_cfg).value
    assert p1_backend is not None
    p1_caps = p1_backend.capabilities
    assert p1_caps.multi_surface_vertices
    assert p1_caps.multi_surface_edges


def test_p1_04_four_plane_residual_uncertainty_band_returns_uncertain(
    tmp_path,
) -> None:
    cfg = _p1_multi_config()
    base_solid = reference_case("T01").solid
    eps = cfg.tolerances.position_residual_m  # 1e-8
    # 4th plane shifted by 5 * eps along its normal -> inside (eps, 10*eps] uncertainty band
    shift = 5.0 * eps / np.sqrt(3.0)
    joints = (
        _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
        _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
        _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
        _plane_joint("J3", (0.5 + shift, 0.5 + shift, 0.5 + shift), (1.0, 1.0, 1.0)),
    )
    model = SourceModel(
        solid=base_solid,
        joints=joints,
        length_unit="m",
        metadata={"case": "P1-04-uncertain-band"},
    )
    result = reconstruct(model, cfg, output_directory=tmp_path / "uncertain_band")
    assert result.status == OperationStatus.UNCERTAIN


def test_p1_04_four_plane_separated_beyond_10_epsilon_separates_cleanly(
    tmp_path,
) -> None:
    cfg = _p1_multi_config()
    base_solid = reference_case("T01").solid
    # 4th plane shifted by 1e-3 m (> 10 * eps) -> distinct vertices, 15 blocks
    shift = 1.0e-3 / np.sqrt(3.0)
    joints = (
        _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
        _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
        _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
        _plane_joint("J3", (0.5 + shift, 0.5 + shift, 0.5 + shift), (1.0, 1.0, 1.0)),
    )
    model = SourceModel(
        solid=base_solid,
        joints=joints,
        length_unit="m",
        metadata={"case": "P1-04-separated"},
    )
    result = reconstruct(model, cfg, output_directory=tmp_path / "separated")
    assert result.status == OperationStatus.SUCCESS
    assert result.validated_system is not None
    assert len(result.validated_system.candidate_system.blocks) == 15
