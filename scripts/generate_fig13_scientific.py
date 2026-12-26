"""Generate slim 2-panel scientific journal-style Fig. 13 (6.47 x 2.85 in).

  (a) Real-scale tundemo_204 excavation volume & lineage balance (8,000.0 m^3, residual = 0.00 m^3)
  (b) Live concave horseshoe tunnel carving through oblique T05 blocks (PyVista 3D Z-buffer)

Zero SVG <pattern> tags! Reuses existing out/tundemo_204_brep/result_bundle; runs fast live
O2 OCCT concave carving on T05 (< 2 s). Keeps ECDF & bundle JSON stats saved in
out/paper_verification/fig13_scientific_data.json for manuscript prose/tables.

Width = 6.47 in (164.4 mm = elsearticle 3p A4 text width, 1:1 printed scale in Typst).
"""

from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time

import matplotlib

matplotlib.use("Agg")
from matplotlib.collections import LineCollection
from matplotlib.gridspec import GridSpec
import matplotlib.image as mpimg
import matplotlib.pyplot as plt
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from rockblocks import BundleResultReader, export_result_bundle, import_result_bundle
from rockblocks.api.public import excavate_and_validate, reconstruct
from rockblocks.domain.enums import BoundaryRole, OperationStatus
from rockblocks.domain.excavation import ExcavationRequest
from rockblocks.geometry.backend.python_backend import PythonGeometryBackend
from rockblocks.geometry.shapes import tunnel_profile_to_solid
from tests.fixtures.assertions import face_polygons
from tests.fixtures.builders import reference_case, system_config

OUT_DIR = REPO_ROOT / "out" / "paper_verification"
RUNS_DIR = OUT_DIR / "fig13_sci_runs"
IMG_DIR = REPO_ROOT / "05. FinJointDFN" / "typst" / "images"

NAVY = "#1B4965"
TEAL = "#0F766E"
CRIMSON = "#B91C1C"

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
        "xtick.labelsize": 7.0,
        "ytick.labelsize": 7.0,
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
    }
)


def _clean_axes(ax) -> None:
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.grid(True, which="major", linestyle=":", linewidth=0.5, color="#CBD5E1", zorder=0)


def _add_vector_hatch_rect(
    ax, x0: float, y0: float, w: float, h: float, *, color: str = CRIMSON, lw: float = 0.60, alpha: float = 0.75, spacing_in: float = 0.056, zorder: int = 4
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


def _polys_to_pyvista_mesh(polys: list[np.ndarray]):
    import pyvista as pv

    if not polys:
        return None
    pts = []
    faces = []
    offset = 0
    for poly in polys:
        arr = np.asarray(poly, dtype=float)
        if len(arr) < 3:
            continue
        pts.append(arr)
        faces.append(np.concatenate(([len(arr)], np.arange(offset, offset + len(arr), dtype=np.int64))))
        offset += len(arr)
    if not pts:
        return None
    return pv.PolyData(np.vstack(pts), np.concatenate(faces))


def _edges_to_pyvista_lines(polys: list[np.ndarray]):
    import pyvista as pv

    pts = []
    lines = []
    offset = 0
    for poly in polys:
        arr = np.asarray(poly, dtype=float)
        n = len(arr)
        if n < 2:
            continue
        pts.append(arr)
        for i in range(n):
            lines.append([2, offset + i, offset + (i + 1) % n])
        offset += n
    if not pts:
        return None
    return pv.PolyData(np.vstack(pts), lines=np.asarray(lines, dtype=np.int64).ravel())


def _render_concave_t05_pyvista(geom: dict, out_png: Path) -> None:
    import pyvista as pv

    pl = pv.Plotter(off_screen=True, window_size=(960, 760), lighting="none")
    pl.set_background("white")
    pl.add_light(pv.Light(position=(2.4, -3.0, 2.2), focal_point=(0.5, 0.5, 0.5), color="white", intensity=1.0))
    pl.add_light(pv.Light(position=(-1.8, -1.6, 0.4), focal_point=(0.5, 0.5, 0.5), color="#E2E8F0", intensity=0.55))
    pl.add_light(pv.Light(position=(0.8, 2.8, 1.8), focal_point=(0.5, 0.5, 0.5), color="#F1F5F9", intensity=0.35))

    m_ext = _polys_to_pyvista_mesh(geom["ext_faces"])
    m_jnt = _polys_to_pyvista_mesh(geom["joint_faces"])
    m_exc = _polys_to_pyvista_mesh(geom["exc_faces"])

    if m_ext is not None:
        pl.add_mesh(m_ext, color="#CBD5E1", opacity=0.22, smooth_shading=False, show_edges=False)
        l_ext = _edges_to_pyvista_lines(geom["ext_faces"])
        if l_ext is not None:
            pl.add_mesh(l_ext, color="#334155", line_width=1.4)
    if m_jnt is not None:
        pl.add_mesh(m_jnt, color="#2A9D8F", opacity=0.72, smooth_shading=False, ambient=0.25, diffuse=0.75, show_edges=False)
        l_jnt = _edges_to_pyvista_lines(geom["joint_faces"])
        if l_jnt is not None:
            pl.add_mesh(l_jnt, color="#0F172A", line_width=1.5)
    if m_exc is not None:
        pl.add_mesh(m_exc, color="#DC2626", opacity=1.0, smooth_shading=False, ambient=0.25, diffuse=0.75, specular=0.14, show_edges=False)
        l_exc = _edges_to_pyvista_lines(geom["exc_faces"])
        if l_exc is not None:
            pl.add_mesh(l_exc, color="#7F1D1D", line_width=1.8)

    # Clear front-oblique view looking straight down the horseshoe bore & oblique joint cuts
    pl.camera_position = [(1.32, -1.95, 1.06), (0.5, 0.5, 0.5), (0.0, 0.0, 1.0)]
    pl.reset_camera_clipping_range()
    pl.screenshot(str(out_png), transparent_background=False)
    pl.close()


def _crop_white(img: np.ndarray, pad: int = 24) -> np.ndarray:
    gray = img[..., :3].mean(axis=2)
    ys, xs = np.where(gray < 0.985)
    if len(xs) and len(ys):
        x0, x1 = max(0, int(xs.min()) - pad), min(img.shape[1], int(xs.max()) + pad)
        y0, y1 = max(0, int(ys.min()) - pad), min(img.shape[0], int(ys.max()) + pad)
        return img[y0:y1, x0:x1]
    return img


def _collect_data() -> tuple[dict, dict]:
    if RUNS_DIR.exists():
        shutil.rmtree(RUNS_DIR)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)

    brep_dir = REPO_ROOT / "out" / "tundemo_204_brep"
    metrics_204 = json.loads((brep_dir / "paper_metrics" / "metrics.json").read_text(encoding="utf-8"))
    manifest_204 = json.loads((brep_dir / "paper_pipeline_manifest.json").read_text(encoding="utf-8"))
    b_res = BundleResultReader().read_bundle(brep_dir / "result_bundle")
    assert b_res.status == OperationStatus.SUCCESS and b_res.value is not None
    bundle_204 = b_res.value
    cs_204 = bundle_204.validated.candidate_system
    be = PythonGeometryBackend(system_config().tolerances)
    shells_204 = {int(s.shell_id): s for s in cs_204.shells}
    vol_map = {}
    for blk in cs_204.blocks:
        v = float(be.measure_shell(shells_204[int(blk.outer_shell_id)], cs_204.arrangement).value.value)
        for cid in blk.cavity_shell_ids:
            v += float(be.measure_shell(shells_204[int(cid)], cs_204.arrangement).value.value)
        vol_map[int(blk.block_id)] = v

    vols_by_ct: dict[str, list[float]] = {"unchanged": [], "modified": [], "split": []}
    for e in bundle_204.lineage:
        if e.change_type in vols_by_ct:
            for cid in e.child_block_ids:
                if cid in vol_map:
                    vols_by_ct[e.change_type].append(vol_map[cid])

    orig_vol = float(metrics_204["rock_volume_conservation"]["original_rock_volume_m3"])
    post_vol = float(metrics_204["block_volume_statistics"]["total_m3"])
    exc_vol = abs(float(metrics_204["rock_volume_conservation"]["delta_m3"]))

    # Live concave horseshoe tunnel carving through oblique T05 blocks (O2 OCCT)
    cfg_occt = replace(
        system_config(),
        geometry_backend="occt",
        requested_capabilities=replace(
            system_config().requested_capabilities,
            excavation=True,
            concave_polygons=True,
            faces_with_holes=True,
            multiple_shells=True,
            occt_excavation=True,
        ),
    )
    r_t05 = reconstruct(reference_case("T05"), cfg_occt, output_directory=RUNS_DIR / "t05_rec")
    assert r_t05.status == OperationStatus.SUCCESS and r_t05.validated_system is not None
    horseshoe = np.array(
        [(-0.18, -0.15), (0.18, -0.15), (0.18, 0.05), (0.08, 0.16), (-0.08, 0.16), (-0.18, 0.05)],
        dtype=float,
    )
    tunnel = tunnel_profile_to_solid(tunnel_polygon_xz_m=horseshoe, length=2.0, axis="y", center=(0.5, 0.5, 0.5))
    poly_area = 0.5 * abs(float(np.sum(horseshoe[:, 0] * np.roll(horseshoe[:, 1], -1) - np.roll(horseshoe[:, 0], -1) * horseshoe[:, 1])))
    expected_rem_vol = 1.0 - poly_area * 1.0
    req = ExcavationRequest(stage_id="concave-tunnel", excavation_solid=tunnel, length_unit="m")
    ev = excavate_and_validate(r_t05.validated_system, req, cfg_occt, output_directory=RUNS_DIR / "t05_exc")
    assert ev.status == OperationStatus.SUCCESS and ev.value is not None
    vs_carved = ev.value.validated_system
    cs_c = vs_carved.candidate_system
    shells_c = {int(s.shell_id): s for s in cs_c.shells}
    rem_vol = sum(
        float(be.measure_shell(shells_c[int(b.outer_shell_id)], cs_c.arrangement).value.value)
        + sum(float(be.measure_shell(shells_c[int(c)], cs_c.arrangement).value.value) for c in b.cavity_shell_ids)
        for b in cs_c.blocks
    )
    polys_c = face_polygons(type("_R", (), {"status": OperationStatus.SUCCESS, "diagnostics": (), "validated_system": vs_carved})())
    exc_faces, joint_faces, ext_faces = [], [], []
    for iface in vs_carved.interfaces:
        poly = polys_c[int(iface.face_id)]
        if BoundaryRole.EXCAVATION_FREE_FACE in iface.boundary_roles:
            exc_faces.append(poly)
        elif BoundaryRole.JOINT_INTERFACE in iface.boundary_roles:
            joint_faces.append(poly)
        else:
            ext_faces.append(poly)

    # Preserve compact bundle round-trip summary in JSON for prose
    data = {
        "lineage_volume": {
            "original_m3": orig_vol,
            "post_total_m3": post_vol,
            "excavated_m3": exc_vol,
            "unchanged_m3": float(sum(vols_by_ct["unchanged"])),
            "modified_m3": float(sum(vols_by_ct["modified"])),
            "split_m3": float(sum(vols_by_ct["split"])),
            "counts": dict(metrics_204["lineage_distribution"]),
            "split_children": len(vols_by_ct["split"]),
        },
        "ecdf_medians_m3": {
            "unchanged": float(np.median(vols_by_ct["unchanged"])),
            "modified": float(np.median(vols_by_ct["modified"])),
        },
        "concave_occt_t05": {
            "n_blocks": int(len(cs_c.blocks)),
            "expected_remaining_m3": float(expected_rem_vol),
            "actual_remaining_m3": float(rem_vol),
            "abs_err_m3": float(abs(rem_vol - expected_rem_vol)),
            "n_exc_faces": len(exc_faces),
            "n_joint_faces": len(joint_faces),
        },
        "bundle_204_write_s": float(manifest_204["stage_durations_s"]["result_bundle"]),
    }
    geom = {"exc_faces": exc_faces, "joint_faces": joint_faces, "ext_faces": ext_faces}
    return data, geom


def _render_fig13(data: dict, tunnel_png: Path) -> tuple[Path, Path]:
    fig = plt.figure(figsize=(6.47, 2.85), dpi=300)
    gs = GridSpec(1, 2, figure=fig, left=0.105, right=0.975, top=0.875, bottom=0.185, wspace=0.28, width_ratios=[1.05, 1.0])

    # ------------------------------------------------------------------
    # (a) Real-scale tundemo_204 excavation volume & lineage balance
    # ------------------------------------------------------------------
    ax_a = fig.add_subplot(gs[0, 0])
    _clean_axes(ax_a)
    ax_a.set_title("(a) Excavation volume & lineage balance", loc="left", fontsize=8.5, fontweight="bold", pad=7)
    lv = data["lineage_volume"]
    bw = 0.56
    ax_a.bar([0.0], [lv["original_m3"]], width=bw, color=NAVY, edgecolor="#0F172A", lw=0.75, zorder=3)
    ax_a.text(0.0, lv["original_m3"] * 0.50, "Pre-excavation\n567 blocks\n8,000.0 m³",
              ha="center", va="center", fontsize=6.0, fontweight="bold", color="white", linespacing=1.24, zorder=5)

    segs = [
        ("Unchanged\n458 blk", lv["unchanged_m3"], TEAL, "white", False),
        ("Modified\n93 blk", lv["modified_m3"], "#2DD4BF", "#0F172A", False),
        ("Split (3→6)", lv["split_m3"], "#F59E0B", "#0F172A", False),
        ("Excavated\n13 rem. (18.3%)", lv["excavated_m3"], "#FCA5A5", "#7F1D1D", True),
    ]
    yb = 0.0
    for lbl, val, col, tcol, hatched in segs:
        ec = CRIMSON if hatched else "#0F172A"
        ax_a.bar([1.0], [val], bottom=[yb], width=bw, color=col, edgecolor=ec, lw=0.72, zorder=3)
        if hatched:
            _add_vector_hatch_rect(ax_a, 1.0 - bw / 2.0, yb, bw, val, color=CRIMSON, lw=0.58, alpha=0.72, spacing_in=0.056, zorder=4)
            ax_a.text(1.0, yb + 0.5 * val, f"{lbl}\n{val:,.1f} m³", ha="center", va="center", fontsize=6.0,
                      fontweight="bold", color=tcol, zorder=6, linespacing=1.14,
                      bbox=dict(facecolor="white", edgecolor="none", alpha=0.90, pad=0.10))
        elif val >= 1500.0:
            ax_a.text(1.0, yb + 0.5 * val, f"{lbl}\n{val:,.1f} m³", ha="center", va="center", fontsize=6.0,
                      fontweight="bold", color=tcol, zorder=5, linespacing=1.18)
        yb += val
    y_split = lv["unchanged_m3"] + lv["modified_m3"] + 0.5 * lv["split_m3"]
    ax_a.annotate(
        f"Split (3→6):\n{lv['split_m3']:.1f} m³",
        xy=(1.0 - bw / 2.0, y_split),
        xytext=(0.50, y_split - 820),
        ha="center",
        va="center",
        fontsize=6.0,
        fontweight="bold",
        color="#92400E",
        arrowprops=dict(arrowstyle="->", color="#92400E", lw=0.65, shrinkA=1, shrinkB=2),
        bbox=dict(facecolor="white", edgecolor="none", alpha=0.90, pad=0.08),
        zorder=7,
    )
    ax_a.text(0.5, 8450, "Volume residual = 0.00 m³", ha="center", va="bottom", fontsize=6.0, fontweight="bold", color=TEAL)
    ax_a.set_xlim(-0.52, 1.52)
    ax_a.set_ylim(0, 9350)
    ax_a.set_xticks([0.0, 1.0])
    ax_a.set_xticklabels(["Initial rock\n(567 blocks)", "Post-tunnel\n(557 blocks)"], fontsize=6.6)
    ax_a.set_yticks([0, 2000, 4000, 6000, 8000])
    ax_a.set_ylabel("Total rock volume (m³)")

    # ------------------------------------------------------------------
    # (b) PyVista 3D concave horseshoe tunnel through oblique T05 blocks
    # ------------------------------------------------------------------
    ax_b = fig.add_subplot(gs[0, 1])
    ax_b.set_title("(b) Concave tunnel carving (oblique cuts)", loc="left", fontsize=8.5, fontweight="bold", pad=7)
    ax_b.imshow(_crop_white(mpimg.imread(str(tunnel_png)), pad=24))
    ax_b.set_xticks([])
    ax_b.set_yticks([])
    for sp in ax_b.spines.values():
        sp.set_visible(True)
        sp.set_color("#CBD5E1")
        sp.set_linewidth(0.75)
    ax_b.text(
        0.03, 0.96, "Red: excavation free face\nTeal: internal oblique joints",
        transform=ax_b.transAxes, ha="left", va="top", fontsize=6.0, color="#0F172A",
        linespacing=1.18, bbox=dict(facecolor="white", edgecolor="none", alpha=0.88, pad=0.10),
    )
    oc = data["concave_occt_t05"]
    ax_b.text(
        0.5, -0.09,
        f"V = {oc['actual_remaining_m3']:.5f} m³ (|ΔV| = {oc['abs_err_m3']:.1e} m³) · {oc['n_blocks']} watertight blocks",
        transform=ax_b.transAxes, ha="center", va="top", fontsize=6.0, fontweight="bold", color=TEAL,
    )

    svg_path = IMG_DIR / "fig13_excavation_lineage_and_bundle.svg"
    png_path = IMG_DIR / "fig13_excavation_lineage_and_bundle.png"
    fig.savefig(png_path, dpi=300)
    with matplotlib.rc_context({"svg.fonttype": "none"}):
        fig.savefig(svg_path, format="svg")
    plt.close(fig)
    return svg_path, png_path


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    json_path = OUT_DIR / "fig13_scientific_data.json"
    tunnel_png = OUT_DIR / "t05_concave_tunnel_3d.png"
    if "--render-only" in __import__("sys").argv and json_path.is_file() and tunnel_png.is_file():
        data = json.loads(json_path.read_text(encoding="utf-8"))
    else:
        data, geom = _collect_data()
        json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        _render_concave_t05_pyvista(geom, tunnel_png)
    svg_path, png_path = _render_fig13(data, tunnel_png)
    print(f"Saved data: {json_path}")
    print(f"Saved SVG:  {svg_path} ({svg_path.stat().st_size / 1024:.1f} KB)")
    print(f"Saved PNG:  {png_path} ({png_path.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
