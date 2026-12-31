#!/usr/bin/env python3
"""Render Fig. 14 (C++20 Native Edition with Dead-Cross Panel) for main_fjblock5.typ."""

from __future__ import annotations

from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.gridspec import GridSpec
import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
IMG_DIR = REPO_ROOT / "05. FinJointDFN" / "typst" / "images"

NAVY = "#1B4965"
TEAL = "#0F766E"
CRIMSON = "#B91C1C"

plt.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["Arial", "Helvetica", "DejaVu Sans"],
    "mathtext.fontset": "custom",
    "mathtext.rm": "Arial",
    "mathtext.it": "Arial:italic",
    "mathtext.bf": "Arial:bold",
    "axes.linewidth": 0.75,
    "axes.edgecolor": "#334155",
    "xtick.labelsize": 6.4,
    "ytick.labelsize": 6.4,
    "axes.labelsize": 7.5,
    "svg.fonttype": "none",
})


def _clean_axes(ax):
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(True, linestyle=":", linewidth=0.5, color="#CBD5E1", alpha=0.85, zorder=0)
    ax.tick_params(direction="in", length=3.0, width=0.65, colors="#0F172A")


def main() -> None:
    fig = plt.figure(figsize=(6.47, 5.30), dpi=300)
    gs = GridSpec(2, 2, figure=fig, left=0.112, right=0.975, top=0.930, bottom=0.115, wspace=0.34, hspace=0.48)

    # ------------------------------------------------------------------
    # (a) Semi-persistent regime: tundemo_204 prefix sweep (k = 2..26)
    # ------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    _clean_axes(ax_a)
    ax_a.set_title("(a) Semi-persistent joints (Tunnel-26)", loc="left", fontsize=8.1, fontweight="bold", pad=6)
    ks = np.array([2, 6, 10, 14, 26], dtype=float)
    t_brep = np.array([0.0041, 0.0158, 0.0468, 0.1227, 1.3485], dtype=float)
    t_bsp = np.array([0.0001, 0.0008, 0.0025, 0.0058, 0.0646], dtype=float)
    blks = [3, 11, 23, 63, 567]

    ax_a.set_yscale("log")
    ax_a.plot(ks, t_brep, color=NAVY, lw=1.35, marker="o", ms=4.3, markeredgecolor="white", markeredgewidth=0.35,
              label="BRep + 14-check (primary)", zorder=4)
    ax_a.plot(ks, t_bsp, color=TEAL, lw=1.35, ls="--", marker="s", ms=4.0, markeredgecolor="white", markeredgewidth=0.35,
              label="BSP&Merge (oracle)", zorder=4)
    for idx in (2, 3, 4):
        ha = "center" if idx < 4 else "right"
        ax_a.text(ks[idx], t_brep[idx] * 1.55, f"{blks[idx]} blk",
                  ha=ha, va="bottom", fontsize=6.0, fontweight="bold", color="#334155")
    ax_a.set_xlim(0.5, 27.8)
    ax_a.set_ylim(5e-5, 14.0)
    ax_a.set_xticks([2, 6, 10, 14, 26])
    ax_a.set_yticks([1e-4, 1e-3, 1e-2, 1e-1, 1e0, 1e1])
    ax_a.set_xlabel("Cumulative finite joints, $k$")
    ax_a.set_ylabel("Wall-clock time (s)")
    ax_a.legend(loc="upper left", fontsize=6.0, frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.20)

    # ------------------------------------------------------------------
    # (b) Small finite fractures (r/L = 0.025): Dead-Cross at k ≈ 44!
    # ------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    _clean_axes(ax_b)
    ax_b.set_title("(b) Small finite joints (r/L = 0.025, crossover)", loc="left", fontsize=8.0, fontweight="bold", pad=6)
    kc = np.array([16, 24, 32, 40, 48, 56, 64, 72, 80, 88, 96], dtype=float)
    tb_c = np.array([0.0213, 0.0272, 0.0345, 0.0428, 0.0507, 0.0580, 0.0664, 0.0761, 0.0835, 0.0942, 0.1022])
    to_c = np.array([0.0005, 0.0018, 0.0083, 0.0201, 0.0741, 0.1351, 0.3060, 0.6368, 1.1748, 2.3373, 3.7450])

    ax_b.set_yscale("log")
    ax_b.axvline(44.5, color=CRIMSON, ls=":", lw=1.0, alpha=0.85, zorder=2)
    ax_b.plot(kc, tb_c, color=NAVY, lw=1.35, marker="o", ms=3.9, markeredgecolor="white", markeredgewidth=0.35,
              label="BRep + 14-check (near-linear)", zorder=4)
    ax_b.plot(kc, to_c, color=TEAL, lw=1.35, ls="--", marker="s", ms=3.8, markeredgecolor="white", markeredgewidth=0.35,
              label="BSP&Merge ($O(k^3)$)", zorder=4)
    ax_b.annotate("Crossover\n$k \\approx 44$", xy=(44.5, 0.046), xytext=(22, 0.55),
                  fontsize=6.0, fontweight="bold", color=CRIMSON, ha="left", va="center",
                  arrowprops=dict(arrowstyle="->", color=CRIMSON, lw=0.8, shrinkA=2, shrinkB=3),
                  bbox=dict(facecolor="white", edgecolor="#FCA5A5", lw=0.5, pad=0.18))
    ax_b.text(95.5, 0.012, "At $k = 96$:\nBRep 36.7× faster\n(0.10 vs. 3.75 s)",
              ha="right", va="top", fontsize=6.0, fontweight="bold", color=NAVY,
              bbox=dict(facecolor="white", edgecolor="#CBD5E1", lw=0.5, alpha=0.94, pad=0.20))
    ax_b.set_xlim(12, 100)
    ax_b.set_ylim(2e-4, 20.0)
    ax_b.set_xticks([16, 32, 48, 64, 80, 96])
    ax_b.set_yticks([1e-3, 1e-2, 1e-1, 1e0, 1e1])
    ax_b.set_xlabel("Localized finite joints, $k$")
    ax_b.set_ylabel("Wall-clock time (s)")
    ax_b.legend(loc="upper left", fontsize=6.0, frameon=True, facecolor="white", edgecolor="#CBD5E1", borderpad=0.20)

    # ------------------------------------------------------------------
    # (c) End-to-end C++20 pipeline breakdown at k = 26 (tundemo_204)
    # ------------------------------------------------------------------
    ax_c = fig.add_subplot(gs[1, 0])
    _clean_axes(ax_c)
    ax_c.set_title("(c) End-to-end C++20 time (k = 26)", loc="left", fontsize=8.1, fontweight="bold", pad=6)
    cats = ["Recon.", "14-chk\nverify", "OCCT\ncut", "Post-carve\n14-chk", "Export\n& VTK"]
    vals_c = [0.98, 0.37, 0.90, 18.74, 0.11]
    cols_c = [NAVY, CRIMSON, TEAL, "#DC2626", "#64748B"]
    x_c = np.arange(len(cats))
    ax_c.set_yscale("log")
    ax_c.bar(x_c, vals_c, width=0.56, color=cols_c, edgecolor="#0F172A", lw=0.60, zorder=3)
    for xi, v, col in zip(x_c, vals_c, cols_c):
        ax_c.text(xi, v * 1.25, f"{v:.2f}s" if v < 10 else f"{v:.1f}s",
                  ha="center", va="bottom", fontsize=6.0, fontweight="bold", color=col)
    ax_c.set_ylim(0.03, 900)
    ax_c.set_xticks(x_c)
    ax_c.set_xticklabels(cats, fontsize=6.0)
    ax_c.set_yticks([0.1, 1, 10, 100])
    ax_c.set_ylabel("Wall-clock time (s)")
    ax_c.text(0.03, 0.95,
              "Tunnel-26 (567 → 557 blks):\nTotal = 21.1 s (Clang -O3, M4 Pro)",
              transform=ax_c.transAxes, ha="left", va="top", fontsize=6.0, fontweight="bold", color=NAVY,
              bbox=dict(facecolor="white", edgecolor="#CBD5E1", lw=0.5, alpha=0.95, pad=0.20))

    # ------------------------------------------------------------------
    # (d) 4x4 Diagnostic outcome census (n = 134)
    # ------------------------------------------------------------------
    ax_d = fig.add_subplot(gs[1, 1])
    outs = [109, 13, 8, 4]
    ax_d.set_title("(d) Diagnostic outcome census (n = 134)", loc="left", fontsize=8.1, fontweight="bold", pad=6)
    row_labels = ["Valid", "Fault-inj.", "Near-tol.", "Out-of-scope"]
    col_labels = ["SUCCESS", "FAIL", "UNCERT.", "UNSUP."]
    diag_styles = [
        (TEAL, "white"),
        ("#FCA5A5", "#7F1D1D"),
        ("#FDE68A", "#78350F"),
        ("#CBD5E1", "#0F172A"),
    ]
    n_cls = 4
    ax_d.set_xlim(0, n_cls)
    ax_d.set_ylim(0, n_cls)
    ax_d.invert_yaxis()
    ax_d.grid(False)
    for sp in ax_d.spines.values():
        sp.set_visible(True)
        sp.set_color("#334155")
        sp.set_linewidth(0.75)

    for r in range(n_cls):
        for c in range(n_cls):
            if r == c:
                bg, fg = diag_styles[r]
                ax_d.add_patch(plt.Rectangle((c, r), 1.0, 1.0, facecolor=bg, edgecolor="#334155", linewidth=0.55, zorder=2))
                ax_d.text(c + 0.5, r + 0.5, str(outs[r]), ha="center", va="center",
                          fontsize=7.6, fontweight="bold", color=fg, zorder=5)
            else:
                ax_d.add_patch(plt.Rectangle((c, r), 1.0, 1.0, facecolor="white", edgecolor="#CBD5E1", linewidth=0.5, zorder=1))
                ax_d.text(c + 0.5, r + 0.5, "0", ha="center", va="center", fontsize=6.4, color="#CBD5E1", zorder=4)

    ax_d.set_xticks(np.arange(n_cls) + 0.5)
    ax_d.set_xticklabels(col_labels, fontsize=6.0)
    ax_d.set_yticks(np.arange(n_cls) + 0.5)
    ax_d.set_yticklabels(row_labels, fontsize=6.0)
    ax_d.tick_params(length=0, pad=3)
    ax_d.set_xlabel("Observed engine status (conformance tally)", fontsize=7.4, labelpad=4)
    ax_d.set_ylabel("Input class", fontsize=7.5, labelpad=3)

    svg_path = IMG_DIR / "fig14_runtime_and_outcome_taxonomy_cpp20.svg"
    png_path = IMG_DIR / "fig14_runtime_and_outcome_taxonomy_cpp20.png"
    fig.savefig(svg_path, format="svg")
    fig.savefig(png_path, format="png", dpi=300)
    plt.close(fig)
    print(f"Saved SVG: {svg_path} ({svg_path.stat().st_size/1024:.1f} KB)")
    print(f"Saved PNG: {png_path} ({png_path.stat().st_size/1024:.1f} KB)")


if __name__ == "__main__":
    main()
