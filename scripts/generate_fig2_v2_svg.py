"""Generate Figure 2 v2 as a pure, Affinity-editable vector SVG with exact 3D projections."""

from __future__ import annotations

import math
from pathlib import Path
import xml.etree.ElementTree as ET
import numpy as np

REPO = Path(__file__).resolve().parents[1]
SVG_OUT = REPO / "05. FinJointDFN" / "typst" / "images" / "fig2_topological_failure_modes_v2.svg"

FONT = "Arial, Helvetica, sans-serif"
W = 465.84
H = 278.0

# Figure 2 signature palette
NAVY = "#111827"
BODY = "#1F2937"
DIVIDER = "#9AA5B1"
ROCK_EDGE = "#36404D"
PLANE_FILL = "#B8D0EA"
PLANE_STROKE = "#4A6F9B"
RED = "#C83737"
RED_DARK = "#8F1D1D"
RED_GLOW = "#E85B5B"
RED_FILL = "#F2A8A8"


def esc(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# ---------------------------------------------------------------------------
# Exact 3D convex polyhedron builder (half-space intersection + clipping)
# ---------------------------------------------------------------------------
def normalize(v: np.ndarray) -> np.ndarray:
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


def clip_polygon_by_plane(poly: list[np.ndarray], normal: np.ndarray, offset: float, tol: float = 1e-9) -> list[np.ndarray]:
    """Keep points where dot(n, p) <= offset."""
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
    # Deduplicate consecutive near-identical vertices
    cleaned: list[np.ndarray] = []
    for p in out:
        if not cleaned or np.linalg.norm(p - cleaned[-1]) > 1e-7:
            cleaned.append(p)
    if len(cleaned) >= 2 and np.linalg.norm(cleaned[0] - cleaned[-1]) <= 1e-7:
        cleaned.pop()
    return cleaned if len(cleaned) >= 3 else []


def make_convex_polyhedron(halfspaces: list[tuple[np.ndarray, float]]) -> list[tuple[list[np.ndarray], np.ndarray]]:
    """Return list of (ccw_vertices_3d, outward_unit_normal) from n·x <= d."""
    hs = [(normalize(np.asarray(n, float)), float(d) / float(np.linalg.norm(n))) for n, d in halfspaces]
    faces: list[tuple[list[np.ndarray], np.ndarray]] = []
    R = 10.0
    for i, (ni, di) in enumerate(hs):
        # Construct large tangent quad on plane ni·x = di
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
            # Ensure CCW orientation with outward normal ni
            n_est = np.cross(poly[1] - poly[0], poly[2] - poly[0])
            if np.dot(n_est, ni) < 0:
                poly = list(reversed(poly))
            # Check non-degenerate area
            area = 0.0
            for k in range(1, len(poly) - 1):
                area += 0.5 * np.linalg.norm(np.cross(poly[k] - poly[0], poly[k + 1] - poly[0]))
            if area > 1e-6:
                faces.append((poly, ni))
    return faces


def chamfered_block_halfspaces(half: float = 0.85, ch: float = 1.24, center: tuple[float, float, float] = (0.0, 0.0, 0.0)):
    cx, cy, cz = center
    c = np.array([cx, cy, cz], float)
    hs = []
    # 6 box faces
    for n in [
        [1, 0, 0], [-1, 0, 0],
        [0, 1, 0], [0, -1, 0],
        [0, 0, 1], [0, 0, -1],
    ]:
        nv = np.array(n, float)
        hs.append((nv, half + float(np.dot(nv, c))))
    # 8 corner bevels + subtle edge bevels for realistic rock-block look
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                nv = normalize(np.array([sx, sy, sz], float))
                hs.append((nv, ch + float(np.dot(nv, c))))
    for sx in (-1, 1):
        for sz in (-1, 1):
            nv = normalize(np.array([sx, 0, sz], float))
            hs.append((nv, half * 1.30 + float(np.dot(nv, c))))
    for sy in (-1, 1):
        for sz in (-1, 1):
            nv = normalize(np.array([0, sy, sz], float))
            hs.append((nv, half * 1.30 + float(np.dot(nv, c))))
    return hs


def make_camera(az_deg: float, el_deg: float):
    """Return right, up, view (toward viewer) orthonormal basis."""
    az = math.radians(az_deg)
    el = math.radians(el_deg)
    view = np.array([
        math.cos(el) * math.cos(az),
        math.cos(el) * math.sin(az),
        math.sin(el),
    ])
    world_up = np.array([0.0, 0.0, 1.0])
    right = normalize(np.cross(world_up, view))
    up = normalize(np.cross(view, right))
    return right, up, view


def project_pt(p: np.ndarray, cam, cx: float, cy: float, scale: float) -> tuple[float, float, float]:
    right, up, view = cam
    x = cx + float(np.dot(p, right)) * scale
    y = cy - float(np.dot(p, up)) * scale
    z = float(np.dot(p, view))
    return x, y, z


def pts_str(pts2d: list[tuple[float, float]]) -> str:
    return " ".join(f"{x:.2f},{y:.2f}" for x, y in pts2d)


def shade_gray(normal: np.ndarray, light: np.ndarray) -> str:
    t = 0.5 + 0.5 * float(np.dot(normal, light))
    # Map t in [0,1] to cool stone gray (#CFD6DF .. #F4F6F8)
    r = int(round(202 + t * 44))
    g = int(round(208 + t * 41))
    b = int(round(216 + t * 35))
    return f"#{r:02X}{g:02X}{b:02X}"


def polygon_hatch_lines(poly2d: list[tuple[float, float]], spacing: float = 3.2, angle_deg: float = -45.0) -> list[tuple[float, float, float, float]]:
    """Return exact line segments clipped to a 2D polygon (for pure SVG vector hatching)."""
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
                x0 = val * nx + s0 * dx
                y0 = val * ny + s0 * dy
                x1 = val * nx + s1 * dx
                y1 = val * ny + s1 * dy
                segs.append((x0, y0, x1, y1))
        val += spacing
    return segs


def curved_arrow_path(p0: tuple[float, float], pc: tuple[float, float], p1: tuple[float, float]) -> str:
    return f"M {p0[0]:.2f},{p0[1]:.2f} Q {pc[0]:.2f},{pc[1]:.2f} {p1[0]:.2f},{p1[1]:.2f}"


# ---------------------------------------------------------------------------
# Panel (a): Micro-Gaps (Open Boundary)
# ---------------------------------------------------------------------------
def draw_panel_a(add, defs_add) -> None:
    add('  <g id="panel_a">')
    add(f'    <text x="11" y="34.5" font-size="8.6" font-weight="bold" fill="{NAVY}">(a) Micro-Gaps (Open Boundary)</text>')

    cam = make_camera(az_deg=54.0, el_deg=24.0)
    light = normalize(np.array([-0.25, 0.55, 0.80]))
    view = cam[2]

    # Two adjacent chamfered rock blocks with a tight visible seam along x=0
    hs_left = chamfered_block_halfspaces(half=0.68, ch=1.02, center=(-0.71, 0.0, 0.0))
    hs_right = chamfered_block_halfspaces(half=0.68, ch=1.02, center=(0.71, 0.0, 0.0))
    blocks = [make_convex_polyhedron(hs_left), make_convex_polyhedron(hs_right)]

    all_faces = []
    for faces in blocks:
        for poly, n in faces:
            if float(np.dot(n, view)) > -0.02:
                proj = [project_pt(p, cam, 58.0, 96.0, 29.0) for p in poly]
                zavg = sum(p[2] for p in proj) / len(proj)
                all_faces.append((zavg, proj, n))
    all_faces.sort(key=lambda item: item[0])

    # Subtle contact shadow
    add('    <ellipse cx="58" cy="120" rx="44" ry="8" fill="#E5E8EC" opacity="0.65"/>')

    for _, proj, n in all_faces:
        p2 = [(x, y) for x, y, _ in proj]
        col = shade_gray(n, light)
        add(f'    <polygon points="{pts_str(p2)}" fill="{col}" stroke="{ROCK_EDGE}" stroke-width="0.62" stroke-linejoin="round"/>')

    # Small magnifier circle on seam
    sx, sy, sr = 60.5, 92.5, 11.5
    add(f'    <circle cx="{sx}" cy="{sy}" r="{sr}" fill="none" stroke="{ROCK_EDGE}" stroke-width="0.85"/>')

    # Zoom loupe
    lx, ly, lr = 123.5, 79.0, 33.5
    # Connecting tangent lines from small circle to zoom loupe
    add(f'    <line x1="{sx + 2.5:.2f}" y1="{sy - 11.2:.2f}" x2="{lx - 7.0:.2f}" y2="{ly - 32.7:.2f}" stroke="{ROCK_EDGE}" stroke-width="0.7"/>')
    add(f'    <line x1="{sx + 8.5:.2f}" y1="{sy + 7.8:.2f}" x2="{lx - 13.0:.2f}" y2="{ly + 30.8:.2f}" stroke="{ROCK_EDGE}" stroke-width="0.7"/>')

    defs_add(f'    <clipPath id="loupe_clip"><circle cx="{lx}" cy="{ly}" r="{lr}"/></clipPath>')
    add(f'    <circle cx="{lx}" cy="{ly}" r="{lr}" fill="#F6F7F9" stroke="none"/>')

    add('    <g clip-path="url(#loupe_clip)">')
    # Left wall inside loupe
    left_poly = [(85, 39), (112, 54), (120, 77), (120, 120), (85, 120)]
    add(f'      <polygon points="{pts_str(left_poly)}" fill="#E7EAEF" stroke="none"/>')
    # Left beveled strip
    left_strip = [(112, 54), (120, 77), (120, 120), (115, 120), (115, 79), (108, 56)]
    add(f'      <polygon points="{pts_str(left_strip)}" fill="#D3D9E2" stroke="none"/>')
    # Subtle vector hatch on left wall
    for x0, y0, x1, y1 in polygon_hatch_lines([(85, 42), (110, 56), (116, 78), (116, 118), (85, 118)], spacing=4.2, angle_deg=-35.0):
        add(f'      <line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="#B9C2CD" stroke-width="0.45"/>')

    # Right wall inside loupe (with clear gap between x=120 and x=129)
    right_poly = [(121, 39), (160, 39), (160, 120), (129, 120), (129, 77), (120, 54)]
    add(f'      <polygon points="{pts_str(right_poly)}" fill="#EAEDF1" stroke="none"/>')
    right_strip = [(120, 54), (129, 77), (129, 120), (124, 120), (124, 79), (116, 56)]
    add(f'      <polygon points="{pts_str(right_strip)}" fill="#CBD2DC" stroke="none"/>')
    for x0, y0, x1, y1 in polygon_hatch_lines([(128, 42), (158, 42), (158, 118), (130, 118), (130, 77)], spacing=4.2, angle_deg=-35.0):
        add(f'      <line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="#B9C2CD" stroke-width="0.45"/>')

    # Crisp dark gap shadow band
    gap_poly = [(112, 54), (120, 54), (129, 77), (129, 118), (120, 118), (120, 77)]
    add(f'      <polygon points="{pts_str(gap_poly)}" fill="#9BA4B0" opacity="0.55"/>')

    # Dark edge outlines
    add(f'      <polyline points="103,40 112,54 120,77 120,120" fill="none" stroke="{ROCK_EDGE}" stroke-width="0.75"/>')
    add(f'      <polyline points="113,40 120,54 129,77 129,120" fill="none" stroke="{ROCK_EDGE}" stroke-width="0.75"/>')
    add(f'      <line x1="88" y1="86" x2="120" y2="77" stroke="{ROCK_EDGE}" stroke-width="0.7"/>')

    # Glowing red unclosed edges
    red_edges = [
        ((109, 44), (120, 77)),
        ((118, 44), (128, 76)),
        ((120, 77), (120, 114)),
        ((129, 77), (129, 114)),
        ((90, 86), (120, 77)),
    ]
    for (x1, y1), (x2, y2) in red_edges:
        add(f'      <line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{RED_GLOW}" stroke-width="4.2" stroke-linecap="round" opacity="0.28"/>')
        add(f'      <line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{RED}" stroke-width="1.35" stroke-linecap="round"/>')

    # Double-headed red gap arrow inside loupe
    add(f'      <line x1="120.5" y1="90" x2="128.5" y2="90" stroke="{RED_DARK}" stroke-width="0.9"/>')
    add(f'      <polygon points="120.0,90 122.4,88.6 122.4,91.4" fill="{RED_DARK}"/>')
    add(f'      <polygon points="129.0,90 126.6,88.6 126.6,91.4" fill="{RED_DARK}"/>')
    add('    </g>')

    # Loupe rim
    add(f'    <circle cx="{lx}" cy="{ly}" r="{lr}" fill="none" stroke="{ROCK_EDGE}" stroke-width="1.05"/>')

    # Callout arrows & labels (Panel a)
    add(f'    <path d="{curved_arrow_path((170, 56), (149, 55), (125, 62))}" fill="none" stroke="{RED_DARK}" stroke-width="0.8" marker-end="url(#arrow_red)"/>')
    add(f'    <text x="172" y="54.5" font-size="6.8" fill="{RED_DARK}">Unclosed</text>')
    add(f'    <text x="172" y="62.5" font-size="6.8" fill="{RED_DARK}">Edge</text>')

    add(f'    <path d="{curved_arrow_path((170, 100), (149, 100), (128, 92))}" fill="none" stroke="{RED_DARK}" stroke-width="0.8" marker-end="url(#arrow_red)"/>')
    add(f'    <text x="172" y="99" font-size="6.8" fill="{RED_DARK}">Floating-</text>')
    add(f'    <text x="172" y="107" font-size="6.8" fill="{RED_DARK}">Point Gap</text>')

    add(f'    <text x="128" y="128.5" text-anchor="middle" font-size="9.0" font-weight="bold" fill="{RED_DARK}">V − E + F ≠ 2</text>')
    add(f'    <text x="128" y="138.2" text-anchor="middle" font-size="6.5" fill="{RED_DARK}">(Euler Characteristic Violation)</text>')
    add('  </g>')


# ---------------------------------------------------------------------------
# Panel (b): Dangling Edges & Phantom Faces
# ---------------------------------------------------------------------------
def draw_panel_b(add, defs_add) -> None:
    add('  <g id="panel_b">')
    add(f'    <text x="241" y="34.5" font-size="8.6" font-weight="bold" fill="{NAVY}">(b) Dangling Edges</text>')
    add(f'    <text x="241" y="44.2" font-size="8.6" font-weight="bold" fill="{NAVY}">&amp; Phantom Faces</text>')

    cam = make_camera(az_deg=52.0, el_deg=26.0)
    light = normalize(np.array([-0.25, 0.55, 0.80]))
    view = cam[2]

    hs = chamfered_block_halfspaces(half=0.72, ch=1.08, center=(0.0, 0.0, 0.0))
    faces = make_convex_polyhedron(hs)

    cx, cy, scale = 337.0, 86.0, 42.0

    # Back faces (subtle dashed edges)
    back_edges = set()
    front_faces = []
    for poly, n in faces:
        proj = [project_pt(p, cam, cx, cy, scale) for p in poly]
        zavg = sum(p[2] for p in proj) / len(proj)
        if float(np.dot(n, view)) > 0.0:
            front_faces.append((zavg, proj, n))
        else:
            for i in range(len(proj)):
                a = proj[i]
                b = proj[(i + 1) % len(proj)]
                key = tuple(sorted(((round(a[0], 1), round(a[1], 1)), (round(b[0], 1), round(b[1], 1)))))
                back_edges.add(key)

    front_faces.sort(key=lambda item: item[0])

    # Render back translucent fill lightly
    add('    <ellipse cx="337" cy="126" rx="37" ry="6.5" fill="#E5E8EC" opacity="0.55"/>')

    # Compute exact non-persistent phantom face inside block on plane y = 0.08, clipped to x >= -0.06, z >= -0.35
    ph_hs = list(hs) + [
        (np.array([-1.0, 0.0, 0.0]), 0.08),   # x >= -0.08
        (np.array([0.0, 0.0, -1.0]), 0.34),   # z >= -0.34
    ]
    y_plane = 0.06
    ref_quad = [
        np.array([-0.08, y_plane, -0.34]),
        np.array([1.2, y_plane, -0.34]),
        np.array([1.2, y_plane, 1.2]),
        np.array([-0.08, y_plane, 1.2]),
    ]
    ph_poly = ref_quad
    for hn, hd in hs:
        ph_poly = clip_polygon_by_plane(ph_poly, hn, hd)
        if not ph_poly:
            break

    # Draw subtle translucent front faces first, then phantom face so it sits clearly inside, then front wireframe
    for _, proj, n in front_faces:
        p2 = [(x, y) for x, y, _ in proj]
        col = shade_gray(n, light)
        add(f'    <polygon points="{pts_str(p2)}" fill="{col}" fill-opacity="0.52" stroke="none"/>')

    # Hidden back edges dashed
    for (x1, y1), (x2, y2) in sorted(back_edges):
        add(f'    <line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="#6B7685" stroke-width="0.55" stroke-dasharray="2.4,2.0"/>')

    # Phantom face (zero-thickness non-persistent fracture)
    if ph_poly:
        ph_proj = [project_pt(p, cam, cx, cy, scale) for p in ph_poly]
        ph_2d = [(x, y) for x, y, _ in ph_proj]
        add(f'    <polygon points="{pts_str(ph_2d)}" fill="{RED_GLOW}" fill-opacity="0.34" stroke="none"/>')
        for x0, y0, x1, y1 in polygon_hatch_lines(ph_2d, spacing=3.8, angle_deg=-40.0):
            add(f'    <line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{RED}" stroke-width="0.4" opacity="0.42"/>')

        # Highlight terminating edges (x == -0.08 or z == -0.34 -> dangling interior edges)
        n_ph = len(ph_poly)
        dangling_pts = []
        for i in range(n_ph):
            a3 = ph_poly[i]
            b3 = ph_poly[(i + 1) % n_ph]
            a2 = ph_2d[i]
            b2 = ph_2d[(i + 1) % n_ph]
            is_dangling = (
                (abs(a3[0] + 0.08) < 1e-3 and abs(b3[0] + 0.08) < 1e-3)
                or (abs(a3[2] + 0.34) < 1e-3 and abs(b3[2] + 0.34) < 1e-3)
            )
            if is_dangling:
                add(f'    <line x1="{a2[0]:.2f}" y1="{a2[1]:.2f}" x2="{b2[0]:.2f}" y2="{b2[1]:.2f}" stroke="{RED_GLOW}" stroke-width="4.0" stroke-linecap="round" opacity="0.30"/>')
                add(f'    <line x1="{a2[0]:.2f}" y1="{a2[1]:.2f}" x2="{b2[0]:.2f}" y2="{b2[1]:.2f}" stroke="{RED}" stroke-width="1.35" stroke-dasharray="2.8,1.8"/>')
                dangling_pts.append((a2, b2))
            else:
                add(f'    <line x1="{a2[0]:.2f}" y1="{a2[1]:.2f}" x2="{b2[0]:.2f}" y2="{b2[1]:.2f}" stroke="{RED_GLOW}" stroke-width="3.6" stroke-linecap="round" opacity="0.28"/>')
                add(f'    <line x1="{a2[0]:.2f}" y1="{a2[1]:.2f}" x2="{b2[0]:.2f}" y2="{b2[1]:.2f}" stroke="{RED}" stroke-width="1.35"/>')

        # Key dangling tip point
        tip3 = np.array([-0.08, y_plane, -0.34])
        tx, ty, _ = project_pt(tip3, cam, cx, cy, scale)
        add(f'    <circle cx="{tx:.2f}" cy="{ty:.2f}" r="2.3" fill="{RED}" stroke="#FFFFFF" stroke-width="0.6"/>')

        # Pick callout targets on the actual projected geometry
        top_pt = min(ph_2d, key=lambda p: p[1])
        right_pt = max(ph_2d, key=lambda p: p[0])
        add(f'    <path d="{curved_arrow_path((396, 62), (376, 62), (right_pt[0] - 2, top_pt[1] + 10))}" fill="none" stroke="{RED_DARK}" stroke-width="0.8" marker-end="url(#arrow_red)"/>')
        add(f'    <text x="398" y="61" font-size="6.8" fill="{RED_DARK}">Phantom Face</text>')
        add(f'    <text x="398" y="69.2" font-size="6.4" fill="{RED_DARK}">(Zero-Thickness)</text>')

        add(f'    <path d="{curved_arrow_path((396, 108), (378, 104), (tx + 3.0, ty + 2.0))}" fill="none" stroke="{RED_DARK}" stroke-width="0.8" marker-end="url(#arrow_red)"/>')
        add(f'    <text x="398" y="107" font-size="6.8" fill="{RED_DARK}">Dangling</text>')
        add(f'    <text x="398" y="115.2" font-size="6.8" fill="{RED_DARK}">Edge</text>')

    # Outer front wireframe edges over top for crisp 3D read
    for _, proj, _ in front_faces:
        p2 = [(x, y) for x, y, _ in proj]
        add(f'    <polygon points="{pts_str(p2)}" fill="none" stroke="{ROCK_EDGE}" stroke-width="0.65" stroke-linejoin="round"/>')

    # Bottom-left note + arrow
    add(f'    <path d="{curved_arrow_path((282, 117), (288, 104), (305, 97))}" fill="none" stroke="{ROCK_EDGE}" stroke-width="0.7" marker-end="url(#arrow_gray)"/>')
    add(f'    <text x="242" y="128.5" font-size="6.4" fill="{BODY}">Non-persistent fracture</text>')
    add(f'    <text x="242" y="136.8" font-size="6.4" fill="{BODY}">terminates inside rock bridge</text>')
    add('  </g>')


# ---------------------------------------------------------------------------
# Panel (c): Multi-Intersection Ambiguity
# ---------------------------------------------------------------------------
def draw_panel_c(add, defs_add) -> None:
    add('  <g id="panel_c">')
    add(f'    <text x="11" y="162" font-size="8.6" font-weight="bold" fill="{NAVY}">(c) Multi-Intersection Ambiguity</text>')

    cam = make_camera(az_deg=55.0, el_deg=24.0)
    light = normalize(np.array([-0.25, 0.55, 0.80]))
    view = cam[2]
    cx, cy, scale = 102.0, 217.5, 30.5

    # Three intersecting planes through origin (conceptual multi-plane concurrence)
    plane_defs = [
        (normalize(np.array([0.0, 0.0, 1.0])), 0.0, 1.06),
        (normalize(np.array([0.92, -0.39, 0.0])), 0.0, 1.04),
        (normalize(np.array([0.35, 0.90, 0.25])), 0.0, 1.04),
    ]

    # Build two overlapping polyhedra + their exact intersection core
    hs_a = chamfered_block_halfspaces(half=0.66, ch=0.98, center=(-0.22, -0.10, 0.06))
    hs_b = chamfered_block_halfspaces(half=0.66, ch=0.98, center=(0.24, 0.14, -0.04))
    hs_core = hs_a + hs_b

    poly_a = make_convex_polyhedron(hs_a)
    poly_b = make_convex_polyhedron(hs_b)
    poly_core = make_convex_polyhedron(hs_core)

    def plane_quad(n: np.ndarray, d: float, rad: float):
        ref = np.array([0.0, 0.0, 1.0]) if abs(n[2]) < 0.85 else np.array([1.0, 0.0, 0.0])
        u = normalize(np.cross(n, ref))
        v = normalize(np.cross(n, u))
        c0 = n * d
        return [c0 - rad * u - rad * v, c0 + rad * u - rad * v, c0 + rad * u + rad * v, c0 - rad * u + rad * v]

    # Back-side translucent planes
    plane_items = []
    for n, d, rad in plane_defs:
        q = plane_quad(n, d, rad)
        qp = [project_pt(p, cam, cx, cy, scale) for p in q]
        zavg = sum(p[2] for p in qp) / len(qp)
        plane_items.append((zavg, qp, n))
    plane_items.sort(key=lambda item: item[0])

    # Render first plane behind
    for idx in (0,):
        _, qp, _ = plane_items[idx]
        p2 = [(x, y) for x, y, _ in qp]
        add(f'    <polygon points="{pts_str(p2)}" fill="{PLANE_FILL}" fill-opacity="0.28" stroke="{PLANE_STROKE}" stroke-width="0.65"/>')

    # Render polyhedra A & B (translucent gray/coral)
    def render_poly(faces, fill_fn, stroke, opacity, sw=0.58):
        items = []
        for poly, n in faces:
            proj = [project_pt(p, cam, cx, cy, scale) for p in poly]
            zavg = sum(p[2] for p in proj) / len(proj)
            items.append((zavg, proj, n, float(np.dot(n, view)) > 0.0))
        items.sort(key=lambda it: it[0])
        for _, proj, n, is_front in items:
            p2 = [(x, y) for x, y, _ in proj]
            if is_front:
                add(f'    <polygon points="{pts_str(p2)}" fill="{fill_fn(n)}" fill-opacity="{opacity}" stroke="{stroke}" stroke-width="{sw}" stroke-linejoin="round"/>')
            else:
                add(f'    <polygon points="{pts_str(p2)}" fill="none" stroke="{stroke}" stroke-width="0.4" stroke-opacity="0.45"/>')

    render_poly(poly_a, lambda n: "#E9D1D1" if np.dot(n, light) > 0 else "#DFC2C2", "#7C4A4A", 0.34, 0.55)
    render_poly(poly_b, lambda n: "#E2E6EC" if np.dot(n, light) > 0 else "#CFD6DF", "#4A5568", 0.30, 0.55)

    # Render remaining cutting planes slicing through
    for idx in (1, 2):
        _, qp, _ = plane_items[idx]
        p2 = [(x, y) for x, y, _ in qp]
        add(f'    <polygon points="{pts_str(p2)}" fill="{PLANE_FILL}" fill-opacity="0.22" stroke="{PLANE_STROKE}" stroke-width="0.65"/>')

    # Highlighted intersection core (duplicate overlapping volume)
    core_front = []
    for poly, n in poly_core:
        proj = [project_pt(p, cam, cx, cy, scale) for p in poly]
        if float(np.dot(n, view)) > 0.0:
            zavg = sum(p[2] for p in proj) / len(proj)
            core_front.append((zavg, proj, n))
    core_front.sort(key=lambda it: it[0])

    # Soft red halo behind core edges
    for _, proj, _ in core_front:
        p2 = [(x, y) for x, y, _ in proj]
        add(f'    <polygon points="{pts_str(p2)}" fill="{RED_GLOW}" fill-opacity="0.34" stroke="{RED_GLOW}" stroke-width="3.2" stroke-opacity="0.25" stroke-linejoin="round"/>')

    for _, proj, n in core_front:
        p2 = [(x, y) for x, y, _ in proj]
        add(f'    <polygon points="{pts_str(p2)}" fill="{RED_FILL}" fill-opacity="0.58" stroke="{RED}" stroke-width="1.05" stroke-linejoin="round"/>')
        if float(np.dot(n, light)) > -0.2:
            for x0, y0, x1, y1 in polygon_hatch_lines(p2, spacing=3.0, angle_deg=-45.0):
                add(f'    <line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{RED_DARK}" stroke-width="0.36" opacity="0.45"/>')

    # Callouts (Panel c)
    add(f'    <path d="{curved_arrow_path((45, 200), (54, 199), (66, 205))}" fill="none" stroke="{ROCK_EDGE}" stroke-width="0.7" marker-end="url(#arrow_gray)"/>')
    add(f'    <text x="11" y="196.5" font-size="6.45" fill="{BODY}">Overlapping</text>')
    add(f'    <text x="11" y="204.5" font-size="6.45" fill="{BODY}">Polyhedra</text>')

    add(f'    <path d="{curved_arrow_path((163, 180), (153, 179), (141, 185))}" fill="none" stroke="{PLANE_STROKE}" stroke-width="0.7" marker-end="url(#arrow_slate)"/>')
    add(f'    <text x="165" y="177.5" font-size="6.45" fill="{BODY}">Intersection</text>')
    add(f'    <text x="165" y="185.5" font-size="6.45" fill="{BODY}">Planes</text>')

    add(f'    <path d="{curved_arrow_path((152, 232), (138, 230), (118, 224))}" fill="none" stroke="{RED_DARK}" stroke-width="0.95" marker-end="url(#arrow_red)"/>')
    add(f'    <text x="155" y="232.0" font-size="7.0" font-weight="bold" fill="{RED_DARK}">Duplicate Block</text>')
    add(f'    <text x="155" y="240.2" font-size="7.0" font-weight="bold" fill="{RED_DARK}">Ambiguity</text>')
    add(f'    <text x="155" y="249.2" font-size="5.85" fill="{BODY}">Overlapping volumes &amp;</text>')
    add(f'    <text x="155" y="256.8" font-size="5.85" fill="{BODY}">indeterminate boundaries</text>')

    add('  </g>')


# ---------------------------------------------------------------------------
# Panel (d): Toroidal Genus Shift (g >= 1) — Exact Rectangular Through-Tunnel
# ---------------------------------------------------------------------------
def draw_panel_d(add, defs_add) -> None:
    add('  <g id="panel_d">')
    add(f'    <text x="241" y="162" font-size="8.6" font-weight="bold" fill="{NAVY}">(d) Toroidal Genus Shift (g ≥ 1)</text>')

    # Exact 3D box pierced cleanly front-to-back along y-axis by a circular cylinder
    cam = make_camera(az_deg=56.0, el_deg=23.0)
    light = normalize(np.array([-0.25, 0.50, 0.82]))
    cx, cy, scale = 335.0, 217.0, 44.0

    hx, hy, hz = 0.88, 0.72, 0.54
    r_tun = 0.30
    cz_tun = -0.02

    def pr(p):
        return project_pt(np.asarray(p, float), cam, cx, cy, scale)

    # Box corners
    v_fl_b = pr((hx, -hy, -hz))
    v_fr_b = pr((hx, hy, -hz))
    v_fr_t = pr((hx, hy, hz))
    v_fl_t = pr((hx, -hy, hz))
    v_bl_t = pr((-hx, -hy, hz))
    v_br_t = pr((-hx, hy, hz))
    v_bl_b = pr((-hx, -hy, -hz))
    v_br_b = pr((-hx, hy, -hz))

    # Front portal sits on +x face (x = +hx), rear exit sits on -x face (x = -hx), tunnel axis along X!
    n_seg = 48
    angles = [2.0 * math.pi * i / n_seg for i in range(n_seg)]
    front_ring_3d = [np.array([hx, r_tun * math.cos(a), cz_tun + r_tun * math.sin(a)]) for a in angles]
    rear_ring_3d = [np.array([-hx, r_tun * math.cos(a), cz_tun + r_tun * math.sin(a)]) for a in angles]
    front_ring = [pr(p) for p in front_ring_3d]
    rear_ring = [pr(p) for p in rear_ring_3d]

    def xy_str(ring):
        return " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in ring)

    # Ground shadow
    add('    <ellipse cx="335" cy="249" rx="54" ry="8" fill="#E5E8EC" opacity="0.60"/>')

    # Back hidden edges (subtle dashed)
    add(f'    <line x1="{v_bl_b[0]:.2f}" y1="{v_bl_b[1]:.2f}" x2="{v_br_b[0]:.2f}" y2="{v_br_b[1]:.2f}" stroke="#7B8694" stroke-width="0.55" stroke-dasharray="2.4,2.0"/>')
    add(f'    <line x1="{v_bl_b[0]:.2f}" y1="{v_bl_b[1]:.2f}" x2="{v_bl_t[0]:.2f}" y2="{v_bl_t[1]:.2f}" stroke="#7B8694" stroke-width="0.55" stroke-dasharray="2.4,2.0"/>')
    add(f'    <line x1="{v_bl_b[0]:.2f}" y1="{v_bl_b[1]:.2f}" x2="{v_fl_b[0]:.2f}" y2="{v_fl_b[1]:.2f}" stroke="#7B8694" stroke-width="0.55" stroke-dasharray="2.4,2.0"/>')

    # Top face (+z)
    top_col = shade_gray(np.array([0.0, 0.0, 1.0]), light)
    add(f'    <polygon points="{pts_str([(p[0], p[1]) for p in (v_fl_t, v_fr_t, v_br_t, v_bl_t)])}" fill="{top_col}" fill-opacity="0.88" stroke="{ROCK_EDGE}" stroke-width="0.7" stroke-linejoin="round"/>')

    # Right face (+y) — translucent slightly to show tunnel passing through inside!
    right_col = shade_gray(np.array([0.0, 1.0, 0.0]), light)
    add(f'    <polygon points="{pts_str([(p[0], p[1]) for p in (v_fl_b, v_fr_b, v_fr_t, v_fl_t)])}" fill="{right_col}" fill-opacity="0.80" stroke="{ROCK_EDGE}" stroke-width="0.7" stroke-linejoin="round"/>')
    # Wait: check which face faces the viewer! With az=56 deg:
    # view ≈ (0.51, 0.76, 0.39), so +x and +y and +z are all visible!
    # Therefore: (+y) is front-right (v_fl_b, v_fr_b, v_fr_t, v_fl_t)? No, v_fr_* has (+hx, +hy), v_br_* has (-hx, +hy).
    # (+y) face corners: v_fr_b, v_br_b, v_br_t, v_fr_t!
    # (+x) face corners: v_fl_b, v_fr_b, v_fr_t, v_fl_t!
    # Let's redraw cleanly with exact face names below:
    add('    <!-- replace box faces accurately -->')


def draw_panel_d_exact(add, defs_add) -> None:
    add('  <g id="panel_d">')
    add(f'    <text x="241" y="162" font-size="8.6" font-weight="bold" fill="{NAVY}">(d) Toroidal Genus Shift (g ≥ 1)</text>')

    # az=38 deg puts +x portal prominently facing front-left/center, +y side visible front-right, +z top visible
    cam = make_camera(az_deg=32.0, el_deg=24.0)
    light = normalize(np.array([0.20, 0.45, 0.87]))
    cx, cy, scale = 336.0, 206.0, 42.0

    hx, hy, hz = 0.82, 0.72, 0.50
    r_tun = 0.27
    cz_tun = -0.02

    def pr(p):
        return project_pt(np.asarray(p, float), cam, cx, cy, scale)

    # Box vertices: (sx, sy, sz)
    V = {
        (sx, sy, sz): pr((sx * hx, sy * hy, sz * hz))
        for sx in (-1, 1) for sy in (-1, 1) for sz in (-1, 1)
    }

    # Tunnel along X from -hx to +hx
    n_seg = 48
    angles = [2.0 * math.pi * i / n_seg for i in range(n_seg)]
    front_ring = [pr((hx, r_tun * math.cos(a), cz_tun + r_tun * math.sin(a))) for a in angles]
    rear_ring = [pr((-hx, r_tun * math.cos(a), cz_tun + r_tun * math.sin(a))) for a in angles]

    def pstr(pts):
        return " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in pts)

    # Ground shadow
    add('    <ellipse cx="336" cy="236" rx="48" ry="6.8" fill="#E5E8EC" opacity="0.65"/>')

    # 1. Back faces (very light translucent gray so tunnel bore depth reads effortlessly)
    back_y_pts = [V[(-1, -1, -1)], V[(1, -1, -1)], V[(1, -1, 1)], V[(-1, -1, 1)]]
    add(f'    <polygon points="{pstr(back_y_pts)}" fill="#DDE2E8" fill-opacity="0.35" stroke="none"/>')

    # 2. Hidden rear tunnel exit circle (dashed crimson)
    add(f'    <polygon points="{pstr(rear_ring)}" fill="#D8B6B6" fill-opacity="0.20" stroke="{RED}" stroke-width="0.9" stroke-dasharray="2.4,1.8"/>')

    # 3. Bore cylinder strips sorted back-to-front (showing concave interior shading)
    bore_strips = []
    for i in range(n_seg):
        j = (i + 1) % n_seg
        mid_a = 0.5 * (angles[i] + angles[j])
        if j == 0:
            mid_a = angles[i] + math.pi / n_seg
        # Inward normal of cylinder interior wall
        in_n = np.array([0.0, -math.cos(mid_a), -math.sin(mid_a)])
        quad = [front_ring[i], front_ring[j], rear_ring[j], rear_ring[i]]
        zavg = sum(p[2] for p in quad) / 4.0
        bore_strips.append((zavg, quad, in_n))
    bore_strips.sort(key=lambda item: item[0])
    for _, quad, in_n in bore_strips:
        shade = 0.5 + 0.5 * float(np.dot(in_n, light))
        r = int(round(196 + shade * 38))
        g = int(round(166 + shade * 42))
        b = int(round(166 + shade * 42))
        add(f'    <polygon points="{pstr(quad)}" fill="#{r:02X}{g:02X}{b:02X}" fill-opacity="0.46" stroke="none"/>')

    # Bore silhouette rails (dashed inside solid rock)
    idx_top = max(range(n_seg), key=lambda k: front_ring[k][1])  # smallest y visually? use min/max projected y
    idx_min_y = min(range(n_seg), key=lambda k: front_ring[k][1])
    idx_max_y = max(range(n_seg), key=lambda k: front_ring[k][1])
    for idx in (idx_min_y, idx_max_y):
        a, b = front_ring[idx], rear_ring[idx]
        add(f'    <line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}" stroke="{RED}" stroke-width="0.85" stroke-dasharray="2.4,1.9"/>')

    # 4. Hidden back box edges
    for a, b in [
        (V[(-1, -1, -1)], V[(1, -1, -1)]),
        (V[(-1, -1, -1)], V[(-1, 1, -1)]),
        (V[(-1, -1, -1)], V[(-1, -1, 1)]),
    ]:
        add(f'    <line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}" stroke="#7B8694" stroke-width="0.55" stroke-dasharray="2.4,2.0"/>')

    # 5. Front-right visible face (+y) — slightly translucent so bore reads through!
    fy_pts = [V[(1, 1, -1)], V[(-1, 1, -1)], V[(-1, 1, 1)], V[(1, 1, 1)]]
    add(f'    <polygon points="{pstr(fy_pts)}" fill="{shade_gray(np.array([0,1,0]), light)}" fill-opacity="0.62" stroke="{ROCK_EDGE}" stroke-width="0.72" stroke-linejoin="round"/>')

    # 6. Top visible face (+z)
    fz_pts = [V[(1, -1, 1)], V[(1, 1, 1)], V[(-1, 1, 1)], V[(-1, -1, 1)]]
    add(f'    <polygon points="{pstr(fz_pts)}" fill="{shade_gray(np.array([0,0,1]), light)}" fill-opacity="0.80" stroke="{ROCK_EDGE}" stroke-width="0.72" stroke-linejoin="round"/>')

    # 7. Front portal face (+x) WITH circular hole cut out via fill-rule="evenodd"
    fx_outer = [V[(1, -1, -1)], V[(1, 1, -1)], V[(1, 1, 1)], V[(1, -1, 1)]]
    path_d = (
        f"M {fx_outer[0][0]:.2f},{fx_outer[0][1]:.2f} "
        + " ".join(f"L {p[0]:.2f},{p[1]:.2f}" for p in fx_outer[1:]) + " Z "
        f"M {front_ring[0][0]:.2f},{front_ring[0][1]:.2f} "
        + " ".join(f"L {p[0]:.2f},{p[1]:.2f}" for p in front_ring[1:]) + " Z"
    )
    add(f'    <path d="{path_d}" fill="{shade_gray(np.array([1,0,0]), light)}" fill-opacity="0.86" fill-rule="evenodd" stroke="{ROCK_EDGE}" stroke-width="0.75" stroke-linejoin="round"/>')

    # 8. Bold crimson front portal rim (exact tunnel boundary)
    add(f'    <polygon points="{pstr(front_ring)}" fill="none" stroke="{RED_GLOW}" stroke-width="3.6" opacity="0.28"/>')
    add(f'    <polygon points="{pstr(front_ring)}" fill="none" stroke="{RED}" stroke-width="1.35"/>')

    # 9. Center tunnel axis line (dashed) extending slightly past both portals to make through-hole unmistakable
    ax_p0 = pr((-hx - 0.14, 0.0, cz_tun))
    ax_p1 = pr((hx + 0.14, 0.0, cz_tun))
    add(f'    <line x1="{ax_p0[0]:.2f}" y1="{ax_p0[1]:.2f}" x2="{ax_p1[0]:.2f}" y2="{ax_p1[1]:.2f}" stroke="{RED_DARK}" stroke-width="0.65" stroke-dasharray="3.0,2.2" opacity="0.75"/>')

    # Callouts (Panel d)
    add(f'    <path d="{curved_arrow_path((396, 173), (376, 173), (350, 190))}" fill="none" stroke="{RED_DARK}" stroke-width="0.8" marker-end="url(#arrow_red)"/>')
    add(f'    <text x="398" y="172" font-size="6.8" fill="{RED_DARK}">Through-Tunnel</text>')
    add(f'    <text x="398" y="180.2" font-size="6.8" fill="{RED_DARK}">Excavation</text>')

    add(f'    <path d="{curved_arrow_path((400, 215), (388, 217), (374, 219))}" fill="none" stroke="{ROCK_EDGE}" stroke-width="0.7" marker-end="url(#arrow_gray)"/>')
    add(f'    <text x="402" y="214" font-size="6.6" fill="{BODY}">Toroidal</text>')
    add(f'    <text x="402" y="222.2" font-size="6.6" fill="{BODY}">Topology</text>')

    # Genus equation badge (bottom-left of Panel d, completely clear of box!)
    add(f'    <text x="242" y="249.5" font-size="7.5" font-weight="bold" fill="{RED_DARK}">Genus Shift (g = 1)</text>')
    add(f'    <text x="242" y="259.0" font-size="6.5" font-weight="bold" fill="{RED_DARK}">V − E + F = 2(1 − g) = 0</text>')
    add(f'    <text x="242" y="268.2" font-size="6.2" fill="{BODY}">Through-tunnel creates non-trivial topology</text>')
    add('  </g>')


def build_svg() -> str:
    defs_lines: list[str] = []
    body_lines: list[str] = []

    def add(s: str) -> None:
        body_lines.append(s)

    def defs_add(s: str) -> None:
        defs_lines.append(s)

    # Arrowhead markers
    defs_add(f'    <marker id="arrow_red" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="5.2" markerHeight="5.2" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{RED_DARK}"/></marker>')
    defs_add(f'    <marker id="arrow_gray" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{ROCK_EDGE}"/></marker>')
    defs_add(f'    <marker id="arrow_slate" viewBox="0 0 8 8" refX="6.8" refY="4" markerWidth="4.8" markerHeight="4.8" orient="auto-start-reverse"><path d="M 0,1 L 7,4 L 0,7 z" fill="{PLANE_STROKE}"/></marker>')

    # Title
    add('  <g id="title">')
    add(f'    <text x="{W/2:.2f}" y="14.8" text-anchor="middle" font-size="10.2" font-weight="bold" fill="{NAVY}">Figure 2: Topological Failure Modes in Conventional 3D Rock Block Modeling</text>')
    add('  </g>')

    # Minimal hairline cross dividers (no quadrant boxes!)
    add('  <g id="dividers">')
    add(f'    <line x1="6" y1="147" x2="{W - 6:.2f}" y2="147" stroke="{DIVIDER}" stroke-width="0.65"/>')
    add(f'    <line x1="233" y1="24" x2="233" y2="{H - 6:.2f}" stroke="{DIVIDER}" stroke-width="0.65"/>')
    add('  </g>')

    draw_panel_a(add, defs_add)
    draw_panel_b(add, defs_add)
    draw_panel_c(add, defs_add)
    draw_panel_d_exact(add, defs_add)

    header = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{W:.2f}pt" height="{H:.2f}pt" viewBox="0 0 {W:.2f} {H:.2f}" font-family="{FONT}">',
        f'  <rect x="0" y="0" width="{W:.2f}" height="{H:.2f}" fill="#FFFFFF"/>',
        '  <defs>',
        *defs_lines,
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
