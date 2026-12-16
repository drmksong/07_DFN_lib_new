"""Instant PyVista side-by-side 4-color viewer for two already-extracted output directories."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pyvista as pv

PALETTE = [
    "#E63946",  # coral red
    "#457B9D",  # steel blue
    "#2A9D8F",  # teal
    "#E9C46A",  # warm gold
    "#F4A261",  # orange
    "#8D5B4C",  # warm brown
    "#6D597A",  # plum
    "#52B788",  # mint green
]


def _resolve_blocks_vtp(target: Path) -> Path:
    if target.is_file():
        return target
    for cand in (
        target / "vtk" / "blocks.vtp",
        target / "blocks.vtp",
    ):
        if cand.is_file():
            return cand
    raise FileNotFoundError(f"Could not find vtk/blocks.vtp under {target}")


def _load_blocks_from_vtp(vtp_path: Path):
    """Load blocks.vtp, split by block_id, and build adjacency for graph coloring."""
    mesh = pv.read(str(vtp_path))
    if "block_id" not in mesh.cell_data:
        raise ValueError(f"{vtp_path} does not contain 'block_id' cell data")

    block_ids = np.asarray(mesh.cell_data["block_id"], dtype=np.int64)
    unique_ids = np.unique(block_ids)

    blocks_info: list[dict] = []
    for bid in unique_ids:
        sub = mesh.extract_cells(block_ids == bid).extract_surface()
        pts = np.asarray(sub.points, dtype=np.float64)
        centroid = np.mean(pts, axis=0) if len(pts) else np.zeros(3)
        blocks_info.append(
            {
                "block_id": int(bid),
                "mesh": sub,
                "centroid": centroid,
                "bounds": sub.bounds,
            }
        )

    adj: dict[int, set[int]] = {i: set() for i in range(len(blocks_info))}
    for i in range(len(blocks_info)):
        bi = blocks_info[i]["bounds"]
        for j in range(i + 1, len(blocks_info)):
            bj = blocks_info[j]["bounds"]
            if (
                bi[0] - 1e-3 <= bj[1] and bi[1] + 1e-3 >= bj[0]
                and bi[2] - 1e-3 <= bj[3] and bi[3] + 1e-3 >= bj[2]
                and bi[4] - 1e-3 <= bj[5] and bi[5] + 1e-3 >= bj[4]
            ):
                adj[i].add(j)
                adj[j].add(i)

    return blocks_info, adj


def _graph_color(adj: dict[int, set[int]]) -> dict[int, int]:
    """Welsh-Powell greedy graph coloring so adjacent blocks have distinct colors."""
    order = sorted(adj.keys(), key=lambda k: len(adj[k]), reverse=True)
    colors: dict[int, int] = {}
    for node in order:
        used = {colors[nb] for nb in adj[node] if nb in colors}
        c = 0
        while c in used:
            c += 1
        colors[node] = c
    return colors


def _hex_to_rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _build_colored_poly(
    vtp_path: Path,
    blocks_info: list[dict],
    colors_by_idx: dict[int, int],
) -> pv.PolyData:
    """Attach per-cell RGB colors to the full surface mesh for fast 60fps rendering."""
    mesh = pv.read(str(vtp_path))
    block_ids = np.asarray(mesh.cell_data["block_id"], dtype=np.int64)
    bid_to_rgb = {
        b["block_id"]: _hex_to_rgb(PALETTE[colors_by_idx[idx] % len(PALETTE)])
        for idx, b in enumerate(blocks_info)
    }
    rgb = np.array(
        [bid_to_rgb[int(bid)] for bid in block_ids],
        dtype=np.uint8,
    )
    mesh.cell_data["block_rgb"] = rgb
    return mesh


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Load two already-extracted output folders and compare them side-by-side in PyVista."
    )
    parser.add_argument(
        "left_dir",
        nargs="?",
        default="out/_m1_vs_m2_visual/brep",
        help="Left output directory or blocks.vtp (default: out/_m1_vs_m2_visual/brep)",
    )
    parser.add_argument(
        "right_dir",
        nargs="?",
        default="out/_m1_vs_m2_visual/infinite_merge",
        help="Right output directory or blocks.vtp (default: out/_m1_vs_m2_visual/infinite_merge)",
    )
    parser.add_argument(
        "--left-title",
        default=None,
        help="Custom title for left subplot",
    )
    parser.add_argument(
        "--right-title",
        default=None,
        help="Custom title for right subplot",
    )
    parser.add_argument(
        "--opacity",
        type=float,
        default=0.95,
        help="Block opacity (0.0~1.0, default: 0.95)",
    )
    parser.add_argument(
        "--edges",
        action="store_true",
        help="Show mesh edges",
    )
    args = parser.parse_args()

    left_vtp = _resolve_blocks_vtp(Path(args.left_dir))
    right_vtp = _resolve_blocks_vtp(Path(args.right_dir))

    blocks_left, adj_left = _load_blocks_from_vtp(left_vtp)
    blocks_right, _ = _load_blocks_from_vtp(right_vtp)
    colors_left = _graph_color(adj_left)

    left_centroids = np.vstack([b["centroid"] for b in blocks_left])
    colors_right: dict[int, int] = {}
    for idx, b in enumerate(blocks_right):
        dists = np.linalg.norm(left_centroids - b["centroid"], axis=1)
        colors_right[idx] = colors_left[int(np.argmin(dists))]

    pv.global_theme.background = "white"
    plotter = pv.Plotter(shape=(1, 2), window_size=(1600, 840))

    left_title = args.left_title or f"{Path(args.left_dir).name} ({len(blocks_left)} blocks)"
    right_title = args.right_title or f"{Path(args.right_dir).name} ({len(blocks_right)} blocks)"

    left_colored = _build_colored_poly(left_vtp, blocks_left, colors_left)
    right_colored = _build_colored_poly(right_vtp, blocks_right, colors_right)

    plotter.subplot(0, 0)
    plotter.add_text(left_title, position="upper_edge", font_size=12, color="black")
    plotter.add_mesh(
        left_colored,
        scalars="block_rgb",
        rgb=True,
        show_edges=args.edges,
        edge_color="#1D1D1D",
        opacity=args.opacity,
    )

    plotter.subplot(0, 1)
    plotter.add_text(right_title, position="upper_edge", font_size=12, color="black")
    plotter.add_mesh(
        right_colored,
        scalars="block_rgb",
        rgb=True,
        show_edges=args.edges,
        edge_color="#1D1D1D",
        opacity=args.opacity,
    )

    plotter.link_views()
    plotter.camera_position = "iso"
    plotter.camera.azimuth = 35
    plotter.camera.elevation = 22
    plotter.show()


if __name__ == "__main__":
    main()
