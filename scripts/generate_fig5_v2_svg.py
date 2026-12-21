"""Generate Figure 5 v2 pure vector SVG: Policy-Controlled Self-Healing Workflow.

Affinity-editable SVG standard:
- Width = 465.84pt (6.47 in 1:1 print width)
- Font = Arial, Helvetica, sans-serif
- Zero <pattern> tags, zero raw Unicode subscripts
"""

from pathlib import Path
import xml.etree.ElementTree as ET

OUT_SVG = Path(
    "/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/"
    "05. FinJointDFN/typst/images/fig5_self_healing_engine_workflow_v2.svg"
)

W = 465.84
H = 274.0
FONT = "Arial, Helvetica, sans-serif"

NAVY = "#111827"
BODY = "#1F2937"
MUTED = "#4B5563"
FRAME_STROKE = "#2B3E50"
PANEL_HDR_FILL = "#E4EDF7"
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

PURPLE_OVERLAP = "#7E22CE"


def tspan_sub(base: str, sub: str, tail: str = "", sub_size: float = 5.0) -> str:
    res = f'{base}<tspan dy="1.3" font-size="{sub_size}">{sub}</tspan>'
    if tail:
        if tail.startswith(" "):
            res += f'<tspan dy="-1.3" dx="1.6">{tail.lstrip()}</tspan>'
        else:
            res += f'<tspan dy="-1.3">{tail}</tspan>'
    return res


def draw_panel_shell(p: list[str], x: float, y: float, w: float, h: float, title: str, subtitle: str) -> None:
    p.append(
        f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="4" '
        f'fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<path d="M {x+4:.2f} {y:.2f} H {x+w-4:.2f} Q {x+w:.2f} {y:.2f} {x+w:.2f} {y+4:.2f} '
        f'V {y+25:.2f} H {x:.2f} V {y+4:.2f} Q {x:.2f} {y:.2f} {x+4:.2f} {y:.2f} Z" '
        f'fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    cx = x + w / 2.0
    p.append(
        f'<text x="{cx:.2f}" y="{y+11.5:.2f}" font-family="{FONT}" font-size="8.0" font-weight="700" '
        f'fill="{NAVY}" text-anchor="middle">{title}</text>'
    )
    p.append(
        f'<text x="{cx:.2f}" y="{y+21.0:.2f}" font-family="{FONT}" font-size="6.0" font-weight="600" '
        f'fill="{BLUE_DARK}" text-anchor="middle">{subtitle}</text>'
    )


def draw_transition_pill(p: list[str], cx: float, y: float, label: str, fill: str, stroke: str) -> None:
    pw = 46.0
    p.append(
        f'<line x1="{cx:.2f}" y1="{y-4:.2f}" x2="{cx:.2f}" y2="{y+18:.2f}" '
        f'stroke="{stroke}" stroke-width="1.3" marker-end="url(#arr-{label.lower()})"/>'
    )
    p.append(
        f'<rect x="{cx-pw/2:.2f}" y="{y:.2f}" width="{pw}" height="12.5" rx="6" '
        f'fill="{fill}" stroke="{stroke}" stroke-width="0.9"/>'
    )
    p.append(
        f'<text x="{cx:.2f}" y="{y+8.4:.2f}" font-family="{FONT}" font-size="6.6" font-weight="700" '
        f'fill="#FFFFFF" text-anchor="middle">{label}</text>'
    )


def build_svg() -> str:
    p = []
    p.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}pt" height="{H:.2f}pt" '
        f'viewBox="0 0 {W:.2f} {H:.2f}">'
    )
    p.append("<defs>")
    for name, color in [
        ("ε-snap", BLUE_STROKE),
        ("mask", TEAL_STROKE),
        ("overlay", BLUE_STROKE),
    ]:
        p.append(
            f'<marker id="arr-{name}" viewBox="0 0 10 10" refX="8" refY="5" '
            f'markerWidth="5.0" markerHeight="5.0" orient="auto">'
            f'<path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{color}"/></marker>'
        )
    p.append("</defs>")

    p.append(f'<rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>')

    pw = 148.0
    gap = 6.92
    xs = [4.0, 4.0 + pw + gap, 4.0 + 2 * (pw + gap)]
    py, ph = 4.0, 214.0

    # =========================================================================
    # PANEL (a): Micro-Gap Snapping
    # =========================================================================
    ax = xs[0]
    acx = ax + pw / 2.0
    draw_panel_shell(p, ax, py, pw, ph, "(a) Micro-Gap Snapping", "OPT-IN: RECOMPUTE_SHARED_VERTEX")

    # BEFORE box
    bx, by, bw, bh = ax + 8.0, py + 32.0, pw - 16.0, 68.0
    p.append(f'<rect x="{bx:.2f}" y="{by:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="3" fill="{RED_FILL}" stroke="{RED_STROKE}" stroke-width="0.8"/>')
    p.append(f'<text x="{bx+5:.2f}" y="{by+9.5:.2f}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{RED_DARK}">BEFORE</text>')
    # Two meeting edges with gap
    p.append(f'<polygon points="{bx+20},{by+52} {bx+62},{by+22} {bx+62},{by+52}" fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="1.0"/>')
    p.append(f'<polygon points="{bx+70},{by+26} {bx+112},{by+52} {bx+70},{by+52}" fill="{TEAL_TINT}" stroke="{TEAL_STROKE}" stroke-width="1.0"/>')
    # Red dashed gap circle
    p.append(f'<circle cx="{bx+66}" cy="{by+24}" r="10.5" fill="none" stroke="{RED_STROKE}" stroke-width="1.1" stroke-dasharray="2.5,1.8"/>')
    p.append(f'<text x="{bx+95}" y="{by+17}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{RED_DARK}" text-anchor="middle">{tspan_sub("Gap Δx ≤ ε", "snap")}</text>')
    p.append(f'<text x="{acx:.2f}" y="{by+62.5}" font-family="{FONT}" font-size="6.3" font-weight="700" fill="{RED_DARK}" text-anchor="middle">V - E + F ≠ 2 (open)</text>')

    draw_transition_pill(p, acx, by + bh + 4.5, "ε-Snap", BLUE_STROKE, BLUE_STROKE)

    # AFTER box
    ay2 = by + bh + 23.0
    p.append(f'<rect x="{bx:.2f}" y="{ay2:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="3" fill="{GREEN_FILL}" stroke="{GREEN_STROKE}" stroke-width="0.8"/>')
    p.append(f'<text x="{bx+5:.2f}" y="{ay2+9.5:.2f}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{GREEN_DARK}">AFTER</text>')
    # Merged shared vertex
    p.append(f'<polygon points="{bx+20},{ay2+50} {bx+66},{ay2+21} {bx+66},{ay2+50}" fill="{BLUE_TINT}" stroke="{GREEN_STROKE}" stroke-width="1.1"/>')
    p.append(f'<polygon points="{bx+66},{ay2+21} {bx+112},{ay2+50} {bx+66},{ay2+50}" fill="{TEAL_TINT}" stroke="{GREEN_STROKE}" stroke-width="1.1"/>')
    p.append(f'<circle cx="{bx+66}" cy="{ay2+21}" r="2.7" fill="{GREEN_STROKE}"/>')
    p.append(f'<text x="{acx:.2f}" y="{ay2+62.5}" font-family="{FONT}" font-size="6.3" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">V - E + F = 2 (closed shell)</text>')

    # Footer caption inside panel
    p.append(f'<text x="{acx:.2f}" y="{py+ph-8.5}" font-family="{FONT}" font-size="6.3" font-weight="600" fill="{MUTED}" text-anchor="middle">Recomputes shared vertex within tolerance</text>')

    # =========================================================================
    # PANEL (b): Dangling Edge Masking
    # =========================================================================
    bx_p = xs[1]
    bcx = bx_p + pw / 2.0
    draw_panel_shell(p, bx_p, py, pw, ph, "(b) Dangling Edge Masking", "REGULARIZATION (NON-PENETRATING)")

    bx2 = bx_p + 8.0
    p.append(f'<rect x="{bx2:.2f}" y="{by:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="3" fill="{RED_FILL}" stroke="{RED_STROKE}" stroke-width="0.8"/>')
    p.append(f'<text x="{bx2+5:.2f}" y="{by+9.5:.2f}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{RED_DARK}">BEFORE</text>')
    # Closed block with protruding red dangling edge
    p.append(f'<rect x="{bx2+24}" y="{by+16}" width="84" height="36" rx="1.5" fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="1.1"/>')
    p.append(f'<line x1="{bx2+24}" y1="{by+34}" x2="{bx2+74}" y2="{by+34}" stroke="{RED_STROKE}" stroke-width="1.7"/>')
    p.append(f'<circle cx="{bx2+74}" cy="{by+34}" r="2.5" fill="{RED_STROKE}"/>')
    p.append(f'<text x="{bcx:.2f}" y="{by+62.5}" font-family="{FONT}" font-size="6.3" font-weight="700" fill="{RED_DARK}" text-anchor="middle">Dangling edge (t = 0 phantom cut)</text>')

    draw_transition_pill(p, bcx, by + bh + 4.5, "Mask", TEAL_STROKE, TEAL_STROKE)

    p.append(f'<rect x="{bx2:.2f}" y="{ay2:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="3" fill="{GREEN_FILL}" stroke="{GREEN_STROKE}" stroke-width="0.8"/>')
    p.append(f'<text x="{bx2+5:.2f}" y="{ay2+9.5:.2f}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{GREEN_DARK}">AFTER</text>')
    p.append(f'<rect x="{bx2+24}" y="{ay2+16}" width="84" height="36" rx="1.5" fill="{GREEN_TINT}" stroke="{GREEN_STROKE}" stroke-width="1.1"/>')
    p.append(f'<line x1="{bx2+24}" y1="{ay2+34}" x2="{bx2+74}" y2="{ay2+34}" stroke="{TEAL_STROKE}" stroke-width="1.4" stroke-dasharray="3.2,2"/>')
    p.append(f'<text x="{bx2+66}" y="{ay2+27}" font-family="{FONT}" font-size="5.9" font-weight="700" fill="{TEAL_DARK}" text-anchor="middle">EmbeddedFracturePatch</text>')
    p.append(f'<text x="{bcx:.2f}" y="{ay2+62.5}" font-family="{FONT}" font-size="6.3" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">Intact Rock Bridge Preserved</text>')

    p.append(f'<text x="{bcx:.2f}" y="{py+ph-8.5}" font-family="{FONT}" font-size="6.3" font-weight="600" fill="{MUTED}" text-anchor="middle">Preserves rock bridge; removes phantom cut</text>')

    # =========================================================================
    # PANEL (c): Coplanar Patch Overlay
    # =========================================================================
    cx_p = xs[2]
    ccx = cx_p + pw / 2.0
    draw_panel_shell(p, cx_p, py, pw, ph, "(c) Coplanar Patch Overlay", "DEGENERACY: ALIGN_COPLANAR_BOUNDARY")

    bx3 = cx_p + 8.0
    p.append(f'<rect x="{bx3:.2f}" y="{by:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="3" fill="{RED_FILL}" stroke="{RED_STROKE}" stroke-width="0.8"/>')
    p.append(f'<text x="{bx3+5:.2f}" y="{by+9.5:.2f}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{RED_DARK}">BEFORE</text>')
    # Overlapping red and blue coplanar patches
    p.append(f'<rect x="{bx3+22}" y="{by+17}" width="54" height="30" rx="1" fill="{RED_TINT}" fill-opacity="0.75" stroke="{RED_STROKE}" stroke-width="1.0"/>')
    p.append(f'<rect x="{bx3+54}" y="{by+22}" width="54" height="30" rx="1" fill="{BLUE_TINT}" fill-opacity="0.75" stroke="{BLUE_STROKE}" stroke-width="1.0"/>')
    p.append(f'<rect x="{bx3+54}" y="{by+22}" width="22" height="25" fill="{PURPLE_OVERLAP}" fill-opacity="0.28" stroke="{PURPLE_OVERLAP}" stroke-width="0.8" stroke-dasharray="2,1.5"/>')
    p.append(f'<text x="{ccx:.2f}" y="{by+62.5}" font-family="{FONT}" font-size="6.3" font-weight="700" fill="{RED_DARK}" text-anchor="middle">Duplicate / Overlapping Patches</text>')

    draw_transition_pill(p, ccx, by + bh + 4.5, "Overlay", BLUE_STROKE, BLUE_STROKE)

    p.append(f'<rect x="{bx3:.2f}" y="{ay2:.2f}" width="{bw:.2f}" height="{bh:.2f}" rx="3" fill="{GREEN_FILL}" stroke="{GREEN_STROKE}" stroke-width="0.8"/>')
    p.append(f'<text x="{bx3+5:.2f}" y="{ay2+9.5:.2f}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{GREEN_DARK}">AFTER</text>')
    # Unified green patch
    p.append(f'<polygon points="{bx3+22},{ay2+17} {bx3+108},{ay2+17} {bx3+108},{ay2+51} {bx3+22},{ay2+51}" fill="{GREEN_TINT}" stroke="{GREEN_STROKE}" stroke-width="1.1"/>')
    p.append(f'<line x1="{bx3+54}" y1="{ay2+17}" x2="{bx3+54}" y2="{ay2+51}" stroke="{GREEN_STROKE}" stroke-width="0.7" stroke-dasharray="2,2"/>')
    p.append(f'<text x="{ccx:.2f}" y="{ay2+37}" font-family="{FONT}" font-size="6.5" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">Merged Unified Patch</text>')
    p.append(f'<text x="{ccx:.2f}" y="{ay2+62.5}" font-family="{FONT}" font-size="6.3" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">Aligned Boundary; Zero Virtual Cuts</text>')

    p.append(f'<text x="{ccx:.2f}" y="{py+ph-8.5}" font-family="{FONT}" font-size="6.3" font-weight="600" fill="{MUTED}" text-anchor="middle">Eliminates duplicate coplanar intersections</text>')

    # =========================================================================
    # BOTTOM POLICY BAR
    # =========================================================================
    fby = 224.0
    p.append(
        f'<rect x="4.0" y="{fby}" width="{W-8:.2f}" height="46.0" rx="4" '
        f'fill="{FOOTER_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{W/2:.2f}" y="{fby+13.5}" font-family="{FONT}" font-size="8.0" font-weight="700" '
        f'fill="{NAVY}" text-anchor="middle">'
        f'Zero-Snapping Input Preservation (Default) &amp; Policy-Guarded Opt-In Repair</text>'
    )
    p.append(
        f'<text x="{W/2:.2f}" y="{fby+27.0}" font-family="{FONT}" font-size="6.6" font-weight="500" '
        f'fill="{BODY}" text-anchor="middle">'
        f'{tspan_sub("Bounded to ≤ 2 repair attempts &amp; vertex displacement ≤ ε", "snap", " with mandatory full re-verification;")}</text>'
    )
    p.append(
        f'<text x="{W/2:.2f}" y="{fby+38.0}" font-family="{FONT}" font-size="6.6" font-weight="500" '
        f'fill="{BODY}" text-anchor="middle">'
        f'destructive bridge-closing or sliver-collapsing edits are strictly rejected.</text>'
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
