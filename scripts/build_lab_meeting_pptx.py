"""Build 16:9 widescreen lab-meeting PPTX from main_fjblock4 summary."""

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
OUT_PPTX = REPO / "05. FinJointDFN" / "typst" / "lab_meeting_fjblock4.pptx"

FONT_NAME = "Apple SD Gothic Neo"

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
    # White background
    bg = slide.background.fill
    bg.solid()
    bg.fore_color.rgb = WHITE

    # Top accent bar
    bar = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0), Inches(0), SLIDE_W, Inches(0.08))
    bar.fill.solid()
    bar.fill.fore_color.rgb = NAVY
    bar.line.fill.background()

    # Slide title
    tb_title = slide.shapes.add_textbox(MARGIN_X, Inches(0.22), Inches(11.6), Inches(0.52))
    tf = tb_title.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    p = tf.paragraphs[0]
    set_run(p.add_run(), title, size=23, bold=True, color=NAVY)

    # Top-right page badge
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

    # Key message callout strip
    km = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN_X, Inches(0.80), SLIDE_W - 2 * MARGIN_X, Inches(0.46))
    km.fill.solid()
    km.fill.fore_color.rgb = BG_BANNER
    km.line.fill.background()

    # Left thick bar on callout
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
    set_run(kp.add_run(), "핵심 메시지  |  ", size=11.5, bold=True, color=BLUE)
    set_run(kp.add_run(), key_msg, size=11.5, bold=False, color=NAVY)

    # Footer line & text
    fline = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, MARGIN_X, Inches(7.06), SLIDE_W - 2 * MARGIN_X, Inches(0.015))
    fline.fill.solid()
    fline.fill.fore_color.rgb = BORDER
    fline.line.fill.background()

    ftb = slide.shapes.add_textbox(MARGIN_X, Inches(7.11), Inches(10.5), Inches(0.28))
    ftf = ftb.text_frame
    ftf.margin_left = ftf.margin_right = ftf.margin_top = ftf.margin_bottom = 0
    fp = ftf.paragraphs[0]
    set_run(fp.add_run(), "Topology-Verified 3D Rock-Block Reconstruction from Finite Fracture Networks  ·  연구실 회의 (main_fjblock4 기준)", size=9, color=MUTED)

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

    # Subtle container card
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
        set_run(cp.add_run(), caption, size=9.5, color=MUTED, italic=True)


def add_section_heading(tf, first: bool, text: str, color: RGBColor = NAVY, size: float = 13.0, space_before: float = 10):
    p = tf.paragraphs[0] if first else tf.add_paragraph()
    p.space_before = Pt(0 if first else space_before)
    p.space_after = Pt(3)
    set_run(p.add_run(), f"■  {text}", size=size, bold=True, color=color)


def add_bullet(tf, lead: str | None, text: str, size: float = 11.2, space_after: float = 4.0, indent: str = "•  ", lead_color: RGBColor = NAVY):
    p = tf.add_paragraph()
    p.space_after = Pt(space_after)
    p.line_spacing = 1.18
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
    set_run(hp.add_run(), title, size=12.5, bold=True, color=WHITE)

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

    # ------------------------------------------------------------------
    # Slide 1: 연구 목적 및 해결이 힘들었던 핵심 이슈 (+ Fig. 2)
    # ------------------------------------------------------------------
    s1 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s1, 1,
        "1. 연구 목적 및 해결이 힘들었던 핵심 이슈",
        "닫힌 다면체 추출만으로는 유효한 암반 블록 분할이 보장되지 않음. 반복되는 위상 난제를 해결하기 위해 본 연구가 필요함.",
    )
    tf = make_text_left(s1, Inches(5.35))
    add_section_heading(tf, True, "연구 목적", NAVY, 13.5)
    add_bullet(tf, None, "유한 평면 다각형 절리망(Finite DFN)에서 무결성 검증된 3D 다면체 암반 블록 재구성 프레임워크 개발", size=11.5, space_after=5)
    add_bullet(tf, None, "강제 스내핑·무검증 자가 치유로 인한 박판 붕괴 및 암교(rock bridge) 왜곡 방지", size=11.5, space_after=8)

    add_section_heading(tf, False, "해결이 힘들었던 핵심 이슈 (연구 당위성)", RED, 13.5, space_before=12)
    add_bullet(tf, "정밀도·허용오차 딜레마", "부동소수점(float64) 미세 간극으로 열린 경계(V−E+F≠2) 발생. 단일 스내핑 적용 시 유효 박판이 사라지거나 정상 암교가 봉합됨.", size=11.0, space_after=6)
    add_bullet(tf, "다중 평면 교차·핀치 엣지 모호성", "4평면 공점·3평면 공선 교차와 10⁻¹⁶ rad 미세 각도 오차로 블록 누락·중복·중첩 발생.", size=11.0, space_after=6)
    add_bullet(tf, "비관통 유한절리·고종수(g ≥ 1) 위상", "내부 절리의 매달린 모서리·가상면(phantom face) 및 관통 터널에 의한 비볼록/토러스형 위상 변화 처리 난이도 높음.", size=11.0, space_after=6)
    add_bullet(tf, "체적 보존의 맹점(보상 오류)", "총체적 오차(ΔV = 0)가 완벽히 통과해도 내부 겹침과 누락 공동이 동시에 잠복 가능함.", size=11.0, space_after=4)

    add_fitted_image(
        s1, "fig2_topological_failure_modes_hybrid.png",
        Inches(6.15), Inches(1.42), Inches(6.63), Inches(5.42),
        "Fig. 2. 3D 유한절리 블록 모델링의 대표 위상 실패 유형 (a~d)",
    )

    # ------------------------------------------------------------------
    # Slide 2: 연구 질문 (RQ1~RQ4) 및 연구 범위 (+ Fig. 1 v2)
    # ------------------------------------------------------------------
    s2 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s2, 2,
        "2. 연구 질문 (RQ1~RQ4) 및 연구 범위",
        "네 가지 핵심 검증 질문에 답하는 Layer 1 기하·위상 입력 계약(p4.v1) 구축에 집중함.",
    )
    tf = make_text_left(s2, Inches(5.30))
    add_section_heading(tf, True, "연구 질문 (Research Questions)", NAVY, 13.5)
    add_bullet(tf, "RQ1 (건전성·수밀성)", "선택적 보정 스내핑 없이 입력을 보존한 채 수밀성(watertight) 블록 경계를 구성하고, float64 한계 부근에서는 UNCERTAIN/UNSUPPORTED로 안전하게 유보할 수 있는가?", size=10.8, space_after=6.5)
    add_bullet(tf, "RQ2 (결정론·완전성)", "입력 순서·방향 인코딩·강체 좌표 변환에 불변한 유일 분할을 보장하고, 누락·중복·겹침·보상오류(ΣV = 1.000 m³) 결함을 모두 탐지할 수 있는가?", size=10.8, space_after=6.5)
    add_bullet(tf, "RQ3 (암교·내부절리 보존)", "비관통 절리의 암교 연결성과 내부 균열 면적을 가상면이나 면적 손실 없이 유지할 수 있는가?", size=10.8, space_after=6.5)
    add_bullet(tf, "RQ4 (굴착·직렬화·보고)", "오목 터널 굴착의 부모–자식 계보와 무결성 검증된 솔버 중립 번들(p4.v1)을 재현 가능하게 생성하고, 4분류 진단 결과를 투명하게 보고할 수 있는가?", size=10.8, space_after=10)

    add_section_heading(tf, False, "명시적 연구 범위", TEAL, 13.5, space_before=8)
    add_bullet(tf, "범위 내 (Layer 1)", "검증된 기하·위상 입력 계약(rockblocks-json-npz, p4.v1) 구축 및 검증", size=11.0, space_after=5, lead_color=TEAL)
    add_bullet(tf, "범위 밖 (Layer 2)", "접촉 역학 해석, 동적 시간적분, 구성모델, 솔버 맞춤형 메시 조정, 비다각형 곡면 절리 직접 해석", size=11.0, space_after=4, lead_color=MUTED)

    add_fitted_image(
        s2, "fig1_system_architecture_v2.png",
        Inches(6.05), Inches(1.42), Inches(6.73), Inches(5.42),
        "Fig. 1. 전체 시스템 아키텍처 (이중 경로 재구성 + 4대 기둥 검증 + 후처리)",
    )

    # ------------------------------------------------------------------
    # Slide 3: 연구 방법론 (1/2) — 이중 엔진 · 4분류 판정 · 후처리
    # ------------------------------------------------------------------
    s3 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s3, 3,
        "3. 연구 방법론 (1/2): 이중 엔진 · 4분류 판정 · 후처리",
        "접근 방향이 반대인 이중 엔진과 명시적 4분류 판정 규칙으로 침묵 오류(silent defect)를 차단함.",
    )

    cw = Inches(3.92)
    ch = Inches(5.25)
    gap = Inches(0.23)
    top_c = Inches(1.50)

    # Card 1: Dual Engine
    c1 = add_card(s3, MARGIN_X, top_c, cw, ch, "① 이중 엔진 역할 분리", NAVY)
    p = c1.paragraphs[0]
    set_run(p.add_run(), "BRep (표준 / 메인 엔진)", size=12.2, bold=True, color=BLUE)
    add_bullet(c1, None, "실제 유한 절리 교선·2D 투영·반모서리(half-edge) 상쇄 기반 상향식(bottom-up) 재구성", size=11.0, space_after=5)
    add_bullet(c1, None, "절리수 증가 시 실제 교차에만 면·모서리 생성 → 대규모 확장성 유리", size=11.0, space_after=10)

    p2 = c1.add_paragraph()
    p2.space_before = Pt(8)
    p2.space_after = Pt(4)
    set_run(p2.add_run(), "BSP&Merge (대조군 / 오라클)", size=12.2, bold=True, color=TEAL)
    add_bullet(c1, None, "무한 지지평면 BSP 분할 후 비실재 절단면 병합하는 하향식(top-down) 방식", size=11.0, space_after=5)
    add_bullet(c1, None, "상호 직교 실패 모드 → 교차 검증용으로 활용", size=11.0, space_after=5)
    add_bullet(c1, None, "절리수 k 증가 시 중간 볼록 셀 최악 O(k³) 폭증 한계", size=11.0, space_after=4)

    # Card 2: 4-way gate
    c2 = add_card(s3, MARGIN_X + cw + gap, top_c, cw, ch, "② 4분류 진단 규칙", BLUE)
    p = c2.paragraphs[0]
    set_run(p.add_run(), "적용 기준: ε = 10⁻⁹ m, ε_θ = 10⁻⁹ rad", size=10.8, bold=True, color=MUTED)
    p.space_after = Pt(8)

    outcomes = [
        ("SUCCESS", GREEN, "14항목 전체 통과 → 후처리 단계 진행 허용"),
        ("FAIL", RED, "겹침·열린 껍질·비정상 체적 등 명확한 결함 차단"),
        ("UNCERTAIN", AMBER, "허용오차 경계 구간((ε, 10ε], 보정 전 좌표 > 10⁴ m 등)에서 강제 판정 유보"),
        ("UNSUPPORTED", MUTED, "현재 프로파일 범위 밖 입력을 조용히 왜곡하지 않고 명시적 거부"),
    ]
    for label, col, desc in outcomes:
        op = c2.add_paragraph()
        op.space_before = Pt(8)
        op.space_after = Pt(2)
        set_run(op.add_run(), f"●  {label}", size=12.0, bold=True, color=col)
        dp = c2.add_paragraph()
        dp.space_after = Pt(6)
        dp.line_spacing = 1.18
        set_run(dp.add_run(), f"    {desc}", size=10.8, color=BODY)

    # Card 3: Post-approval pipeline
    c3 = add_card(s3, MARGIN_X + 2 * (cw + gap), top_c, cw, ch, "③ 승인 후 후처리 파이프라인", TEAL, BG_TEAL)
    p = c3.paragraphs[0]
    set_run(p.add_run(), "14항목 통과 블록만 진입 가능", size=10.8, bold=True, color=TEAL)
    p.space_after = Pt(8)

    add_bullet(c3, "Step 1. 내부절리 재삽입", "비관통 내부 균열을 EmbeddedFracturePatch로 면적 손실 없이 복원", size=11.0, space_after=10)
    add_bullet(c3, "Step 2. OCCT 오목 터널 굴착", "사후 불린 연산으로 터널 절삭. 면 역할 태그(ORIGINAL_EXTERIOR / JOINT_INTERFACE / EXCAVATION_FREE_FACE) 부여", size=11.0, space_after=10)
    add_bullet(c3, "Step 3. 부모–자식 계보 기록", "unchanged / modified / split / removed 추적", size=11.0, space_after=10)
    add_bullet(c3, "Step 4. p4.v1 번들 직렬화", "SHA-256 검증(BundleResultReader). SolverAdapter는 추상 프로토콜만 제공", size=11.0, space_after=4)

    # ------------------------------------------------------------------
    # Slide 4: 연구 방법론 (2/2) — 4대 검증 기둥 및 14개 체크 (+ Fig. 6)
    # ------------------------------------------------------------------
    s4 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s4, 4,
        "4. 연구 방법론 (2/2): 4대 검증 기둥 및 14개 검증 항목",
        "독립 VerificationService가 4대 기둥 · 14개 세부 항목을 모두 통과한 후보만 최종 승인(ValidatedBlockSystem)함.",
    )
    tf4 = make_text_left(s4, Inches(5.65))
    add_section_heading(tf4, True, "Pillar 1. 입력·기하 무결성 (3개)", NAVY, 11.8, space_before=0)
    add_bullet(tf4, "1. Source schema/bounds", "입력 스키마 및 좌표·경계 유효성", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "2. V–E–F incidence", "정점–모서리–면 연결 관계 일관성", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "3. Self-intersections", "면·모서리 간 자기교차 결함 탐지", size=9.8, space_after=4, indent="")

    add_section_heading(tf4, False, "Pillar 2. 위상·폐합 감사 (3개)", BLUE, 11.8, space_before=6)
    add_bullet(tf4, "4. Edge reversals", "공유 반모서리 방향 반전(eᵢⱼ + eⱼᵢ = 0)", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "5. Pinch-aware shell closure", "핀치 엣지 인지형 껍질 폐합 검증", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "6. Manifold vertex neighborhoods", "정점 근방 다양체 연결성 점검", size=9.8, space_after=4, indent="")

    add_section_heading(tf4, False, "Pillar 3. 개별 블록 유효성 (3개)", TEAL, 11.8, space_before=6)
    add_bullet(tf4, "7. Positive signed volume", "개별 블록 양의 부호 체적(V > 0)", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "8. Connectedness", "블록 내부·경계 단일 연결성", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "9. Shell orientation", "외측·내측 공동 껍질 법선 방향 정합", size=9.8, space_after=4, indent="")

    add_section_heading(tf4, False, "Pillar 4. 전역 분할 완전성 (5개)", GREEN, 11.8, space_before=6)
    add_bullet(tf4, "10. Duplicate blocks", "중복 생성된 블록 탐지", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "11. Interior overlaps", "서로 다른 블록 간 내부 체적 겹침 탐지", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "12. 1:1 coverage bijection", "해석 영역 전체 1:1 피복 전단사", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "13. Volume balance", "전체 암반 체적 보존(ΣVᵢ = V_domain)", size=9.8, space_after=2, indent="")
    add_bullet(tf4, "14. Interface consistency", "인접 블록 공유 경계면 정합성", size=9.8, space_after=2, indent="")

    add_fitted_image(
        s4, "fig6_4pillar_verification_protocol_v2.png",
        Inches(6.35), Inches(1.42), Inches(6.43), Inches(5.42),
        "Fig. 6. 독립 14항목 4대 검증 기둥 프로토콜",
    )

    # ------------------------------------------------------------------
    # Slide 5: 연구 결과 (1/3) — 기초 검증 및 실규모 이중 엔진 일치 (+ Fig. 12)
    # ------------------------------------------------------------------
    s5 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s5, 5,
        "5. 연구 결과 (1/3): 기초 검증 및 실규모 이중 엔진 일치",
        "tundemo_204 실규모 벤치마크에서 두 엔진 간 1:1 공간·인접 그래프 완전 동형을 입증함.",
    )
    tf5 = make_text_left(s5, Inches(5.25))
    add_section_heading(tf5, True, "기초·불변성 검증", NAVY, 13.5)
    add_bullet(tf5, "자동화 회귀", "단위/회귀 283/283, 시스템·결함주입 59/59 통과", size=11.0, space_after=5)
    add_bullet(tf5, "불변성 시험", "49회 수행(순서·회전·축척·이동), 체적 차 0.0 m³", size=11.0, space_after=5)
    add_bullet(tf5, "미세 형상 한계", "박판(10⁻⁸ m), 암교 간극(10⁻⁹ m), 예각(3×10⁻⁵°) 보존 및 한계에서 안전 유보", size=11.0, space_after=8)

    add_section_heading(tf5, False, "tundemo_204 이중 엔진 일치 (26절리, 아치 터널)", BLUE, 13.5, space_before=10)
    add_bullet(tf5, "블록 수 일치", "굴착 전 567 == 567 → 굴착 후 557 == 557 (비볼록 67개, 예: Block #343, V/V_hull = 0.77)", size=11.0, space_after=5)
    add_bullet(tf5, "1:1 공간 매칭", "3D 도심 기반 Hungarian 매칭 → 인접 그래프 1,442 / 1,442 완전 동형", size=11.0, space_after=5)
    add_bullet(tf5, "수치 정밀도", "체적 상대오차 중앙값 4.23×10⁻¹⁵ (최대 1.52×10⁻¹²), 도심 거리 중앙값 4.78×10⁻¹⁵ m", size=11.0, space_after=8)

    add_section_heading(tf5, False, "교차 검증의 실전 효과", TEAL, 13.5, space_before=10)
    add_bullet(tf5, "k = 23 결함 포착", "체적 검사만으로는 미탐지된 10⁻¹⁶ rad 미세 핀치 엣지 결함(351 vs 352)을 BSP&Merge 대조로 발견·수정함.", size=11.0, space_after=4)

    add_fitted_image(
        s5, "fig12_tundemo204_dual_method_parity.png",
        Inches(6.00), Inches(1.42), Inches(6.78), Inches(5.42),
        "Fig. 12. tundemo_204 이중 엔진 일치 및 비볼록 블록 #343",
    )

    # ------------------------------------------------------------------
    # Slide 6: 연구 결과 (2/3) — 계산 비용 및 4분류 진단 분포 (+ Fig. 14)
    # ------------------------------------------------------------------
    s6 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s6, 6,
        "6. 연구 결과 (2/3): 계산 비용 및 4분류 진단 분포",
        "굴착 단계의 주 병목은 OCCT 불린 연산(19.8 s)이 아니라 Python 기반 독립 14항목 재검증(97.5%)임.",
    )
    tf6 = make_text_left(s6, Inches(5.25))
    add_section_heading(tf6, True, "재구성 비용 (k = 26, 567블록)", NAVY, 13.5)
    add_bullet(tf6, "BRep", "357.1 s (별도 프로파일링 364.3 s: 순수 기하 145.1 s [39.8%] + 독립 검증 219.2 s [60.2%])", size=11.0, space_after=5)
    add_bullet(tf6, "BSP&Merge", "83.4 s (소규모 k에서는 빠르나, 고밀도 절리 확장성 때문에 BRep을 표준 엔진으로 채택)", size=11.0, space_after=8)

    add_section_heading(tf6, False, "터널 굴착 및 재검증 비용 (main_fjblock4 최신)", BLUE, 13.5, space_before=10)
    add_bullet(tf6, "전체 굴착 단계", "BRep 784.1 s vs. BSP&Merge 889.8 s (BRep 1.13× 빠름)", size=11.0, space_after=5)
    add_bullet(tf6, "순수 OCCT 절삭", "BRep 19.8 s vs. BSP&Merge 22.0 s", size=11.0, space_after=5)
    add_bullet(tf6, "사후 14항목 재검증", "BRep 764.3 s vs. BSP&Merge 867.7 s (전체 97.5% 점유)", size=11.0, space_after=5)
    add_bullet(tf6, "결과 내보내기", "p4.v1 번들 등 7.9 s vs. 9.9 s", size=11.0, space_after=8)

    add_section_heading(tf6, False, "4분류 진단 부합 집계 (n = 134)", TEAL, 13.5, space_before=10)
    add_bullet(tf6, "SUCCESS", "109건 (81.3%) — 유효 모델 전항목 통과", size=10.8, space_after=3, lead_color=GREEN)
    add_bullet(tf6, "FAIL", "13건 (9.7%) — 결함 주입·보상 오류 차단", size=10.8, space_after=3, lead_color=RED)
    add_bullet(tf6, "UNCERTAIN", "8건 (6.0%) — 정밀도 경계 조건 안전 유보", size=10.8, space_after=3, lead_color=AMBER)
    add_bullet(tf6, "UNSUPPORTED", "4건 (3.0%) — 범위 밖 입력 명시적 거부", size=10.8, space_after=2, lead_color=MUTED)

    add_fitted_image(
        s6, "fig14_runtime_and_outcome_taxonomy.png",
        Inches(6.00), Inches(1.42), Inches(6.78), Inches(5.42),
        "Fig. 14. 계산 비용 프로파일링 및 4분류 진단 분포",
    )

    # ------------------------------------------------------------------
    # Slide 7: 연구 결과 (3/3) — 외부 비교 및 굴착 계보 보존 (+ Fig. 13)
    # ------------------------------------------------------------------
    s7 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s7, 7,
        "7. 연구 결과 (3/3): 외부 비교 및 굴착 계보 보존",
        "무한절리 기준선에서는 외부 도구와 정확히 일치하며, 유한절리·오목 터널에서는 가상 분할 없는 계보 보존 이점을 정량화함.",
    )
    tf7 = make_text_left(s7, Inches(5.25))
    add_section_heading(tf7, True, "외부 비교 (UnBlocksgen v1.0, C++/Coin-OR CLP)", NAVY, 13.0)
    add_bullet(tf7, "Stage 1 (무한절리 5종)", "전 케이스 완전 일치. tundemo_204: 747 == 747 (8,000.0 m³)", size=11.0, space_after=6)
    add_bullet(tf7, "Stage 2 (유한절리 복원)", "가상 절단 −180개 제거(747 → 567, −24.1%) 및 비관통 암교 보존", size=11.0, space_after=6)
    add_bullet(tf7, "Stage 3 (아치 터널 굴착)", "굴착 체적 1,460.8 m³ 동일. 제안 557개(계보·면 역할 태그 보존) vs. UnBlocksgen 1,103개(웨지 분할, +47.7%)", size=11.0, space_after=10)

    add_section_heading(tf7, False, "굴착 계보 및 p4.v1 직렬화 검증", BLUE, 13.0, space_before=12)
    add_bullet(tf7, "부모–자식 계보", "BRep/BSP&Merge 동일: 유지 458, 수정 93, 분할 3 → 6, 제거 13 (총체적 잔차 0.00 m³)", size=11.0, space_after=6)
    add_bullet(tf7, "p4.v1 번들 왕복 검증", "tundemo_204 (4.07 MB, 90 ms 기록): SHA-256 무결성 검증 및 정점 좌표 왕복 오차 0.0 m 확인", size=11.0, space_after=6)
    add_bullet(tf7, "T05 말굽형 터널", "해석해 잔존 체적 0.89940 m³ 정확 일치(|ΔV| = 0.0 m³)", size=11.0, space_after=4)

    add_fitted_image(
        s7, "fig13_excavation_lineage_and_bundle.png",
        Inches(6.00), Inches(1.42), Inches(6.78), Inches(5.42),
        "Fig. 13. 터널 굴착 계보 및 오목 터널 절삭 검증",
    )

    # ------------------------------------------------------------------
    # Slide 8: 연구결과의 의미 · 한계 및 결론
    # ------------------------------------------------------------------
    s8 = prs.slides.add_slide(blank)
    add_header_and_footer(
        s8, 8,
        "8. 연구결과의 의미 · 한계 및 결론",
        "입력 보존·이중 엔진 교차 검증·독립 14항목 게이트·p4.v1 계약을 통합해 종단 간 무결성을 달성함.",
    )

    cw2 = Inches(5.98)
    ch2 = Inches(3.85)
    gap2 = Inches(0.27)
    top2 = Inches(1.50)

    b1 = add_card(s8, MARGIN_X, top2, cw2, ch2, "연구결과의 공학적 의미", NAVY)
    add_bullet(b1, "터널 노출 블록 직접 식별", "가상 분할 없이 EXCAVATION_FREE_FACE 접촉 블록 99개(17.77%, 3,032.830 m³, 잔존 체적의 46.38%) 및 굴착면 417개(663.45 m²) 추출", size=11.5, space_after=10)
    add_bullet(b1, "투명한 신뢰도 보고", "실패·불확실·미지원을 숨기지 않는 4분류 계약(n = 134)으로 하류 해석의 침묵 오류 방지", size=11.5, space_after=10)
    add_bullet(b1, "Layer 1 ↔ Layer 2 책임 분리", "SolverAdapter는 추상 프로토콜로 한정하고, 소블록 병합·동적 해석은 후속 솔버 계층에 위임함.", size=11.5, space_after=4)

    b2 = add_card(s8, MARGIN_X + cw2 + gap2, top2, cw2, ch2, "한계 및 향후 과제", TEAL, BG_TEAL)
    add_bullet(b2, "검증 술어 병목 해소", "Python 검증 술어가 굴착 단계 시간의 97.5%를 점유 → C++/Rust 네이티브 가속 최우선 과제", size=11.5, space_after=10)
    add_bullet(b2, "고밀도 확장성 벤치마크", "k > 50 고밀도 절리망에서 BRep vs. BSP&Merge 교차점 정량 실험 미수행", size=11.5, space_after=10)
    add_bullet(b2, "입력 일반화 및 솔버 연동", "곡면 절리(UED 등) 직접 처리 및 실제 Layer 2 솔버 어댑터 연동은 후속 연구로 남김.", size=11.5, space_after=4)

    # Bottom Conclusion banner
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
    set_run(cp1.add_run(), "결론  |  ", size=13.5, bold=True, color=RGBColor(0x90, 0xCD, 0xF4))
    set_run(cp1.add_run(), "정량적 검증 증거(283/283 회귀 · 59/59 시스템 · 49회 불변성 · 1,442/1,442 인접 그래프 동형)와 공개 저장소를 통해 후속 불연속체 수치해석의 신뢰 가능한 기하·위상 토대를 제공함.", size=12.8, bold=True, color=WHITE)
    cp2 = ctf.add_paragraph()
    set_run(cp2.add_run(), "공개 코드: https://github.com/drmksong/FJN-RockBlock", size=10.5, color=RGBColor(0xCB, 0xD5, 0xE1))

    prs.save(OUT_PPTX)
    print(f"SAVED: {OUT_PPTX} ({OUT_PPTX.stat().st_size:,} bytes, {len(prs.slides)} slides)")


if __name__ == "__main__":
    build()
