"""Build English 16:9 widescreen lab-meeting PPTX (Helvetica) from main_fjblock4."""

from __future__ import annotations

from pathlib import Path
from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

REPO = Path(__file__).resolve().parents[1]
IMG_DIR = REPO / "05. FinJointDFN" / "typst" / "images"
OUT_PPTX = REPO / "05. FinJointDFN" / "typst" / "lab_meeting_fjblock4_en.pptx"

FONT_NAME = "Helvetica"

# Color palette unified with manuscript figures
NAVY = RGBColor(0x1E, 0x3A, 0x5F)
BLUE = RGBColor(0x3D, 0x70, 0xB2)
TEAL = RGBColor(0x1B, 0x8A, 0x8A)
GREEN = RGBColor(0x2F, 0x85, 0x5A)
RED = RGBColor(0xC5, 0x30, 0x30)
AMBER = RGBColor(0xB7, 0x79, 0x1F)
BODY = RGBColor(0x1F, 0x29, 0x37)
MUTED = RGBColor(0x64, 0x74, 0x8B)
BG_CARD = RGBColor(0xF3, 0xF6, 0xFA)
BG_BANNER = RGBColor(0xE8, 0xF0, 0xFA)
BG_TEAL = RGBColor(0xEC, 0xF7, 0xF7)
BORDER = RGBColor(0xCB, 0xD5, 0xE1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

SLIDE_W = Inches(13.333)
SLIDE_H = Inches(7.5)
MARGIN_X = Inches(0.55)
TOTAL_SLIDES = 8


def set_run(run, text: str, size: float, bold: bool = False, color: RGBColor = BODY, italic: bool = False):
    run.text = text
    run.font.name = FONT_NAME
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color


def add_header_and_footer(slide, page_num: int, title: str, key_msg: str):
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = WHITE

    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), SLIDE_W, Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()

    tb_title = slide.shapes.add_textbox(MARGIN_X, Inches(0.22), Inches(11.4), Inches(0.52))
    tf = tb_title.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    set_run(p.add_run(), title, size=22, bold=True, color=NAVY)

    badge = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Inches(12.05), Inches(0.26), Inches(0.73), Inches(0.36))
    badge.fill.solid()
    badge.fill.fore_color.rgb = BG_BANNER
    badge.line.color.rgb = BLUE
    badge.line.width = Pt(0.75)
    btf = badge.text_frame
    btf.margin_left = btf.margin_right = btf.margin_top = btf.margin_bottom = 0
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]
    bp.alignment = PP_ALIGN.CENTER
    set_run(bp.add_run(), f"{page_num} / {TOTAL_SLIDES}", size=10.5, bold=True, color=NAVY)

    km = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN_X, Inches(0.80), SLIDE_W - 2 * MARGIN_X, Inches(0.46))
    km.fill.solid()
    km.fill.fore_color.rgb = BG_BANNER
    km.line.fill.background()

    km_bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN_X, Inches(0.80), Inches(0.07), Inches(0.46))
    km_bar.fill.solid()
    km_bar.fill.fore_color.rgb = BLUE
    km_bar.line.fill.background()

    ktb = slide.shapes.add_textbox(MARGIN_X + Inches(0.18), Inches(0.80), SLIDE_W - 2 * MARGIN_X - Inches(0.28), Inches(0.46))
    ktf = ktb.text_frame
    ktf.word_wrap = True
    ktf.vertical_anchor = MSO_ANCHOR.MIDDLE
    ktf.margin_left = ktf.margin_right = ktf.margin_top = ktf.margin_bottom = 0
    kp = ktf.paragraphs[0]
    set_run(kp.add_run(), "Key Message  |  ", size=11.0, bold=True, color=BLUE)
    set_run(kp.add_run(), key_msg, size=11.0, bold=False, color=NAVY)

    fline = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN_X, Inches(7.06), SLIDE_W - 2 * MARGIN_X, Inches(0.015))
    fline.fill.solid()
    fline.fill.fore_color.rgb = BORDER
    fline.line.fill.background()

    ftb = slide.shapes.add_textbox(MARGIN_X, Inches(7.11), Inches(10.5), Inches(0.28))
    ftf = ftb.text_frame
    ftf.margin_left = ftf.margin_right = ftf.margin_top = ftf.margin_bottom = 0
    fp = ftf.paragraphs[0]
    set_run(fp.add_run(), "Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks  ·  Lab Meeting (main_fjblock4)", size=9, color=MUTED)

    dtb = slide.shapes.add_textbox(Inches(11.3), Inches(7.11), Inches(1.48), Inches(0.28))
    dtf = dtb.text_frame
    dtf.margin_left = dtf.margin_right = dtf.margin_top = dtf.margin_bottom = 0
    dp = dtf.paragraphs[0]
    dp.alignment = PP_ALIGN.RIGHT
    set_run(dp.add_run(), "2026-12-29", size=9, color=MUTED)


def add_fitted_image(slide, img_name: str, box_left, box_top, box_w, box_h, caption: str | None = None):
    img_path = IMG_DIR / img_name
    with Image.open(img_path) as im:
        iw, ih = im.size

    cap_h = Inches(0.32) if caption else Inches(0.0)
    avail_h = box_h - cap_h

    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, box_left, box_top, box_w, box_h)
    card.adjustments[0] = 0.02
    card.fill.solid()
    card.fill.fore_color.rgb = WHITE
    card.line.color.rgb = BORDER
    card.line.width = Pt(0.9)

    pad = Inches(0.10)
    mw = box_w - 2 * pad
    mh = avail_h - 2 * pad
    scale = min(mw / iw, mh / ih)
    w = int(iw * scale)
    h = int(ih * scale)
    x = int(box_left + (box_w - w) / 2)
    y = int(box_top + (avail_h - h) / 2)
    slide.shapes.add_picture(str(img_path), x, y, width=w, height=h)

    if caption:
        ctb = slide.shapes.add_textbox(box_left + Inches(0.10), box_top + avail_h - Inches(0.02), box_w - Inches(0.20), cap_h)
        ctf = ctb.text_frame
        ctf.word_wrap = True
        ctf.vertical_anchor = MSO_ANCHOR.MIDDLE
        ctf.margin_left = ctf.margin_right = ctf.margin_top = ctf.margin_bottom = 0
        cp = ctf.paragraphs[0]
        cp.alignment = PP_ALIGN.CENTER
        set_run(cp.add_run(), caption, size=9.2, color=MUTED, italic=True)


def add_section_heading(tf, first: bool, text: str, color: RGBColor = NAVY, size: float = 12.6, space_before: float = 10):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.space_before = Pt(0 if first else space_before)
    p.space_after = Pt(3)
    set_run(p.add_run(), f"■  {text}", size=size, bold=True, color=color)


def add_bullet(tf, lead: str | None, text: str, size: float = 10.8, space_after: float = 4.0, indent: str = "•  ", lead_color: RGBColor = NAVY):
    p = tf.add_paragraph()
    p.space_after = Pt(space_after)
    p.line_spacing = 1.15
    set_run(p.add_run(), indent, size=size, bold=True, color=BLUE)
    if lead:
        set_run(p.add_run(), lead + ": ", size=size, bold=True, color=lead_color)
    set_run(p.add_run(), text, size=size, color=BODY)


def add_card(slide, left, top, width, height, title: str, header_color: RGBColor = NAVY, fill_color: RGBColor = BG_CARD):
    card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, left, top, width, height)
    card.adjustments[0] = 0.03
    card.fill.solid()
    card.fill.fore_color.rgb = fill_color
    card.line.color.rgb = BORDER
    card.line.width = Pt(0.9)

    hdr = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, Inches(0.42))
    hdr.fill.solid()
    hdr.fill.fore_color.rgb = header_color
    hdr.line.fill.background()

    htb = slide.shapes.add_textbox(left + Inches(0.16), top, width - Inches(0.32), Inches(0.42))
    htf = htb.text_frame
    htf.vertical_anchor = MSO_ANCHOR.MIDDLE
    htf.margin_left = htf.margin_right = htf.margin_top = htf.margin_bottom = 0
    hp = htf.paragraphs[0]
    set_run(hp.add_run(), title, size=12.0, bold=True, color=WHITE)

    btb = slide.shapes.add_textbox(left + Inches(0.18), top + Inches(0.50), width - Inches(0.36), height - Inches(0.60))
    btf = btb.text_frame
    btf.word_wrap = True
    btf.margin_left = btf.margin_right = btf.margin_top = btf.margin_bottom = 0
    return btf


def make_text_left(slide, width=Inches(5.35)):
    tb = slide.shapes.add_textbox(MARGIN_X, Inches(1.42), width, Inches(5.48))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    return tf


def build():
    prs = Presentation()
    prs.slide_width = SLIDE_W
    prs.slide_height = SLIDE_H
    blank = prs.slide_layouts[6]

    # Slide 1
    s1 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s1, 1,
        "1. Objective & Hard Topological Failure Modes",
        "Extracting closed polyhedra alone does not guarantee a valid partition; recurring topological defects motivate this framework.",
    )
    tf = make_text_left(s1, Inches(5.35))
    add_section_heading(tf, True, "Research Objective", NAVY, 13.0)
    add_bullet(tf, None, "Develop a verification-oriented 3D polyhedral rock-block reconstruction framework from finite planar polygonal fractures (Finite DFNs)", size=11.0, space_after=5)
    add_bullet(tf, None, "Prevent thin-slab collapse and intact rock-bridge distortion from heuristic uniform snapping or unverified self-healing", size=11.0, space_after=8)

    add_section_heading(tf, False, "Hard Issues (Why This Work Is Needed)", RED, 13.0, space_before=12)
    add_bullet(tf, "Tolerance vs. precision dilemma", "float64 micro-gaps create open shells (V−E+F≠2), while uniform snapping collapses thin slabs or seals rock bridges", size=10.6, space_after=6)
    add_bullet(tf, "Multi-plane & pinch-edge ambiguity", "4-plane point / 3-plane collinear intersections and 10⁻¹⁶ rad angle noise cause missing, duplicate, or overlapping blocks", size=10.6, space_after=6)
    add_bullet(tf, "Non-separating cracks & genus g ≥ 1", "Dangling edges, phantom faces, and through-tunnel toroidal shifts defeat single-shell assumptions", size=10.6, space_after=6)
    add_bullet(tf, "Compensating-error blind spot", "Total volume balance (ΔV = 0) can pass while internal overlap and missing void cancel out", size=10.6, space_after=4)

    add_fitted_image(
        s1, "fig2_topological_failure_modes_hybrid.png",
        Inches(6.15), Inches(1.42), Inches(6.63), Inches(5.42),
        "Fig. 2. Canonical topological failure modes in 3D finite-joint rock block modeling",
    )

    # Slide 2
    s2 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s2, 2,
        "2. Research Questions (RQ1–RQ4) & Scope",
        "This study focuses on Layer 1—establishing and verifying the geometric and topological input contract (p4.v1).",
    )
    tf = make_text_left(s2, Inches(5.30))
    add_section_heading(tf, True, "Research Questions", NAVY, 13.0)
    add_bullet(tf, "RQ1 (Soundness & Watertightness)", "Can watertight block boundaries be constructed without opt-in repair snapping while safely abstaining (UNCERTAIN/UNSUPPORTED) near float64 limits?", size=10.4, space_after=6.5)
    add_bullet(tf, "RQ2 (Determinism & Completeness)", "Can the partition be invariant to ordering, orientation, and rigid transforms while catching missing, duplicate, overlapping, and compensating-error (ΣV = 1.000 m³) defects?", size=10.4, space_after=6.5)
    add_bullet(tf, "RQ3 (Rock-Bridge Preservation)", "Can intact rock bridges and non-separating internal fracture areas be preserved without phantom faces or area loss?", size=10.4, space_after=6.5)
    add_bullet(tf, "RQ4 (Excavation, I/O & Reporting)", "Can concave excavations, parent–child lineage, and integrity-checked p4.v1 bundles be produced reproducibly with four-way outcome reporting?", size=10.4, space_after=10)

    add_section_heading(tf, False, "Explicit Scope Boundary", TEAL, 13.0, space_before=8)
    add_bullet(tf, "In scope (Layer 1)", "Verified geometric & topological input contract (rockblocks-json-npz, p4.v1)", size=10.6, space_after=5, lead_color=TEAL)
    add_bullet(tf, "Out of scope (Layer 2)", "Contact mechanics, dynamic time-stepping, constitutive modeling, solver-specific mesh conditioning, curved fractures", size=10.6, space_after=4, lead_color=MUTED)

    add_fitted_image(
        s2, "fig1_system_architecture_v2.png",
        Inches(6.05), Inches(1.42), Inches(6.73), Inches(5.42),
        "Fig. 1. Overall system architecture & dual-method verification pipeline",
    )

    # Slide 3
    s3 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s3, 3,
        "3. Methodology (1/2): Dual Engines, 4-Way Gate & Post-Processing",
        "Pairing opposite reconstruction paths with an explicit four-way outcome contract eliminates silent defects.",
    )

    cw = Inches(3.92)
    ch = Inches(5.25)
    gap = Inches(0.23)
    top_c = Inches(1.50)

    c1 = add_card(s3, MARGIN_X, top_c, cw, ch, "① Dual-Engine Role Separation", NAVY)
    p = c1.paragraphs[0]
    set_run(p.add_run(), "BRep (Primary / Standard)", size=12.0, bold=True, color=BLUE)
    add_bullet(c1, None, "Bottom-up tracing via 2D plane projection, CCW faces, and directed half-edge cancellation", size=10.7, space_after=5)
    add_bullet(c1, None, "Creates edges/faces only where finite polygons meet → superior scaling for large DFNs", size=10.7, space_after=10)

    p2 = c1.add_paragraph()
    p2.space_before = Pt(8)
    p2.space_after = Pt(4)
    set_run(p2.add_run(), "BSP&Merge (Control / Oracle)", size=12.0, bold=True, color=TEAL)
    add_bullet(c1, None, "Top-down supporting-plane BSP splitting followed by coplanar cell merging", size=10.7, space_after=5)
    add_bullet(c1, None, "Orthogonal failure modes → strong cross-verification reference", size=10.7, space_after=5)
    add_bullet(c1, None, "Worst-case O(k³) intermediate convex cell growth as k increases", size=10.7, space_after=4)

    c2 = add_card(s3, MARGIN_X + cw + gap, top_c, cw, ch, "② Four-Way Outcome Rule", BLUE)
    p = c2.paragraphs[0]
    set_run(p.add_run(), "Config: ε = 10⁻⁹ m, ε_θ = 10⁻⁹ rad", size=10.5, bold=True, color=MUTED)
    p.space_after = Pt(8)

    outcomes = [
        ("SUCCESS", GREEN, "All 14 required checks pass → post-approval workflows proceed"),
        ("FAIL", RED, "Definite defect detected (overlap, open shell, invalid volume)"),
        ("UNCERTAIN", AMBER, "Predicate inside (ε, 10ε] or uncentered coords > 10⁴ m → abstain safely"),
        ("UNSUPPORTED", MUTED, "Outside active profile → explicit refusal without silent distortion"),
    ]
    for label, col, desc in outcomes:
        op = c2.add_paragraph()
        op.space_before = Pt(8)
        op.space_after = Pt(2)
        set_run(op.add_run(), f"●  {label}", size=11.6, bold=True, color=col)
        dp = c2.add_paragraph()
        dp.space_after = Pt(6)
        dp.line_spacing = 1.15
        set_run(dp.add_run(), f"    {desc}", size=10.4, color=BODY)

    c3 = add_card(s3, MARGIN_X + 2 * (cw + gap), top_c, cw, ch, "③ Post-Approval Pipeline", TEAL, BG_TEAL)
    p = c3.paragraphs[0]
    set_run(p.add_run(), "Triggered only after 14/14 PASS", size=10.5, bold=True, color=TEAL)
    p.space_after = Pt(8)

    add_bullet(c3, "Step 1. Fracture Re-Embedding", "Restore non-separating internal cracks as EmbeddedFracturePatch (zero area loss)", size=10.6, space_after=10)
    add_bullet(c3, "Step 2. OCCT Tunnel Carving", "Post-approval Boolean cut with face-role tags (ORIGINAL_EXTERIOR / JOINT_INTERFACE / EXCAVATION_FREE_FACE)", size=10.6, space_after=10)
    add_bullet(c3, "Step 3. Lineage Tracking", "Record unchanged / modified / split / removed parent–child IDs", size=10.6, space_after=10)
    add_bullet(c3, "Step 4. p4.v1 Bundle Export", "SHA-256 verified BundleResultReader + abstract SolverAdapter protocol", size=10.6, space_after=4)

    # Slide 4
    s4 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s4, 4,
        "4. Methodology (2/2): 4 Verification Pillars & 14 Checks",
        "Only candidates passing all 14 independent checks inside VerificationService are promoted to ValidatedBlockSystem.",
    )
    tf4 = make_text_left(s4, Inches(5.65))
    add_section_heading(tf4, True, "Pillar 1. Input & Geometry Integrity (3)", NAVY, 11.4, space_before=0)
    add_bullet(tf4, "1. Source schema/bounds", "Input schema validity & bounds", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "2. V–E–F incidence", "Vertex–edge–face incidence consistency", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "3. Self-intersections", "Detect self-intersecting faces/edges", size=9.6, space_after=4, indent="")

    add_section_heading(tf4, False, "Pillar 2. Topology & Closure Audit (3)", BLUE, 11.4, space_before=6)
    add_bullet(tf4, "4. Edge reversals", "Opposite pairing of half-edges (eᵢⱼ + eⱼᵢ = 0)", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "5. Pinch-aware shell closure", "Closed shells with multi-pair pinch edges", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "6. Manifold vertex neighborhoods", "Valid vertex neighborhood topology", size=9.6, space_after=4, indent="")

    add_section_heading(tf4, False, "Pillar 3. Individual Block Validity (3)", TEAL, 11.4, space_before=6)
    add_bullet(tf4, "7. Positive signed volume", "Strictly positive signed volume (V > 0)", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "8. Connectedness", "Single connected block body/boundary", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "9. Shell orientation", "Consistent outer & cavity normals", size=9.6, space_after=4, indent="")

    add_section_heading(tf4, False, "Pillar 4. Global Partition Integrity (5)", GREEN, 11.4, space_before=6)
    add_bullet(tf4, "10. Duplicate blocks", "Detect duplicated polyhedra", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "11. Interior overlaps", "Pairwise interior-volume overlap checks", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "12. 1:1 coverage bijection", "Complete, exclusive domain coverage", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "13. Volume balance", "Global conservation (ΣVᵢ = V_domain)", size=9.6, space_after=2, indent="")
    add_bullet(tf4, "14. Interface consistency", "Shared face consistency across neighbors", size=9.6, space_after=2, indent="")

    add_fitted_image(
        s4, "fig6_4pillar_verification_protocol_v2.png",
        Inches(6.35), Inches(1.42), Inches(6.43), Inches(5.42),
        "Fig. 6. Independent 14-check four-pillar verification protocol",
    )

    # Slide 5
    s5 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s5, 5,
        "5. Results (1/3): Foundational Tests & Dual-Engine Parity",
        "Real-scale tundemo_204 evaluation confirms exact 1:1 spatial and adjacency-graph isomorphism.",
    )
    tf5 = make_text_left(s5, Inches(5.25))
    add_section_heading(tf5, True, "Foundational & Invariance Verification", NAVY, 12.8)
    add_bullet(tf5, "Automated suites", "283/283 unit/regression · 59/59 system & fault-injection passed", size=10.6, space_after=5)
    add_bullet(tf5, "Invariance trials", "49 trials (order, rotation, scale, shift); |ΔV| = 0.0 m³", size=10.6, space_after=5)
    add_bullet(tf5, "Micro-resolution", "Preserves thin slabs (10⁻⁸ m), gaps (10⁻⁹ m), wedges (3×10⁻⁵°); abstains at limits", size=10.6, space_after=8)

    add_section_heading(tf5, False, "tundemo_204 Parity (26 joints, arched tunnel)", BLUE, 12.8, space_before=10)
    add_bullet(tf5, "Block counts", "Pre: 567 == 567 → Post: 557 == 557 (67 non-convex, e.g., Block #343, V/V_hull = 0.77)", size=10.6, space_after=5)
    add_bullet(tf5, "1:1 spatial matching", "3D centroid Hungarian match → exact adjacency isomorphism 1,442 / 1,442", size=10.6, space_after=5)
    add_bullet(tf5, "Numerical parity", "Median rel. vol. error 4.23×10⁻¹⁵ (max 1.52×10⁻¹²); centroid med. 4.78×10⁻¹⁵ m", size=10.6, space_after=8)

    add_section_heading(tf5, False, "Practical Value of Cross-Verification", TEAL, 12.8, space_before=10)
    add_bullet(tf5, "k = 23 defect caught", "10⁻¹⁶ rad pinch-edge bug (351 vs. 352) missed by volume checks alone was isolated via BSP&Merge", size=10.6, space_after=4)

    add_fitted_image(
        s5, "fig12_tundemo204_dual_method_parity.png",
        Inches(6.00), Inches(1.42), Inches(6.78), Inches(5.42),
        "Fig. 12. Real-scale tundemo_204 dual-method parity & Block #343",
    )

    # Slide 6
    s6 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s6, 6,
        "6. Results (2/3): Runtime Profiling & 4-Way Outcome Census",
        "In the excavation stage, Python-based 14-check re-verification (97.5%)—not OCCT carving (19.8 s)—dominates runtime.",
    )
    tf6 = make_text_left(s6, Inches(5.25))
    add_section_heading(tf6, True, "Reconstruction Runtime (k = 26, 567 blocks)", NAVY, 12.6)
    add_bullet(tf6, "BRep", "357.1 s (profile 364.3 s: geometry 145.1 s [39.8%] + verification 219.2 s [60.2%])", size=10.5, space_after=5)
    add_bullet(tf6, "BSP&Merge", "83.4 s (faster at small k, but O(k³) growth motivates BRep as primary engine)", size=10.5, space_after=8)

    add_section_heading(tf6, False, "Carving & Re-Verification (main_fjblock4)", BLUE, 12.6, space_before=10)
    add_bullet(tf6, "Total stage", "BRep 784.1 s vs. BSP&Merge 889.8 s (BRep 1.13× faster)", size=10.5, space_after=5)
    add_bullet(tf6, "Pure OCCT cut", "BRep 19.8 s vs. BSP&Merge 22.0 s", size=10.5, space_after=5)
    add_bullet(tf6, "Post-carving 14-chk", "BRep 764.3 s vs. BSP&Merge 867.7 s (97.5% of stage)", size=10.5, space_after=5)
    add_bullet(tf6, "Bundle/metrics I/O", "7.9 s vs. 9.9 s", size=10.5, space_after=8)

    add_section_heading(tf6, False, "Outcome Census (n = 134 conformance tally)", TEAL, 12.6, space_before=10)
    add_bullet(tf6, "SUCCESS", "109 (81.3%) — Valid models passing all required gates", size=10.4, space_after=3, lead_color=GREEN)
    add_bullet(tf6, "FAIL", "13 (9.7%) — Injected & compensating defects blocked", size=10.4, space_after=3, lead_color=RED)
    add_bullet(tf6, "UNCERTAIN", "8 (6.0%) — Near-tolerance cases flagged safely", size=10.4, space_after=3, lead_color=AMBER)
    add_bullet(tf6, "UNSUPPORTED", "4 (3.0%) — Out-of-scope inputs refused upfront", size=10.4, space_after=2, lead_color=MUTED)

    add_fitted_image(
        s6, "fig14_runtime_and_outcome_taxonomy.png",
        Inches(6.00), Inches(1.42), Inches(6.78), Inches(5.42),
        "Fig. 14. Runtime breakdown and four-way diagnostic outcome census",
    )

    # Slide 7
    s7 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s7, 7,
        "7. Results (3/3): External Comparison & Excavation Lineage",
        "Persistent baselines match exactly, while finite-extent OCCT carving removes virtual cuts and preserves full lineage.",
    )
    tf7 = make_text_left(s7, Inches(5.25))
    add_section_heading(tf7, True, "External Comparison (UnBlocksgen v1.0, C++/CLP)", NAVY, 12.6)
    add_bullet(tf7, "Stage 1 (5 persistent)", "Exact match on all cases (tundemo_204: 747 == 747, 8,000.0 m³)", size=10.6, space_after=6)
    add_bullet(tf7, "Stage 2 (finite extents)", "Eliminates 180 virtual cuts (747 → 567, −24.1%) & keeps rock bridges", size=10.6, space_after=6)
    add_bullet(tf7, "Stage 3 (arched tunnel)", "Same excavated volume (1,460.8 m³): Ours 557 (lineage + tags) vs. UnBlocksgen 1,103 wedges (+47.7%)", size=10.6, space_after=10)

    add_section_heading(tf7, False, "Lineage & p4.v1 Bundle Round-Trip", BLUE, 12.6, space_before=12)
    add_bullet(tf7, "Parent–child lineage", "Identical across engines: 458 unchanged, 93 modified, 3 → 6 split, 13 removed (residual 0.00 m³)", size=10.6, space_after=6)
    add_bullet(tf7, "p4.v1 round-trip", "tundemo_204 (4.07 MB, 90 ms write): SHA-256 verified, 0.0 m coordinate drift", size=10.6, space_after=6)
    add_bullet(tf7, "T05 horseshoe tunnel", "Exact remaining volume 0.89940 m³ (|ΔV| = 0.0 m³)", size=10.6, space_after=4)

    add_fitted_image(
        s7, "fig13_excavation_lineage_and_bundle.png",
        Inches(6.00), Inches(1.42), Inches(6.78), Inches(5.42),
        "Fig. 13. Excavation lineage balance & concave carving verification",
    )

    # Slide 8
    s8 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s8, 8,
        "8. Implications, Limitations & Conclusion",
        "Input preservation, dual-engine parity, 14-check verification, and p4.v1 contracts deliver end-to-end integrity.",
    )

    cw2 = Inches(5.98)
    ch2 = Inches(3.85)
    gap2 = Inches(0.27)
    top2 = Inches(1.50)

    b1 = add_card(s8, MARGIN_X, top2, cw2, ch2, "Engineering Implications", NAVY)
    add_bullet(b1, "Tunnel-exposed block ID", "99 blocks (17.77%, 3,032.830 m³ = 46.38% of remaining rock) touch EXCAVATION_FREE_FACE (417 faces, 663.45 m²) without virtual splitting", size=11.0, space_after=10)
    add_bullet(b1, "Transparent reporting", "Four-way outcome contract (n = 134) surfaces failures, uncertainty, and unsupported cases explicitly", size=11.0, space_after=10)
    add_bullet(b1, "Layer 1 ↔ Layer 2 separation", "SolverAdapter defines an abstract protocol; small-block merging and dynamics remain downstream", size=11.0, space_after=4)

    b2 = add_card(s8, MARGIN_X + cw2 + gap2, top2, cw2, ch2, "Limitations & Future Work", TEAL, BG_TEAL)
    add_bullet(b2, "Verification bottleneck", "Python predicates consume 97.5% of excavation stage → C++/Rust native acceleration is top priority", size=11.0, space_after=10)
    add_bullet(b2, "Dense-DFN scaling", "Empirical crossover benchmarks for k > 50 remain future work", size=11.0, space_after=10)
    add_bullet(b2, "Geometry & solver extensions", "Direct curved-fracture handling (e.g., UEDs) and concrete Layer 2 solver adapters left to future work", size=11.0, space_after=4)

    cb = s8.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, MARGIN_X, Inches(5.60), SLIDE_W - 2 * MARGIN_X, Inches(1.22))
    cb.adjustments[0] = 0.06
    cb.fill.solid()
    cb.fill.fore_color.rgb = NAVY
    cb.line.fill.background()

    ctb = s8.shapes.add_textbox(MARGIN_X + Inches(0.32), Inches(5.68), SLIDE_W - 2 * MARGIN_X - Inches(0.64), Inches(1.06))
    ctf = ctb.text_frame
    ctf.word_wrap = True
    ctf.vertical_anchor = MSO_ANCHOR.MIDDLE
    cp1 = ctf.paragraphs[0]
    cp1.space_after = Pt(4)
    set_run(cp1.add_run(), "Conclusion  |  ", size=13.0, bold=True, color=RGBColor(0x90, 0xCD, 0xF4))
    set_run(cp1.add_run(), "Quantitative evidence (283/283 regression · 59/59 system · 49 invariance trials · 1,442/1,442 adjacency isomorphism) establishes a trustworthy geometric & topological foundation for discontinuum modeling.", size=12.2, bold=True, color=WHITE)
    cp2 = ctf.add_paragraph()
    set_run(cp2.add_run(), "Public Repository: https://github.com/drmksong/FJN-RockBlock", size=10.2, color=RGBColor(0xCB, 0xD5, 0xE1))

    prs.save(OUT_PPTX)
    print(f"SAVED: {OUT_PPTX} ({OUT_PPTX.stat().st_size:,} bytes, {len(prs.slides)} slides)")


if __name__ == "__main__":
    build()
