"""Generate pure scientific journal-style Fig. 9 from live multi-decade rockblocks sweeps.

Four physical/numerical resolution experiments (zero PPT cards, zero pill badges,
zero undefined internal codes, zero SVG <pattern> tags):
  (a) Thin-slab volume fidelity (log-log, t = 1e-1 .. 1e-9 m)
  (b) Thin-slab relative volume error scaling (O(eps_mach / t))
  (c) Rock-bridge gap sensitivity (g = 1e-1 .. 1e-9 m + exact contact g = 0)
  (d) Acute-wedge dihedral angle error scaling (theta = 30 deg .. 1e-5 deg)

Width = 6.47 in (164.4 mm = elsearticle 3p A4 text width, 1:1 printed scale in Typst).

Outputs:
- out/paper_verification/fig9_sweep_data.json
- 05. FinJointDFN/typst/images/fig9_micro_resolution_contrast.svg (Arial, editable text)
- 05. FinJointDFN/typst/images/fig9_micro_resolution_contrast.png (300 DPI preview)
"""

from __future__ import annotations

import json
import math
from pathlib import Path
import shutil
import sys

import matplotlib

matplotlib.use("Agg")
from matplotlib.gridspec import GridSpec
from matplotlib.patches import Arc, Rectangle
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from rockblocks.api.public import reconstruct
from rockblocks.domain.source import SourceModel
from tests.fixtures.assertions import block_volumes
from tests.fixtures.builders import reference_case, reference_model, system_config, x_joint
from tests.system_verification.coplanar.test_p1_coplanar_cases import (
    _p1_coplanar_config,
    _z_joint,
)
from tests.system_verification.multi_surface.test_p1_multi_surface_cases import (
    _plane_joint,
)

OUT_DIR = REPO_ROOT / "out" / "paper_verification"
RUNS_DIR = OUT_DIR / "fig9_sweep_runs"
IMG_DIR = REPO_ROOT / "05. FinJointDFN" / "typst" / "images"

# Classic Elsevier scientific palette (high-contrast, colorblind-friendly)
NAVY = "#1B4965"
TEAL = "#0F766E"
CRIMSON = "#B91C1C"
SLATE = "#475569"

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
        "legend.fontsize": 6.7,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def _clean_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(True, which="major", linestyle=":", linewidth=0.5, color="#CBD5E1", zorder=0)


def _run_sweeps() -> dict:
    if RUNS_DIR.exists():
        shutil.rmtree(RUNS_DIR)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    core_cfg = system_config()
    cop_cfg = _p1_coplanar_config()
    solid = reference_case("T01").solid

    half_decades = [
        1.0e-1, 3.0e-2, 1.0e-2, 3.0e-3, 1.0e-3, 3.0e-4, 1.0e-4,
        3.0e-5, 1.0e-5, 3.0e-6, 1.0e-6, 3.0e-7, 1.0e-7, 3.0e-8,
        1.0e-8, 3.0e-9, 1.0e-9,
    ]

    # Sweep 1: Thin-slab thickness sweep
    slab_rows = []
    for i, t in enumerate(half_decades):
        model = reference_model((x_joint("ja", 0.5), x_joint("jb", 0.5 + t)))
        res = reconstruct(model, core_cfg, output_directory=RUNS_DIR / f"t_{i:02d}")
        vols = list(block_volumes(res, core_cfg)) if res.validated_system is not None else []
        v_min = float(min(vols)) if vols else None
        rel_err = float(abs(v_min - t) / t) if v_min is not None else None
        slab_rows.append(
            {
                "t_m": float(t),
                "status": res.status.value,
                "block_count": len(vols),
                "v_min_m3": v_min,
                "rel_err": rel_err,
                "total_volume_m3": float(sum(vols)) if vols else None,
                "codes": [d.code for d in res.diagnostics],
            }
        )

    # Sweep 2: Rock-bridge gap sweep (plus exact contact g = 0.0)
    bridge_rows = []
    for i, g in enumerate([*half_decades, 0.0]):
        h = 0.5 * g
        model = SourceModel(
            solid=solid,
            joints=(
                _z_joint("J0", [(0.0, 0.0), (0.5 - h, 0.0), (0.5 - h, 1.0), (0.0, 1.0)], z=0.5),
                _z_joint("J1", [(0.5 + h, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5 + h, 1.0)], z=0.5),
            ),
            length_unit="m",
            metadata={"gap_m": float(g)},
        )
        res = reconstruct(model, cop_cfg, output_directory=RUNS_DIR / f"g_{i:02d}")
        vols = list(block_volumes(res, cop_cfg)) if res.validated_system is not None else []
        bridge_rows.append(
            {
                "g_m": float(g),
                "status": res.status.value,
                "block_count": len(vols),
                "total_volume_m3": float(sum(vols)) if vols else None,
                "codes": [d.code for d in res.diagnostics],
            }
        )

    # Sweep 3: Acute-wedge dihedral angle sweep (avoid 45 deg exact cube corner)
    angles_deg = [
        30.0, 10.0, 3.0, 1.0, 0.3, 0.1, 0.03, 0.01, 0.003,
        1.0e-3, 3.0e-4, 1.0e-4, 3.0e-5, 1.0e-5,
    ]
    angle_rows = []
    for i, deg in enumerate(angles_deg):
        rad = math.radians(deg)
        j1 = x_joint("j1", 0.5)
        j2 = _plane_joint(
            "j2",
            (0.5, 0.5, 0.5),
            (math.cos(rad), math.sin(rad), 0.0),
            half_extent=2.0,
        )
        model = reference_model((j1, j2))
        res = reconstruct(model, core_cfg, output_directory=RUNS_DIR / f"ang_{i:02d}")
        vols = list(block_volumes(res, core_cfg)) if res.validated_system is not None else []
        v_exact = 0.125 * math.tan(rad)
        v_min = float(min(vols)) if vols else None
        rel_err = float(abs(v_min - v_exact) / v_exact) if v_min is not None else None
        angle_rows.append(
            {
                "theta_deg": float(deg),
                "theta_rad": float(rad),
                "v_exact_m3": float(v_exact),
                "status": res.status.value,
                "block_count": len(vols),
                "v_min_m3": v_min,
                "rel_err": rel_err,
                "total_volume_m3": float(sum(vols)) if vols else None,
                "codes": [d.code for d in res.diagnostics],
            }
        )

    return {
        "thin_slab_sweep": slab_rows,
        "rock_bridge_sweep": bridge_rows,
        "acute_wedge_sweep": angle_rows,
    }


def _render_fig9(data: dict) -> tuple[Path, Path]:
    fig = plt.figure(figsize=(6.47, 5.25), dpi=300)
    gs = GridSpec(2, 2, figure=fig, left=0.108, right=0.972, top=0.930, bottom=0.102, wspace=0.34, hspace=0.42)

    slab = data["thin_slab_sweep"]
    slab_ok = [r for r in slab if r["status"] == "success"]
    slab_unc = [r for r in slab if r["status"] == "uncertain"]
    t_ok = np.array([r["t_m"] for r in slab_ok], dtype=float)
    v_ok = np.array([r["v_min_m3"] for r in slab_ok], dtype=float)
    e_ok = np.array([r["rel_err"] for r in slab_ok], dtype=float)
    t_unc = np.array([r["t_m"] for r in slab_unc], dtype=float)
    unc_bound = float(np.sqrt(max(t_unc) * min(t_ok))) if len(t_unc) else 5e-9

    # ------------------------------------------------------------------
    # (a) Thin-slab volume fidelity (log-log)
    # ------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    _clean_axes(ax_a)
    ax_a.set_title("(a) Thin-slab volume fidelity", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    ax_a.set_xscale("log")
    ax_a.set_yscale("log")
    ax_a.axvspan(4e-10, unc_bound, color="#FEE2E2", alpha=0.80, zorder=1)
    ax_a.axvline(unc_bound, color=CRIMSON, lw=0.9, ls="--", zorder=2)
    ax_a.axvline(5e-6, color=SLATE, lw=0.8, ls=":", zorder=2)
    t_line = np.logspace(-9.2, -0.8, 100)
    ax_a.plot(t_line, t_line, color="#0F172A", lw=0.9, ls="--", zorder=3, label="Analytical ($V = t$)")
    ax_a.scatter(t_ok, v_ok, s=22, color=NAVY, edgecolor="white", linewidth=0.35, zorder=5, label="Proposed (3 blocks)")
    if len(t_unc):
        ax_a.scatter(t_unc, t_unc, marker="x", s=34, color=CRIMSON, linewidth=1.3, zorder=6, label="Uncertain guard")
    ax_a.text(5e-6 * 1.45, 2.5e-3, "Uniform\nsnap (5 μm)", fontsize=6.0, color=SLATE, va="top", ha="left")
    ax_a.text(1.5e-9, 1.2e-5, "Uncertain\nguard", fontsize=6.0, color=CRIMSON, va="center", ha="center", fontweight="bold", rotation=90)
    ax_a.set_xlim(4e-10, 3e-1)
    ax_a.set_ylim(4e-10, 3e-1)
    ax_a.set_xticks([1e-9, 1e-7, 1e-5, 1e-3, 1e-1])
    ax_a.set_yticks([1e-9, 1e-7, 1e-5, 1e-3, 1e-1])
    ax_a.set_xlabel("Slab thickness, $t$ (m)")
    ax_a.set_ylabel("Extracted min. volume, $V_{min}$ (m³)")
    ax_a.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.28, handletextpad=0.4)

    # Monochrome geometry inset defining t
    ins_a = ax_a.inset_axes([0.67, 0.08, 0.30, 0.31])
    ins_a.set_xlim(-0.08, 1.08)
    ins_a.set_ylim(-0.30, 1.12)
    ins_a.set_xticks([])
    ins_a.set_yticks([])
    for sp in ins_a.spines.values():
        sp.set_visible(False)
    ins_a.set_facecolor("white")
    ins_a.add_patch(Rectangle((0, 0), 1, 1, facecolor="#F8FAFC", edgecolor="#0F172A", lw=0.8))
    ins_a.add_patch(Rectangle((0.44, 0), 0.14, 1, facecolor="#94A3B8", edgecolor="#0F172A", lw=0.6))
    ins_a.annotate("", xy=(0.44, 0.52), xytext=(0.14, 0.52), arrowprops=dict(arrowstyle="->", color="#0F172A", lw=0.65))
    ins_a.annotate("", xy=(0.58, 0.52), xytext=(0.88, 0.52), arrowprops=dict(arrowstyle="->", color="#0F172A", lw=0.65))
    ins_a.text(0.51, -0.17, "$t$", ha="center", va="center", fontsize=6.6, color="#0F172A")

    # ------------------------------------------------------------------
    # (b) Thin-slab relative volume error scaling (log-log)
    # ------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    _clean_axes(ax_b)
    ax_b.set_title("(b) Thin-slab relative volume error", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    ax_b.set_xscale("log")
    ax_b.set_yscale("log")
    ax_b.axvspan(4e-10, unc_bound, color="#FEE2E2", alpha=0.80, zorder=1)
    ax_b.axvline(unc_bound, color=CRIMSON, lw=0.9, ls="--", zorder=2)
    t_ref = np.logspace(-8.2, -1.2, 50)
    e_ref = 2.22e-16 / t_ref
    ax_b.plot(t_ref, e_ref, color="#64748B", lw=0.9, ls="--", zorder=3, label=r"$O(\varepsilon_{mach}/t)$ slope $-1$")
    e_plot = np.maximum(e_ok, 1e-16)
    ax_b.plot(t_ok, e_plot, color=NAVY, lw=1.1, zorder=4)
    ax_b.scatter(t_ok, e_plot, s=22, color=NAVY, edgecolor="white", linewidth=0.35, zorder=5, label="Measured $|V_{min}-t|/t$")
    ax_b.text(1.5e-9, 2e-12, "Uncertain guard", fontsize=6.0, color=CRIMSON, va="center", ha="center", fontweight="bold", rotation=90)
    ax_b.set_xlim(4e-10, 3e-1)
    ax_b.set_ylim(5e-17, 1e-7)
    ax_b.set_xticks([1e-9, 1e-7, 1e-5, 1e-3, 1e-1])
    ax_b.set_yticks([1e-16, 1e-14, 1e-12, 1e-10, 1e-8])
    ax_b.set_xlabel("Slab thickness, $t$ (m)")
    ax_b.set_ylabel("Relative error, $|V_{min} - t| / t$")
    ax_b.legend(loc="upper right", frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.28, handletextpad=0.4)

    # ------------------------------------------------------------------
    # (c) Rock-bridge gap sensitivity (descending log g + broken axis to 0)
    # ------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[1, 0])
    _clean_axes(ax_c)
    ax_c.set_title("(c) Rock-bridge gap sensitivity", loc="left", fontsize=8.8, fontweight="bold", pad=6)

    bridge = data["rock_bridge_sweep"]
    b_pos = [r for r in bridge if r["g_m"] > 0.0]
    b_zero = next(r for r in bridge if r["g_m"] == 0.0)

    def _gx(g: float) -> float:
        return 9.6 if g == 0.0 else (-np.log10(g) - 1.0)

    xs_b = np.array([_gx(r["g_m"]) for r in b_pos], dtype=float)
    ns_b = np.array([r["block_count"] for r in b_pos], dtype=float)

    x_snap = -np.log10(5e-6) - 1.0
    ax_c.plot([0.0, x_snap, x_snap, 8.0], [1.0, 1.0, 2.0, 2.0], color=CRIMSON, lw=1.1, ls="--", zorder=2, label="Uniform snap (5 μm)")
    ax_c.plot([8.7, 9.6], [2.0, 2.0], color=CRIMSON, lw=1.1, ls="--", zorder=2)

    ax_c.plot(xs_b, ns_b, color=TEAL, lw=1.25, zorder=4)
    ax_c.scatter(xs_b, ns_b, s=22, color=TEAL, edgecolor="white", linewidth=0.35, zorder=5, label="Proposed framework")
    ax_c.plot([8.0, 8.35], [1.0, 1.0], color=TEAL, lw=0.9, ls=":", zorder=3)
    ax_c.plot([8.75, 9.6, 9.6], [1.0, 1.0, b_zero["block_count"]], color=TEAL, lw=1.1, ls="-", zorder=4)
    ax_c.scatter([9.6], [b_zero["block_count"]], s=28, color=TEAL, edgecolor="#0F172A", linewidth=0.5, zorder=6)

    ax_c.plot([8.52, 8.64], [0.58, 0.66], color="#0F172A", lw=0.9, clip_on=False)
    ax_c.plot([8.68, 8.80], [0.58, 0.66], color="#0F172A", lw=0.9, clip_on=False)

    ax_c.set_xlim(-0.35, 10.2)
    ax_c.set_ylim(0.62, 2.48)
    ax_c.set_xticks([0, 2, 4, 6, 8, 9.6])
    ax_c.set_xticklabels(["$10^{-1}$", "$10^{-3}$", "$10^{-5}$", "$10^{-7}$", "$10^{-9}$", "0"])
    ax_c.tick_params(axis="x", pad=3.5)
    ax_c.set_yticks([1, 2])
    ax_c.set_yticklabels(["1\n(intact)", "2\n(split)"])
    ax_c.set_xlabel("Coplanar gap width, $g$ (m)")
    ax_c.set_ylabel("Extracted block count")
    ax_c.legend(loc="upper left", frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.28, handletextpad=0.4)

    ins_c = ax_c.inset_axes([0.50, 0.34, 0.34, 0.28])
    ins_c.set_xlim(-0.08, 1.08)
    ins_c.set_ylim(-0.08, 1.08)
    ins_c.set_xticks([])
    ins_c.set_yticks([])
    for sp in ins_c.spines.values():
        sp.set_visible(False)
    ins_c.set_facecolor("white")
    ins_c.add_patch(Rectangle((0, 0), 1, 1, facecolor="#F8FAFC", edgecolor="#0F172A", lw=0.75))
    ins_c.plot([0.0, 0.37], [0.5, 0.5], color="#0F172A", lw=1.8)
    ins_c.plot([0.63, 1.0], [0.5, 0.5], color="#0F172A", lw=1.8)
    ins_c.annotate("", xy=(0.37, 0.66), xytext=(0.63, 0.66), arrowprops=dict(arrowstyle="<->", color="#0F172A", lw=0.65))
    ins_c.text(0.50, 0.85, "$g$", ha="center", va="center", fontsize=6.6, color="#0F172A")

    # ------------------------------------------------------------------
    # (d) Acute-wedge dihedral angle error scaling (log-log)
    # ------------------------------------------------------------------
    ax_d = fig.add_subplot(gs[1, 1])
    _clean_axes(ax_d)
    ax_d.set_title("(d) Acute-wedge dihedral angle error", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    ax_d.set_xscale("log")
    ax_d.set_yscale("log")

    ang = data["acute_wedge_sweep"]
    ang_ok = [r for r in ang if r["status"] == "success"]
    ang_unc = [r for r in ang if r["status"] == "uncertain"]
    th_ok = np.array([r["theta_deg"] for r in ang_ok], dtype=float)
    ea_ok = np.array([r["rel_err"] for r in ang_ok], dtype=float)
    th_unc = np.array([r["theta_deg"] for r in ang_unc], dtype=float)
    unc_ang_bound = float(np.sqrt(max(th_unc) * min(th_ok))) if len(th_unc) else 1.7e-5

    ax_d.axvspan(4e-6, unc_ang_bound, color="#FEE2E2", alpha=0.80, zorder=1)
    ax_d.axvline(unc_ang_bound, color=CRIMSON, lw=0.9, ls="--", zorder=2)

    th_ref = np.logspace(-4.6, 1.4, 60)
    th_ref_rad = np.deg2rad(th_ref)
    # Slope -1 reference guide proportional to eps_mach / theta_rad
    e_ang_ref = 2.22e-16 / th_ref_rad
    ax_d.plot(th_ref, e_ang_ref, color="#64748B", lw=0.9, ls="--", zorder=3, label=r"$O(\varepsilon_{mach}/\theta)$ slope $-1$")

    nonzero_mask = ea_ok > 0.0
    ea_plot = np.where(nonzero_mask, ea_ok, 1.0e-16)
    ax_d.plot(th_ok, ea_plot, color=NAVY, lw=1.1, zorder=4)
    ax_d.scatter(th_ok[nonzero_mask], ea_plot[nonzero_mask], s=22, color=NAVY, edgecolor="white", linewidth=0.35, zorder=5, label="Measured (4 blocks)")
    if np.any(~nonzero_mask):
        ax_d.scatter(th_ok[~nonzero_mask], ea_plot[~nonzero_mask], s=24, facecolors="white", edgecolors=NAVY, linewidth=1.0, zorder=6, label="Exact (err = 0, floored)")
    if len(th_unc):
        ax_d.scatter(th_unc, [1.5e-10] * len(th_unc), marker="x", s=34, color=CRIMSON, linewidth=1.3, zorder=6)
    ax_d.text(8.5e-6, 3e-13, "Uncertain guard", fontsize=6.0, color=CRIMSON, va="center", ha="center", fontweight="bold", rotation=90)

    ax_d.set_xlim(4e-6, 65.0)
    ax_d.set_ylim(5e-17, 1e-7)
    ax_d.set_xticks([1e-5, 1e-3, 1e-1, 1e1])
    ax_d.set_yticks([1e-16, 1e-14, 1e-12, 1e-10, 1e-8])
    ax_d.set_xlabel(r"Dihedral angle, $\theta$ (deg)")
    ax_d.set_ylabel("Relative error, $|V_{w} - V_{exact}| / V_{exact}$")
    ax_d.legend(loc="upper right", fontsize=6.1, frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.25, handletextpad=0.35)

    # Monochrome top-down geometry inset defining acute dihedral angle theta
    ins_d = ax_d.inset_axes([0.64, 0.30, 0.32, 0.30])
    ins_d.set_xlim(-0.08, 1.08)
    ins_d.set_ylim(-0.08, 1.08)
    ins_d.set_xticks([])
    ins_d.set_yticks([])
    for sp in ins_d.spines.values():
        sp.set_visible(False)
    ins_d.set_facecolor("white")
    ins_d.add_patch(Rectangle((0, 0), 1, 1, facecolor="#F8FAFC", edgecolor="#0F172A", lw=0.75))
    ins_d.plot([0.5, 0.5], [0.0, 1.0], color="#0F172A", lw=1.2)
    ang_vis = math.radians(28.0)
    dx_v = 0.5 * math.sin(ang_vis) / math.cos(ang_vis)
    ins_d.plot([0.5 - dx_v, 0.5 + dx_v], [0.0, 1.0], color="#0F172A", lw=1.2)
    ins_d.fill([0.5, 0.5, 0.5 + dx_v], [0.5, 1.0, 1.0], color="#94A3B8", alpha=0.65)
    ins_d.add_patch(Arc((0.5, 0.5), 0.42, 0.42, angle=0, theta1=62, theta2=90, color="#0F172A", lw=0.8))
    ins_d.text(0.57, 0.80, r"$\theta$", ha="center", va="center", fontsize=6.4, color="#0F172A")

    svg_path = IMG_DIR / "fig9_micro_resolution_contrast.svg"
    png_path = IMG_DIR / "fig9_micro_resolution_contrast.png"
    fig.savefig(png_path, dpi=300)
    with matplotlib.rc_context({"svg.fonttype": "none"}):
        fig.savefig(svg_path, format="svg")
    plt.close(fig)
    return svg_path, png_path


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "fig9_sweep_data.json"
    if "--render-only" in sys.argv and json_path.is_file():
        data = json.loads(json_path.read_text(encoding="utf-8"))
    else:
        data = _run_sweeps()
        json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    svg_path, png_path = _render_fig9(data)
    print(f"Saved data: {json_path}")
    print(f"Saved SVG:  {svg_path} ({svg_path.stat().st_size / 1024:.1f} KB)")
    print(f"Saved PNG:  {png_path} ({png_path.stat().st_size / 1024:.1f} KB)")
    print("Acute-wedge summary:")
    for r in data["acute_wedge_sweep"]:
        print(f"  theta={r['theta_deg']:8g} deg: {r['status']:10s} n={r['block_count']} rel_err={r['rel_err']}")


if __name__ == "__main__":
    main()
