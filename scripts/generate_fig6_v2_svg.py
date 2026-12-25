"""Generate Figure 6 v2 pure vector SVG: 4-Pillar Verification Protocol & Gate.

Affinity-editable SVG standard:
- Width = 465.84pt (6.47 in 1:1 print width)
- Font = Arial, Helvetica, sans-serif
- Zero <pattern> tags, zero raw Unicode subscripts
- Visual schematics inside each of the 4 pillars + fault icons (no fabricated benchmarks)
"""

from pathlib import Path
import xml.etree.ElementTree as ET

OUT_SVG = Path(
    "/Users/myungkyusong/Documents/Develop/09. DFN/07_DFN_lib_new/"
    "05. FinJointDFN/typst/images/fig6_4pillar_verification_protocol_v2.svg"
)

W = 465.84
H = 342.0
FONT = "Arial, Helvetica, sans-serif"

NAVY = "#111827"
BODY = "#1F2937"
MUTED = "#4B5563"
FRAME_STROKE = "#2B3E50"
PANEL_HDR_FILL = "#E4EDF7"
STAGE_FILL = "#EBF2FA"
SUB_FILL = "#F7F9FC"
SUB_STROKE = "#7B8B9E"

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


def tspan_sub(base: str, sub: str, tail: str = "", sub_size: float = 5.0) -> str:
    res = f'{base}<tspan dy="1.3" font-size="{sub_size}">{sub}</tspan>'
    if tail:
        if tail.startswith(" "):
            res += f'<tspan dy="-1.3" dx="1.5">{tail.lstrip()}</tspan>'
        else:
            res += f'<tspan dy="-1.3">{tail}</tspan>'
    return res


def draw_pillar_frame(
    p: list[str],
    x: float,
    y: float,
    w: float,
    h: float,
    title: str,
    hdr_fill: str,
    stroke: str,
    title_color: str,
) -> None:
    p.append(
        f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="4" '
        f'fill="#FFFFFF" stroke="{stroke}" stroke-width="1.0"/>'
    )
    p.append(
        f'<path d="M {x+4:.2f} {y:.2f} H {x+w-4:.2f} Q {x+w:.2f} {y:.2f} {x+w:.2f} {y+4:.2f} '
        f'V {y+19:.2f} H {x:.2f} V {y+4:.2f} Q {x:.2f} {y:.2f} {x+4:.2f} {y:.2f} Z" '
        f'fill="{hdr_fill}" stroke="{stroke}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{x+8:.2f}" y="{y+12.8:.2f}" font-family="{FONT}" font-size="7.6" font-weight="700" '
        f'fill="{title_color}">{title}</text>'
    )


def draw_check_list(
    p: list[str],
    x: float,
    y_start: float,
    row_step: float,
    items: list[tuple[str, str]],
) -> None:
    for idx, (chk, desc) in enumerate(items):
        iy = y_start + idx * row_step
        p.append(
            f'<text x="{x:.2f}" y="{iy:.2f}" font-family="{FONT}" font-size="6.3" font-weight="700" '
            f'fill="{NAVY}">• {chk}</text>'
        )
        p.append(
            f'<text x="{x+7:.2f}" y="{iy+8.2:.2f}" font-family="{FONT}" font-size="5.8" font-weight="500" '
            f'fill="{MUTED}">{desc}</text>'
        )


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
    ]:
        p.append(
            f'<marker id="arr-{name}" viewBox="0 0 10 10" refX="8" refY="5" '
            f'markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse">'
            f'<path d="M 1 1.5 L 8.5 5 L 1 8.5 z" fill="{color}"/></marker>'
        )
    p.append("</defs>")
    p.append(f'<rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>')

    # =========================================================================
    # TOP INPUT BANNER (y=4, h=35)
    # =========================================================================
    p.append(
        f'<rect x="4" y="4" width="{W-8:.2f}" height="35" rx="4" '
        f'fill="{SUB_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<rect x="12" y="9.5" width="188" height="24" rx="3" '
        f'fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="0.9"/>'
    )
    p.append(
        f'<text x="106" y="19.8" font-family="{FONT}" font-size="7.2" font-weight="700" '
        f'fill="{BLUE_DARK}" text-anchor="middle">Unapproved CandidateBlockSystem</text>'
    )
    p.append(
        f'<text x="106" y="28.8" font-family="{FONT}" font-size="5.9" font-weight="600" '
        f'fill="{MUTED}" text-anchor="middle">BRep (Primary) or BSP&amp;Merge (Optional Oracle)</text>'
    )
    p.append(
        f'<line x1="204" y1="21.5" x2="224" y2="21.5" stroke="{NAVY}" stroke-width="1.3" marker-end="url(#arr-navy)"/>'
    )
    p.append(
        f'<rect x="228" y="9.5" width="226" height="24" rx="3" '
        f'fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="0.9"/>'
    )
    p.append(
        f'<text x="341" y="19.8" font-family="{FONT}" font-size="7.2" font-weight="700" '
        f'fill="{NAVY}" text-anchor="middle">VerificationService — Profile Selection</text>'
    )
    p.append(
        f'<text x="341" y="28.8" font-family="{FONT}" font-size="6.0" font-weight="600" '
        f'fill="{BLUE_DARK}" text-anchor="middle">paper-p4 (14 required checks)  |  fast_dev (11 dev checks)</text>'
    )

    # Subtle flow connector from Top Banner into Pillar grid
    p.append(f'<line x1="232.92" y1="39" x2="232.92" y2="48" stroke="{SUB_STROKE}" stroke-width="1.1" marker-end="url(#arr-navy)"/>')

    # =========================================================================
    # MIDDLE 2x2 PILLAR GRID (y=50, h=92 each, w=226, gap=6)
    # Each card: Left visual schematic box (w=82, h=62) + Right check list
    # =========================================================================
    cw = 226.0
    ch = 92.0
    x1, x2 = 4.0, 235.84
    y1, y2 = 50.0, 150.0

    # --- PILLAR 1: Input & Geometry Integrity ---
    draw_pillar_frame(
        p, x1, y1, cw, ch,
        "Pillar 1 — Input &amp; Geometry Integrity (3 checks)",
        BLUE_TINT, BLUE_STROKE, BLUE_DARK,
    )
    # Schematic box (x=11, y=75, w=82, h=60)
    sx, sy, sw, sh = x1 + 7.0, y1 + 25.0, 82.0, 60.0
    p.append(f'<rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="3" fill="{BLUE_FILL}" stroke="#BFDBFE" stroke-width="0.7"/>')
    # Clean valid polygon face with vertex dots (left/upper)
    p.append(f'<polygon points="{sx+10},{sy+18} {sx+34},{sy+10} {sx+48},{sy+24} {sx+36},{sy+44} {sx+12},{sy+38}" fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="1.1"/>')
    for vx, vy in [(10, 18), (34, 10), (48, 24), (36, 44), (12, 38)]:
        p.append(f'<circle cx="{sx+vx}" cy="{sy+vy}" r="1.8" fill="{NAVY}"/>')
    # Green check dot on valid face
    p.append(f'<circle cx="{sx+28}" cy="{sy+27}" r="6" fill="{GREEN_FILL}" stroke="{GREEN_STROKE}" stroke-width="0.9"/>')
    p.append(f'<path d="M {sx+25} {sy+27} L {sx+27.2} {sy+29.5} L {sx+31.5} {sy+24.5}" fill="none" stroke="{GREEN_DARK}" stroke-width="1.2" stroke-linecap="round" stroke-linejoin="round"/>')
    # Small red bowtie self-intersection rejected badge (top-right inside schematic)
    p.append(f'<polygon points="{sx+56},{sy+14} {sx+74},{sy+28} {sx+74},{sy+14} {sx+56},{sy+28}" fill="{RED_TINT}" stroke="{RED_STROKE}" stroke-width="0.9"/>')
    p.append(f'<circle cx="{sx+65}" cy="{sy+21}" r="1.9" fill="{RED_DARK}"/>')
    p.append(f'<text x="{sx+65}" y="{sy+37}" font-family="{FONT}" font-size="4.6" font-weight="700" fill="{RED_DARK}" text-anchor="middle">Rejected</text>')
    # Schematic caption
    p.append(f'<text x="{sx+sw/2}" y="{sy+54.5}" font-family="{FONT}" font-size="5.5" font-weight="700" fill="{BLUE_DARK}" text-anchor="middle">Valid V–E–F &amp; No Crossings</text>')

    draw_check_list(
        p, x1 + 96.0, y1 + 36.0, 20.0,
        [
            ("input.source_model", "Canonical schema &amp; bounds"),
            ("geometry.incidence", "Consistent vertex–edge–face"),
            ("geometry.self_intersections", "Zero face self-crossings"),
        ],
    )

    # --- PILLAR 2: Topology & Closure Audit ---
    draw_pillar_frame(
        p, x2, y1, cw, ch,
        "Pillar 2 — Topology &amp; Closure Audit (3 checks)",
        TEAL_TINT, TEAL_STROKE, TEAL_DARK,
    )
    sx2, sy2 = x2 + 7.0, y1 + 25.0
    p.append(f'<rect x="{sx2}" y="{sy2}" width="{sw}" height="{sh}" rx="3" fill="{TEAL_FILL}" stroke="#99F6E4" stroke-width="0.7"/>')
    # Two adjacent closed faces sharing vertical seam with opposite half-edges (+e / -e)
    p.append(f'<polygon points="{sx2+10},{sy2+16} {sx2+38},{sy2+10} {sx2+38},{sy2+42} {sx2+10},{sy2+36}" fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="1.0"/>')
    p.append(f'<polygon points="{sx2+44},{sy2+10} {sx2+72},{sy2+16} {sx2+72},{sy2+36} {sx2+44},{sy2+42}" fill="{TEAL_TINT}" stroke="{TEAL_STROKE}" stroke-width="1.0"/>')
    # Opposite arrows on seam
    p.append(f'<line x1="{sx2+38}" y1="{sy2+15}" x2="{sx2+38}" y2="{sy2+37}" stroke="{BLUE_DARK}" stroke-width="1.2" marker-end="url(#arr-blue)"/>')
    p.append(f'<line x1="{sx2+44}" y1="{sy2+37}" x2="{sx2+44}" y2="{sy2+15}" stroke="{TEAL_DARK}" stroke-width="1.2" marker-end="url(#arr-teal)"/>')
    p.append(f'<text x="{sx2+23}" y="{sy2+28}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{BLUE_DARK}" text-anchor="middle">+e</text>')
    p.append(f'<text x="{sx2+59}" y="{sy2+28}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{TEAL_DARK}" text-anchor="middle">-e</text>')
    # Parity badge
    p.append(f'<rect x="{sx2+26}" y="{sy2+36}" width="30" height="10" rx="5" fill="{GREEN_STROKE}"/>')
    p.append(f'<text x="{sx2+41}" y="{sy2+43}" font-family="{FONT}" font-size="5.5" font-weight="700" fill="#FFFFFF" text-anchor="middle">Σ = 0</text>')
    p.append(f'<text x="{sx2+sw/2}" y="{sy2+54.5}" font-family="{FONT}" font-size="5.5" font-weight="700" fill="{TEAL_DARK}" text-anchor="middle">Closed Shell &amp; Genus g ≥ 0</text>')

    draw_check_list(
        p, x2 + 96.0, y1 + 36.0, 20.0,
        [
            ("topology.edge_reversals", "Opposite half-edge parity"),
            ("topology.shell_closure", "Pinch-aware watertightness"),
            ("topology.vertex_neighborhoods", "Manifold vertex genus g ≥ 0"),
        ],
    )

    # --- PILLAR 3: Individual Block Validity ---
    draw_pillar_frame(
        p, x1, y2, cw, ch,
        "Pillar 3 — Individual Block Validity (3 checks)",
        BLUE_TINT, BLUE_STROKE, BLUE_DARK,
    )
    sx3, sy3 = x1 + 7.0, y2 + 25.0
    p.append(f'<rect x="{sx3}" y="{sy3}" width="{sw}" height="{sh}" rx="3" fill="{BLUE_FILL}" stroke="#BFDBFE" stroke-width="0.7"/>')
    # Isometric outer cube block
    # Top face
    p.append(f'<polygon points="{sx3+41},{sy3+8} {sx3+63},{sy3+17} {sx3+41},{sy3+26} {sx3+19},{sy3+17}" fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="1.0"/>')
    # Left face
    p.append(f'<polygon points="{sx3+19},{sy3+17} {sx3+41},{sy3+26} {sx3+41},{sy3+45} {sx3+19},{sy3+36}" fill="#BFDBFE" stroke="{BLUE_STROKE}" stroke-width="1.0"/>')
    # Right face
    p.append(f'<polygon points="{sx3+41},{sy3+26} {sx3+63},{sy3+17} {sx3+63},{sy3+36} {sx3+41},{sy3+45}" fill="#DBEAFE" stroke="{BLUE_STROKE}" stroke-width="1.0"/>')
    # Inner cavity dashed box hint
    p.append(f'<rect x="{sx3+35}" y="{sy3+22}" width="12" height="10" fill="#FFFFFF" fill-opacity="0.7" stroke="{TEAL_STROKE}" stroke-width="0.7" stroke-dasharray="1.8,1.2"/>')
    # Outward normal arrows
    p.append(f'<line x1="{sx3+27}" y1="{sy3+14}" x2="{sx3+17}" y2="{sy3+8}" stroke="{GREEN_STROKE}" stroke-width="1.1" marker-end="url(#arr-green)"/>')
    p.append(f'<line x1="{sx3+58}" y1="{sy3+27}" x2="{sx3+70}" y2="{sy3+31}" stroke="{GREEN_STROKE}" stroke-width="1.1" marker-end="url(#arr-green)"/>')
    p.append(f'<line x1="{sx3+24}" y1="{sy3+30}" x2="{sx3+12}" y2="{sy3+34}" stroke="{GREEN_STROKE}" stroke-width="1.1" marker-end="url(#arr-green)"/>')
    p.append(f'<text x="{sx3+sw/2}" y="{sy3+54.5}" font-family="{FONT}" font-size="5.5" font-weight="700" fill="{BLUE_DARK}" text-anchor="middle">{tspan_sub("Single Solid, V", "i", " &gt; 0, Outward n")}</text>')

    draw_check_list(
        p, x1 + 96.0, y2 + 36.0, 20.0,
        [
            ("block.volumes", f'{tspan_sub("Strictly positive signed V", "i", " &gt; 0")}'),
            ("block.connectedness", "Single connected solid component"),
            ("block.shell_orientation", "Outward outer / inward cavity"),
        ],
    )

    # --- PILLAR 4: Global Partition Integrity ---
    draw_pillar_frame(
        p, x2, y2, cw, ch,
        "Pillar 4 — Global Partition Integrity (5 checks)",
        TEAL_TINT, TEAL_STROKE, TEAL_DARK,
    )
    sx4, sy4 = x2 + 7.0, y2 + 25.0
    p.append(f'<rect x="{sx4}" y="{sy4}" width="{sw}" height="{sh}" rx="3" fill="{TEAL_FILL}" stroke="#99F6E4" stroke-width="0.7"/>')
    # Partition mosaic filling outer domain frame with zero gaps/overlaps
    fx, fy, fw, fh = sx4 + 12.0, sy4 + 9.0, 58.0, 36.0
    p.append(f'<polygon points="{fx},{fy} {fx+31},{fy} {fx+25},{fy+20} {fx},{fy+18}" fill="{BLUE_TINT}" stroke="{FRAME_STROKE}" stroke-width="0.9"/>')
    p.append(f'<polygon points="{fx+31},{fy} {fx+fw},{fy} {fx+fw},{fy+22} {fx+25},{fy+20}" fill="{TEAL_TINT}" stroke="{FRAME_STROKE}" stroke-width="0.9"/>')
    p.append(f'<polygon points="{fx},{fy+18} {fx+25},{fy+20} {fx+34},{fy+fh} {fx},{fy+fh}" fill="{GREEN_TINT}" stroke="{FRAME_STROKE}" stroke-width="0.9"/>')
    p.append(f'<polygon points="{fx+25},{fy+20} {fx+fw},{fy+22} {fx+fw},{fy+fh} {fx+34},{fy+fh}" fill="#E0E7FF" stroke="{FRAME_STROKE}" stroke-width="0.9"/>')
    p.append(f'<text x="{fx+14}" y="{fy+11.5}" font-family="{FONT}" font-size="5.6" font-weight="700" fill="{BLUE_DARK}" text-anchor="middle">{tspan_sub("B", "1")}</text>')
    p.append(f'<text x="{fx+43}" y="{fy+12}" font-family="{FONT}" font-size="5.6" font-weight="700" fill="{TEAL_DARK}" text-anchor="middle">{tspan_sub("B", "2")}</text>')
    p.append(f'<text x="{fx+15}" y="{fy+30}" font-family="{FONT}" font-size="5.6" font-weight="700" fill="{GREEN_DARK}" text-anchor="middle">{tspan_sub("B", "3")}</text>')
    p.append(f'<text x="{fx+44}" y="{fy+31}" font-family="{FONT}" font-size="5.6" font-weight="700" fill="{NAVY}" text-anchor="middle">{tspan_sub("B", "4")}</text>')
    p.append(f'<text x="{sx4+sw/2}" y="{sy4+54.5}" font-family="{FONT}" font-size="5.5" font-weight="700" fill="{TEAL_DARK}" text-anchor="middle">{tspan_sub("1:1 Partition: ΣV", "i", " = ")}{tspan_sub("V", "domain")}</text>')

    draw_check_list(
        p, x2 + 96.0, y2 + 30.0, 15.2,
        [
            ("system.duplicate_blocks &amp; overlaps", "Disjoint interior volumes"),
            ("system.coverage", "1:1 spatial partition bijection"),
            ("system.volume_balance", f'{tspan_sub("ΣV", "i", " = ")}{tspan_sub("V", "domain")}'),
            ("system.interface_consistency", "Matched shared face pairs"),
        ],
    )

    # Subtle flow connectors between rows
    p.append(f'<line x1="{x1+cw/2}" y1="{y1+ch}" x2="{x1+cw/2}" y2="{y2}" stroke="{SUB_STROKE}" stroke-width="1.0" marker-end="url(#arr-navy)"/>')
    p.append(f'<line x1="{x2+cw/2}" y1="{y1+ch}" x2="{x2+cw/2}" y2="{y2}" stroke="{SUB_STROKE}" stroke-width="1.0" marker-end="url(#arr-navy)"/>')
    p.append(f'<line x1="{x1+cw/2}" y1="{y2+ch}" x2="{x1+cw/2}" y2="250" stroke="{SUB_STROKE}" stroke-width="1.0" marker-end="url(#arr-red)"/>')
    p.append(f'<line x1="{x2+cw/2}" y1="{y2+ch}" x2="{x2+cw/2}" y2="250" stroke="{SUB_STROKE}" stroke-width="1.0" marker-end="url(#arr-green)"/>')

    # =========================================================================
    # BOTTOM ROW (y=252, h=86, 2 side-by-side cards w=226)
    # =========================================================================
    by = 252.0
    bh = 86.0

    # Bottom-Left: Adversarial Fault-Injection Audit (with mini fault icons)
    p.append(
        f'<rect x="{x1}" y="{by}" width="{cw}" height="{bh}" rx="4" '
        f'fill="#FFFFFF" stroke="{RED_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<path d="M {x1+4} {by} H {x1+cw-4} Q {x1+cw} {by} {x1+cw} {by+4} '
        f'V {by+19} H {x1} V {by+4} Q {x1} {by} {x1+4} {by} Z" '
        f'fill="{RED_TINT}" stroke="{RED_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{x1+8}" y="{by+12.8}" font-family="{FONT}" font-size="7.6" font-weight="700" fill="{RED_DARK}">'
        f'Adversarial Fault-Injection Audit</text>'
    )

    faults = [
        ("dropped", "Dropped block", "UNCOVERED_REGION"),
        ("overlap", "Overlapping cell", "OVERLAPPING_BLOCKS"),
        ("open", "Unclosed / flipped shell", "NONMANIFOLD_BOUNDARY"),
        ("swap", "ΔV = 0 swap fault", "Caught by system.coverage"),
    ]
    for idx, (kind, fault, detector) in enumerate(faults):
        fy = by + 24.5 + idx * 14.8
        p.append(
            f'<rect x="{x1+7}" y="{fy}" width="{cw-14}" height="12.2" rx="2" '
            f'fill="{RED_FILL}" stroke="#FECACA" stroke-width="0.6"/>'
        )
        # Mini fault icon inside left side (x=11..21)
        ix, iy = x1 + 11.5, fy + 2.6
        if kind == "dropped":
            p.append(f'<rect x="{ix}" y="{iy}" width="7" height="7" fill="#FFFFFF" stroke="{RED_STROKE}" stroke-width="0.8" stroke-dasharray="1.5,1"/>')
        elif kind == "overlap":
            p.append(f'<rect x="{ix-0.5}" y="{iy}" width="5" height="5" fill="{BLUE_TINT}" stroke="{BLUE_STROKE}" stroke-width="0.7"/>')
            p.append(f'<rect x="{ix+2.5}" y="{iy+2}" width="5" height="5" fill="{RED_TINT}" fill-opacity="0.85" stroke="{RED_STROKE}" stroke-width="0.7"/>')
        elif kind == "open":
            p.append(f'<path d="M {ix+1} {iy+1} H {ix+6.5} V {iy+6.5} H {ix+1}" fill="none" stroke="{RED_STROKE}" stroke-width="0.9"/>')
            p.append(f'<circle cx="{ix+1}" cy="{iy+3.8}" r="1.1" fill="{RED_DARK}"/>')
        elif kind == "swap":
            p.append(f'<text x="{ix+3.5}" y="{iy+5.8}" font-family="{FONT}" font-size="7.3" font-weight="700" fill="{RED_DARK}" text-anchor="middle">⇄</text>')

        p.append(
            f'<text x="{x1+23}" y="{fy+8.4}" font-family="{FONT}" font-size="6.2" font-weight="600" fill="{BODY}">'
            f'{fault}</text>'
        )
        p.append(
            f'<text x="{x1+cw-11}" y="{fy+8.4}" font-family="{FONT}" font-size="6.0" font-weight="700" fill="{RED_DARK}" text-anchor="end">'
            f'→ {detector}</text>'
        )

    # Bottom-Right: Deterministic 4-Way Approval Gate
    p.append(
        f'<rect x="{x2}" y="{by}" width="{cw}" height="{bh}" rx="4" '
        f'fill="#FFFFFF" stroke="{GREEN_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<path d="M {x2+4} {by} H {x2+cw-4} Q {x2+cw} {by} {x2+cw} {by+4} '
        f'V {by+19} H {x2} V {by+4} Q {x2} {by} {x2+4} {by} Z" '
        f'fill="{GREEN_TINT}" stroke="{GREEN_STROKE}" stroke-width="1.0"/>'
    )
    p.append(
        f'<text x="{x2+8}" y="{by+12.8}" font-family="{FONT}" font-size="7.6" font-weight="700" fill="{GREEN_DARK}">'
        f'Deterministic 4-Way Approval Gate</text>'
    )

    pills = [
        ("SUCCESS", GREEN_FILL, GREEN_STROKE, GREEN_DARK, 48.0),
        ("FAIL", RED_FILL, RED_STROKE, RED_DARK, 36.0),
        ("UNCERTAIN", AMBER_FILL, AMBER_STROKE, AMBER_DARK, 54.0),
        ("UNSUPPORTED", SLATE_FILL, SLATE_STROKE, BODY, 62.0),
    ]
    px_cur = x2 + 8.0
    for label, pfill, pstroke, pcol, pw in pills:
        p.append(
            f'<rect x="{px_cur:.2f}" y="{by+25}" width="{pw}" height="15" rx="3" '
            f'fill="{pfill}" stroke="{pstroke}" stroke-width="0.9"/>'
        )
        p.append(
            f'<text x="{px_cur+pw/2:.2f}" y="{by+34.8}" font-family="{FONT}" font-size="6.3" font-weight="700" '
            f'fill="{pcol}" text-anchor="middle">{label}</text>'
        )
        px_cur += pw + 3.3

    p.append(
        f'<rect x="{x2+8}" y="{by+45}" width="{cw-16}" height="20" rx="2.5" '
        f'fill="{GREEN_FILL}" stroke="{GREEN_STROKE}" stroke-width="0.8"/>'
    )
    p.append(
        f'<text x="{x2+cw/2}" y="{by+57.5}" font-family="{FONT}" font-size="6.3" font-weight="700" '
        f'fill="{GREEN_DARK}" text-anchor="middle">SUCCESS → ValidatedBlockSystem + report.json</text>'
    )
    p.append(
        f'<text x="{x2+cw/2}" y="{by+77.5}" font-family="{FONT}" font-size="5.9" font-weight="600" '
        f'fill="{MUTED}" text-anchor="middle">Opt-in repaired candidates must re-pass Pillars 1–4 before approval.</text>'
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
