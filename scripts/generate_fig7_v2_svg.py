"""Generate Figure 7 v2 pure vector SVG: Excavation Tagging & Solver-Neutral Bundle.

Affinity-editable SVG standard:
- Width = 465.84pt (6.47 in 1:1 print width)
- Font = Arial, Helvetica, sans-serif
- Zero <pattern> tags, zero raw Unicode subscripts
- Accurately reflects Phase 4 excavation carving, role tagging, lineage & p4.v1 bundle
"""

from pathlib import Path
import xml.etree.ElementTree as ET

OUT_SVG = Path(
    "/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/"
    "05. FinJointDFN/typst/images/fig7_solver_serialization_contact_search_v2.svg"
)

W = 465.84
H = 292.0
FONT = "Arial, Helvetica, sans-serif"

NAVY = "#111827"
BODY = "#1F2937"
MUTED = "#4B5563"
FRAME_STROKE = "#2B3E50"
PANEL_HDR_FILL = "#E4EDF7"
STAGE_FILL = "#EBF2FA"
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

AMBER_FILL = "#FFFBEB"
AMBER_STROKE = "#B45309"
AMBER_DARK = "#92400E"

SLATE_FILL = "#F1F5F9"
SLATE_STROKE = "#475569"


def build_svg() -> str:
    p = []
    p.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}pt" height="{H:.2f}pt" '
        f'viewBox="0 0 {W:.2f} {H:.2f}">'
    )
    p.append("<defs>")
    p.append(
        f'<marker id="arr-navy" viewBox="0 0 10 10" refX="8" refY="5" '
        f'markerWidth="5.0" markerHeight="5.0" orient="auto">'
        f'<path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{NAVY}"/></marker>'
    )
    p.append("</defs>")
    p.append(f'<rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>')

    # =========================================================================
    # PANEL (a): Excavation Carving, Role Tagging & Lineage — sharp outer corners
    # =========================================================================
    ax, ay, aw, ah = 4.0, 4.0, 226.0, 230.0
    p.append(
        f'<rect x="{ax}" y="{ay}" width="{aw}" height="{ah}" '
        f'fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<rect x="{ax}" y="{ay}" width="{aw}" height="22" '
        f'fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{ax+8}" y="{ay+14.5}" font-family="{FONT}" font-size="8.0" font-weight="700" fill="{NAVY}">'
        f'(a) Excavation Carving, Role Tagging &amp; Lineage</text>'
    )

    # Jointed rock domain box: dx=24..210 (w=186), dy=32..142 (h=110)
    dx, dy, dw, dh = 24.0, 32.0, 186.0, 110.0
    # Background rock fill
    p.append(
        f'<rect x="{dx}" y="{dy}" width="{dw}" height="{dh}" fill="{BLUE_FILL}" '
        f'stroke="{NAVY}" stroke-width="1.5"/>'
    )
    # Subtle lineage fill tints matching status strip below
    # Top-center block (crown clipped by tunnel arch) -> modified (blue tint)
    p.append(
        f'<polygon points="{dx+60},{dy} {dx+128},{dy} {dx+131.5},{dy+38.5} {dx+57},{dy+40.9}" '
        f'fill="{BLUE_TINT}" fill-opacity="0.72" stroke="none"/>'
    )
    # Middle-center cell (bisected into two flanking remnants by excavation) -> split (amber tint)
    p.append(
        f'<polygon points="{dx+57},{dy+40.9} {dx+131.5},{dy+38.5} {dx+135.4},{dy+81.6} {dx+54.2},{dy+79.8}" '
        f'fill="{AMBER_FILL}" fill-opacity="0.95" stroke="none"/>'
    )
    # Left & right middle cells (untouched by excavation) -> unchanged (slate tint)
    p.append(
        f'<polygon points="{dx},{dy+42} {dx+57},{dy+40.9} {dx+54.2},{dy+79.8} {dx},{dy+78}" '
        f'fill="{SLATE_FILL}" fill-opacity="0.88" stroke="none"/>'
    )
    p.append(
        f'<polygon points="{dx+131.5},{dy+38.5} {dx+dw},{dy+36} {dx+dw},{dy+84} {dx+135.4},{dy+81.6}" '
        f'fill="{SLATE_FILL}" fill-opacity="0.88" stroke="none"/>'
    )

    # Joint interfaces (green thick lines dividing domain into blocks)
    joints = [
        (dx + 60, dy, dx + 52, dy + dh),
        (dx + 128, dy, dx + 138, dy + dh),
        (dx, dy + 42, dx + dw, dy + 36),
        (dx, dy + 78, dx + dw, dy + 84),
    ]
    for x1, y1, x2, y2 in joints:
        p.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{GREEN_STROKE}" stroke-width="1.6"/>')

    # Re-stroke domain exterior border cleanly on top of fills
    p.append(
        f'<rect x="{dx}" y="{dy}" width="{dw}" height="{dh}" fill="none" '
        f'stroke="{NAVY}" stroke-width="1.5"/>'
    )

    # EmbeddedFracturePatch (dashed teal inside top-left block)
    p.append(
        f'<line x1="{dx+12}" y1="{dy+22}" x2="{dx+42}" y2="{dy+14}" '
        f'stroke="{TEAL_STROKE}" stroke-width="1.5" stroke-dasharray="3,2"/>'
    )

    # Horseshoe tunnel excavation void carved in center (cx=117, bottom y=116)
    tx, ty = 117.0, 114.0
    p.append(
        f'<path d="M {tx-22} {ty} L {tx-22} {ty-24} A 22 22 0 0 1 {tx+22} {ty-24} L {tx+22} {ty} Z" '
        f'fill="#FFFFFF" stroke="{RED_STROKE}" stroke-width="2.0"/>'
    )
    p.append(
        f'<text x="{tx}" y="{ty-24}" font-family="{FONT}" font-size="6.4" font-weight="700" fill="{RED_DARK}" text-anchor="middle">'
        f'Excavation</text>'
    )
    p.append(
        f'<text x="{tx}" y="{ty-15.5}" font-family="{FONT}" font-size="6.4" font-weight="700" fill="{RED_DARK}" text-anchor="middle">'
        f'Void</text>'
    )
    p.append(
        f'<text x="{tx}" y="{ty-6.5}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{RED_STROKE}" text-anchor="middle">'
        f'(removed)</text>'
    )

    # Lineage labels directly on domain blocks (matching status strip below)
    p.append(f'<text x="{dx+28}" y="{dy+62.5}" font-family="{FONT}" font-size="6.2" font-weight="700" fill="{BODY}" text-anchor="middle">unchanged</text>')
    p.append(f'<text x="{dx+94}" y="{dy+21}" font-family="{FONT}" font-size="6.2" font-weight="700" fill="{BLUE_DARK}" text-anchor="middle">modified</text>')
    p.append(f'<text x="{dx+162}" y="{dy+63.5}" font-family="{FONT}" font-size="6.2" font-weight="700" fill="{BODY}" text-anchor="middle">unchanged</text>')

    # Callout pointing to the two amber flanking pieces created by splitting the center block
    p.append(f'<text x="{tx}" y="{dy+98.5}" font-family="{FONT}" font-size="6.1" font-weight="700" fill="{AMBER_DARK}" text-anchor="middle">split</text>')
    p.append(f'<path d="M {tx-10},{dy+96.5} Q {tx-29},{dy+96.5} {tx-30},{dy+66}" fill="none" stroke="{AMBER_STROKE}" stroke-width="0.9"/>')
    p.append(f'<path d="M {tx+10},{dy+96.5} Q {tx+29},{dy+96.5} {tx+30},{dy+66}" fill="none" stroke="{AMBER_STROKE}" stroke-width="0.9"/>')
    p.append(f'<circle cx="{tx-30}" cy="{dy+66}" r="1.5" fill="{AMBER_STROKE}"/>')
    p.append(f'<circle cx="{tx+30}" cy="{dy+66}" r="1.5" fill="{AMBER_STROKE}"/>')

    # 2x2 Legend box (y=148..184)
    lx, ly, lw, lh = 12.0, 148.0, 210.0, 36.0
    p.append(f'<rect x="{lx}" y="{ly}" width="{lw}" height="{lh}" rx="3" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    # Row 1
    p.append(f'<line x1="{lx+8}" y1="{ly+11}" x2="{lx+24}" y2="{ly+11}" stroke="{RED_STROKE}" stroke-width="2.0"/>')
    p.append(f'<text x="{lx+28}" y="{ly+13}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{RED_DARK}">EXCAVATION_FREE_FACE</text>')
    p.append(f'<line x1="{lx+114}" y1="{ly+11}" x2="{lx+130}" y2="{ly+11}" stroke="{GREEN_STROKE}" stroke-width="1.8"/>')
    p.append(f'<text x="{lx+134}" y="{ly+13}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{GREEN_DARK}">JOINT_INTERFACE</text>')
    # Row 2
    p.append(f'<line x1="{lx+8}" y1="{ly+26}" x2="{lx+24}" y2="{ly+26}" stroke="{NAVY}" stroke-width="1.6"/>')
    p.append(f'<text x="{lx+28}" y="{ly+28}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{NAVY}">ORIGINAL_EXTERIOR</text>')
    p.append(f'<line x1="{lx+114}" y1="{ly+26}" x2="{lx+130}" y2="{ly+26}" stroke="{TEAL_STROKE}" stroke-width="1.5" stroke-dasharray="3,2"/>')
    p.append(f'<text x="{lx+134}" y="{ly+28}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{TEAL_DARK}">EmbeddedFracturePatch</text>')

    # Lineage strip (y=191..226)
    linx, liny = 12.0, 191.0
    p.append(f'<rect x="{linx}" y="{liny}" width="210" height="35" rx="3" fill="{FOOTER_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    p.append(f'<text x="{linx+8}" y="{liny+11.5}" font-family="{FONT}" font-size="6.7" font-weight="700" fill="{NAVY}">Block Lineage Status:</text>')
    lpills = [
        ("unchanged", SLATE_FILL, SLATE_STROKE, BODY, 47.0),
        ("modified", BLUE_FILL, BLUE_STROKE, BLUE_DARK, 44.0),
        ("split", AMBER_FILL, AMBER_STROKE, AMBER_DARK, 34.0),
        ("removed", RED_FILL, RED_STROKE, RED_DARK, 44.0),
    ]
    px_cur = linx + 8.0
    for label, pfill, pstroke, pcol, pw in lpills:
        p.append(f'<rect x="{px_cur:.2f}" y="{liny+16}" width="{pw}" height="13" rx="2.5" fill="{pfill}" stroke="{pstroke}" stroke-width="0.8"/>')
        p.append(f'<text x="{px_cur+pw/2:.2f}" y="{liny+24.6}" font-family="{FONT}" font-size="6.1" font-weight="700" fill="{pcol}" text-anchor="middle">{label}</text>')
        px_cur += pw + 8.0

    # =========================================================================
    # PANEL (b): Solver-Neutral Bundle — sharp outer corners
    # =========================================================================
    bx, by, bw, bh = 235.84, 4.0, 226.0, 230.0
    p.append(
        f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" '
        f'fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<rect x="{bx}" y="{by}" width="{bw}" height="22" '
        f'fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{bx+8}" y="{by+14.5}" font-family="{FONT}" font-size="7.3" font-weight="700" fill="{NAVY}">'
        f'(b) Solver-Neutral Bundle (JSON+NPZ, schema p4.v1)</text>'
    )

    cards = [
        ("manifest.json", "SHA-256 digests, schema p4.v1, metadata", "Integrity", SLATE_FILL, FRAME_STROKE, NAVY),
        ("model.json", "BlockCandidate, Shell, FaceInterface, roles", "Topology", BLUE_FILL, BLUE_STROKE, BLUE_DARK),
        ("geometry.npz", "float64 coords, int64 indices (allow_pickle=False)", "Arrays", TEAL_FILL, TEAL_STROKE, TEAL_DARK),
        ("embedding.json &amp; lineage.json", "Embedded patches &amp; excavation lineage map", "Optional", AMBER_FILL, AMBER_STROKE, AMBER_DARK),
    ]
    for idx, (fname, desc, tag, cfill, cstroke, ccol) in enumerate(cards):
        cy = by + 30.0 + idx * 35.5
        p.append(
            f'<rect x="{bx+8}" y="{cy}" width="{bw-16}" height="29.5" rx="3" '
            f'fill="{cfill}" stroke="{cstroke}" stroke-width="0.9"/>'
        )
        p.append(
            f'<text x="{bx+14}" y="{cy+11.8}" font-family="{FONT}" font-size="7.4" font-weight="700" fill="{NAVY}">'
            f'{fname}</text>'
        )
        p.append(
            f'<text x="{bx+14}" y="{cy+22.5}" font-family="{FONT}" font-size="6.0" font-weight="500" fill="{MUTED}">'
            f'{desc}</text>'
        )
        # Right-aligned pill tag
        p.append(
            f'<rect x="{bx+bw-56}" y="{cy+6.5}" width="42" height="13" rx="6.5" '
            f'fill="#FFFFFF" stroke="{cstroke}" stroke-width="0.8"/>'
        )
        p.append(
            f'<text x="{bx+bw-35}" y="{cy+15.0}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{ccol}" text-anchor="middle">'
            f'{tag}</text>'
        )

    # Downward arrow to Integrity Gate
    p.append(
        f'<line x1="{bx+bw/2}" y1="{by+173}" x2="{bx+bw/2}" y2="{by+184}" '
        f'stroke="{NAVY}" stroke-width="1.3" marker-end="url(#arr-navy)"/>'
    )

    # BundleResultReader Integrity Gate box
    gx, gy, gw, gh = bx + 8.0, by + 186.0, bw - 16.0, 36.0
    p.append(
        f'<rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="3" '
        f'fill="{GREEN_FILL}" stroke="{GREEN_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{bx+bw/2}" y="{gy+13}" font-family="{FONT}" font-size="7.2" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">'
        f'BundleResultReader Integrity Gate</text>'
    )
    p.append(
        f'<text x="{bx+bw/2}" y="{gy+25.5}" font-family="{FONT}" font-size="6.0" font-weight="600" fill="{BODY}" text-anchor="middle">'
        f'Verifies schema version, SHA-256 hashes &amp; zero-pickle array safety</text>'
    )

    # =========================================================================
    # BOTTOM FULL-WIDTH BAR (y=240, h=48) — sharp outer corners
    # =========================================================================
    fby = 240.0
    p.append(
        f'<rect x="4" y="{fby}" width="{W-8:.2f}" height="48" '
        f'fill="{FOOTER_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{W/2:.2f}" y="{fby+13}" font-family="{FONT}" font-size="7.8" font-weight="700" fill="{NAVY}" text-anchor="middle">'
        f'Downstream Discontinuum Solver Adapters</text>'
    )

    chips = [
        ("O(1) Contacts (block_a ↔ block_b)", BLUE_FILL, BLUE_STROKE, BLUE_DARK),
        ("Free-Face BCs (EXCAVATION_FREE_FACE)", RED_FILL, RED_STROKE, RED_DARK),
        ("Fracture Attrs (EmbeddedFracturePatch)", TEAL_FILL, TEAL_STROKE, TEAL_DARK),
    ]
    cw = 143.0
    cgap = 6.4
    cx0 = 12.0
    for idx, (label, cfill, cstroke, ccol) in enumerate(chips):
        cx = cx0 + idx * (cw + cgap)
        p.append(
            f'<rect x="{cx:.2f}" y="{fby+17.5}" width="{cw}" height="15" rx="2.5" '
            f'fill="{cfill}" stroke="{cstroke}" stroke-width="0.8"/>'
        )
        p.append(
            f'<text x="{cx+cw/2:.2f}" y="{fby+27.2}" font-family="{FONT}" font-size="6.0" font-weight="700" '
            f'fill="{ccol}" text-anchor="middle">{label}</text>'
        )

    p.append(
        f'<text x="{W/2:.2f}" y="{fby+42.5}" font-family="{FONT}" font-size="6.4" font-weight="600" fill="{MUTED}" text-anchor="middle">'
        f'Replaces tolerance-sensitive geometric contact re-discovery at t = 0 with pre-verified, O(1)-indexed adjacency.</text>'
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
