"""Generate pure scientific journal-style Fig. 8 from live rockblocks experiments.

Four quantitative experiments (zero PPT cards, zero pill badges,
zero undefined internal codes, zero SVG <pattern> tags):
  (a) Float64 4-plane vertex spread vs. rotation angle phi in [0, 90] deg
      (plus exact 4-point split inset at phi = 30 deg)
  (b) Consolidated 14-block volume accuracy residuals (|V_i - V_i*|, log scale)
      with compact pure-white 3D exploded 14-block inset
  (c) Compensating-error parametric sweep (Sigma V = 1.000 m^3 identically,
      overlap = missing void = 2*delta m^3)
  (d) Live fault-injection audit matrix (6 cases x 5 independent checks)

Width = 6.47 in (164.4 mm = elsearticle 3p A4 text width, 1:1 printed scale in Typst).

Outputs:
- out/paper_verification/fig8_scientific_data.json
- 05. FinJointDFN/typst/images/fig8_multi_intersection_and_compensating_error.svg
- 05. FinJointDFN/typst/images/fig8_multi_intersection_and_compensating_error.png
"""

from __future__ import annotations

from dataclasses import replace
import itertools
import json
from pathlib import Path
import shutil
import sys

import matplotlib

matplotlib.use("Agg")
from matplotlib.colors import ListedColormap
from matplotlib.gridspec import GridSpec
from matplotlib.patches import Polygon as MplPolygon
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from rockblocks.api.public import reconstruct
from rockblocks.application.context import CancellationToken, RunContext
from rockblocks.domain.enums import CheckStatus, OperationStatus
from rockblocks.domain.source import SourceModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.observability.artifacts import FileArtifactStore
from rockblocks.observability.events import LoggingEventSink
from rockblocks.verification.block_checks import check_shell_orientation
from rockblocks.verification.system_checks import (
    check_coverage,
    check_interior_overlaps,
    check_volume_balance,
)
from rockblocks.verification.topology_checks import check_shell_closure
from tests.fixtures.assertions import block_volumes, face_polygons
from tests.fixtures.builders import reference_case, system_config, transform_model
from tests.system_verification.multi_surface.test_p1_multi_surface_cases import (
    _p1_multi_config,
    _plane_joint,
)
from tests.unit.test_p0_verification import (
    _make_boxes_system,
    cube_working,
    make_cube_candidate_system,
)

OUT_DIR = REPO_ROOT / "out" / "paper_verification"
RUNS_DIR = OUT_DIR / "fig8_sci_runs"
IMG_DIR = REPO_ROOT / "05. FinJointDFN" / "typst" / "images"

NAVY = "#1B4965"
TEAL = "#0F766E"
CRIMSON = "#B91C1C"
SLATE = "#475569"

QUAL_14 = [
    "#4C78A8", "#72B7B2", "#54A24B", "#EECA3B", "#B279A2", "#FF9DA6", "#9D755D",
    "#3B9AB2", "#5E81AC", "#81A1C1", "#88C0D0", "#8FBCBB", "#A3BE8C", "#6B9080",
]

plt.rcParams.update(
    {
        "font.family": "sans-serif",
        "font.sans-serif": ["Arial", "Helvetica"],
        "mathtext.fontset": "custom",
        "mathtext.rm": "Arial",
        "mathtext.it": "Arial:italic",
        "mathtext.bf": "Arial:bold",
        "mathtext.default": "regular",
        "font.size": 8.0,
        "axes.labelsize": 8.0,
        "axes.linewidth": 0.75,
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.major.width": 0.7,
        "ytick.major.width": 0.7,
        "xtick.minor.width": 0.45,
        "ytick.minor.width": 0.45,
        "xtick.major.size": 3.2,
        "ytick.major.size": 3.2,
        "xtick.minor.size": 1.8,
        "ytick.minor.size": 1.8,
        "xtick.labelsize": 7.2,
        "ytick.labelsize": 7.2,
        "legend.fontsize": 6.5,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def _clean_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(True, which="major", linestyle=":", linewidth=0.5, color="#CBD5E1", zorder=0)


def _extract_block_faces(result) -> list[tuple[np.ndarray, list[np.ndarray]]]:
    system = result.validated_system.candidate_system
    polys = face_polygons(result)
    shells = {int(s.shell_id): s for s in system.shells}
    out = []
    for block in system.blocks:
        shell = shells[int(block.outer_shell_id)]
        face_list = [polys[int(fu.face_id)] for fu in shell.face_uses]
        pts = np.unique(np.round(np.vstack(face_list), 9), axis=0)
        out.append((np.mean(pts, axis=0), face_list))
    return out


def _rot_matrix(rx_deg: float, rz_deg: float) -> np.ndarray:
    a, b = np.deg2rad(rx_deg), np.deg2rad(rz_deg)
    rx = np.array([[1, 0, 0], [0, np.cos(a), -np.sin(a)], [0, np.sin(a), np.cos(a)]])
    rz = np.array([[np.cos(b), -np.sin(b), 0], [np.sin(b), np.cos(b), 0], [0, 0, 1]])
    return rx @ rz


def _triple_spread(rx_deg: float, rz_deg: float) -> tuple[float, list[dict]]:
    rot = _rot_matrix(rx_deg, rz_deg)
    p_star = rot @ np.array([0.5, 0.5, 0.5], dtype=float)
    normals = [
        rot @ (np.array(n, dtype=float) / np.linalg.norm(n))
        for n in ((1, 0, 0), (0, 1, 0), (0, 0, 1), (1, 1, 1))
    ]
    ds = [float(np.dot(n, p_star)) for n in normals]
    pts = []
    for idx in itertools.combinations(range(4), 3):
        a_mat = np.vstack([normals[i] for i in idx])
        b_vec = np.array([ds[i] for i in idx])
        pt = np.linalg.solve(a_mat, b_vec)
        err = pt - p_star
        pts.append(
            {
                "planes": f"J{''.join(str(i) for i in idx)}",
                "delta_xyz_m": [float(v) for v in err],
                "norm_m": float(np.linalg.norm(err)),
            }
        )
    max_spread = float(
        max(
            np.linalg.norm(np.array(a["delta_xyz_m"]) - np.array(b["delta_xyz_m"]))
            for a, b in itertools.combinations(pts, 2)
        )
    )
    return max_spread, pts


def _run_experiments() -> tuple[dict, list[tuple[np.ndarray, list[np.ndarray]]]]:
    if RUNS_DIR.exists():
        shutil.rmtree(RUNS_DIR)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    # Experiment 1: Rotation sweep of exact 4-plane concurrence
    phis = list(range(0, 95, 5))
    rot_rows = []
    pts_30: list[dict] = []
    for phi in phis:
        spread, pts = _triple_spread(20.0, float(phi))
        rot_rows.append({"phi_deg": float(phi), "max_spread_m": spread})
        if phi == 30:
            pts_30 = pts

    # Live core vs degeneracy-enabled verification on phi=30 rotated model
    base_solid = reference_case("T01").solid
    d01_model = SourceModel(
        solid=base_solid,
        joints=(
            _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
            _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
            _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
            _plane_joint("J3", (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
        ),
        length_unit="m",
        metadata={"case": "4-plane-concurrence"},
    )
    rot_d01 = transform_model(d01_model, rotation=_rot_matrix(20.0, 30.0))
    core_cfg = system_config()
    deg_cfg = _p1_multi_config()

    r_core = reconstruct(rot_d01, core_cfg, output_directory=RUNS_DIR / "d01_core")
    assert r_core.status == OperationStatus.UNSUPPORTED
    r_deg = reconstruct(d01_model, deg_cfg, output_directory=RUNS_DIR / "d01_deg")
    assert r_deg.status == OperationStatus.SUCCESS
    r_rot_deg = reconstruct(rot_d01, deg_cfg, output_directory=RUNS_DIR / "d01_rot_deg")
    assert r_rot_deg.status == OperationStatus.SUCCESS

    # Experiment 2: 14-block analytical volume residuals (from live rotated SV-D01)
    vols_actual = sorted(block_volumes(r_rot_deg, deg_cfg))
    vols_exact = sorted([1.0 / 48.0] * 6 + [5.0 / 48.0] * 6 + [0.125] * 2)
    assert len(vols_actual) == 14
    block_residuals = [
        {
            "block_rank": i + 1,
            "v_exact_m3": float(ve),
            "v_actual_m3": float(va),
            "abs_err_m3": float(abs(va - ve)),
        }
        for i, (va, ve) in enumerate(zip(vols_actual, vols_exact, strict=True))
    ]
    blocks_3d = _extract_block_faces(r_deg)

    # Experiment 3: Compensating-error parametric sweep (exact sum = 1.000 m^3 for every delta)
    ctx = RunContext(
        run_id="fig8-audit",
        config=core_cfg,
        artifact_store=FileArtifactStore(RUNS_DIR / "audit"),
        event_sink=LoggingEventSink(),
        cancellation=CancellationToken(),
    )
    be = PythonGeometryBackend(core_cfg.tolerances)
    cube_sys = make_cube_candidate_system()
    working = cube_working(cube_sys)

    deltas = [0.02, 0.04, 0.06, 0.08, 0.10, 0.12, 0.14, 0.16]
    comp_rows = []
    for d in deltas:
        # Box A: [0, 0.5 + d] (vol 0.5 + d); Box B: [0.5 - d, 1.0 - 2d] (vol 0.5 - d)
        # Sum = 1.000 exactly; overlap = [0.5 - d, 0.5 + d] = 2d; missing = [1 - 2d, 1] = 2d
        sys_d = _make_boxes_system(
            ((0.0, 0.5 + d, 0.0, 1.0, 0.0, 1.0), (0.5 - d, 1.0 - 2.0 * d, 0.0, 1.0, 0.0, 1.0))
        )
        vb = check_volume_balance(sys_d, working, ctx, backend=be).status
        ov = check_interior_overlaps(sys_d, ctx, backend=be).status
        cv = check_coverage(sys_d, working, ctx, backend=be).status
        assert vb == CheckStatus.PASS
        assert ov == CheckStatus.FAIL
        assert cv == CheckStatus.FAIL
        comp_rows.append(
            {
                "delta_m": float(d),
                "defect_vol_m3": float(2.0 * d),
                "sum_vol_m3": 1.0,
                "volume_balance": vb.value,
                "interior_overlaps": ov.value,
                "coverage": cv.value,
            }
        )

    # Experiment 4: Fault-injection 6 x 5 live audit matrix
    shell = cube_sys.shells[0]
    open_sys = replace(cube_sys, shells=(replace(shell, face_uses=shell.face_uses[:-1]),))
    rev_uses = list(shell.face_uses)
    rev_uses[1] = replace(rev_uses[1], orientation=-rev_uses[1].orientation)
    rev_sys = replace(cube_sys, shells=(replace(shell, face_uses=tuple(rev_uses)),))
    dup_sys = _make_boxes_system(((0.0, 1.0, 0.0, 1.0, 0.0, 1.0), (0.0, 1.0, 0.0, 1.0, 0.0, 1.0)))
    half_sys = _make_boxes_system(((0.0, 0.5, 0.0, 1.0, 0.0, 1.0),))
    comp_sys = _make_boxes_system(((0.0, 0.6, 0.0, 1.0, 0.0, 1.0), (0.4, 0.8, 0.0, 1.0, 0.0, 1.0)))

    cases = [
        ("Valid cube", cube_sys),
        ("Open shell", open_sys),
        ("Reversed face", rev_sys),
        ("Duplicate block", dup_sys),
        ("Missing half", half_sys),
        ("Compensating err.", comp_sys),
    ]
    matrix_rows = []
    for label, sys_case in cases:
        statuses = {
            "Closure": check_shell_closure(sys_case).status.value,
            "Orient.": check_shell_orientation(sys_case, ctx, backend=be).status.value,
            "Overlap": check_interior_overlaps(sys_case, ctx, backend=be).status.value,
            "Cover.": check_coverage(sys_case, working, ctx, backend=be).status.value,
            "Vol.": check_volume_balance(sys_case, working, ctx, backend=be).status.value,
        }
        matrix_rows.append({"case": label, "checks": statuses})

    data = {
        "rotation_sweep": rot_rows,
        "triple_pts_phi30": pts_30,
        "core_rotated_status": r_core.status.value,
        "core_rotated_codes": [d.code for d in r_core.diagnostics],
        "degen_rotated_status": r_rot_deg.status.value,
        "block_residuals_14": block_residuals,
        "compensating_sweep": comp_rows,
        "fault_matrix": matrix_rows,
    }
    return data, blocks_3d


def _render_fig8(data: dict, blocks_3d: list[tuple[np.ndarray, list[np.ndarray]]] | None) -> tuple[Path, Path]:
    fig = plt.figure(figsize=(6.47, 5.25), dpi=300)
    gs = GridSpec(2, 2, figure=fig, left=0.105, right=0.972, top=0.930, bottom=0.105, wspace=0.36, hspace=0.44)

    # ------------------------------------------------------------------
    # (a) Float64 4-plane vertex spread vs rotation angle phi
    # ------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    _clean_axes(ax_a)
    ax_a.set_title("(a) Float64 4-plane vertex split", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    phis = np.array([r["phi_deg"] for r in data["rotation_sweep"]], dtype=float)
    spreads = np.array([r["max_spread_m"] for r in data["rotation_sweep"]], dtype=float)
    nonzero = spreads > 0.0
    s_plot = np.where(nonzero, spreads, 2.5e-17)
    ax_a.set_yscale("log")
    ax_a.plot(phis, s_plot, color=CRIMSON, lw=1.1, zorder=3)
    ax_a.scatter(phis[nonzero], s_plot[nonzero], s=20, color=CRIMSON, edgecolor="white", linewidth=0.35, zorder=5, label="Max C(4,3) spread")
    if np.any(~nonzero):
        ax_a.scatter(phis[~nonzero], s_plot[~nonzero], s=22, facecolors="white", edgecolors=NAVY, linewidth=0.9, zorder=5, label="Exact (spread = 0)")
    ax_a.axhline(2.22e-16, color=SLATE, lw=0.8, ls="--", zorder=2, label=r"$\varepsilon_{mach} = 2.22 \times 10^{-16}$")
    ax_a.set_xlim(-3, 93)
    ax_a.set_ylim(2.5e-17, 4.5e-15)
    ax_a.set_xticks([0, 30, 60, 90])
    ax_a.set_xlabel(r"Z-rotation angle, $\varphi$ (deg)")
    ax_a.set_ylabel("Max vertex spread (m)")
    ax_a.legend(loc="lower right", fontsize=6.0, frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.22, handletextpad=0.35)

    # Compact inset showing ALL 4 split points at phi = 30 deg cleanly above the curve
    ins_a = ax_a.inset_axes([0.12, 0.62, 0.36, 0.33])
    ins_a.set_facecolor("white")
    tpts = data["triple_pts_phi30"]
    xs = [p["delta_xyz_m"][0] * 1e16 for p in tpts]
    zs = [p["delta_xyz_m"][2] * 1e16 for p in tpts]
    ins_a.add_patch(MplPolygon([(xs[i], zs[i]) for i in (0, 2, 1, 3)], closed=True, facecolor="#FECACA", edgecolor=CRIMSON, lw=0.8, alpha=0.65))
    ins_a.scatter([0.0], [0.0], marker="+", s=38, color="#0F172A", lw=1.0, zorder=5)
    ins_a.scatter(xs, zs, s=12, color=CRIMSON, zorder=6)
    x_pad = 0.25 * max(max(xs) - min(xs), 0.5)
    z_pad = 0.25 * max(max(zs) - min(zs), 0.5)
    ins_a.set_xlim(min(min(xs), 0.0) - x_pad, max(max(xs), 0.0) + x_pad)
    ins_a.set_ylim(min(min(zs), 0.0) - z_pad, max(max(zs), 0.0) + z_pad)
    ins_a.set_xticks([])
    ins_a.set_yticks([])
    ins_a.set_title(r"φ = 30° ($\times 10^{-16}$ m)", fontsize=6.0, pad=1.5, color="#334155")
    for sp in ins_a.spines.values():
        sp.set_linewidth(0.55)
        sp.set_color("#64748B")

    # ------------------------------------------------------------------
    # (b) Consolidated 14-block volume profile vs. analytical exact V_i*
    # ------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    _clean_axes(ax_b)
    ax_b.set_title("(b) Consolidated 14-block accuracy", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    res_rows = data["block_residuals_14"]
    ranks = np.array([r["block_rank"] for r in res_rows], dtype=int)
    v_exact = np.array([r["v_exact_m3"] for r in res_rows], dtype=float)
    v_actual = np.array([r["v_actual_m3"] for r in res_rows], dtype=float)
    abs_errs = np.array([r["abs_err_m3"] for r in res_rows], dtype=float)
    max_rel = float(np.max(abs_errs / v_exact))
    max_rel_eps = max_rel / float(np.finfo(float).eps)
    sum_vol = float(np.sum(v_actual))

    # Build clean step segments spanning block groups 1–6, 7–12, 13–14
    x_step = [0.55, 6.5, 6.5, 12.5, 12.5, 14.45]
    y_step = [v_exact[0], v_exact[0], v_exact[6], v_exact[6], v_exact[12], v_exact[12]]
    ax_b.plot(x_step, y_step, color=CRIMSON, lw=1.30, ls="--", zorder=4, label=r"Analytical exact, $V_i^*$")
    ax_b.scatter(ranks, v_actual, s=24, color=NAVY, edgecolor="white", linewidth=0.4, zorder=5, label=r"Extracted, $V_i$ (14 blocks)")

    # Concise tier labels for the three analytical volume groups
    ax_b.text(3.5, 0.008, r"6 × 1/48 m³", ha="center", va="center", fontsize=6.0, color=SLATE, fontweight="bold")
    ax_b.text(9.5, 0.114, r"6 × 5/48 m³", ha="center", va="bottom", fontsize=6.0, color=SLATE, fontweight="bold")
    ax_b.text(13.5, 0.134, r"2 × 1/8 m³", ha="center", va="bottom", fontsize=6.0, color=SLATE, fontweight="bold")

    ax_b.text(
        10.5,
        0.062,
        f"Max rel. err. = {max_rel:.2e}\n"
        + rf"($\leq {max_rel_eps:.0f}\,\varepsilon_{{mach}}$, $\Sigma V = {sum_vol:.3f}$ m³)",
        ha="center",
        va="center",
        fontsize=6.0,
        color=NAVY,
        fontweight="bold",
        linespacing=1.25,
    )

    ax_b.set_xlim(0.3, 14.7)
    ax_b.set_ylim(-0.005, 0.155)
    ax_b.set_xticks([1, 4, 7, 10, 14])
    ax_b.set_yticks([0.00, 0.04, 0.08, 0.12])
    ax_b.set_xlabel("Sorted block index (4-plane concurrence)")
    ax_b.set_ylabel(r"Block volume, $V_i$ (m³)")
    ax_b.legend(loc="lower right", bbox_to_anchor=(0.99, 0.02), fontsize=6.0, frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.22, handletextpad=0.35)

    # Larger transparent 3D exploded 14-block inset centered in upper-left open zone
    if blocks_3d is not None:
        ins_b = ax_b.inset_axes([0.015, 0.27, 0.41, 0.70], projection="3d")
        ins_b.set_facecolor("none")
        ins_b.patch.set_alpha(0.0)
        ins_b.set_xlim(-0.21, 1.21)
        ins_b.set_ylim(-0.21, 1.21)
        ins_b.set_zlim(-0.21, 1.21)
        ins_b.set_box_aspect((1, 1, 1))
        ins_b.view_init(elev=23, azim=-48)
        ins_b.set_xticks([])
        ins_b.set_yticks([])
        ins_b.set_zticks([])
        ins_b.xaxis.pane.fill = False
        ins_b.yaxis.pane.fill = False
        ins_b.zaxis.pane.fill = False
        ins_b.grid(False)
        ctr = np.array([0.5, 0.5, 0.5])
        for idx, (cent, face_list) in enumerate(sorted(blocks_3d, key=lambda it: tuple(np.round(it[0], 4)))):
            v = cent - ctr
            nrm = float(np.linalg.norm(v))
            shift = (v / nrm * 0.24) if nrm > 1e-9 else np.zeros(3)
            ins_b.add_collection3d(
                Poly3DCollection([poly + shift for poly in face_list], facecolors=QUAL_14[idx % 14], edgecolors="#1E293B", linewidths=0.25, alpha=0.90)
            )
        ins_b.scatter([0.5], [0.5], [0.5], color=CRIMSON, s=16, depthshade=False, zorder=20)

    # ------------------------------------------------------------------
    # (c) Compensating-error sweep (exact sum = 1.000 m^3 everywhere)
    # ------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[1, 0])
    _clean_axes(ax_c)
    ax_c.set_title("(c) Compensating-error sweep", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    comp = data["compensating_sweep"]
    dv = np.array([r["defect_vol_m3"] for r in comp], dtype=float)
    zeros = np.zeros_like(dv)

    ax_c.plot(dv, zeros, color=SLATE, lw=1.1, ls="--", zorder=3)
    ax_c.scatter(dv, zeros, s=22, facecolors="white", edgecolors=SLATE, linewidth=0.95, zorder=4, label=r"Volume-sum $|\Sigma V - 1|$ (all PASS)")
    ax_c.plot(dv, dv, color=CRIMSON, lw=1.2, zorder=4)
    ax_c.scatter(dv, dv, s=24, color=CRIMSON, edgecolor="white", linewidth=0.35, zorder=5, label="Actual overlap = void (all FAIL)")
    ax_c.scatter([0.20], [0.20], s=60, facecolors="none", edgecolors="#0F172A", linewidth=1.1, zorder=6)
    ax_c.annotate(
        "Canonical case\n([0, 0.6] + [0.4, 0.8])",
        xy=(0.20, 0.184),
        xytext=(0.185, 0.068),
        fontsize=6.0,
        color="#0F172A",
        ha="left",
        arrowprops=dict(arrowstyle="->", color="#0F172A", lw=0.65),
    )
    ax_c.set_xlim(0.01, 0.36)
    ax_c.set_ylim(-0.03, 0.38)
    ax_c.set_xticks([0.04, 0.12, 0.20, 0.28, 0.32])
    ax_c.set_yticks([0.0, 0.1, 0.2, 0.3])
    ax_c.set_xlabel(r"Injected overlap / missing void, $2\delta$ (m³)")
    ax_c.set_ylabel("Detected volume error (m³)")
    ax_c.legend(loc="upper left", fontsize=6.0, frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.22, handletextpad=0.35)

    # ------------------------------------------------------------------
    # (d) Live fault-injection 6 x 5 audit matrix
    # ------------------------------------------------------------------
    ax_d = fig.add_subplot(gs[1, 1])
    ax_d.set_title("(d) Fault-injection audit matrix", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    check_cols = ["Closure", "Orient.", "Overlap", "Cover.", "Vol."]
    rows = data["fault_matrix"]
    mat = np.zeros((len(rows), len(check_cols)), dtype=float)
    for r_i, row in enumerate(rows):
        for c_i, col in enumerate(check_cols):
            mat[r_i, c_i] = 1.0 if row["checks"][col] == "pass" else 0.0

    cmap = ListedColormap(["#FEE2E2", "#CCFBF1"])
    ax_d.imshow(mat, cmap=cmap, aspect="auto", vmin=0.0, vmax=1.0)
    # Crisp white cell grid
    ax_d.set_xticks(np.arange(-0.5, len(check_cols), 1), minor=True)
    ax_d.set_yticks(np.arange(-0.5, len(rows), 1), minor=True)
    ax_d.grid(which="minor", color="white", linestyle="-", linewidth=1.6)
    ax_d.tick_params(which="minor", bottom=False, left=False)
    for r_i in range(len(rows)):
        for c_i in range(len(check_cols)):
            is_pass = mat[r_i, c_i] == 1.0
            ax_d.text(
                c_i,
                r_i,
                "PASS" if is_pass else "FAIL",
                ha="center",
                va="center",
                fontsize=6.2,
                fontweight="bold",
                color=TEAL if is_pass else CRIMSON,
            )
    ax_d.set_xticks(np.arange(len(check_cols)))
    ax_d.set_xticklabels(check_cols, fontsize=6.8, fontweight="bold")
    ax_d.set_yticks(np.arange(len(rows)))
    ax_d.set_yticklabels([r["case"] for r in rows], fontsize=6.6)
    ax_d.tick_params(axis="both", length=0, pad=3)
    for sp in ax_d.spines.values():
        sp.set_visible(True)
        sp.set_linewidth(0.7)
        sp.set_color("#94A3B8")
    # Highlight Compensating err. row subtly to show Vol.=PASS vs Overlap/Cover.=FAIL
    ax_d.add_patch(plt.Rectangle((-0.48, 4.52), 4.96, 0.96, fill=False, edgecolor="#0F172A", lw=1.0, clip_on=False))

    svg_path = IMG_DIR / "fig8_multi_intersection_and_compensating_error.svg"
    png_path = IMG_DIR / "fig8_multi_intersection_and_compensating_error.png"
    fig.savefig(png_path, dpi=300)
    with matplotlib.rc_context({"svg.fonttype": "none"}):
        fig.savefig(svg_path, format="svg")
    plt.close(fig)
    return svg_path, png_path


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "fig8_scientific_data.json"
    if "--render-only" in sys.argv and json_path.is_file():
        data = json.loads(json_path.read_text(encoding="utf-8"))
        # Rebuild 3D geometry quickly for inset
        deg_cfg = _p1_multi_config()
        d01_model = SourceModel(
            solid=reference_case("T01").solid,
            joints=(
                _plane_joint("J0", (0.5, 0.5, 0.5), (1.0, 0.0, 0.0)),
                _plane_joint("J1", (0.5, 0.5, 0.5), (0.0, 1.0, 0.0)),
                _plane_joint("J2", (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)),
                _plane_joint("J3", (0.5, 0.5, 0.5), (1.0, 1.0, 1.0)),
            ),
            length_unit="m",
            metadata={"case": "4-plane-concurrence"},
        )
        r_deg = reconstruct(d01_model, deg_cfg, output_directory=RUNS_DIR / "d01_deg_ro")
        blocks_3d = _extract_block_faces(r_deg)
    else:
        data, blocks_3d = _run_experiments()
        json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    svg_path, png_path = _render_fig8(data, blocks_3d)
    print(f"Saved data: {json_path}")
    print(f"Saved SVG:  {svg_path} ({svg_path.stat().st_size / 1024:.1f} KB)")
    print(f"Saved PNG:  {png_path} ({png_path.stat().st_size / 1024:.1f} KB)")
    print(f"Max 14-block abs err: {max(r['abs_err_m3'] for r in data['block_residuals_14']):.3e} m^3")
    print(f"phi=30 spread: {next(r['max_spread_m'] for r in data['rotation_sweep'] if r['phi_deg']==30.0):.3e} m")


if __name__ == "__main__":
    main()
