"""Side-by-side 3D block viewer using DSATUR graph coloring (4-color map style)."""

from __future__ import annotations

import argparse
from collections import defaultdict
from pathlib import Path

import numpy as np
import pyvista as pv

PALETTE = [
    "#e41a1c",  # red
    "#377eb8",  # blue
    "#4daf4a",  # green
    "#984ea3",  # purple
    "#ff7f00",  # orange
    "#ffd92f",  # yellow
    "#a65628",  # brown
    "#f781bf",  # pink
]


def assign_graph_colors(mesh: pv.PolyData, *, min_shared_points: int = 3) -> int:
    """Assign discrete color_id to each block so adjacent blocks differ."""
    bids = mesh.cell_data["block_id"]
    coords = np.round(mesh.points, 6)
    pt_keys = [tuple(c) for c in coords]
    faces = mesh.faces.reshape(-1, 4)[:, 1:]

    pts_by_block: dict[int, set[tuple[float, float, float]]] = defaultdict(set)
    for bid, tri in zip(bids, faces):
        b = int(bid)
        pts_by_block[b].add(pt_keys[tri[0]])
        pts_by_block[b].add(pt_keys[tri[1]])
        pts_by_block[b].add(pt_keys[tri[2]])

    blocks_by_pt: dict[tuple[float, float, float], list[int]] = defaultdict(list)
    for b, pset in pts_by_block.items():
        for p in pset:
            blocks_by_pt[p].append(b)

    shared: dict[tuple[int, int], int] = defaultdict(int)
    for bs in blocks_by_pt.values():
        if len(bs) > 1:
            for i in range(len(bs)):
                for j in range(i + 1, len(bs)):
                    a, b = bs[i], bs[j]
                    if a > b:
                        a, b = b, a
                    shared[(a, b)] += 1

    adj: dict[int, set[int]] = {b: set() for b in pts_by_block}
    for (a, b), cnt in shared.items():
        if cnt >= min_shared_points:
            adj[a].add(b)
            adj[b].add(a)

    colors: dict[int, int] = {}
    sat: dict[int, set[int]] = {b: set() for b in adj}
    uncolored = set(adj)
    while uncolored:
        u = max(uncolored, key=lambda x: (len(sat[x]), len(adj[x])))
        used = sat[u]
        c = 0
        while c in used:
            c += 1
        colors[u] = c
        uncolored.remove(u)
        for v in adj[u]:
            if v in uncolored:
                sat[v].add(c)

    mesh.cell_data["color_id"] = np.array(
        [colors[int(b)] for b in bids], dtype=np.int32
    )
    return max(colors.values()) + 1 if colors else 1


def _add_block_view(plotter: pv.Plotter, vtp_path: Path, title: str) -> None:
    mesh = pv.read(str(vtp_path))
    n_colors = assign_graph_colors(mesh)
    n_blocks = len(np.unique(mesh.cell_data["block_id"]))
    edges = mesh.extract_feature_edges(
        boundary_edges=True,
        feature_edges=True,
        manifold_edges=False,
        feature_angle=15.0,
    )
    cmap = (PALETTE * ((n_colors // len(PALETTE)) + 1))[:n_colors]
    plotter.add_text(f"{title} ({n_blocks} blocks, {n_colors} colors)", font_size=11, color="black")
    plotter.add_mesh(
        mesh,
        scalars="color_id",
        cmap=cmap,
        n_colors=n_colors,
        clim=(-0.5, n_colors - 0.5),
        show_edges=False,
        show_scalar_bar=False,
    )
    plotter.add_mesh(edges, color="black", line_width=1.0)
    plotter.add_axes()


def main() -> None:
    default_out = Path(__file__).resolve().parents[1] / "out"
    parser = argparse.ArgumentParser(description="Compare blocks.vtp side-by-side with 4-color graph coloring.")
    parser.add_argument(
        "--left",
        type=Path,
        default=default_out / "_verify_inf_204_out" / "vtk" / "blocks.vtp",
        help="Left blocks.vtp path",
    )
    parser.add_argument(
        "--right",
        type=Path,
        default=default_out / "_verify_large_finite_204_out" / "vtk" / "blocks.vtp",
        help="Right blocks.vtp path",
    )
    parser.add_argument("--left-title", default="Infinite Joints")
    parser.add_argument("--right-title", default="Large Finite Joints")
    args = parser.parse_args()

    plotter = pv.Plotter(shape=(1, 2), window_size=(1600, 850))
    plotter.set_background("white")
    plotter.subplot(0, 0)
    _add_block_view(plotter, args.left, args.left_title)
    plotter.subplot(0, 1)
    _add_block_view(plotter, args.right, args.right_title)
    plotter.link_views()
    plotter.show()


if __name__ == "__main__":
    main()
