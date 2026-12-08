"""Independent P1-03 unit tests for 2D coplanar overlay, convex decomposition, and capabilities."""

from dataclasses import replace

import numpy as np
import pytest

from rockblocks.application.config import Capabilities, validate_config
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.domain.geometry import LocalFrame, PolygonRegion
from rockblocks.domain.ids import SourceId, SurfaceId
from rockblocks.domain.provenance import SourceReference
from rockblocks.domain.working import CuttingSurface
from rockblocks.geometry.backend.registry import create_geometry_backend
from rockblocks.normalization.coplanar import (
    convex_polygon_intersection,
    overlay_coplanar_surfaces,
)
from tests.fixtures.builders import p0_config, system_config

pytestmark = [pytest.mark.unit, pytest.mark.extension]


def _z_plane_surface(
    surface_id: int,
    loop_uv: list[tuple[float, float]],
    source_ids: tuple[str, ...],
    *,
    z: float = 0.5,
    roles: frozenset[BoundaryRole] = frozenset((BoundaryRole.JOINT_INTERFACE,)),
    flip_normal: bool = False,
) -> CuttingSurface:
    basis = np.eye(3, dtype=float)
    uv = np.asarray(loop_uv, dtype=float)
    if flip_normal:
        basis = np.diag([1.0, -1.0, -1.0])
        uv = np.column_stack([uv[:, 0], -uv[:, 1]])
    return CuttingSurface(
        surface_id=SurfaceId(surface_id),
        region=PolygonRegion(
            frame=LocalFrame(
                origin_xyz=np.array([0.0, 0.0, z], dtype=float),
                basis_xyz=basis,
            ),
            outer_loop_uv=uv,
        ),
        source=SourceReference(source_ids=tuple(SourceId(sid) for sid in source_ids)),
        boundary_roles=roles,
    )


def _polygon_area(loop: np.ndarray) -> float:
    x = loop[:, 0]
    y = loop[:, 1]
    return 0.5 * abs(float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)))


def _coplanar_cfg():
    base = system_config()
    return replace(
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


def test_coplanar_overlay_merges_duplicate_patches_and_preserves_sources() -> None:
    cfg = _coplanar_cfg()
    backend_res = create_geometry_backend(cfg)
    assert backend_res.value is not None

    s0 = _z_plane_surface(
        0,
        [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        ("J0",),
        roles=frozenset((BoundaryRole.JOINT_INTERFACE,)),
    )
    s1 = _z_plane_surface(
        1,
        [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0)],
        ("B_TOP",),
        roles=frozenset((BoundaryRole.ORIGINAL_EXTERIOR,)),
    )

    res = overlay_coplanar_surfaces((s0, s1), backend_res.value, cfg.tolerances.position_residual_m)
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    assert len(res.value) == 1
    merged = res.value[0]
    assert set(str(sid) for sid in merged.source.source_ids) == {"B_TOP", "J0"}
    assert BoundaryRole.ORIGINAL_EXTERIOR in merged.boundary_roles
    assert BoundaryRole.JOINT_INTERFACE in merged.boundary_roles
    assert _polygon_area(merged.region.outer_loop_uv) == pytest.approx(1.0)


def test_coplanar_overlay_partial_overlap_decomposes_into_convex_cells_with_sources() -> None:
    cfg = _coplanar_cfg()
    backend_res = create_geometry_backend(cfg)
    assert backend_res.value is not None

    # Horizontal bar [0, 1] x [0.25, 0.75] (area 0.5)
    # Vertical bar [0.25, 0.75] x [0, 1] (area 0.5)
    # Union area = 0.5 + 0.5 - 0.25 = 0.75 (non-convex cross)
    h_bar = _z_plane_surface(
        0,
        [(0.0, 0.25), (1.0, 0.25), (1.0, 0.75), (0.0, 0.75)],
        ("J_H",),
    )
    v_bar = _z_plane_surface(
        1,
        [(0.25, 0.0), (0.75, 0.0), (0.75, 1.0), (0.25, 1.0)],
        ("J_V",),
    )

    res = overlay_coplanar_surfaces(
        (h_bar, v_bar),
        backend_res.value,
        cfg.tolerances.position_residual_m,
    )
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    cells = res.value
    assert len(cells) >= 3
    total_area = sum(_polygon_area(cell.region.outer_loop_uv) for cell in cells)
    assert total_area == pytest.approx(0.75, abs=1e-9)

    all_sources = set()
    for cell in cells:
        all_sources.update(str(sid) for sid in cell.source.source_ids)
        assert len(cell.source.source_ids) >= 1
    assert all_sources == {"J_H", "J_V"}


def test_coplanar_overlay_invariant_to_reversed_loop_and_reversed_normal() -> None:
    cfg = _coplanar_cfg()
    backend_res = create_geometry_backend(cfg)
    assert backend_res.value is not None
    eps = cfg.tolerances.position_residual_m

    a = _z_plane_surface(0, [(0.0, 0.0), (0.7, 0.0), (0.7, 1.0), (0.0, 1.0)], ("J0",))
    b = _z_plane_surface(1, [(0.3, 0.0), (1.0, 0.0), (1.0, 1.0), (0.3, 1.0)], ("J1",))
    res_ref = overlay_coplanar_surfaces((a, b), backend_res.value, eps)
    assert res_ref.status == OperationStatus.SUCCESS and res_ref.value is not None

    b_rev = _z_plane_surface(
        1,
        list(reversed([(0.3, 0.0), (1.0, 0.0), (1.0, 1.0), (0.3, 1.0)])),
        ("J1",),
        flip_normal=True,
    )
    res_flipped = overlay_coplanar_surfaces((b_rev, a), backend_res.value, eps)
    assert res_flipped.status == OperationStatus.SUCCESS and res_flipped.value is not None

    area_ref = sum(_polygon_area(s.region.outer_loop_uv) for s in res_ref.value)
    area_flipped = sum(_polygon_area(s.region.outer_loop_uv) for s in res_flipped.value)
    assert area_ref == pytest.approx(1.0, abs=1e-9)
    assert area_flipped == pytest.approx(1.0, abs=1e-9)


def test_coplanar_overlay_multiple_coplanar_groups_have_unique_surface_ids() -> None:
    cfg = _coplanar_cfg()
    backend_res = create_geometry_backend(cfg)
    assert backend_res.value is not None
    eps = cfg.tolerances.position_residual_m

    # Group 1 on z = 0.25 (overlapping partial patches)
    g1_a = _z_plane_surface(0, [(0.0, 0.0), (0.7, 0.0), (0.7, 1.0), (0.0, 1.0)], ("G1A",), z=0.25)
    g1_b = _z_plane_surface(1, [(0.3, 0.0), (1.0, 0.0), (1.0, 1.0), (0.3, 1.0)], ("G1B",), z=0.25)
    # Group 2 on z = 0.75 (overlapping partial patches)
    g2_a = _z_plane_surface(2, [(0.0, 0.0), (0.7, 0.0), (0.7, 1.0), (0.0, 1.0)], ("G2A",), z=0.75)
    g2_b = _z_plane_surface(3, [(0.3, 0.0), (1.0, 0.0), (1.0, 1.0), (0.3, 1.0)], ("G2B",), z=0.75)

    res = overlay_coplanar_surfaces((g1_a, g1_b, g2_a, g2_b), backend_res.value, eps)
    assert res.status == OperationStatus.SUCCESS
    assert res.value is not None
    ids = [int(surface.surface_id) for surface in res.value]
    assert len(ids) == len(set(ids)), f"Duplicate SurfaceId detected across groups: {ids}"


def test_stage_b_blocks_coplanar_consolidation_without_capability() -> None:
    base = p0_config()
    invalid_cfg = replace(
        base,
        requested_capabilities=replace(
            base.requested_capabilities,
            coplanar_overlaps=False,
        ),
        normalization_policy=replace(
            base.normalization_policy,
            allow_coplanar_consolidation=True,
        ),
    )
    diagnostics = validate_config(invalid_cfg)
    assert any(d.code == "INVALID_CONFIGURATION" for d in diagnostics)
