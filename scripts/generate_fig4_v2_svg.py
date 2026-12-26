"""Generate Figure 4 v2 pure vector SVG: Deterministic Tracing & Edge Cancellation.

Affinity-editable SVG standard:
- Width = 465.84pt (6.47 in 1:1 print width)
- Font = Arial, Helvetica, sans-serif
- Zero <pattern> tags, zero raw Unicode subscripts
"""

from pathlib import Path
import xml.etree.ElementTree as ET

OUT_SVG = Path(
    "/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/"
    "05. FinJointDFN/typst/images/fig4_deterministic_tracing_edge_cancellation_v2.svg"
)

W = 465.84
H = 296.0
FONT = "Arial, Helvetica, sans-serif"

NAVY = "#111827"
BODY = "#1F2937"
MUTED = "#4B5563"
FRAME_STROKE = "#2B3E50"
PANEL_HDR_FILL = "#E4EDF7"
STAGE_FILL = "#EBF2FA"
STAGE_STROKE = "#334E68"
SUB_FILL = "#F7F9FC"
SUB_STROKE = "#7B8B9E"
FOOTER_FILL = "#F8FAFC"

BLUE_FILL = "#F3F8FE"
BLUE_TINT = "#DCEAF9"
BLUE_STROKE = "#2B6CB0"
BLUE_DARK = "#1E4E8C"

TEAL_FILL = "#F0FAFA"
TEAL_TINT = "#DCF2F2"
TEAL_STROKE = "#1B8A8A"
TEAL_DARK = "#0F766E"

RED_FILL = "#FEF2F2"
RED_TINT = "#FEE2E2"
RED_STROKE = "#DC2626"
RED_DARK = "#991B1B"

GREEN_FILL = "#ECFDF5"
GREEN_TINT = "#DCFCE7"
GREEN_STROKE = "#2F855A"
GREEN_DARK = "#166534"


def tspan_sub(base: str, sub: str, tail: str = "", sub_size: float = 5.0) -> str:
    res = f'{base}<tspan dy="1.3" font-size="{sub_size}">{sub}</tspan>'
    if tail:
        if tail.startswith(" "):
            res += f'<tspan dy="-1.3" dx="1.6">{tail.lstrip()}</tspan>'
        else:
            res += f'<tspan dy="-1.3">{tail}</tspan>'
    return res


def build_svg() -> str:
    p = []
    p.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}pt" height="{H:.2f}pt" '
        f'viewBox="0 0 {W:.2f} {H:.2f}">'
    )
    p.append("<defs>")
    for name, color in [
        ("navy", NAVY),
        ("blue", BLUE_STROKE),
        ("teal", TEAL_STROKE),
        ("green", GREEN_STROKE),
        ("red", RED_STROKE),
        ("muted", MUTED),
    ]:
        p.append(
            f'<marker id="arr-{name}" viewBox="0 0 10 10" refX="8" refY="5" '
            f'markerWidth="5.5" markerHeight="5.5" orient="auto-start-reverse">'
            f'<path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{color}"/></marker>'
        )
    p.append("</defs>")

    # White background
    p.append(f'<rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>')

    # =========================================================================
    # PANEL (a): x=2..231 (w=229), y=2..294 (h=292) — sharp outer corners
    # =========================================================================
    ax, aw = 2.0, 229.0
    p.append(
        f'<rect x="{ax}" y="2" width="{aw}" height="292" '
        f'fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<rect x="{ax}" y="2" width="{aw}" height="20" '
        f'fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{ax+8}" y="15" font-family="{FONT}" font-size="8.4" font-weight="700" fill="{NAVY}">'
        f'(a) Deterministic 2D/3D Topological Tracing</text>'
    )

    # --- Sub-block (1): 2D Minimal CCW Face Loop ---
    s1x, s1y, s1w, s1h = 9.0, 28.0, 215.0, 126.0
    p.append(
        f'<rect x="{s1x}" y="{s1y}" width="{s1w}" height="{s1h}" rx="3" '
        f'fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.8"/>'
    )
    p.append(
        f'<text x="{s1x+7}" y="{s1y+12}" font-family="{FONT}" font-size="7.8" font-weight="700" fill="{BLUE_DARK}">'
        f'(1) 2D Minimal CCW Face Loop</text>'
    )

    # Diagram inside Sub-block (1): Vertex v at (96, 86)
    vx, vy = 96.0, 88.0
    # Shaded CCW polygon face between e1 (incoming from left) and e2 (outgoing up-right)
    # Wait: incoming edge e1 from (34, 96) -> v(96, 88), outgoing e2 -> (148, 52), then to (92, 44) -> (34, 96)
    p.append(
        f'<polygon points="36,96 {vx},{vy} 148,52 92,44" '
        f'fill="{BLUE_TINT}" fill-opacity="0.7" stroke="none"/>'
    )
    p.append(
        f'<text x="72" y="52" font-family="{FONT}" font-size="6.8" font-weight="700" '
        f'fill="{BLUE_DARK}" text-anchor="middle">2D Face Loop</text>'
    )
    p.append(
        f'<text x="72" y="60" font-family="{FONT}" font-size="6.2" font-weight="600" '
        f'fill="{BLUE_STROKE}" text-anchor="middle">(CCW, left side)</text>'
    )

    # Edges around vertex v: e1 (incoming left), e2 (up-right), e3 (down-right), e4 (down-left)
    # e1: incoming to v
    p.append(
        f'<line x1="34" y1="96" x2="{vx-4}" y2="{vy+0.5}" stroke="{BLUE_STROKE}" stroke-width="1.5" '
        f'marker-end="url(#arr-blue)"/>'
    )
    p.append(
        f'<text x="48" y="106" font-family="{FONT}" font-size="7.3" font-weight="700" fill="{BLUE_DARK}">'
        f'{tspan_sub("e", "1", " (in)")}</text>'
    )
    # e2: minimal CCW turn outgoing
    p.append(
        f'<line x1="{vx}" y1="{vy}" x2="148" y2="52" stroke="{GREEN_STROKE}" stroke-width="1.6" '
        f'marker-end="url(#arr-green)"/>'
    )
    p.append(
        f'<text x="151" y="53" font-family="{FONT}" font-size="7.3" font-weight="700" fill="{GREEN_DARK}">'
        f'{tspan_sub("e", "2", " (next)")}</text>'
    )
    # e3: alternative branch down-right
    p.append(
        f'<line x1="{vx}" y1="{vy}" x2="156" y2="108" stroke="{MUTED}" stroke-width="1.1" '
        f'stroke-dasharray="3,2" marker-end="url(#arr-muted)"/>'
    )
    p.append(
        f'<text x="160" y="111" font-family="{FONT}" font-size="7.3" font-weight="600" fill="{MUTED}">'
        f'{tspan_sub("e", "3")}</text>'
    )
    # e4: alternative branch down-left
    p.append(
        f'<line x1="{vx}" y1="{vy}" x2="88" y2="130" stroke="{MUTED}" stroke-width="1.1" '
        f'stroke-dasharray="3,2" marker-end="url(#arr-muted)"/>'
    )
    p.append(
        f'<text x="93" y="131" font-family="{FONT}" font-size="7.3" font-weight="600" fill="{MUTED}">'
        f'{tspan_sub("e", "4")}</text>'
    )

    # Minimal CW turn angle arc theta_min from reverse of e1 (-e1) toward e2
    p.append(
        f'<path d="M {vx-17} {vy+2.2} A 17 17 0 0 1 {vx+14} {vy-9.7}" '
        f'fill="none" stroke="{GREEN_STROKE}" stroke-width="1.3" marker-end="url(#arr-green)"/>'
    )
    p.append(
        f'<text x="{vx-24}" y="{vy+10.5}" font-family="{FONT}" font-size="6.0" font-weight="600" fill="{BLUE_DARK}" text-anchor="middle">'
        f'{tspan_sub("−e", "1", "", 4.5)}</text>'
    )
    p.append(
        f'<text x="{vx-3}" y="{vy-9.0}" font-family="{FONT}" font-size="6.4" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">'
        f'{tspan_sub("θ", "min", "", 4.6)}</text>'
    )

    # Vertex v dot & non-overlapping label placed cleanly between e3 and e4
    p.append(f'<circle cx="{vx}" cy="{vy}" r="2.8" fill="{NAVY}"/>')
    p.append(
        f'<text x="{vx+1.5}" y="{vy+12.5}" font-family="{FONT}" font-size="7.3" font-weight="700" fill="{NAVY}" text-anchor="start">v</text>'
    )

    # Rule note on right of (1)
    p.append(
        f'<rect x="122" y="121" width="96" height="27" rx="2.5" fill="#FFFFFF" stroke="{SUB_STROKE}" stroke-width="0.6"/>'
    )
    p.append(
        f'<text x="170" y="131" font-family="{FONT}" font-size="6.1" font-weight="600" fill="{BODY}" text-anchor="middle">'
        f'{tspan_sub("Min CW angle θ", "min", " from −e", 4.6)}{tspan_sub("", "1", "", 4.6)}</text>'
    )
    p.append(
        f'<text x="170" y="141" font-family="{FONT}" font-size="6.1" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">'
        f'(sharpest left turn → CCW loop)</text>'
    )

    # --- Sub-block (2): 3D Right-Turn Dihedral Shell Stitching ---
    s2x, s2y, s2w, s2h = 9.0, 160.0, 215.0, 127.0
    p.append(
        f'<rect x="{s2x}" y="{s2y}" width="{s2w}" height="{s2h}" rx="3" '
        f'fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.8"/>'
    )
    p.append(
        f'<text x="{s2x+7}" y="{s2y+12}" font-family="{FONT}" font-size="7.8" font-weight="700" fill="{TEAL_DARK}">'
        f'(2) 3D Right-Turn Dihedral Shell Stitching</text>'
    )

    # 3D faces: Face A (left, blue) and Face B (right, teal) meeting along shared edge (114,188)->(106,246)
    ex1, ey1 = 114.0, 186.0
    ex2, ey2 = 104.0, 244.0
    # Face A polygon
    p.append(
        f'<polygon points="36,196 {ex1},{ey1} {ex2},{ey2} 28,236" '
        f'fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="1.2"/>'
    )
    p.append(
        f'<text x="68" y="218" font-family="{FONT}" font-size="7.5" font-weight="700" fill="{BLUE_DARK}" text-anchor="middle">Face A</text>'
    )
    # Face B polygon
    p.append(
        f'<polygon points="{ex1},{ey1} 194,198 186,248 {ex2},{ey2}" '
        f'fill="{TEAL_TINT}" stroke="{TEAL_STROKE}" stroke-width="1.2"/>'
    )
    p.append(
        f'<text x="150" y="222" font-family="{FONT}" font-size="7.5" font-weight="700" fill="{TEAL_DARK}" text-anchor="middle">Face B</text>'
    )

    # Shared edge dual half-edges
    p.append(
        f'<line x1="{ex1-1.5}" y1="{ey1+4}" x2="{ex2-1.5}" y2="{ey2-4}" '
        f'stroke="{BLUE_DARK}" stroke-width="1.4" marker-end="url(#arr-blue)"/>'
    )
    p.append(
        f'<line x1="{ex2+1.8}" y1="{ey2-4}" x2="{ex1+1.8}" y2="{ey1+4}" '
        f'stroke="{TEAL_DARK}" stroke-width="1.4" marker-end="url(#arr-teal)"/>'
    )
    p.append(
        f'<text x="93" y="205" font-family="{FONT}" font-size="6.5" font-weight="700" fill="{BLUE_DARK}">+e</text>'
    )
    p.append(
        f'<text x="122" y="205" font-family="{FONT}" font-size="6.5" font-weight="700" fill="{TEAL_DARK}">-e</text>'
    )
    p.append(
        f'<text x="110" y="255" font-family="{FONT}" font-size="6.8" font-weight="700" fill="{NAVY}" text-anchor="middle">'
        f'{tspan_sub("e", "shared")}</text>'
    )

    # Dihedral arc phi_min across shared edge
    p.append(
        f'<path d="M 88 228 Q 108 238 130 230" fill="none" stroke="{RED_STROKE}" stroke-width="1.3" '
        f'marker-end="url(#arr-red)"/>'
    )
    p.append(
        f'<text x="123" y="226" font-family="{FONT}" font-size="6.8" font-weight="700" fill="{RED_DARK}" text-anchor="middle">'
        f'{tspan_sub("φ", "min")}</text>'
    )

    # Pinch-aware note bar at bottom of (2)
    p.append(
        f'<rect x="15" y="261" width="203" height="20" rx="2.5" fill="#FFFFFF" stroke="{TEAL_STROKE}" stroke-width="0.7"/>'
    )
    p.append(
        f'<text x="116.5" y="273.5" font-family="{FONT}" font-size="6.5" font-weight="600" fill="{BODY}" text-anchor="middle">'
        f'Pinch edges (≥2 pairs) split by 1:1 min-angle pairing</text>'
    )

    # =========================================================================
    # PANEL (b): x=235..464 (w=229), y=2..294 (h=292) — sharp outer corners
    # =========================================================================
    bx, bw = 235.0, 229.0
    p.append(
        f'<rect x="{bx}" y="2" width="{bw}" height="292" '
        f'fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<rect x="{bx}" y="2" width="{bw}" height="20" '
        f'fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{bx+8}" y="15" font-family="{FONT}" font-size="8.4" font-weight="700" fill="{NAVY}">'
        f'(b) Half-Edge Cancellation (O(1) Parity Audit)</text>'
    )

    # Top adjacent hexagons Face A and Face B meeting at shared vertical edge x=349.5
    mx = bx + bw / 2.0  # 349.5
    # Face A hexagon (left of mx)
    p.append(
        f'<polygon points="{mx-4},42 {mx-4},92 {mx-34},104 {mx-62},80 {mx-62},54 {mx-34},30" '
        f'fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="1.2"/>'
    )
    p.append(
        f'<text x="{mx-35}" y="69" font-family="{FONT}" font-size="7.5" font-weight="700" fill="{BLUE_DARK}" text-anchor="middle">Face A</text>'
    )
    # Face B hexagon (right of mx)
    p.append(
        f'<polygon points="{mx+4},42 {mx+34},30 {mx+62},54 {mx+62},80 {mx+34},104 {mx+4},92" '
        f'fill="{TEAL_TINT}" stroke="{TEAL_STROKE}" stroke-width="1.2"/>'
    )
    p.append(
        f'<text x="{mx+35}" y="69" font-family="{FONT}" font-size="7.5" font-weight="700" fill="{TEAL_DARK}" text-anchor="middle">Face B</text>'
    )

    # Opposite half-edges on shared seam (both faces CCW: Face A right edge UP, Face B left edge DOWN)
    p.append(
        f'<line x1="{mx-4}" y1="88" x2="{mx-4}" y2="46" stroke="{BLUE_DARK}" stroke-width="1.5" marker-end="url(#arr-blue)"/>'
    )
    p.append(
        f'<line x1="{mx+4}" y1="46" x2="{mx+4}" y2="88" stroke="{TEAL_DARK}" stroke-width="1.5" marker-end="url(#arr-teal)"/>'
    )
    p.append(
        f'<text x="{mx-10}" y="113" font-family="{FONT}" font-size="6.6" font-weight="700" fill="{BLUE_DARK}" text-anchor="end">'
        f'{tspan_sub("e", "ij", " (+1)")}</text>'
    )
    p.append(
        f'<text x="{mx+10}" y="113" font-family="{FONT}" font-size="6.6" font-weight="700" fill="{TEAL_DARK}" text-anchor="start">'
        f'{tspan_sub("e", "ji", " (-1)")}</text>'
    )

    # Dashed guide arrows down into Edge Cancellation Bucket
    p.append(
        f'<line x1="{mx-12}" y1="116" x2="{mx-12}" y2="132" stroke="{BLUE_STROKE}" stroke-width="1.0" '
        f'stroke-dasharray="2.5,2" marker-end="url(#arr-blue)"/>'
    )
    p.append(
        f'<line x1="{mx+12}" y1="116" x2="{mx+12}" y2="132" stroke="{TEAL_STROKE}" stroke-width="1.0" '
        f'stroke-dasharray="2.5,2" marker-end="url(#arr-teal)"/>'
    )

    # Edge Cancellation Bucket container
    bkx, bky, bkw, bkh = bx + 10.0, 134.0, bw - 20.0, 86.0
    p.append(
        f'<rect x="{bkx}" y="{bky}" width="{bkw}" height="{bkh}" rx="3.5" '
        f'fill="{SUB_FILL}" stroke="{STAGE_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<rect x="{bkx}" y="{bky}" width="{bkw}" height="17" rx="3.5" '
        f'fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.8"/>'
    )
    p.append(
        f'<text x="{mx}" y="{bky+11.5}" font-family="{FONT}" font-size="7.5" font-weight="700" fill="{NAVY}" text-anchor="middle">'
        f'Edge Cancellation Bucket</text>'
    )

    # 3 exact cancellation rows
    rows = [
        ("e", "ij", " (+1)", "e", "ji", " (-1)"),
        ("e", "jk", " (+1)", "e", "kj", " (-1)"),
        ("e", "kl", " (+1)", "e", "lk", " (-1)"),
    ]
    for idx, (b1, s1, t1, b2, s2, t2) in enumerate(rows):
        ry = bky + 23.0 + idx * 15.0
        p.append(
            f'<rect x="{bkx+8}" y="{ry}" width="{bkw-16}" height="12.5" rx="2" '
            f'fill="#FFFFFF" stroke="#CBD5E1" stroke-width="0.6"/>'
        )
        p.append(
            f'<text x="{mx}" y="{ry+8.8}" font-family="{FONT}" font-size="6.8" font-weight="600" fill="{BODY}" text-anchor="middle">'
            f'{tspan_sub(b1, s1, t1)}  +  {tspan_sub(b2, s2, t2)}  =  <tspan font-weight="700" fill="{GREEN_DARK}">0</tspan></text>'
        )

    p.append(
        f'<text x="{mx}" y="{bky+78.5}" font-family="{FONT}" font-size="6.3" font-weight="600" fill="{MUTED}" text-anchor="middle">'
        f'Pinch edge: +2 / -2 → 0 (balanced multiplicity)</text>'
    )

    # Lower empty tray + green status badge
    trx, try_, trw, trh = bx + 10.0, 227.0, bw - 20.0, 32.0
    p.append(
        f'<rect x="{trx}" y="{try_}" width="{trw}" height="{trh}" rx="3" '
        f'fill="{GREEN_FILL}" stroke="{GREEN_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{trx+8}" y="{try_+12.5}" font-family="{FONT}" font-size="6.7" font-weight="600" fill="{BODY}">'
        f'Remaining Unpaired Edges: ∅</text>'
    )
    # Green pill badge
    p.append(
        f'<rect x="{trx+8}" y="{try_+16.5}" width="{trw-16}" height="12" rx="2.5" '
        f'fill="{GREEN_STROKE}"/>'
    )
    p.append(
        f'<text x="{mx}" y="{try_+24.8}" font-family="{FONT}" font-size="7.0" font-weight="700" fill="#FFFFFF" text-anchor="middle">'
        f'bucket.is_empty() == True</text>'
    )

    # Guarantee footer inside Panel (b)
    ftx, fty, ftw, fth = bx + 10.0, 264.0, bw - 20.0, 24.0
    p.append(
        f'<rect x="{ftx}" y="{fty}" width="{ftw}" height="{fth}" rx="2.5" '
        f'fill="{FOOTER_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>'
    )
    p.append(
        f'<text x="{mx}" y="{fty+10}" font-family="{FONT}" font-size="6.4" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">'
        f'Guaranteed Watertight Shell</text>'
    )
    p.append(
        f'<text x="{mx}" y="{fty+19}" font-family="{FONT}" font-size="6.0" font-weight="500" fill="{MUTED}" text-anchor="middle">'
        f'Zero Open Boundaries &amp; Consistent Outward Orientation</text>'
    )

    p.append("</svg>")
    return "\n".join(p)


def main() -> None:
    svg = build_svg()
    assert "<pattern" not in svg.lower(), "SVG must not contain <pattern> tags"
    assert not any(c in svg for c in "₀₁₂₃₄₅₆₇₈₉"), "SVG must not contain raw Unicode subscripts"
    ET.fromstring(svg)
    OUT_SVG.parent.mkdir(parents=True, exist_ok=True)
    OUT_SVG.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUT_SVG}")


if __name__ == "__main__":
    main()
