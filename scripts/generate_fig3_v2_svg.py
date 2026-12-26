"""Generate Figure 3 v2 as a pure, Affinity-editable vector SVG.

Matches Fig. 3 / Fig. 1 v2 outer boxes & pale ice-blue palette, while coloring
the fracture patches, closed faces, and polyhedral blocks INSIDE the boxes in
Fig. 2's crimson-coral palette.
"""

from __future__ import annotations

import math
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np

REPO = Path(__file__).resolve().parents[1]
SVG_OUT = REPO / "05. FinJointDFN" / "typst" / "images" / "fig3_brep_topological_hierarchy_v2.svg"

FONT = "Arial, Helvetica, sans-serif"
W = 465.84
H = 296.0

# Outer boxes & arrows — matched to Fig. 3 & Fig. 1 v2
NAVY = "#111827"
BODY = "#1F2937"
FRAME_STROKE = "#2B3E50"
PANEL_HDR_FILL = "#E4EDF7"
STAGE_FILL = "#EBF2FA"
STAGE_STROKE = "#334E68"
SUB_FILL = "#F7F9FC"
SUB_STROKE = "#7B8B9E"
ARROW_BLUE_FILL = "#4A7EC7"
ARROW_BLUE_STROKE = "#244675"
FOOTER_FILL = "#F8FAFC"

# Plane & trace accents (slate-blue / teal)
PLANE_FILL = "#E2ECF7"
PLANE_STROKE = "#4A6F9B"
TRACE_TEAL = "#1F7A82"

# Inner blocks, faces, and fracture patches — Fig. 2 crimson-coral palette
CORAL_LIGHT = "#F6DFDF"
CORAL_MID = "#EBC0C0"
CORAL_DEEP = "#DC9D9D"
RED = "#C83737"
RED_DARK = "#8F2424"
RED_MID = "#B03434"


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def clip_polygon_by_plane(poly: list[np.ndarray], normal: np.ndarray, offset: float, tol: float = 1e-9) -> list[np.ndarray]:
    if not poly:
        return []
    out: list[np.ndarray] = []
    n_pts = len(poly)
    for i in range(n_pts):
        a = poly[i]
        b = poly[(i + 1) % n_pts]
        da = float(np.dot(normal, a)) - offset
        db = float(np.dot(normal, b)) - offset
        in_a = da <= tol
        in_b = db <= tol
        if in_a and in_b:
            out.append(b)
        elif in_a and not in_b:
            t = da / (da - db)
            out.append(a + t * (b - a))
        elif not in_a and in_b:
            t = da / (da - db)
            out.append(a + t * (b - a))
            out.append(b)
    cleaned: list[np.ndarray] = []
    for p in out:
        if not cleaned or np.linalg.norm(p - cleaned[-1]) > 1e-7:
            cleaned.append(p)
    if len(cleaned) >= 2 and np.linalg.norm(cleaned[0] - cleaned[-1]) <= 1e-7:
        cleaned.pop()
    return cleaned if len(cleaned) >= 3 else []


def make_convex_polyhedron(halfspaces: list[tuple[np.ndarray, float]]) -> list[tuple[list[np.ndarray], np.ndarray]]:
    hs = [(normalize(np.asarray(n, float)), float(d) / float(np.linalg.norm(n))) for n, d in halfspaces]
    faces: list[tuple[list[np.ndarray], np.ndarray]] = []
    R = 10.0
    for i, (ni, di) in enumerate(hs):
        ref = np.array([0.0, 0.0, 1.0]) if abs(ni[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
        u = normalize(np.cross(ni, ref))
        v = normalize(np.cross(ni, u))
        c = ni * di
        poly = [c - R * u - R * v, c + R * u - R * v, c + R * u + R * v, c - R * u + R * v]
        for j, (nj, dj) in enumerate(hs):
            if i == j:
                continue
            poly = clip_polygon_by_plane(poly, nj, dj)
            if not poly:
                break
        if len(poly) >= 3:
            n_est = np.cross(poly[1] - poly[0], poly[2] - poly[0])
            if np.dot(n_est, ni) < 0:
                poly = list(reversed(poly))
            area = sum(0.5 * np.linalg.norm(np.cross(poly[k] - poly[0], poly[k + 1] - poly[0])) for k in range(1, len(poly) - 1))
            if area > 1e-6:
                faces.append((poly, ni))
    return faces


def chamfered_block_halfspaces(half: float = 0.72, ch: float = 1.06):
    hs = []
    for n in [[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]]:
        hs.append((np.array(n, float), half))
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                hs.append((normalize(np.array([sx, sy, sz], float)), ch))
    for sx in (-1, 1):
        for sz in (-1, 1):
            hs.append((normalize(np.array([sx, 0, sz], float)), half * 1.32))
    return hs


def make_camera(az_deg: float, el_deg: float):
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    view = np.array([math.cos(el) * math.cos(az), math.cos(el) * math.sin(az), math.sin(el)])
    right = normalize(np.cross(np.array([0.0, 0.0, 1.0]), view))
    up = normalize(np.cross(view, right))
    return right, up, view


def project_pt(p: np.ndarray, cam, cx: float, cy: float, scale: float) -> tuple[float, float, float]:
    right, up, view = cam
    return (
        cx + float(np.dot(p, right)) * scale,
        cy - float(np.dot(p, up)) * scale,
        float(np.dot(p, view)),
    )


def pts_str(pts2d: list[tuple[float, float]]) -> str:
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in pts2d)


def polygon_hatch_lines(poly2d: list[tuple[float, float]], spacing: float = 3.2, angle_deg: float = -45.0) -> list[tuple[float, float, float, float]]:
    th = math.radians(angle_deg)
    dx, dy = math.cos(th), math.sin(th)
    nx, ny = -dy, dx
    projs = [x * nx + y * ny for x, y in poly2d]
    pmin, pmax = min(projs), max(projs)
    segs: list[tuple[float, float, float, float]] = []
    val = pmin + spacing * 0.5
    n_pts = len(poly2d)
    while val < pmax:
        hits: list[float] = []
        for i in range(n_pts):
            x1, y1 = poly2d[i]
            x2, y2 = poly2d[(i + 1) % n_pts]
            d1 = x1 * nx + y1 * ny - val
            d2 = x2 * nx + y2 * ny - val
            if (d1 < 0 and d2 >= 0) or (d2 < 0 and d1 >= 0):
                t = d1 / (d1 - d2)
                ix = x1 + t * (x2 - x1)
                iy = y1 + t * (y2 - y1)
                hits.append(ix * dx + iy * dy)
        hits.sort()
        for k in range(0, len(hits) - 1, 2):
            s0, s1 = hits[k], hits[k + 1]
            if s1 - s0 > 0.6:
                segs.append((val * nx + s0 * dx, val * ny + s0 * dy, val * nx + s1 * dx, val * ny + s1 * dy))
        val += spacing
    return segs


def clip_polygon_2d_halfplane(poly: list[tuple[float, float]], a: float, b: float, c: float) -> list[tuple[float, float]]:
    """Keep points where a*x + b*y <= c."""
    if not poly:
        return []
    out: list[tuple[float, float]] = []
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        d1 = a * x1 + b * y1 - c
        d2 = a * x2 + b * y2 - c
        in1 = d1 <= 1e-9
        in2 = d2 <= 1e-9
        if in1 and in2:
            out.append((x2, y2))
        elif in1 and not in2:
            t = d1 / (d1 - d2)
            out.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
        elif not in1 and in2:
            t = d1 / (d1 - d2)
            out.append((x1 + t * (x2 - x1), y1 + t * (y2 - y1)))
            out.append((x2, y2))
    return out


def down_arrow(cx: float, y1: float, y2: float, shaft_w: float = 6.2, head_w: float = 13.0, head_h: float = 5.0) -> str:
    hw = shaft_w / 2.0
    hhw = head_w / 2.0
    ym = y2 - head_h
    pts = [
        (cx - hw, y1), (cx + hw, y1), (cx + hw, ym), (cx + hhw, ym),
        (cx, y2), (cx - hhw, ym), (cx - hw, ym),
    ]
    return f'<polygon points="{pts_str(pts)}" fill="{ARROW_BLUE_FILL}" stroke="{ARROW_BLUE_STROKE}" stroke-width="0.75" stroke-linejoin="round"/>'


def shade_coral(normal: np.ndarray, light: np.ndarray) -> str:
    t = 0.5 + 0.5 * float(np.dot(normal, light))
    # Map to Fig. 2 crimson-coral palette (#DC9D9D .. #F7E2E2)
    r = int(round(218 + t * 29))
    g = int(round(156 + t * 70))
    b = int(round(156 + t * 70))
    return f"#{r:02X}{g:02X}{b:02X}"


# ---------------------------------------------------------------------------
# Panel (a): Geometric Transformation
# ---------------------------------------------------------------------------
def draw_panel_a(add) -> None:
    add('  <g id="panel_a">')
    add(f'    <rect x="4" y="22" width="228" height="270" fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(f'    <rect x="4" y="22" width="228" height="19" fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(f'    <text x="118" y="34.5" text-anchor="middle" font-size="8.4" font-weight="bold" fill="{NAVY}">Panel (a) Geometric Transformation</text>')

    # --- Left sub-diagram: 3D Global Coordinates + Tilted Planar Finite Fracture ---
    ox, oy = 52.0, 174.0
    add(f'    <line x1="{ox}" y1="{oy}" x2="{ox}" y2="80" stroke="{NAVY}" stroke-width="0.9" marker-end="url(#arr_blk)"/>')
    add(f'    <line x1="{ox}" y1="{oy}" x2="108" y2="{oy}" stroke="{NAVY}" stroke-width="0.9" marker-end="url(#arr_blk)"/>')
    add(f'    <line x1="{ox}" y1="{oy}" x2="17" y2="206" stroke="{NAVY}" stroke-width="0.9" marker-end="url(#arr_blk)"/>')
    add(f'    <text x="48" y="75" font-size="7.2" font-weight="bold" fill="{NAVY}">Z</text>')
    add(f'    <text x="111" y="176.5" font-size="7.2" font-weight="bold" fill="{NAVY}">Y</text>')
    add(f'    <text x="9.5" y="211" font-size="7.2" font-weight="bold" fill="{NAVY}">X</text>')

    add(f'    <text x="47" y="92" text-anchor="end" font-size="6.05" fill="{BODY}">Global</text>')
    add(f'    <text x="47" y="99.6" text-anchor="end" font-size="6.05" fill="{BODY}">Coordinates</text>')
    add(f'    <text x="47" y="107.2" text-anchor="end" font-size="6.05" fill="{BODY}">(X, Y, Z)</text>')

    # Tilted supporting plane (slate-blue translucent frame)
    plane_pts = [(16, 152), (96, 86), (96, 180), (16, 238)]
    add(f'    <polygon points="{pts_str(plane_pts)}" fill="{PLANE_FILL}" fill-opacity="0.58" stroke="{PLANE_STROKE}" stroke-width="0.85"/>')

    # 12-sided discretized elliptical planar fracture polygon on the tilted plane
    cx_e, cy_e = 56.0, 160.0
    ang_tilt = math.radians(-58.0)
    a_maj, b_min = 43.0, 19.5
    poly3d_2d = []
    for k in range(12):
        th = 2.0 * math.pi * k / 12.0
        lx = a_maj * math.cos(th)
        ly = b_min * math.sin(th)
        px = cx_e + lx * math.cos(ang_tilt) - ly * math.sin(ang_tilt)
        py = cy_e + lx * math.sin(ang_tilt) + ly * math.cos(ang_tilt)
        poly3d_2d.append((px, py))
    add(f'    <polygon points="{pts_str(poly3d_2d)}" fill="{CORAL_MID}" fill-opacity="0.72" stroke="{RED_MID}" stroke-width="1.15" stroke-linejoin="round"/>')
    for vx, vy in poly3d_2d:
        add(f'    <circle cx="{vx:.2f}" cy="{vy:.2f}" r="1.2" fill="{RED}"/>')

    # Origin marker (same size as boundary vertices)
    add(f'    <circle cx="{cx_e}" cy="{cy_e}" r="1.2" fill="{RED_DARK}"/>')
    add(f'    <text x="{cx_e + 3.2:.2f}" y="{cy_e + 1.8:.2f}" font-size="6.0" fill="{RED_DARK}">origin</text>')

    # Callout for planar finite fracture
    add(f'    <path d="M 79,233 Q 73,216 69,197" fill="none" stroke="{RED_MID}" stroke-width="0.75" marker-end="url(#arr_red)"/>')
    add(f'    <text x="60" y="244" text-anchor="middle" font-size="6.5" font-weight="bold" fill="{NAVY}">Planar Finite Fracture</text>')
    add(f'    <text x="60" y="252.5" text-anchor="middle" font-size="6.05" fill="{BODY}">(finite polygonal patch)</text>')

    # --- Curved transformation arrow between 3D and 2D ---
    add(f'    <path d="M 97,108 Q 124,95 151,116" fill="none" stroke="{PLANE_STROKE}" stroke-width="1.35" marker-end="url(#arr_slate)"/>')
    add(f'    <text x="128" y="75.0" text-anchor="middle" font-size="6.2" font-weight="bold" fill="{NAVY}">Local Orthonormal</text>')
    add(f'    <text x="128" y="83.3" text-anchor="middle" font-size="6.2" font-weight="bold" fill="{NAVY}">Frame (u, v)</text>')
    add(f'    <text x="128" y="92.0" text-anchor="middle" font-size="6.1" fill="{PLANE_STROKE}">Matrix M<tspan dy="1.3" font-size="4.6">e</tspan><tspan dy="-1.3"></tspan></text>')

    # --- Right sub-diagram: Local 2D Plane (u, v) + Clipped Intersection Polygon ---
    u0, v0 = 136.0, 210.0
    add(f'    <line x1="{u0}" y1="{v0}" x2="216" y2="{v0}" stroke="{NAVY}" stroke-width="0.85" marker-end="url(#arr_blk)"/>')
    add(f'    <line x1="{u0}" y1="{v0}" x2="{u0}" y2="112" stroke="{NAVY}" stroke-width="0.85" marker-end="url(#arr_blk)"/>')
    add(f'    <text x="219" y="{v0 + 2.5:.1f}" font-size="7.2" font-weight="bold" fill="{NAVY}">u</text>')
    add(f'    <text x="{u0 - 6.5:.1f}" y="114.5" font-size="7.2" font-weight="bold" fill="{NAVY}">v</text>')

    # Discretized fracture polygon in local (u, v)
    ec_u, ec_v = 169.0, 162.0
    etilt = math.radians(-62.0)
    ea, eb = 44.0, 22.0
    local_poly = []
    for k in range(20):
        th = 2.0 * math.pi * k / 20.0
        lx = ea * math.cos(th)
        ly = eb * math.sin(th)
        px = ec_u + lx * math.cos(etilt) - ly * math.sin(etilt)
        py = ec_v + lx * math.sin(etilt) + ly * math.cos(etilt)
        local_poly.append((px, py))

    # Two parallel-ish cutting trace lines: n·(x,y) in [c1, c2]
    n_vec = normalize(np.array([0.88, -0.47]))
    d_mid = n_vec[0] * ec_u + n_vec[1] * ec_v
    hw = 10.5
    clipped = clip_polygon_2d_halfplane(local_poly, n_vec[0], n_vec[1], d_mid + hw)
    clipped = clip_polygon_2d_halfplane(clipped, -n_vec[0], -n_vec[1], -(d_mid - hw))

    # Draw dashed full fracture polygon first
    add(f'    <polygon points="{pts_str(local_poly)}" fill="{CORAL_LIGHT}" fill-opacity="0.38" stroke="{RED_MID}" stroke-width="0.9" stroke-dasharray="2.8,2.0"/>')

    # Draw clipped intersection polygon in Fig. 2 crimson-coral + fine diagonal vector hatch
    add(f'    <polygon points="{pts_str(clipped)}" fill="{CORAL_MID}" fill-opacity="0.80" stroke="{RED}" stroke-width="1.0" stroke-linejoin="round"/>')
    for x0, y0, x1, y1 in polygon_hatch_lines(clipped, spacing=3.3, angle_deg=-42.0):
        add(f'    <line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{RED_DARK}" stroke-width="0.40" opacity="0.48"/>')

    # Two crisp intersecting trace lines in slate-teal
    t_dir = np.array([-n_vec[1], n_vec[0]])
    for sgn in (-1.0, 1.0):
        c_pt = np.array([ec_u, ec_v]) + sgn * hw * n_vec
        p1 = c_pt - 52.0 * t_dir
        p2 = c_pt + 52.0 * t_dir
        add(f'    <line x1="{p1[0]:.2f}" y1="{p1[1]:.2f}" x2="{p2[0]:.2f}" y2="{p2[1]:.2f}" stroke="{TRACE_TEAL}" stroke-width="1.25"/>')

    # Find exact 4 intersection points along the two trace lines on the boundary of clipped
    int_pts = []
    for sgn in (-1.0, 1.0):
        target = d_mid + sgn * hw
        on_line = [p for p in clipped if abs(n_vec[0] * p[0] + n_vec[1] * p[1] - target) < 0.15]
        if len(on_line) >= 2:
            on_line.sort(key=lambda p: p[0] * t_dir[0] + p[1] * t_dir[1])
            int_pts.extend([on_line[0], on_line[-1]])
    for ix, iy in int_pts:
        add(f'    <circle cx="{ix:.2f}" cy="{iy:.2f}" r="2.35" fill="{RED}" stroke="#FFFFFF" stroke-width="0.65"/>')

    # Labels on Panel (a) right sub-diagram
    add(f'    <text x="196" y="106" text-anchor="middle" font-size="6.4" font-weight="bold" fill="{TRACE_TEAL}">Local Plane</text>')
    add(f'    <text x="196" y="114" text-anchor="middle" font-size="6.4" fill="{TRACE_TEAL}">(u, v) Traces</text>')

    if len(int_pts) >= 4:
        p_right = max(int_pts, key=lambda p: p[0])
        add(f'    <path d="M 211,175 Q 209,165 {p_right[0]+3.2:.1f},{p_right[1]+1.5:.1f}" fill="none" stroke="{TRACE_TEAL}" stroke-width="0.7" marker-end="url(#arr_teal)"/>')
        add(f'    <text x="211" y="182.8" text-anchor="middle" font-size="6.0" fill="{NAVY}">2D Intersect.</text>')
        add(f'    <text x="211" y="190.0" text-anchor="middle" font-size="6.0" fill="{NAVY}">Vertices</text>')

    add(f'    <path d="M 159,230 Q 163,200 167,174" fill="none" stroke="{RED_MID}" stroke-width="0.75" marker-end="url(#arr_red)"/>')
    add(f'    <text x="159" y="244" text-anchor="middle" font-size="6.5" font-weight="bold" fill="{NAVY}">Clipped Intersection</text>')
    add(f'    <text x="159" y="252.5" text-anchor="middle" font-size="6.5" font-weight="bold" fill="{NAVY}">Polygon</text>')

    # Subtle bottom explanatory note inside Panel (a) matching balance of Panel (b)
    add(f'    <rect x="11" y="264" width="214" height="22" rx="3.5" fill="{FOOTER_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.75"/>')
    add(f'    <text x="118" y="273.3" text-anchor="middle" font-size="6.0" fill="{BODY}"><tspan font-weight="bold" fill="{NAVY}">Exact 2D Clipping:</tspan> Planar polygon input projected to local (u, v)</text>')
    add(f'    <text x="118" y="281.8" text-anchor="middle" font-size="6.0" fill="{BODY}">to minimize 3D floating-point drift before face tracing.</text>')
    add('  </g>')


# ---------------------------------------------------------------------------
# Panel (b): 4-Tier B-Rep Topological Hierarchy
# ---------------------------------------------------------------------------
def draw_panel_b(add) -> None:
    add('  <g id="panel_b">')
    add(f'    <rect x="238" y="22" width="224" height="270" fill="#FFFFFF" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(f'    <rect x="238" y="22" width="224" height="19" fill="{PANEL_HDR_FILL}" stroke="{FRAME_STROKE}" stroke-width="1.0"/>')
    add(f'    <text x="350" y="34.5" text-anchor="middle" font-size="8.4" font-weight="bold" fill="{NAVY}">Panel (b) 4-Tier B-Rep Topological Hierarchy</text>')

    # --- Tier 1: Vertices (V) ---
    add('    <g id="tier1_vertices">')
    add(f'      <rect x="245" y="47" width="210" height="44" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="350" y="57.2" text-anchor="middle" font-size="7.6" font-weight="bold" fill="{NAVY}">1. Vertices (V)</text>')

    add(f'      <rect x="251" y="61.5" width="95" height="24.5" rx="3.5" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    add(f'      <text x="298.5" y="70.5" text-anchor="middle" font-size="6.45" fill="{NAVY}">3D Spatial Coordinates</text>')
    add(f'      <circle cx="277" cy="79.2" r="2.3" fill="{ARROW_BLUE_FILL}" stroke="{ARROW_BLUE_STROKE}" stroke-width="0.5"/>')
    add(f'      <text x="303" y="81.3" text-anchor="middle" font-size="6.35" fill="{BODY}">(x<tspan dy="1.2" font-size="4.6">i</tspan><tspan dy="-1.2">, y</tspan><tspan dy="1.2" font-size="4.6">i</tspan><tspan dy="-1.2">, z</tspan><tspan dy="1.2" font-size="4.6">i</tspan><tspan dy="-1.2">)</tspan></text>')

    add(f'      <rect x="354" y="61.5" width="95" height="24.5" rx="3.5" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    add(f'      <text x="401.5" y="70.5" text-anchor="middle" font-size="6.45" fill="{NAVY}">Local Coordinates</text>')
    add(f'      <circle cx="384" cy="79.2" r="2.3" fill="{RED}" stroke="{RED_DARK}" stroke-width="0.5"/>')
    add(f'      <text x="404" y="81.3" text-anchor="middle" font-size="6.35" fill="{BODY}">(u<tspan dy="1.2" font-size="4.6">i</tspan><tspan dy="-1.2">, v</tspan><tspan dy="1.2" font-size="4.6">i</tspan><tspan dy="-1.2">)</tspan></text>')
    add('    </g>')

    add('    ' + down_arrow(350.0, 91.6, 102.2))

    # --- Tier 2: Opposite Directed Edges (E) ---
    add('    <g id="tier2_edges">')
    add(f'      <rect x="245" y="103" width="210" height="44" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="350" y="113.2" text-anchor="middle" font-size="7.6" font-weight="bold" fill="{NAVY}">2. Directed Edges (E)</text>')

    add(f'      <rect x="251" y="117.5" width="95" height="24.5" rx="3.5" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    add(f'      <text x="298.5" y="126.2" text-anchor="middle" font-size="6.4" fill="{NAVY}">Directed Edge (e<tspan dy="1.2" font-size="4.6">ij</tspan><tspan dy="-1.2">)</tspan></text>')
    add(f'      <line x1="270" y1="134.2" x2="327" y2="134.2" stroke="{RED_MID}" stroke-width="1.2" marker-end="url(#arr_red)"/>')
    add(f'      <circle cx="270" cy="134.2" r="2.2" fill="{RED}" stroke="{RED_DARK}" stroke-width="0.4"/>')
    add(f'      <circle cx="327" cy="134.2" r="2.2" fill="{RED}" stroke="{RED_DARK}" stroke-width="0.4"/>')
    add(f'      <text x="260.0" y="136.3" font-size="6.0" fill="{BODY}">v<tspan dy="1.1" font-size="4.4">i</tspan><tspan dy="-1.1"></tspan></text>')
    add(f'      <text x="331.5" y="136.3" font-size="6.0" fill="{BODY}">v<tspan dy="1.1" font-size="4.4">j</tspan><tspan dy="-1.1"></tspan></text>')

    add(f'      <rect x="354" y="117.5" width="95" height="24.5" rx="3.5" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')
    add(f'      <text x="401.5" y="126.2" text-anchor="middle" font-size="6.4" fill="{NAVY}">Opposite Pair (e<tspan dy="1.2" font-size="4.6">ij</tspan><tspan dy="-1.2">, e</tspan><tspan dy="1.2" font-size="4.6">ji</tspan><tspan dy="-1.2">)</tspan></text>')
    add(f'      <line x1="368" y1="132.2" x2="432" y2="132.2" stroke="{RED_MID}" stroke-width="1.15" marker-end="url(#arr_red)"/>')
    add(f'      <line x1="432" y1="137.0" x2="368" y2="137.0" stroke="{FRAME_STROKE}" stroke-width="1.15" marker-end="url(#arr_blk)"/>')
    add(f'      <text x="358.8" y="134.0" font-size="6.0" fill="{RED_DARK}">e<tspan dy="1.0" font-size="4.4">ij</tspan><tspan dy="-1.0"></tspan></text>')
    add(f'      <text x="434.5" y="138.8" font-size="6.0" fill="{NAVY}">e<tspan dy="1.0" font-size="4.4">ji</tspan><tspan dy="-1.0"></tspan></text>')
    add('    </g>')

    # Split downward arrows to Tier 3 & Tier 4
    add('    ' + down_arrow(295.0, 147.6, 158.2))
    add('    ' + down_arrow(405.0, 147.6, 158.2))

    # --- Tier 3: Closed Faces (F) — Crimson-Coral Patch ---
    add('    <g id="tier3_faces">')
    add(f'      <rect x="245" y="159" width="102" height="99" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="296" y="169.5" text-anchor="middle" font-size="7.3" font-weight="bold" fill="{NAVY}">3. Closed Faces (F)</text>')
    add(f'      <rect x="250" y="174" width="92" height="79" rx="3.5" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')

    # Heptagon CCW face patch in Fig. 2 crimson-coral
    fcx, fcy, fr = 296.0, 214.0, 31.0
    face_pts = []
    for k in range(7):
        ang = math.radians(-90 + k * (360 / 7))
        rr = fr * (0.94 if k % 2 == 1 else 1.02)
        face_pts.append((fcx + rr * math.cos(ang), fcy + rr * math.sin(ang)))
    add(f'      <polygon points="{pts_str(face_pts)}" fill="{CORAL_LIGHT}" stroke="{RED_MID}" stroke-width="0.7" stroke-linejoin="round"/>')
    # Directed CCW arrows along each edge
    n_f = len(face_pts)
    for k in range(n_f):
        p0 = face_pts[k]
        p1 = face_pts[(k - 1) % n_f]  # visual CCW on screen (y-down)
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        a = (p0[0] + 0.08 * dx, p0[1] + 0.08 * dy)
        b = (p0[0] + 0.88 * dx, p0[1] + 0.88 * dy)
        add(f'      <line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}" stroke="{RED_MID}" stroke-width="1.15" marker-end="url(#arr_red)"/>')
    # Inner curved CCW orientation arrow
    add(f'      <path d="M 311,203 A 18,18 0 0,0 280,204" fill="none" stroke="{RED_DARK}" stroke-width="1.05" marker-end="url(#arr_red)"/>')
    add(f'      <text x="296" y="211.5" text-anchor="middle" font-size="6.2" font-weight="bold" fill="{RED_DARK}">CCW Loop</text>')
    add(f'      <text x="296" y="220.2" text-anchor="middle" font-size="6.1" fill="{RED_DARK}">Planar Patch F<tspan dy="1.1" font-size="4.4">i</tspan><tspan dy="-1.1"></tspan></text>')
    add('    </g>')

    # --- Tier 4: Multi-Shell Polyhedral Blocks (B) — Regular Dodecahedron + Cavity ---
    add('    <g id="tier4_blocks">')
    add(f'      <rect x="353" y="159" width="102" height="99" rx="5" fill="{STAGE_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.9"/>')
    add(f'      <text x="404" y="169.5" text-anchor="middle" font-size="7.1" font-weight="bold" fill="{NAVY}">4. Shells &amp; Blocks (B)</text>')
    add(f'      <rect x="358" y="174" width="92" height="79" rx="3.5" fill="{SUB_FILL}" stroke="{SUB_STROKE}" stroke-width="0.7"/>')

    # Upright regular dodecahedron matching original Fig. 3 viewing angle
    # (top & bottom pentagonal caps normal to +-Z; one front pentagon facing +Y)
    cam = make_camera(az_deg=86.5, el_deg=17.5)
    light = normalize(np.array([-0.38, 0.55, 0.74]))
    view = cam[2]
    bcx, bcy, bsc = 404.0, 204.2, 26.8

    ang_z = math.acos(1.0 / math.sqrt(5.0))
    dodec_hs = [
        (np.array([0.0, 0.0, 1.0]), 0.78),
        (np.array([0.0, 0.0, -1.0]), 0.78),
    ]
    for k in range(5):
        phi = math.pi / 2.0 + k * (2.0 * math.pi / 5.0)
        dodec_hs.append((np.array([math.sin(ang_z) * math.cos(phi), math.sin(ang_z) * math.sin(phi), math.cos(ang_z)]), 0.78))
    for k in range(5):
        phi = math.pi / 2.0 + math.pi / 5.0 + k * (2.0 * math.pi / 5.0)
        dodec_hs.append((np.array([math.sin(ang_z) * math.cos(phi), math.sin(ang_z) * math.sin(phi), -math.cos(ang_z)]), 0.78))
    outer_faces = make_convex_polyhedron(dodec_hs)

    # Enclosed different polyhedral cavity (rotated regular tetrahedron)
    ry_ang = math.radians(16.0)
    rz_ang = math.radians(22.0)
    Ry = np.array([[math.cos(ry_ang), 0.0, math.sin(ry_ang)], [0.0, 1.0, 0.0], [-math.sin(ry_ang), 0.0, math.cos(ry_ang)]])
    Rz = np.array([[math.cos(rz_ang), -math.sin(rz_ang), 0.0], [math.sin(rz_ang), math.cos(rz_ang), 0.0], [0.0, 0.0, 1.0]])
    R_cav = Rz @ Ry
    tet_hs = [
        (R_cav @ normalize(np.array([1.0, 1.0, 1.0])), 0.22),
        (R_cav @ normalize(np.array([1.0, -1.0, -1.0])), 0.22),
        (R_cav @ normalize(np.array([-1.0, 1.0, -1.0])), 0.22),
        (R_cav @ normalize(np.array([-1.0, -1.0, 1.0])), 0.22),
    ]
    inner_faces = make_convex_polyhedron(tet_hs)

    # Separate front/back faces of outer dodecahedron
    back_edges = set()
    of_proj = []
    for poly, n in outer_faces:
        pr = [project_pt(p, cam, bcx, bcy, bsc) for p in poly]
        if float(np.dot(n, view)) > 0.0:
            of_proj.append((sum(p[2] for p in pr) / len(pr), pr, n))
        else:
            for k in range(len(pr)):
                a, b = pr[k], pr[(k + 1) % len(pr)]
                key = tuple(sorted(((round(a[0], 1), round(a[1], 1)), (round(b[0], 1), round(b[1], 1)))))
                back_edges.add(key)
    of_proj.sort(key=lambda it: it[0])

    # Keep outer back edges very faint so the dashed inner cavity reads unambiguously
    for (x1, y1), (x2, y2) in sorted(back_edges):
        add(f'      <line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{RED_MID}" stroke-width="0.34" stroke-dasharray="1.4,1.6" opacity="0.20"/>')

    # Outer translucent dodecahedron faces
    for _, pr, n in of_proj:
        p2 = [(x, y) for x, y, _ in pr]
        col = shade_coral(n, light)
        add(f'      <polygon points="{pts_str(p2)}" fill="{col}" fill-opacity="0.56" stroke="none"/>')

    # Dashed inner tetrahedron cavity
    for poly, n in inner_faces:
        pr = [project_pt(p, cam, bcx, bcy, bsc) for p in poly]
        p2 = [(x, y) for x, y, _ in pr]
        is_f = float(np.dot(n, view)) > 0.0
        add(f'      <polygon points="{pts_str(p2)}" fill="{CORAL_DEEP}" fill-opacity="{0.46 if is_f else 0.18}" stroke="{RED_DARK}" stroke-width="{0.76 if is_f else 0.50}" stroke-dasharray="1.9,1.3" stroke-linejoin="round"/>')

    # Subtle vector hatch + crisp front wireframe edges of outer dodecahedron
    for _, pr, n in of_proj:
        p2 = [(x, y) for x, y, _ in pr]
        if float(np.dot(n, light)) > 0.25:
            for x0, y0, x1, y1 in polygon_hatch_lines(p2, spacing=3.8, angle_deg=-42.0):
                add(f'      <line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{RED_DARK}" stroke-width="0.25" opacity="0.22"/>')
        add(f'      <polygon points="{pts_str(p2)}" fill="none" stroke="{RED_DARK}" stroke-width="0.65" stroke-linejoin="round"/>')

    # Label below 3D dodecahedron inside card (unobstructed!)
    add(f'      <text x="404" y="241.0" text-anchor="middle" font-size="6.1" font-weight="bold" fill="{RED_DARK}">Multi-Shell Block B<tspan dy="1.1" font-size="4.4">i</tspan><tspan dy="-1.1"></tspan></text>')
    add(f'      <text x="404" y="249.0" text-anchor="middle" font-size="6.0" fill="{BODY}">(Outer + Dashed Cavity)</text>')
    add('    </g>')

    # Bottom footer bar inside Panel (b) (NO watermark!)
    add(f'    <rect x="245" y="264" width="210" height="22" rx="3.5" fill="{FOOTER_FILL}" stroke="{STAGE_STROKE}" stroke-width="0.75"/>')
    add(f'    <text x="350" y="273.3" text-anchor="middle" font-size="6.0" fill="{BODY}"><tspan font-weight="bold" fill="{NAVY}">Hierarchy Flow:</tspan> Vertices (V) → Opposite Directed Edges (E)</text>')
    add(f'    <text x="350" y="281.8" text-anchor="middle" font-size="6.0" fill="{BODY}">→ Closed CCW Faces (F) → Multi-Shell Blocks (B).</text>')
    add('  </g>')


def build_svg() -> str:
    body_lines: list[str] = []

    def add(s: str) -> None:
        body_lines.append(s)

    add('  <g id="title">')
    add(f'    <text x="{W/2:.2f}" y="14.5" text-anchor="middle" font-size="10.2" font-weight="bold" fill="{NAVY}">Figure 3: 4-Tier B-Rep Topological Hierarchy &amp; Geometric Transformation</text>')
    add('  </g>')

    draw_panel_a(add)
    draw_panel_b(add)

    header = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}pt" height="{H:.2f}pt" viewBox="0 0 {W:.2f} {H:.2f}" font-family="{FONT}">',
        f'  <rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>',
        '  <defs>',
        f'    <marker id="arr_blk" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{NAVY}"/></marker>',
        f'    <marker id="arr_red" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{RED_MID}"/></marker>',
        f'    <marker id="arr_red_s" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.0" markerHeight="4.0" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{RED_DARK}"/></marker>',
        f'    <marker id="arr_slate" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="5.2" markerHeight="5.2" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{PLANE_STROKE}"/></marker>',
        f'    <marker id="arr_teal" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{TRACE_TEAL}"/></marker>',
        '  </defs>',
    ]
    return "\n".join(header + body_lines + ['</svg>']) + "\n"


def main() -> None:
    svg_text = build_svg()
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
