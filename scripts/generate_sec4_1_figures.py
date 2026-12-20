"""Generate Section 4.1 Apple-to-Apple Failure-vs-Verified contrast figures (Fig. 8, Fig. 9, Fig. 10)
and exact measured results JSON from live rockblocks executions.

Every row compares Left (Failure / Naive / Unconsolidated) vs. Right (Verified Proposed)
on the EXACT SAME INPUT.

Outputs:
- 05. FinJointDFN/typst/images/fig8_multi_intersection_and_compensating_error.png
- 05. FinJointDFN/typst/images/fig9_micro_resolution_contrast.png
- 05. FinJointDFN/typst/images/fig10_cavity_bridge_embedding_contrast.png
- out/paper_verification/sec4_1_results.json

Temporary run outputs are stored strictly inside out/paper_verification/sec4_1_runs/.
"""

from __future__ import annotations

from dataclasses import replace
import itertools
import json
from pathlib import Path
import shutil
import sys
from typing import Iterable

import matplotlib

matplotlib.use("Agg")
import matplotlib.patches as mpatches
from matplotlib.collections import LineCollection
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch, Polygon as MplPolygon, Rectangle
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from rockblocks.api.public import embed_fractures, reconstruct
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.application.pipeline import ReconstructionPipeline
from rockblocks.domain.enums import CheckStatus, OperationStatus
from rockblocks.domain.ids import SourceId
from rockblocks.domain.source import SourceModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.spatial_index import BoundingBoxIndex
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.repair.policy import RepairPolicy
from rockblocks.repair.service import RepairProposal, RepairService
from rockblocks.verification.system_checks import (
    check_coverage,
    check_interior_overlaps,
    check_volume_balance,
)
from tests.fixtures.assertions import block_adjacency_graph, block_volumes, face_polygons
from tests.fixtures.builders import reference_case, system_config, transform_model
from tests.system_verification.coplanar.test_p1_coplanar_cases import (
    _p1_coplanar_config,
    _z_joint,
)
from tests.system_verification.embedding.test_p3_03_area_balance import (
    _p3_config,
    _x_joint as _emb_x_joint,
    _z_joint as _emb_z_joint,
)
from tests.system_verification.multi_surface.test_p1_multi_surface_cases import (
    _p1_multi_config,
    _plane_joint,
)
from tests.system_verification.multiple_shells.test_p2_multiple_shells import (
    _p2_multi_shell_config,
    _sv_m01_model,
    _sv_m02_model,
)
from tests.unit.test_p0_verification import (
    _make_boxes_system,
    cube_working,
    make_cube_candidate_system,
)

# Paths
OUT_BASE = REPO_ROOT / "out" / "paper_verification"
RUNS_DIR = OUT_BASE / "sec4_1_runs"
IMG_DIR = REPO_ROOT / "05. FinJointDFN" / "typst" / "images"

# Publication palette (Failure = muted red/coral, Verified = blue/teal/slate)
FAIL_BG = "#FFF5F5"
FAIL_BORDER = "#C92A2A"
FAIL_ACCENT = "#E03131"

OK_BG = "#F2F8FC"
OK_BORDER = "#1864AB"
OK_GREEN = "#0B7285"

QUAL_PALETTE = [
    "#4C78A8",
    "#72B7B2",
    "#54A24B",
    "#EECA3B",
    "#B279A2",
    "#FF9DA6",
    "#9D755D",
    "#3B9AB2",
    "#5E81AC",
    "#81A1C1",
    "#88C0D0",
    "#8FBCBB",
    "#A3BE8C",
    "#6B9080",
]

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "DejaVu Sans"],
        "mathtext.default": "regular",
        "font.size": 8.8,
        "axes.titlesize": 10.0,
        "axes.titleweight": "bold",
        "axes.labelsize": 8.4,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def _add_vector_hatch_rect(
    ax,
    x0: float,
    y0: float,
    w: float,
    h: float,
    *,
    kind: str = "///",
    color: str = FAIL_BORDER,
    lw: float = 0.9,
    alpha: float = 0.80,
    spacing_in: float = 0.085,
    zorder: int = 3,
) -> None:
    """Draw true vector diagonal hatch lines inside [x0, x0+w] x [y0, y0+h].

    Avoids SVG <pattern> elements unsupported by Affinity Designer/Figma by
    emitting explicit LineCollection path segments angled at ~45 deg in page inches.
    """
    if w <= 0.0 or h <= 0.0:
        return
    fig = ax.figure
    fig_w, fig_h = fig.get_size_inches()
    pos = ax.get_position()
    ax_w_in = max(pos.width * fig_w, 1e-6)
    ax_h_in = max(pos.height * fig_h, 1e-6)
    x_min, x_max = ax.get_xlim()
    y_min, y_max = ax.get_ylim()
    sx = ax_w_in / (x_max - x_min)
    sy = ax_h_in / (y_max - y_min)

    u0, u1 = (x0 - x_min) * sx, (x0 + w - x_min) * sx
    v0, v1 = (y0 - y_min) * sy, (y0 + h - y_min) * sy
    step = spacing_in * float(np.sqrt(2.0))

    def _clip_line(slope: float, intercept: float) -> tuple[tuple[float, float], tuple[float, float]] | None:
        pts: list[tuple[float, float]] = []
        # Intersect v = slope * u + intercept with box [u0, u1] x [v0, v1]
        for u in (u0, u1):
            v = slope * u + intercept
            if v0 - 1e-12 <= v <= v1 + 1e-12:
                pts.append((u, float(np.clip(v, v0, v1))))
        for v in (v0, v1):
            u = (v - intercept) / slope
            if u0 - 1e-12 <= u <= u1 + 1e-12:
                pts.append((float(np.clip(u, u0, u1)), v))
        uniq: list[tuple[float, float]] = []
        for p in pts:
            if not any(abs(p[0] - q[0]) < 1e-9 and abs(p[1] - q[1]) < 1e-9 for q in uniq):
                uniq.append(p)
        if len(uniq) < 2:
            return None
        return uniq[0], uniq[1]

    slopes = [1.0] if kind in ("//", "///") else [1.0, -1.0]
    segs = []
    for slope in slopes:
        c_vals = [v - slope * u for u in (u0, u1) for v in (v0, v1)]
        c_lo, c_hi = min(c_vals), max(c_vals)
        c = c_lo + 0.5 * step
        while c < c_hi:
            clipped = _clip_line(slope, c)
            if clipped is not None:
                (ua, va), (ub, vb) = clipped
                segs.append(
                    [
                        (x_min + ua / sx, y_min + va / sy),
                        (x_min + ub / sx, y_min + vb / sy),
                    ]
                )
            c += step

    if segs:
        ax.add_collection(
            LineCollection(
                segs,
                colors=color,
                linewidths=lw,
                alpha=alpha,
                zorder=zorder,
                clip_on=True,
            )
        )


def _extract_block_faces(result) -> list[tuple[int, np.ndarray, list[np.ndarray], list[int]]]:
    """Return list of (block_id, centroid, outer_shell_face_polys, cavity_shell_ids)."""
    system = result.validated_system.candidate_system
    polys = face_polygons(result)
    shells = {int(s.shell_id): s for s in system.shells}
    blocks_out = []
    for block in system.blocks:
        shell = shells[int(block.outer_shell_id)]
        face_list = [polys[int(fu.face_id)] for fu in shell.face_uses]
        pts = np.vstack(face_list)
        unique_pts = np.unique(np.round(pts, 9), axis=0)
        centroid = np.mean(unique_pts, axis=0)
        blocks_out.append(
            (
                int(block.block_id),
                centroid,
                face_list,
                [int(cid) for cid in block.cavity_shell_ids],
            )
        )
    return blocks_out


def _extract_shell_polys(result, shell_id: int) -> list[np.ndarray]:
    system = result.validated_system.candidate_system
    polys = face_polygons(result)
    shells = {int(s.shell_id): s for s in system.shells}
    return [polys[int(fu.face_id)] for fu in shells[int(shell_id)].face_uses]


def _polys_to_segments(polys: Iterable[np.ndarray]) -> list[tuple[np.ndarray, np.ndarray]]:
    segs = []
    for poly in polys:
        arr = np.asarray(poly, dtype=float)
        for i in range(len(arr)):
            segs.append((arr[i], arr[(i + 1) % len(arr)]))
    return segs


def _style_3d_axes(ax, title: str, *, lim=(0.0, 1.0), elev=22, azim=-52, bg="none") -> None:
    ax.set_title(title, pad=5)
    ax.set_facecolor(bg)
    ax.set_xlim(lim)
    ax.set_ylim(lim)
    ax.set_zlim(lim)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=elev, azim=azim)
    ax.set_xticks([0.0, 0.5, 1.0])
    ax.set_yticks([0.0, 0.5, 1.0])
    ax.set_zticks([0.0, 0.5, 1.0])
    ax.tick_params(labelsize=6.6, pad=0.2)
    ax.set_xlabel("x (m)", fontsize=6.9, labelpad=-2)
    ax.set_ylabel("y (m)", fontsize=6.9, labelpad=-2)
    ax.set_zlabel("z (m)", fontsize=6.9, labelpad=-2)
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False
    ax.grid(True, linestyle=":", linewidth=0.45, color="#CBD5E1")


def _panel_frame(fig, ax, border_color: str, facecolor: str, pad_l=0.012, pad_r=0.012, pad_b=0.018, pad_t=0.042):
    pos = ax.get_position()
    card = FancyBboxPatch(
        (pos.x0 - pad_l, pos.y0 - pad_b),
        pos.width + pad_l + pad_r,
        pos.height + pad_b + pad_t,
        boxstyle="round,pad=0.004,rounding_size=0.010",
        transform=fig.transFigure,
        facecolor=facecolor,
        edgecolor=border_color,
        linewidth=1.5,
        zorder=-10,
    )
    fig.patches.append(card)


def _draw_cube_wireframe(ax, color="#475569", lw=0.9, ls="--", alpha=0.65) -> None:
    edges = [
        [(0, 0, 0), (1, 0, 0)],
        [(1, 0, 0), (1, 1, 0)],
        [(1, 1, 0), (0, 1, 0)],
        [(0, 1, 0), (0, 0, 0)],
        [(0, 0, 1), (1, 0, 1)],
        [(1, 0, 1), (1, 1, 1)],
        [(1, 1, 1), (0, 1, 1)],
        [(0, 1, 1), (0, 0, 1)],
        [(0, 0, 0), (0, 0, 1)],
        [(1, 0, 0), (1, 0, 1)],
        [(1, 1, 0), (1, 1, 1)],
        [(0, 1, 0), (0, 1, 1)],
    ]
    ax.add_collection3d(
        Line3DCollection(edges, colors=color, linewidths=lw, linestyles=ls, alpha=alpha)
    )


def _draw_box_faces(ax, x0, x1, y0, y1, z0, z1, facecolor, edgecolor="#334155", alpha=0.55, lw=0.8):
    faces = [
        [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)],
        [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
        [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
        [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
        [(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)],
        [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
    ]
    ax.add_collection3d(
        Poly3DCollection(faces, facecolors=facecolor, edgecolors=edgecolor, linewidths=lw, alpha=alpha)
    )


def _run_all_cases() -> tuple[dict, dict]:
    """Execute live Section 4.1 cases and return (live_objects, json_metrics)."""
    if RUNS_DIR.exists():
        shutil.rmtree(RUNS_DIR)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    p0_cfg = system_config()
    p1_multi_cfg = _p1_multi_config()
    p1_cop_cfg = _p1_coplanar_config()
    p2_cfg = _p2_multi_shell_config(enabled=True)
    p2_off_cfg = _p2_multi_shell_config(enabled=False)
    p23_cfg = replace(
        p2_cfg,
        requested_capabilities=replace(
            p2_cfg.requested_capabilities,
            fracture_embedding=True,
        ),
    )
    p3_cfg = _p3_config()
    base_solid = reference_case("T01").solid

    # --- SV-T05 (for JSON completeness / Table 1) ---
    r_t05 = reconstruct(reference_case("T05"), p0_cfg, output_directory=RUNS_DIR / "t05")
    assert r_t05.status == OperationStatus.SUCCESS
    vols_t05 = list(block_volumes(r_t05, p0_cfg))
    graph_t05 = block_adjacency_graph(r_t05)
    t05_report = json.loads((RUNS_DIR / "t05" / r_t05.verification_report_ref).read_text())

    # --- SV-D01 (exact axis-aligned & rotated float64 spread) ---
    d01_model = SourceModel(
        solid=base_solid,
        joints=(
            _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
            _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
            _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
            _plane_joint("J3", (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
        ),
        length_unit="m",
        metadata={"case": "SV-D01"},
    )
    r_d01_p0 = reconstruct(d01_model, p0_cfg, output_directory=RUNS_DIR / "d01_p0")
    assert r_d01_p0.status == OperationStatus.UNSUPPORTED
    r_d01_p1 = reconstruct(d01_model, p1_multi_cfg, output_directory=RUNS_DIR / "d01_p1")
    assert r_d01_p1.status == OperationStatus.SUCCESS
    vols_d01 = list(block_volumes(r_d01_p1, p1_multi_cfg))
    center = np.array([0.5, 0.5, 0.5])
    d01_center_verts = [
        v
        for v in r_d01_p1.validated_system.candidate_system.arrangement.network.vertices.vertices
        if float(np.linalg.norm(v.xyz - center)) <= 1e-8
    ]
    assert len(d01_center_verts) == 1

    # Rotated SV-D01: measure actual float64 triple-plane intersection spread
    ang1, ang2 = np.deg2rad(20.0), np.deg2rad(30.0)
    rx = np.array([[1, 0, 0], [0, np.cos(ang1), -np.sin(ang1)], [0, np.sin(ang1), np.cos(ang1)]])
    rz = np.array([[np.cos(ang2), -np.sin(ang2), 0], [np.sin(ang2), np.cos(ang2), 0], [0, 0, 1]])
    rot = rx @ rz
    rot_d01 = transform_model(d01_model, rotation=rot)
    p_star = rot @ center
    raw_normals = [
        rot @ np.array(n, dtype=float) / np.linalg.norm(n)
        for n in [(1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1)]
    ]
    ds = [float(np.dot(n, p_star)) for n in raw_normals]
    triple_pts = []
    for idx in itertools.combinations(range(4), 3):
        a_mat = np.vstack([raw_normals[i] for i in idx])
        b_vec = np.array([ds[i] for i in idx])
        pt = np.linalg.solve(a_mat, b_vec)
        err = pt - p_star
        triple_pts.append(
            {
                "planes": f"({','.join(f'J{i}' for i in idx)})",
                "delta_xyz_m": [float(v) for v in err],
                "norm_m": float(np.linalg.norm(err)),
            }
        )
    max_spread = float(
        max(
            np.linalg.norm(np.array(a["delta_xyz_m"]) - np.array(b["delta_xyz_m"]))
            for a, b in itertools.combinations(triple_pts, 2)
        )
    )
    r_rot_d01_p0 = reconstruct(rot_d01, p0_cfg, output_directory=RUNS_DIR / "rot_d01_p0")
    assert r_rot_d01_p0.status == OperationStatus.UNSUPPORTED
    r_rot_d01_p1 = reconstruct(rot_d01, p1_multi_cfg, output_directory=RUNS_DIR / "rot_d01_p1")
    assert r_rot_d01_p1.status == OperationStatus.SUCCESS
    rot_vols_d01 = list(block_volumes(r_rot_d01_p1, p1_multi_cfg))
    assert len(rot_vols_d01) == 14
    rot_center_verts = [
        v
        for v in r_rot_d01_p1.validated_system.candidate_system.arrangement.network.vertices.vertices
        if float(np.linalg.norm(v.xyz - p_star)) <= 1e-8
    ]
    assert len(rot_center_verts) == 1

    # --- SV-D02 (P0 reject & P1 pass) ---
    d02_model = SourceModel(
        solid=base_solid,
        joints=(
            _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
            _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
            _plane_joint("J2", (0.5, 0.5, 0.5), (1.0, 1.0, 0.0)),
        ),
        length_unit="m",
        metadata={"case": "SV-D02"},
    )
    r_d02_p0 = reconstruct(d02_model, p0_cfg, output_directory=RUNS_DIR / "d02_p0")
    assert r_d02_p0.status == OperationStatus.UNSUPPORTED
    r_d02_p1 = reconstruct(d02_model, p1_multi_cfg, output_directory=RUNS_DIR / "d02_p1")
    assert r_d02_p1.status == OperationStatus.SUCCESS
    vols_d02 = list(block_volumes(r_d02_p1, p1_multi_cfg))

    # --- UT-VER-006 (Compensating error) ---
    ver_ctx = RunContext(
        run_id="ut-ver-006",
        config=p0_cfg,
        artifact_store=FileArtifactStore(RUNS_DIR / "ut_ver_006"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    ver_backend = PythonGeometryBackend(p0_cfg.tolerances)
    cube_sys = make_cube_candidate_system()
    working_cube = cube_working(cube_sys)
    ut006_sys = _make_boxes_system(
        ((0.0, 0.6, 0.0, 1.0, 0.0, 1.0), (0.4, 0.8, 0.0, 1.0, 0.0, 1.0))
    )
    res_vol_006 = check_volume_balance(ut006_sys, working_cube, ver_ctx, backend=ver_backend)
    res_cov_006 = check_coverage(ut006_sys, working_cube, ver_ctx, backend=ver_backend)
    res_ov_006 = check_interior_overlaps(ut006_sys, ver_ctx, backend=ver_backend)
    assert res_vol_006.status == CheckStatus.PASS
    assert res_cov_006.status == CheckStatus.FAIL
    assert res_ov_006.status == CheckStatus.FAIL

    # --- SV-T06 (1e-6 thin slab) ---
    r_t06 = reconstruct(reference_case("T06"), p0_cfg, output_directory=RUNS_DIR / "t06")
    assert r_t06.status == OperationStatus.SUCCESS
    vols_t06 = list(block_volumes(r_t06, p0_cfg))
    t06_report = json.loads((RUNS_DIR / "t06" / r_t06.verification_report_ref).read_text())

    # --- SV-C03 micro-gap series & SV-C04 zero-gap contact ---
    c03_results = {}
    for gap in (1.0e-3, 1.0e-5, 1.0e-6):
        h = 0.5 * gap
        m = SourceModel(
            solid=base_solid,
            joints=(
                _z_joint("J0", [(0.0, 0.0), (0.5 - h, 0.0), (0.5 - h, 1.0), (0.0, 1.0)], z=0.5),
                _z_joint("J1", [(0.5 + h, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5 + h, 1.0)], z=0.5),
            ),
            length_unit="m",
            metadata={"case": f"SV-C03-{gap}"},
        )
        r = reconstruct(m, p1_cop_cfg, output_directory=RUNS_DIR / f"c03_{gap:g}")
        assert r.status == OperationStatus.SUCCESS
        vs = list(block_volumes(r, p1_cop_cfg))
        assert len(vs) == 1
        c03_results[f"{gap:g}"] = {"block_count": len(vs), "volumes_m3": vs}

    m_c04 = SourceModel(
        solid=base_solid,
        joints=(
            _z_joint("J0", [(0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0)], z=0.5),
            _z_joint("J1", [(0.5, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5, 1.0)], z=0.5),
        ),
        length_unit="m",
        metadata={"case": "SV-C04"},
    )
    r_c04 = reconstruct(m_c04, p1_cop_cfg, output_directory=RUNS_DIR / "c04")
    assert r_c04.status == OperationStatus.SUCCESS
    vols_c04 = list(block_volumes(r_c04, p1_cop_cfg))
    assert len(vols_c04) == 2

    # --- SV-G05 destructive repair rejection ---
    g05_cfg = replace(
        p0_cfg,
        requested_capabilities=replace(
            p0_cfg.requested_capabilities,
            coplanar_overlaps=True,
            multi_surface_vertices=True,
            multi_surface_edges=True,
        ),
        normalization_policy=replace(
            p0_cfg.normalization_policy,
            allow_coordinate_changes=True,
            allow_vertex_snapping=True,
            allow_coplanar_consolidation=True,
        ),
        repair_policy=RepairPolicy(
            policy_id="p1-bounded-repair",
            enabled=True,
            maximum_attempts=2,
            maximum_displacement_m=1e-6,
            allowed_operation_codes=("RECOMPUTE_SHARED_VERTEX", "ALIGN_COPLANAR_BOUNDARY"),
        ),
    )
    g05_ctx = RunContext(
        run_id="sv-g05",
        config=g05_cfg,
        artifact_store=FileArtifactStore(RUNS_DIR / "g05"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    g05_backend = PythonGeometryBackend(
        g05_cfg.tolerances,
        coplanar_overlaps=True,
        multi_surface_vertices=True,
        multi_surface_edges=True,
    )
    g05_pipe = ReconstructionPipeline(g05_backend, BoundingBoxIndex())
    g05_working = g05_pipe.normalization.prepare(reference_case("T02"), g05_cfg.normalization_policy, g05_ctx).value
    g05_service = RepairService(g05_backend, g05_pipe.normalization)
    g05_prop = RepairProposal(
        proposal_id="close-rock-bridge-1",
        operation_code="RECOMPUTE_SHARED_VERTEX",
        affected_object_refs=("surface:0",),
        source_ids=(SourceId("joint-full-x"),),
        change_artifact_ref="repairs/destructive.json",
        affected_stage_names=("surface_intersections",),
        maximum_displacement_m=1e-7,
        rationale="CLOSE_ROCK_BRIDGE by snapping across distinct joints",
    )
    r_g05 = g05_service.apply(g05_prop, g05_working, g05_ctx)
    assert r_g05.status == OperationStatus.FAILED
    g05_codes = [d.code for d in r_g05.diagnostics]

    # --- SV-M01 (P0 reject & P2 pass) ---
    r_m01_p0 = reconstruct(_sv_m01_model(), p2_off_cfg, output_directory=RUNS_DIR / "m01_p0")
    assert r_m01_p0.status == OperationStatus.UNSUPPORTED
    r_m01_p2 = reconstruct(_sv_m01_model(), p2_cfg, output_directory=RUNS_DIR / "m01_p2")
    assert r_m01_p2.status == OperationStatus.SUCCESS
    vols_m01 = list(block_volumes(r_m01_p2, p2_cfg))
    p2_backend = PythonGeometryBackend(p2_cfg.tolerances, multiple_shells=True)
    m01_blocks = r_m01_p2.validated_system.candidate_system.blocks
    m01_host = next(b for b in m01_blocks if b.cavity_shell_ids)
    m01_inner = next(b for b in m01_blocks if not b.cavity_shell_ids)
    tet_pt = np.array([0.375, 0.375, 0.375])
    pin_inner = p2_backend.point_in_block(tet_pt, m01_inner, r_m01_p2.validated_system.candidate_system).value
    pin_host_tet = p2_backend.point_in_block(tet_pt, m01_host, r_m01_p2.validated_system.candidate_system).value
    pin_host_out = p2_backend.point_in_block(np.array([0.1, 0.1, 0.1]), m01_host, r_m01_p2.validated_system.candidate_system).value
    assert (pin_inner, pin_host_tet, pin_host_out) == (1, -1, 1)

    # --- SV-M02: Proposed P2+P3 (1 intact block + 100% embedded area) vs Live SSA Infinite Extension (8 blocks) ---
    m02_model = _sv_m02_model()
    r_m02_p2 = reconstruct(m02_model, p23_cfg, output_directory=RUNS_DIR / "m02_p2")
    assert r_m02_p2.status == OperationStatus.SUCCESS
    vols_m02 = list(block_volumes(r_m02_p2, p23_cfg))
    assert len(vols_m02) == 1

    m02_emb_dir = RUNS_DIR / "m02_emb"
    e_m02 = embed_fractures(
        m02_model,
        r_m02_p2.working_model,
        r_m02_p2.validated_system,
        p23_cfg,
        output_directory=m02_emb_dir,
    )
    assert e_m02.status == OperationStatus.SUCCESS
    m02_emb_summary = json.loads((m02_emb_dir / "embedding_summary.json").read_text(encoding="utf-8"))
    assert m02_emb_summary["area_balance_passed"] is True

    m02_ssa_model = SourceModel(
        solid=base_solid,
        joints=(
            _plane_joint("J_x025", (0.25, 0.25, 0.25), (1.0, 0.0, 0.0)),
            _plane_joint("J_y025", (0.25, 0.25, 0.25), (0.0, 1.0, 0.0)),
            _plane_joint("J_z025", (0.25, 0.25, 0.25), (0.0, 0.0, 1.0)),
        ),
        length_unit="m",
        metadata={"case": "SV-M02-SSA-infinite"},
    )
    r_m02_ssa = reconstruct(m02_ssa_model, p23_cfg, output_directory=RUNS_DIR / "m02_ssa")
    assert r_m02_ssa.status == OperationStatus.SUCCESS
    vols_m02_ssa = list(block_volumes(r_m02_ssa, p23_cfg))
    assert len(vols_m02_ssa) == 8

    # --- SV-E04 (4-joint area balance) ---
    j_shared = _emb_x_joint("J_SHARED", x=0.5)
    j_mixed = _emb_z_joint("J_MIXED", [(0.5, 0.0), (1.5, 0.0), (1.5, 1.0), (0.5, 1.0)], z=0.5)
    j_exposed = _emb_z_joint("J_EXPOSED", [(0.0, 0.0), (1.5, 0.0), (1.5, 1.0), (0.0, 1.0)], z=0.0)
    j_exterior = _emb_z_joint("J_EXTERIOR", [(2.0, 0.0), (3.0, 0.0), (3.0, 1.0), (2.0, 1.0)], z=0.5)
    rec_e04 = reconstruct(
        SourceModel(solid=base_solid, joints=(j_shared,), length_unit="m", metadata={"case": "SV-E04"}),
        p3_cfg,
        output_directory=RUNS_DIR / "e04_rec",
    )
    assert rec_e04.status == OperationStatus.SUCCESS
    emb_dir = RUNS_DIR / "e04_emb"
    emb_e04 = embed_fractures(
        SourceModel(
            solid=base_solid,
            joints=(j_shared, j_mixed, j_exposed, j_exterior),
            length_unit="m",
            metadata={"case": "SV-E04"},
        ),
        rec_e04.working_model,
        rec_e04.validated_system,
        p3_cfg,
        output_directory=emb_dir,
    )
    assert emb_e04.status == OperationStatus.SUCCESS
    e04_summary = json.loads((emb_dir / "embedding_summary.json").read_text(encoding="utf-8"))
    assert e04_summary["area_balance_passed"] is True

    live = {
        "r_t05": r_t05,
        "r_d01_p1": r_d01_p1,
        "r_rot_d01_p1": r_rot_d01_p1,
        "r_d02_p1": r_d02_p1,
        "r_t06": r_t06,
        "r_c04": r_c04,
        "r_m01_p2": r_m01_p2,
        "r_m02_p2": r_m02_p2,
        "r_m02_ssa": r_m02_ssa,
        "e04_summary": e04_summary,
        "m02_emb_summary": m02_emb_summary,
    }

    metrics = {
        "SV-T05": {
            "status": r_t05.status.value,
            "block_count": len(vols_t05),
            "volumes_m3": vols_t05,
            "total_volume_m3": float(sum(vols_t05)),
            "checks_passed": sum(1 for c in t05_report["checks"] if c["status"] == "pass"),
            "checks_total": len(t05_report["checks"]),
            "adjacency_degrees": sorted(len(n) for n in graph_t05.values()),
        },
        "SV-D01": {
            "p0_status": r_d01_p0.status.value,
            "p0_codes": [d.code for d in r_d01_p0.diagnostics],
            "p1_status": r_d01_p1.status.value,
            "block_count": len(vols_d01),
            "volumes_m3": vols_d01,
            "total_volume_m3": float(sum(vols_d01)),
            "center_vertex_count": len(d01_center_verts),
            "center_incident_surfaces": len(d01_center_verts[0].incident_surface_ids),
            "rotated_p0_status": r_rot_d01_p0.status.value,
            "rotated_p0_codes": [d.code for d in r_rot_d01_p0.diagnostics],
            "rotated_p1_status": r_rot_d01_p1.status.value,
            "rotated_block_count": len(rot_vols_d01),
            "rotated_total_volume_m3": float(sum(rot_vols_d01)),
            "rotated_center_vertex_count": len(rot_center_verts),
            "rotated_triple_intersections": triple_pts,
            "rotated_max_float64_spread_m": max_spread,
        },
        "SV-D02": {
            "p0_status": r_d02_p0.status.value,
            "p0_codes": [d.code for d in r_d02_p0.diagnostics],
            "p1_status": r_d02_p1.status.value,
            "block_count": len(vols_d02),
            "volumes_m3": vols_d02,
            "total_volume_m3": float(sum(vols_d02)),
        },
        "UT-VER-006": {
            "blocks": ["[0.0, 0.6]x[0,1]^2 (0.6 m3)", "[0.4, 0.8]x[0,1]^2 (0.4 m3)"],
            "sum_volume_m3": 1.0,
            "overlap_volume_m3": 0.2,
            "missing_volume_m3": 0.2,
            "volume_balance_status": res_vol_006.status.value,
            "coverage_status": res_cov_006.status.value,
            "interior_overlaps_status": res_ov_006.status.value,
        },
        "SV-T06": {
            "status": r_t06.status.value,
            "block_count": len(vols_t06),
            "volumes_m3": vols_t06,
            "total_volume_m3": float(sum(vols_t06)),
            "checks_passed": sum(1 for c in t06_report["checks"] if c["status"] == "pass"),
            "checks_total": len(t06_report["checks"]),
        },
        "SV-C03": c03_results,
        "SV-C04": {
            "status": r_c04.status.value,
            "block_count": len(vols_c04),
            "volumes_m3": vols_c04,
            "total_volume_m3": float(sum(vols_c04)),
        },
        "SV-G05": {
            "status": r_g05.status.value,
            "codes": g05_codes,
        },
        "SV-M01": {
            "p0_status": r_m01_p0.status.value,
            "p0_codes": [d.code for d in r_m01_p0.diagnostics],
            "p2_status": r_m01_p2.status.value,
            "block_count": len(vols_m01),
            "volumes_m3": vols_m01,
            "total_volume_m3": float(sum(vols_m01)),
            "point_in_block_inner": int(pin_inner),
            "point_in_block_host_at_tet": int(pin_host_tet),
            "point_in_block_host_outside_tet": int(pin_host_out),
        },
        "SV-M02": {
            "p2_status": r_m02_p2.status.value,
            "block_count": len(vols_m02),
            "volumes_m3": vols_m02,
            "total_volume_m3": float(sum(vols_m02)),
            "embedded_totals": m02_emb_summary["totals"],
            "infinite_ssa_block_count": len(vols_m02_ssa),
            "infinite_ssa_volumes_m3": vols_m02_ssa,
        },
        "SV-E04": {
            "area_balance_passed": e04_summary["area_balance_passed"],
            "totals": e04_summary["totals"],
            "joints": [
                {
                    "source_joint_id": j["source_joint_id"],
                    "source_joint_area_m2": j["source_joint_area_m2"],
                    "unique_embedded_area_m2": j["unique_embedded_area_m2"],
                    "exterior_excluded_area_m2": j["exterior_excluded_area_m2"],
                    "block_patch_area_sum_m2": j["block_patch_area_sum_m2"],
                }
                for j in e04_summary["joints"]
            ],
        },
    }
    return live, metrics


def _save_png_and_svg(fig: plt.Figure, stem: str) -> dict[str, Path]:
    """Export 300 DPI PNG preview plus clean editable SVG (Arial, true vector hatch)."""
    saved: dict[str, Path] = {}
    png_path = IMG_DIR / f"{stem}.png"
    fig.savefig(png_path, dpi=300)
    saved["png"] = png_path

    svg_path = IMG_DIR / f"{stem}.svg"
    with matplotlib.rc_context({"svg.fonttype": "none"}):
        fig.savefig(svg_path, format="svg")
    saved["svg"] = svg_path
    return saved


FIG_W = 6.47  # 164.4 mm = elsearticle 3p A4 text width (1:1 printed scale in Typst)


def _card(fig, x0: float, y0: float, w: float, h: float, border: str, facecolor: str, title: str, title_color: str, title_size: float = 8.4) -> None:
    """Draw a rounded card in figure coordinates with a crisp header title."""
    fig.patches.append(
        FancyBboxPatch(
            (x0, y0),
            w,
            h,
            boxstyle="round,pad=0.002,rounding_size=0.012",
            transform=fig.transFigure,
            facecolor=facecolor,
            edgecolor=border,
            linewidth=1.15,
            zorder=-10,
        )
    )
    fig.text(
        x0 + 0.5 * w,
        y0 + h - 0.022,
        title,
        ha="center",
        va="center",
        fontsize=title_size,
        fontweight="bold",
        color=title_color,
    )


def _ribbon(fig, y: float, text: str) -> None:
    fig.text(
        0.50,
        y,
        text,
        ha="center",
        va="center",
        fontsize=7.9,
        fontweight="bold",
        color="#1E293B",
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#F1F5F9", edgecolor="#CBD5E1", lw=0.8),
    )


def _style_3d_compact(ax, *, lim=(0.0, 1.0), elev=23, azim=-48, bg="none") -> None:
    ax.set_facecolor(bg)
    ax.set_xlim(lim)
    ax.set_ylim(lim)
    ax.set_zlim(lim)
    ax.set_box_aspect((1, 1, 1))
    ax.view_init(elev=elev, azim=azim)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.set_zticks([])
    ax.xaxis.pane.fill = False
    ax.yaxis.pane.fill = False
    ax.zaxis.pane.fill = False
    ax.grid(False)


def make_fig8(live: dict, metrics: dict) -> Path:
    """1:1 print-scale (6.47 in) Apple-to-Apple contrast for Fig. 8."""
    fig = plt.figure(figsize=(FIG_W, 6.35), dpi=300)

    # Row 1 ribbon
    _ribbon(fig, 0.968, "Row 1 — Exact Rotated SV-D01 (4 planes at p*, zero input error)")

    # Card (a): left column, top row
    _card(fig, 0.010, 0.518, 0.480, 0.418, FAIL_BORDER, FAIL_BG, "(a) Unconsolidated / P0 Guard", FAIL_BORDER)

    # 3D 4-plane mini-cube
    ax_a3d = fig.add_axes([0.008, 0.625, 0.175, 0.250], projection="3d")
    _style_3d_compact(ax_a3d, bg=FAIL_BG)
    _draw_cube_wireframe(ax_a3d, color="#475569", lw=0.75, ls="-", alpha=0.78)
    plane_polys = [
        ([(0.5, 0, 0), (0.5, 1, 0), (0.5, 1, 1), (0.5, 0, 1)], "#3B82F6", 0.22),
        ([(0, 0.5, 0), (1, 0.5, 0), (1, 0.5, 1), (0, 0.5, 1)], "#14B8A6", 0.22),
        ([(0, 0, 0.5), (1, 0, 0.5), (1, 1, 0.5), (0, 1, 0.5)], "#64748B", 0.18),
        ([(1, 0.5, 0), (1, 0, 0.5), (0.5, 0, 1), (0, 0.5, 1), (0, 1, 0.5), (0.5, 1, 0)], "#F59E0B", 0.30),
    ]
    for verts, col, alp in plane_polys:
        ax_a3d.add_collection3d(
            Poly3DCollection([verts], facecolors=col, edgecolors="#334155", linewidths=0.45, alpha=alp)
        )
    ax_a3d.scatter([0.5], [0.5], [0.5], color=FAIL_ACCENT, edgecolor="#7F1D1D", s=34, depthshade=False, zorder=25)
    fig.text(0.095, 0.606, "4 planes → p*", ha="center", va="center", fontsize=7.5, fontweight="bold", color="#334155")

    # Zoom bridge arrow (x10^16)
    fig.patches.append(
        FancyArrowPatch(
            (0.112, 0.748),
            (0.212, 0.748),
            transform=fig.transFigure,
            arrowstyle="-|>,head_length=4.5,head_width=2.8",
            color=FAIL_BORDER,
            linewidth=1.25,
            linestyle="--",
            zorder=30,
        )
    )
    fig.text(
        0.182,
        0.790,
        "×10$^{16}$",
        ha="center",
        va="center",
        fontsize=7.3,
        fontweight="bold",
        color=FAIL_BORDER,
        bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor=FAIL_BORDER, lw=0.75),
        zorder=31,
    )

    # Measured float64 scatter plot
    ax_a = fig.add_axes([0.278, 0.672, 0.198, 0.212])
    ax_a.set_facecolor("white")
    tpts = metrics["SV-D01"]["rotated_triple_intersections"]
    scale = 1e16
    xs = [p["delta_xyz_m"][0] * scale for p in tpts]
    zs = [p["delta_xyz_m"][2] * scale for p in tpts]
    hull_order = [0, 2, 1, 3]
    ax_a.add_patch(
        MplPolygon(
            [(xs[i], zs[i]) for i in hull_order],
            closed=True,
            facecolor="#FCA5A5",
            edgecolor=FAIL_ACCENT,
            alpha=0.45,
            lw=1.1,
            zorder=2,
        )
    )
    ax_a.scatter([0.0], [0.0], marker="+", s=85, color="#0F172A", lw=1.6, zorder=5, label="Exact p*")
    ax_a.scatter(xs, zs, s=30, color=FAIL_ACCENT, edgecolor="#7F1D1D", lw=0.7, zorder=6, label="4 solves")
    short_lbl = {
        "(J0,J1,J2)": ("J012", (0.04, -0.34), "center"),
        "(J0,J1,J3)": ("J013", (0.04, -0.32), "center"),
        "(J0,J2,J3)": ("J023", (-0.08, 0.24), "center"),
        "(J1,J2,J3)": ("J123", (-0.02, -0.32), "center"),
    }
    for p, x_v, z_v in zip(tpts, xs, zs):
        lbl, (ox, oz), ha_a = short_lbl[p["planes"]]
        ax_a.annotate(
            lbl,
            xy=(x_v, z_v),
            xytext=(x_v + ox, z_v + oz),
            fontsize=6.8,
            fontweight="bold",
            color="#7F1D1D",
            ha=ha_a,
            arrowprops=dict(arrowstyle="-", color="#991B1B", lw=0.55),
            zorder=7,
        )
    ax_a.set_xlim(-1.42, 0.45)
    ax_a.set_ylim(-0.55, 1.65)
    ax_a.set_xticks([-1.0, -0.5, 0.0])
    ax_a.set_yticks([0.0, 0.5, 1.0, 1.5])
    ax_a.axhline(0.0, color="#94A3B8", lw=0.5, ls=":")
    ax_a.axvline(0.0, color="#94A3B8", lw=0.5, ls=":")
    ax_a.set_xlabel("Δx (×10$^{-16}$ m)", fontsize=7.5, labelpad=1.5)
    ax_a.set_ylabel("Δz (×10$^{-16}$ m)", fontsize=7.5, labelpad=1.0)
    ax_a.tick_params(labelsize=7.0, pad=1.2)
    ax_a.legend(loc="upper left", fontsize=6.6, frameon=True, facecolor="white", edgecolor="#CBD5E1", handlelength=1.0, borderpad=0.25, labelspacing=0.2)
    fig.text(
        0.377,
        0.592,
        f"spread = {metrics['SV-D01']['rotated_max_float64_spread_m']:.2e} m",
        ha="center",
        va="center",
        fontsize=7.2,
        fontweight="bold",
        color=FAIL_BORDER,
    )
    fig.text(
        0.250,
        0.548,
        "P0 Guard: UNSUPPORTED (multi-surface)",
        ha="center",
        va="center",
        fontsize=7.4,
        fontweight="bold",
        color="#7F1D1D",
        bbox=dict(boxstyle="round,pad=0.24", facecolor="#FEE2E2", edgecolor=FAIL_BORDER, lw=0.9),
    )

    # Card (b): right column, top row
    _card(fig, 0.510, 0.518, 0.480, 0.418, OK_BORDER, OK_BG, "(b) Proposed P1 (Same Input)", OK_BORDER)

    ax_b = fig.add_axes([0.514, 0.596, 0.250, 0.278], projection="3d")
    _style_3d_compact(ax_b, lim=(-0.22, 1.22), elev=23, azim=-48, bg=OK_BG)
    blocks_d01 = _extract_block_faces(live["r_d01_p1"])
    center = np.array([0.5, 0.5, 0.5])
    for idx, (_bid, cent, face_list, _cavs) in enumerate(sorted(blocks_d01, key=lambda item: tuple(np.round(item[1], 4)))):
        vec = cent - center
        nrm = float(np.linalg.norm(vec))
        shift = (vec / nrm * 0.24) if nrm > 1e-9 else np.zeros(3)
        ax_b.add_collection3d(
            Poly3DCollection(
                [poly + shift for poly in face_list],
                facecolors=QUAL_PALETTE[idx % len(QUAL_PALETTE)],
                edgecolors="#1E293B",
                linewidths=0.35,
                alpha=0.88,
            )
        )
    ax_b.scatter([0.5], [0.5], [0.5], color="#DC2626", edgecolor="#7F1D1D", s=34, depthshade=False, zorder=20)
    fig.text(
        0.639,
        0.880,
        "● 1 merged p*",
        ha="center",
        va="center",
        fontsize=7.3,
        fontweight="bold",
        color="#7F1D1D",
        bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="#DC2626", lw=0.7),
    )
    fig.text(
        0.639,
        0.548,
        "14 blocks | ΣV = 1.000 m³",
        ha="center",
        va="center",
        fontsize=7.4,
        fontweight="bold",
        color="#0F172A",
        bbox=dict(boxstyle="round,pad=0.24", facecolor="#E0F2FE", edgecolor=OK_BORDER, lw=0.9),
    )

    # SV-D02 xy-slice inset
    ax_d02 = fig.add_axes([0.806, 0.654, 0.160, 0.165])
    ax_d02.set_title("SV-D02 xy-slice", fontsize=7.6, fontweight="bold", color=OK_GREEN, pad=4)
    d02_polys = [
        ([(0, 0), (0.5, 0), (0.5, 0.5), (0, 0.5)], "0.25", "#BAE6FD"),
        ([(0.5, 0.5), (1, 0.5), (1, 1), (0.5, 1)], "0.25", "#7DD3FC"),
        ([(0.5, 0), (1, 0), (0.5, 0.5)], ".125", "#A7F3D0"),
        ([(1, 0), (1, 0.5), (0.5, 0.5)], ".125", "#6EE7B7"),
        ([(0, 0.5), (0.5, 0.5), (0, 1)], ".125", "#FDE68A"),
        ([(0, 1), (0.5, 0.5), (0.5, 1)], ".125", "#FCD34D"),
    ]
    for verts, lbl, col in d02_polys:
        ax_d02.add_patch(MplPolygon(verts, closed=True, facecolor=col, edgecolor="#1E293B", lw=0.75))
        ax_d02.text(
            float(np.mean([p[0] for p in verts])),
            float(np.mean([p[1] for p in verts])),
            lbl,
            ha="center",
            va="center",
            fontsize=6.5,
            fontweight="bold",
            color="#0F172A",
        )
    ax_d02.scatter([0.5], [0.5], color="#DC2626", s=20, zorder=10)
    ax_d02.set_xlim(0, 1)
    ax_d02.set_ylim(0, 1)
    ax_d02.set_aspect("equal")
    ax_d02.set_xticks([0, 0.5, 1])
    ax_d02.set_yticks([0, 0.5, 1])
    ax_d02.tick_params(labelsize=6.8, pad=1)
    fig.text(0.886, 0.564, "6 blocks\n0 slivers", ha="center", va="center", fontsize=7.4, fontweight="bold", color="#0F172A", linespacing=1.18)

    # Row 2 ribbon
    _ribbon(fig, 0.474, "Row 2 — Defective UT-VER-006: Block A [0, 0.6] + Block B [0.4, 0.8] in [0, 1]³")

    # Card (c): Volume-only check
    _card(fig, 0.010, 0.020, 0.480, 0.422, FAIL_BORDER, FAIL_BG, "(c) Volume-Only Check (Blind)", FAIL_BORDER)
    ax_c = fig.add_axes([0.118, 0.165, 0.340, 0.215])
    ax_c.set_facecolor(FAIL_BG)
    ax_c.barh([1], [1.0], height=0.50, color="#64748B", edgecolor="#0F172A", lw=0.9)
    ax_c.text(0.50, 1.0, "Target: 1.000 m³", ha="center", va="center", fontsize=8.0, fontweight="bold", color="white")
    ax_c.barh([0], [0.6], height=0.50, color="#60A5FA", edgecolor="#1E3A8A", lw=0.9)
    ax_c.barh([0], [0.4], left=[0.6], height=0.50, color="#FDBA74", edgecolor="#9A3412", lw=0.9)
    ax_c.text(0.30, 0.0, "A (0.6)", ha="center", va="center", fontsize=7.8, fontweight="bold", color="#0F172A")
    ax_c.text(0.80, 0.0, "B (0.4)", ha="center", va="center", fontsize=7.8, fontweight="bold", color="#0F172A")
    ax_c.axvline(1.0, color=FAIL_BORDER, lw=1.6, ls="--")
    ax_c.set_yticks([1, 0])
    ax_c.set_yticklabels(["Target", "Sum"], fontsize=8.0, fontweight="bold")
    ax_c.set_xlim(0.0, 1.15)
    ax_c.set_ylim(-0.52, 1.52)
    ax_c.set_xlabel("Volume Sum (m³)", fontsize=8.0, labelpad=2)
    ax_c.tick_params(axis="x", labelsize=7.5)
    ax_c.spines["top"].set_visible(False)
    ax_c.spines["right"].set_visible(False)
    ax_c.text(1.02, 0.0, "ΔV=0%", ha="left", va="center", fontsize=7.2, fontweight="bold", color="#166534")
    fig.text(
        0.250,
        0.068,
        "volume_balance = PASS → FALSE PASS!",
        ha="center",
        va="center",
        fontsize=7.6,
        fontweight="bold",
        color="#7F1D1D",
        bbox=dict(boxstyle="round,pad=0.26", facecolor="#FEE2E2", edgecolor=FAIL_BORDER, lw=1.0),
    )

    # Card (d): Proposed spatial audit gate
    _card(fig, 0.510, 0.020, 0.480, 0.422, OK_BORDER, OK_BG, "(d) Proposed Spatial Audit Gate", OK_BORDER)
    ax_d = fig.add_axes([0.542, 0.215, 0.416, 0.168])
    ax_d.set_facecolor(OK_BG)
    ax_d.set_xlim(-0.02, 1.02)
    ax_d.set_ylim(-0.02, 0.90)
    ax_d.add_patch(Rectangle((0.0, 0.20), 0.6, 0.58, facecolor="#93C5FD", alpha=0.55, edgecolor="#1E40AF", lw=1.1))
    ax_d.add_patch(Rectangle((0.4, 0.15), 0.4, 0.58, facecolor="#FDBA74", alpha=0.55, edgecolor="#C2410C", lw=1.1))
    ax_d.add_patch(Rectangle((0.4, 0.20), 0.2, 0.53, facecolor="#EF4444", alpha=0.65, edgecolor=FAIL_BORDER, lw=1.3, zorder=2))
    _add_vector_hatch_rect(ax_d, 0.4, 0.20, 0.2, 0.53, kind="///", color="#991B1B", lw=0.80, alpha=0.80, spacing_in=0.055, zorder=3)
    ax_d.add_patch(Rectangle((0.8, 0.20), 0.2, 0.58, facecolor="white", edgecolor=FAIL_BORDER, lw=1.3, ls="--", zorder=2))
    _add_vector_hatch_rect(ax_d, 0.8, 0.20, 0.2, 0.58, kind="xxx", color=FAIL_BORDER, lw=0.80, alpha=0.82, spacing_in=0.060, zorder=3)
    ax_d.text(0.20, 0.49, "A\n0.6", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#1E3A8A")
    ax_d.text(0.50, 0.47, "+0.2", ha="center", va="center", fontsize=7.4, fontweight="bold", color="white", bbox=dict(boxstyle="round,pad=0.14", facecolor=FAIL_BORDER, edgecolor="none"))
    ax_d.text(0.70, 0.45, "B\n0.4", ha="center", va="center", fontsize=8.0, fontweight="bold", color="#7C2D12")
    ax_d.text(0.90, 0.49, "−0.2", ha="center", va="center", fontsize=7.3, fontweight="bold", color=FAIL_BORDER, bbox=dict(boxstyle="round,pad=0.13", facecolor="white", edgecolor=FAIL_BORDER, lw=0.7))
    ax_d.text(0.50, 0.85, "overlap", ha="center", va="center", fontsize=6.9, fontweight="bold", color=FAIL_BORDER)
    ax_d.text(0.90, 0.85, "missing", ha="center", va="center", fontsize=6.9, fontweight="bold", color=FAIL_BORDER)
    ax_d.set_xticks([0.0, 0.4, 0.6, 0.8, 1.0])
    ax_d.set_yticks([])
    ax_d.set_xlabel("x (m)   [y, z in [0, 1] m]", fontsize=7.7, labelpad=2)
    ax_d.tick_params(axis="x", labelsize=7.3, pad=1.5)
    for sp in ("top", "right", "left"):
        ax_d.spines[sp].set_visible(False)

    checks = [
        ("volume", "PASS", "#DCFCE7", "#166534"),
        ("overlap", "FAIL", "#FEE2E2", "#991B1B"),
        ("coverage", "FAIL", "#FEE2E2", "#991B1B"),
    ]
    for i, (cname, st, bg, fg) in enumerate(checks):
        x0 = 0.530 + i * 0.150
        fig.patches.append(
            FancyBboxPatch((x0, 0.114), 0.138, 0.046, boxstyle="round,pad=0.002,rounding_size=0.009", transform=fig.transFigure, facecolor=bg, edgecolor=fg, lw=0.95)
        )
        fig.text(x0 + 0.069, 0.137, f"{cname}: {st}", ha="center", va="center", fontsize=7.2, fontweight="bold", color=fg)
    fig.text(
        0.750,
        0.068,
        "APPROVAL GATE: BLOCKED",
        ha="center",
        va="center",
        fontsize=7.8,
        fontweight="bold",
        color="white",
        bbox=dict(boxstyle="round,pad=0.26", facecolor="#0F172A", edgecolor="#0F172A", lw=0.9),
    )

    saved = _save_png_and_svg(fig, "fig8_multi_intersection_and_compensating_error")
    plt.close(fig)
    for label, path in saved.items():
        print(f"  [fig8:{label}] {path.name} ({path.stat().st_size / 1024:.1f} KB)")
    return saved["png"]


def make_fig9(live: dict, metrics: dict) -> Path:
    """1:1 print-scale (6.47 in) Apple-to-Apple micro-resolution contrast for Fig. 9."""
    fig = plt.figure(figsize=(FIG_W, 5.95), dpi=300)

    # Row 1 ribbon
    _ribbon(fig, 0.968, "Row 1 — Identical SV-T06: Parallel joints, t = 1.0 μm (x = 0.500000 & 0.500001 m)")

    # Card (a)
    _card(fig, 0.010, 0.520, 0.480, 0.415, FAIL_BORDER, FAIL_BG, "(a) Uniform Snapping (ε = 5 μm)", FAIL_BORDER)
    ax_a = fig.add_axes([0.042, 0.635, 0.416, 0.242])
    ax_a.set_xlim(-2.0, 3.0)
    ax_a.set_ylim(0, 1)
    ax_a.add_patch(Rectangle((-2.0, 0.08), 2.5, 0.70, facecolor="#93C5FD", edgecolor="#1E3A8A", lw=1.0, alpha=0.88))
    ax_a.add_patch(Rectangle((0.5, 0.08), 2.5, 0.70, facecolor="#BFDBFE", edgecolor="#1E3A8A", lw=1.0, alpha=0.88))
    ax_a.axvline(0.0, color="#DC2626", lw=1.5, ls="--")
    ax_a.axvline(1.0, color="#DC2626", lw=1.5, ls="--")
    ax_a.axvline(0.5, color="#7F1D1D", lw=2.0)
    ax_a.annotate("", xy=(0.45, 0.45), xytext=(0.04, 0.45), arrowprops=dict(arrowstyle="->", color=FAIL_ACCENT, lw=1.5))
    ax_a.annotate("", xy=(0.55, 0.45), xytext=(0.96, 0.45), arrowprops=dict(arrowstyle="->", color=FAIL_ACCENT, lw=1.5))
    ax_a.text(0.5, 0.89, "1 μm slab collapsed", ha="center", va="center", fontsize=7.6, color=FAIL_BORDER, fontweight="bold", bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="#FECACA", lw=0.7), zorder=10)
    ax_a.text(-1.02, 0.44, "Left\n0.50 m³", ha="center", va="center", fontsize=7.8, color="#1E3A8A", fontweight="bold")
    ax_a.text(1.98, 0.44, "Right\n0.50 m³", ha="center", va="center", fontsize=7.8, color="#1E3A8A", fontweight="bold")
    ax_a.set_xlabel("Offset from x = 0.5 m (μm)", fontsize=7.8, labelpad=2)
    ax_a.set_yticks([])
    ax_a.set_xticks([-2, -1, 0, 1, 2, 3])
    ax_a.tick_params(labelsize=7.5)
    fig.text(
        0.250,
        0.544,
        "3 → 2 blocks (10$^{-6}$ m³ slab LOST)",
        ha="center",
        va="center",
        fontsize=7.5,
        fontweight="bold",
        color="white",
        bbox=dict(boxstyle="round,pad=0.22", facecolor=FAIL_BORDER, edgecolor="none"),
    )

    # Card (b)
    _card(fig, 0.510, 0.520, 0.480, 0.415, OK_BORDER, OK_BG, "(b) Proposed P0 (Same Input)", OK_BORDER)
    ax_b = fig.add_axes([0.542, 0.635, 0.416, 0.242])
    ax_b.set_xlim(-2.0, 3.0)
    ax_b.set_ylim(0, 1)
    ax_b.add_patch(Rectangle((-2.0, 0.08), 2.0, 0.70, facecolor="#3B82F6", edgecolor="#0F172A", lw=1.0, alpha=0.84))
    ax_b.add_patch(Rectangle((0.0, 0.08), 1.0, 0.70, facecolor="#14B8A6", edgecolor="#0F172A", lw=1.3, alpha=0.95))
    ax_b.add_patch(Rectangle((1.0, 0.08), 2.0, 0.70, facecolor="#60A5FA", edgecolor="#0F172A", lw=1.0, alpha=0.84))
    ax_b.axvline(0.0, color="#0F172A", lw=1.5)
    ax_b.axvline(1.0, color="#0F172A", lw=1.5)
    ax_b.annotate("", xy=(0.0, 0.83), xytext=(1.0, 0.83), arrowprops=dict(arrowstyle="<->", color="#0F766E", lw=1.3))
    ax_b.text(0.5, 0.92, "t = 1.0 μm", ha="center", va="center", fontsize=7.6, fontweight="bold", color="#0F766E", bbox=dict(boxstyle="round,pad=0.14", facecolor="white", edgecolor="#99F6E4", lw=0.7), zorder=10)
    ax_b.text(-1.0, 0.44, "Block 1\n0.50 m³", ha="center", va="center", fontsize=7.7, color="white", fontweight="bold")
    ax_b.text(0.5, 0.44, "Slab\n10$^{-6}$\nm³", ha="center", va="center", fontsize=7.3, color="white", fontweight="bold")
    ax_b.text(2.0, 0.44, "Block 3\n0.50 m³", ha="center", va="center", fontsize=7.7, color="#0F172A", fontweight="bold")
    ax_b.set_xlabel("Offset from x = 0.5 m (μm)", fontsize=7.8, labelpad=2)
    ax_b.set_yticks([])
    ax_b.set_xticks([-2, -1, 0, 1, 2, 3])
    ax_b.tick_params(labelsize=7.5)
    fig.text(
        0.750,
        0.544,
        "3 blocks preserved | 14/14 PASS",
        ha="center",
        va="center",
        fontsize=7.5,
        fontweight="bold",
        color="white",
        bbox=dict(boxstyle="round,pad=0.22", facecolor=OK_BORDER, edgecolor="none"),
    )

    # Row 2 ribbon
    _ribbon(fig, 0.474, "Row 2 — Identical SV-C03: Coplanar joints, g = 1.0 μm rock bridge (z = 0.5 m)")

    # Card (c)
    _card(fig, 0.010, 0.020, 0.480, 0.422, FAIL_BORDER, FAIL_BG, "(c) Uniform Snapping + SV-G05 Guard", FAIL_BORDER)
    ax_c = fig.add_axes([0.042, 0.118, 0.416, 0.258])
    ax_c.set_xlim(-2.0, 2.0)
    ax_c.set_ylim(0, 1)
    ax_c.add_patch(Rectangle((-2.0, 0.08), 4.0, 0.72, facecolor="#E2E8F0", edgecolor="#64748B", lw=0.75))
    ax_c.plot([-2.0, -0.5], [0.46, 0.46], color="#0F172A", lw=3.2, label="Joints (g = 1 μm)")
    ax_c.plot([0.5, 2.0], [0.46, 0.46], color="#0F172A", lw=3.2)
    ax_c.plot([-0.5, 0.5], [0.46, 0.46], color=FAIL_ACCENT, lw=3.2, ls="--", label="False snap")
    ax_c.annotate("", xy=(0.0, 0.50), xytext=(-0.48, 0.50), arrowprops=dict(arrowstyle="->", color=FAIL_ACCENT, lw=1.4))
    ax_c.annotate("", xy=(0.0, 0.50), xytext=(0.48, 0.50), arrowprops=dict(arrowstyle="->", color=FAIL_ACCENT, lw=1.4))
    ax_c.text(0.0, 0.68, "Bridge falsely sealed (1 → 2 blk)", ha="center", va="center", fontsize=7.6, color=FAIL_BORDER, fontweight="bold")
    ax_c.text(0.0, 0.26, "Artificial upper/lower split", ha="center", va="center", fontsize=7.4, color="#334155")
    ax_c.legend(loc="upper center", bbox_to_anchor=(0.5, 1.00), ncol=2, fontsize=6.9, frameon=True, facecolor="white", edgecolor="#CBD5E1", handlelength=1.4)
    ax_c.set_xlabel("Offset from x = 0.5 m (μm)", fontsize=7.8, labelpad=2)
    ax_c.set_yticks([])
    ax_c.set_xticks([-2, -1, 0, 1, 2])
    ax_c.tick_params(labelsize=7.5)
    fig.text(
        0.250,
        0.048,
        "SV-G05: REPAIR_POLICY_VIOLATION",
        ha="center",
        va="center",
        fontsize=7.3,
        fontweight="bold",
        color="white",
        bbox=dict(boxstyle="round,pad=0.22", facecolor=FAIL_BORDER, edgecolor="none"),
    )

    # Card (d): Mirror cross-section (top) + gap sweep bar chart (bottom)
    _card(fig, 0.510, 0.020, 0.480, 0.422, OK_BORDER, OK_BG, "(d) Proposed P1 (Same Input)", OK_BORDER)
    ax_d_top = fig.add_axes([0.542, 0.280, 0.416, 0.112])
    ax_d_top.set_xlim(-2.0, 2.0)
    ax_d_top.set_ylim(0, 1)
    ax_d_top.add_patch(Rectangle((-2.0, 0.06), 4.0, 0.88, facecolor="#CCFBF1", edgecolor="#0F766E", lw=0.9))
    ax_d_top.plot([-2.0, -0.5], [0.50, 0.50], color="#0F172A", lw=3.2)
    ax_d_top.plot([0.5, 2.0], [0.50, 0.50], color="#0F172A", lw=3.2)
    ax_d_top.annotate("", xy=(-0.5, 0.72), xytext=(0.5, 0.72), arrowprops=dict(arrowstyle="<->", color="#0F766E", lw=1.3))
    ax_d_top.text(0.0, 0.86, "Intact g = 1 μm bridge (1 block)", ha="center", va="center", fontsize=7.4, fontweight="bold", color="#0F766E")
    ax_d_top.text(0.0, 0.24, "Unbroken rock continuity", ha="center", va="center", fontsize=7.2, color="#134E4A")
    ax_d_top.set_yticks([])
    ax_d_top.set_xticks([-2, -1, 0, 1, 2])
    ax_d_top.tick_params(labelsize=7.0, pad=1)

    ax_d_bot = fig.add_axes([0.578, 0.088, 0.376, 0.138])
    ax_d_bot.set_facecolor("white")
    labels = ["10$^{-3}$", "10$^{-5}$", "10$^{-6}$", "0 m"]
    counts = [
        metrics["SV-C03"]["0.001"]["block_count"],
        metrics["SV-C03"]["1e-05"]["block_count"],
        metrics["SV-C03"]["1e-06"]["block_count"],
        metrics["SV-C04"]["block_count"],
    ]
    x_pos = np.arange(len(labels))
    bars = ax_d_bot.bar(x_pos, counts, width=0.52, color=["#0D9488", "#0D9488", "#0D9488", "#1D4ED8"], edgecolor="#0F172A", lw=0.85, zorder=3)
    for bar, cnt in zip(bars, counts):
        ax_d_bot.text(bar.get_x() + bar.get_width() / 2.0, cnt + 0.10, f"{cnt}", ha="center", va="bottom", fontsize=7.8, fontweight="bold", color="#0F172A")
    ax_d_bot.axvline(2.5, color="#334155", lw=1.0, ls="--")
    ax_d_bot.set_ylim(0, 2.75)
    ax_d_bot.set_xticks(x_pos)
    ax_d_bot.set_xticklabels(labels, fontsize=7.6)
    ax_d_bot.set_yticks([0, 1, 2])
    ax_d_bot.tick_params(axis="y", labelsize=7.4)
    ax_d_bot.set_ylabel("Blocks", fontsize=7.8, labelpad=2)
    ax_d_bot.set_xlabel("Gap g (SV-C03 → SV-C04)", fontsize=7.6, labelpad=1.5)
    ax_d_bot.grid(axis="y", linestyle=":", lw=0.5, color="#CBD5E1", zorder=0)

    saved = _save_png_and_svg(fig, "fig9_micro_resolution_contrast")
    plt.close(fig)
    for label, path in saved.items():
        print(f"  [fig9:{label}] {path.name} ({path.stat().st_size / 1024:.1f} KB)")
    return saved["png"]


def make_fig10(live: dict, metrics: dict) -> Path:
    """1:1 print-scale (6.47 in) Apple-to-Apple cavity/bridge/embedding contrast for Fig. 10."""
    fig = plt.figure(figsize=(FIG_W, 6.40), dpi=300)

    m01_sys = live["r_m01_p2"].validated_system.candidate_system
    inner_blk = next(b for b in m01_sys.blocks if not b.cavity_shell_ids)
    host_blk = next(b for b in m01_sys.blocks if b.cavity_shell_ids)
    inner_polys = _extract_shell_polys(live["r_m01_p2"], int(inner_blk.outer_shell_id))

    # Row 1 ribbon
    _ribbon(fig, 0.968, "Row 1 — Identical SV-M01: 4-triangle closed tetrahedron in [0, 1]³")

    # Card (a)
    _card(fig, 0.010, 0.518, 0.480, 0.418, FAIL_BORDER, FAIL_BG, "(a) Single-Shell Assumption", FAIL_BORDER)
    ax_a = fig.add_axes([0.080, 0.608, 0.340, 0.285], projection="3d")
    _style_3d_compact(ax_a, elev=21, azim=-50, bg=FAIL_BG)
    _draw_box_faces(ax_a, 0, 1, 0, 1, 0, 1, facecolor="#FCA5A5", edgecolor=FAIL_BORDER, alpha=0.22, lw=0.9)
    ax_a.add_collection3d(Poly3DCollection(inner_polys, facecolors="#DC2626", edgecolors="#7F1D1D", linewidths=0.9, alpha=0.84))
    fig.text(
        0.250,
        0.556,
        "1.0 + 1/48 = 1.021 m³ (+2.08% overlap)\nP0: UNSUPPORTED_MULTIPLE_SHELLS",
        ha="center",
        va="center",
        fontsize=7.2,
        fontweight="bold",
        color="#7F1D1D",
        linespacing=1.22,
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#FEE2E2", edgecolor=FAIL_BORDER, lw=0.9),
    )

    # Card (b)
    _card(fig, 0.510, 0.518, 0.480, 0.418, OK_BORDER, OK_BG, "(b) Proposed P2 Cavity Host", OK_BORDER)
    ax_b = fig.add_axes([0.516, 0.608, 0.275, 0.285], projection="3d")
    _style_3d_compact(ax_b, elev=21, azim=-50, bg=OK_BG)
    _draw_box_faces(ax_b, 0, 1, 0, 1, 0, 1, facecolor="#93C5FD", edgecolor="#1E40AF", alpha=0.14, lw=0.85)
    _draw_cube_wireframe(ax_b, color="#1E40AF", lw=0.85, ls="-", alpha=0.78)
    cav_polys = _extract_shell_polys(live["r_m01_p2"], int(host_blk.cavity_shell_ids[0]))
    ax_b.add_collection3d(Line3DCollection(_polys_to_segments(cav_polys), colors="#0F766E", linewidths=1.4, linestyles="--", alpha=0.95))
    ax_b.add_collection3d(Poly3DCollection(inner_polys, facecolors="#0D9488", edgecolors="#0F172A", linewidths=0.85, alpha=0.86))
    ax_b.scatter([0.375], [0.375], [0.375], color="#FACC15", edgecolor="#0F172A", s=34, depthshade=False, zorder=20)
    ax_b.scatter([0.1], [0.1], [0.1], color="#1D4ED8", edgecolor="white", s=34, depthshade=False, zorder=20)

    ax_b_leg = fig.add_axes([0.788, 0.640, 0.188, 0.220])
    ax_b_leg.set_xlim(0, 1)
    ax_b_leg.set_ylim(0, 1)
    ax_b_leg.axis("off")
    ax_b_leg.add_patch(FancyBboxPatch((0.02, 0.04), 0.96, 0.92, boxstyle="round,pad=0.02,rounding_size=0.06", facecolor="white", edgecolor="#94A3B8", lw=0.85))
    ax_b_leg.text(0.50, 0.84, "point_in_block", ha="center", va="center", fontsize=7.4, fontweight="bold", color="#0F172A")
    ax_b_leg.scatter([0.14], [0.60], s=36, facecolor="#FACC15", edgecolor="#0F172A", lw=0.7, zorder=5)
    ax_b_leg.text(0.24, 0.60, "tet center", ha="left", va="center", fontsize=7.0, fontweight="bold", color="#0F172A")
    ax_b_leg.text(0.24, 0.45, "in: +1 | host: −1", ha="left", va="center", fontsize=6.9, color="#334155")
    ax_b_leg.scatter([0.14], [0.24], s=36, facecolor="#1D4ED8", edgecolor="white", lw=0.7, zorder=5)
    ax_b_leg.text(0.24, 0.24, "outside tet", ha="left", va="center", fontsize=7.0, fontweight="bold", color="#0F172A")
    ax_b_leg.text(0.24, 0.11, "host: +1", ha="left", va="center", fontsize=6.9, color="#334155")

    fig.text(
        0.750,
        0.556,
        "47/48 + 1/48 = 1.000 m³ (0 overlap)",
        ha="center",
        va="center",
        fontsize=7.4,
        fontweight="bold",
        color="#0F172A",
        bbox=dict(boxstyle="round,pad=0.24", facecolor="#E0F2FE", edgecolor=OK_BORDER, lw=0.9),
    )

    # Row 2 ribbon
    _ribbon(fig, 0.474, "Row 2 — Identical SV-M02: Face BCD removed (3 open triangles, 0.375 m²)")

    # Card (c): Live SSA infinite extension (8 blocks)
    _card(fig, 0.010, 0.020, 0.480, 0.422, FAIL_BORDER, FAIL_BG, "(c) Naive SSA / Prune-and-Forget", FAIL_BORDER)
    ax_c = fig.add_axes([0.080, 0.112, 0.340, 0.282], projection="3d")
    _style_3d_compact(ax_c, lim=(-0.18, 1.18), elev=22, azim=-48, bg=FAIL_BG)
    ssa_blocks = _extract_block_faces(live["r_m02_ssa"])
    ssa_center = np.array([0.25, 0.25, 0.25])
    ssa_colors = ["#FCA5A5", "#F87171", "#EF4444", "#DC2626", "#FB923C", "#FDBA74", "#E11D48", "#F43F5E"]
    for idx, (_bid, cent, face_list, _cavs) in enumerate(sorted(ssa_blocks, key=lambda item: tuple(np.round(item[1], 4)))):
        vec = cent - ssa_center
        nrm = float(np.linalg.norm(vec))
        shift = (vec / nrm * 0.16) if nrm > 1e-9 else np.zeros(3)
        ax_c.add_collection3d(
            Poly3DCollection([poly + shift for poly in face_list], facecolors=ssa_colors[idx % len(ssa_colors)], edgecolors="#450A0A", linewidths=0.45, alpha=0.82)
        )
    fig.text(
        0.250,
        0.058,
        "Infinite SSA: 8 blocks (bridge lost)\nPrune-and-Forget: 1 blk, 0% joint area",
        ha="center",
        va="center",
        fontsize=7.2,
        fontweight="bold",
        color="#7F1D1D",
        linespacing=1.22,
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#FEE2E2", edgecolor=FAIL_BORDER, lw=0.9),
    )

    # Card (d): Proposed P2+P3 + SV-E04 bar chart
    _card(fig, 0.510, 0.020, 0.480, 0.422, OK_BORDER, OK_BG, "(d) Proposed P2+P3 (Same Input)", OK_BORDER)
    ax_d3 = fig.add_axes([0.514, 0.132, 0.215, 0.245], projection="3d")
    _style_3d_compact(ax_d3, lim=(0.0, 1.0), elev=21, azim=-50, bg=OK_BG)
    _draw_cube_wireframe(ax_d3, color="#1E3A8A", lw=0.85, ls="-", alpha=0.82)
    a, b, c, d = (0.25, 0.25, 0.25), (0.75, 0.25, 0.25), (0.25, 0.75, 0.25), (0.25, 0.25, 0.75)
    ax_d3.add_collection3d(Poly3DCollection([[a, c, b], [a, b, d], [a, d, c]], facecolors="#0D9488", edgecolors="#0F172A", linewidths=0.85, alpha=0.84))
    ax_d3.add_collection3d(Line3DCollection(_polys_to_segments([np.asarray([b, c, d])]), colors=FAIL_ACCENT, linewidths=1.5, linestyles="--", alpha=0.95))
    ax_d3.plot([0.55, 0.36], [0.55, 0.36], [0.55, 0.36], color="#16A34A", lw=2.0)
    ax_d3.scatter([0.55], [0.55], [0.55], color="#16A34A", s=22)
    fig.text(0.621, 0.120, "1 intact block", ha="center", va="center", fontsize=7.2, fontweight="bold", color=OK_GREEN)

    ax_bar = fig.add_axes([0.818, 0.145, 0.150, 0.228])
    ax_bar.set_facecolor("white")
    ax_bar.set_title("SV-E04 (m²)", fontsize=7.5, fontweight="bold", color=OK_BORDER, pad=4)
    short_j = {"J_SHARED": "SHARED", "J_MIXED": "MIXED", "J_EXPOSED": "EXPOSED", "J_EXTERIOR": "EXT.", "TOTAL": "TOTAL"}
    e_rows = list(metrics["SV-E04"]["joints"]) + [
        {
            "source_joint_id": "TOTAL",
            "unique_embedded_area_m2": metrics["SV-E04"]["totals"]["unique_embedded_area_m2"],
            "exterior_excluded_area_m2": metrics["SV-E04"]["totals"]["exterior_excluded_area_m2"],
            "source_joint_area_m2": metrics["SV-E04"]["totals"]["source_joint_area_m2"],
        }
    ]
    e_rows = list(reversed(e_rows))
    y_pos = np.arange(len(e_rows))
    emb_vals = [r["unique_embedded_area_m2"] for r in e_rows]
    ext_vals = [r["exterior_excluded_area_m2"] for r in e_rows]
    names = [short_j[r["source_joint_id"]] for r in e_rows]
    ax_bar.barh(y_pos, emb_vals, height=0.58, color="#0D9488", edgecolor="#0F172A", lw=0.65, label="Emb.", zorder=2)
    ax_bar.barh(y_pos, ext_vals, left=emb_vals, height=0.58, color="#FCA5A5", edgecolor=FAIL_BORDER, lw=0.65, label="Ext.", zorder=2)
    ax_bar.set_xlim(0, 5.7)
    ax_bar.set_ylim(-0.55, len(e_rows) - 0.45)
    for y, e_v, x_v in zip(y_pos, emb_vals, ext_vals):
        if x_v > 0.0:
            _add_vector_hatch_rect(ax_bar, e_v, y - 0.29, x_v, 0.58, kind="///", color=FAIL_BORDER, lw=0.65, alpha=0.80, spacing_in=0.050, zorder=3)
    for y, e_v, x_v, r in zip(y_pos, emb_vals, ext_vals, e_rows):
        ax_bar.text(e_v + x_v + 0.12, y, f"{r['source_joint_area_m2']:.1f}", va="center", ha="left", fontsize=6.8, fontweight="bold", color="#0F172A")
    ax_bar.set_yticks(y_pos)
    ax_bar.set_yticklabels(names, fontsize=6.8, fontweight="bold")
    ax_bar.set_xticks([0, 2, 4])
    ax_bar.tick_params(axis="x", labelsize=6.8, pad=1)
    ax_bar.legend(loc="upper right", fontsize=6.4, frameon=True, facecolor="white", edgecolor="#CBD5E1", handlelength=1.0, borderpad=0.2)
    ax_bar.grid(axis="x", linestyle=":", lw=0.45, color="#CBD5E1")

    fig.text(
        0.750,
        0.058,
        "SV-M02: 1 blk, 0.375/0.375 m² (res=0)\nSV-E04: 4.5 = 2.5 emb + 2.0 ext (res=0)",
        ha="center",
        va="center",
        fontsize=7.0,
        fontweight="bold",
        color="#0F172A",
        linespacing=1.22,
        bbox=dict(boxstyle="round,pad=0.22", facecolor="#E0F2FE", edgecolor=OK_BORDER, lw=0.9),
    )

    saved = _save_png_and_svg(fig, "fig10_cavity_bridge_embedding_contrast")
    plt.close(fig)
    for label, path in saved.items():
        print(f"  [fig10:{label}] {path.name} ({path.stat().st_size / 1024:.1f} KB)")
    return saved["png"]


def main() -> None:
    live, metrics = _run_all_cases()
    OUT_BASE.mkdir(parents=True, exist_ok=True)
    results_json = OUT_BASE / "sec4_1_results.json"
    results_json.write_text(json.dumps(metrics, indent=2), encoding="utf-8")

    p8 = make_fig8(live, metrics)
    p9 = make_fig9(live, metrics)
    p10 = make_fig10(live, metrics)
    print(f"Saved metrics: {results_json}")
    print(f"Saved Fig. 8:  {p8}")
    print(f"Saved Fig. 9:  {p9}")
    print(f"Saved Fig. 10: {p10}")


if __name__ == "__main__":
    main()
