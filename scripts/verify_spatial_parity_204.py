"""Verify true 1:1 spatial block correspondence and adjacency-graph isomorphism
between stored tundemo_204 BRep (M2) and BSP&Merge (M1) result bundles.

Matches blocks purely by 3D volume-weighted centroid (Hungarian assignment),
then verifies AABB, signed volume, and block-to-block adjacency graph parity.
"""

from __future__ import annotations

import json
from pathlib import Path
import numpy as np
from scipy.optimize import linear_sum_assignment


def load_bundle(bundle_dir: Path) -> tuple[dict[int, dict], set[tuple[int, int]]]:
    model = json.loads((bundle_dir / "model.json").read_text(encoding="utf-8"))
    geo = np.load(bundle_dir / "geometry.npz", allow_pickle=False)

    v_map = {int(vid): geo["vertex_xyz"][i] for i, vid in enumerate(geo["vertex_ids"])}
    e_map = {
        int(eid): (int(geo["edge_start_vertex_ids"][i]), int(geo["edge_end_vertex_ids"][i]))
        for i, eid in enumerate(geo["edge_ids"])
    }

    face_loops: dict[int, np.ndarray] = {}
    ol_eids = geo["outer_loop_edge_ids"]
    ol_off = geo["outer_loop_offsets"]
    for i, fid in enumerate(geo["face_ids"]):
        a, b = int(ol_off[i]), int(ol_off[i + 1])
        pts = [v_map[e_map[int(eid)][0]] for eid in ol_eids[a:b]]
        face_loops[int(fid)] = np.array(pts, dtype=float)

    shell_faces: dict[int, list[tuple[int, int]]] = {}
    sf_fids = geo["shell_face_use_face_ids"]
    sf_ori = geo["shell_face_use_orientations"]
    sf_off = geo["shell_face_use_offsets"]
    for i, sid in enumerate(geo["shell_ids"]):
        a, b = int(sf_off[i]), int(sf_off[i + 1])
        shell_faces[int(sid)] = [(int(sf_fids[k]), int(sf_ori[k])) for k in range(a, b)]

    sigs: dict[int, dict] = {}
    for blk in model["candidate"]["blocks"]:
        bid = int(blk["block_id"])
        sids = [int(blk["outer_shell_id"])] + [int(x) for x in blk.get("cavity_shell_ids", [])]
        all_pts = []
        vol_sum = 0.0
        cent_sum = np.zeros(3, dtype=float)
        n_faces = 0
        for sid in sids:
            fuses = shell_faces[sid]
            n_faces += len(fuses)
            ref = face_loops[fuses[0][0]][0]
            for fid, ori in fuses:
                pts = face_loops[fid]
                all_pts.append(pts)
                if ori < 0:
                    pts = pts[::-1]
                p0 = pts[0] - ref
                for k in range(1, len(pts) - 1):
                    p1 = pts[k] - ref
                    p2 = pts[k + 1] - ref
                    tv = float(np.dot(p0, np.cross(p1, p2))) / 6.0
                    vol_sum += tv
                    cent_sum += tv * (ref + (p0 + p1 + p2) / 4.0)
        vol = abs(vol_sum)
        if vol_sum < 0:
            cent_sum = -cent_sum
        all_pts_arr = np.vstack(all_pts)
        cent = cent_sum / vol if vol > 0 else all_pts_arr.mean(axis=0)
        sigs[bid] = {
            "vol": vol,
            "centroid": cent,
            "aabb_min": all_pts_arr.min(axis=0),
            "aabb_max": all_pts_arr.max(axis=0),
            "n_faces": n_faces,
        }

    adj: set[tuple[int, int]] = set()
    for itf in model["interfaces"]:
        ba = itf["side_a"]["block_id"]
        bb = itf["side_b"]["block_id"]
        if ba is not None and bb is not None and int(ba) != int(bb):
            a_i, b_i = int(ba), int(bb)
            adj.add((min(a_i, b_i), max(a_i, b_i)))
    return sigs, adj


def main() -> None:
    root = Path(__file__).resolve().parent.parent
    sb, ab = load_bundle(root / "out" / "tundemo_204_brep" / "result_bundle")
    sm, am = load_bundle(root / "out" / "tundemo_204_m1" / "result_bundle")

    ids_b = sorted(sb.keys())
    ids_m = sorted(sm.keys())
    assert len(ids_b) == len(ids_m), f"Count mismatch: {len(ids_b)} vs {len(ids_m)}"

    cb = np.array([sb[i]["centroid"] for i in ids_b])
    cm = np.array([sm[i]["centroid"] for i in ids_m])
    cost = np.linalg.norm(cb[:, None, :] - cm[None, :, :], axis=2)
    row_ind, col_ind = linear_sum_assignment(cost)
    pi = {ids_b[r]: ids_m[c] for r, c in zip(row_ind, col_ind)}

    cent_errs, aabb_errs, vol_abs, vol_rel = [], [], [], []
    face_diff = 0
    for bi in ids_b:
        mi = pi[bi]
        cent_errs.append(float(np.linalg.norm(sb[bi]["centroid"] - sm[mi]["centroid"])))
        aabb_errs.append(float(max(
            np.max(np.abs(sb[bi]["aabb_min"] - sm[mi]["aabb_min"])),
            np.max(np.abs(sb[bi]["aabb_max"] - sm[mi]["aabb_max"])),
        )))
        dv = abs(sb[bi]["vol"] - sm[mi]["vol"])
        vol_abs.append(dv)
        vol_rel.append(dv / max(sb[bi]["vol"], 1e-30))
        if sb[bi]["n_faces"] != sm[mi]["n_faces"]:
            face_diff += 1

    ab_mapped = {(min(pi[a], pi[b]), max(pi[a], pi[b])) for a, b in ab}
    only_b = ab_mapped - am
    only_m = am - ab_mapped

    summary = {
        "n_blocks": len(ids_b),
        "centroid_dist_m": {
            "median": float(np.median(cent_errs)),
            "p95": float(np.percentile(cent_errs, 95)),
            "max": float(max(cent_errs)),
        },
        "aabb_linf_m": {
            "median": float(np.median(aabb_errs)),
            "p95": float(np.percentile(aabb_errs, 95)),
            "max": float(max(aabb_errs)),
        },
        "volume_abs_m3": {
            "median": float(np.median(vol_abs)),
            "max": float(max(vol_abs)),
        },
        "volume_rel": {
            "median": float(np.median(vol_rel)),
            "p95": float(np.percentile(vol_rel, 95)),
            "max": float(max(vol_rel)),
        },
        "face_subdivision_diff_blocks": face_diff,
        "adjacency_pairs": {
            "brep": len(ab),
            "bsp_merge": len(am),
            "only_brep": len(only_b),
            "only_bsp_merge": len(only_m),
            "exact_isomorphism": (len(only_b) == 0 and len(only_m) == 0),
        },
    }
    print(json.dumps(summary, indent=2))
    out = root / "out" / "paper_verification" / "tundemo204_spatial_parity.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Saved: {out}")


if __name__ == "__main__":
    main()
