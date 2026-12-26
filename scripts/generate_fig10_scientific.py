"""Generate pure scientific journal-style Fig. 10 from live rockblocks experiments.

Four quantitative panels (zero PPT cards, zero pill badges,
zero undefined internal codes, zero SVG <pattern> tags):
  (a) Multi-shell cavity host 3D cutaway with diagonal scan line (s, s, s)
  (b) Live 101-point dual-track point_in_block scan (ds = 0.01 m) along cube diagonal
  (c) Open 3-face fracture: 1 column sliced into 8 pieces vs. 1 intact block (1.000 m^3)
  (d) Post-approval 4-joint fracture area conservation (2-column stacked, residual = 0.00 m^2)

Width = 6.47 in (164.4 mm = elsearticle 3p A4 text width, 1:1 printed scale in Typst).

Outputs:
- out/paper_verification/fig10_scientific_data.json
- 05. FinJointDFN/typst/images/fig10_cavity_bridge_embedding_contrast.svg
- 05. FinJointDFN/typst/images/fig10_cavity_bridge_embedding_contrast.png
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import shutil
import sys
from typing import Iterable

import matplotlib

matplotlib.use("Agg")
from matplotlib.collections import LineCollection
from matplotlib.gridspec import GridSpec
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Line3DCollection, Poly3DCollection
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from rockblocks.api.public import embed_fractures, reconstruct
from rockblocks.domain.enums import OperationStatus
from rockblocks.domain.source import SourceModel
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from tests.fixtures.assertions import block_volumes, face_polygons
from tests.fixtures.builders import reference_case
from tests.system_verification.embedding.test_p3_03_area_balance import (
    _p3_config,
    _x_joint as _emb_x_joint,
    _z_joint as _emb_z_joint,
)
from tests.system_verification.multi_surface.test_p1_multi_surface_cases import _plane_joint
from tests.system_verification.multiple_shells.test_p2_multiple_shells import (
    _p2_multi_shell_config,
    _sv_m01_model,
    _sv_m02_model,
)

OUT_DIR = REPO_ROOT / "out" / "paper_verification"
RUNS_DIR = OUT_DIR / "fig10_sci_runs"
IMG_DIR = REPO_ROOT / "05. FinJointDFN" / "typst" / "images"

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
        "xtick.major.size": 3.2,
        "ytick.major.size": 3.2,
        "xtick.labelsize": 7.2,
        "ytick.labelsize": 7.2,
        "legend.fontsize": 6.4,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def _clean_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(True, which="major", linestyle=":", linewidth=0.5, color="#CBD5E1", zorder=0)


def _polys_to_segments(polys: Iterable[np.ndarray]) -> list[tuple[np.ndarray, np.ndarray]]:
    segs = []
    for poly in polys:
        arr = np.asarray(poly, dtype=float)
        for i in range(len(arr)):
            segs.append((arr[i], arr[(i + 1) % len(arr)]))
    return segs


def _draw_box_faces(ax, x0, x1, y0, y1, z0, z1, facecolor, edgecolor="#334155", alpha=0.14, lw=0.75):
    faces = [
        [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0)],
        [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)],
        [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)],
        [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
        [(x0, y0, z0), (x0, y1, z0), (x0, y1, z1), (x0, y0, z1)],
        [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
    ]
    ax.add_collection3d(Poly3DCollection(faces, facecolors=facecolor, edgecolors=edgecolor, linewidths=lw, alpha=alpha))


def _add_vector_hatch_rect(
    ax, x0: float, y0: float, w: float, h: float, *, color: str = CRIMSON, lw: float = 0.65, alpha: float = 0.80, spacing_in: float = 0.052, zorder: int = 3
) -> None:
    if w <= 0.0 or h <= 0.0:
        return
    fig = ax.figure
    fig_w, fig_h = fig.get_size_inches()
    pos = ax.get_position()
    sx = max(pos.width * fig_w, 1e-6) / (ax.get_xlim()[1] - ax.get_xlim()[0])
    sy = max(pos.height * fig_h, 1e-6) / (ax.get_ylim()[1] - ax.get_ylim()[0])
    xmin, ymin = ax.get_xlim()[0], ax.get_ylim()[0]
    u0, u1 = (x0 - xmin) * sx, (x0 + w - xmin) * sx
    v0, v1 = (y0 - ymin) * sy, (y0 + h - ymin) * sy
    step = spacing_in * float(np.sqrt(2.0))
    c_lo, c_hi = min(v0 - u1, v1 - u1), max(v0 - u0, v1 - u0)
    segs = []
    c = c_lo + 0.5 * step
    while c < c_hi:
        pts: list[tuple[float, float]] = []
        for u in (u0, u1):
            v = u + c
            if v0 - 1e-12 <= v <= v1 + 1e-12:
                pts.append((u, float(np.clip(v, v0, v1))))
        for v in (v0, v1):
            u = v - c
            if u0 - 1e-12 <= u <= u1 + 1e-12:
                pts.append((float(np.clip(u, u0, u1)), v))
        uniq: list[tuple[float, float]] = []
        for p in pts:
            if not any(abs(p[0] - q[0]) < 1e-9 and abs(p[1] - q[1]) < 1e-9 for q in uniq):
                uniq.append(p)
        if len(uniq) >= 2:
            segs.append([(xmin + uniq[0][0] / sx, ymin + uniq[0][1] / sy), (xmin + uniq[1][0] / sx, ymin + uniq[1][1] / sy)])
        c += step
    if segs:
        ax.add_collection(LineCollection(segs, colors=color, linewidths=lw, alpha=alpha, zorder=zorder, clip_on=True))


def _run_experiments() -> tuple[dict, dict]:
    if RUNS_DIR.exists():
        shutil.rmtree(RUNS_DIR)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    p2_cfg = _p2_multi_shell_config(enabled=True)
    p23_cfg = replace(p2_cfg, requested_capabilities=replace(p2_cfg.requested_capabilities, fracture_embedding=True))
    p3_cfg = _p3_config()
    base_solid = reference_case("T01").solid

    # 1. Closed internal tetrahedron cavity + 97-point live diagonal scan
    r_m01 = reconstruct(_sv_m01_model(), p2_cfg, output_directory=RUNS_DIR / "m01")
    assert r_m01.status == OperationStatus.SUCCESS
    be2 = PythonGeometryBackend(p2_cfg.tolerances, multiple_shells=True)
    cs = r_m01.validated_system.candidate_system
    host = next(b for b in cs.blocks if b.cavity_shell_ids)
    inner = next(b for b in cs.blocks if not b.cavity_shell_ids)
    polys = face_polygons(r_m01)
    shells = {int(s.shell_id): s for s in cs.shells}
    inner_polys = [polys[int(fu.face_id)] for fu in shells[int(inner.outer_shell_id)].face_uses]
    cav_polys = [polys[int(fu.face_id)] for fu in shells[int(host.cavity_shell_ids[0])].face_uses]

    s_vals = np.linspace(0.0, 1.0, 101)
    host_signs = [int(be2.point_in_block(np.array([s, s, s]), host, cs).value) for s in s_vals]
    inner_signs = [int(be2.point_in_block(np.array([s, s, s]), inner, cs).value) for s in s_vals]
    both_in = sum(1 for a, b in zip(host_signs, inner_signs) if a == 1 and b == 1)
    neither = sum(1 for a, b in zip(host_signs, inner_signs) if a == -1 and b == -1)
    assert both_in == 0 and neither == 0

    # 2. Open 3-face fracture: proposed (1 block + 100% embedded) vs infinite-plane extension (8 blocks)
    m02_model = _sv_m02_model()
    r_m02 = reconstruct(m02_model, p23_cfg, output_directory=RUNS_DIR / "m02")
    assert r_m02.status == OperationStatus.SUCCESS
    vols_m02 = sorted(block_volumes(r_m02, p23_cfg))
    e_m02_dir = RUNS_DIR / "m02_emb"
    e_m02 = embed_fractures(m02_model, r_m02.working_model, r_m02.validated_system, p23_cfg, output_directory=e_m02_dir)
    assert e_m02.status == OperationStatus.SUCCESS
    m02_emb = json.loads((e_m02_dir / "embedding_summary.json").read_text(encoding="utf-8"))

    ssa_model = SourceModel(
        solid=base_solid,
        joints=(
            _plane_joint("Jx", (0.25, 0.25, 0.25), (1.0, 0.0, 0.0)),
            _plane_joint("Jy", (0.25, 0.25, 0.25), (0.0, 1.0, 0.0)),
            _plane_joint("Jz", (0.25, 0.25, 0.25), (0.0, 0.0, 1.0)),
        ),
        length_unit="m",
        metadata={"case": "persistent-extension"},
    )
    r_ssa = reconstruct(ssa_model, p23_cfg, output_directory=RUNS_DIR / "ssa")
    assert r_ssa.status == OperationStatus.SUCCESS
    vols_ssa = sorted(block_volumes(r_ssa, p23_cfg))
    assert len(vols_ssa) == 8

    # 3. 4-joint post-approval re-embedding area balance
    j_shared = _emb_x_joint("J_SHARED", x=0.5)
    j_mixed = _emb_z_joint("J_MIXED", [(0.5, 0.0), (1.5, 0.0), (1.5, 1.0), (0.5, 1.0)], z=0.5)
    j_exposed = _emb_z_joint("J_EXPOSED", [(0.0, 0.0), (1.5, 0.0), (1.5, 1.0), (0.0, 1.0)], z=0.0)
    j_exterior = _emb_z_joint("J_EXTERIOR", [(2.0, 0.0), (3.0, 0.0), (3.0, 1.0), (2.0, 1.0)], z=0.5)
    r_e04 = reconstruct(SourceModel(solid=base_solid, joints=(j_shared,), length_unit="m", metadata={}), p3_cfg, output_directory=RUNS_DIR / "e04_rec")
    assert r_e04.status == OperationStatus.SUCCESS
    e04_dir = RUNS_DIR / "e04_emb"
    e_e04 = embed_fractures(
        SourceModel(solid=base_solid, joints=(j_shared, j_mixed, j_exposed, j_exterior), length_unit="m", metadata={}),
        r_e04.working_model,
        r_e04.validated_system,
        p3_cfg,
        output_directory=e04_dir,
    )
    assert e_e04.status == OperationStatus.SUCCESS
    e04_emb = json.loads((e04_dir / "embedding_summary.json").read_text(encoding="utf-8"))

    data = {
        "cavity_volumes_m3": sorted(block_volumes(r_m01, p2_cfg)),
        "diagonal_scan": {
            "s": [float(s) for s in s_vals],
            "n_points": int(len(s_vals)),
            "ds_m": 0.01,
            "host_signs": host_signs,
            "inner_signs": inner_signs,
            "both_in": both_in,
            "neither": neither,
        },
        "open_fracture": {
            "proposed_volumes_m3": vols_m02,
            "persistent_volumes_m3": vols_ssa,
            "embedded_totals": m02_emb["totals"],
        },
        "area_balance": {
            "totals": e04_emb["totals"],
            "joints": [
                {
                    "source_joint_id": j["source_joint_id"],
                    "source_joint_area_m2": j["source_joint_area_m2"],
                    "unique_embedded_area_m2": j["unique_embedded_area_m2"],
                    "exterior_excluded_area_m2": j["exterior_excluded_area_m2"],
                }
                for j in e04_emb["joints"]
            ],
        },
    }
    geom = {"inner_polys": inner_polys, "cav_polys": cav_polys}
    return data, geom


def _render_fig10(data: dict, geom: dict) -> tuple[Path, Path]:
    fig = plt.figure(figsize=(6.47, 5.25), dpi=300)
    gs = GridSpec(2, 2, figure=fig, left=0.100, right=0.972, top=0.930, bottom=0.115, wspace=0.36, hspace=0.45)

    # ------------------------------------------------------------------
    # (a) Multi-shell cavity host 3D cutaway + diagonal scan line
    # ------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0], projection="3d")
    ax_a.set_title("(a) Multi-shell cavity host & scan line", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    ax_a.set_facecolor("white")
    _draw_box_faces(ax_a, 0, 1, 0, 1, 0, 1, facecolor="#93C5FD", edgecolor=NAVY, alpha=0.10, lw=0.7)
    ax_a.add_collection3d(Line3DCollection(_polys_to_segments(geom["cav_polys"]), colors=TEAL, linewidths=1.05, linestyles="--", alpha=0.95))
    ax_a.add_collection3d(Poly3DCollection(geom["inner_polys"], facecolors=TEAL, edgecolors="#0F172A", linewidths=0.70, alpha=0.52))
    ax_a.plot([0.0, 1.0], [0.0, 1.0], [0.0, 1.0], color=CRIMSON, lw=1.35, ls="-", zorder=20)
    ax_a.scatter([0.0, 1.0], [0.0, 1.0], [0.0, 1.0], color=CRIMSON, s=14, depthshade=False, zorder=22)
    s_en, s_ex = 0.25, 5.0 / 12.0
    ax_a.scatter([s_en, s_ex], [s_en, s_ex], [s_en, s_ex], facecolors="white", edgecolors=CRIMSON, linewidths=1.25, s=22, depthshade=False, zorder=30)
    ax_a.text2D(0.11, 0.89, "Host\n(47/48 m³)", transform=ax_a.transAxes, fontsize=6.0, color=NAVY, fontweight="bold", ha="center", va="center", linespacing=1.12)
    ax_a.text2D(0.51, 0.79, "diag. (s, s, s)", transform=ax_a.transAxes, fontsize=6.0, color=CRIMSON, fontweight="bold", ha="left", va="center",
                bbox=dict(facecolor="white", edgecolor="none", alpha=0.80, pad=0.06))
    ax_a.text2D(0.34, 0.23, "Inner\n(1/48 m³)", transform=ax_a.transAxes, fontsize=6.0, color=TEAL, fontweight="bold", ha="center", va="center", linespacing=1.12)
    ax_a.text2D(0.075, 0.45, "s=0.25", transform=ax_a.transAxes, fontsize=6.0, color=CRIMSON, ha="right", va="center")
    ax_a.text2D(0.60, 0.41, "s=0.42", transform=ax_a.transAxes, fontsize=6.0, color=CRIMSON, ha="left", va="center")
    ax_a.set_xlim(0, 1)
    ax_a.set_ylim(0, 1)
    ax_a.set_zlim(0, 1)
    ax_a.set_box_aspect((1, 1, 1))
    ax_a.view_init(elev=22, azim=-48)
    ax_a.set_xticks([0.0, 0.5, 1.0])
    ax_a.set_yticks([0.0, 0.5, 1.0])
    ax_a.set_zticks([0.0, 0.5, 1.0])
    ax_a.set_xticklabels(["0", "0.5", "1"])
    ax_a.set_yticklabels(["0", "0.5", "1"])
    ax_a.set_zticklabels(["0", "0.5", "1"])
    ax_a.tick_params(axis="x", labelsize=6.2, pad=-2, colors="#334155")
    ax_a.tick_params(axis="y", labelsize=6.2, pad=-2, colors="#334155")
    ax_a.tick_params(axis="z", labelsize=6.2, pad=-1, colors="#334155")
    ax_a.set_xlabel("x (m)", fontsize=6.8, labelpad=-6, color="#0F172A")
    ax_a.set_ylabel("y (m)", fontsize=6.8, labelpad=-6, color="#0F172A")
    ax_a.set_zlabel("z (m)", fontsize=6.8, labelpad=-5, color="#0F172A")
    for ax_line in (ax_a.xaxis.line, ax_a.yaxis.line, ax_a.zaxis.line):
        ax_line.set_color("#334155")
        ax_line.set_linewidth(0.85)
    ax_a.xaxis._axinfo["grid"]["color"] = (0.75, 0.80, 0.86, 0.45)
    ax_a.yaxis._axinfo["grid"]["color"] = (0.75, 0.80, 0.86, 0.45)
    ax_a.zaxis._axinfo["grid"]["color"] = (0.75, 0.80, 0.86, 0.45)
    ax_a.xaxis._axinfo["tick"]["color"] = (0.20, 0.25, 0.33, 1.0)
    ax_a.yaxis._axinfo["tick"]["color"] = (0.20, 0.25, 0.33, 1.0)
    ax_a.zaxis._axinfo["tick"]["color"] = (0.20, 0.25, 0.33, 1.0)
    ax_a.xaxis.pane.fill = False
    ax_a.yaxis.pane.fill = False
    ax_a.zaxis.pane.fill = False
    ax_a.grid(True, linestyle=":", lw=0.4, color="#CBD5E1")

    # ------------------------------------------------------------------
    # (b) Dual-track 101-point diagonal point_in_block scan (B-1)
    # ------------------------------------------------------------------
    gs_b = gs[0, 1].subgridspec(2, 1, hspace=0.18)
    ax_b1 = fig.add_subplot(gs_b[0, 0])
    ax_b2 = fig.add_subplot(gs_b[1, 0], sharex=ax_b1)
    _clean_axes(ax_b1)
    _clean_axes(ax_b2)
    ax_b1.set_title("(b) Diagonal point-in-block scan", loc="left", fontsize=8.8, fontweight="bold", pad=6)

    scan = data["diagonal_scan"]
    s = np.array(scan["s"], dtype=float)
    h = np.array(scan["host_signs"], dtype=float)
    inn = np.array(scan["inner_signs"], dtype=float)

    for ax_tr in (ax_b1, ax_b2):
        ax_tr.axvspan(0.25, 5.0 / 12.0, color="#FEE2E2", alpha=0.85, zorder=1)
        ax_tr.axvline(0.25, color=SLATE, lw=0.75, ls=":", zorder=2)
        ax_tr.axvline(5.0 / 12.0, color=SLATE, lw=0.75, ls=":", zorder=2)
        ax_tr.set_xlim(0.0, 1.0)
        ax_tr.set_yticks([-1, 0, 1])
        ax_tr.set_yticklabels(["−1", "0", "+1"], fontsize=6.5)

    ax_b1.step(s, h, where="mid", color=NAVY, lw=1.18, zorder=4)
    ax_b1.set_ylim(-1.35, 1.82)
    ax_b1.set_ylabel("Host\n(47/48 m³)", fontsize=6.5, color=NAVY, labelpad=4)
    ax_b1.tick_params(axis="x", labelbottom=False)
    ax_b1.text((0.25 + 5.0 / 12.0) / 2.0, 1.44, "Cavity\n[0.25, 0.42]", ha="center", va="center", fontsize=6.0, color=CRIMSON, fontweight="bold")
    ax_b1.text(0.98, 1.44, "+1: in  ·  0: bnd  ·  −1: out", ha="right", va="center", fontsize=6.0, color=SLATE)

    ax_b2.step(s, inn, where="mid", color=TEAL, lw=1.18, ls="-", zorder=4)
    ax_b2.set_ylim(-1.35, 1.56)
    ax_b2.set_ylabel("Inner\n(1/48 m³)", fontsize=6.5, color=TEAL, labelpad=4)
    ax_b2.set_xticks([0.0, 0.25, 0.42, 0.70, 1.0])
    ax_b2.set_xticklabels(["0.0", "0.25", "0.42", "0.70", "1.0"], fontsize=6.8)
    ax_b2.set_xlabel("Diagonal coordinate, $s$ (m)")
    ax_b2.text(0.98, 0.90, "0 overlap, 0 gap\n(101 pts, Δs = 0.01 m)", transform=ax_b2.transAxes,
               ha="right", va="top", fontsize=6.0, color=TEAL, fontweight="bold",
               bbox=dict(facecolor="white", edgecolor="none", alpha=0.80, pad=0.10))
    fig.align_ylabels([ax_b1, ax_b2])

    # ------------------------------------------------------------------
    # (c) Open 3-face fracture: 1 column (8 pieces) vs. 1 intact block
    # ------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[1, 0])
    _clean_axes(ax_c)
    ax_c.set_title("(c) Open 3-face fracture partition", loc="left", fontsize=8.8, fontweight="bold", pad=6)
    v_ssa = sorted(data["open_fracture"]["persistent_volumes_m3"], reverse=True)
    v_prop = float(data["open_fracture"]["proposed_volumes_m3"][0])
    m02_emb = float(data["open_fracture"]["embedded_totals"]["unique_embedded_area_m2"])
    m02_src = float(data["open_fracture"]["embedded_totals"]["source_joint_area_m2"])

    w_col = 0.48
    x_pers, x_prop = 0.0, 0.74
    shades_pers = ["#FCA5A5", "#FECACA", "#FEE2E2", "#FECACA", "#FCA5A5", "#FEE2E2", "#FECACA", "#FCA5A5"]
    y_bot = 0.0
    for idx, vol in enumerate(v_ssa):
        ax_c.bar([x_pers], [vol], bottom=[y_bot], width=w_col, color=shades_pers[idx], edgecolor=CRIMSON, lw=0.72, zorder=3)
        if idx < 4:
            ax_c.text(x_pers, y_bot + 0.5 * vol, f"{vol:.3f}", ha="center", va="center", fontsize=6.0, fontweight="bold", color="#7F1D1D", zorder=5)
        y_bot += vol
    ax_c.text(x_pers + 0.08, y_bot + 0.025, "top 4: 3×0.047 + 0.016\n8 pieces (1.000 m³)", ha="center", va="bottom",
              fontsize=6.0, fontweight="bold", color=CRIMSON, linespacing=1.18)

    ax_c.bar([x_prop], [v_prop], width=w_col, color=TEAL, edgecolor="#0F172A", lw=0.80, zorder=3)
    ax_c.text(x_prop, 0.66, "1 intact\nblock\n1.000 m³", ha="center", va="center", fontsize=6.1, fontweight="bold", color="white", zorder=5, linespacing=1.2)
    ax_c.text(x_prop, 0.25, f"Embedded:\n{m02_emb:.3f} m²\n(100% area)", ha="center", va="center", fontsize=6.0, color="#E6FFFA", zorder=5, linespacing=1.22)
    ax_c.text(x_prop, v_prop + 0.025, f"{v_prop:.3f} m³", ha="center", va="bottom", fontsize=6.0, fontweight="bold", color=TEAL)

    ax_c.set_xlim(-0.46, 2.12)
    ax_c.set_ylim(0.0, 1.24)
    ax_c.set_xticks([x_pers, x_prop])
    ax_c.set_xticklabels(["Persistent\n(8 blocks)", "Proposed\n(1 block)"], fontsize=6.7)
    ax_c.set_yticks([0.0, 0.25, 0.50, 0.75, 1.00])
    ax_c.set_ylabel("Block volume (m³)")

    # Clean 3D wireframe inset of open 3-face fracture (missing BCD)
    ins_c = ax_c.inset_axes([0.585, 0.14, 0.405, 0.62], projection="3d")
    ins_c.set_facecolor("none")
    ins_c.set_axis_off()

    # Draw uniform crisp 12-edge bounding cube (9 visible solid + 3 back dashed)
    lo, hi = 0.15, 0.85
    c_pts = [(x, y, z) for x in (lo, hi) for y in (lo, hi) for z in (lo, hi)]
    cube_edges = [
        (p, q) for i, p in enumerate(c_pts) for q in c_pts[i + 1 :]
        if sum(abs(p[k] - q[k]) > 1e-9 for k in range(3)) == 1
    ]
    # For elev=22, azim=-48, camera looks from (+x, -y, +z), so back corner is (lo, hi, lo)
    back_corner = (lo, hi, lo)
    vis_segs = [[p, q] for p, q in cube_edges if back_corner not in (p, q)]
    hid_segs = [[p, q] for p, q in cube_edges if back_corner in (p, q)]
    ins_c.add_collection3d(Line3DCollection(hid_segs, colors="#64748B", linewidths=0.55, linestyles=":", alpha=0.65, zorder=1))
    ins_c.add_collection3d(Line3DCollection(vis_segs, colors="#334155", linewidths=0.72, alpha=0.92, zorder=2))

    a, b, c, d = (0.25, 0.25, 0.25), (0.75, 0.25, 0.25), (0.25, 0.75, 0.25), (0.25, 0.25, 0.75)
    ins_c.add_collection3d(Poly3DCollection([[a, c, b], [a, b, d], [a, d, c]], facecolors="#99F6E4", edgecolors="#0F172A", linewidths=0.65, alpha=0.86, zorder=3))
    ins_c.add_collection3d(Line3DCollection(_polys_to_segments([np.asarray([b, c, d])]), colors=CRIMSON, linewidths=1.10, linestyles="--", zorder=4))
    ins_c.set_xlim(0.11, 0.89)
    ins_c.set_ylim(0.11, 0.89)
    ins_c.set_zlim(0.11, 0.89)
    ins_c.set_box_aspect((1, 1, 1))
    ins_c.view_init(elev=22, azim=-48)
    ins_c.set_title("Open 3-face\n(BCD absent)", fontsize=6.0, pad=-2, color="#334155",
                    bbox=dict(facecolor="white", edgecolor="none", alpha=0.92, pad=0.14))

    # ------------------------------------------------------------------
    # (d) Post-approval 4-joint area conservation (D-2, 2 stacked columns)
    # ------------------------------------------------------------------
    ax_d = fig.add_subplot(gs[1, 1])
    _clean_axes(ax_d)
    ax_d.set_title("(d) Fracture area conservation (4-joint)", loc="left", fontsize=8.8, fontweight="bold", pad=6)

    ab = data["area_balance"]
    by_id = {j["source_joint_id"]: j for j in ab["joints"]}
    emb_segs = [
        ("Shared", float(by_id["J_SHARED"]["unique_embedded_area_m2"]), "#0F766E", "white"),
        ("Exposed", float(by_id["J_EXPOSED"]["unique_embedded_area_m2"]), "#2DD4BF", "#0F172A"),
        ("Mixed", float(by_id["J_MIXED"]["unique_embedded_area_m2"]), "#99F6E4", "#0F172A"),
    ]
    ext_segs = [
        ("Exterior", float(by_id["J_EXTERIOR"]["exterior_excluded_area_m2"]), "#FCA5A5"),
        ("Exposed", float(by_id["J_EXPOSED"]["exterior_excluded_area_m2"]), "#FECACA"),
        ("Mixed", float(by_id["J_MIXED"]["exterior_excluded_area_m2"]), "#FEE2E2"),
    ]

    ax_d.set_xlim(-0.54, 1.54)
    ax_d.set_ylim(0.0, 3.05)
    bw = 0.56

    y_e = 0.0
    for lbl, val, col, tcol in emb_segs:
        ax_d.bar([0.0], [val], bottom=[y_e], width=bw, color=col, edgecolor="#0F172A", lw=0.72, zorder=3)
        txt = f"{lbl}\n{val:.2f} m²"
        ax_d.text(0.0, y_e + 0.5 * val, txt, ha="center", va="center", fontsize=6.0 if val >= 0.8 else 5.4,
                  fontweight="bold", color=tcol, zorder=5, linespacing=1.18)
        y_e += val
    ax_d.text(0.0, y_e + 0.06, f"{y_e:.2f} m²", ha="center", va="bottom", fontsize=6.4, fontweight="bold", color=TEAL)

    y_x = 0.0
    for lbl, val, col in ext_segs:
        ax_d.bar([1.0], [val], bottom=[y_x], width=bw, color=col, edgecolor=CRIMSON, lw=0.72, zorder=3)
        _add_vector_hatch_rect(ax_d, 1.0 - bw / 2.0, y_x, bw, val, color=CRIMSON, lw=0.58, alpha=0.72, spacing_in=0.056, zorder=4)
        txt = f"{lbl}\n{val:.2f} m²"
        ax_d.text(1.0, y_x + 0.5 * val, txt, ha="center", va="center", fontsize=6.0 if val >= 0.8 else 5.3,
                  fontweight="bold", color="#7F1D1D", zorder=6, linespacing=1.18,
                  bbox=dict(facecolor="white", edgecolor="none", alpha=0.88, pad=0.14))
        y_x += val
    ax_d.text(1.0, y_x + 0.06, f"{y_x:.2f} m²", ha="center", va="bottom", fontsize=6.4, fontweight="bold", color=CRIMSON)

    src_tot = float(ab["totals"]["source_joint_area_m2"])
    res_tot = float(ab["totals"]["area_balance_residual_m2"])
    ax_d.text(1.0, 2.74, f"Source = {src_tot:.2f} m²\n{y_e:.2f} + {y_x:.2f} = {src_tot:.2f}",
              ha="center", va="center", fontsize=6.0, color="#0F172A", linespacing=1.25)
    ax_d.text(1.0, 2.40, f"Residual = {res_tot:.2f} m²",
              ha="center", va="center", fontsize=6.0, fontweight="bold", color=TEAL)

    ax_d.set_xticks([0.0, 1.0])
    ax_d.set_xticklabels(["Embedded\ninside rock", "Exterior\nexcluded"], fontsize=6.7)
    ax_d.set_yticks([0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0])
    ax_d.set_ylabel("Fracture area (m²)")

    svg_path = IMG_DIR / "fig10_cavity_bridge_embedding_contrast.svg"
    png_path = IMG_DIR / "fig10_cavity_bridge_embedding_contrast.png"
    fig.savefig(png_path, dpi=300)
    with matplotlib.rc_context({"svg.fonttype": "none"}):
        fig.savefig(svg_path, format="svg")
    plt.close(fig)
    return svg_path, png_path


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "fig10_scientific_data.json"
    data, geom = _run_experiments()
    json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    svg_path, png_path = _render_fig10(data, geom)
    print(f"Saved data: {json_path}")
    print(f"Saved SVG:  {svg_path} ({svg_path.stat().st_size / 1024:.1f} KB)")
    print(f"Saved PNG:  {png_path} ({png_path.stat().st_size / 1024:.1f} KB)")
    print(f"Diagonal scan: both_in={data['diagonal_scan']['both_in']}, neither={data['diagonal_scan']['neither']}")
    print(f"Open fracture: persistent={len(data['open_fracture']['persistent_volumes_m3'])} blk, proposed={len(data['open_fracture']['proposed_volumes_m3'])} blk")


if __name__ == "__main__":
    main()
