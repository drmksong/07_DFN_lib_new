"""Generate Figure 1 v2 as a pure, Affinity-editable vector SVG unified with Figure 3's visual style."""

from __future__ import annotations

from pathlib import Path
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[1]
SVG_OUT = REPO / "05. FinJointDFN" / "typst" / "images" / "fig1_system_architecture_v2.svg"

FONT = "Arial, Helvetica, sans-serif"
W = 465.84
H = 320.0

# Palette unified with fig3_brep_topological_hierarchy.png
NAVY = "#111827"
BODY = "#1F2937"
MUTED = "#4B5563"
FRAME_STROKE = "#2B3E50"
PANEL_HDR_FILL = "#E4EDF7"
STAGE_FILL = "#EBF2FA"
STAGE_STROKE = "#334E68"
SUB_FILL = "#F7F9FC"
SUB_STROKE = "#7B8B9E"

M2_FILL = "#F3F8FE"
M2_STROKE = "#3D70B2"
M2_DARK = "#1E4E8C"
M2_TAG_FILL = "#E5EFFC"
M2_TAG_STROKE = "#8DB3E2"

M1_FILL = "#F0FAFA"
M1_STROKE = "#1B8A8A"
M1_DARK = "#126363"
M1_TAG_FILL = "#E0F2F2"
M1_TAG_STROKE = "#76BDBD"

ARROW_BLUE_FILL = "#4A7EC7"
ARROW_BLUE_STROKE = "#244675"
ARROW_GREEN_FILL = "#2F855A"
ARROW_GREEN_STROKE = "#1C593B"

FOOTER_FILL = "#F8FAFC"


def esc(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def down_arrow(cx: float, y1: float, y2: float, shaft_w: float = 6.6, head_w: float = 14.0,
               head_h: float = 5.4, fill: str = ARROW_BLUE_FILL, stroke: str = ARROW_BLUE_STROKE) -> str:
    hw = shaft_w / 2.0
    hhw = head_w / 2.0
    ym = y2 - head_h
    pts = [
        (cx - hw, y1),
        (cx + hw, y1),
        (cx + hw, ym),
        (cx + hhw, ym),
        (cx, y2),
        (cx - hhw, ym),
        (cx - hw, ym),
    ]
    pstr = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    return f'<polygon points="{pstr}" fill="{fill}" stroke="{stroke}" stroke-width="0.75" stroke-linejoin="round"/>'


def right_arrow(x1: float, x2: float, cy: float, shaft_h: float = 6.4, head_h: float = 13.6,
                head_w: float = 5.4, fill: str = ARROW_BLUE_FILL, stroke: str = ARROW_BLUE_STROKE) -> str:
    hh = shaft_h / 2.0
    hhh = head_h / 2.0
    xm = x2 - head_w
    pts = [
        (x1, cy - hh),
        (xm, cy - hh),
        (xm, cy - hhh),
        (x2, cy),
        (xm, cy + hhh),
        (xm, cy + hh),
        (x1, cy + hh),
    ]
    pstr = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    return f'<polygon points="{pstr}" fill="{fill}" stroke="{stroke}" stroke-width="0.75" stroke-linejoin="round"/>'


def tspan_sub(base: str, sub: str, size_sub: float = 5.0, dy: float = 1.4) -> str:
    return (
        f'{esc(base)}<tspan dy="{dy:.2f}" font-size="{size_sub:.2f}">{esc(sub)}</tspan>'
        f'<tspan dy="{-dy:.2f}">' + '</tspan>'
    )


def build_svg() -> str:
    lines: list[str] = []
    add = lines.append

    add(f'<?xml version="1.0" encoding="UTF-8"?>')
    add(
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{W:.2f}pt" height="{H:.2f}pt" viewBox="0 0 {W:.2f} {H:.2f}" '
        f'font-family="{FONT}">'
    )
    add(f'  <rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>')

    # --- Main Title ---
    add('  <g id="title">')
    add(
        f'    <text x="{W/2:.2f}" y="14.2" text-anchor="middle" '
        f'font-size="10.2" font-weight="bold" fill="{NAVY}">'
        f'Figure 1: Overall System Architecture &amp; Dual-Method Verification Pipeline</text>'
    )
    add('  </g>')

    # =========================================================================
    # PANEL (a): Dual-Path Block Reconstruction
    # =========================================================================
    pa_x, pa_y, pa_w, pa_h = 4.0, 22.0, 244.0, 294.0
    add('  <g id="panel_a">')
    add(f'    <rect x="{pa_x}" y="{pa_y}" width="{pa_w}" height="{pa_h}" fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(f'    <rect x="{pa_x}" y="{pa_y}" width="{pa_w}" height="19" fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(
        f'    <text x="{pa_x + pa_w/2:.2f}" y="34.5" text-anchor="middle" '
        f'font-size="8.4" font-weight="bold" fill="{NAVY}">Panel (a) Dual-Path Block Reconstruction</text>'
    )

    # Box 1: Input & Policy-Controlled Normalization
    add('    <g id="stage1_input">')
    add(f'      <rect x="10" y="47" width="232" height="55" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="126" y="57.2" text-anchor="middle" font-size="7.7" font-weight="bold" fill="{NAVY}">1. Input &amp; Policy-Controlled Normalization</text>')

    # Left sub-box: Geometry Input
    add(f'      <rect x="15" y="62.5" width="108" height="34" rx="4" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    add(f'      <circle cx="24" cy="71.3" r="2.6" fill="{ARROW_BLUE_FILL}" stroke="{ARROW_BLUE_STROKE}" stroke-width="0.5"/>')
    add(f'      <text x="30" y="73.5" font-size="7.1" font-weight="bold" fill="{NAVY}">Geometry Input</text>')
    add(f'      <text x="21" y="83.6" font-size="6.6" fill="{BODY}">Domain Ω &amp; finite planar</text>')
    add(f'      <text x="21" y="92.0" font-size="6.6" fill="{BODY}">polygonal fractures J</text>')

    # Right sub-box: Normalization Policy
    add(f'      <rect x="129" y="62.5" width="108" height="34" rx="4" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    add(f'      <circle cx="138" cy="71.3" r="2.6" fill="{M1_STROKE}" stroke="{M1_DARK}" stroke-width="0.5"/>')
    add(f'      <text x="144" y="73.5" font-size="7.1" font-weight="bold" fill="{NAVY}">Normalization Policy</text>')
    add(f'      <text x="135" y="83.6" font-size="6.6" fill="{BODY}">Zero snapping (default)</text>')
    add(f'      <text x="135" y="92.0" font-size="6.6" fill="{BODY}">Opt-in repair &amp; origin shift</text>')
    add('    </g>')

    # Arrow 1 -> 2
    add('    ' + down_arrow(126.0, 102.8, 113.2))

    # Box 2: Dual Independent Reconstruction
    add('    <g id="stage2_dual">')
    add(f'      <rect x="10" y="114" width="232" height="124" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="126" y="124.2" text-anchor="middle" font-size="7.1" font-weight="bold" fill="{NAVY}">2. Reconstruction (BRep Primary; BSP&amp;Merge Oracle)</text>')

    # Left sub-card: BRep (Primary)
    add(f'      <rect x="15" y="129.5" width="105" height="102.5" rx="4" fill="{M2_FILL}" stroke="{M2_STROKE}" stroke-width="0.9"/>')
    add(f'      <rect x="15" y="129.5" width="105" height="23.5" rx="4" fill="#DCE9FA" stroke="{M2_STROKE}" stroke-width="0.9"/>')
    add(f'      <rect x="15" y="148" width="105" height="5" fill="#DCE9FA"/>')
    add(f'      <line x1="15" y1="153" x2="120" y2="153" stroke="{M2_STROKE}" stroke-width="0.7"/>')
    add(f'      <text x="67.5" y="140.0" text-anchor="middle" font-size="7.3" font-weight="bold" fill="{M2_DARK}">BRep (Primary)</text>')
    add(f'      <text x="67.5" y="149.2" text-anchor="middle" font-size="6.4" font-style="italic" fill="{M2_STROKE}">Bottom-Up B-Rep Tracing</text>')

    m2_bullets = [
        ("• 2D projection & CCW faces", 20.5),
        ("• 3D right-turn stitching", 20.5),
        ("• Pinch/slit multi-pair split", 20.5),
        ("• Multi-shell grouping &", 20.5),
        ("dead-end edge masking", 25.0),
    ]
    y_b = 165.0
    for line, lx in m2_bullets:
        add(f'      <text x="{lx:.1f}" y="{y_b:.1f}" font-size="6.55" fill="{BODY}">{esc(line)}</text>')
        y_b += 9.8

    add(f'      <rect x="19.5" y="213.5" width="96" height="14" rx="2.5" fill="{M2_TAG_FILL}" stroke="{M2_TAG_STROKE}" stroke-width="0.65"/>')
    add(f'      <text x="67.5" y="222.8" text-anchor="middle" font-size="6.15" font-weight="bold" fill="{M2_DARK}">Risk: open shell / trace loss</text>')

    # Right sub-card: BSP&Merge (Optional Oracle)
    add(f'      <rect x="132" y="129.5" width="105" height="102.5" rx="4" fill="{M1_FILL}" stroke="{M1_STROKE}" stroke-width="0.9" stroke-dasharray="3.5,2"/>')
    add(f'      <rect x="132" y="129.5" width="105" height="23.5" rx="4" fill="#D5EFEF" stroke="{M1_STROKE}" stroke-width="0.9" stroke-dasharray="3.5,2"/>')
    add(f'      <rect x="132" y="148" width="105" height="5" fill="#D5EFEF"/>')
    add(f'      <line x1="132" y1="153" x2="237" y2="153" stroke="{M1_STROKE}" stroke-width="0.7" stroke-dasharray="3,2"/>')
    add(f'      <text x="184.5" y="140.0" text-anchor="middle" font-size="6.85" font-weight="bold" fill="{M1_DARK}">BSP&amp;Merge (Oracle)</text>')
    add(f'      <text x="184.5" y="149.2" text-anchor="middle" font-size="6.1" font-style="italic" fill="{M1_STROKE}">Top-Down BSP + Cell Merge</text>')

    m1_bullets = [
        ("• Supporting-plane BSP", 137.5),
        ("• Exact convex cell split", 137.5),
        ("• Coplanar finite-extent", 137.5),
        ("coverage & cell merge", 142.0),
        ("• Independent data structure", 137.5),
    ]
    y_b = 165.0
    for line, lx in m1_bullets:
        add(f'      <text x="{lx:.1f}" y="{y_b:.1f}" font-size="6.55" fill="{BODY}">{esc(line)}</text>')
        y_b += 9.8

    add(f'      <rect x="136.5" y="213.5" width="96" height="14" rx="2.5" fill="{M1_TAG_FILL}" stroke="{M1_TAG_STROKE}" stroke-width="0.65"/>')
    add(f'      <text x="184.5" y="222.8" text-anchor="middle" font-size="6.15" font-weight="bold" fill="{M1_DARK}">Risk: over- / under-merge</text>')

    # Orthogonal failure-mode ↔ badge between cards
    add(f'      <circle cx="126" cy="182" r="7.2" fill="#FFFFFF" stroke="{STAGE_STROKE}" stroke-width="0.8"/>')
    add(f'      <text x="126" y="184.4" text-anchor="middle" font-size="8.0" font-weight="bold" fill="{STAGE_STROKE}">↔</text>')
    add('    </g>')

    # Arrow 2 -> 3
    add('    ' + down_arrow(126.0, 238.8, 249.2))

    # Box 3: Optional Cross-Check (Fig. 3 style bottom summary box)
    add('    <g id="stage3_crosscheck">')
    add(f'      <rect x="10" y="250" width="232" height="60" rx="4" fill="{FOOTER_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.85" stroke-dasharray="3.5,2"/>')
    add(f'      <rect x="10" y="250" width="232" height="14.5" rx="4" fill="#E6EEF8" stroke="{STAGE_STROKE}" stroke-width="0.75" stroke-dasharray="3.5,2"/>')
    add(f'      <rect x="10" y="260.5" width="232" height="4" fill="#E6EEF8"/>')
    add(f'      <line x1="10" y1="264.5" x2="242" y2="264.5" stroke="{STAGE_STROKE}" stroke-width="0.6" stroke-dasharray="3,2"/>')
    add(
        f'      <text x="126" y="260.0" text-anchor="middle" font-size="6.9" font-weight="bold" fill="{M2_DARK}">'
        f'3. Optional Cross-Check (P<tspan dy="1.4" font-size="4.8">BRep</tspan><tspan dy="-1.4"> ↔ P</tspan>'
        f'<tspan dy="1.4" font-size="4.8">BSP</tspan><tspan dy="-1.4" dx="1.8">Parity)</tspan></text>'
    )
    add(
        f'      <text x="17" y="276.2" font-size="6.5" fill="{BODY}">'
        f'• 1:1 block bijection: |P<tspan dy="1.3" font-size="4.6">BRep</tspan><tspan dy="-1.3">| = |P</tspan>'
        f'<tspan dy="1.3" font-size="4.6">BSP</tspan><tspan dy="-1.3">|, volume, centroid, AABB</tspan></text>'
    )
    add(f'      <text x="17" y="287.2" font-size="6.65" fill="{BODY}">• Boundary-role area parity (exterior / joint / free face)</text>')
    add(f'      <text x="17" y="298.2" font-size="6.65" fill="{BODY}">• Orthogonal modes catch trace &amp; merge defects (e.g., k = 23)</text>')
    add('    </g>')
    add('  </g>')

    # Bridge arrow Panel (a) -> Panel (b)
    add('  <g id="bridge_arrow">')
    add('    ' + right_arrow(248.6, 261.2, 110.0, shaft_h=6.2, head_h=12.8, head_w=5.2))
    add('  </g>')

    # =========================================================================
    # PANEL (b): Verification & Engineering Outputs
    # =========================================================================
    pb_x, pb_y, pb_w, pb_h = 262.0, 22.0, 200.0, 294.0
    add('  <g id="panel_b">')
    add(f'    <rect x="{pb_x}" y="{pb_y}" width="{pb_w}" height="{pb_h}" fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(f'    <rect x="{pb_x}" y="{pb_y}" width="{pb_w}" height="19" fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(
        f'    <text x="{pb_x + pb_w/2:.2f}" y="34.5" text-anchor="middle" '
        f'font-size="8.4" font-weight="bold" fill="{NAVY}">Panel (b) Verification &amp; Engineering Outputs</text>'
    )

    # Box 4: Independent 4-Pillar Verification Gate
    add('    <g id="stage4_verification">')
    add(f'      <rect x="268" y="47" width="188" height="125" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="362" y="57.2" text-anchor="middle" font-size="7.7" font-weight="bold" fill="{NAVY}">4. Independent 4-Pillar Verification Gate</text>')

    pillars = [
        (273, 62.5, "P1: Input & Geometry (3)", "Finite polygons, frames,", "tolerance & scale bounds"),
        (364, 62.5, "P2: Topology & Closure (3)", "2-manifold, Euler (g ≥ 0),", "edge-cancellation bucket"),
        (273, 101.0, "P3: Block Validity (3)", "Watertight shells, positive", "volume, cavity containment"),
        (364, 101.0, "P4: Global Integrity (5)", "Zero overlap, no gaps,", "ΣV = V(Ω) + 1:1 bijection"),
    ]
    for px, py, ptitle, l1, l2 in pillars:
        add(f'      <rect x="{px}" y="{py}" width="87" height="34.5" rx="4" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
        add(f'      <text x="{px + 4.0}" y="{py + 10.5}" font-size="6.0" font-weight="bold" fill="{M2_DARK}">{esc(ptitle)}</text>')
        add(f'      <text x="{px + 4.0}" y="{py + 20.5}" font-size="6.15" fill="{BODY}">{esc(l1)}</text>')
        add(f'      <text x="{px + 4.0}" y="{py + 29.0}" font-size="6.15" fill="{BODY}">{esc(l2)}</text>')

    add(f'      <text x="362" y="144.6" text-anchor="middle" font-size="6.3" font-weight="bold" fill="{STAGE_STROKE}">14 Checks + Fault-Injection Audit → 4-Way Gate:</text>')

    pills = [
        (273.0, 39.0, "#E6F4EA", "#2F855A", "#1B5E3A", "SUCCESS"),
        (315.0, 26.0, "#FDECEC", "#C53030", "#9B2C2C", "FAIL"),
        (344.0, 47.0, "#FEF5E7", "#B7791F", "#8A530B", "UNCERTAIN"),
        (394.0, 57.0, "#EDF2F7", "#4A5568", "#2D3748", "UNSUPPORTED"),
    ]
    for qx, qw, qfill, qstroke, qtxt_col, qlabel in pills:
        add(f'      <rect x="{qx}" y="149.2" width="{qw}" height="16.5" rx="8.25" fill="{qfill}" stroke="{qstroke}" stroke-width="0.75"/>')
        add(f'      <text x="{qx + qw/2:.2f}" y="159.7" text-anchor="middle" font-size="5.95" font-weight="bold" fill="{qtxt_col}">{esc(qlabel)}</text>')
    add('    </g>')

    # Green approved arrow 4 -> 5
    add('    ' + down_arrow(362.0, 173.0, 186.0, fill=ARROW_GREEN_FILL, stroke=ARROW_GREEN_STROKE))
    add(f'    <text x="372.5" y="181.8" font-size="6.6" font-weight="bold" fill="#1B5E3A">Approved (SUCCESS)</text>')

    # Box 5: Post-Approval Engineering Pipeline
    add('    <g id="stage5_outputs">')
    add(f'      <rect x="268" y="187" width="188" height="93" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="362" y="197.2" text-anchor="middle" font-size="7.7" font-weight="bold" fill="{NAVY}">5. Post-Approval Engineering Pipeline</text>')

    out_rows = [
        (202.0, M1_STROKE, M1_DARK, "5a. Fracture Re-Embedding", "EmbeddedFracturePatch (area pres. = 1.0)"),
        (227.5, ARROW_BLUE_FILL, ARROW_BLUE_STROKE, "5b. OCCT Excavation & Lineage", "Concave carving, free faces, parent–child ID"),
        (253.0, "#334E68", "#1F2937", "5c. Solver Serialization (p4.v1)", "manifest (SHA-256), model.json, geometry.npz"),
    ]
    for ry, dfill, dstroke, rtitle, rdesc in out_rows:
        add(f'      <rect x="273" y="{ry}" width="178" height="22.5" rx="4" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
        add(f'      <circle cx="281.5" cy="{ry + 7.6}" r="2.5" fill="{dfill}" stroke="{dstroke}" stroke-width="0.5"/>')
        add(f'      <text x="287.5" y="{ry + 9.8}" font-size="6.85" font-weight="bold" fill="{NAVY}">{esc(rtitle)}</text>')
        add(f'      <text x="279.5" y="{ry + 18.6}" font-size="6.25" fill="{MUTED}">{esc(rdesc)}</text>')
    add('    </g>')

    # Bottom summary bar inside Panel (b)
    add('    <g id="panel_b_summary">')
    add(f'      <rect x="268" y="285" width="188" height="25" rx="4" fill="{FOOTER_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.8"/>')
    add(f'      <text x="362" y="295.2" text-anchor="middle" font-size="6.45" fill="{NAVY}"><tspan font-weight="bold">Guarantee:</tspan> Watertight, non-overlapping, domain-</text>')
    add(f'      <text x="362" y="304.4" text-anchor="middle" font-size="6.45" fill="{BODY}">complete blocks ready for discontinuum solvers.</text>')
    add('    </g>')
    add('  </g>')

    add('</svg>')
    return "\n".join(lines) + "\n"


def main() -> None:
    svg_text = build_svg()
    # Sanity checks: valid XML, zero <pattern> tags, zero raw Unicode subscripts
    root = ET.fromstring(svg_text)
    patterns = [el for el in root.iter() if el.tag.endswith("pattern")]
    assert len(patterns) == 0, f"Unexpected <pattern> elements: {len(patterns)}"
    for ch in "₀₁₂₃₄₅₆₇₈₉":
        assert ch not in svg_text, f"Raw Unicode subscript found: {ch!r}"

    SVG_OUT.parent.mkdir(parents=True, exist_ok=True)
    SVG_OUT.write_text(svg_text, encoding="utf-8")
    print(f"Wrote {SVG_OUT} ({SVG_OUT.stat().st_size} bytes), valid XML, 0 patterns, 0 raw subscripts.")


if __name__ == "__main__":
    main()
