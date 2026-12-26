"""Generate Figure 2 hybrid SVG: clean AI-illustrated 3D artwork + 100% editable Arial vector text & arrows.

Writes to fig2_topological_failure_modes_hybrid.{svg,png} without touching the
original fig2_topological_failure_modes.png, v2 SVG, or main_fjblock2.typ.
"""

from __future__ import annotations

import base64
from io import BytesIO
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[1]
SRC_JPG = Path(
    "/Users/myungkyusong/.gemini/antigravity/brain/3eaa76c5-4a6d-45d7-9253-2152012de720"
    "/fig2_topological_failure_modes_clean_1798253199444.jpg"
)
SRC_D_JPG = Path(
    "/Users/myungkyusong/.gemini/antigravity/brain/3eaa76c5-4a6d-45d7-9253-2152012de720"
    "/fig2_quadrant_d_torus_equivalence_v2_1798253721216.jpg"
)
SVG_OUT = REPO / "05. FinJointDFN" / "typst" / "images" / "fig2_topological_failure_modes_hybrid.svg"
ART_BACKUP = REPO / "out" / "paper_verification" / "fig2_clean_art.jpg"

FONT = "Arial, Helvetica, sans-serif"
W = 465.84
IMG_H = 262.04
Y_OFF = 18.0
H = IMG_H + Y_OFF  # 280.04 pt

# Palette matching the artwork & Fig. 1/3/8
NAVY = "#111827"
BODY = "#1F2937"
DIVIDER = "#9AA5B1"
SLATE = "#36404D"
PLANE_STROKE = "#4A6F9B"
RED_DARK = "#8F1D1D"
RED = "#C83737"


def clean_and_encode_jpeg(src: Path, src_d: Path) -> str:
    def _whiten(im: Image.Image) -> Image.Image:
        arr = np.array(im.convert("RGB"), dtype=np.uint8)
        near_white = (arr[:, :, 0] >= 246) & (arr[:, :, 1] >= 246) & (arr[:, :, 2] >= 246)
        arr[near_white] = 255
        return Image.fromarray(arr, mode="RGB")

    base = _whiten(Image.open(src))
    # White-out old quadrant (d) region cleanly (keeps (a)-(c) 100% untouched!)
    arr = np.array(base)
    H_px, W_px, _ = arr.shape
    vx_px = int(round(257.0 / W * W_px)) + 4
    hy_px = int(round((154.0 - Y_OFF) / IMG_H * H_px)) + 4
    arr[hy_px:, vx_px:] = 255
    base = Image.fromarray(arr, mode="RGB")

    # Crop new quadrant (d) tile tightly & paste seamlessly into quadrant (d)
    tile_d = _whiten(Image.open(src_d)).crop((62, 142, 1274, 628))  # 1212 x 486
    # Target box in SVG coords: x=[265, 459] (w=194 pt), centered vertically around y=214
    tw_pt = 194.0
    th_pt = tw_pt * tile_d.height / tile_d.width  # ~77.8 pt
    tx_pt = 265.0
    ty_pt = 176.5
    tx_px = int(round(tx_pt / W * W_px))
    ty_px = int(round((ty_pt - Y_OFF) / IMG_H * H_px))
    tw_px = int(round(tw_pt / W * W_px))
    th_px = int(round(th_pt / IMG_H * H_px))
    tile_resized = tile_d.resize((tw_px, th_px), Image.Resampling.LANCZOS)
    base.paste(tile_resized, (tx_px, ty_px))

    ART_BACKUP.parent.mkdir(parents=True, exist_ok=True)
    base.save(ART_BACKUP, format="JPEG", quality=94, optimize=True)

    buf = BytesIO()
    base.save(buf, format="JPEG", quality=94, optimize=True)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def qcurve(p0: tuple[float, float], pc: tuple[float, float], p1: tuple[float, float]) -> str:
    return f"M {p0[0]:.2f},{p0[1]:.2f} Q {pc[0]:.2f},{pc[1]:.2f} {p1[0]:.2f},{p1[1]:.2f}"


def build_svg(b64_jpg: str) -> str:
    # Vertical cross divider sits in the wide white gutter between (a)/(c) and (b)/(d)
    vx = 257.0
    hy = 154.0

    lines: list[str] = []
    add = lines.append

    add('<?xml version="1.0" encoding="UTF-8"?>')
    add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}pt" height="{H:.2f}pt" viewBox="0 0 {W:.2f} {H:.2f}" font-family="{FONT}">')
    add(f'  <rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>')
    add('  <defs>')
    add(f'    <marker id="arr_red" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="5.2" markerHeight="5.2" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{RED_DARK}"/></marker>')
    add(f'    <marker id="arr_gray" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{SLATE}"/></marker>')
    add(f'    <marker id="arr_slate" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{PLANE_STROKE}"/></marker>')
    add('  </defs>')

    # ------------------------------------------------------------------
    # LAYER 1: Embedded clean 3D technical-illustration artwork
    # ------------------------------------------------------------------
    add('  <g id="artwork_layer">')
    add(f'    <image x="0" y="{Y_OFF:.2f}" width="{W:.2f}" height="{IMG_H:.2f}" href="data:image/jpeg;base64,{b64_jpg}"/>')
    add('  </g>')

    # ------------------------------------------------------------------
    # LAYER 2: 100% editable vector dividers, text, math, and arrows
    # ------------------------------------------------------------------
    add('  <g id="vector_labels_layer">')

    # Main title
    add('    <g id="title">')
    add(f'      <text x="{W/2:.2f}" y="15.0" text-anchor="middle" font-size="10.2" font-weight="bold" fill="{NAVY}">Figure 2: Topological Failure Modes in Conventional 3D Rock Block Modeling</text>')
    add('    </g>')

    # Clean hairline cross dividers
    add('    <g id="dividers">')
    add(f'      <line x1="6" y1="{hy:.1f}" x2="{W - 6:.2f}" y2="{hy:.1f}" stroke="{DIVIDER}" stroke-width="0.65"/>')
    add(f'      <line x1="{vx:.1f}" y1="25" x2="{vx:.1f}" y2="{H - 5:.2f}" stroke="{DIVIDER}" stroke-width="0.65"/>')
    add('    </g>')

    # --- Panel (a): Micro-Gaps (Open Boundary) ---
    # Artwork bbox in SVG coords: x=[11.4, 207.6], y=[47.1, 136.5]
    # Red gap at y_svg=93 (y_img=75): x in 167.9..175.8
    add('    <g id="labels_a">')
    add(f'      <text x="10" y="36.5" font-size="8.1" font-weight="bold" fill="{NAVY}">(a) Micro-Gaps (Open Boundary)</text>')

    # Crisp double-headed red gap indicator inside the zoomed loupe
    add(f'      <line x1="168.5" y1="95.5" x2="175.2" y2="95.5" stroke="{RED_DARK}" stroke-width="0.95"/>')
    add(f'      <polygon points="167.8,95.5 170.3,94.1 170.3,96.9" fill="{RED_DARK}"/>')
    add(f'      <polygon points="175.9,95.5 173.4,94.1 173.4,96.9" fill="{RED_DARK}"/>')

    # Unclosed Edge callout -> red edge around (166, 72)
    add(f'      <path d="{qcurve((211, 64), (192, 62), (171, 68))}" fill="none" stroke="{RED_DARK}" stroke-width="0.82" marker-end="url(#arrow_red_unused)"/>'.replace("arrow_red_unused", "arr_red"))
    add(f'      <text x="213.5" y="62.5" font-size="6.8" fill="{RED_DARK}">Unclosed</text>')
    add(f'      <text x="213.5" y="70.7" font-size="6.8" fill="{RED_DARK}">Edge</text>')

    # Floating-Point Gap callout -> gap center (176.5, 95.5)
    add(f'      <path d="{qcurve((211, 102), (194, 101), (178, 96))}" fill="none" stroke="{RED_DARK}" stroke-width="0.82" marker-end="url(#arr_red)"/>')
    add(f'      <text x="213.5" y="100.5" font-size="6.8" fill="{RED_DARK}">Floating-</text>')
    add(f'      <text x="213.5" y="108.7" font-size="6.8" fill="{RED_DARK}">Point Gap</text>')

    # Euler equation below loupe (loupe ends y=136.5)
    add(f'      <text x="171" y="141.5" text-anchor="middle" font-size="8.7" font-weight="bold" fill="{RED_DARK}">V − E + F ≠ 2</text>')
    add(f'      <text x="171" y="150.0" text-anchor="middle" font-size="6.1" fill="{RED_DARK}">(Euler Characteristic Violation)</text>')
    add('    </g>')

    # --- Panel (b): Dangling Edges & Phantom Faces ---
    # Artwork bbox in SVG coords: x=[301.2, 397.6], y=[46.4, 142.4]
    # Red right tip ~ (377.6, 80.6); bottom red ~ (376.9, 124.3); vertical edge at y=86 -> x=375.8
    add('    <g id="labels_b">')
    add(f'      <text x="266" y="36.5" font-size="8.1" font-weight="bold" fill="{NAVY}">(b) Dangling Edges</text>')
    add(f'      <text x="266" y="45.8" font-size="8.1" font-weight="bold" fill="{NAVY}">&amp; Phantom Faces</text>')

    # Phantom Face callout -> translucent red plane around (366, 79)
    add(f'      <path d="{qcurve((402, 74), (387, 74), (371, 78))}" fill="none" stroke="{RED_DARK}" stroke-width="0.82" marker-end="url(#arr_red)"/>')
    add(f'      <text x="404.5" y="73.0" font-size="6.8" fill="{RED_DARK}">Phantom Face</text>')
    add(f'      <text x="404.5" y="81.2" font-size="6.4" fill="{RED_DARK}">(Zero-Thickness)</text>')

    # Dangling Edge callout -> sharp red vertical/bent edge around (377, 101)
    add(f'      <path d="{qcurve((402, 114), (390, 110), (377, 102))}" fill="none" stroke="{RED_DARK}" stroke-width="0.82" marker-end="url(#arr_red)"/>')
    add(f'      <text x="404.5" y="113.0" font-size="6.8" fill="{RED_DARK}">Dangling</text>')
    add(f'      <text x="404.5" y="121.2" font-size="6.8" fill="{RED_DARK}">Edge</text>')

    # Bottom-left note + arrow pointing to dashed interior line
    add(f'      <path d="{qcurve((285, 126), (294, 112), (313, 107))}" fill="none" stroke="{SLATE}" stroke-width="0.72" marker-end="url(#arr_gray)"/>')
    add(f'      <text x="266" y="137.5" font-size="6.25" fill="{BODY}">Non-persistent fracture</text>')
    add(f'      <text x="266" y="145.6" font-size="6.25" fill="{BODY}">creates topological anomaly</text>')
    add('    </g>')

    # --- Panel (c): Multi-Intersection Ambiguity ---
    # Artwork bbox in SVG coords: x=[42.6, 182.0], y=[166.4, 274.1]
    # Red core in SVG coords: x=[87.4, 141.8], y=[196.3, 234.7]
    # Panel (c) title slightly tighter so it sits cleanly above the translucent plane tips
    add('    <g id="labels_c">')
    add(f'      <text x="10" y="164.5" font-size="8.1" font-weight="bold" fill="{NAVY}" stroke="#FFFFFF" stroke-width="2.2" paint-order="stroke fill">(c) Multi-Intersection Ambiguity</text>')

    # Overlapping Polyhedra (left)
    add(f'      <path d="{qcurve((43, 206), (52, 204), (62, 209))}" fill="none" stroke="{SLATE}" stroke-width="0.72" marker-end="url(#arr_gray)"/>')
    add(f'      <text x="10" y="201.0" font-size="6.45" fill="{BODY}">Overlapping</text>')
    add(f'      <text x="10" y="209.0" font-size="6.45" fill="{BODY}">Polyhedra</text>')

    # Intersection Planes (upper-right)
    add(f'      <path d="{qcurve((186, 188), (171, 186), (156, 192))}" fill="none" stroke="{PLANE_STROKE}" stroke-width="0.72" marker-end="url(#arr_slate)"/>')
    add(f'      <text x="188.5" y="186.0" font-size="6.45" fill="{BODY}">Intersection</text>')
    add(f'      <text x="188.5" y="194.0" font-size="6.45" fill="{BODY}">Planes</text>')

    # Duplicate Block Ambiguity (lower-right) -> red hatched core around (130, 224)
    add(f'      <path d="{qcurve((175, 240), (156, 238), (133, 226))}" fill="none" stroke="{RED_DARK}" stroke-width="0.92" marker-end="url(#arr_red)"/>')
    add(f'      <text x="177.5" y="238.5" font-size="7.1" font-weight="bold" fill="{RED_DARK}">Duplicate Block</text>')
    add(f'      <text x="177.5" y="247.0" font-size="7.1" font-weight="bold" fill="{RED_DARK}">Ambiguity</text>')
    add(f'      <text x="177.5" y="255.8" font-size="6.0" fill="{BODY}">Overlapping volumes &amp;</text>')
    add(f'      <text x="177.5" y="263.4" font-size="6.0" fill="{BODY}">indeterminate boundaries</text>')
    add('    </g>')

    # --- Panel (d): Toroidal Genus Shift (g ≥ 1) — Arched Tunnel ≅ Torus ---
    # Composite tile placed at x=[265, 459], y=[176.5, 254.3]
    add('    <g id="labels_d">')
    add(f'      <text x="266" y="164.5" font-size="8.1" font-weight="bold" fill="{NAVY}">(d) Toroidal Genus Shift (g ≥ 1)</text>')

    # Center topological equivalence symbol ≅ between tunnel block & torus
    add(f'      <text x="366.2" y="218.5" text-anchor="middle" font-size="14.5" font-weight="bold" fill="{RED_DARK}">≅</text>')

    # Crisp captions under each object
    add(f'      <text x="311.5" y="261.2" text-anchor="middle" font-size="6.45" font-weight="bold" fill="{BODY}">Through-Tunnel Block</text>')
    add(f'      <text x="415.5" y="261.2" text-anchor="middle" font-size="6.45" font-weight="bold" fill="{BODY}">Torus (g = 1)</text>')

    # Bottom summary equation
    add(f'      <text x="362.0" y="273.0" text-anchor="middle" font-size="6.75" font-weight="bold" fill="{RED_DARK}">Genus Shift (g = 1):   V − E + F − H = 2(1 − g) = 0</text>')
    add('    </g>')

    add('  </g>')
    add('</svg>')
    return "\n".join(lines) + "\n"


def main() -> None:
    b64 = clean_and_encode_jpeg(SRC_JPG, SRC_D_JPG)
    svg_text = build_svg(b64)
    ET.fromstring(svg_text)
    SVG_OUT.parent.mkdir(parents=True, exist_ok=True)
    SVG_OUT.write_text(svg_text, encoding="utf-8")
    print(f"Wrote {SVG_OUT} ({SVG_OUT.stat().st_size / 1024:.1f} KB), valid XML, self-contained 2-layer hybrid SVG.")


if __name__ == "__main__":
    main()
